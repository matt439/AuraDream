# Design notes — Checkpoints

[All design notes](../design-notes.md)

## Newer checkpoints and the diffusers 0.42 bump

**Candidates (researched 2026-11-08, `GEN#45`).** These were read from the
model cards and launch posts, and nothing was run on the card:

- FLUX 3 Image Klein (`black-forest-labs/flux-3-image-klein`, 2026-10-15). A
  5.6B transformer with a Qwen3-VL-4B encoder, 16 steps, that does
  text-to-image and editing. FLUX Kommunity License. Diffusers (0.42.0 and
  later) runs it as a `ModularPipeline`, so `load()`'s check for
  `generator` and `callback_on_step_end` has to be answered for it. Its card
  says to always run a 9B prompt upsampler. lite-infer has int4 and nvfp4
  Nunchaku builds (r32, no bnb4 encoder suffix).
- Qwen-Image-2.1 and 2.1-Turbo (`Qwen/Qwen-Image-2.1`, 2026-09; Turbo 8
  steps). A 7B DiT with a Qwen3-VL 8B encoder, through `QwenImage21Pipeline`
  (diffusers 0.42.0 and later). Qwen Research License, non-commercial. It
  edits and makes RGBA. lite-infer has int4 and nvfp4 builds for both.
- Qwen-Image-2512 (Apache 2.0). The catalogue's Qwen-Image family at 20B, so
  the same 4-bit-only fit, with community Nunchaku builds only.

Fibo 2.0 (gated, CC BY-NC, diffusers 0.42+, prompts written through Gemini),
HunyuanImage 3.0, Cosmos3, Ming-Image and FLUX.2 [dev] were left off as too
large for the 16 GB card or as needing an outside service.

**The wait's premise was already met (corrected 2026-11-09).** On 2026-11-08
Matt chose to stay on diffusers 0.40.0 until a released version carried both
new pipelines, never pinning the development build. The note then said both
were on "diffusers main only", which was stale when written: diffusers
0.42.0 shipped on 2026-10-23 with both, and 0.42.1 on 2026-10-27 (PyPI).

**The bump (Matt, 2026-11-09).** Matt started the work on 2026-11-09: bump to
diffusers 0.42.1 now, then add FLUX 3 Image Klein (distilled, 16 steps) and
FLUX 3 Klein Base (`black-forest-labs/flux-3-image-klein-base`, 50 steps,
CFG); not Qwen-Image-2.1, 2.1-Turbo or 2512. FLUX 3's prompt upsampler
(`black-forest-labs/flux-3-image-klein-pup`, 9.4B) is an opt-in step like
Expand, never automatic. The bump came alone, first:

- `pyproject.toml` asks for `diffusers>=0.42.1` and
  `huggingface-hub[hf-xet]>=1.32.0,<2` (0.42.1 does not import with hub
  1.29; the cap keeps transformers at 5.16.1, which hub 2 would move).
- The hooks API changed under the private FBC owner:
  `StateManager.set_context` takes a `CacheContext` (or None) and keeps it
  in `_context`; `HookRegistry._set_context` is gone; `enable_cache` and
  `disable_cache` now call `invalidate_child_registries_cache()`, which
  writes None into every registry's `_child_registries_cache`.
  `fbc_cache.py` needed no change: it snapshots each pre-existing
  registry's child cache before enabling, deletes registries the call made,
  and restores the snapshot after `disable_cache`, so the invalidation in
  between is undone. The test stub copies the 0.42 API, and a source
  contract holds the stub to the installed `cache_utils`.
- `anima_pipeline.py`: the modular blocks are now annotated as returning
  `(components, state)`, so the stale "despite its annotation" comments and
  ignores went; `state.values["images"]` replaces `state.get`, whose 0.42
  annotation includes a key list's dict.
- Kept on 0.40, held, in words naming the version: Kontext's
  `QUALIFIED_ENVELOPE` (`diffusers_version="0.40.0"`), so every Kontext load,
  `POST /api/instruction-edit` and edit More seeds refused with "diffusers
  0.42.1 (only 0.40.0 was) is not measured" until a card run re-measured
  Kontext on 0.42.1 (done 2026-11-10, below: the envelope is now 0.42.1);
  and `execution.py`'s regional and attention/cache candidates, initially
  kept on their 0.40 source matrix. The 2026-11-16 CPU audit below admits
  exact 0.42.1 to private attention/FBC experiments. A separate 2026-11-17
  registration probe also admits private regional preparation on this exact
  release; its optional toolchain and card qualification remain outstanding.
  Nonempty public recipes remain unavailable.
- `encoder_table`'s copied prompt strings did not change in 0.42.1
  (`tests/test_prompt_encoding.py` passes against it).
- 0.42.1's `download`/`from_pretrained` first resolve the revision on the Hub
  (`hub_utils._resolve_revision`, best-effort: Hub and transport errors fall
  back to the given revision). `tests/conftest.py`'s `no_hub` refuses
  `resolve_revision` too, with an error it does not swallow.

