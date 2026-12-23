"""Local (non-`--via-server`) CLI generation run for `backend/generate.py`.

Patchable helpers and constants (`_project`, `_check_carried_source`,
`_mask_from_record`, `_save_held`, `_then_refine_passes`, `_server_holds_gpu`,
`_mask_unusable`, `_resolved_cli_execution`, `_duration`, `time`,
`DISK_FULL_POLL`) are read through `_gen()` at call time so tests patching
`backend.generate` continue to intercept them.
"""
from __future__ import annotations

import contextlib
import dataclasses
import os
import signal
import sys
import uuid
from types import SimpleNamespace

from backend import keep_awake
from backend.generate_args import _grid_flags
from backend.seeds import random_seed, wrap_seed


def _gen():
    from backend import generate

    return generate


def run_local(
    args,
    parser,
    source,
    carried,
    mask_image,
    width,
    height,
    sized,
    outpaint_sides,
    inpainting,
    awake: contextlib.ExitStack,
) -> int:
    # Before the project, the backend or the gallery: this command renders
    # from text, which an edit-only checkpoint never does, whatever its gate.
    from backend.instruction_edit import command_line_refusal
    from backend.model_defaults import DEFAULT_MODEL_ID

    refusal = command_line_refusal(os.environ.get("AURADREAM_MODEL_ID") or DEFAULT_MODEL_ID)
    if refusal is not None:
        print(refusal, file=sys.stderr)
        return 2
    p = _gen()._project()
    from backend.execution import require_configured_loader_available

    try:
        require_configured_loader_available(p.settings)
        effective_execution = _gen()._resolved_cli_execution(args, getattr(p.settings, "loader_execution", None), source)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    backend = None
    tiled_refine = None
    if args.tiled_refine_spec is not None:
        from backend import tiled_refine_admission

        backend = p.get_backend("diffusers")
        try:
            tiled_refine_admission.require_loader(backend, p.settings, check_hardware=not args.dry_run)
            if not p.settings.db_path.exists():
                raise ValueError("Tiled Refine needs an existing gallery holding its original source.")
            tiled_refine = tiled_refine_admission.bind_source(args.tiled_refine_spec)
        except ValueError as exc:
            print(p.error_detail(exc), file=sys.stderr)
            return 2
    if _gen()._check_carried_source(args, p, parser):
        inpainting = False
        outpaint_sides = None
    outpainting = outpaint_sides is not None

    # A checkpoint with no refine pass is refused first, by the profile and
    # before anything is built from the flags: a strength that also happens
    # to leave no step of that checkpoint's few would otherwise be the error
    # reported, about a pass that could never have run.
    if (inpainting or outpainting) and not p.defaults_for(p.settings.model_id)["inpaint_supported"]:
        # The inpaint class's question, as `applied()` asks it with a mask
        # or an outpaint.
        through = ", which an outpaint runs through" if outpainting else ""
        print(
            f"{p.settings.model_id} has no inpaint in this app - its pipeline has no inpaint class "
            f"in the installed diffusers{through}, or its family's is not enabled yet. The FLUX.1, SDXL "
            "and Z-Image checkpoints have one.",
            file=sys.stderr,
        )
        return 2
    if (
        not inpainting and not outpainting and args.refine is not None
        and not p.defaults_for(p.settings.model_id)["refine_supported"]
    ):
        print(
            f"{p.settings.model_id} has no refine pass in this app - its integration has no "
            "compatible image-to-image counterpart. The FLUX.1, SDXL, Z-Image and Qwen-Image checkpoints "
            "have one.",
            file=sys.stderr,
        )
        return 2

    refined_from = None
    outpaint_spec = None
    if args.upscaler not in (None, "lanczos"):
        reason = p.refine.upscaler_reason(SimpleNamespace(
            upscaler=args.upscaler, refine=args.refine, mask=args.mask or args.mask_hash,
            outpaint=outpaint_sides,
        ), p.settings.model_id)
        if reason:
            print(reason, file=sys.stderr)
            return 2
    if args.refine is not None and (args.scale is not None or not sized or inpainting or outpainting):
        # Only against a gallery that exists, like the reference check below:
        # a --dry-run promises to create nothing, the database included.
        # Binned too: the source check below then says it is in the recycle
        # bin, where this would have said there is no such image.
        refined_from = (
            p.storage.get_image(args.refine, include_binned=True)
            if p.settings.db_path.exists() else None
        )
        if refined_from is None:
            print(
                f"no gallery image with id {args.refine} in {p.settings.db_path} to refine",
                file=sys.stderr,
            )
            return 2
        if outpainting:
            # The canvas is the source's size plus the padding, whatever size
            # a PNG carried; an off-grid source is named before any request.
            off_grid = p.outpaint.source_off_grid(
                refined_from.width, refined_from.height, f"#{refined_from.id}"
            )
            if off_grid is not None:
                print(off_grid, file=sys.stderr)
                return 2
            if isinstance(outpaint_sides, str):
                try:
                    chosen = p.outpaint.preset(
                        refined_from.width, refined_from.height, outpaint_sides,
                        max_side=p.settings.refine_max_side, max_pixels=p.settings.refine_max_pixels,
                        name=f"#{refined_from.id}",
                    )
                except ValueError as exc:
                    parser.error(f"--outpaint: {exc}")
                else:
                    if chosen["held"] is not None:
                        print(f"--outpaint {outpaint_sides}: {chosen['held']}", file=sys.stderr)
                        return 2
                    outpaint_sides = (chosen["left"], chosen["top"], chosen["right"], chosen["bottom"])
            fill = args.outpaint_fill or p.outpaint.FILL
            if fill not in p.outpaint.FILLS:
                print(p.outpaint.unknown_fill(fill), file=sys.stderr)
                return 2
            left, top, right, bottom = outpaint_sides
            try:
                outpaint_spec = p.Outpaint(
                    fill=fill, left=left, top=top, right=right, bottom=bottom,
                    band=args.band if args.band is not None else p.outpaint.BAND,
                )
            except ValueError as exc:
                print(f"--outpaint: {p.error_detail(exc)}", file=sys.stderr)
                return 2
            width, height = refined_from.width + left + right, refined_from.height + top + bottom
        elif inpainting:
            # The mask was painted on the source's pixels: its own size, never
            # scaled. A size given that differs is refused with the mask below.
            if not sized:
                width, height = refined_from.width, refined_from.height
        else:
            try:
                width, height = p.refine.scaled(
                    refined_from.width, refined_from.height, args.scale or p.refine.DEFAULT_SCALE
                )
            except (ValueError, OverflowError):
                parser.error("--scale produces a size outside the supported range")

    # The mask's name. Kept (`storage.store_mask`, the upload route's own
    # writer) only once the run is past its checks and is no dry run.
    mask = None
    if mask_image is not None:
        mask = p.storage.mask_hash(mask_image)
    elif args.mask_hash is not None:
        mask = args.mask_hash
        # Not held here (a PNG from another gallery, or a mask since swept):
        # the PNG's own copy is the same picture, by the hash.
        mask_image = _gen()._mask_from_record(args.from_image, mask)

    mask_crop_spec = None
    if args.mask_crop is not None:
        # The spec's rule and tier are the record's where --from-image
        # carried one, which this build may lack: refused by name.
        carried_spec = args.carried_mask_crop or {}
        try:
            mask_crop_spec = p.MaskCropSpec(
                rule=carried_spec.get("rule", p.mask_crop.RULE), pad=args.mask_crop,
                tier=carried_spec.get("tier", p.mask_crop.TIER),
            )
        except ValueError as exc:
            named = "--mask-crop" if args.mask_crop_given else "--from-image: the PNG's masked area"
            print(f"{named}: {p.error_detail(exc)}", file=sys.stderr)
            return 2

    profile = p.defaults_for(p.settings.model_id)
    mu = None if args.no_mu else (args.mu if args.mu is not None else profile["mu"])
    seed = args.seed if args.seed is not None else random_seed()

    try:
        # The same parser the axes use, so `--reference 12,15` and `12-14` mean
        # what they do everywhere else; the schema's own bound refuses a fifth.
        references = p.grid.parse_axis(args.reference, int, label="reference")
    except ValueError as exc:
        print(p.error_detail(exc), file=sys.stderr)
        return 2

    # A grid and a plain sweep are the same list of pipeline calls; only the axes
    # differ, and with none set `expand` yields exactly the runs loop this used to
    # write by hand - `seed + index * batch`, wrapped by the same helper. Sharing
    # it with the server is the point: a cell here and a cell there must be the
    # same image.
    prompt_axis, gridding = _grid_flags(args, parser)
    if args.spatial_conditioning is not None and gridding:
        parser.error("--from-image spatial conditioning reproduces with direct generation only")

    try:
        request = p.GenerateRequest(
            prompt=args.prompt,
            negative_prompt=args.negative,
            width=width,
            height=height,
            steps=args.steps if args.steps is not None else profile["steps"],
            guidance_scale=args.cfg if args.cfg is not None else profile["guidance_scale"],
            true_cfg=args.true_cfg,
            mu=mu,
            reference=references,
            lora=args.lora,
            lora_scale=args.lora_scale,
            refine=args.refine,
            crop_anchor=args.crop_anchor or "center",
            upscaler=None if args.upscaler == "lanczos" else args.upscaler,
            # None is "not given": the checkpoint's own starting strength.
            strength=args.strength,
            mask=mask,
            outpaint=outpaint_spec,
            mask_crop=mask_crop_spec,
            detailer=args.carried_detailer,
            tiled_refine=tiled_refine,
            spatial_conditioning=args.spatial_conditioning,
            seed=seed,
            num_images=args.batch,
            runs=args.runs,
            execution=effective_execution,
        )
        # A batch past the budget is told the flag to use instead, which on a
        # grid - whose seeds are its runs - is a smaller --batch.
        budget_request = request.model_copy(update={"num_images": 1}) if args.grid_prompt_mode == "random" else request
        if not args.grid_size.strip():
            budget_request.check_budget(grid=gridding, cli=True)
    except ValueError as exc:
        print(p.error_detail(exc), file=sys.stderr)
        return 2

    # A comparison's version, reproduced, is a one-variant prompt axis: taken
    # verbatim as the grid took it - a `{name}` in it is text, not a
    # placeholder with no values - and recorded under its label by the same
    # path. A `{var}` grid's assignment is already substituted into the prompt
    # it made, so it rides each cell as it is - and so does a `variant` that is
    # no label a comparison could have recorded: a user's own grid may name its
    # variable that, and `none`'s empty value or a long one fails the schema's
    # label (the prompt cannot, having passed the request's same bounds).
    variants = None
    if carried is not None and set(carried) == {p.grid.VARIANT}:
        try:
            variants = [p.PromptVariant(label=carried[p.grid.VARIANT], prompt=request.prompt)]
        except ValueError:
            variants = None
    try:
        seed_list = p.grid.parse_seeds(args.seed_list)
        cells = p.grid.expand(
            request,
            prompt=prompt_axis,
            steps=args.grid_steps,
            cfg=args.grid_cfg,
            mu=args.grid_mu,
            lora_scale=args.grid_lora_scale,
            strength=args.grid_strength,
            seeds=args.grid_seeds if gridding else args.runs,
            seed_list=seed_list or None,
            variants=variants,
            prompt_mode=args.grid_prompt_mode,
            size=args.grid_size,
            cli=True,
        )
        if carried is not None and variants is None:
            # Leading the log line too, as they do in a grid's own cells.
            named = ", ".join(f"{name}={value or 'none'}" for name, value in carried.items())
            named = named.encode("ascii", "replace").decode("ascii")
            cells = [
                dataclasses.replace(cell, variables=carried, label=f"{named}, {cell.label}")
                for cell in cells
            ]
        if tiled_refine is not None:
            cells = p.grid.split_tiled_batches(cells)
    except ValueError as exc:
        # A cell outside the schema raises a ValidationError; same one-line
        # form the browser gets, not pydantic's own several-line repr.
        print(p.error_detail(exc), file=sys.stderr)
        return 2

    # The run's name is the whole grid's, taken before resume subtracts anything,
    # so a night continued from the terminal joins the one it continues - in the
    # gallery's `run:` filter and on the contact sheet.
    run_id = p.grid.run_id(cells, p.settings.model_id, p.settings.quantization)
    axis_cells = cells  # Full sampled prompt list, before Resume subtracts cells.

    # Built before the load, and cheap to: unloaded, `applied()` answers from
    # the checkpoint profile, which is what decides the resume comparison and
    # the negative-prompt note below.
    if backend is None:
        backend = p.get_backend("diffusers")
    from . import refine_admission, refine_qualification

    if request.spatial_conditioning is not None:
        from .spatial_admission import require_available

        try:
            require_available(backend, p.settings, request, check_hardware=not args.dry_run)
        except ValueError as exc:
            print(p.error_detail(exc), file=sys.stderr)
            return 2

    if refine_qualification.applies(p.settings.model_id):
        for cell in cells:
            # The command-line plan remains cold. Actual hardware is required
            # after the requested load, by check_refine_supported below.
            bounded = backend.refine_refusal(p.settings, cell.request, check_hardware=False)
            if bounded is not None:
                print(bounded, file=sys.stderr)
                return 2
            if cell.request.refine is not None:
                try:
                    refine_admission.check_source(cell.request, p.settings.model_id)
                except ValueError as exc:
                    print(str(exc), file=sys.stderr)
                    return 2

    # References, adapters and a refine source are all-or-nothing inputs: a
    # night that renders every cell as plain text-to-image because the pipeline
    # ignores `image`, because the adapter file is not there, or because the
    # checkpoint has no refine pass, looks like a success. Refused here for the
    # same reason the server refuses at submit - before the load, not at cell 1.
    # (Whether the checkpoint has a refine pass at all was settled above,
    # ahead of the request.)
    if args.refine is not None:
        if not p.settings.db_path.exists():
            print(
                f"no gallery database at {p.settings.db_path}, so there is no image "
                f"{args.refine} to refine",
                file=sys.stderr,
            )
            return 2
        try:
            p.storage.reference_paths([args.refine], "source image")
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        if request.upscaler is not None:
            try:
                p.refine.check_upscaler_source(args.refine)
            except ValueError as exc:
                print(str(exc), file=sys.stderr)
                return 2
    if mask is not None:
        for group in p.submission_rules.cells_by_size(cells).values():
            reason = _gen()._mask_unusable(p, group[0].request, mask_image, store=not args.dry_run)
            if reason is not None:
                print(reason, file=sys.stderr)
                return 2
    if request.outpaint is not None:
        # The server's submit check, and - for one --from-image carried - the
        # mask this build builds held to the one the image was made under.
        from backend.submission_rules import outpaint_unusable

        for group in p.submission_rules.cells_by_size(cells).values():
            reason = outpaint_unusable(group[0].request)
            if reason is not None:
                print(reason, file=sys.stderr)
                return 2
        if args.carried_outpaint_mask is not None and p.storage.outpaint_mask_hash(
            request.width, request.height, request.outpaint
        ) != args.carried_outpaint_mask:
            print(
                "--from-image: this build builds an outpaint's mask differently from the one that "
                "made this image",
                file=sys.stderr,
            )
            return 2
    mask_crop_region = None
    if request.mask_crop is not None:
        # The server's submit check over the mask this run holds (an
        # outpaint's built from its spec), and - for one --from-image
        # carried unchanged - the region it decides held to the recorded one.
        for group in p.submission_rules.cells_by_size(cells).values():
            reason = p.submission_rules.mask_crop_unusable(group[0].request, painted=mask_image)
            if reason is not None:
                print(reason, file=sys.stderr)
                return 2
        try:
            mask_crop_region = (
                p.mask_crop.region(mask_image, request.mask_crop) if mask_image is not None
                else p.mask_crop.request_region(request)
            )
        except (OSError, ValueError):
            mask_crop_region = None
        held = args.carried_mask_crop_region
        if (
            held is not None and not args.mask_crop_given
            and (request.outpaint is None or args.carried_outpaint_mask is not None)
            and (mask_crop_region is None or (tuple(mask_crop_region.box), tuple(mask_crop_region.working)) != held)
        ):
            print(
                p.submission_rules.mask_crop_mismatch(request.mask_crop.rule, request.outpaint is not None),
                file=sys.stderr,
            )
            return 2
    if references and not profile["reference_supported"]:
        print(
            f"{p.settings.model_id} takes no reference images - its pipeline has no `image` "
            "parameter. FLUX.2 [klein] is the checkpoint here that conditions on them.",
            file=sys.stderr,
        )
        return 2
    if references:
        # Only against a gallery that exists, like the resume lookup: a
        # --dry-run promises to create nothing, the database included.
        if not p.settings.db_path.exists():
            print(
                f"no gallery database at {p.settings.db_path}, so there is no image "
                f"{references[0]} to condition on",
                file=sys.stderr,
            )
            return 2
        try:
            p.storage.reference_paths(references)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
    if args.lora:
        reason = backend.lora_unavailable_reason()
        if reason is not None:
            print(reason, file=sys.stderr)
            return 2
        try:
            p.loras.path_for(args.lora)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        reason = backend.lora_mismatch(args.lora)
        if reason is not None:
            print(reason, file=sys.stderr)
            return 2

    # Resume before the model loads: an already-finished grid should cost the
    # database lookup and nothing else. Compared as the pipeline would run each
    # cell, since that is what the rows were written from.
    skipped = 0
    # Only against a gallery that exists: `completed_cells` connects, and a
    # connection writes the whole schema into any file it opens - which a
    # --dry-run promises not to do. No database means nothing is done yet.
    if args.resume and p.settings.db_path.exists():
        # The lookup's connection checks the schema. Leave output setup and
        # thumbnail migration to init_db() below, after the dry-run guard.
        try:
            done = set()
            for (actual_width, actual_height), group in p.submission_rules.cells_by_size(cells).items():
                done.update(p.storage.completed_cells(
                    p.grid.prompts_of(group), actual_width, actual_height,
                    p.settings.model_id, p.settings.quantization,
                ))
        except p.gallery_lock.GalleryBusy as exc:
            # Nothing is rendered yet, so nothing is lost: say so, not a traceback.
            print(f"--resume: {exc}", file=sys.stderr)
            return 1
        before = len(cells)
        cells = [
            cell
            for cell in cells
            if p.grid.prune_done(
                [p.grid.Cell(request=backend.applied(cell.request), seed=cell.seed)], done
            )
        ]
        skipped = before - len(cells)

    total_images = sum(cell.request.num_images for cell in cells)
    # Then refine: the same checks the server's submit makes, and the run the
    # passes are saved under; a pass of each image follows its cell below.
    from backend import then_refine

    spec = pass_run = None
    if args.then_refine is not None and cells:
        from backend.schemas import ThenRefine

        spec = then_refine.resolved(ThenRefine(**args.then_refine))
        if refine_qualification.applies(p.settings.model_id):
            for cell in cells:
                bounded = backend.refine_refusal(
                    p.settings, then_refine.stand_in(cell.request, spec), check_hardware=False,
                )
                if bounded is not None:
                    print(f"--then-refine-scale: {bounded}", file=sys.stderr)
                    return 2
        unavailable = None if p.defaults_for(p.settings.model_id).get("refine_supported", True) else (
            f"{p.settings.model_id} has no refine pass in this app"
        )
        reason = then_refine.refusal([cell.request for cell in cells], spec, unavailable)
        if reason is not None:
            print(f"--then-refine-scale: {reason}", file=sys.stderr)
            return 2
        pass_run = then_refine.pass_run_id(run_id, spec)
        total_images *= 2
    if not args.quiet:
        if source is not None:
            made_with = source.get("quantization")
            print(
                f"from     : {args.from_image}"
                + (f"  (job {source['job']}" if source.get("job") else "")
                + (f", run {source['run']})" if source.get("run") else (")" if source.get("job") else ""))
            )
            if made_with and made_with != p.settings.quantization:
                print(
                    f"           made with quant={made_with}; this run uses "
                    f"{p.settings.quantization}, so the pixels will differ"
                )
        print(
            f"model    : {p.settings.model_id} (quant={p.settings.quantization}, "
            f"offload={p.settings.offload})"
        )
        print(f"prompt   : {request.prompt}")
        if request.negative_prompt:
            # Where guidance switches on is a property of the checkpoint, not a
            # constant: FLUX bakes guidance_scale into the model and needs true
            # CFG above 1, Krea 2 guides from 0 up. Counted over the cells, not
            # the base CFG: a `--grid-cfg` that crosses the threshold applies
            # it to some cells and not others.
            applying = sum(1 for cell in cells if backend.applied(cell.request).negative_prompt)
            # Which knob decides: on FLUX.1 the real CFG is --true-cfg and the
            # CFG axis has no say; everywhere else --cfg is the real CFG.
            knob = "True CFG" if profile["true_cfg_supported"] else "CFG"
            if not profile["negative_prompt_supported"]:
                note = "  [ignored: this checkpoint takes no negative prompt]"
            elif applying == len(cells):
                note = ""
            elif applying == 0:
                note = (
                    f"  [ignored: {knob} is at or below {profile['cfg_threshold']:g}"
                    + (" - set --true-cfg]" if knob == "True CFG" else "]")
                )
            else:
                note = (
                    f"  [applies to {applying} of {len(cells)} cells - the ones above "
                    f"{knob} {profile['cfg_threshold']:g}]"
                )
            print(f"negative : {request.negative_prompt}{note}")
        if args.true_cfg is not None and not profile["true_cfg_supported"]:
            print(
                f"true cfg : {args.true_cfg:g}  [ignored: on this checkpoint --cfg is real "
                "CFG already]"
            )
        actual_sizes = list(p.submission_rules.cells_by_size(axis_cells))
        print("size     : " + ", ".join(f"{w}x{h}" for w, h in actual_sizes))
        # A Mu this checkpoint cannot take is dropped by `applied()` and the
        # row records none, so the report says so rather than show it as run.
        # Asked with a Mu of its own, since the base request may carry none.
        mu_ignored = (
            tiled_refine is None and request.spatial_conditioning is None
            and backend.applied(request.model_copy(update={"mu": 1.0})).mu is None
        )
        print(
            f"sampling : {request.steps} steps, CFG {request.guidance_scale}, "
            f"mu {'-' if request.mu is None else request.mu}"
            + (
                f", true CFG {args.true_cfg:g}"
                if args.true_cfg is not None and profile["true_cfg_supported"]
                else ""
            )
            + (
                "  [ignored: this checkpoint takes no Mu]"
                if request.mu is not None and mu_ignored
                else ""
            )
        )
        if references:
            print(
                f"reference: {', '.join(str(i) for i in references)}  "
                "(encoded onto the latent sequence at every step)"
            )
        if args.lora:
            print(f"lora     : {args.lora} @ {args.lora_scale:g}")
        if tiled_refine is not None:
            print(
                f"tiled    : source #{tiled_refine.source}, four tiles, "
                f"{p.grid.denoised_steps(request)} denoising steps per image"
            )
        if request.refine is not None:
            # The steps that run, since `sampling` above states the schedule's
            # length; the source's own size when the size was derived from it.
            ran = p.grid.denoised_steps(request)
            if request.outpaint is not None:
                print(
                    f"outpaint : {request.outpaint.sides()}, band {request.outpaint.band} px, fill "
                    f"{request.outpaint.fill}; canvas {request.width}x{request.height}, under a mask "
                    "built for it, composited over the padded source"
                )
            elif request.mask is not None:
                print(f"inpaint  : under mask {request.mask[:16]}, composited over the source")
            if request.mask_crop is not None:
                where = (
                    f"the box {','.join(map(str, mask_crop_region.box))} at "
                    f"{mask_crop_region.working[0]}x{mask_crop_region.working[1]}"
                    if mask_crop_region is not None else "a box around the mask"
                )
                print(
                    f"masked   : only the masked area, padding {request.mask_crop.pad} px - {where}, "
                    "pasted back"
                )
            print(
                f"refine   : image {request.refine} at strength {request.strength:g}  "
                f"(about {ran} of {request.steps} steps"
                + (
                    f"; source {refined_from.width}x{refined_from.height})"
                    if refined_from is not None
                    else ")"
                )
            )
            if request.crop_anchor != "center":
                print(f"crop     : {request.crop_anchor}")
            if request.upscaler is not None:
                print(f"upscaler : {p.refine.ANIME6B_LABEL} (verified ~18 MB first use; 4x then target fit)")
        if seed_list:
            print(f"seeds    : {', '.join(str(s) for s in seed_list)}  (listed)")
        else:
            print(f"seed     : {seed}" + ("" if args.seed is not None else "  (random)"))
        print(f"run      : {run_id}")
        if gridding:
            values = p.grid.axis_values(
                request,
                args.grid_steps,
                args.grid_cfg,
                args.grid_mu,
                prompt_axis,
                args.grid_lora_scale,
                variants,
                strength=args.grid_strength,
                prompt_mode=args.grid_prompt_mode,
                cells=axis_cells,
                size=args.grid_size,
            )
            if len(values["prompt"]) > 1:
                # The substituted prompts, not the variables that made them:
                # what went wrong in a prompt grid is visible in the result.
                print(f"  prompts: {len(values['prompt'])}")
                for text in values["prompt"][:4]:
                    print(f"           {text}")
                if len(values["prompt"]) > 4:
                    print(f"           ... and {len(values['prompt']) - 4} more")
            axes = [("steps", "steps"), ("guidance_scale", "CFG"), ("mu", "mu")]
            if len(values["lora_scale"]) > 1:
                axes.append(("lora_scale", "LoRA"))
            if len(values["strength"]) > 1:
                axes.append(("strength", "strength"))
            for axis, shown in axes:
                listed = ", ".join("off" if v is None else f"{v:g}" for v in values[axis])
                if axis == "mu" and mu_ignored and any(v is not None for v in values[axis]):
                    listed += "  [ignored: this checkpoint takes no Mu]"
                print(f"  {shown:<7}: {listed}")
            if not seed_list:
                print(f"  seeds  : {args.grid_seeds} from {seed}")
            count = len(seed_list) or args.grid_seeds
            summary = p.grid.describe(
                values, count, listed=bool(seed_list),
                prompt_mode=args.grid_prompt_mode, batch=request.num_images,
            )
            print(
                f"grid     : {summary}"
                f" = {len(cells)} cell(s)"
            )
        if skipped:
            print(f"resume   : {skipped} cell(s) already rendered, skipping")
        # Cells that would render the very same image as an earlier one, as
        # the pipeline will run them - the same count the browser's preview
        # shows, and the reason to fix the grid before the night, not after.
        duplicates = p.grid.duplicate_count(cells, backend.applied)
        if duplicates:
            print(
                f"WARNING  : {duplicates} of {total_images} image(s) would be identical to "
                "an earlier one - an axis this checkpoint ignores (a negative-prompt "
                "variable, a CFG at or below the threshold, a Mu where it takes none), "
                "or strengths selecting the same denoising start"
            )
        print(
            f"output   : {total_images} image(s) - {len(cells)} run(s) x "
            f"{1 if tiled_refine is not None or args.grid_prompt_mode == 'random' else request.num_images}"
            f" -> {p.settings.outputs_dir}"
        )
        # The same estimate the browser's preview shows, from recent images at
        # this size on this checkpoint - the one number that decides whether a
        # night's grid is a night's grid. Only from an existing gallery: the
        # lookup would otherwise write the schema into a new file, which a
        # --dry-run promises not to do.
        if p.settings.db_path.exists():
            priced = cells if spec is None else then_refine.execution_units(cells, spec)
            prices, need = p.gallery_reports.execution_estimates(priced, p.settings.model_id)
            seconds = p.gallery_reports.estimate_seconds(priced, None, by_size=prices)
            if seconds is not None:
                print(f"estimate : about {_gen()._duration(seconds)} of generation, plus the load")
            # And the disk, which is the other thing a night can run out of:
            # a full volume dies at the first save, and per the cell rule
            # takes every remaining cell with it.
            if need is not None:
                import shutil

                try:
                    free = shutil.disk_usage(p.settings.outputs_dir).free
                except OSError:
                    free = None
                line = f"disk     : about {p.gallery_reports.human_bytes(need)} of PNGs"
                if free is not None:
                    line += f"; {p.gallery_reports.human_bytes(free)} free"
                    if need > free:
                        line += "  [NOT ENOUGH]"
                print(line)
        print()

    # To stderr: `--quiet > paths.txt` promises stdout holds nothing but paths.
    if args.dry_run:
        print("Dry run - nothing generated.", file=sys.stderr)
        return 0

    if not cells:
        print("Nothing to do: every cell is already in the gallery.", file=sys.stderr)
        return 0

    # After the dry run: a dry run promises to touch nothing, the network
    # included. Its own exit code, since the README pins the other four.
    if not args.ignore_server:
        from backend.server_probe import PasscodeRefused

        try:
            holder = _gen()._server_holds_gpu(p.settings.host, p.settings.port)
        except PasscodeRefused as refused:
            # Its own words, never a server that is down or one that is idle.
            print(
                f"The server at {p.settings.host}:{p.settings.port} {refused.reason}, so whether it holds "
                f"a checkpoint on the GPU could not be asked. {refused.fix} Or pass --ignore-server.",
                file=sys.stderr,
            )
            return 4
        if holder is not None:
            print(
                f"A server at {p.settings.host}:{p.settings.port} holds {holder} on the GPU; "
                "loading a second copy here would run out of memory. Unload it (the Unload "
                "button, or POST /api/model/unload), stop it, use --via-server to queue on it, or pass --ignore-server.",
                file=sys.stderr,
            )
            return 4

    p.storage.init_db()
    # An outpaint's mask, built and stored before the load (never under
    # --dry-run, which returned above): the cells then read it like any
    # stored mask. No `mask_holds` rows - this process runs them straight
    # after, and the store restarts the settle window that keeps a sweep off.
    if any(cell.request.outpaint is not None for cell in cells):
        try:
            cells = p.storage.stamp_outpaints(cells)
        except p.gallery_lock.GalleryBusy as exc:
            print(f"--outpaint: the outpaint's mask could not be stored: {exc}", file=sys.stderr)
            return 2
        except OSError as exc:
            print(f"--outpaint: the outpaint's mask could not be written: {exc.strerror or exc}", file=sys.stderr)
            return 2
    # Every image of this invocation carries it, so a CLI grid groups in the
    # gallery exactly as a browser one does.
    job_id = uuid.uuid4().hex[:12]
    # This process renders its own status line; the engine's bar would share the
    # line with it and win.
    backend.set_console_progress(False)

    stop = False
    loading = True

    def _on_sigint(_signum, _frame) -> None:
        nonlocal stop
        # During the load there is no step to finish and nothing worth keeping:
        # the first Ctrl-C ends it outright rather than promising to stop "at
        # the end of this step" and then waiting out the download.
        if stop or loading:
            raise KeyboardInterrupt
        stop = True
        print("\ncancelling at the end of this step (Ctrl-C again to force)...", file=sys.stderr)

    signal.signal(signal.SIGINT, _on_sigint)

    # A PC that suspends when idle sees no input during a long run; under
    # --via-server the server holds it instead.
    if getattr(p.settings, "keep_awake", True):
        awake.enter_context(keep_awake.hold_while("AuraDream is rendering from the command line"))
    if not args.quiet:
        print("loading weights (minutes on a cold cache)...", flush=True)
    load_started = _gen().time.perf_counter()
    try:
        backend.load()
    except KeyboardInterrupt:
        print("\nInterrupted during load; nothing generated.", file=sys.stderr)
        return 130
    except Exception as exc:  # noqa: BLE001 - the CLI reports, it does not crash
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    loading = False
    try:
        for cell in cells:
            backend.check_refine_supported(cell.request)
        if spec is not None:
            backend.check_refine_supported(then_refine.stand_in(cells[0].request, spec))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        backend.unload()
        return 2
    if not args.quiet:
        info = backend.describe()
        device = info.get("device_name") or p.settings.device
        print(f"ready in {_gen()._duration(_gen().time.perf_counter() - load_started)} on {device}\n")

    run_index = 0
    saved = 0
    failed = 0
    consecutive = 0
    total_units = len(cells) + (sum(c.request.num_images for c in cells) if spec is not None else 0)
    # Then refine's passes failed in a row, apart from the cells', as the
    # server's worker counts them.
    pass_streak = 0
    out_of_time = False
    # The pixel hashes of what landed: the summary says how many *different*
    # pictures a night made, which is the number an ignored axis shows up in.
    distinct: set[str] = set()
    deadline = load_started + args.budget * 60 if args.budget else None
    sweep_started = _gen().time.perf_counter()
    # A redrawn status line is for a terminal. Redirected to a log - which is
    # what an overnight sweep does - it is thousands of lines of noise, so there
    # the run announces itself once and says nothing more until it lands.
    live = sys.stdout.isatty() and not args.quiet

    def on_progress(step: int, total: int) -> None:
        if live:
            print(f"\r  run {run_index}/{len(cells)}  step {step}/{total}", end="", flush=True)

    def should_cancel() -> bool:
        return stop

    try:
        for index, cell in enumerate(cells):
            if stop:
                break
            # "Start no cell after": the same rule the server's loop follows.
            if deadline is not None and _gen().time.perf_counter() > deadline:
                out_of_time = True
                print(
                    f"  time budget of {args.budget:g} min reached before run "
                    f"{index + 1}/{len(cells)}; --resume continues it",
                    file=sys.stderr,
                )
                break
            run_seed = cell.seed
            run_index = index + 1
            # Every cell names its settings in a log - which is what an overnight
            # grid writes to - so a night that ends badly still says what it got
            # through and at which values.
            if not args.quiet and not live:
                varied = f"  {cell.label}" if cell.label else ""
                print(f"  run {run_index}/{len(cells)}  seed {run_seed}{varied}", flush=True)

            started = _gen().time.perf_counter()
            try:
                # As the server's worker does: a mask lost since the checks
                # fails this cell in words, before the backend reads it.
                if cell.request.refine is not None and cell.request.mask is not None:
                    try:
                        p.storage.mask_path(cell.request.mask)
                    except ValueError as exc:
                        if cell.request.outpaint is None:
                            raise
                        raise ValueError(
                            "the outpaint's mask has gone from this gallery; run it again"
                        ) from exc
                images = backend.generate(
                    cell.request,
                    seed=run_seed,
                    on_progress=on_progress,
                    should_cancel=should_cancel,
                )
            except p.Cancelled:
                if not args.quiet:
                    label = f"  run {run_index}/{len(cells)} cancelled"
                    print(("\r" + label + " " * 16) if live else label)
                break
            except Exception as exc:  # noqa: BLE001 - one cell's failure, not the night's
                # The same rule as the server's job loop: skip the cell and go
                # on, up to a few in a row or a third of the run, so a transient
                # OOM at 2am costs one image rather than every cell after it.
                failed += 1
                consecutive += 1
                if live:
                    print("\r" + " " * 40 + "\r", end="")
                print(
                    f"  run {run_index}/{len(cells)} failed: {type(exc).__name__}: {exc}",
                    file=sys.stderr,
                )
                if p.jobs.JobManager._too_many_failures(consecutive, failed, total_units):
                    raise
                continue
            consecutive = 0
            elapsed_ms = int((_gen().time.perf_counter() - started) * 1000)
            if live:
                print("\r" + " " * 40 + "\r", end="")
            # What ran, not what was asked - the same rule the server follows.
            ran = backend.applied(cell.request)
            # The call's peak, whole on every image of the batch, as the server saves it.
            peak = backend.last_peak()

            written = []
            for offset, image in enumerate(images):
                # Each image in a batch gets its own reproducible seed, wrapped
                # with the same helper the generator uses so the recorded seed
                # and the seed actually drawn cannot disagree.
                record = _gen()._save_held(
                    p,
                    should_cancel,
                    f"run {run_index}/{len(cells)}'s image was not saved; --resume continues it",
                    image,
                    ran,
                    seed=wrap_seed(run_seed + offset),
                    duration_ms=elapsed_ms // max(len(images), 1),
                    model_id=p.settings.model_id,
                    job_id=job_id,
                    run_id=run_id,
                    quantization=p.settings.quantization,
                    variables=cell.variables,
                    batch=cell.request.num_images,
                    peak=peak,
                    mask_region=backend.last_mask_crop(),
                )
                if record is None:
                    # Stopped on a full disk: the loop's `stop` check ends it.
                    break
                saved += 1
                written.append(record)
                if record.content_hash:
                    distinct.add(record.content_hash)
                print(
                    f"{p.settings.outputs_dir / record.filename}  seed {record.seed}", flush=True
                )
            if spec is not None:
                made, failed_passes, pass_streak = _gen()._then_refine_passes(
                    p, backend, written, spec, pass_run, job_id, on_progress, should_cancel, pass_streak,
                    quiet=args.quiet, live=live, total_failed=failed, total_units=total_units,
                )
                saved += len(made)
                failed += failed_passes
                distinct.update(r.content_hash for r in made if r.content_hash)
    except KeyboardInterrupt:
        print("\nForced stop.", file=sys.stderr)
    except Exception as exc:  # noqa: BLE001 - the CLI reports, it does not crash
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    finally:
        backend.unload()

    if not args.quiet:
        print(
            f"\n{saved}/{total_images} image(s) in "
            f"{_gen()._duration(_gen().time.perf_counter() - sweep_started)}."
            + (f" Only {len(distinct)} distinct." if saved > 1 and len(distinct) < saved else "")
            + (f" {failed} cell(s) failed and were skipped." if failed else "")
            + (" Stopped at the time budget." if out_of_time else "")
        )
    if failed:
        return 1
    # A budget stop is a cancel by the clock: the same code, since the same
    # thing is true - fewer images than asked, and a resume finishes them.
    return 130 if saved < total_images else 0
