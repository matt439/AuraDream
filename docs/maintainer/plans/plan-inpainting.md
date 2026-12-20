# Plan: inpainting and regional edit

**Card follow-up, 2026-11-18:** bounded native dev/schnell fp8/model
inpaint/outpaint, the dev LoRA and source/result seam numbers, and Krea
model-offload/Z-Image-family masked-area crops are measured in
[verified.md](../../verified.md#windows-follow-up-measurements-2026-11-18).
These existing-recipe trials do not choose a new preferred strength or
qualify Nunchaku. Its independent [WSL dev/schnell follow-up](../../verified.md#flux1-dev-and-schnell-under-wsl-production-http-2026-11-18)
measured the remaining `CARD#3` slices. The dated historical plan below is retained.
Masks and masked-area crops use the version selected by the
[gallery bundle rules](../../rules.md#image-storage-and-gallery-bundles).

**Status, 2026-10-13: phases 1 and 2 are built** on `feat-inpainting`, for
the six SDXL checkpoints and Z-Image Turbo, Z-Image and Z-Anime; phase 0
was not run, and nothing has been measured on the card (`docs/verified.md`,
Inpaint). **2026-10-17:** the card measured WAI v17, Animagine XL 4.0 and
Z-Anime (`verified.md`, Inpaint and Outpaint), and phase 3's parts that need
no card are built (Phases, below). The user's answers to the open questions
at the end:

1. A dialog of its own: `web/inpaint.js`, `web/inpaint-mask.js`,
   `web/styles/inpaint.css`.
2. Embed: each result carries the mask's PNG in `auradream-mask`.
3. SDXL and Z-Image together. FLUX.1, FLUX.2 [klein] and Qwen-Image are
   deferred: their profiles say `inpaint_supported: False` and
   `inpaint_deferred`, `model_defaults.INPAINT_DEFERRED` names their
   pipelines, and the backend refuses an inpaint there though the class
   exists. FLUX.1 was enabled 2026-10-19, starting at 0.95 (phase 3).
4. Always composite; `"mask_blend": "overlay"` in the chunk, no option.
5. Mask carry shipped in manifest version 1.
6. Swept with Empty bin, a permanent delete and `clear`, once no row (live
   or binned) and no live job names the mask and it is past the settle
   window.
7. Outpainting first: planned in `docs/maintainer/plans/plan-outpainting.md` and built.
   FLUX.1 Fill [dev], answered 2026-10-17: deferred behind FLUX.1
   inpainting on Krea dev (`INP#3`). Fill is decided once those inpaints
   have been seen on the card; if they disappoint, Fill comes as its own
   inpaint-only catalogue checkpoint, never a hidden engine behind another.
   Seen 2026-10-19: at 0.95 they drew what was asked. Deferred 2026-10-20
   behind FLUX.1 outpaint on the card (TODO `CARD#2`), where Fill's
   advantage would show: seams or a mismatched fill there bring Fill back,
   outpaints that join cleanly close it (TODO `INP#8`). Closed 2026-10-21:
   FLUX.1 Krea dev's 16:9 outpaint joined cleanly on the card
   (`docs/verified.md`, Outpaint, "FLUX.1 Krea dev"), so Fill is not
   built; seams seen in use would reopen it.

Built differently from the text below: the mask's hash covers its size as
well as its levels (`storage.mask_hash`: `"L WxH\n"` then the bytes), since an all-white
mask at two sizes is the same levels; the starting strength is the class's
signature default with no `inpaint_strength` profile key (the published
`inpaint_strength` is the class's default; a request without a strength
starts there too, through the profile's `inpaint_family`), except where a
profile measured its own `inpaint_start` (FLUX.1's 0.95, 2026-10-19); references are
dropped on an inpaint (SDXL's and Z-Image's classes take none); the class
is handed the painted mask widened to whole latent cells
(`refine.pipeline_mask`) while the composite blends by the painted levels;
a live job's masks are held in a `mask_holds` table every process's sweep
reads, not only in the server's memory; the smokes run on ports 7905 and
7906, not 7904 and 7905 (7904 is `smoke-png-settings`'). FLUX.1 was
enabled 2026-10-19 (phase 3's last part). Phase 6, only the masked area,
was built 2026-11-03 as the app's own crop rather than the class's
`padding_mask_crop` (Phases, below); remaining: phases 4 and 5. The
facts list's mask outline over the source's thumbnail is built (2026-10-17).
`docs/design-notes.md` ("Inpainting") and `docs/rules.md`
describe what was built.

A design plan for F6 in `docs/maintainer/reviews/review-2026-10-12.md`, written 2026-10-12 against
main at 586b941. Nothing was built then. Every statement about the installed
libraries was read from diffusers 0.40 in `.venv` (the files are named where
it matters); every statement about the app was read from the code and from
`docs/design-notes.md`, `docs/rules.md` and `docs/verified.md`. What only the
card can say is listed as an open measurement, not guessed.

## What it is

Inpainting re-denoises the part of a gallery image under a painted mask and
keeps the rest. In this app it is a refine pass with a mask: the same source
(a gallery id), the same strength, the same prompt, seed and settings, run
through the inpaint class diffusers ships beside the loaded pipeline instead
of its image-to-image class. Everything the refine pass already solved - the
source as an id, one call per image, the sibling built over the loaded
components, the schedule index a strength names, the source deleted or binned
mid-pass, the size guard - is reused. What is new is the mask: a picture the
user paints, which has to become part of the reproduction set as completely
as the source already is.

Out of scope for this plan: outpainting (it changes the source's size, see
"Later"), FLUX.1 Fill [dev] and other inpaint-only checkpoints, ControlNet
inpainting, and importing outside pictures (U61 part B, covered under
"Relation to Refine and to U61 B").

## The installed pipelines

`diffusers/__init__.py` exports an inpaint class for five of the catalogue's
families, each named by the library's own pattern `{Base}InpaintPipeline` -
the same naming `refine.sibling` already relies on for `Img2Img`. A script
over `inspect.signature` of each class (run 2026-10-12 against the `.venv`)
found:

- every one takes `image`, `mask_image`, `strength`, `generator` and
  `callback_on_step_end`, so each meets `load()`'s rule and `refine.REQUIRED`;
- every argument in `refine.CARRIED` that the text-to-image class takes, the
  inpaint class takes too (no `negative_prompt`, `true_cfg_scale` or `sigmas`
  would be dropped by the backend's drop loop);
- every inpaint `__init__` takes the same components as its text-to-image
  class. The one difference is SDXL's `requires_aesthetics_score`, a config
  flag with a default, which `refine.build` already fills from the config or
  leaves at its default. So `refine.build` constructs each over the loaded
  components with no new weights, and `from_pipe` stays avoided for the
  reason the refine notes give (it ends in `.to(dtype=...)` over modules the
  loaded pipeline still uses).

| Family (catalogue entries) | Text-to-image class | Inpaint class | New weights | `strength` default in the class | `padding_mask_crop` | VAE encode of the source |
| --- | --- | --- | --- | --- | --- | --- |
| FLUX.1 (Krea dev, dev, schnell) | `FluxPipeline` | `FluxInpaintPipeline` | none | 0.6 | yes | sampled, per generator in a list |
| SDXL (Animagine, Kohaku, Illustrious, WAI, RouWei, NoobAI) | `StableDiffusionXLPipeline` | `StableDiffusionXLInpaintPipeline` | none | 0.9999 | yes | sampled, per generator in a list |
| Z-Image (Turbo, undistilled, Z-Anime) | `ZImagePipeline` | `ZImageInpaintPipeline` | none | 1.0 | no | sampled, per generator in a list |
| Qwen-Image | `QwenImagePipeline` | `QwenImageInpaintPipeline` | none | 0.6 | yes | sampled, per generator in a list |
| FLUX.2 [klein] (4B, 9B, base 4B, base 9B) | `Flux2KleinPipeline` | `Flux2KleinInpaintPipeline` | none | 0.8 | yes | `sample_mode="argmax"`, deterministic |
| Krea 2 Turbo / Raw, ERNIE-Image, NetaYume (Lumina 2), Anima, NewBie | - | none exported | - | - | - | - |

FLUX.1 Fill [dev] is `FluxFillPipeline`: a separate checkpoint (the review
records it as about 23 GB), whose call has no `negative_prompt` or
`true_cfg_scale` and which cannot render text-to-image at all, so it cannot be
a catalogue entry under the current model, where every checkpoint renders
from a prompt. It stays out (see "Later"). `QwenImageEditInpaintPipeline`
needs the Qwen-Image-Edit weights and is likewise out.

### Mask semantics, as the classes implement them

- **White is repainted, black is kept.** Each class's docstring says so
  ("White pixels in the mask are repainted while black pixels are
  preserved"), and a PIL mask is converted to one luminance channel.
- **The mask is binarised before it reaches the latents.** Every class
  builds its `mask_processor` with `do_binarize=True`
  (`VaeImageProcessor.binarize`: below 0.5 to 0, the rest to 1), then
  resizes it to the latent grid. A soft (feathered) edge therefore does
  nothing inside the denoise; it matters only where the decoded image is
  composited back over the source.
- **The kept region is re-imposed every step**, not once: after each
  scheduler step the loop writes `latents = (1 - init_mask) *
  init_latents_proper + init_mask * latents`, where `init_latents_proper` is
  the source's latents noised to the next timestep (`scheduler.scale_noise`
  on the flow classes, `add_noise` on SDXL). The FLUX.1 loop marks this
  "for 64 channel transformer only": the base checkpoints here are that
  case, not a dedicated inpainting transformer.
- **SDXL's class branches on the UNet's input channels** (`num_channels_unet`
  4 or 9). Every catalogued SDXL checkpoint is a 4-channel base UNet, so it
  takes the per-step blend path, as the FLUX.1, Z-Image and Qwen-Image
  classes do.
- **klein conditions on the source as well as blending it.** Its call
  appends the encoded source to the reference latents (`ref_images =
  [image_latents_encoded]`, then `image_reference` if given) and
  concatenates them onto the sequence every step, as its text-to-image call
  does with references. It takes **one** `image_reference`
  (`image_reference[0]` where a list is given), where the text-to-image call
  takes up to `MAX_REFERENCES`.
- **The unkept region still goes through the VAE.** Only with
  `padding_mask_crop` does a class paste the result back over the original
  (`image_processor.apply_overlay`, which uses the mask's grey levels as the
  alpha, so a feathered edge does blend there). Without it the whole picture
  is decoded from latents, and the "kept" area is the VAE's round trip of
  the source, not its pixels.
- **`padding_mask_crop`** crops the source and the mask to the masked area's
  bounding box (grown to the request's aspect and by the padding), denoises
  that crop at the request's `width` x `height`, and pastes it back at the
  source's size (`get_crop_region`, `apply_overlay`). Z-Image's class has no
  such parameter. The app never passes it: phase 6, as built, crops in the
  app instead (Phases, below).
- **Strength and steps round as the image-to-image classes do.** SDXL's
  inpaint `get_timesteps` (with no `denoising_start`) runs
  `int(steps * strength)` steps; FLUX.1's, Qwen-Image's, Z-Image's and
  klein's floor the steps skipped. `refine.start_index` and `steps_run`
  already encode both, keyed off the profile.

### What the authors say about it

The rule for guides holds: cite the checkpoint's authors or say nothing. On
2026-10-12 the model cards were read for inpainting or masks:

- FLUX.2 [klein] 4B: "supports text-to-image, image editing, and
  multi-reference"; nothing on masks or inpainting.
- Qwen-Image: "precise image editing"; nothing on masks or inpainting.
- Z-Image-Turbo: names Z-Image-Edit, "a variant fine-tuned on Z-Image
  specifically for image editing tasks", as not yet released; nothing on
  masks or inpainting.
- The SDXL finetunes' and FLUX.1 base checkpoints' guides in `guides.py`
  say nothing about inpainting (no match for inpaint, outpaint or mask in
  `backend/` or the guides).
- FLUX.1 Fill [dev], the one card that is about filling ("capable of
  filling areas in existing images based on a text description"), lists
  "There may be slight-color shifts in areas that are not filled in" and
  "Filling in complex textures may produce lines at the edges of the
  filled-area." That is a different checkpoint; it is quoted here only as
  the closest author statement about the VAE round trip and the seam, and
  it must not be put in another checkpoint's guide.

So no catalogue checkpoint's author documents mask inpainting with its base
weights. Anything the app says about how well it works, or how to word an
inpaint prompt, is the card's measurement or `heuristic`, never a guide
sentence.

## Which checkpoints get it

The capability is the installed library's answer, as the refine pass's is:
`refine.sibling(pipeline, kind)` with `kind` either `"Img2Img"` or
`"Inpaint"`, under the same exact-export rule (only a class diffusers itself
exports under the pipeline's name), and an inpaint `REQUIRED` that adds
`mask_image`. With diffusers 0.40 that is FLUX.1 (Krea dev, dev, schnell),
the six SDXL checkpoints, Z-Image Turbo, Z-Image and Z-Anime, Qwen-Image and
the four klein checkpoints; and not Krea 2, ERNIE-Image, NetaYume, Anima or
NewBie. A profile carries `inpaint_supported` as its guess before a load,
`describe()` answers from the class after it, `/api/status` merges the two
and says whether the answer is settled (`inpaint_settled`), exactly as
`refine_supported` / `refine_settled` do, and a test holds every guess to the
installed diffusers.

klein matters most: it has no `Img2Img` sibling, so it has no refine pass,
and inpainting would be its first way to change part of an image.

The capability check has to split on the mask everywhere the code asks
"can this pipeline run a pass from a source": `submission.unusable_input`
(`refine_unavailable`), `applied()`, `refine.start_index` (which returns None
unless the profile's `refine_supported` - false on klein) and the page's
greying of ⤢. With a mask the question is `inpaint_supported`, without one
`refine_supported`.

## Memory and offload on 16 GB

What `verified.md` already says that bears on this:

- Sharing the loaded weights does not mean the same peak. With model
  offload a refine pass keeps the VAE resident beside the denoiser after the
  source's encode; WAI and FLUX.1 peaked about 0.16 GiB above a direct
  render of the same size.
- FLUX.1 Krea dev at fp8 sits near the top of the card at 1 MP (14,615-14,950
  MiB whole-card mid-denoise, the desktop included) and a 1.5x refine to
  2.4 MP reached 15,278 MiB whole-card, "within a gigabyte of the card's
  top"; 4.2 MP spilled.
- SDXL refines ran at 3.7-5.5 GiB allocated up to 8.4 MP; Z-Anime at 8.10 /
  10.58 GiB at 2.4 MP; Qwen-Image fits only as the NVFP4 re-upload under WSL,
  11.75 GiB at 1 MP.
- klein 4B at fp8 has a time but no peak recorded; references cost no
  measurable time under offload (10.2 s, 9.2 / 8.2 s with one, 11.3 s with
  two).

What inpainting adds, from the source read above: a second VAE encode per
image (the masked image, in `prepare_mask_latents`, on FLUX.1, Z-Image,
Qwen-Image and SDXL), the mask tensors at latent resolution, and on klein the
source's tokens on the sequence every step (the sequence at least doubles,
and with a reference triples). An inpaint runs at the source's own size
(below), so its pixels are those of the source, which may be a refine output
up to the refine guard's 8.4 MP.

Nothing about inpaint memory is known until it is measured. Open
measurements, each at fp8 with model offload on Windows unless named, one
size per run and stopping at the first that fills the card (the standing
rule for this card):

1. SDXL (WAI, then one of Animagine / NoobAI): 1 MP and the largest refine
   row (2560x3360) - allocated / reserved / whole-card, time per step.
2. FLUX.1 Krea dev: 1 MP. Whether the second VAE encode pushes it from
   15,278 MiB into a spill; if it does, inpaint on FLUX.1 needs
   `padding_mask_crop` at a smaller working size from the start. (It did
   not: Krea dev fit at 1 MP, 2026-10-19. Phase 6 later built the working
   size as the app's own crop.)
3. Z-Image Turbo and Z-Anime: 1 MP and 2.4 MP.
4. klein 4B: 1 MP with no reference and with one (the sequence doubles and
   triples). klein 9B at 1 MP.
5. Qwen-Image under NVFP4 / WSL: 1 MP - first whether the inpaint class over
   a Nunchaku transformer runs at all.
6. For each: the device after a pass reads what it reads after a
   text-to-image call (the loaded pipeline's `maybe_free_model_hooks`
   resets the chain, as `_refine` does now).

The profile then gets an `inpaint_measured` row where it differs from
`refine_measured`, and the dialog's tight line uses it as the Refine dialog
uses `refine_tight_pixels`. (2026-10-17: none differs - the SDXL inpaint
rows match their refine rows and Z-Anime's inpaint fills the card at its
`refine_measured` 1536x1536 - so no profile has one; Phases, phase 3.)

## The reproduction set

### The mask is a stored picture with an identity, never a path

A mask is a PNG the server stores and names by the SHA-256 of its decoded
pixels, all 64 hex digits - not the 16-digit `content_hash`, which the
bundle rules already refuse as an identity. Its canonical form is mode `L`,
exactly the source's width and height, 0 to 255, white repainted; the brush,
eraser, feather and invert are baked into those levels in the browser, so
the hash is the whole of what the user painted and there is no separate
blur or invert setting to record.

- **Storage.** `outputs_dir/masks/<hash>.png`, written as `.png.part` and
  renamed after its row commits, as `save_image` does. A `masks` table
  (`hash` primary key, `width`, `height`, `created_at`) created by
  `CREATE TABLE IF NOT EXISTS` on every connection beside `_migrate`, since
  a database file can be replaced under a running server.
- **Never a path.** The request carries the hash, validated as
  `^[0-9a-f]{64}$` and resolved through the table by one function
  (`storage.mask_path`, the counterpart of `reference_paths`), which names an
  unknown hash and a missing file. Nothing joins request text onto a
  directory.
- **Content-addressed, so no remapping.** Unlike a source id, a mask hash
  means the same thing in every gallery: a bundle merge or a reindex never
  renumbers it, and two identical masks are one file.
- **Masks are not gallery images.** They have no row in `images`, no
  thumbnail, no card, no star, no bin state, and they can never be a
  reference or a source. This keeps U61 B's problem (an imported picture
  becoming a row that is no render) out of this feature.

### The row and the chunk

- `images.mask TEXT` (the hash), through a `_migrate` entry, `_COLUMNS`,
  both explicit dicts (`save_image` and `storage.index_file`) and
  `_row_to_record`, which reads unguarded. `ImageRecord.mask`.
- The source stays `refine` and the strength `strength`: an inpaint is a
  refine pass with a mask. That keeps every piece of source machinery
  working unchanged - `refine_missing` / `refine_binned`, the merge's id
  remap, `refine_source` provenance, the lightbox's Against-source compare,
  the passes row, `refine:` in search. Labels read "inpaint of #N @ 0.6"
  where `mask` is set.
- The `auradream` chunk gains `mask` (the hash) and `mask_source`
  (`filename`, the full hash, `width`, `height`), null together on every
  other row, as `refine` / `refine_source` are. The A1111 block gains
  `, Inpaint mask: <first 16 hex>` after `Denoising strength` and `Refine`.
- **Recommended: the mask's own PNG bytes travel inside the result's PNG**,
  base64 in a separate text chunk (`auradream-mask`), so the PNG
  alone reproduces the image and a PNG-only reindex can recreate a mask file
  that was lost. A mostly-black `L` PNG is small next to the image; its size
  at 1 MP and 8 MP is an open measurement. The bundle code's identity
  comparison (pixel-deciding chunks, decoded identity) must be checked to
  ignore a text chunk, which it should, since the `auradream` chunk is
  already one. This is an open question for the user.

### CellKey and run_id

`mask` becomes the fifth optional extension of `CellKey`, after refine:
(prompt, negative, steps, CFG, mu, true CFG, references, LoRA, refine, mask,
seed), `grid.mask_key(hash)` spelled once and built from a request in `grid`
and from the column in `storage.completed_cells`; `_KEY_EXTENSIONS` becomes 5.
`run_id` drops trailing None extensions, so every existing run id, refine
runs included, is unchanged - pinned in `tests/test_conditioning.py` beside
the existing pins.

One concrete hazard: `grid.duplicate_count` rebuilds a refine key as
`(*key[:8], f"{refine}@step:{start}", key[9])`, which assumes the seed is
element 9. With the mask at 9 that line would drop the mask and compare two
different masks as duplicates. It becomes `(*key[:8], ..., *key[9:])`.

### applied()

`GenerateRequest.applied()` stays the one normalisation:

- it takes `inpaint_supported` beside `refine_supported`;
- a mask without a source is dropped (a mask is not a setting without the
  image it covers, as a strength is not);
- with a mask, the source survives only where `inpaint_supported`; without
  one, only where `refine_supported` (today's rule). Where the source goes,
  the mask goes with it and the strength returns to its default;
- references: today a refine pass drops them (the sibling's `image` is the
  source). On an inpaint they survive only where the inpaint call takes
  `image_reference` (klein), and only one; more than one is refused at
  submit rather than truncated here, since a dropped reference renders
  something that looks like a success.

### Bundles, reindex, the bin, clear and lineage

- **Bundles.** The inventory gains `(outputs/"masks", "masks/", {".png"})`
  as its own top-level prefix. The export carries the `masks` table with
  the database. The import verifies each mask member as it verifies an
  image (hash of decoded pixels must equal its name, mode `L`, size equals
  its table row), merges `masks` rows by hash (an identical row is the same
  mask; one hash with another size is refused), and installs mask files
  that are not present. Recommended: the manifest stays `version: 1`. An
  older build skips members outside `images/` (the install loop's
  `if not member.startswith("images/"): continue`) and keeps the `mask`
  column through the unlisted-column fallback, so it imports the images and
  their recorded hashes and only cannot re-run them; raising the version
  would make every newer bundle unreadable to it. A row naming a mask the
  bundle does not carry keeps its hash (it still says what ran) and is
  counted as `masks_missing` in the result; Re-render of it is refused
  "the mask of #N is missing".
- **Reindex.** `--database` carries the `masks` table and the column.
  PNG-only recovery rebuilds `masks` rows from `masks/*.png` (a file whose
  pixel hash is not its name is ignored and counted), and from the embedded
  chunk where the file is gone. A result whose mask cannot be found keeps
  its hash, counted as unresolved, as `refine_source` mismatches are.
- **The recycle bin and deletes.** Binning a result changes nothing about
  its mask (a binned row is still "what was made", and a Restore must find
  the mask). A mask is removed only when no row, binned or live, names it,
  and no job queued or running names it, and it is older than the
  settle window (`PARTIAL_SETTLE_SECONDS`): uploaded masks wait unused while
  a dialog is open, and a queued cell's mask is in no row yet. The sweep
  runs where PNGs are already removed - Empty recycle bin, `DELETE
  /api/images/{id}`, `clear` - and asks `jobs` for the hashes in flight
  under the same reservation.
- **clear.** A whole `clear` removes `masks/` and the table with the rest.
  `clear --where` removes rows, then sweeps masks as above. The orphan sweep
  treats a `masks/*.png` with no table row as an orphan after the settle
  window, as it treats untracked PNGs.
- **Lineage and gallery actions.** Records carry `mask`, so
  `grid.cell_from_record` carries it with the source and strength:
  Re-render and More seeds run the same region again (More seeds' next
  seeds over the same mask), and Swap tags rewrites the prompt over the same
  mask, which is a natural regional edit. Mass refine makes the record
  itself the new source and drops the mask, which belongs to the old
  source's pixels. Reuse opens the inpaint dialog on the source with the
  mask loaded (`GET /api/masks/{hash}`).

## Request schema

- `GenerateRequest.mask: str | None`, pattern `^[0-9a-f]{64}$`, after
  `strength`. A validator refuses a mask without `refine` in words
  ("a mask needs the image it covers").
- **An inpaint runs at its source's size.** The mask is painted on the
  source's pixels; a reframing would have to crop the mask too, and the
  scale buttons belong to the Refine dialog. Checked at submit
  (`submission.unusable_input`, kind `mask`), with the database: the source
  exists and is live, the mask exists, mask size equals source size equals
  request size. Denoising only the masked area at its own working size is
  phase 6 (built 2026-11-03, `mask_crop`); the request's size stays the
  source's there too.
- **Strength.** The same field and the same `_a_fraction` refusal. Its
  starting value has no author source, so the profile gets an
  `inpaint_strength` key only once measured (open measurement below); until
  then the starting value is the inpaint class's own signature default,
  read with `inspect` at load (0.6 FLUX.1 and Qwen-Image, 0.9999 SDXL, 1.0
  Z-Image, 0.8 klein) and labelled in the tip as the library's default, not
  the checkpoint's. (2026-10-17: measured as the right start on WAI v17,
  Animagine XL 4.0 and Z-Anime, so no key; those profiles carry
  `inpaint_strength_measured` instead - Phases, phase 3.)
  `check_refine_steps` applies unchanged (SDXL raises below one step).
- **Budget.** `check_budget` holds an inpaint to the refine pass's own
  pixels, as a pass is held now.
- **A mask that paints nothing is refused** at upload ("nothing is masked");
  an all-white mask is allowed and the dialog says it repaints the whole
  picture, which is a refine at that strength.
- **The upload route.** `POST /api/masks` takes a PNG body and the source's
  gallery id. It decodes with Pillow under a pixel cap (the refine guard's
  `refine_max_pixels`), converts to `L`, refuses a size other than the
  source's, refuses an empty mask, writes the file and the row, and answers
  the hash; the same picture answers the same hash. `GET /api/masks/{hash}`
  serves it for Reuse and the lightbox's mask outline. Both are model-free
  and take the gallery reservation as other storage writes do.
- **CLI.** `generate.py --mask FILE` beside `--refine ID`: the CLI is the
  user's own process, so a path is fine there; it stores the mask through
  the same function and records the hash. `--from-image` carries `mask` from
  the chunk. The deliberate copies in `jobs.submit` and `generate.py` stay
  equal under `tests/test_cli.py`.

## Grid and comparison

A mask is fixed across a job; it is not an axis. Everything else that is an
axis over a refine pass is an axis over an inpaint: the Strength box holding
a list or a range is `GridRequest.strength_axis` over one source and one
mask, the seed axis is Versions, and a prompt variable runs several prompts
over one region. Each cell's `CellKey` carries the mask, so resume, the
duplicate count and `run_id` treat two masks as two runs. The contact sheet
needs nothing new; a cell label can stay the strength or seed it varies.

The panel's prompt comparison never sends a source (`collect()` sends
`refine: null`), so it never runs an inpaint. A mask axis (several masks on
one sheet) is not planned; it would be a list-valued extension with its own
key rules.

## Backend and jobs

- `DiffusersBackend` gains `_inpaint_class`, `_inpaint_pipe`,
  `_inpaint_params` beside the refine ones, built on the first inpaint by
  `refine.build`, kept, and dropped on `unload` / `try_unload`.
  `describe()` reports `inpaint_supported`.
- `generate()` picks the runner by the request: a mask means the inpaint
  sibling, a source without one the image-to-image sibling. It hands the
  inpaint call `image` (the source, decoded and closed as now),
  `mask_image` (the stored `L` mask), `strength`, and on klein
  `image_reference` (one gallery reference). The source is not resized:
  the size is already the source's.
- **One call per image**, through `_refine`'s loop: FLUX.1, SDXL, Z-Image
  and Qwen-Image sample the source's VAE encoding per generator, and one
  call with one generator draws the sample and the noise from one stream,
  which is what makes image *i* of a batch a solo run of its seed. The
  `finally` that calls the loaded pipeline's `maybe_free_model_hooks`
  applies unchanged.
- **The composite.** After each decode, the backend pastes the result over
  the source with the stored mask as alpha, through the library's own
  `image_processor.apply_overlay(mask, source, image)` - the function the
  classes call with `padding_mask_crop` - so the unmasked pixels are the
  source's exactly and a feathered edge blends. This makes the "kept" area
  kept in pixels rather than through a VAE round trip, which is what the
  user is promised. It is part of what an inpaint *is* in this app, so it
  is not a setting; the chunk records `"mask_blend": "overlay"` so that a
  later change of rule can be told apart. The `content_hash` is of the
  composite. Whether the seam it can leave is worse than the round trip's
  colour shift is an open measurement (below).
- **Schedule and preview.** `schedule.forced_mu` reaches the inpaint call
  the way it reaches a refine (the scheduler object is shared), and the
  sigmas go in as for a refine. `START_RECIPES` gains each flow inpaint
  class's sequence-length and default-schedule statements, held to the
  source by `tests/test_refine_schedules.py`, so the dialog's "starts at N%
  noise" reads off the schedule. klein's class computes its shift with
  `compute_empirical_mu`, not `calculate_shift`, so it needs its own recipe
  entry or no reading. The live preview reads the callback's latents,
  which on the flow classes are the blended latents in the text-to-image
  layout, so FLUX.1 and Z-Image keep their preview; SDXL and klein have no
  fitted map today and show none, as now.
- **Jobs.** No change to the worker: an inpaint is a cell. Cancel and pause
  stay cooperative through `callback_on_step_end`. The re-check after a load
  ("fail if the live capability would drop the requested source") extends to
  the mask, and a cell checks that its mask file is still there as it begins
  (`storage.mask_path`), failing that cell in words.
- **Estimates.** `gallery_reports.refine_cost_ms` groups by denoised steps,
  size and checkpoint; it must also split on `mask IS NULL`, since klein's
  inpaint carries the source on the sequence and FLUX.1's encodes twice.
  An inpaint estimate needs inpaint history, as a refine estimate needs
  refine history.
- **Fakes.** `tests/fakes.py` and `tools/fake_server.py` gain an inpaint
  that changes only masked pixels (a fill by seed), so tests and smokes can
  read the result against the source.

## The UI

### A dialog, opened on the picture

The recommendation is an **Inpaint dialog of its own** (`web/inpaint.js`
and `web/inpaint-mask.js`, `web/styles/inpaint.css`), sharing the Refine
dialog's prompt check (`refine-prompt.js`), strength box rules, Versions,
Seed, preview and refusal handling, rather than a mode of the Refine dialog.
The Refine dialog's scale buttons, W and H, Keep shape and the kept-region
frame are all about resizing, which an inpaint does not do, and a reframing
would misalign the mask; a mode would grey half the dialog. The review's
plan put the canvas in the Refine dialog; this is an open question for the
user. Either way it is a modal dialog, never a panel mode ("A dialog, not a
mode of the panel"), and `collect()` still never sends a source or a mask.

Opened from the lightbox's Inpaint… (beside Refine, closing the lightbox
and given back on a close that runs nothing, as Refine does), a card's and
a viewer result's tool, and Reuse on an inpainted record. Where the
checkpoint has no inpaint class, each is `aria-disabled` with the reason as
its title and a press says why ("Krea 2 Turbo has no inpaint pipeline in the
installed diffusers"), with the guess / settled wording the Refine dialog
uses.

### The canvas

- The source as large as the dialog allows, with the mask drawn over it as
  a translucent tint and an outline, toggled with Show mask. At 1400x900,
  where the smokes run, the picture is the dialog's first row, as large as
  fits beside a fixed-height tools row; from 1800 px a two-pane layout in
  its own `@media (min-width: 1800px)` block. Nothing changes under 1800 px
  beyond the base layout.
- The canvas's backing bitmap is the source's pixel size; the brush is in
  source pixels, drawn at the display scale. At the refine guard's 8.4 MP a
  bitmap is about 34 MB of RGBA, so undo keeps strokes (points, radius,
  tool) and replays them rather than keeping snapshots, with a cap.
- **Tools:** Brush (B), Eraser (E), brush size ([ and ], and a slider),
  Feather (a slider, baked at export as a blur of the mask's levels; shown
  live), Invert (I), Clear, Undo (Ctrl+Z) and Redo (Ctrl+Shift+Z / Ctrl+Y).
  The keys act only while the canvas has focus, so typing in the prompt
  never paints and Ctrl+Z in a box stays the box's undo (the
  `writeBox` / `replaceBoxText` rule is untouched). Every tool is a button
  with its key in `aria-keyshortcuts`; the canvas is focusable, named
  "Mask over #N", and arrow keys move a keyboard brush with Space to paint,
  so a mask can be drawn without a pointer.
- **Pointer rules.** Painting uses pointer events with
  `setPointerCapture` and `touch-action: none` on the canvas only. A plain
  wheel scrolls the dialog as anywhere else (no wheel hijack); Alt+wheel
  changes the brush size. The dialog never scrolls by itself and never
  moves a control under the pointer: the tools row and the status line have
  fixed heights, a refusal replaces the preview line at its size (as the
  Refine dialog's does), and the canvas never resizes while the pointer is
  down. The dialog is anchored at a fixed top and grows downward, as the
  Refine dialog is; never `overflow-y: auto` on the panel.
- **Held, not disabled.** Inpaint is `aria-disabled` with the reason as its
  title until something is masked, while the mask uploads, and while the
  preview refuses; a press says why.
- **Upload.** On each stroke's end, debounced, the page exports the mask
  (`L` levels from the canvas, feather applied) and `POST`s it; the answer's
  hash goes into the preview request and the submit. Content addressing
  makes repeated uploads of the same mask free. A close that ran nothing
  keeps the strokes in page memory for the next open of the same image, as
  the Refine dialog keeps its edits, and never in `localStorage`.

### Elsewhere on the page

- Cards and the facts list say "inpaint of #N @ 0.6"; the facts list shows
  the mask as a small outline over the source's thumbnail (built
  2026-10-17, with a light tint inside it; design notes, Inpainting).
- The lightbox's compare against the source works unchanged (the source is
  `refine`); an optional mask outline toggle on an inpainted record is a
  later nicety.
- Search: `mask:` (a hash prefix) and `inpaint:yes`; `stats --by mask`.
  Both are optional for the MVP.

## Check and the critic

Check is unchanged: the dialog checks its own prompt against the loaded
checkpoint's encoders, exactly as the Refine dialog does through
`refine-prompt.js`, cold and off the gate. The inpaint classes build their
prompt strings with the same `encode_prompt` as the text-to-image classes
on the families read here; `tests/test_prompt_encoding.py` should hold the
inpaint classes' copies too, so a drift fails a test.

No new rule. No catalogue author says whether an inpaint prompt should
describe the whole picture or only the region, so the dialog starts from
the source's prompt (what the rest of the picture already is) and says
nothing about how to word it; any advice would be `heuristic` and is not
proposed. The critic's sources are the guides, which have nothing on
inpainting, so it is unchanged and never asked about masks.

## Relation to Refine and to U61 B

An inpaint is a refine pass with a mask: same source field, same strength
semantics, same one-call-per-image invariant, same guard, same source
deletion handling. The difference is which sibling runs, the mask in the
reproduction set, and the composite. klein, which has no refine pass,
gains its first.

[Photo and sketch import](plan-workstation-features.md#photo-and-sketch-import)
is planned separately under `GEN#8` (U61 part B). Inpainting
works only over gallery images: the source is a gallery id resolved by
`storage.reference_paths`, and a mask is never a gallery row, never a
source, never a reference. `POST /api/masks` accepts any PNG, but what it
stores can only ever be used as a mask over the gallery image it was sized
to, so it does not become an import path. If U61 B is built later, an
imported row becomes a source like any other and inpainting applies to it
with no change here.

## Tests and smokes

Python (`uv run --group dev pytest`, no GPU):

- `tests/test_inpaint.py`: `refine.sibling(..., "Inpaint")` for every
  catalogue class against the installed diffusers (exact export, `REQUIRED`
  with `mask_image`, `CARRIED`); every profile's `inpaint_supported` guess
  held to it; `refine.build` constructs each inpaint class over stand-in
  components; the class strength defaults are read, not copied; mask
  validation and canonical form; the composite keeps every pixel where the
  mask is 0 and takes the result's where it is 255.
- `tests/test_refine_schedules.py`: inpaint recipes held to the source;
  `start_index` against each inpaint class's `get_timesteps`.
- `tests/test_conditioning.py`: the CellKey widening and `run_id` pins
  (existing ids unchanged); `duplicate_count` with two masks.
- Storage: `_migrate` adds `mask` to an old database; the `masks` table on
  a replaced file; `save_image` and `index_file` write and read the chunk
  keys; `completed_cells` keys on the mask.
- `tests/test_api_inpaint.py`: the upload route (non-PNG, too large, wrong
  size, empty, idempotent hash), `GET`, submit refusals (unknown hash,
  missing file, size mismatch, binned source, more than one reference on
  klein, a checkpoint without the class), the grid preview, Re-render /
  More seeds / Swap tags carrying the mask and Mass refine dropping it.
- Bundles (`test_bundles*.py`): export carries masks and the table; import
  merges by hash, refuses a corrupted or renamed mask, counts
  `masks_missing`; password bundles; source cleanup.
- Reindex (`test_reindex*.py`): `--database` carries masks; PNG-only
  recovery from files and from the embedded chunk.
- `tests/test_clear.py` and bin tests: the mask sweep spares masks named by
  any row, by a queued job, or younger than the settle window.
- `tests/test_cli.py`: `--mask` and the equal loops.
- Jobs: cancel mid-inpaint, a mask file gone before a cell.

Smokes (a fake server, then `node tools/browser.mjs`), at 1400x900:

- `smoke-inpaint` (animagine fake, port 7905, fresh scratch `--data`): open
  from the lightbox; brush, eraser, size keys, feather, invert, undo and
  redo, the keyboard brush; Inpaint held until something is masked, with
  its reason; no self-scroll (`scrollTop` unchanged through painting and a
  refusal) and the tools row's boxes unchanged under the pointer; submit;
  the result says "inpaint of #N"; Reuse reopens with the mask; a strength
  list opens a sheet; the canvas's unmasked pixels equal the source's.
- `smoke-inpaint-unavailable` (default Krea 2 Turbo fake, port 7906): every
  entry point `aria-disabled` with the reason, and a press says it.
- Later: `smoke-inpaint-klein` (klein fake) for the one-reference limit,
  and a wide-tier case in `smoke-wide`.

`docs/rules.md` gains the rules (mask by hash, never a path; the fifth
extension; the composite; the sweep), its Tests section the smokes and
ports, `design-notes.md` an "Inpainting" section, and `source-audit.md` the
new files.

## Phases

Each phase ends on main with its tests and docs. Effort uses the review's
scale: S a day or less, M a few days, L a project.

**Phase 0 - a spike on the card (S).** A throwaway script, not app code:
load WAI and FLUX.1 Krea dev as the app does (fp8, model offload), build
each inpaint class with `refine.build`, run one 1 MP inpaint with a hand
mask, and record peak, time, determinism (same hash twice), batch image 2
against a solo run of its seed, the device after the pass, and how the
round trip and the composite look at the mask's edge. This decides whether
FLUX.1 needs the crop from the start, and confirms `build` over quantized,
hooked modules for the inpaint classes, before anything is designed around
it.

**Phase 1 - backend and reproduction set on SDXL (L).** `sibling(kind)`,
the inpaint runner and composite, `inpaint_supported` in profiles, status
and `describe()`; the `masks` table and files, `storage.mask_path`, the
upload and read routes, the column, the chunk, the A1111 key; `CellKey` /
`run_id` / `duplicate_count`; `applied()` and the submit checks; bundles,
reindex, the sweep, `clear`; the CLI; the fakes; every Python test above.
SDXL first because it has the most headroom on the card (3.7-5.5 GiB
allocated through 8.4 MP refines), runs a step in a fraction of a second so
card checks are quick, covers six catalogue checkpoints, and uses the
plainest inpaint path (4-channel UNet, per-step blend, no sequence growth).
Its cost: no live preview and no start-sigma reading on SDXL, which the
dialog already copes with for Refine.

**Phase 2 - the dialog (M).** `inpaint.js`, `inpaint-mask.js`, the CSS,
the entry points, Reuse, the card and facts wording, the two smokes, the
rules and design notes.

**Phase 3 - FLUX.1 and Z-Image (M).** Mostly measurement and recipes:
`START_RECIPES` for their inpaint classes, the preview through the blend,
`inpaint_measured` rows, the starting strength per profile once measured.
FLUX.1 Krea dev is the default checkpoint, so this is where most users
meet it; its margin on the card is the reason it is not first.

Built 2026-10-17, the parts that need no card, on the card's results of
that day (`verified.md`, Inpaint and Outpaint):

- `START_RECIPES` has `ZImageInpaintPipeline`, whose call makes its
  image-to-image sibling's statements, so the Inpaint and Outpaint dialogs
  say "starts at N% noise" on Z-Image (an outpaint at its canvas's size).
  `FluxInpaintPipeline` and `QwenImageInpaintPipeline` match too and are in
  the table, unasked while their families are deferred; klein's class uses
  `compute_empirical_mu` and has none. `tests/test_refine_schedules.py`
  holds them to the source and every flow inpaint profile to a recipe.
- The preview through the blend: it was never switched off for an inpaint.
  The step callback hands the inpaint class's latents to `_preview`, and
  Z-Image's class blends before the callback, which carries the latents
  unpacked as the text-to-image class does. Not looked at on the card.
- No `inpaint_measured` rows: none of the measured profiles differs from
  its `refine_measured`, and the dialog has no tight line.
- The starting strength stays the library default, measured as the right
  start on WAI v17, Animagine XL 4.0 and Z-Anime; those profiles carry
  `inpaint_strength_measured` and the Strength note says so, or says the
  default was measured on the checkpoints running the same class and not
  on this one (Z-Image Turbo, the undistilled Z-Image and the other SDXL
  profiles, none of which the card ran).

Built 2026-10-19: FLUX.1 enabled (was TODO INP#3). Its memory, strength
and preview were measured on Krea dev that day (`verified.md`, Inpaint,
"FLUX.1 Krea dev, before enabling"): it fits at 1 MP, reproduces, and
previews, but the library's default strength, 0.6, keeps the old colour;
0.95-1.0 draws what is asked. Matt chose 0.95, the first per-profile
inpaint start that is not the class's own default: the FLUX.1 profiles
(Krea dev, dev, schnell) carry `inpaint_start: 0.95`, which every place
deciding an inpaint's start asks first (`model_defaults.inpaint_start`),
and the Strength note says where it was measured. Its outpaint comes with
it. FLUX.1 Krea dev outpaint was measured 2026-10-21, and the inpaint
class over its Nunchaku transformer 2026-10-25 (`verified.md`, Outpaint
and Under Nunchaku). The bounded native dev/schnell gaps (`CARD#1`/`CARD#2`)
were measured 2026-11-18; Nunchaku has its independent `CARD#3` envelope.

**Phase 4 - klein (M).** One reference beside the source, the refusal of
more, the `compute_empirical_mu` recipe or no reading, memory with the
sequence doubled and tripled, `smoke-inpaint-klein`. The highest value per
user for klein, which gets its first edit of part of an image.

**Phase 5 - Qwen-Image under Nunchaku (S-M).** Only if the inpaint class
over the Nunchaku transformer runs at all; WSL only, as the checkpoint is.

**Phase 6 - only the masked area (M). Built 2026-11-03 (was TODO
`INP#9`), as the app's own crop, on FLUX.1, SDXL and Z-Image, for inpaints
and outpaints. SDXL cropped outpaint, Z-Anime's 4.2 MP cropped inpaint and
FLUX.1's 2.4-8.4 MP crops under sequential offload were measured
2026-11-11 ([results](../../verified.md#only-the-masked-area));
bounded Krea fp8/model-offload and Z-Image-family crop follow-ups were
measured 2026-11-18 ([scope and limits](../../verified.md#windows-follow-up-measurements-2026-11-18)).** Matt
reopened it that day and chose the app crop over the class parameter. A
box around the mask is denoised at about 1 MP and pasted back: the detail
answer for a small region of a large picture, and the memory answer for a
large source.

*Why not `padding_mask_crop`.* The first plan passed the class's own
parameter. Three things made the app's crop the better fit:

- Z-Image's inpaint class has no such parameter, and Z-Anime, which fills
  the card at 2.4 MP, gains the most.
- The class decides the region (`get_crop_region`, grown to the request's
  aspect), so the recorded geometry would depend on the diffusers version,
  and proving the composite's coverage would mean replaying its mask
  resize, 0.5 binarisation and nearest sampling on the CPU.
- The class pastes back with `apply_overlay` over the raw mask as alpha,
  and the app's composite then blends by the same levels again, squaring a
  feather; it would need a binary class mask.

The app crop reuses `refine.pipeline_mask` and `refine.composite`
unchanged, its region is a pure function of the content-addressed mask and
the spec (so it keys by the spec and is recovered provably), and it runs
the same on every inpaint family and under Nunchaku.

*The request.* `GenerateRequest.mask_crop` (`schemas_mask_crop.MaskCropSpec`,
unknown fields refused): `rule` `"bbox16"`, `pad` 0-256 in steps of 8
(default 32, in source or canvas pixels), `tier` 1 (about 1 MP);
`key()` `bbox16:32@1`, `parse_key()` its exact inverse. Allowed only beside
`refine` with a `mask` or an `outpaint`, never with an edit; `applied()`
drops it wherever it drops the mask. The request's `width` x `height` stay
the source's (or the canvas's), so the row's size, `completed_cells`,
`run_id`'s size and every size check are unchanged; `denoise_size(working)`
is the one reader of the size the class runs at.

*The frozen rule `bbox16`* (`backend/mask_crop.py`, `region`): the bounding
box of the painted levels above 0, plus the padding, clamped to the
picture; snapped outward to the 16 grid; the short side grown (centred,
shifted back inside) to hold the aspect within 12:5; the working size at
`sizes.largest_tier_pixels(tier)` in the box's own aspect, each side on the
16 grid and at least 256, by integer arithmetic only, never a preset
(`nearest_preset` answers None off the preset aspects and stretches by up
to 2% on them). A SHA-256 pin over a sweep of masks freezes it; a changed
rule is a new name. `crop_inputs` hands the class the box resized by
Lanczos and a mask binarised (>0 to 255) before its BOX resize, thresholded
at >0 again, widened by `r = max(block, ceil(3*max(1, W/rw, H/rh)))`
working pixels (the Lanczos paste back's reach, proven by a coverage test,
not by the formula) and then `pipeline_mask`. After each call
`paste_back` resizes the result to the box over a copy of the source, and
the unchanged `refine.composite` puts every unmasked pixel back exactly.

*Results, not keys.* The box and working size are recorded like the peak
memory pair: the `mask_crop_box` column (`x1,y1,x2,y2>WxH`), the chunk's
`mask_crop` {rule, pad, tier, box, working} (absent otherwise) and the
backend's `last_mask_crop()`. The key is the spec's: `grid.mask_key`
appends `+bbox16:32@1` to the fifth element only when a crop is set, so
`CellKey` has no new slot and every existing `run_id` is unchanged; two
paddings are two cells. The A1111 line ends `, Mask crop: bbox16:32@1`.

*Refusals.* No source or mask; an edit; no gain (the box is the whole
picture and no larger than the working size: "run it as an ordinary
inpaint"); and a recorded region that its mask no longer gives under its
rule (Re-render, Swap tags and More seeds, status `mask_crop`; the CLI's
`--from-image`).

*Carries.* Re-render, Swap tags, More seeds and `--from-image` carry it
with the mask; Mass refine, Then refine and Load settings from PNG drop it.
Crop carry also shipped in manifest version 1. A merge checks the region
against the mask, recomputes a missing one, and recovers a crop an older
build stripped from the A1111 line only where the mask is there to
recompute its region (`mask_crops_recovered`); reindex does the same,
counting `mask_crop_malformed`. The start sigma and the live preview read
the working size. Estimates price a cropped cell from cropped rows of its
tier only, never by the source's size.

*The page and the CLI.* Each dialog has an "Only the masked area" tick and
a Padding box in a row it already had (Inpaint's tools row, Outpaint's band
row), greyed while unticked and `aria-disabled` with the reason where the
checkpoint has no inpaint; the preview line adds the area and its working
size, and the server's box is drawn over the picture. The facts list has a
"Masked area only" row, and Reuse restores the tick and the padding. The CLI
takes `--mask-crop PAD` beside `--mask` or `--outpaint`. Search
`maskcrop:yes|no`, stats `--by maskcrop`. The outpaint canvas guard stays
at `refine_max_*`.

Total: an L, about two weeks of work for phases 0-2 and a few days for each
of 3-6, plus card time that only the user can run.

Phase 6's tests: `tests/test_mask_crop.py` (the rule, its pin and the
coverage proof), `tests/test_mask_crop_storage.py` (row, chunk, reindex,
bundles, carries, search and pricing), `tests/test_mask_crop_refusals.py`
(the refusals' words, the preview's region and the CLI), the backend's
cropped branch in `tests/test_inpaint.py`, the keys in
`tests/test_conditioning.py`, and sections in `smoke-inpaint`,
`smoke-inpaint-unavailable` and `smoke-outpaint`.

## Open measurements (the card's to say)

This numbered list preserves the original measurement scope, not a fresh
queue. Results since then are in [verified.md](../../verified.md#inpaint),
including embedded-mask sizes, Krea dev outpaint and Nunchaku inpaint.
The bounded native `CARD#1` and `CARD#13` gaps were measured 2026-11-18.
The independent Nunchaku `CARD#3` slices were also measured 2026-11-18.
Current remaining work is indexed in [TODO](../../../TODO.md), including the
`INP#5`/`INP#6` deferred families.
Do not reopen completed measurements from this original checklist.

1. Peak memory and time per family at 1 MP, and the largest size each holds
   (see "Memory and offload"), including FLUX.1 at 1 MP against the spill.
2. Determinism, batch-against-solo seeds, cancel-then-rerun and the
   text-to-image hash after inpaints, per family, as `verified.md` records
   them for Refine.
3. A starting strength per profile (`inpaint_strength`) that repaints the
   region while it still joins the surroundings, measured as the refine
   strengths were, and recorded as measured or arithmetic.
4. The seam: the composite's edge against the VAE round trip's colour
   shift, with and without feather, per family.
5. A LoRA through an inpaint (FLUX.1), weight 0 byte-identical to none.
6. klein with one reference: conditioning visible, memory, time.
7. Qwen-Image's inpaint class over Nunchaku's transformer under WSL.
8. The embedded mask's size in a result PNG at 1 MP and 8 MP.

## Risks

- **Reproduction completeness.** A mask is the first input that is a file
  outside the `images` table. Every place that carries a source - bundles,
  merges, reindex, the sweep, `clear`, lineage, Re-render, the CLI - has to
  carry the mask too, or an image becomes unreproducible without saying so.
  The tests above are the guard; the embedded chunk is the backstop.
- **Sweep races.** A mask uploaded for an open dialog or a queued job is in
  no row; sweeping it fails a cell. The settle window and the in-flight
  check under the reservation are the guard.
- **Quality.** No catalogue author documents base-model inpainting. Results
  may show seams or ignore the prompt in the region; the app can only say
  what was measured.
- **FLUX.1 memory.** Already at the card's top at 1 MP; an inpaint may
  spill where a text-to-image render does not.
- **klein's single reference.** A klein user with four references in the
  panel cannot carry them into an inpaint; the refusal must say so plainly.
- **Canvas size.** 8.4 MP masks in the browser: stroke replay keeps memory
  bounded, but export and blur time at that size are untested.
- **Bundle compatibility.** Older builds import newer bundles without their
  masks; this is deliberate but must be stated in the import result.

## Open questions for the user

1. A dialog of its own (recommended) or a mask mode in the Refine dialog,
   as the review's plan said?
2. Embed the mask's bytes in each result PNG (recommended, small, makes a
   PNG self-sufficient) or rely on the masks folder and bundles alone?
3. SDXL first (recommended, for headroom and speed on the card) or FLUX.1
   Krea dev first, the default checkpoint, accepting a measurement-first
   start?
4. Always composite over the source (recommended: unmasked pixels exactly
   kept), or offer the pipeline's own output as an option, which would add
   a recorded setting?
5. Keep the bundle manifest at version 1 (recommended) so older builds can
   still import newer bundles without masks, or bump it so they refuse?
6. The mask sweep's policy: swept with Empty bin, a delete and `clear` once
   unreferenced and settled (recommended), or kept until `clear`?
7. Later: outpainting (a larger canvas with the new area masked, which
   changes the source's size and so the size rule above), and FLUX.1 Fill
   [dev] as an inpaint-only checkpoint (separate weights, the
   non-commercial dev licence, and a catalogue model where not every
   checkpoint renders from a prompt alone). Wanted, and in which order?
   Answered (outpainting 2026-10-13, Fill 2026-10-17): outpainting first,
   now built; Fill waits on FLUX.1 inpainting on Krea dev being seen on the
   card (`INP#3`), and comes, if those inpaints disappoint, as its own
   inpaint-only catalogue checkpoint rather than a hidden engine.