Before the 2026-11-10 card run none of it was measured. 0.42.1 also changed the device placement
of encoder inputs and latents in FLUX.1, Kontext, Klein and SDXL, torchao's
`create_quantized_param` (`Parameter(value.to(device))`), the offload
device's default (`get_device()`), and dropped `force_upcast` from
`AutoencoderKLFlux2` (the shipped FLUX.2 [klein] VAE). Whether the shipped
checkpoints' pictures, peak memory, RAM and time are unchanged was a card
run's to say (`CARD#17`), as was Kontext on 0.42.1 (`CARD#18`: only after it
did `QUALIFIED_ENVELOPE`'s `diffusers_version` move). Then FLUX 3
Klein came first: it fits the 16 GB card with room at fp8 and int8
(measured 2026-11-10, [below](#flux-3-klein-an-app-owned-pipeline-over-pinned-folders));
as int4 on the 3070 it is unmeasured: the int4 lite repo's index points at
nvfp4 weights, which Ampere cannot run.

**Re-measured on the card (2026-11-10).** Both runs compared 0.42.1 with an
overlay of 0.40.0 in the same script, one load per process. Animagine XL
4.0, FLUX.2 [klein] 4B, Z-Image-Turbo and FLUX.1 Krea [dev] (fp8, model
offload, 1024x1024, two seeds) rendered the same pixels with the same GPU
peaks on both; timing followed run order (cold file cache), not the
version. Kontext inside the envelope (fp8, model offload, Eager, 1:1 at
512x512) rendered pixel-identical edits and replays, with cancel unchanged,
and the same memory and step time, so `QUALIFIED_ENVELOPE.diffusers_version`
is now "0.42.1" and Kontext edits open again on the installed diffusers; any
other version, 0.40.0 included, is refused in the same words. The execution
candidates were not re-measured by that session. Numbers in
`docs/verified.md` (diffusers 0.42.1 against 0.40.0, measured 2026-11-10).

**Private attention source compatibility (2026-11-16).** The installed
0.42.1 FLUX processor, setter and forced-cuDNN dispatch paths passed a tiny
CPU ownership probe with SDPA replaced by a recording stand-in. The check
exercises joint/single processors, cuDNN-only flags, exception restoration
and return to Native while forbidding CUDA initialization, compilation and
network access. The private attention candidate accepts this exact release;
this is no kernel, speed, fit or repeatability qualification. A separate
production-owner probe over tiny real FLUX blocks and installed FBC hooks
checks reuse, context separation and cleanup through the same SDPA stand-in;
it also admits private FBC preparation on exact 0.42.1, without a full
transformer, checkpoint pipeline or kernel. The 2026-11-17 regional probe
exercises actual ModelMixin/Module registration over tiny FLUX classes with
a recording compiler stand-in, strict flags and failure/close checks. It
establishes registration-source compatibility on exact 0.42.1, without a
forward, Inductor backend or installed optional toolchain. The original
0.40 matrices stay accepted. The remaining card protocols belong to the
[attention](../maintainer/plans/plan-attention-backends.md) and
[step-caching](../maintainer/plans/plan-step-caching.md) plans, with compilation's
toolchain and card requirements in the [regional plan](../maintainer/plans/plan-regional-compilation.md).

**lite-infer renamed its repositories (seen 2026-11-09).** The re-uploads
the catalogue names (`launch._LITE`,
`{stem}-nunchaku-lite-{fmt}_r32-bnb4-text-encoder`, and ERNIE's
`...-{fmt}-bnb4-text-encoder`) now answer the Hub API with HTTP 307 to new
names without the encoder suffix (`...-{fmt}-r32`; ERNIE's `...-{fmt}`):
Qwen-Image int4, Krea 2 Turbo nvfp4 and ERNIE int4 were checked. The old ids
still resolve, but only through that redirect, and nothing in the app was
tested against one: `hub_access.check`'s `auth_check`, the pinned
`model-downloads.json` sources and a fresh download. The catalogue keeps the
old ids for now, since they are saved in settings and PNG metadata; moving
to the new names, with the old ones still read from saved settings and
metadata, is deferred (`GEN#47`).

**The new names are read-only aliases (2026-11-12, `GEN#47`).** Of the two
ways the audit offered, Matt chose to keep writing the old ids and to read
the new names as the same entry and recipe, rather than move the catalogue:
moving it would have made every saved setting, PNG, `CellKey` and run id an
id the app no longer writes, for no gain while the 307 holds. All 18 lite
ids were checked against the Hub that day; each renames by one rule
(`_r32-bnb4-text-encoder` becomes `-r32`, ERNIE's `-bnb4-text-encoder` goes),
so `Checkpoint.lite_alias` derives the new name rather than listing it.
`launch.written_id` turns a new name into the old one where an id enters:
`AURADREAM_MODEL_ID` as `config` reads it (and so `--model`, the menu and the
CLI), a switch (`model_selection.validate`), the saved startup choice's
checkpoint comparison (`startup_preferences.apply_saved_environment`),
`--via-server`'s check of the server's checkpoint, and the recipe readers
(`model_info`, `download_progress`, `hub_access.sources`). The exact-id
sites that already matched lite ids (`launch._match`, `backend/api/runs.py` `_model_name`,
`model_benchmarks.speed_for`, `model_info`'s entry and format,
`model_selection`'s format, `loading`'s known ids) go through
`catalogue_entry`/`Checkpoint.lite_format`, which know both. A download
asks for the old id, follows the 307 inside huggingface_hub (its client
follows redirects; a file HEAD follows a same-host one itself) and lands in
the cache under the old id's folder, where the cache check looks.
`tests/backend/test_lite_aliases.py` answers the 307s with an httpx `MockTransport`
under huggingface_hub's own client: the access check's HEAD and auth check,
a refusal behind the redirect, and a download whose snapshot the cache
check then reads as complete. Should lite-infer ever drop the redirect, the
old ids stop downloading, and moving the catalogue becomes the fix.

**The download recipe refreshed (2026-11-12, `GEN#65`).** Seven recipes had
no selection (FLUX.1 dev and schnell, FLUX.2 [klein] 9B and base 9B and
Krea 2 Raw, then unreadable without a sign-in, and both FLUX 3 entries,
whose shard maps were unreadable before the licences were accepted), so
Models showed their download size as Unknown (first-time F27).
`tools/model_downloads.py` now checks the file offline and refreshes it from
the Hub's metadata with the local sign-in; the local account read all seven.
An unknown selection is derived rather than written by hand: an ordinary
pipeline's by diffusers 0.42.1's own `DiffusionPipeline.download` allowlist
(its helpers called over the listing and `model_index.json`; this reproduces
every plain recorded selection, and differs only where a loader passes or
omits components, Z-Anime and ERNIE's `pe`), FLUX 3's by `flux3_loading`'s
two snapshot patterns. A recorded selection is never rewritten. The lite
sources had moved on at `main` (only their READMEs changed), so their
commits were re-recorded with `moved_to` naming the new repository; a cache
holding the earlier commit now reads Unknown, as one at the newer commit
did before.

## FLUX 3 [Klein]: an app-owned pipeline over pinned folders

**What was read (2026-11-09).** Both repositories are gated "auto" (a
click-through) under the FLUX Kommunity License; the Qwen3-VL-4B encoder is
Apache-2.0. The Hub API gave each one's head commit, pinned in
`flux3_loading` (Klein `09561231…`, Base `a83ce283…`), and its file tree with
sizes. Everything else in the repositories answered 403 to the local token
(its account had not accepted the licence yet; since accepted, below), so the official
`modular_model_index.json` and the `transformer/`, `text_encoder/` and `vae/`
configs were **not** read. What stands in for them: diffusers 0.42.1's own
flux3 blocks (the expected components, `Flux3SetTimestepsStep`'s shift 6.93,
the encoder's 8192/80 window), the two model cards (readable), and
lite-infer's public re-upload of Klein
(`lite-infer/flux-3-image-klein-nunchaku-lite-nvfp4-r32`), whose modular
index names `Flux3DistilledModularPipeline` with `Flux3Transformer2DModel`,
`Qwen3VLForConditionalGeneration` (+ `Qwen3VLProcessor` from `text_encoder/`)
and `AutoencoderKLFlux2`, and whose transformer config says `flow_map: true`.
Its tokenizer files have the official ones' exact sizes; the encoder's
budgets (8189, clean 8184) were measured on them. The loader's preflight
reads the official index and transformer config before any weight and
refuses a mismatch in words, so a wrong inference here fails a load early
rather than a picture late. Base's `flow_map: false` is inferred (its loop
passes no `target_timestep`, which the transformer requires of, and only
of, a flow-map model). On 2026-11-10, with the licences accepted, the local
account downloaded both repositories and `flux3_loading.preflight` passed
on both snapshots, so the official index and configs are what the loader
expected. CI's `HF_TOKEN` account has accepted both too (2026-11-13), so
both are in `tests/test_prompt_encoding.py`'s `REAL` and CI's tokenizer
fetch.

**Loading.** There is no `model_index.json`, so `DiffusionPipeline` cannot
resolve these repositories, and `component_libraries`, `unused_components`
and `denoiser` cannot read them. Rather than writing a local tree (about
20 GB copied unless linked) the app's pipeline class has its own
`from_pretrained`, which loads each component from its subfolder of one
pinned snapshot: the transformer and the Qwen3-VL encoder with the
per-component `TorchAoConfig`s `loading.quantization_config` built (from the
modular index's library names, `flux3_loading.component_libraries`), the
processor from `text_encoder/`, the VAE in float32 as the cards' Diffusers
example loads it, and a fresh `FlowMatchEulerDiscreteScheduler(shift=6.93)`
(the repositories ship no scheduler). The index's own component paths are
never followed (lite-infer's int4 index points at its nvfp4 weights). The
shard release still holds: the transformer loads through diffusers' patched
shard loader; the text encoder, loaded directly and so bypassing
`load_sub_model`, has its unquantized tensors copied out (`own_tensors`)
when quantized. Two snapshot passes at the pin (configs, then
`transformer/*`, `text_encoder/*`, `vae/*` and the index) leave the root BFL
`model.safetensors` (11.1 GB), `ae.safetensors` and the `variants/` (11.5 GB)
on the Hub. No Nunchaku Lite build is wired in yet; `AURADREAM_QUANT=nunchaku`
is refused before any download.

**The pipeline.** As Anima's (below): a `DiffusionPipeline` subclass holding
the upstream blocks, a denoise loop whose `loop_step` calls the app's
callback after each finished step (progress, preview attempts, `Cancelled`),
`sub_blocks` called directly so a cancel logs no "Error in block",
`maybe_free_model_hooks` in `finally`. The distilled call runs the
flow-map loop (each step's `target_timestep` the next timestep) and takes no
negative prompt; Base's builds a fresh `ClassifierFreeGuidance` each call,
enabled only above 1 (the app's threshold, not the guider's "not exactly
1"), and passes the negative prompt only then. `sigmas` reaches
`Flux3SetTimestepsStep`, so a requested Mu lands as the whole shift through
`schedule.requested_shift` (less the scheduler's static 6.93); a blank Mu is
the blocks' own linear ramp at 6.93 (`mu_static` ln 6.93). Quality off the
cards' 16/50 steps or at another shift is untested. References run the
upstream preprocess, VAE-encode and image-conditioned core, since the app
always sends a size: no crop-back to the reference. The live preview stays
off (no fitted `AutoencoderKLFlux2` map, as for FLUX.2 [klein]).

**The upsampler is Expand, never part of the image call.** The cards say
to always run BFL's 9.4B prompt upsampler (`flux-3-image-klein-pup`), and
the modular blocks run it by default. The app records the prompt the model
saw, as with ERNIE's `use_pe=False`, so the pipeline never includes that
block; Matt chose it as an opt-in Expand-style step, never automatic
(`GEN#45`, 2026-11-09). It is built into ERNIE's seam rather than a new one
(`flux3_upsampler`; the rules are in `docs/rules.md` under the expander):
the same button, route, ticket and Stop, `run_when_idle(holder="expand")`
after `ensure_loaded` (nothing holding the gate awaits the load lock), and
the caption written through `rewriteBox`, so Ctrl+Z and the note's Undo give
the typed request back and the row records the caption the model saw. The
guide and the critic's caveat say so in the app's voice.

What was read for it (2026-11-09). The pup repository is not gated
(Apache-2.0, a Qwen3.5-9B fine-tune, one 18.8 GB bf16 `model.safetensors`);
its head `a5789954…` is pinned. Its `system_prompts.json` is identical,
all four prompts, to diffusers 0.42.1's embedded copy (which names commit
`8b069751`), so the app imports `SYSTEM_PROMPTS["t2i"]` from diffusers
rather than copying it, and builds the chat as diffusers' `upsample_prompt`
does. Only `t2i`: Expand sends no reference images or layout boxes, so a
prompt meant as an edit instruction is captioned as a new scene. No size is
sent: the t2i system prompt allows a leading `TARGET CANVAS: W:H` line, but
BFL's own `flux3/pup.py` (GitHub, read 2026-11-09) never writes one, nor
does diffusers.

**Decoding: the card, not diffusers.** The model card says: "Decoding:
greedy, `top_p` 0.95, `top_k` 20, presence penalty 1.5 for text-to-image
and 0 for edits." BFL's `flux3/pup.py` passes vLLM exactly that
(`temperature` 0, `presence_penalty` 1.5 for t2i). diffusers' step, and the
card's own Transformers snippet, call `generate(..., do_sample=False)` with
no penalty, so their captions can differ from BFL's. The app follows the
card: greedy (`top_p`/`top_k` cannot change a greedy choice, so they are not
passed) with a `LogitsProcessor` taking 1.5 off every token already
generated, once however often - vLLM's presence penalty, which never counts
the prompt (transformers 5.16 has no presence penalty of its own). A
`StoppingCriteria` polls Stop each token, which ERNIE's opaque rewrite
cannot.

**Memory discipline.** 18.8 GB in bf16 cannot fit the 16 GB card, so it
loads quantized one byte per weight through the image pipeline's own rule
(`loading.quant_mapping_config`: transformers' `TorchAoConfig` from an
`AOBaseConfig` instance), at the server's fp8 or int8, int8 when the image
model is bf16. As ERNIE's `pe`, it registers on the live pipeline as an
optional component, first in `model_cpu_offload_seq`, and the offload chain
is rebuilt: under model offload it is moved to the card for its own call
and off it before the encoder runs, never beside the transformer. Without
offload every component stays resident, so it is refused there
(`ExpanderStatus.held`, 422 before any load), in words that point at Model
offload. It then stays in host RAM until Unload, as ERNIE's does: about
12 GiB of working set on top of Klein's, measured. Getting there costs more:
the bf16 file is read and quantized on the CPU, so the first Expand took the
process to about 41 GiB of RAM with Klein loaded (below). Its
linear-attention layers may run transformers' torch fallback without the
optional kernels.

**A caption stops at the prompt box's limit.** diffusers' cap is 3584 new
tokens, sized for its own call, where the caption never reaches a text box -
10,000 characters and more, against the app's 4000-character prompt
(`GenerateRequest.prompt`). The t2i system prompt asks for "100 to 350
words, more for complex scenes", every quoted text copied out, so a busy
scene can pass 4000 characters, and the route's general refusal came only
after the whole generation, telling the user to shorten a request that
does not decide the caption's length. So a `StoppingCriteria` decodes the
answer each token and stops once it is past `PROMPT_LIMIT` (4000), and the
caption is refused as `ExpansionTooLong` - a 422 in words that name the
limit and say to ask for less, or write the caption - never truncated into
the box. The encoder's 8192-token window is wider than the box; raising the
box for FLUX 3 alone would touch every schema that carries a prompt, so the
box decides. How often a caption reaches the limit is unmeasured.

**Measured on the card (2026-11-10, `CARD#19`, `CARD#20`).** At 1024x1024
with model offload, Klein and Klein Base at fp8 peaked at 6.08 GiB
allocated on a plain image and 7.40 with one reference (about 11 GB of the
card with the desktop); Klein at int8 peaked at 5.84 GiB plain and 7.40
with a reference (Klein Base was measured at fp8 only). Klein took about
14 s an image at 16 steps, Base about 73 s at 50 with CFG, and a
reference about doubled the time (Klein 29 s, Base 160 s). Replays were pixel-identical, a cancel left
0.04 GiB allocated, and the pictures looked right by eye. Klein at bf16
fitted plain images (10.95 GiB allocated) but not one with a reference: the
card guard stopped it at its 15,500 MiB limit (15,744 MiB of the whole
card, shared memory up 146 MiB, no spill reached; not retried). RAM at the load was about 19-21 GiB.
The fp8 peaks are below those the fit badge sizes, so FLUX 3 has no
`_CARD_NEEDS` row (as FLUX.2 [klein] 4B); Klein's bf16 peak is in
`_BF16_NEEDS`. BFL's own figures (B200, 31/26/25 GB for Klein) were for the
whole reference code, not this placement.

The upsampler at fp8 works: a caption took 13,064 MiB of the whole card
with the desktop (11.30 GiB allocated, no spill), and it
was moved off before the image call, whose peak matched one without
Expand. The first Expand took 82 s (the load and quantization) and about
41 GiB of process RAM with Klein loaded: it ran with 47.8 GiB available
and stopped at the 4 GiB floor with about 39.
Later captions took 57-60 s, about 1,450 characters, the same caption for
the same prompt; Stop, pressed 3 s in, ended one at 4.3 s (0.03 GiB
allocated after). Unmeasured: its captions
against BFL's bf16 (which cannot fit the card), Klein Base at int8 and
bf16, other sizes. Numbers in `docs/verified.md` (FLUX 3 [Klein] and its
prompt upsampler).

**Not built: FLUX 3 on the 8 GB 3070.** Only a 4-bit transformer could fit
it, and the upsampler not at all. lite-infer's int4 repository's own index
points at its nvfp4 weights, which sm_86 cannot run, so an int4 load would
have to be built from that repository's int4 subfolders, never its index,
and its Nunchaku transformer class read against diffusers 0.42.1's.
Deferred (`CARD#21`): on the 16 GB card (2026-11-10) fp8 peaked at 6.08
GiB allocated / 7.32 reserved on a plain image (about 11 GB of the card
with its desktop); its fit on the 8 GB 3070 is unmeasured. int4 remains
the planned route there, built only if Matt wants FLUX 3 on the 3070.

## Anima Turbo: a standard interface over modular inference

**Anima Turbo v1.1** uses the official `circlestone-labs/Anima` selection.
`anima_loading.py` pins the full `anima-turbo-v1.1.safetensors` checkpoint
and its revision, and converts it once on CPU into an atomic cached component
tree. The official pinned `Anima-Base-v1.0-Diffusers` repository supplies
configs, tokenizers, Qwen3 encoder and Qwen-Image VAE only. Its Base denoiser
and text-conditioner weights are excluded: both learned components come from
the Turbo file. Turbo v1.1 uses the `model.diffusion_model.` prefix; split its
`llm_adapter` into `AnimaTextConditioner` and use Diffusers' Cosmos mapping
for the rest, with strict state-dictionary loading. Recipe changes invalidate
the cache. Settings and saved metadata retain the official repository id.
That id denotes this pinned Turbo recipe in this app; adding another Anima
variant must give it a distinct recorded identity.

Diffusers (first integrated against 0.40; `pyproject.toml` now pins `>=0.42.1`) exposed Anima through modular blocks, whose pipeline call
does not meet this app's generator/callback signature contract.
`AnimaTurboPipeline` registers the standard components on `DiffusionPipeline`
so the existing owned quantization configs and explicit device/offload path
still apply. It runs the upstream text encoding, conditioning, noise, schedule
and decode blocks. Its only denoising-loop extension invokes the app callback
after each completed scheduler step and lets cancellation propagate. Cleanup
offloads models in `finally`, including a cancelled call, and clears the
callback. CPU generator lists flow unchanged to the upstream noise sampler.
The offload chain is encoder, conditioner, transformer, VAE. The small text
conditioner and VAE remain bfloat16; the transformer and encoder use the
selected fp8/int8 configs. Nunchaku is refused before downloading.

Turbo defaults to 8 steps and CFG 1 (the author recommends 8-12 steps).
A fresh guider is built per call, enabled only above 1, matching recorded
negative-prompt normalization even at CFG 0. The scheduler is the official
Diffusers conversion's FlowMatch Euler with shift 3. Mu, reference images
and user LoRAs are unavailable in this integration. Five-dimensional image
latents are already in Qwen-VAE space; the preview adapter exposes them to
the existing fitted Qwen map. Author documentation covers 512 squared through
1536 squared pixels, tags and natural-language descriptions. ComfyUI sampler
alternatives and prompt-weight syntax are not promised by this adapter.

The Example is the card's dragon caption whole, both of its sentences
(checked 2026-10-05). The app had cut it to its first sentence, and Check
then answered the authors' own example with its "1 sentence; the guide asks
for at least 2". The size prose names the 1, 1.5 and 2 MP tiers the strip
marks in range, and the size line quotes the bounds as written, 0.26-2.36
MP (The prompting guide). The integration's two refusals are final before a
load: user adapters are refused by the id (LoRA adapters, below), and the
the structural Refine answer is final before loading. The bounded Anima passes
added 2026-11-17 still hold every unmeasured runtime/request choice (The refine
pass, below), with independent recipes for Turbo, Aesthetic and Preview.

Sources: [official model card and Turbo files](https://huggingface.co/circlestone-labs/Anima),
[official shared component tree](https://huggingface.co/circlestone-labs/Anima-Base-v1.0-Diffusers),
[Diffusers conversion](https://github.com/huggingface/diffusers/blob/main/scripts/convert_anima_to_diffusers.py),
and the Diffusers 0.40 Anima modular blocks the integration was written against. Runtime evidence belongs
in `docs/verified.md`; CPU stub tests and fake-browser checks do not measure quality
or VRAM.

## Anima Aesthetic v1.1: a distinct selection from the same repository

Added 2026-10-07. `circlestone-labs/Anima@aesthetic-v1.1` is an app selector
for the official `split_files/diffusion_models/anima-aesthetic-v1.1.safetensors`,
pinned at `594c27fea35648b87c86a9b4d5436a6024c820b5`. It is not a separate
Hub repository. Its release SHA-256 is
`3c1868387a3a1ff504bbb87c33678321965ead381fcf87afbd0264daa600c082`.
The loader translates the selector to the real repository; tokenizer reads
use the pinned shared component repository, and load-error links use the
real model page. Settings, PNGs, gallery scope and Resume retain the selector
to distinguish it from Turbo. The bare Anima id and Turbo's conversion recipe
and cache path are unchanged.

Both v1.1 files have the same 685 tensor names, shapes and BF16 dtypes
(567 denoiser and 118 conditioner tensors), checked against their pinned
safetensors headers. The shared strict conversion therefore handles both;
Aesthetic's own conditioner comes from its file. Its recipe and cache are
separate. `AnimaAestheticPipeline` inherits the existing upstream-block
implementation, changing call defaults to 30 steps/CFG 4. The author gives
30-50 steps/CFG 4-5 and says Euler suits Aesthetic. The scheduler remains
the official Diffusers conversion's FlowMatch Euler, shift 3; this does not
implement the card's alternative ComfyUI samplers. Mu, references, user
LoRAs and Nunchaku remain unavailable. Its later measured Refine pass is bounded
separately from Turbo at 30 steps/CFG 4, as the Refine section describes.

The guide shares the family size, spelling, artist and prose guidance, but
replaces Turbo's distillation/CFG-1 text. The Aesthetic-specific advice says
quality tags are unnecessary, `masterpiece, best quality` may stay, and
`score_*` should be omitted from both prompts. Its critic grounding excludes
the generic Anima positive prefix containing `score_7` and includes those
Aesthetic exceptions. CPU tests cover both pipelines' guided arithmetic,
seeds and cancellation, cache isolation and loader selection; API tests
hold saved identity and Resume apart. `smoke-anima-aesthetic.json` checks the
profile, guide, control refusals and applied saved settings in the browser.

Sources: [official release](https://huggingface.co/circlestone-labs/Anima/commit/594c27fea35648b87c86a9b4d5436a6024c820b5),
[Aesthetic prompting](https://huggingface.co/circlestone-labs/Anima#aesthetic-version-prompting),
and the shared component/conversion sources above. GPU evidence is recorded
separately in `docs/verified.md`.

## Anima 2.9B Preview v1: the expanded community checkpoint

Added 2026-10-24 as `Gazingstars123/Anima-2.9B`, separately from the
official Turbo and Aesthetic selectors. The source is
`Anima-2.9B-preview-v1.safetensors` at
`9f9cb502dbae7a616c3cc5a530633427fe735665`, SHA-256
`0b3020d1b906155f7eb30667622723e87160632c8c7a5f1c93bdce685f2a346d`.
The author's file metadata lists 5,843,204,206 bytes. Its safetensors header
was read with bounded HTTP ranges, without downloading the weights: unlike
the v1.1 files it uses `net.`, and its transformer has 40 layers rather
than 28. Mapping the header to meta tensors and comparing against the pinned
shared configs with `num_layers=40` matched all 807 converted denoiser and
118 conditioner keys and shapes. This establishes the structural conversion
contract, not real output quality.

`anima_loading.PREVIEW_RECIPE` records the prefix and layer override, so
normal CPU conversion strictly loads every tensor and caches a separate
tree. The official Base tree supplies only shared configs, Qwen3 encoder,
Qwen-Image VAE and tokenizers; the preview supplies its own learned
conditioner. `AnimaPreviewPipeline` inherits Aesthetic's callback-capable
inference interface with 30-step/CFG-4 defaults. It keeps this integration's
FlowMatch Euler shift 3; the author's Euler/sgm-uniform and other ComfyUI
combinations are separate recipes. Mu, references, user LoRAs, inpaint and
Nunchaku remain unavailable. Its later measured Refine pass is bounded to the
expanded Preview checkpoint's own 30-step/CFG-4 experiment.

The preview has its own sourced guide and critic grounding. It recommends
detailed mixed tag/prose prompts, uses `@` artist tags, and distinguishes
the absence of training score captions from a prohibition on score tags.
Its card's list of prompting ingredients does not become a checked order.
The Tags menu and Check show the inherited parent's explicit tag order as
information; the preview's order remains unchecked. The inherited parent
example and spelling rules retain their parent source.
Size guidance uses the author's first two recommended sizes, 812x1216 and
1152x1536 (about 0.99-1.77 MP); the app needs multiples of 16, so the 812
side must be adjusted. The separately mentioned 1536-square (2.36 MP) stays
labelled "iffy", outside the highlighted recommended span.

The picker retains a verified 7,302,999,907-byte source inventory (about
7.3 GB including shared components). On 2026-10-24 the serialized component
tree was measured at 7,302,999,428 bytes across 16 files, including its
conversion marker, and its file/index inventory was retained for cache checks.
HTTP checks
keep the public id in gallery scope, Resume and PNG metadata; the preview's
browser smoke checks its controls, guide and saved settings. Real FP8/model
offload renders, previews and saved metadata passed on the RTX 5080 at
1024x1024 and 1152x1536. Cancellation and same-seed repeatability also passed
at 1024x1024. The inspected samples, timings and explicitly approved RAM limits are recorded in
`docs/verified.md`; they do not establish a quality advantage or other loading
modes, batch sizes or resolutions.

Automated validation on 2026-10-24: the full suite passed 3,474 tests and
skipped four, exposing one Tags-menu source-agreement failure. After adding
the inherited informational sequence, all 342 affected guide/source/order
checks and 191 loader/API/encoder/metadata/map checks passed, as did
`smoke-anima-preview.json` on a fresh fake gallery. The full suite was not
repeated after that source-only correction.

Sources: [author's model card](https://huggingface.co/Gazingstars123/Anima-2.9B),
[pinned release](https://huggingface.co/Gazingstars123/Anima-2.9B/tree/9f9cb502dbae7a616c3cc5a530633427fe735665),
and the shared Anima/Diffusers sources above.

## Nova Anime AL v8.0 (2.9B)

Added 2026-12-03 as `Crody0901/TCAnimaMixesCrody@nova-anime-al-v8.0-2.9b`.
Crody publishes multiple Nova checkpoints in the same repository. The
selector preserves this version's identity in setups and saved images. It
resolves to `NovaAnimeAMV8029B.safetensors` (5,843,219,920 bytes) at
`7c6bbd4a6423c298d124d49a2072f9ddc30f28fd`. The CPU converter checks SHA-256
`cc10cba2072f9d14104dba715bcf273456cae31e0930cb84bd4e1a9fac045051` before
reading the weights. [Pinned upload](https://huggingface.co/Crody0901/TCAnimaMixesCrody/commit/7c6bbd4a6423c298d124d49a2072f9ddc30f28fd) ·
[File metadata](https://huggingface.co/Crody0901/TCAnimaMixesCrody/blob/7c6bbd4a6423c298d124d49a2072f9ddc30f28fd/NovaAnimeAMV8029B.safetensors)

Nova uses the 40-layer Anima transformer with the `model.diffusion_model.`
prefix and supplies its own learned conditioner. The conversion reuses the
pinned official Anima Base configs, Qwen3 encoder, Qwen-Image VAE and
tokenizers. The separate cached tree keeps the weights and reproduction
identity tied to the selected file. [Shared component tree](https://huggingface.co/circlestone-labs/Anima-Base-v1.0-Diffusers/tree/073c3a9db359c31ad0e8aa268d15775473c2176c)

The author's recipe recommends Euler a / Normal, 20–30 steps and CFG 4–6.
AuraDream's `AnimaNovaPipeline` uses FlowMatch Euler shift 3 through its
existing callback-capable Anima blocks and opens at 30 steps and CFG 5.
Refine, inpaint, references, user LoRAs and Nunchaku remain unavailable for
this recipe. [Author's release](https://civitai.com/models/3070047/nova-anime-al)

## Profiles key off the checkpoint id

`model_defaults.py` keys recommended steps/CFG/mu off the checkpoint id, not the
pipeline signature: `Krea2Pipeline` reports 28 steps at CFG 4.5, which is the
family default and wrong for Turbo. `/api/status` serves the profile and the UI
seeds its controls from it once, on load.

## mu is Turbo-only

`mu` is Turbo-only. FLUX derives its own resolution-dependent shift, so forcing
Turbo's constant on it degrades output; the profile leaves mu null there. The
panel's Mu box says "auto" while blank, where Mu applies at all, rather than
sitting empty beside True CFG's "off"; the grid's Mu axis suggests
`none,<the profile's mu>` and nothing where the profile has none, instead of
Turbo's 1.15 on every checkpoint (U87, U106).

**A fixed shift has a number** (2026-10-05). Z-Anime's, NetaYume's and
NewBie's schedulers ship a static shift 6 (mu 1.79), Z-Image's and Z-Image
Turbo's a shift of 3 (1.10), lite repos included. There a blank Mu is that
number, and nothing about it is automatic, yet the box said "auto" and a
sheet of "Mu 1, none, 2.5" laid out "Mu none | Mu 1 | Mu 2.5", the 1.79
column left of 1 with nothing to say so. The profile's `mu_static`, in every
status's defaults and set only where Mu applies and the profile sends no mu
of its own (`test_a_fixed_shift_is_the_profiles_mu_static`), says it. The
panel's and the Refine dialog's Mu placeholder is the number (`muPlaceholder`:
"1.79" where FLUX's says "auto", nothing on a dead box). The grid preview and
the sheet read Mu's none as "none (1.79)" - on the sheet its heads, the Fixed
line, the pins and the export - and the sheet sorts it at the 1.79 its head
prints, so an explicit 1.79 typed from the placeholder sits just after it (at
ln 6's 1.7918 it sat before). That holds only while every image on the sheet
is the running checkpoint's, since a record carries no profile. The
placeholder is the number alone: "auto (1.79)" is 66 px in a box with 58 at
1400x900. The stored mu stays null, the grid's word stays `none`, the
lightbox's "no Mu" is unchanged, and the Mu tips quote the number from the
profile.

Where Mu cannot apply (SDXL, Anima Turbo), the grid's Mu axis had said
"none,1.15" and kept that syntax in its tip under a greyed box. It now reads
"unavailable", and its tip and its wrapper's title quote the panel Mu tip's
reason (`syncMuWords`); the syntax help is kept as nodes
(`gridMuTipDefault`) and comes back where Mu applies.

## True CFG is its own field

On FLUX, `guidance_scale` is a distilled conditioning value, **not** CFG - a
negative prompt is silently ignored unless `true_cfg_scale > 1.0`. **Real CFG
is its own request field there**, `GenerateRequest.true_cfg` (None = off):
the two used to be set from one number, so the only reachable states were
(3.5, off) and (g, g), and a negative prompt typed at 3.5 stacked guidance
twice. `describe()` publishes `true_cfg_supported` (`"true_cfg_scale" in
_call_params`; the profile guesses it from the id until then), `/api/status`
merges it like the threshold, and where it is True `applied()` compares the
threshold against `true_cfg`, not `guidance_scale`. **The recorded `true_cfg`
means one thing on every checkpoint: the scale the negative prompt was
applied at, or None** - on Krea 2/SD3/klein that is `guidance_scale` when
the negative prompt ran, so a column, a filter (`tcfg:`), a `_GROUPS` entry
and the resume key all read the same way, and a row from before the column
(NULL) is read through `backend/schemas/generate.py` (`effective_true_cfg`) / `search.TRUE_CFG_SQL`
as "guidance_scale if there was a negative prompt", which is what ran then.
`CellKey` gained the element before the seed; `grid.run_id` names a cell
by the old six-element key whenever `true_cfg` is None, so every existing
run id survives (pinned in `tests/backend/test_grid.py`). The UI's True CFG box is
greyed - not hidden - where the knob does not exist, the negative prompt
follows whichever box decides, and Reuse fills it only on a checkpoint that
has it. Verified on the card 2026-09-08 (FLUX.1 Krea dev, fp8): a negative
prompt with no true CFG produces the byte-identical image to no negative
prompt; with true CFG 1.5 a different, reproducible one at ~1.65x the time.
On the default checkpoint the negative box is therefore greyed on every fresh
page, with the box that wakes it a field's height below. While it is greyed and
the checkpoint takes a negative at all, a "Set True CFG" (or "Set CFG") button
after the note that names that box focuses and selects it and writes nothing
(`focusNegativeKnob`): a value is the checkpoint's, about 4 on Qwen-Image,
none on schnell. The field is a `<div>` with a `<label for="negative">`, as
the Prompt field is: inside a `<label>` the button became the label's control
and the textarea lost its name (U100). The button first sat in the box's
corner, to cost no height, with `pointer-events: none` on the greyed box so a
press on it reached the field and did the same. Both went: the button lay over
the box's own text, a carried-over negative being what someone looking at a
greyed box is reading, and the greyed box no longer took the wheel, so such a
negative could be read only to its second line. In the caption it costs
nothing where the note already wraps (the 330 px panel) and a line on a wide
one.

**Two things the review offered for the greyed box were not built, by
decision.** A press on the box itself reaching True CFG or CFG (U100's
optional part) is the `pointer-events: none` above, and it went for the
reason given: a long carried-over negative could no longer be scrolled or
read. The review plan's step 13 collapsed the dead box to one line; with its
overflow hidden that would hide the same negative, which the box keeps
readable on purpose, and the caption's button already covers what the press
was for. Only a checkpoint that takes no negative at all (klein) is its
caption alone (`.unsupported`), since nothing can ever wake its box.

**The caption names a cost only where it is the field's own** (2026-10-05).
It said "(needs CFG > 1 — ~2× slower)" under a live box too, which was wrong
wherever CFG is the knob: above the threshold the uncond pass runs whatever
the box holds - against an empty prompt where it is blank (Lumina 2 and SDXL
above 1, Z-Image and Krea 2 from 0) - so a live box costs nothing more. Under
True CFG the text alone adds the uncond pass, and greyed, waking it means
raising CFG; those two keep the cost. Live where CFG is the knob it reads
"(runs at CFG > N, no extra cost)", and "(for grid cells above CFG N)" where
only an open grid's axis reaches past the threshold. Each is kept as short as
the greyed caption: "(runs while CFG > N; no extra cost at this CFG)" wrapped
beside the label at 1400x900 and 2048x1040 at 125% and moved the box, and
everything under it, down a line - and at the threshold the caption changed
height as CFG crossed it. `#negative` is described by that note
(`aria-describedby="neg-note"`), so a greyed box says why to a screen reader
too. The Refine dialog's negative caption uses the same words for the same
state (`syncRefine`): "(runs at CFG > N, no extra cost)" where CFG is the knob
and the box is live, and "(needs CFG > N — ~2× slower)", or True CFG, where it
is greyed or True CFG is the knob; it had read "(needs CFG > N)" under a live
box too (2026-10-05). Live under True CFG every one of them (the panel's and
the three dialogs') now reads "(~2× slower; one space counts)": the
cost stays, and "needs True CFG > 1" said nothing once True CFG was above 1,
while a lone space became a negative there (2026-10-17, PA#6; the prompt
analyser's open questions). "(~2× slower; a single space counts)", the
first wording, wrapped beside the label at 1400x900 (its last word on a
second line); "one space" fits, with about 13 px to spare there.

**FLUX.1's CFG box is named "CFG (distilled)".** The box is the distilled
guidance value, and the label said CFG, the one word every other checkpoint
uses for real guidance (U87's optional qualifier, built 2026-10-05). The
profile's `cfg_label` is the one hint that is a name: `applyHints` writes it
on `#cfg-label`, `#grid-cfg-label` and the Refine dialog's
`#refine-cfg-label` (which had said plain CFG beside the panel's distilled
one), plain "CFG" where a status has none,
and `hints_for` drops it where a loaded pipeline's negative-prompt answer
replaces the CFG tip; `krea-dev` carries it as the flux profile carries
everything. No other profile has one: schnell's box is ignored and klein's
guidance is baked in, which their tips say. The longer name had to fit the
sampling row, whose names now keep to one line by a `white-space: nowrap` on
the `<label>` alone, with `min-width: min-content` on each box and the
counters' padding (62/86/62/62 px at 1400, Mu's "auto" whole). The first
version put the nowrap on the whole label line, which holds each ? badge and
its tip: every one of the row's four tips then ran out of its 238 px box, on
every checkpoint - True CFG's to 1,563 px at 1400, with a sideways scrollbar.
`.tip` now sets `white-space: normal` itself, so no caption or label line
can hand it a nowrap.

## FLUX.2 klein: no negative prompt, and the threshold rule

**FLUX.2 [klein]** (`Flux2KleinPipeline`, in diffusers 0.40) loads through the
same loader, but its ids contain `flux`, so `model_defaults.py` has `klein-base`
and `klein` entries *ahead of* `flux`: distilled klein is 4 steps and ignores
guidance (the pipeline warns above 1), base is 50 steps at real CFG 4.0. Its
`__call__` has **no `negative_prompt`** - only embeds, and base's uncond pass
runs against `""` - so the profile carries `negative_prompt_supported: False`,
`describe()` reports `"negative_prompt" in _call_params` once loaded,
`/api/status` merges it the way it merges `cfg_threshold`, and the UI greys the
field for the checkpoint rather than for the value. `cfg_threshold()`:
`true_cfg_scale` present -> 1.0 (FLUX.1); else `negative_prompt` present
**and the pipeline class is in `_GUIDES_FROM_ZERO`** (`Krea2Pipeline`, the
`ZImage*` family - the only nine of 131 diffusers pipelines whose
`do_classifier_free_guidance` is `> 0`) -> 0.0; else 1.0 (klein's classic
`guidance_scale > 1` gate, and SD3/SDXL/Chroma/Lumina 2's). "Has
`negative_prompt`" alone used to read 0.0, which made loading SD3 make
`/api/status` *less* accurate than the profile's guess. `hints_for` takes
the live `negative_prompt_supported` as well as the threshold, so the CFG
tooltip cannot contradict the greyed-out field. `load()` refuses a pipeline
whose `__call__` lacks `generator` or `callback_on_step_end`
(`_REQUIRED_PARAMS`): dropped silently, the first meant unseeded noise under
a recorded seed and the second a Cancel that never lands. Verified 2026-09-05 via Nunchaku NVFP4 on the
5080: 1 MP in 4.0 s at 2.9 GiB peak, 2 MP in 4.6 s at 3.4 GiB. Its pipeline also lacks
`enable_vae_tiling`/`enable_vae_slicing`; the loader falls through to the same
switches on `pipe.vae`. Its mu is empirical (sequence length and step count),
so the profile leaves mu null and `schedule.forced_mu` stays out of the way. Text
encoder is a plain `Qwen3ForCausalLM` (transformers), so the fp8 path
quantizes it like any other; the 4B's is 8 GB in bf16, bigger than its
7.75 GB transformer.

## FLUX.1 dev and schnell, Z-Image Turbo, Qwen-Image

**FLUX.1 [dev], FLUX.1 [schnell] and Z-Image Turbo are in the catalogue**
(`launch.py`), each with a lite-infer re-upload so the nunchaku menu offers
them. dev is the `flux` profile as it stands. schnell has its own entry
*ahead of* `flux`: 4 steps, guidance 0 - its transformer has
`guidance_embeds: false`, so the CFG box never reaches the model and only
True CFG does - and a scheduler shipped `use_dynamic_shifting: false,
shift: 1.0`, i.e. unshifted. Z-Image Turbo is `ZImagePipeline` (6B, Qwen3
text encoder): 8 steps, CFG 0, and it guides from zero like Krea 2, which
`_GUIDES_FROM_ZERO` already covered; `z-image-turbo` sits ahead of a
`z-image` entry carrying the pipeline's own 50 / 5.0. It ships the FLUX
`AutoencoderKL` and normalises latents the FLUX way, so the fitted preview
matrix applies - but its latents are never packed and it has no
`_unpack_latents`, so `latent_preview.unpack` passes a 4-D latent through
and still answers None for a 3-D packed sequence with no hook (klein). Its
scheduler is `use_dynamic_shifting: false, shift: 3.0`: the pipeline
computes a resolution-dependent mu and the scheduler ignores it, so a blank
mu is a fixed shift of 3 (mu = ln 3) and a typed one goes through the
static-shift fallback and lands exactly. `test_launch.py` derives the
"another repo id" option number from the catalogue's length. Measured
2026-09-08 under Nunchaku NVFP4 on the 5080, model offload, the CLI
in-process with torch's peak allocated (`~/local-diffusion/measure.py` in WSL):
Z-Image Turbo 1 MP in 8 s at 4.1 GiB, 2 MP in 14.5 s at 4.6 GiB, an 11 s
load, and preview frames at steps 2/4/6 of 8 in the right colours; FLUX.1
dev 1 MP in 30 s and 2 MP in 48 s at 7.4 / 7.8 GiB; schnell 1 MP in
16-23 s and 2 MP in 25 s at the same peaks - most of a schnell image is the
per-image cost that does not scale with steps (T5 under bitsandbytes NF4,
the weight transfer), so it is not the speed win Z-Image is. The desktop
holds about 5,200-6,100 MiB of the card while Unreal Editor and the browsers
are open, and a run that lands within a gigabyte of the top spills into system
RAM (schnell's 2 MP read 35-45 s that way and 25 s after the baseline fell to
1,270 MiB). **Qwen-Image is in the catalogue too** (`QwenImagePipeline`, Krea
2's parent: same VAE, same unpack hook, FLUX-style `true_cfg_scale`), with
a `qwen-image` profile - 50 steps, guidance 1.0 which the transformer
ignores, true CFG separate at threshold 1.0 - and **the pipeline runs its
uncond pass only when a negative prompt is present**, the same gate FLUX.1
has; the True CFG hint says to type one. Measured the same way with true
CFG 4 and a negative prompt: 11.75 GiB peak at 1 MP and 12.1 GiB at 2 MP,
78 s per 1 MP image and 152 s at 2 MP once warm (210 s for the first of a
session), a 22 s load, and the rows record true CFG 4 and the negative
prompt. Its lite-infer re-upload is 12 GB of transformer at NVFP4.

## ERNIE-Image Turbo: the prompt rewriter, and a mu with no way in

**ERNIE-Image Turbo is in the catalogue** (`baidu/ERNIE-Image-Turbo`,
`ErnieImagePipeline` in diffusers 0.40; Baidu's 8B single-stream DiT, Apache
2.0), with lite-infer's re-upload - named without the `_r32` the other lite
ids carry, so the entry spells its id out instead of using `_LITE`. The
profile is `ernie-image-turbo` ahead of an `ernie-image` family entry at the
pipeline's own 50 / 4.0: 8 steps at guidance 1.0. Its
`do_classifier_free_guidance` is the classic `> 1.0`, so `cfg_threshold()`'s
else-branch answers 1.0 with no change to `_GUIDES_FROM_ZERO`; it takes a
`negative_prompt` and no `true_cfg_scale`, so to the controls it is klein
with the negative prompt back. **Its repo carries a prompt rewriter**: `pe`,
a 7.7 GB bf16 Ministral 3B with its own tokenizer, in the class's
`_optional_components`, and `__call__` defaults `use_pe=True`, under which
every prompt is rewritten by `pe.generate(do_sample=True, temperature=0.6)`
before it is encoded. A hidden rewrite would make the recorded prompt differ
from what the model saw and the image seed would not reproduce the whole
operation. `loading.UNUSED_COMPONENTS` therefore still maps the class name to the
two components and ordinary `load()` reads `model_index.json` ahead of the
weights (`_unused_components`) to pass `pe=None, pe_tokenizer=None` - **to the
concrete class named by the index**, not to `DiffusionPipeline`. The base
class resolves the same class from the same file, but `_get_signature_keys`
is a classmethod that reads `cls._optional_components`, which on the base is
empty: through it `pe` is not an expected module, `pe=None` becomes a pipeline
kwarg, `download()` never filters `pe/` out and the loop loads the model - seen
on the card (7.7 GB pulled at load, 11 GB of RAM taken, never called) before
the switch. Through `ErnieImagePipeline.from_pretrained` the two are passed
components: `download()` drops their folders from `allow_patterns` and
`load_module` skips them.

The explicit **Expand** editor action is the exception. `POST
/api/prompt/expand` waits for the normal model load, refuses to cut ahead of
an image job, then loads `pe` and `pe_tokenizer` from the component classes in
the same manifest on first use. They are registered on the pipeline and its
configured offload hooks are rebuilt so the large rewriter moves to the chosen
card only for its call. The selected width and height reach ERNIE's JSON user
message; the sampled result replaces the textarea only if the user has not
edited it while the load was in flight (held under it where the box was typed
over: Expand on the page, below). Later expansions reuse the component
until Unload. `generate()` still sets `use_pe=False` wherever the switch
exists: the expanded text is visible, editable, and is exactly what the row and
PNG record. The rewriter's bundled chat template contains its Chinese system
instruction and does not render an added system-role message, so asking the
same model for English through `_enhance_prompt_with_pe(system_prompt=...)`
does nothing. After expansion, a separate
[`Helsinki-NLP/opus-mt-zh-en`](https://huggingface.co/Helsinki-NLP/opus-mt-zh-en)
Marian model therefore translates the result. It is a 312 MB, CC-BY-4.0,
Chinese-to-English checkpoint loaded lazily through the Transformers and
SentencePiece packages already in the app, kept on CPU so it never disturbs
the image pipeline's offload chain, and dropped by Unload. The Chinese text
remains in the editor and is the only prompt sent and recorded; the English is
a read-only aid, cleared by the first edit of the prompt it translates.
Measured on the card 2026-10-25, that aid loses most of a whole expansion:
`MarianTranslator._chunks` packs sentences up to the token limit, so an
expansion goes in as one chunk, and Marian translates part of it and drops
the rest with no error, where one sentence at a time keeps every one
(`docs/verified.md`, Behaviour, the Marian row). Fixed 2026-10-25 (`GEN#21`):
`_chunks` now sends one sentence per sequence - split after `。！？；!?;`, a
newline, or a full stop before whitespace - all in one `generate()` batch,
cutting only a sentence longer than the token limit, at the limit, and the
English joins them with spaces; in tests, not re-measured on the card.
Fixed 2026-10-26 (`GEN#26`): the source chunk budget and total tokenizer
input limit are distinct, so EOS no longer replaces the last source token
of a full chunk. CPU regression tests and the cached offline Marian
tokenizer preserve every input token at the boundary; no model inference
or translation-quality qualification was performed
([evidence](../maintainer/reviews/review-2026-10-26-todo.md#gen26-marian-truncates-a-full-sentence-chunk)).
Translation failure is
returned separately so a useful multi-GB expansion is not thrown away. The
index read is a try/except that yields nothing on failure - an optimisation,
not a gate - and the tests' conftest now refuses `loading.hub_file` for every test,
since a stubbed `from_pretrained` had been the only thing between a loader
test and the Hub. **mu has no way in**: the pipeline builds `linspace(1, 0)`
itself and hands it to a scheduler shipped `use_dynamic_shifting: false,
shift: 4.0`, and `__call__` takes no `sigmas` and no `mu`, so `_mu_supported`
answers False, `applied()` drops the value and the row records none; the
shift that lands is the constant 4 (mu = ln 4), which the hint says. Sides
are multiples of 16 (`AutoencoderKLFlux2`, 32 latent channels, 2x2-patchified
into the 128 channels the callback carries as a 4-D tensor), which every
preset already is; `factors_for` has no map for that VAE, so the preview
switches itself off once at DEBUG and the cell pays nothing for it - a fit
would need the card and the pipeline's `bn_mean`/`bn_std` normalisation.
Baidu lists 1 MP shapes only; 2 MP and 4 MP render. **Measured 2026-09-08
in the evening**, Nunchaku NVFP4 on the 5080 with model offload, the CLI
in-process (`~/local-diffusion/measure.py`), Z-Image Turbo re-run the same
evening for a like-for-like: ERNIE 1 MP in 9.6-10.2 s once warm (17-18 s
for the first image of a process, 22 s load) at 5.2 GiB, 2 MP in 24.3 s at
5.9 GiB, a 4 MP pair in one call in 48.6 s at 10.3 GiB allocated / 12.0 GiB
reserved; Z-Image 10.6 s, 12.8 s and 23.5 s at 4.1 / 4.6 / 7.4 GiB (11.8
reserved) - level at 1 MP, twice the time above it. **Under Nunchaku a seed
does not reproduce bit-for-bit**: the same request in two processes gave
two hashes on both checkpoints, Z-Image's pair 4.5/255 apart on average
with 17% of pixels off by more than 8 (a different seed: 36/255, 85%),
ERNIE's 14-24/255 and 58-75% (a different seed: 41/255, 94%) - visibly
different details on the 8-step model, not rounding. The fp8 path on
Windows reproduces (see `docs/verified.md`), so a duplicate count or a re-render
hash is that path's guarantee only. 2026-10-25 showed it is not even
within one process (`docs/verified.md`, Behaviour, the Nunchaku row: a repeat
inpaint 0.7-0.8 levels off, text-to-image later in the process 3.8-10.8);
the same acceptance covers it (`docs/rules.md` keeps the duplicate count
and a re-render's hash as the fp8 path's guarantee only, and
`docs/usage.md` says Nunchaku is not bitwise reproducible). One measurement trap: right after WSL
reclaimed memory (`Cached: 0`) Z-Image read 17-19 s per image, 10.6 s on the
next run; the card was idle and boosting fine. And the 7.7 GB the base-class
load had pulled was deleted from the cache before the concrete-class load
was verified, so that fetching nothing was observable.

Baidu's card lists its seven 1 MP sizes under "Recommended Parameters"
(checked 2026-10-05). Both ERNIE guides now carry them as `resolutions` and
their framings as `aspects`: 1:1, 3:4/4:3 and 2:3/3:2 are those sizes exactly at
1 MP, and the 9:16/16:9 preset (768x1360) stands for 768x1376, which the size tip
says. Before this every 1 MP preset counted as in the guide, 12:5 included, so
the strip carried no marks, and Baidu's own 768x1376 typed in was not recognised
(The prompting guide: a typed size takes the nearest framing).

**Expand on the page** (2026-10-05 area review; the 2026-10-04 review never
covered Expand). Expand is held as every other held button is: aria-disabled
with the reason as its title (`syncExpandButton`, its one writer: while it
runs, during this page's job or another tab's, during a critique, or with the
server offline), never `disabled`. A first use runs for minutes, and the
disabled button had dropped a keyboard user's focus to `<body>` for all of them
and after every failure, while a press during a job or a critique did nothing
and said nothing. A press on it held now says why, as a sentence, through
`expandSay`: this page's job's reason is a job note gone at the job's end
(`jobNote`), another tab's is said until that job ends (`elsewhereNote`), and
while a Reuse's Undo holds the panel's line it is said under the prompt, never
over the Undo - written into the panel's line, it had taken the Undo and the
panel it would have put back. A press while it runs says what the result will do as things
stand (`expandOutcome`, the test its end applies): written in, held, or dropped.
Running, it reads "Expand…": "Expanding…" was 23 px wider, and at 1400 px
wrapped Reset onto a second caption line, moving the prompt box down for the
length of the request; reserving that width would have made the wrap
permanent. Once the caption's buttons grew to `--fs-sm` under 1800 px, the
idle row was exactly full at 1400 px and even "Expand…"'s 9 px wrapped Reset
again (smoke-ernie, 2026-10-27). Running, the button now keeps the width it
had idle - `syncExpandButton` locks it as the label changes - and `.running`
gives its side padding to the ellipsis: trimming the padding by a measured
2 px held only while the ellipsis measured what it did, a locked width holds
at any font or DPR (measured unchanged at 1400x900, DPR 1 and 1.25).

What a first use costs is the status's to say, from file checks only, as the
critic's `describe()` is (`ModelStatus.prompt_expander`, `ExpanderStatus`:
`loaded`, `fetch` [{name, bytes, step}], `fetch_bytes`; from
`backend.prompt_expander_status()`, `loading.prompt_expander_cached` and
`MarianTranslator.cached()`): the rewriter's `pe/model.safetensors`
(`loading.PROMPT_EXPANDER_BYTES`, step `expand`) and the translator's `.bin`
(`translation.MODEL_BYTES`, step `translate`), which the page prints as about
7.1 GiB and about 297.6 MiB (`humanBytes`, binary units, as the critic's line). It
says so in Expand's title before the press and, each at its own step, in the
line under the prompt while it runs. The translator's load turns off
Transformers' safetensors conversion for itself (`DISABLE_SAFETENSORS_CONVERSION`
inside `_without_conversion`, the previous value put back after the load):
having loaded the `.bin`, Transformers had started a thread that fetched the
conversion bot's safetensors copy from an open pull request on the repository -
a second 312 MB, in the user's cache two minutes after the first, never read and
never named. The running line says what the expansion waits on, in the server's
order - first the card, while something else holds it (another tab's critic or
Expand, or a job another tab queued during the load: `ModelStatus.card_holder`);
then the model's load, the rewriter's first download or its load, the
expansion, then the translator's first download - beside an aria-hidden clock,
following the status (`syncExpandRunning`). Another tab's critique or Expand
holds the card through `run_when_idle`, and the load waits for it too: the line
had said "Expanding…" for the whole of their run (2026-10-05). The press sends
a `ticket` of its own (`PromptExpansionRequest.ticket`, a random id), which the
status answers as `card_ticket` while that expansion holds the card, so the
page tells its own press from another tab's ("Waiting for the card, which
another tab's Expand has, then …"); `refreshStatus` asks for the line again as
the holder or the ticket changes. The status is asked a quarter second
after the press, so the topbar says loading at once, and again as Expand ends,
so the title stops naming a download that is done. The line takes a line of the
panel's flow, as a held expansion does (`data-kind`): as the overlay a 15 s
Example note is, over a live negative box (ERNIE at CFG above 1), it hid the
box's caption and first lines for minutes.

Everything Expand says about the box goes in the note under the prompt
(`#prompt-note`, `showPromptNote`), where it was pressed. In the panel's line
under Generate it was out of sight at 1400x900, and its last word there wrote
over a Reset's or a Reuse's Undo still on offer, taking the button and the
panel it would have put back. The note holds one thing at a time, by
`promptUndo.kind`: 'write' (an Example's or an expansion's Undo, gone once the
box holds anything else), 'info' (gone the same way, with no button), 'reset'
(Reset's Undo, under Reset's own rule, lying in the emptied box itself,
`data-at="box"`, at every width and never in the flow), and 'running' and 'held' (Expand's
running line and a held expansion), which typing does not take, have no timer,
and so always take a line of the flow. Each expires after its time unless focus
is on its buttons, and `onDrop` runs whatever takes it; a Reuse's Undo and this
note retire each other. Its failures go to the panel's line, said as Expand's
("Expand did not finish: <reason>. The prompt is unchanged.", the class name
dropped server-side by `backend/api/prompt.py` (`expand_detail`), which keeps it for a message of
one word, the log always), and while a Reuse's Undo holds that line they go
under the prompt instead, as a 20 s note (`expandSay`). A load that failed is a
503, which the page answers with a pointer to the viewer's card: repeated in red
with its backticks, the sentence was said twice. Beside images, where there is
no card, the sentence is said once with its commands in quotation marks. What
the server would refuse in pydantic's words - a prompt past 4,000 characters
(`EXPAND_MAX_CHARS`, held equal to `PromptExpansionRequest`'s `max_length` by
`tests/backend/test_ernie.py`), a W or H that is not whole pixels in range - is refused
at its box, in the panel's words.

A result whose box changed while it ran is still never written over the change,
but it is no longer thrown away when the change was typing: it is sampled and
cannot be made again exactly, so it is held under the prompt (Use it, Discard).
Where the box was rewritten whole - a Reset, a Reuse, an Example, a Use
(`replaceBoxText`'s `replacingBox`) - the user replaced it on purpose, and the
result goes without a word. An Example's Undo or a held expansion that the
running line took is offered again where the expansion fails. The write is
`rewriteBox`'s, with an Undo of its own - "Prompt expanded: …" - that brings
back the replaced prompt's English too, and Ctrl+Z gives the replaced text back:
assigning `.value` had emptied the undo history, so an expansion, a long rewrite
that is hard to get again, could not be undone. The caret and both boxes' scroll
start at the top: the caret at the end had scrolled a long expansion's opening
lines out of the box. The translation is shown after the write, whose input
event clears one.

The English is no longer cleared at the click, so a failed second Expand leaves
the first one's; only another expansion or a change of the prompt clears it. It
rides in `panelState()`, so Reset's and Reuse's Undo and a reload bring it back
while the prompt is the one it translates. From 1800 px it heads the results
(`placeTranslation`) as a box of its own, as tall as its text up to 40vh, with the
expansion's note at its end: in the panel its four rows showed a fifth of a long
expansion, and the field and a note in the panel's flow (ERNIE's negative is
greyed at CFG 1, which keeps the note in the flow) pushed Generate below a
2048x1040 window at 125% while the results column stood idle. The viewer and the
gallery move down by the box's height when an expansion lands; that is the
user's own press. Beside the docked check it takes the first row of the columns
left of it, with the viewer and `#recent` a row down (CSS, the no-chips variant
only, since ERNIE's prose never shows chips; its rows repeat the dock's
selector, so a change to the dock changes them too). Made a div so the note could
sit in it, its label names only "English translation"; the hint
(`#prompt-translation-hint`) is the box's description (`aria-describedby`) and no
longer says the Chinese prompt is "above", which it is not at the head of the
results. Before the Stop control below was built on 2026-10-18, there was
no Cancel action: the server held the generation gate until expansion ended,
so releasing the page would only queue a Generate behind it.

### Stop Expand, 2026-10-18

Stop abandons one ticket and restores the editor immediately. It aborts
the browser request and asks the server to stop that ticket; the server's
managed worker keeps ownership until the actual synchronous stage ends.
Checks surround load, prompt-expander download/rewrite and translation.
Later stages and the answer are discarded. A cancelled run_when_idle await
continues awaiting its executor worker under the same gate, so cancellation
cannot overlap image generation with an unfinished rewrite. Translation is
CPU-only and does not own that gate. A new expansion has a new ticket;
old success, failure and Stop replies cannot modify it. Opaque calls are
allowed to finish into their caches. CPU/fake-browser evidence is recorded
under F8 in the 2026-10-12 review; real card behavior is unmeasured.

## Animagine XL 4.0: an SDXL schedule is not a Mu

**Animagine XL 4.0 Opt is in the catalogue**
(`cagliostrolab/animagine-xl-4.0`, CreativeML Open RAIL++-M and open). The
repository publishes a normal `StableDiffusionXLPipeline`: two CLIP encoders,
an SDXL UNet, `AutoencoderKL` and an Euler scheduler. Its Diffusers component
weights total about 6.5 GiB. The 2025-02-13 Opt commit changed the component
tree's UNet as well as adding `animagine-xl-4.0-opt.safetensors` at the root,
so `DiffusionPipeline.from_pretrained` gets Opt without a single-file loader.
That commit also changed the manifest from `EulerAncestralDiscreteScheduler`
to `EulerDiscreteScheduler`. The model card still calls Euler Ancestral the
preferred sampler, but the detailed example does not replace the manifest's
scheduler. Follow the current checkpoint rather than overriding it from stale
prose; a sampler control would need to become part of `CellKey`, the PNG and
the database before it could be changed reproducibly.

**A `sigmas` parameter is not proof of flow matching.** Current
`StableDiffusionXLPipeline.__call__` takes custom sigmas, so the old generic
`_mu_supported` test would have treated Animagine's epsilon-prediction Euler
scheduler as flow matching and replaced its schedule with `schedule.shifted_sigmas`.
Mu now requires a scheduler class from the `FlowMatch` family first. The
capability is part of the checkpoint profile before load and `describe()`
after load, so the main Mu box and its grid axis are disabled as well as a
stray request being dropped from the record. This also gives ERNIE's known
no-Mu pipeline the disabled control its tooltip had already promised.

**Use the checkpoint's tag vocabulary.** The model card says natural-language
input may not be effective. Its order is person count, character, series,
rating, the remaining subject/pose/scene tags, and quality tags last; both CLIP
tokenizers stop at 77 tokens. It recommends 25-28 steps (28), CFG 4-7 (5), a
specific negative prompt, and nine roughly-1-MP shapes. The six previously
missing aspects - 9:7, 7:4 and 12:5 plus their inverses - now use the card's
exact 1 MP dimensions. The existing 3:2 pair keeps ERNIE-Image's nearby sizes,
and every Animagine aspect is available across all four tiers. Its guide also
names those nine ratios in `aspects`: recommendation highlighting requires both
the named framing and the pixel range, so unrelated 1 MP presets such as 16:9
do not turn green merely because their area is close. `resolutions` carries the
card's exact nine dimension pairs for free-form W/H input; exact matching admits
the rounded 1216x832 "3:2" without loosely aliasing 16:9 to nearby 7:4.

**The Tags picker is guide data, not a hard-coded Animagine branch.**
`PromptGuide.tag_helper` carries the card's person-count, rating, quality and
score vocabularies, its `year {n}` form, recommended quality suffix and negative
prompt. The button appears only when that object is present. Each tag is an
explicit editor action at the current caret; active tags toggle off, exclusive
person/rating choices replace one another, and the suffix action moves that
known set to the end. Character, series, subject, pose and scene stay free text
because the card describes those slots but publishes no finite vocabulary for
them. The helper drops under the prompt box, the box's width, over the
negative prompt and the sizes: hung from its button it covered 209 of the
box's 296 px, caret included, so its own "insert at the prompt caret" pointed
at a caret nobody could see, and a click in the box to move it closed the
helper. A click in the box now moves the caret and leaves the helper open,
and its second line names the place - "A tag goes after "absurdres", at the
end" - recomputed on every insert and caret move (since 2026-10-08 it names
the steps that fit there too: "One order, three places" below). It does not slot tags
itself: the documented order differs per checkpoint (Kohaku's rating is
last, Illustrious's third, WAI's folded into subject and scene), the page
has no order of its own, and Check's Use reordered places them. The text is
the chips' 12 px, and the window is its only height cap: at that size
Animagine's helper is 573 px and outgrew the 520 px it had, its closing note
behind a scrollbar. Opened from the keyboard it takes focus; Escape gives focus
back to its button. Typing in the box with the helper open brings the
suggestion list over it, and an Escape there closes that list alone (the
document's Escape skips one already taken); the next closes the helper, and
the one after that an open prompt check (The prompt analyser). The
prompt remains visible, editable, persisted and recorded exactly as
before; the helper never rewrites on generation. Its documented limitations
are text, difficult anatomy, multiple characters, post-cutoff
characters and degradation at high resolutions such as 1536x1536. Sources,
checked 2026-09-10: the model card and repository
(<https://huggingface.co/cagliostrolab/animagine-xl-4.0>) and the Opt commit
(<https://huggingface.co/cagliostrolab/animagine-xl-4.0/commit/4688bebb86806957f6f83c39f2573161630e22db>).
The class signature, profile, guide and no-Mu application have automated
coverage. The user then confirmed on 2026-09-10 that the weights loaded and
the output looked good on this card; the exact quantizer and offload mode were
not recorded. Speed, VRAM, LoRA behavior, live-preview fit and torchao
quantization therefore remain unmeasured.

**The complete vocabulary is Danbooru's, not a list in the checkpoint.** The
maintainer explicitly says XL 4.0 ships no wildcard or character list because
it trained from nearly all Danbooru image data, and directs users to Danbooru's
counts. Danbooru's official `/tags.json` API supplies canonical names,
categories, post counts, normalized multi-name lookup and alias-aware prefix
search. `backend.tags` proxies that fixed HTTPS origin off the event loop and
caches prefixes, exact hits and misses; the browser sends only the active tag
prefix, or the comma-separated tag names with the prompt they were split from
(which stays on the local server, for the order slots below), never an image
or another generation setting; only tag names reach Danbooru.
Suggestions exclude empty/deprecated tags and anything created after the
checkpoint's 2025-01-07 knowledge cutoff. Model-card-only controls such as
`great score` and `year 2023` validate locally; finite special tags are also
merged into autocomplete and remain available offline, where they are the
whole list. They used to be merged ahead of every remote result, which made
"gre" offer `great score` before `green hair` and "lo" offer `low quality`
first - the item Enter and Tab take. `tags.rank_suggestions` orders the
list: an exact match, then names with the query at the start of any word,
then inside a word or through an alias only; within that the index's post-count order, a guide
tag going ahead of it only once the query covers half of it ("high s" is
heading for `high score`); and a tag of the guide's recommended negative
prompt is never first unless typed whole. The page selects the first item
only from three typed characters and when it starts with them, in the box,
in the chip editor and in the Refine dialog's prompt alike, so Tab after "lo"
moves on and Enter is a line break; ArrowDown still selects. The index was
asked for names starting with the query and the list ranked those ahead of a
later word's, so "hair" listed `hair ornament`, `hair ribbon`, `hairband`
and never `short hair` or `medium hair` - no way to ask what hair there is.
It is now asked for the query anywhere (`*hair*`, 20 by post count), and a
later word ranks with the first.
The negative box, a Danbooru tag list on these checkpoints, had no list,
and the ranking's demotion of the guide's negative tags would be backwards
there. Since `PA#12` (2026-10-30) it has its own, floating under the box as
the Refine dialog's prompt's does, asked with `field=negative`, where the
server demotes nothing (and promotes nothing: no author sentence asks for
it); no Find tag row, since the finder writes into the prompt, and none
while the box is greyed
([review-2026-10-29-backlog.md](../maintainer/reviews/review-2026-10-29-backlog.md#pa12-tag-suggestions-in-the-negative-prompt)).
The Grid's Prompt variables box and Swap tags' Find and Replace boxes had
none either (`PA#16`, 2026-11-12): on Animagine, `red hair -> silver_hiar`
over 40 picked images queued 40 rerenders of a misspelt tag. Both now take
the editor list. The grid box asks about the value at the caret, bounded
by `|` and commas, since a value may hold several comma items; the name and
the empty-value words (`grid.NONE_TOKENS`: `none`, `off`, `-`...) are the
grid's own, never asked about, or Enter would turn `off` into a preselected
`off shoulder` and fill a cell meant to be empty. Swap tags has one list for the dialog,
fixed to the window under the focused box, because the rows are a
scrolling box that clipped a list inside a row. Each Replace box also gets
an advisory verdict (one `/api/tags/validate` for every row, the texts
joined as one prompt so contextual prose is not called a bad tag), on the
box and in one line kept while empty so nothing moves; the item still
being typed waits for the box to lose the focus, as the chips' does.
It never holds Queue: a tag the index lacks may be a new or private one,
and the chips never block Generate either
([review-2026-11-12-todo.md](../maintainer/reviews/review-2026-11-12-todo.md#pa16-tag-help-in-grid-values-and-swap-tags-fields)).
**Find tag** (2026-10-22, user request): a cowlick on top of the head is
`ahoge`, which no completion of "cowlick" reaches. Danbooru's wiki says
what each tag shows, so the server searches page text (`body_matches`),
keeps the general tags with posts at the cutoff - a character's page lists
the trait among many, which made "cowlick" answer characters - and shows
each with its page's first sentence, since a page that only mentions the
words is found too ("looking over shoulder" brings general tags whose
pages merely use the phrase). Unordered, the index answers the 100
matching pages edited last, mostly characters: "smile" missed `smile` and
"long hair" `long_hair`, so the search is ordered by post count, and the
tag named the words is asked for too (`long_sleeves`'s page never says
"long sleeves"). Measured live after that: "cowlick" gives `cowlick` then
`ahoge` (whose page says when to use which), "stupid hair" `ahoge`,
"smile" `smile`, `closed mouth`, `:d`, "long sleeves" its own tag first.
Where it opens took three tries. A section at the foot of the Tags helper:
Animagine's helper already filled a 900 px window with 9 px to spare, so
the helper scrolled and the finder sat below the fold. A "Find tag" button
beside Tags: the Prompt caption has no width left at 1400 px, and the
button wrapped Reset to a second line, moving the panel. It is the last
row of the suggestion list instead, which costs no room and is there
exactly when the typed words complete to no tag; the first pick replaces
those words, as a suggestion would. A local LLM proposing tags was
considered and set aside: it needs the GPU idle and can invent; the wiki
is the authors' own words. The list calls the guide's own tags
`guide`, as the chips do.
A green chip means a model tag
or a nonempty Danbooru tag at the cutoff; red means unknown, deprecated,
empty or too new, with the reason as a `code` beside the sentence
(`not_found`, `deprecated`, `empty`, `no_date`, `after_cutoff`): a tag too
new for the checkpoint shows ⏲ where a typo shows ?, red either way, since
the fixes differ, and matching the sentence would break with its wording.
A name Danbooru aliases (`twin tails`, filed as `twintails`) is `alias`
(`PA#17`, 2026-11-13): Danbooru keeps the antecedent as an empty tag, or
none, so it read "Danbooru tag has no posts" and Check left it unplaced. A
missing or empty name is asked of the active `/tag_aliases.json` once, then
the consequent's own row, both cached; a consequent that is itself no usable
tag at the cutoff is not offered, and no chain is followed. The verdict
stays red (a checkpoint trained on Danbooru's captions saw the consequent),
names the consequent in its reason and the chip's label, and carries its
category and post count, so Check places it. This is Danbooru's own
redirect, not the "did you mean" the 2026-10-04 review declined (U113). A
failed alias lookup caches nothing and leaves the verdict as it was.
An unavailable API makes ordinary tags unchecked, not invalid, and never
blocks generation: presence in the index is useful
evidence, not proof that a particular caption reached training. The one
exception needs no index: an item longer than any tag (`tags.TAG_NAME_MAX`,
200 characters, such as a hybrid prompt's sentence) is answered unknown
(`tags.too_long_result`: `code` not_found, "longer than any Danbooru tag")
without asking it, reachable or not (`tag_lookup.lookup_tags`,
`tags.unchecked_results`), and only a blank item or one past 4000 characters
is refused (`TagValidationRequest`). Every item had been bounded at 200, so
one 213-character sentence on Kohaku refused the whole request (a 422), and
the tray read "Danbooru unreachable" (2026-10-05). These remain the raw
dictionary answers; the contextual hybrid presentation built on 2026-10-26
(under Kohaku below) can display that sentence as prose without changing
its lexical verdict. A grid placeholder
whole, `{hair}` (`prompt_text.GRID_VARIABLE`, grid.PLACEHOLDER's shape), is
neither: answered with no verdict and `code` grid_variable
(`tags.grid_variable_result`), never asked about, reachable or not, and drawn
as the grid's - a dotted ▦ chip counted apart in the summary ("1 grid
variable") whose tip names the values the open fold declares, each with the
verdict the lookup gave it (asked beside the chips, where the 64 leave room),
or says nothing fills it. The order rules place it in every slot, so it is
never out of order and never "not placed", and Check does not look it up
(`category_items`). It had been a red ? chip counted among the unknown, and
Check's order "Partly checked: … no usable Danbooru category for … "{hair}""
(2026-10-12 review, R28). Its values are not placed in the order: each
resolved prompt is the grid's, which a Check of that prompt reads. So
Check's reorder leaves it where it was typed and orders the rest round it
(`_reordered`): taking every slot, it had been moved first, and "smile,
{hair}, 1girl" became "{hair}, 1girl, smile", every value then ahead of
1girl. Where it sits is the user's, so a critic's reorder that puts it
elsewhere is another order the documented one allows, held to the order
rule as one beside an unplaced tag is (`placed_partly`,
`prompt_order.holds_grid_variable`), not set aside as "not that one"; the
page still shows no "Partly checked", since every tag was placed. The
summary counts it apart from the prompt tags ("2 prompt tags: 2 known, 1
grid variable"). The tray
says which of three states it is in (`data-state`): checking (… on the
chips waiting, title "Checking Danbooru…"), checked, or unreachable - the
label amber, "Danbooru unreachable, not checked", never red, guide tags
still green and the rest marked –. Checking and unreachable used to look
the same, and the checking title claimed an outage. The chips ask about the
first 64 items, the request's own ceiling, and mark the rest unchecked
"past the 64-item lookup cap", the label saying "first 64 of N checked": a
65-item prompt was one refused request that left every chip, guide tags
included, waiting for good. What the index said is kept per checkpoint (a
cutoff and guide tags change the answers), so a pause in typing renders
every known chip at once and only a new item waits: every chip used to go
grey and dashed at each pause and back to green a moment later. The item
being typed - a keystroke or a deletion in it, not a whole-box write - has
no verdict while it is unknown (`.typing`, no mark) until a comma, the caret
leaving it, a blur or 1.5 s: the one red chip was the word still being
written. A known one shows at once. Sources,
checked 2026-09-10: the maintainer's answer
(<https://huggingface.co/spaces/Asahina2K/animagine-xl-4.0/discussions/4>) and
Danbooru's tag API documentation
(<https://safebooru.donmai.us/wiki_pages/api:tags>).
On a two-column page the single validation node is moved into a panel above the
wide results area, where every chip wraps without a nested scrollbar and its
height cannot move Generate in the settings column. At 900 px and below it
returns under the prompt in normal document flow, where the whole page is
already a single scrolling column. The chips and the prompt check each have a
`display: contents` host of their own there - `#tag-chips-wide`, then
`#tag-validation-wide` - and both go back into `#tag-validation-home` under
901 px, chips first; one shared host had kept Tab from reaching the image just
made before the docked check (The prompt analyser).

**Those chips are a round-trip editor, not a second prompt.** HTML drag/drop
moves a comma item and immediately serialises the whole order back through
`writePromptTags`; Alt+Left/Right is the keyboard equivalent. Every chip has an
× button and accepts Delete/Backspace while focused. A context click in any
flex gap finds the nearest wrapped row and the boundary between the adjacent
chip centres; a context click on a chip inserts after it, as the Menu key on
a focused chip does. Its
visible listbox reuses the same cached tag-suggestion endpoint; a native
`datalist` did not reliably reopen when asynchronous results arrived. Click,
Enter or Tab accepts a suggestion (the first is selected as the box's is, from
three characters it starts with), while + commits literal text and Escape or ×
cancels, focus going back to the chip or beside the gap. A plain click in a
gap inserts there too, the pointer over a gap shows where with the drop's
accent bar, and a "+ tag" button after the last chip inserts at the end -
the visible way in for a pointer that does not right-click and for the
keyboard, where right-click had only a 10 px hint that moved with the last
chip. The hint is pinned to the tray's foot above the results. A gap for a
plain click and the marker is within a row of chips, from its first chip to
the last row's + tag, and within half the row gap above or below it: the
label before the chips and the hint under them are text, and a click on
"click a gap or + tag to insert" opened an editor in the middle of the
prompt. A right-click still takes the nearest place. A double click on a chip (Enter or F2 while it has focus) opens the
same editor in the chip's place, holding its text, so a typo is fixed where it
sits rather than by deleting the chip and inserting a new one; suggestions
start with the first keystroke, not with the opening, so Enter on an untouched
edit keeps the tag instead of taking the top match for it, and an unchanged
commit only closes. One editor is open at a time, and any prompt change from
outside it - the textarea, a drop, a restored panel - closes it, because its
index no longer names the item it opened on. Every edit goes through the same
preview, validation and panel-persistence path, so the visible textarea,
generated prompt and chips cannot become separate sources of truth.
`writePromptTags` writes the box through `writeBox` - analysis.js's
`replaceBoxText`, then no suggestion list or typing state over the new text -
so Ctrl+Z restores what the chips changed: assigning `.value` emptied the
undo history, and in Chromium a later Ctrl+Z could splice two prompts into
one, which the panel then saved. An accepted suggestion replaces the word
at the caret with an insert, one undo step from what was typed, and the
recommended negative prompt is written the same way. The write takes focus
to the prompt; it goes back to the chip the edit leaves in place (the moved
one, the one after a deleted one, the edited or inserted one) or to the
helper's button that made it, and every rebuild of the tray - a pending
render, then the lookup's answer - puts focus back on its chip until focus
leaves the tray, taking it only from `<body>`, where the rebuild left it:
one Alt+Arrow used to drop it there for good. A chip's visit to the prompt
is only in passing, so it moves nothing: the focus scrolls nothing, and
the panel's `revealInPanel` skips it as it skips a press in the panel - a
panel held by its bottom at 1400x900 jumped 62 px at each Alt+Arrow in the
other column. The helper's writes, whose focus does come back to the
panel, still reveal the box. The tray is one tab stop: the
chip last focused (or the first) takes Tab, arrows, Home and End walk the
chips, × is out of the tab order (Delete does the same), and "+ tag" is the
second stop. A chip's label says what it is and how to act on it; the tray
is a labelled group, not a live region - it holds every chip and is rebuilt
at each pause in typing - and a hidden polite summary says "N prompt tags:
K known, U unknown" once a lookup answers, not counting the item still being
typed, as the label does not. A focused chip draws a 2 px teal ring of its
own after every state rule, at full opacity past the cut.
Chip and suggestion text is 12 px. A valid chip uses high-contrast light text
on neutral charcoal, with green confined to its checkmark and outline; unknown
chips keep the corresponding red mark/outline instead of colour-on-colour text.
A valid chip's left edge carries the category the lookup returned, in
Danbooru's colours (general blue, character green, copyright purple, artist
red, meta yellow), and teal for the guide's own tags: what a tag is.

**Where a tag goes is the server's to say** (2026-10-05; the review's U85
option, left out the day before). A quiet caption at the chip's start, set off
from the mark by a 1 px `--line-strong` rule (`--line` did not read on the
valid chip's fill), names the step of the guide's documented order that Check's
order rule places the tag in. It arrives with the chips' verdicts:
`POST /api/tags/validate` takes an optional `prompt` and answers `order_steps`
and `slots` (`prompt_rules.order_slots`), placing with `_tag_categories`'
categories for that prompt through `_places`, the one placement the order rule,
`reorder_tags` and `unplaced_items` read. The review had rejected a slot map in
the page - Kohaku puts the rating last, Illustrious third, and WAI folds it into
subject and scene - and the left-out option was waiting for per-guide order data
the server already had. The route asks `prompt_rules.places_items` first, so a
prompt with nothing to place costs the index nothing, and `slots` is None for
the whole prompt there (`order_checked` false, or no items). It once asked
`reads_order`, whose two-item gate belongs to the order finding: a lone tag
got no slot, and the Tags helper's caret line, after 1girl was clicked into an
empty prompt - the moment it is most used - said it could not tell where the
next tag went; a lone item is placed now, as it would be beside any other. An item
gets no slot where it holds lettering or keeps more than one possible slot - an
@ name, a tag never looked up, or one with no usable category - so a chip never
shows a guess. `slots` covers every comma item, past the lookup's 64 too; a
blank prompt, or one longer than `TAG_SLOT_PROMPT_MAX` (Check's 4000), counts as
no prompt rather than a 422 that would leave the chips unchecked; and a failure
placing the slots costs the slots, never the verdicts answered beside them. The
page works out no slot itself. The caption is a `::before`
(`.tag-check-label[data-slot]`, lowercase), so the chip's text stays the tag's
own; the step is also in the chip's title and aria-label, and the steps form the
tray title's legend only while some chip has one. Between a change and its
answer a chip keeps the last answer's step for the same tag (`chipSlots`),
because every typing pause had blanked the marks and redrawn them. Checked at
one line per chip at 1400x900, at QHD and at 800 px. A
later copy of a tag (the same canonical name) has its text underlined in
amber dots, "repeated", as Check's heuristic says - on the text, not the
outline it first had, which overrode the focus ring, so the arrows landing
on a repeat showed nothing. An unknown chip's reason, with
"generation is still allowed", is in one shared tip outside the tray,
shown under the chip as it is hovered or focused and named by its
`aria-describedby`, so the chip's text stays the tag's own.

**One order, three places** (2026-10-08, user feedback). The Tags helper's
caret line - "A tag goes after "x", at the end - click in the prompt to move
its caret" - named a place but no order, and the user found it useless; and
the Prompt ? text, the Tags menu and Check disagreed. What was found: on
NoobAI and RouWei the menu read an empty "Recommended order:" (their
`tag_helper.order` is `[]`, deliberately) and still pointed at Check's Use
reordered, which they do not have, while their ? text quoted the authors'
orders (NoobAI's caption template, RouWei's artists at the very end) and
Check said "This app checks no word order for this checkpoint: its guide
states none" above those same orders; Animagine's menu and Check name the
steps Person count, Character, Series, Rating, Details and Quality, and its
? text named neither Details nor where year, artist and meta tags go (Check
places them in Details), nor that the menu's Score and Year groups go in
Quality and Details; Illustrious's ? text said "keep it short or put the
quality tags early" beside an order with quality sixth of seven, which
Check flags; Kohaku's said the menu carries quality, rating and date tags,
leaving out its person count; NoobAI's menu had two "Year" headings, one
for the date tags its ? text calls date tags; WAI's menu put Rating under
no step though Check places it in Subject and scene.

All three now read one source. The menu's order is served with it
(`_served_tag_helper`): `documented_order`'s steps and cite, Check's own,
or where none is checked the `author_orders` Check lists, from one
function. Each group says its step where that is not its name. The caret
line says which steps fit at the caret, read off the chips' server slots
for the nearest placed tags either side - the page places nothing; an
unplaced tag is passed over as the order rule passes it over - and marks
them in the order line and on the groups. Where no tag around the caret
is placed, the line first said Check gave them "no step yet", which read as
loading though often no answer was coming (the order not read for the
prompt, or a failed request); it now says "still being looked up" only while
this prompt's answer is pending, and otherwise names the whole order and
why the caret cannot narrow it. The ? prose was corrected where
it disagreed (Animagine names the steps, in a sentence marked as the
app's in `prompt_sources`; Illustrious's token advice no longer moves
quality forward; Kohaku lists person count; NoobAI's group is Date), and
Check's no-order note drops "its guide states none" where author orders
follow. `tests/prompt/test_tag_order_agreement.py` is the guard: served order and
author orders equal to Check's answer over HTTP for every tag checkpoint,
every menu group placed in a step, distinct headings, every step named in
the ? prose, and no "quality tags early" under an order.

**The chips show where the encoders stop reading.** On these SDXL
checkpoints both CLIP tokenizers stop at 77 tokens, and the guide's own
quality suffix, written last, is the first thing a long list loses - while
it showed four green ticks. `POST /api/prompt/measure` is Check's encoder
layer alone (`prompt_encoding.measure`, no rules, no tag lookup: a Check's
64 category lookups at every pause would be a second lookup beside the
chips'), on a daemon thread like Check, never `ensure_loaded` or the gate.
(The verdict request does run Check's category lookup for the order slots,
above, but only where the order rule reads an order in the prompt, and the
cache the chips' own lookup has just filled answers it: the index is asked only
about a name beyond the chips' 64 that Check's 64 reach - guide tags are
skipped - once per name, misses cached, and never again when the chips' lookup
could not reach it.)
The tray asks it 600 ms after typing stops, with its own epoch. A chip past
the earliest cut of an encoder that reads the words (not FLUX.1's pooled
CLIP-L) is dimmed and dashed (`.past-cut`), an amber bar where reading
stops; the one the cut splits keeps a dashed far edge, "partly read". The
count is in the tray's label - "101/75 tokens", amber when over - with no
element of its own, so every child of the tray is a chip, the editor or
"+ tag". An encoder left uncounted (a tokenizer still loading past
`LOAD_WAIT`, no network for a first fetch) is "cut unknown", never "no
cut". A Check of the same text serves until the count lands, and the last
count serves while the text up to its cut is unchanged, so a tag typed at
the end of a long list is past the cut at once. A first measure on a cold
server may fetch the checkpoint's tokenizer files before anyone presses
Check; that is the tray's to do, not `/api/status`'s, which still loads
none.

**A line counts where no chips do** (2026-10-05 area review). The count lived
only in the tray's label, and `scheduleTagValidation` returned before asking
`/api/prompt/measure` whenever there were no chips, so a checkpoint without
them - NewBie's XML, FLUX.1's T5, the Qwen and Gemma encoders, a hybrid
checkpoint's sentence - had no count between Checks. Yet NewBie's own two-character XML
example is 485 of Gemma 3's 511 tokens (488 with names filled, measured with
the real tokenizers), and a three-character version is 698, cut at code point
1464 inside the third character's `<clothing>`, so `<general_tags>` (count,
style, background, quality) is never read. The measure now runs on the same
pause with or without chips. Where none show, `#prompt-tokens`, a line under
the prompt box (`syncPromptTokens`, its one writer), appears once the prompt
has used three quarters of the tightest encoder's budget. It gives that count
and every encoder as tight (SDXL's two CLIP towers), each encoder's count in
its title; past the limit it is amber and names where reading stops (`tagCut`,
the excerpt Check's cut link gives). Under three quarters it is hidden: shown
always, its line took Generate past the edge of a 1400x900 window and said only
that there was room. An encoder left uncounted (a tokenizer still loading or
one that cannot be fetched, the server not answering) is "Tokens: cut unknown",
never "no cut", since there is no count to hold to the three quarters. The
page measures the first 4000 code points (`PROMPT_MAX_CHARS`, tag-tokens.js, held
equal to `PromptMeasureRequest`'s and `GenerateRequest`'s `max_length` by
`tests/api/test_api_analysis_tags.py`). Past them the line leads with "Over 4000
characters: Generate and Check refuse it", in amber, then the count of what
was counted and its cut, and the summary line says it once (the chip tray's
label says "over 4000 characters" the same way). Before, the measure refused
the whole prompt, and the line read "Tokens: cut unknown" in its quiet
colour, taking back the warning the prompt had already earned (2026-10-05).
The exception to "cut unknown" is a checkpoint the encoder table has no entry for (an
off-catalogue `AURADREAM_MODEL_ID`): nothing will ever count that prompt,
and "cut unknown" stood under every prompt, two words included, moving
Generate's top from 888 to 911 px at 1400x900, so the measure says so
(`PromptMeasure.encoders_known`, False only there) and the line stays hidden;
Check's Encoders section gives the reason, and hidden is not "no cut". A
measure that got no answer is marked failed and asked again for the same text.
`refreshStatus` asks again when `loadedModel` changes - on a tag checkpoint the
helper's change did that, on one with no helper nothing did, and a prompt
restored at load had no count until it was typed in - and when the server
answers after an offline spell, where the line had kept "cut unknown", titled
with the offline sentence, until the next pause in typing. The line is no live
region, being rewritten at every pause: the change to past the limit is said
once in `#tag-summary`, which no chips are using then, and cleared on the way
under so the next crossing is said again. It sits inside `.prompt-editor`,
under the box at the field's 6 px gap, so the Example's Undo note, the Tags
helper and the suggestions hang under it - in the field's flow, the note lay
over it (the encoder's name and where reading stops) on NewBie, whose own
examples reach the line - and a click on it closes the suggestions. Whether the
line shows moves everything under it in the panel by a line, 23 px at 1400x900,
and it lands a pause and a round trip after the typing stopped, when the mouse
may be arriving on Generate. So while the mouse is on a control at or below the
prompt box's bottom (`promptTokensAimed`, set by the panel's pointerover), that
change waits (`promptTokensHeld`) until the mouse leaves that control or the
panel, or a key is pressed, which no mouse press is; its text and colour change
in place. The hold applies only on such a control: held over the whole lower
panel, a prompt past the limit went unsaid until the mouse left the panel. The
route stays the encoder layer alone, cold and on the CPU, and XML never becomes
chips. A first typing pause on a cold server may now fetch any checkpoint's
tokenizer files, not only a tag checkpoint's; `/api/status` still loads none.

## Illustrious XL v2.0-STABLE: a single file converted once

The official `OnomaAIResearch/Illustrious-XL-v2.0` repo has only the 6.94 GB
`Illustrious-XL-v2.0.safetensors`, not a `model_index.json`. Merely adding it
to the catalogue would fail before loading under the default FP8 component
scan. Diffusers 0.40's pipeline `from_single_file` also did not distribute a
`PipelineQuantizationConfig.quant_mapping` to its CLIP loaders. Rather than
invent a second quantization path, `backends/single_file.py` converts the
official checkpoint to an unquantized bfloat16 component tree once on CPU.
The ordinary loader then scans and quantizes that tree with the same
per-library TorchAoConfig instances as every other model.

Only this exact catalogue repo id takes that branch. The source is pinned to
`69459c1fe6f46db41ab31e6114f05acc0e06bcaa` (STABLE), and the SDXL base
descriptors to `462165984030d82259a11f4367a4eed129e94a7b`; the config download
allows JSON and tokenizer text only, never SDXL base model weights. The
conversion fixes epsilon prediction and Euler Ancestral, the sampler used
in the authors' report, and saves that scheduler in the tree. This is a
fixed model configuration, not a per-request sampler setting.

The cache is `$HF_HOME/auradream/converted`, separate from the Hub's
managed snapshots. Its key hashes the source, config and versioned recipe.
A process lock covers conversion, and a temporary directory is renamed only
after `save_pretrained` and a recipe marker complete. Failure cannot publish
a partial tree. That temporary directory removes itself on the way out, but
not after a hard kill, nor on Windows whenever its cleanup meets a file still
open or still being deleted. Each such attempt could leave a partial tree as
large as the converted one (about 5 GB for Anima to 15 GB for NewBie), and
the cleanup's error was raised over the conversion's own, so a failed
conversion reported WinError 32 instead of why it failed. The work directory
is created with `ignore_cleanup_errors=True`, so the caller hears the
conversion's own error, and `single_file.sweep_work`, which all four
converters call first under the same lock, removes what is left on the next
load of that checkpoint, converted or not. A conversion holds that lock
until it is done with its work directory, so anything the sweep finds is
stale. It takes only the exact tree name, a hyphen and `tempfile`'s eight
characters (`[a-z0-9_]`), and only a real directory (not a link or junction)
holding nothing but `tree`: another checkpoint's work, a published tree and
a user's copy named like one are left alone. Removal is best-effort
(`ignore_errors`, no network); a directory the sweep cannot list is kept,
one it cannot remove yet is logged as such and tried again on the next load,
and nothing in the sweep fails a load (2026-09-28 review, F39). The same tree
supports FP8, int8 and none; Nunchaku is refused before downloading. Both
original and converted weights remain on disk, about 14 GB total. Only the
loader's local settings copy sees the cache path: status, profiles, cell keys
and PNGs retain the official repo id.

The app's starting values are 28 steps and CFG 5. The report gives >20 steps
and CFG 5-7.5, not a unique default; the authors' v2.0 release example runs
28 steps at CFG 6.5 (written as 2.5 under DPM++ 2S Ancestral CFG++, with
their own note that it "should be 6.5 in recent implementations"), and the
control hints quote both. Its v1.0+ native range is 1-2.25 MP, and
up to 4 MP carries some loss. Figure 19's direct 2048x2048 result is explicitly
v1.0; it is family context, not evidence that STABLE was measured here. The
release post adds that v2.0 "supports 512~1536 resolutions", trained to 1:10
in multiples of 32, and then renders its own example at 1824x1248; the size
hint reports both as written.

The prompt hint opens with what the authors say the checkpoint is, because
that is why a bare prompt disappoints next to Animagine: the v0.1 card calls
the family "untuned BASE model ... not tuned for aesthetics / preferences"
and notes "The model does not have any default style. This is intended
behavior for the base model"; the v2.0 release post repeats it - "not
trained with aesthetic set", released "'untuned'" as a "merging / training"
base - and the report says the non-fine-tuned release is deliberate, with
styles associated with artist names. Animagine 4.0 is an aesthetic-tuned
finetune whose score tags pull on training it received; Illustrious has
nothing for such a tail to pull on, so the hint sends the style to an
artist or style tag (the Danbooru lookup already labels the artist category)
and passes on the v0.1 card's composition advice: one of `upper body`,
`cowboy shot`, `portrait` or `full body`, and not several conflicting ones.
The two are separate sentences in the prose: the style one is the app's
reading of "no default style" and is `unsourced` for the critic
(2026-09-28), while the composition one is the v0.1 card's ("We suggest
using suitable composition tags like...") and links it.
The v2.0 examples demonstrate natural language, but the report also describes
every Illustrious version as tag-based and gives its caption order: person
count, character, rating, general tags, artist, quality and year. The shared
Danbooru autocomplete and chip editor therefore apply to Illustrious too, with
the archived v2.0 card's `2024-08` dataset update represented by an inclusive
`2024-08-31` vocabulary cutoff. The picker exposes the terms written in the
report - `1girl`/`1boy` from its example prompts, the six quality tiers in table
3 and the five year modifiers in table 4 - plus a Rating group holding
Danbooru's four rating names, `general`, `sensitive`, `questionable` and
`explicit`. That group exists because the rating slot cannot be filled any
other way: a Danbooru rating is a post field, not a tag, so the index carries
those words only as deprecated, empty placeholders that autocomplete drops and
validation refuses, and a local group is the one path that accepts them. The
report itself writes only `general` (its example prompts, and its note that
`general` in the prompt is a simple safety control); the other three are the
dataset's vocabulary, not the authors', and the Prompt hint says so (the
release post also lists `sfw`, `nsfw`, `r-18` and similar as working
alternatives; the hint does not repeat them). Animagine's `safe`/`nsfw`
spelling, quality suffix and numeric `year {n}` form are not copied over.
Because Illustrious also supports natural language, spellcheck remains
enabled and a single sentence is not rendered as one unknown tag chip;
comma-separated tag prompts get the complete editor. At the user's request,
the Prompt hint also turns the documented quality-then-year order into a
clearly qualified practical starting tail, `masterpiece, newest`; it stays
out of a Finish-with button because no author prompt ends that way (theirs
end in `masterpiece` alone, or put it mid-prompt).

The negative prompt was first left empty, on the reading that the authors had
published none for v2.0, with an app-invented baseline offered as
"experimental". That reading was wrong, and it hurt: the v0.1 model card runs
both of its examples with one negative prompt, verbatim `worst quality,
comic, multiple views, bad quality, low quality, lowres, displeasing, very
displeasing, bad anatomy, bad hands, scan artifacts, monochrome, greyscale,
signature, twitter username, jpeg artifacts, 2koma, 4koma, guro, extra
digits, fewer digits` (the second example appends `jaggy lines, unclear`),
and the v2.0 release example runs `worst quality, bad quality`. Since
2026-09-19 the helper's `negative_prompt` is the v0.1 card's list, so the
Tags menu offers the same "Use the recommended negative prompt" button
Animagine has, and the hint names both forms and their source rather than
an app recipe. The `displeasing`/`very displeasing` pair in it is the only
trace of aesthetic modifiers in any author text; the report says such
modifiers were used in later epochs and defers details, so no positive
aesthetic tag is suggested. The example menu now holds three author prompts
that fit in 77 tokens: the report's figure 3 prompt, the v0.1 card's
silhouette prompt and the release post's forest scenery; the post's
natural-language example is ~200 tokens and would be truncated silently, so
the hint quotes only how it ends (`persona 3, masterpiece`, tags after prose).
Community guides read for this - SeaArt's release-day user guide, which
fronts `masterpiece, best quality, amazing quality`, adds `very aesthetic,
newest`, puts CFG's sweet spot at 4.5-5 and says the model follows negatives
as closely as positives - are not authors' text and contribute nothing to
the hint. Their "Clip Skip 2" is diffusers' SDXL default already
(`hidden_states[-2]` in `encode_prompt`), so nothing needed changing there.

Sources checked 2026-09-17 and 2026-09-19:
- Official release/card and files: <https://huggingface.co/OnomaAIResearch/Illustrious-XL-v2.0>.
  Its "ILXL Image Generation User Guide" link (`illustrious-xl.ai/updates/21`)
  and the site's blog and updates pages answered 404 on 2026-09-19.
- Archived v2.0 card with the dataset-through-2024-08 statement:
  <https://huggingface.co/OnomaAIResearch/Illustrious-XL-v2.0/blob/f9885efc7cbd20d0291dbbb0d5fe810ea143911f/README.md>.
- The authors' v2.0 release post on Civitai - untuned base, natural-language
  example, 512-1536 and 1:10 in multiples of 32, the 1824x1248 example with
  its negative prompt and settings, the rating tokens - read through
  CivArchive because Civitai itself refuses this region:
  <https://civarchive.com/models/1369089?modelVersionId=1546777>.
- The v0.1 card: sampler, steps and CFG, the quality tiers, the composition
  advice, "no default style", and both example prompt/negative pairs:
  <https://huggingface.co/OnomaAIResearch/Illustrious-xl-early-release-v0>.
- Authors' report, B.2 settings, B.1.4 language, figure 19 size, figure 3 prompt:
  <https://arxiv.org/html/2409.19946v1>.
- Diffusers single-file API: <https://huggingface.co/docs/diffusers/api/loaders/single_file>;
  the installed 0.40 `load_single_file_sub_model` confirms the CLIP quantization boundary.

Validation on 2026-09-17: 333 Python tests and the 15-check Illustrious browser
smoke passed. The 6,938,040,674-byte official checkpoint was verified against
SHA-256 `c2a1a3eaa13d4c107dc7e00c3fe830cab427aa026362740ea094745b3422a331`.
Conversion succeeded with the installed Diffusers 0.40 / Transformers stack,
including the checkpoint's extra CLIP `position_ids` buffer (the loader skips
non-state keys). The cached tree is 6,945,302,591 bytes. A second process reused
it without conversion and loaded the FP8 pipeline in 7 seconds. All three test
PNGs retained the official model id and requested settings, not the cache path.
GPU samples and their quality limits are recorded in `docs/verified.md`. The
2026-09-19 prompting rewrite passed 335 Python tests and the 19-check
Illustrious smoke on the fake server; no GPU sample was taken for it, since
it changes text and one button, not the pipeline.

## NoobAI-XL V-pred 1.0: pinned SDXL with an explicit V-prediction schedule

`Laxhar/noobai-XL-Vpred-1.0` selects the official Diffusers tree at revision
`66aa55e3469c27c29a89813cd35dd95fb7485fa1`. It needs no single-file conversion.
The resolver fetches configs before quantization checks, then only the component
weights and tokenizers; the duplicate single-file checkpoint is excluded.
Settings, rows and PNG metadata retain the public repository id.

The published scheduler config incorrectly declares epsilon prediction and
leaves zero-terminal-SNR rescaling disabled. The author's Diffusers example
explicitly replaces it with Euler, `prediction_type="v_prediction"` and
`rescale_betas_zero_snr=True`. The loader applies those settings before the
pipeline can generate. It also uses `timestep_spacing="trailing"`, following
Diffusers' guidance to start from the final training timestep when rescaling
the noise schedule. This is an integration choice beyond the author's two
explicit overrides: at 28 steps the supplied leading schedule starts at 946,
while trailing starts at 999. CPU tests inspect the real scheduler's timesteps
and sigmas and its use by the ordinary SDXL Refine sibling.

The exact-id profile starts at the author's example values, 28 steps and CFG 5.
Mu is unavailable because Euler's noise schedule is not flow matching. Normal
FP8, int8 and bfloat16 component loading is supported; no Nunchaku build is
mapped. Refine starts at strength 0.4 and shares the corrected scheduler.
The Refine preview does not invent a flow start-sigma value for this
scheduler. The live preview reads its sigma through the non-flow rule (below,
"SDXL's map and the non-flow rule"): the zero-terminal-SNR schedule's first
four steps at 28 (down to sigma 58, 27, 17 and 12, from 4096) draw nothing.

The guide keeps NoobAI's quality/date vocabulary and author caption-order
excerpt separate from other SDXL models. The card gives both a quality prefix
and a caption order without defining their combined placement; the analyser
does not impose an invented total order. Examples inserts the card's complete
Diffusers prompt (76 tokens including special tokens in both published CLIPs).
The earlier prefix-only menu incorrectly assumed that prompt was too long.
Both CLIP encoders have a 77-token sequence,
about 75 content tokens. Danbooru suggestions use the stated approximate
2024-10-23 cutoff; the app has no e621 vocabulary lookup. A tag-index match
does not prove that this checkpoint learned a tag.

Size help recommends about 1 MP and retains the author's seven exact reference
dimensions. Shared presets select nearby framings and do not exactly reproduce
every listed size. Larger tiers remain available without a claim of author
support or local quality. GPU evidence belongs in `docs/verified.md`; fake-browser
coverage is `tools/smokes/smoke-noobai.json`, port 7891.

Sources checked 2026-10-07:

- [Pinned author card](https://huggingface.co/Laxhar/noobai-XL-Vpred-1.0/blob/66aa55e3469c27c29a89813cd35dd95fb7485fa1/README.md).
- [Published scheduler config](https://huggingface.co/Laxhar/noobai-XL-Vpred-1.0/blob/66aa55e3469c27c29a89813cd35dd95fb7485fa1/scheduler/scheduler_config.json).
- [Diffusers noise-schedule guidance](https://huggingface.co/docs/diffusers/using-diffusers/scheduler_features#rescale-noise-schedule).

## RouWei 0.8 epsilon: an author checkpoint with hybrid prompting

`Minthy/RouWei-0.8` selects the author's
`rouwei_080_epsilon_fp16.safetensors`, pinned to revision
`95b524750edf2dcbc84967ded3d1bc99deed3b53`: 6,938,040,808 bytes, SHA-256
`1aba15decd15da1810054ed4c58984610dfafc728bef2fb3f3ebe846b2e287a4`.
The repository also contains a V-pred release, base weights and FP32 variants.
They are separate choices; this integration keeps the epsilon checkpoint's
identity and schedule. The Hub's generated Diffusers snippet does not turn
the single file into a loadable component tree.

`single_file.ROUWEI_RECIPE` uses the existing CPU conversion and pinned
SDXL descriptors, verifies the source hash, and retains the source VAE and
both CLIP encoders. The converted tree has epsilon-prediction Euler Ancestral
and uses its own recipe-derived cache key. The source and converted weights
take about 14 GB together. Normal component loading then applies FP8, int8
or bfloat16; Nunchaku is refused before conversion. Settings, metadata and
resume keys retain the public model id.

The exact-id profile starts at 28 steps and CFG 6, within the author's
20-28 and 4-8 ranges for epsilon. Mu is disabled because this is SDXL's
noise schedule. Its ordinary SDXL Refine sibling starts at strength 0.4.
That pass defaults to Lanczos and can opt into Anime6B GAN preparation
(the Refine section above); it does not implement the author's latent
recipe. The author names no particular GAN. Direct-generation guidance
is about 1-1.5 MP, with
dimensions divisible by 64. The app's preset grid is divisible by 16, so
the size hint retains the author's narrower recommendation without
claiming every preset follows it.

The guide supports tags, prose and mixtures, with a 2025-04-30 vocabulary
cutoff. Tags use spaces, artists use `by `, and the recommended negative is
`worst quality, low quality, watermark`. The author prefers artist styles
in a separate CLIP chunk, with putting them last as a fallback. This app
uses that fallback: ordinary SDXL reads 77 tokens per CLIP, about 75 of
content, and neither prompt chunking nor a `BREAK` operator is implemented.
An artist at the end still has to fit inside that limit. Keep this explicit
in the prompt help; the checkpoint's training on long captions cannot
extend the inference path's text budget.

Source facts and implementation choices are distinct from local quality
or performance measurements. The fake-browser recipe is
`tools/smokes/smoke-rouwei.json`, port 7890; actual card results belong in
`docs/verified.md`.

Sources checked 2026-10-07:

- [Author's model card](https://huggingface.co/Minthy/RouWei-0.8/blob/95b524750edf2dcbc84967ded3d1bc99deed3b53/README.md).
- [Pinned epsilon checkpoint and hash](https://huggingface.co/Minthy/RouWei-0.8/blob/95b524750edf2dcbc84967ded3d1bc99deed3b53/rouwei_080_epsilon_fp16.safetensors).
- [Pinned SDXL descriptors](https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0/tree/462165984030d82259a11f4367a4eed129e94a7b).
  The author's licence section points to the original
  [Illustrious release](https://huggingface.co/OnomaAIResearch/Illustrious-xl-early-release-v0).

## WAI Illustrious v17: an author checkpoint through a pinned mirror

`LyliaEngine/waiIllustriousSDXL_v170` selects WAI0731's v17 full SDXL
checkpoint through a community transport mirror. The mirror is neither the
author's repository nor a LoRA, despite misleading Hub metadata. Its card
is not authoritative for the loading recipe or permissions. The primary
author source is the Tensor.Art v17 release page. The file's SHA-256 matches
the author's Civitai version 2883731 as recorded by CivArchive; direct
Civitai access returned HTTP 451 during integration.

The source is pinned to revision
`5ef4e2da7173a160ad04aebcaa2fdcd6d20ed792`, filename
`waiIllustriousSDXL_v170.safetensors`, 6,938,040,682 bytes, SHA-256
`f116b0c78ff441467b0cdc8f1936e1ed18ea31e9997c7b132b1b8db533f0bd04`.
`single_file.py` verifies that digest before converting. It shares the
Illustrious CPU conversion path and pinned SDXL base descriptors at
`462165984030d82259a11f4367a4eed129e94a7b`: only JSON and tokenizer text are
downloaded from the base, never replacement weights. The checkpoint's VAE
and both CLIP encoders are retained. The saved scheduler is epsilon-prediction
Euler Ancestral, matching the author's Euler a recommendation.

The existing lock, temporary tree, recipe marker, atomic rename and the
sweep of an interrupted conversion's work directory protect the conversion
cache. WAI's distinct source and digest produce a separate cache key; the
existing Illustrious recipe remains unchanged. The cached tree feeds normal
per-component FP8, int8 or bfloat16 loading, and Nunchaku is refused before
conversion. The original and converted weights occupy about 14 GB together.
Only the loader sees the cache path: status, saved metadata and resume
identity retain `LyliaEngine/waiIllustriousSDXL_v170`.

The source contains NaNs in CLIP-L's final transformer layer (layer 11).
They are preserved as source weights, not silently replaced or sanitized.
Standard SDXL prompt conditioning selects this tower's penultimate hidden
states (`hidden_states[-2]`) and takes pooled conditioning from the second
text tower. Consequently the contaminated final CLIP-L output is not a
conditioning input. A focused regression preserves that distinction by
checking the consumed conditioning rather than rejecting an unused output.
Changes to hidden-state selection must revisit this assumption.

The exact-id profile starts at 28 steps and CFG 6, within the author's
15-30 and 5-7 ranges. These are starting settings, not a measured optimum.
Mu is unavailable because the scheduler is not flow matching; negative
prompts use ordinary CFG above 1. The guide does not inherit Illustrious
v2.0's untuned-base description, native size range, ratings or negative
prompt. WAI has its own author-supplied positive quality recipe and negative
prompt. The quality group is nonexclusive because all three positive tags
are intended together, while the four rating buttons are exclusive.
Examples inserts the author's verbatim quality recipe rather than an
invented scene, and the hint explains that the subject still needs adding.
The family release notes describe natural-language support, so the helper
keeps spellcheck and single-sentence prose behavior. Standard SDXL CLIP's
77-token context applies; the author's weighted-prompt syntax is not parsed.

WAI publishes no dataset cutoff. Its Danbooru helper therefore passes
`None` to the tag client, which omits only the creation-date filter and
still excludes deprecated and empty tags. Existing dated profiles keep
their limits, including when they share cached tag records with WAI.
WAI's quality and rating tokens validate locally; remote matches remain
advisory vocabulary membership, not evidence of checkpoint training.

The author recommends original dimensions above 1024x1024 and describes
1024x1344 example inputs followed by a separate 1.5x hires refinement pass:
20 hires steps, R-ESRGAN 4x+ Anime6B, denoising strength 0.35-0.5. No maximum
is published. The existing guide contract uses the documented reference
span, 1.048576-1.376256 MP, with `pixels_word="example"` and
`pixels_source="the author's reference sizes"` since 2026-10-05
(`"documented"` before, which the size line quoted as what the checkpoint was
documented for: The prompting guide); the tooltip explains that this is
neither a maximum nor an equivalent to the refined examples. Generate renders directly at the requested size. Since 2026-10-03
the Refine pass (its own section above) is the nearest thing here to that
hires pass - 1.5x and a strength in the author's range, measured on this
checkpoint. Since 2026-10-18 ordinary Refine also offers the author's
Anime6B upscaler as an opt-in alongside Lanczos; that new GAN path still
needs card qualification. The size tooltip keeps the separate-steps
difference explicit. The fake-server smoke is `tools/smokes/smoke-wai.json`
on port 7873; actual card measurements belong in `docs/verified.md`.

Sources checked 2026-09-26:
- [Author's v17 release card and permissions](https://tensor.art/models/990778216270553015/WAI-illustrious-v17).
- [Pinned community transport repository](https://huggingface.co/LyliaEngine/waiIllustriousSDXL_v170/tree/5ef4e2da7173a160ad04aebcaa2fdcd6d20ed792).
- [CivArchive's author-model record, including version 2883731](https://civarchive.com/models/827184).

## Z-Anime Base: a nested Diffusers tree

`SeeSee21/Z-Anime` is the next anime candidate after Illustrious. The author
publishes Base, distilled, GGUF and AIO weights in one repository, with the
Base component tree under `diffusers/`. The card's suggested pipeline-level
`subfolder="diffusers"` was not implemented by Diffusers 0.40's
`DiffusionPipeline.from_pretrained`/`download`: they still seek a root
`model_index.json`. Passing the nested local directory works through the
existing loader and its component-specific quantization path.

`loading.resolve_model` pins revision
`0f5fb51464638a2f7328a1d74590281e63e1fde2`, downloads only the manifest and
component/scheduler configs first, then lets the usual quantizer preflight
run. Only after that succeeds does it materialize the `diffusers/`
subtree, excluding its incorrectly packaged text-encoder weights (see below).
Both passes share the revision, so the preflight cannot inspect one
version and load another. Runtime settings, status, run keys and saved
metadata retain `SeeSee21/Z-Anime`; ordinary ids and local directories pass
through unchanged. Nunchaku is refused before weights because the denoiser is
unquantized, with no catalogue Lite counterpart.

**The supplied encoder is not loadable as declared.** The real first load
reported 253 unexpected `*.scale` tensors. Inspection of the cached
`text_encoder/model.safetensors` found 253 FP8 tensors and scalar BF16 scales
(for example, layer 0's Q projection scale is 0.0013275146484375), but its
config has no quantization declaration. Transformers drops those scales;
casting the raw FP8 values to BF16 or applying torchao cannot restore them.
The initial render run was stopped and is not verification evidence.

The card identifies the default text encoder as standard Z-Image Qwen3-4B,
the one the model was trained against. `loading.component_overrides` therefore
loads `Qwen3ForCausalLM` from the official `Tongyi-MAI/Z-Image` parent's
`text_encoder/`, pinned at `04cc4abb7c5069926f75c9bfde9ef43d49423021`, and
passes it into the pipeline. It receives the existing Transformers-owned
`quant_mapping["text_encoder"]`, or BF16 for `none`; the denoiser still uses
the normal Diffusers-owned config. This does not select the separately
advertised Engineer V4 alternative. The source encoder weights are excluded
from new downloads. The corrected combination totals about 20.7 GB (19.3 GiB)
in the HF cache; a machine that previously downloaded the malformed encoder
also retains that 4.8 GB until the owner clears it.

The profile uses the author's Diffusers example: 40 steps, CFG 4, Mu blank.
The real `ZImagePipeline` exposes generator and step callbacks, guides above
zero, and accepts negative prompts. The guide favours descriptive sentences
and carries the author's portrait prompt template in Examples, and since
2026-10-05 the card's "Backgrounds & Landscapes" template too; a pick says
which slots it leaves to fill and selects the first (The prompting guide), and
Check notes a missing negative prompt, which the card highly recommends. There is no
Danbooru tag helper. The card documents approximately 512x512 to 2048x2048,
so the guide says **documented** 0.26-4.2 MP rather than claiming a measured
training range. Its 1024x1536 and 1920x1088 suggestions are explained in the
size tooltip; the latter is already the 16:9, 2 MP preset.

The pinned scheduler is `FlowMatchEulerDiscreteScheduler`, static shift 6,
with beta sigmas and stochastic sampling disabled. Preserve it. The card's
ComfyUI recommendation (Euler Ancestral/beta) is a different sampling setup;
no equivalence or quality superiority is claimed. In particular, do not copy
Z-Image Turbo's shift-3 Mu hint or its 8-step/CFG-0 defaults. Mu remains
available as an explicit override under the existing flow-schedule rules; a
blank Mu is the fixed shift's 1.79, which the box and the sheet now show (mu is
Turbo-only). The Refine dialog opens the author's 1024x1536 at 1x and says
why: 1.25x is past the 1536x1536 measured here (The refine pass).

Sources checked 2026-09-19: [author's model card](https://huggingface.co/SeeSee21/Z-Anime),
[pinned manifest](https://huggingface.co/SeeSee21/Z-Anime/blob/0f5fb51464638a2f7328a1d74590281e63e1fde2/diffusers/model_index.json),
[pinned scheduler](https://huggingface.co/SeeSee21/Z-Anime/blob/0f5fb51464638a2f7328a1d74590281e63e1fde2/diffusers/scheduler/scheduler_config.json),
[standard encoder config](https://huggingface.co/Tongyi-MAI/Z-Image/blob/04cc4abb7c5069926f75c9bfde9ef43d49423021/text_encoder/config.json),
and the installed Diffusers pipeline loader and `ZImagePipeline` source.
`tests/backend/test_nested_models.py` checks preflight ordering, quantization, tree
selection, the pinned encoder override and the retained public id; `smoke-z-anime.json` checks the UI on
port 7868. Card measurements belong in `docs/verified.md`.

## Kohaku XL Zeta: ordinary SDXL with its own hybrid prompt guide

`KBlueLeaf/Kohaku-XL-Zeta` publishes a complete Diffusers component tree, so
the catalogue entry uses the normal loader. Keep its supplied epsilon-prediction
`EulerDiscreteScheduler`; its accepted custom sigmas do not make it a flow
scheduler. The profile disables Mu before load, as the live scheduler does
afterwards. The app's 28 steps and CFG 5 are starting points within the author's
12-50 and 3.5-6.5 ranges, not a separately measured optimum. No Nunchaku
repository is mapped to this entry.

`KOHAKU_GUIDE` uses Zeta's documented tag vocabulary and the Epsilon-rev2
caption order that Zeta refers to. The general-tag slot can hold prose or a
mixture of prose and tags. `hybrid_prompt` preserves spellcheck and avoids
displaying a sentence as one unknown Danbooru tag; mixed text now keeps its
prose passages too, as the implementation record below explains. The shared tag
service uses the model's 2024-07-10 Danbooru cutoff; no frontend checkpoint
branch is required. Quality and date choices are exclusive. Rating choices
remain individual toggles because the author's explicit-rating caption
contains both `nsfw` and `explicit`. There is no fixed suffix or recommended
negative-prompt button: the Zeta card supplies neither recipe.

**Mixed prose keeps its commas (built 2026-10-26).** Matt reported that
`1boy, masterpiece, a man wearing a red, old hat` turned both `a man wearing
a red` and `old hat` into red, draggable tags. The old hybrid exception
suppressed validation only when there was no comma. Checking sentence
grammar on each fragment could not repair it: `old hat` has no grammar
that says whether it is a tag or the continuation of the preceding prose.

The server now supplies contextual `parts` beside its unchanged strict
dictionary `results` (`prompt_parts.py`, `chip_verdicts`). An explicitly
hybrid helper and the matching whole prompt enable it. An absent
prose-shaped fragment anchors adjacent absent fragments as one passage,
bounded by known/model tags, concrete dictionary problems, explicit artist
prefixes and grid variables. Quoted lettering remains text. A long tag
list can still contain one prose passage; the whole prompt's majority
style is not the gate. In the reported example the first two items are
tag parts and `a man wearing a red, old hat` is one prose part. This is a
contextual reading for the editor, not a claim that absence from Danbooru
makes text grammatically prose or proves what the model learned.

Parts retain original comma-item indexes and UTF-16 offsets into the exact
raw prompt, so the page preserves internal commas, whitespace and astral
characters. They are cached only for that prompt and checkpoint, separate
from lexical verdicts: the same fragment queried without prompt context
still receives the same strict answer. Tag-only profiles and pure tag
lists keep their chips and errors. Unchecked ambiguous fragments past the
64-item cap or during an outage do not become evidence of absence; definite
sentences and quotations can still be text without that lookup.

The tray renders prose as selectable text with no tag tools, order caption
or unknown count. Pure prose stays in the prompt box with its token readout.
Tag edits move around whole prose passages and keep Ctrl+Z; delayed
suggestion replies cannot reopen over a classified prose caret. Refine uses
the same raw prompt context to omit prose from its advisory unknown-tag
line. Check and the critic refuse only reordered candidates that would
split a comma-containing passage, explaining the app's precaution rather
than offering an unsafe Apply or claiming an additional author rule.
`tests/prompt/test_prompt_parts.py` and the actual-browser
`smoke-mixed-prompts.json` passed against CPU fixtures and an isolated fake
server. They establish editor and API behavior, not model output quality.

The author's size recommendation is 1024x1024 or a comparable area, so the
guide publishes one recommended area in MP and lets the common tolerance
admit nearby 1 MP presets. It does not turn the training bucket's maximum
side length into a promise of large square outputs. The card also describes
300-token training context, but both published tokenizer configs declare
`model_max_length: 77`. The normal SDXL pipeline truncates to those limits;
no long-prompt embedding or chunking path has been added. The prompt hint
states that distinction.

The Examples menu takes `DEFAULT_TAGS` verbatim from the author's TIPO demo,
whose `diff.py` selects Kohaku XL Zeta by default. The twelve Zeta model-card
JPEGs contain no prompt metadata. Hugging Face's auto-generated library
snippet is not an author example. The demo's prompt is a useful author input,
not a claim that this app reproduces its separate K-diffusion sampling and
prompt-expansion setup. Hardware checks and their exact settings belong in
`docs/verified.md`.

Sources checked 2026-09-26:

- [Zeta model card](https://huggingface.co/KBlueLeaf/Kohaku-XL-Zeta/blob/c14affd9483ac7603cfff3f06b05da22a06deaa6/README.md).
- [Epsilon-rev2 caption order](https://huggingface.co/KBlueLeaf/Kohaku-XL-Epsilon-rev2#prompt-format)
  and [Delta's tag spelling](https://huggingface.co/KBlueLeaf/Kohaku-XL-Delta#tags).
- [Supplied scheduler](https://huggingface.co/KBlueLeaf/Kohaku-XL-Zeta/blob/c14affd9483ac7603cfff3f06b05da22a06deaa6/scheduler/scheduler_config.json),
  [first tokenizer](https://huggingface.co/KBlueLeaf/Kohaku-XL-Zeta/blob/c14affd9483ac7603cfff3f06b05da22a06deaa6/tokenizer/tokenizer_config.json),
  and [second tokenizer](https://huggingface.co/KBlueLeaf/Kohaku-XL-Zeta/blob/c14affd9483ac7603cfff3f06b05da22a06deaa6/tokenizer_2/tokenizer_config.json).
- Author's [TIPO demo input](https://huggingface.co/spaces/KBlueLeaf/TIPO-DEMO/blob/1ae60d3cbec4f5274ff349321b71817cfde60175/app.py)
  and [image backend](https://huggingface.co/spaces/KBlueLeaf/TIPO-DEMO/blob/1ae60d3cbec4f5274ff349321b71817cfde60175/diff.py).

## NetaYume Lumina v4: pinned denoiser and standard Lumina 2 components

`duongve/NetaYume-Lumina-Image-2.0` selects the author's full-precision
`Unet/v4/NetaYumev4_unet.safetensors`, pinned to
`69c29c441119d43405d8373c654b16827d3cf46e`. The repository also carries v2,
v2-plus, v3, v3.5-pretrained and all-in-one files; the menu explicitly names
v4 so the source recipe is unambiguous. Another release must have a distinct
recorded identity rather than changing this recipe's weights silently.

`netayume_loading.py` converts the 5.22 GB BF16 split checkpoint on CPU.
Diffusers' `convert_lumina2_to_diffusers` maps the original names and splits
QKV; it removes the original unused `norm_final.weight`. The converted state
must load strictly into the pinned parent transformer config. Header-only
validation of the published file found 400 source tensors and 459 converted
tensors, matching every expected key and shape. Missing, extra or wrongly
shaped weights fail instead of leaving random parameters.

The author identifies the encoder as pretrained Gemma-2-2b and the VAE as
pretrained FLUX.1-dev. Their descriptors, tokenizer and weights come from
the official `Alpha-VLLM/Lumina-Image-2.0` revision
`53504abd8178b30685b6c4c7a4cd181ff78b73e9`, together with the transformer
config and scheduler. The allowlist excludes all parent denoiser weights.
No community conversion or remote Python code is needed. A recipe hash,
process lock, temporary directory, final rename and the sweep of an
interrupted conversion's work directory (`single_file.sweep_work`) provide
the same atomic cache contract as Illustrious and Anima. FP8/int8
quantization applies only after conversion through the normal per-library
`quant_mapping`; full bfloat16 uses the same tree. Nunchaku is refused
before downloads.

The resulting pipeline is standard `Lumina2Pipeline`, which already takes
per-image generators and `callback_on_step_end`. The supplied scheduler is
FlowMatch Euler, static shift 6, with no terminal or beta post-processing.
Mu uses the existing whole-shift override. Negative prompting applies above
CFG 1, and saved True CFG is that effective scale. The pipeline retains
its default normalized CFG, full-step guidance and 256-token sequence.
The author's anime system instruction is passed explicitly on every call;
Lumina adds its `<Prompt Start>` separator. The user prompt remains the
stored image prompt. The fixed system instruction is part of the conversion
recipe, and is not duplicated in Examples or the editor. Negative text is
encoded as the user supplied it. These semantics and standard Euler are
not the author's ComfyUI Euler Ancestral/normal or
res_multistep/linear_quadratic workflow. The existing FLUX VAE preview map
applies to Lumina's unpacked 4-D latents. User LoRAs use the ordinary
compatibility check and hot-swap path; references are unavailable.

The exact-id profile starts at 40 steps and CFG 5. The author card recommends
40-50 and 4-7, but still describes v2, so the guide labels that family
guidance rather than inventing v4 tuning evidence. The only documented
sizes used by this guide are Neta Lumina's 1024-square example and the
author's v2 1024x1536 workflow. Their 1.05-1.57 MP span drives the advisory
highlighting; its prose explicitly says it is an example span, not a
supported maximum, and since 2026-10-05 so does the size line, which quotes it
as "the authors' example sizes" (`pixels_word` `example`, The prompting guide).
The page names the checkpoint "NetaYume Lumina v4", the catalogue's label,
where it had shown the repository's last part, the parent's name (The start-up
menu). The example prompt is the author's workflow image
prompt with only the system prefix and separator removed. No vocabulary
cutoff is published for v4, so none is guessed.

**Tags and prose, as the parent writes them** (2026-11-01). The guide first
had no tag helper, reading the missing cutoff as reason to show no chips; a
prompt of Danbooru tags then got the prose box's spellcheck and nothing
else, though the card's second system prompt names user prompts and Danbooru
tags together and the parent's prompt book says "Build skeleton with tags first, then
flesh out details in natural language". It is now a hybrid helper like the
Illustrious family's, against the live index with no cutoff, as Anima's
(whose card names none either). Everything in it is the parent prompt book's
or the author's v2 workflow's, labelled inherited in the prose and in
`prompt_sources` (`neta.underscores`, `neta.artist`): the person counts its
formula and sequence name (`1girl, 2boys`; `1girl, 1boy, 2girls`), not
one-of; `best quality`, its sequence's last step, beside the workflow's
`masterpiece` and `amazing quality`; and the copilot template's "The artist
tag is reinforced with the @ symbol" as the artist spelling. No order is
checked - the nine steps are mostly general tags no Danbooru category tells
apart - so the Tags menu and Check list the book's sequence as the authors'.
No negative is offered: both the book's and the v2 workflow's give the
negative its own low-quality system instruction, which Lumina2Pipeline does
not apply (it prefixes only the prompt), so a "Set" of the bare tags would
not be their recipe. The book's Feishu prompt book renders only with
JavaScript and was not read.

Sources:
- [Pinned author card](https://huggingface.co/duongve/NetaYume-Lumina-Image-2.0/blob/69c29c441119d43405d8373c654b16827d3cf46e/README.md).
- [Pinned v4 split file](https://huggingface.co/duongve/NetaYume-Lumina-Image-2.0/blob/69c29c441119d43405d8373c654b16827d3cf46e/Unet/v4/NetaYumev4_unet.safetensors).
- [Author v2 workflow](https://huggingface.co/duongve/NetaYume-Lumina-Image-2.0/blob/69c29c441119d43405d8373c654b16827d3cf46e/Lumina_image_v2_tensorart_workflow.json).
- [Pinned official Lumina 2 components](https://huggingface.co/Alpha-VLLM/Lumina-Image-2.0/tree/53504abd8178b30685b6c4c7a4cd181ff78b73e9).
- [Neta Lumina base guidance](https://huggingface.co/neta-art/Neta-Lumina/blob/65c078e75781946e9f3423fe41457adae3eba3cd/README.md).
- [Neta Lumina prompt book](https://neta.art/blog/neta_lumina_prompt_book/) (read 2026-11-01).
- Diffusers 0.40 `pipeline_lumina2.py` and `convert_lumina2_to_diffusers` (when integrated; `pyproject.toml` now pins `>=0.42.1`).

Runtime measurements belong in `docs/verified.md`; conversion tests and browser
smoke checks alone do not measure output quality, speed or VRAM.

## NewBie Exp0.1: pinned components and an explicit sampling recipe

`NewBie-AI/NewBie-image-Exp0.1` selects the official release at
`4f7825a1a7e1ed5c1882a52e3c51d1119a43e298`. Diffusers 0.40 had no
`NewbiePipeline`, despite the card's quickstart, and the published tensors
need explicit mappings. `newbie_loading` strictly converts them on CPU into
an atomic cache, preserving the official id in status and saved metadata.
The recipe hash includes the source revision, scheduler, prompt prefix and
CFG normalization so changes to those cannot silently reuse an older tree.

`newbie_transformer` extends the installed Lumina 2 blocks with the release's
pooled-CLIP conditioning. Gemma 3 supplies penultimate hidden states. The
separate Jina text tower uses native Transformers layers and the author's
unnormalized masked mean; its merged `jina-clip-v2.safetensors` is distinct
from the larger file containing a vision tower and adapter parametrizations.
No remote Python or unused vision weights are needed. Both encoders use
normal forward calls so model-offload hooks work. The native Jina classes
require Transformers 5.16.1 or newer. Quantization is applied after conversion
through the ordinary per-component loader.

The exact-id profile starts at **28 steps and CFG 4**: 28 is the model-card
example, while the author's sampling script uses CFG 4 with midpoint and
18 steps. That script is evidence for a starting guidance value, not proof
that this app's sampler reproduces its output. The author-proposed Diffusers
pipeline instead defaults to CFG 5. These author sources disagree; none is
presented as a measured optimum here.

This app fixes one recipe: FlowMatch Euler with static shift 6, an empty
system prefix for both encoders, CFG throughout sampling above 1, and
whole-sample norm limiting at the conditional prediction's norm. The empty
prefix follows the author's Diffusers proposal. Their training/demo code
also supports system-prefixed Gemma captions but keeps Jina captions raw;
the community proposal's generic Lumina prefix on both encoders is not used.
The norm cap follows the original model, rather than the community
proposal's unconditional rescaling along only the final spatial dimension.
Transformer time is `1 - scheduler_t / num_train_timesteps`, with model
velocity negated for the scheduler, as in the author's Comfy adapter. The
author Diffusers proposal's unscaled timestep is not copied. Blank Mu keeps
shift 6; an explicit Mu goes through the existing whole-shift override.

`NewbiePipeline` exposes one generator per image and the step callback used
for progress, preview and cancellation, with offload cleanup on exit. Its
Gemma input has a 512-token limit and Jina has 2048, following the author's
encoder path and keeping the supplied XML example intact. References
and user LoRAs are disabled; there is no Nunchaku mapping. The author XML
example remains editable text, without comma-tag chip parsing. The size
guide highlights the card's 1024-square example area and explicitly says
it is not a minimum, maximum or quality limit.

**The unconditional is the trained caption dropout** (2026-10-21). The
authors' `finetune.py` drops a caption (`--caption_dropout_prob`, 0.1) by
blanking Gemma's text only: Jina is handed `clip_captions=original_caps`,
the undropped caption. The unconditional the model learned is therefore
Gemma `""` with the image's own Jina vector. The pipeline sent Jina `""`
too, a pairing the model never saw, and at CFG 4 with no negative (the
app's default) every image was the right composition under saturated
glitch noise (TODO `GEN#13`). A blank or whitespace-only negative now
encodes as Gemma `""` beside the prompt's Jina caption; a negative that
says something still reaches both encoders, as in the authors' demo and
Diffusers proposal, so those images are unchanged. A one-token negative
such as `,` is a real negative to Jina and still renders noisy (one seed
pair, by eye).

Ruled out on the card first: the authors' demo stops CFG once NextDiT time
passes `cfg_trunc` 0.25 (`demo.py` defaults: CFG 5, `cfg_trunc` 0.25,
`renorm_cfg` 0, a system prefix on Gemma). Truncation alone left the
empty-negative images flat and covered in glitch symbols, and with the
norm cap off they fell apart into pixel blocks; a system prefix on the
positive changed nothing. Neither is adopted. The training prefix for XML
captions ("...anime images based on xml format prompts. <Prompt Start> ")
on Gemma's positive gave a clean, different picture once the unconditional
was fixed; the empty prefix stays, as recorded above, until a comparison
says otherwise. The conversion recipe is unchanged, since this is a
sampling change and a new recipe would rewrite the 15 GB tree.

**One image per transformer call** (2026-10-21). Image *i* of a batch
must be what a solo run of its seed makes (the refine pass's "One call per
image"). NewBie's batched transformer call broke that on the card: cuBLAS
picks its GEMM kernel by row count, and NewBie's shapes (a 1-row time
embedding, a 486-token caption refiner) fall where 1 and 2 images get
different kernels, so a batch drifted by a few pixel levels from its
solos (TODO `GEN#14`). FLUX.1 and the SDXL pipelines matched at their
shapes. `NewbiePipeline` now encodes the prompts once but runs the
transformer (conditional, then unconditional) and the VAE decode one image
at a time, so every image sees a solo run's shapes. On the card the batch
then hashed as its solos, at the same speed, since a 1 MP NextDiT already
fills the card.

**Anonymous character labels are usable as written** (2026-10-07). The
author's XML example uses `$character_1$` and `$character_2$` literally in
the generation metadata of its [published example image](https://huggingface.co/NewBie-AI/NewBie-image-Exp0.1/resolve/4f7825a1a7e1ed5c1882a52e3c51d1119a43e298/image/XML_prompt_image.png).
The [pinned captioning recipe](https://huggingface.co/NewBie-AI/NewBie-image-Exp0.1/blob/4f7825a1a7e1ed5c1882a52e3c51d1119a43e298/XML%20Prompt.json)
specifies those labels when character names are unknown. The guide now
explains that they may stay, and neither Examples nor Check treats them as
slots that require names. The critic receives the same author excerpt and
caveat. The one-word `1girl` quickstart stub is removed from Examples; the
complete two-character XML remains verbatim.

Sources, checked 2026-09-26:

- [Pinned card and official files](https://huggingface.co/NewBie-AI/NewBie-image-Exp0.1/tree/4f7825a1a7e1ed5c1882a52e3c51d1119a43e298).
- [Author sampling settings](https://github.com/NewBieAI-Lab/NewBie-image-Exp0.1/blob/709e9a482fb2b861ad6aa50dcafb0198cad66c1d/scripts/sample.sh),
  [original CFG implementation](https://github.com/NewBieAI-Lab/NewBie-image-Exp0.1/blob/709e9a482fb2b861ad6aa50dcafb0198cad66c1d/models/model.py),
  [training caption paths](https://github.com/NewBieAI-Lab/NewBie-image-Exp0.1/blob/709e9a482fb2b861ad6aa50dcafb0198cad66c1d/finetune.py)
  (caption dropout, checked 2026-10-21),
  and [demo defaults](https://github.com/NewBieAI-Lab/NewBie-image-Exp0.1/blob/709e9a482fb2b861ad6aa50dcafb0198cad66c1d/demo.py)
  (checked 2026-10-21).
- [Author Diffusers proposal, PR 12789](https://github.com/E-Anlia/diffusers/blob/694e38842aed2b53cb6a0b248e0799aceaf89101/src/diffusers/pipelines/newbie/pipeline_newbie.py).
- [Author Comfy timestep adapter](https://github.com/E-Anlia/ComfyUI-NewBie/blob/29655ed6fa86551abbf1835511764ff151dbbbc5/comfy/model_base.py)
  and [shift configuration](https://github.com/E-Anlia/ComfyUI-NewBie/blob/29655ed6fa86551abbf1835511764ff151dbbbc5/comfy/supported_models.py).
- [Community Diffusers proposal, PR 12803](https://github.com/huggingface/diffusers/pull/12803),
  implementation reference pinned to `e061f982c6c1e162309f9df919662e6fa61e60ea`.
- [Native Jina architecture reference](https://huggingface.co/jinaai/jina-embeddings-v3/blob/343dbf534c76fe845f304fa5c2d1fd87e1e78918/config.json).

`tools/smokes/smoke-newbie.json` checks the profile, XML example selection and
persistence, size warning and saved settings using the fake server on 7872,
and since 2026-10-05 what the area review found an XML prompt needs elsewhere
on the page: the token line under the prompt where no chips count (Animagine
XL 4.0), its anonymous labels accepted unchanged and the critic's XML reorders (The
prompt analyser), jobs and runs named by their words (The browser's queue), a
grid prompt listed by its variable lines and a none that closes only its hole
(Grid preview, The prompt is an axis), the prompt's lines kept beside its facts
(The results viewer) and a comparison's block moves named by tag (Prompt labels
on the sheet). The author's guide has no size range, so the size line quotes
"the author's example" (The prompting guide).
CPU and browser checks do not establish GPU performance or image quality;
hardware evidence belongs in `docs/verified.md`.

## Four anime checkpoint integrations (2026-12-13)

- **Anima Turbo v1.2 (`circlestone-labs/Anima@turbo-v1.2`)** reuses `anima_loading`'s
  pinned Cosmos conversion with SHA-256 verification against `anima-turbo-v1.2.safetensors`
  while keeping bare `circlestone-labs/Anima` on Turbo v1.1. A distinct empty subclass
  `AnimaTurboV12Pipeline(AnimaTurboPipeline)` guarantees `refine.sibling` returns `None`,
  holding Refine until Turbo v1.2 is measured on the card.
- **Z-Anime Distill-8-Step (`SeeSee21/Z-Anime@distill-8step`)** converts the pinned split
  BF16 denoiser via `convert_z_image_transformer_checkpoint_to_diffusers` into a standard
  `ZImagePipeline` tree sharing `Tongyi-MAI/Z-Image@04cc4abb...` (Qwen3-4B, tokenizer, VAE)
  and `FlowMatchEulerDiscreteScheduler(shift=6.0)`. Because `ZImagePipeline` gates CFG at
  `guidance_scale > 0`, the author's ComfyUI CFG 1.0 recommendation maps to `guidance_scale=0.0`.
- **Krea 2 Anime-tuned Turbo (`ricecake/Krea-2-Anime-tuned-Turbo`)** publishes a drop-in
  `transformer/` folder without duplicating Krea 2's encoder or VAE. `krea2_anime_loading`
  validates ricecake's `transformer/config.json` in pass 1, downloads only ricecake's
  `transformer/*` and `krea/Krea-2-Turbo`'s non-transformer components in pass 2, and loads
  the transformer override inside `loading.checkpoint_files_released` + `own_tensors` so
  BF16 shards are released immediately during quantization. Its `model-downloads.json` selection
  and transformer shard map are recorded via `tools/model_downloads.py` (`krea2_anime_selection`).
- **MossYume v0.2 (`duongve/MossYume@v0.2`)** runs on the MOSS-Image architecture, which
  Diffusers 0.42.1 does not ship. `moss_transformer.py` and `moss_pipeline.py` adapt
  OpenMOSS-Team's Apache-2.0 inference code into app-owned classes without `trust_remote_code`,
  registering `backend.backends.moss_transformer` as Diffusers-owned for torchao quantization.
  `moss_loading.py` splits MossYume's fused `*.proj.qkv.weight` tensors into `q`/`k`/`v`
  under strict meta-tensor loading and pairs them with `OpenMOSS-Team/MOSS-Image-SFT`'s
  Qwen3.5-9B encoder, tokenizer, FLUX.2 VAE and `MOSSImageScheduler` (shift 5). Unlike
  OpenMOSS-Image-SFT's default `uncond_skip_layers=(22,)`, `MossYumePipeline` uses ordinary
  CFG (`uncond_skip_layers=()` and `guidance_scale > 1.0`) to match MossYume's ComfyUI recipe
  and negative-prompt semantics.
