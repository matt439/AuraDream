# Design notes — Passes and editing

[All design notes](../design-notes.md)

## Reference images, by gallery id

**Reference images are klein's and are addressed by id.** `Flux2KleinPipeline.__call__`
takes `image` first, resizes each reference to <=1 MP, VAE-encodes it and
concatenates the tokens onto the latent sequence every step; nothing else in
the catalogue has the parameter, so `describe()` reports
`reference_supported` (`"image" in _call_params`), the profile guesses it
from the id until then, `/api/status` merges it like the threshold and the
UI greys the field for the checkpoint. `GenerateRequest.reference` is a list
of **gallery ids**, never paths - a path joined onto `outputs_dir` is an
arbitrary-file read reachable from `/api/generate` - and
`storage.reference_paths` resolves them, naming an id that is missing and a
file that is gone. `applied()` drops them where the pipeline has none, and
`submission.refuse_unusable_inputs` refuses at *submit* rather than at cell 1 of
64: unlike a negative prompt, a dropped reference renders a plain
text-to-image that looks like a success. The module imports `Image` as the
class for typing, so `_reference_images` opens through a local
`from PIL import Image as PILImage`.
**The 2-3x cost the review predicted did not appear.** Measured on the card
2026-09-08 (klein 4B, fp8, model offload, 1024x1024, 4 steps): 10.2 s with
no reference, 9.2 s and 8.2 s with one, 11.3 s with two. Each reference
roughly doubles the sequence and attention is quadratic in it, but under
model offload the per-image weight transfer dominates both, so the estimate
in the panel needs no reference-aware term. The conditioning itself is
unmistakable and reproducible: the same fox, cabin and treeline as the
referenced image, in the pose the prompt asked for, and the same hash twice.

**The chips are numbered, and their order is editable.** klein's guide, its
prompts and the check name references "image 1", "image 2", so the order is
what the prompt means. Each chip carries its number at bottom left, its image
is named "Reference image N (gallery #id)", and it moves the way the tag chips
do - dragged, or Alt+Left/Right on its × - with Delete on the × dropping it and
focus going to the next chip's ×, else the previous one's, else the emptied
row (`tabindex="-1"`, a group named "Reference images"), rather than to
`<body>`. Not the field's badge: a focused badge opens its tip, which then lay
over LoRA and Seed for someone who had only clicked the last × away. Every move builds a new array and goes through
`setReferences`, the one writer, so the panel is remembered, the preview asked
again and the prompt check marked stale ("references changed since"). A chip
whose thumbnail does not load - an image deleted since, or an id this browser
remembered - is marked deleted rather than showing a broken image. The note
under the caption counts "1 of 4" and asks for numbers in the prompt only from
two references on (one needs none, as BFL's own example shows); it no longer
says each lengthens the sequence, a cost measured above as absent. Where the
field is greyed its empty chip row is hidden, the caption, badge and note
staying; the badge says what references do where they are taken, rather than
the unsupported checkpoint's sentence (U36, U62, U77, U95).

**A deleted reference leaves the chips.** An id the gallery no longer holds
used to stay a chip - with the browser's cached thumbnail in the session that
deleted it, a broken image after a reload - until Generate was refused with
"no gallery image with id 4", an id the chips never showed. `forgetImages`,
the one place the page drops deleted ids, drops them from `referenceIds`
too (through `setReferences`, the one writer) and its caller says so in the
gallery's line; the per-image confirm said "It is reference image N in the
panel" before the delete (since 2026-10-11 there is no per-image confirm:
the image goes to the recycle bin and the note after it says so, and only
Delete permanently in the bin asks). Reuse restores a record's references
synchronously and then asks `GET /api/images/{id}` for each, dropping only
those answered "unknown image" (see "Per-control defaults and Reuse"). The
server still refuses a missing reference at submit (`storage.reference_paths`),
and a binned one too, "is in the recycle bin; restore it to use it".
And a starred image keeps its references through Delete unstarred: they are
part of what made it (see "Delete unstarred").

**A reference deleted elsewhere is asked about, not guessed at**
(2026-10-05). `forgetImages` covers a delete this page made. One made in
another tab, or before a reload, reached nothing here: the chip kept the
browser's cached thumbnail, and every Generate was refused with "no gallery
image with id 5" until the chip was removed by hand. Now a chip whose picture
fails is marked `.gone` and asks `GET /api/images/{id}`, and so does a submit
refused with that sentence for one of its payload's references
(`dropGoneReferences`); either drops it only on "unknown image", as Reuse
does, through `forgetImages`. A passing failure - no server - keeps a live
reference, marked as a failed picture marks it. The refusal then says what
happened in the page's words - "Nothing was queued: reference #5 has been
deleted, so it was taken out of the references. Generate again to run without
it." ("Run the grid again", "Run the comparison again" after those) - so one
more press is enough. A reference binned in another tab (2026-10-12) was
refused with "reference image 4 is in the recycle bin; restore it to use
it", which the page did not read: the chip stayed, every press was refused,
and with references [6, 4, 5] "reference image 4" named the gallery id where
the chips' "image 4" would be a fourth chip. The page reads that form too and
says "has been moved to the recycle bin" in its #N.

**A gone adapter leaves LoRA** (2026-10-12). The adapter list is read on the
first status and at a load, so a file renamed or removed while the page was
open stayed selectable, and every Generate was refused with `loras.path_for`'s
sentence - the directory's full path and the variable that moves it, which
is for whoever runs the server, not for the page. A refusal naming the chosen
adapter now reads the list again (`dropRefusedLora`, `dropRefineLora` for the
Refine dialog, whose carried adapter has no control: it could not run the
pass at all until a reload), drops a name no longer offered and says so. It
keys on the list, not on the server's wording: the list is what decides
whether the next press can run, and an adapter refused for something else
keeps its sentence. A pass whose adapter goes while a press waits on its
preview runs nothing at that press - it would have been a different pass
from the one asked for, and the record would be honest about it but the
press not. Re-reading the list on focus would also pick up files dropped in,
but would rebuild the options under an opening select; not done.

The review's U61 first added a required-reference example and a Check note.
Matt later reopened [photo and sketch import](../maintainer/plans/plan-workstation-features.md#photo-and-sketch-import)
as `GEN#8`. Gallery import creates a source row with its own ID. Its
SQL row and normalized PNG carry the original display name as an import
marker. The server applies EXIF orientation, composites transparency on
white, and drops the original metadata before writing the RGB PNG. The source
appears in normal gallery browsing across checkpoints and is excluded from
checkpoint-only render history and the settings sheet. Reference and Refine
use the same gallery-id paths as generated sources. The imported image
itself has no sampling settings to reuse or replay.

## Instruction editing starts with a distinct source contract

**CPU contract and persistence slices, 2026-10-27 (`INP#11`).** Matt commissioned
continuing without the card. The recipe now carries through generation types,
SQL/PNG, replay/refusal, source lifetime, bundles and reindex. A cold source
preview binds full original RGB proof and exact geometry. Stage 2 (below)
added the call, the queueing route and the dialog while the real-server gate
was closed. The
[feature plan](../maintainer/plans/plan-instruction-editing.md#first-frozen-contract-2026-10-27)
owns the frozen recipe and sizes; the [carry inventory](../maintainer/plans/instruction-edit-carry.md)
and [bundle contract](../maintainer/plans/instruction-edit-bundles.md) own integration acceptance.

**Current status, 2026-11-20.** The public `kontext-v1` recipe resizes square
sources to its 512x512 working and output size. Stage 3 measured it on October 27.
Stage 4 released the bounded recipe on October 30 (PR #17). The real-server
browser acceptance and fresh-process replay passed on November 18 on the frozen
replacement fixture. [Card acceptance](../verified.md#kontext-real-server-and-browser-acceptance-2026-11-18)

`INP#13` covers the larger square recipe and six non-square cases. Its browser
rehearsals passed against the fake server on November 20. The 5080 preflight
held before server start on both host-memory readings. [Trial admission](../verified.md#larger-kontext-browser-trial-admission-2026-11-20)

An editor's `image` argument is a source for an instruction, rather than a
klein reference list or a Refine strength. It must get explicit capabilities
and retain its pass kind through every producer and reader. The installed
Kontext class also recomputes output dimensions from its default area, and
normally resizes a source to a preferred resolution. Explicit width/height
alone would silently turn a small trial into about 1 MP. The pure contract
therefore fixes the resize itself and requires both the output-area override
and disabled automatic source resizing in a future call.

Portable edits need a durable original-source descriptor, including a full
RGB pixel digest. A foreign numeric id can name unrelated pixels after import;
unproven links must become null while retaining edit intent and provenance.
They cannot follow Refine recovery's source-dropping fallback. An old bundle
reader ignores unfamiliar fields, so instruction edits introduced manifest v2.
The [bundle rules](../rules.md#image-storage-and-gallery-bundles) give the current
version precedence. Strict SQL/PNG agreement and complete source proof cover
import/reindex fast paths as well as decoded paths. Unresolved sources retain
intent. Explicit ordinary Refine children change pass kind.
Supplied-config checks and the installed image-to-CPU-tensor audit are built.
The six pinned configs were fetched at the revision on 2026-10-27, passed
`validate_configs` and are pinned by hash (`QUALIFIED_CONFIG_HASHES`). They are
not committed: the repository is public, and they come from a gated,
non-commercial repository.

**Stage 2 (2026-10-27): built on a stand-in, closed on the real server.**

*Why a backend method, not a setting.* The gate is the backend instance's
`instruction_edit_qualified()`. At stage 2 the real `DiffusersBackend`
answered with a literal False. A typo or stale shell could have set a variable
or flag to run a 12B editor outside its qualified envelope.
The bounded stage-3 trial does not establish that other configurations fit.
A method also means a test stub or the fake can open the gate without the
real server being able to. A source scan holds every definition to the
literal. Only `True` itself opens the gate, so a truthy leftover cannot.
The stage 2 editor load holds were unconditional. Stage 4 slice 4 opened
the load path for the exact Kontext id inside the measured envelope, through
the pinned configs-then-weights loader. [Model and loader](../rules.md#model-and-loader)

*Why the release is a literal, not a setting (stage 4 slice 7).* Opening the
real gate is one changed literal, `return True` in `DiffusersBackend`, held by
the same source scan, rather than a flag that could open the editor on a
machine nobody measured. What the literal opens is narrow on purpose:
`QUALIFIED_ENVELOPE` pins the exact id, fp8, model offload, Windows CUDA 0,
Eager, the re-measured diffusers 0.42.1 and square sources processed at
512x512. Every load entry and queue admission checks the applicable parts
of the envelope and names the first unsupported choice on refusal.

*Why a dedicated route.* `POST /api/instruction-edit` exists because
`/api/generate`'s `refuse_unusable_inputs` refuses everything on an editor
through its text-to-image check. Opening `submission.unusable_input` instead
would also have opened Re-render and More seeds of edits, which stage 2 does
not qualify. The route also fixes the order in one place: the gate answers
before any file is read, then the source is bound before `check_budget`. So
the job carries the complete identity it is keyed and saved by. Generate,
Re-render, More seeds, Swap tags, Then refine and Finish are unchanged and
keep refusing in words. (Stage 4's slice 8 later opened More seeds of an edit
through its own `producer` branch; see below.)

*Why the per-cell recheck.* A queued edit can wait behind other work while
its source is binned, deleted or rewritten, or while the stand-in's gate
closes. `_recheck_edit` asks the gate again and re-proves the source as each
cell begins, before the backend is called. The failure is then one cell's
words, not a render of different pixels under the old proof. `planned_keys`
skips edit cells while the gate is closed for the same reason: a gate closing
mid-job must not break every later rerun's planning. Since stage 4 the
recheck and `planned_keys` also ask the measured envelope: a selection that
leaves it mid-job fails the cell in the envelope's words, and planning skips
the cell rather than break.

*Why no catalogue entry until stage 4.* The first card trial used a harness with one bounded
configuration; the public loader and replay paths still await stage 4. Listing
Kontext in `CHECKPOINTS` then would have shown a choice whose every action is held.
The editor therefore stayed a known, profiled id that the loader refuses.
Text-to-image on it is refused with its
own sentence, and the page holds Generate in those words. Stage 4's slice 6
lists it, last and held: Switch & load and Apply & save refuse in the gate's
words before the Hub, the save and the unload. Since slice 7's release that
refusal is the envelope's, for a choice outside it only.

*Cleanup in `finally`.* The call frees the offload hooks and closes the
prepared source in `finally`, so a cancel, a decode error or a refused
result leaves no hooks on the pipeline and no open image. The stub tests
were checked to fail when either cleanup line is removed. Errors are raised,
never `assert`ed, so `python -O` cannot skip them.

*The entry point on the real server.* "Edit by instruction…" is shown
everywhere, rather than hidden until an editor can run, as the
[plan's lifecycle](../maintainer/plans/plan-instruction-editing.md#lifecycle-and-interaction) asks.
The dialog says why it is held and offers Open Models…, which since stage 4's
slice 9 opens the picker on the editor's row without switching. Reuse on a
resolved edit opens the dialog, never Generate, because the instruction only
means something against its source. The wide viewer gets no Edit tool yet,
which keeps `smoke-wide` untouched; the context menu reaches the dialog at
every width.

**Stage 4 (2026-10-29/30): released inside the measured envelope in PR #17.**
The [plan](../maintainer/plans/plan-instruction-editing.md#stage-4-the-qualified-first-slice-2026-10-29)
records the ten slices; the reasons that are not obvious from the code:

*Why an envelope, not wider defaults.* Stage 3 measured one configuration.
Every unmeasured choice is refused in words naming it, never silently moved
to the measured one, because a quiet substitution would put a different
loader under the user's selection. Aspect, not source size, is the measured
dimension: every 1:1 source renders at 512x512, so only the Lanczos input
differs.

*Why refuse in `validate`, before the Hub, the save and the unload.* A switch
used to unload the working model and only then let the load refuse; for an
editor held outside the envelope that cost a reload of the working model for
nothing. The switch now refuses first, so the working model stays loaded.

*Why More seeds but not Re-render.* More seeds of an edit asks for new seeds
of the same instruction against the same proven source, at the frozen
geometry: exactly the recorded intent, re-proved against the source's pixels
before it queues. Re-render's only lever is a new width and height, and an
edit's size is its source's frozen geometry, so at its own size it is
already rendered and at another it is not that edit. A worded refusal that
points at More seeds and Reuse says that; a quiet "already rendered" did
not. Generate keeps the held words because the editor has no text-to-image
call; Finish stays held by stage 4's defaults, its replay of an edit
unqualified.

*Edit time estimates.* `gallery_reports._cell_ms` returns no estimate for
edit cells, including More seeds of an edit. Stored edit durations are
available for reporting. Kontext carries the source's image tokens beside
the output's, so matching a plain render by output size would misstate the cost.

*Why the server words the page's holds.* The per-option holds in Models
(`loader_holds`) and the source's aspect (`source_reason`) come from the
same envelope the server refuses with, so the page never decides a hold
itself and never says something the server would not.

*Why a draft survives a switch to the editor only.* Open Models… exists to
get the user to the editor, so losing the typed instruction on the way was
the dialog working against itself. The instruction and seed carry; steps and
guidance come from the recipe's preview, because the old checkpoint's
values mean nothing to the editor. Any other switch still clears the
drafts, which were written for the model they were typed against.

*Why the card step is one load.* A FLUX load here spikes host RAM by
40-50 GB, so the acceptance step starts the server on the editor directly
and never switches from Krea; matching stage 3's pixels from another
process is its cross-process replay check. The Krea-to-editor switch is
another RAM path, left to a separate optional session.

## LoRA adapters are the environment's and are hot-swapped

**A LoRA is the environment's capability, not the checkpoint's.** All three
families mix a loader in, so what decides it is peft and the quantizer:
`lora_unavailable_reason()` refuses `AURADREAM_QUANT=nunchaku` (already 4-bit
SVDQuant; the modules PEFT would wrap are not `nn.Linear`) and a missing
peft up front, the way `loading.nunchaku_preflight` refuses, and `describe()`
answers `lora_supported` with no pipeline loaded at all. Adapters are
**hot-swapped on the live pipeline** in `generate()`, never baked into
`load()`: diffusers strips and re-attaches the offload hooks around the
injection, so the "adapters must precede `enable_model_cpu_offload`" rule
does not hold, and a second load path driven from the job worker is the one
thing `main.ensure_loaded` exists to prevent. `_apply_lora` tracks
`(name, weight)` itself and a weight change is a `set_adapters`, which is
what makes `0-1x0.25` one load and four re-weightings; a failed injection
or re-weighting unloads and clears that state, because the alternative is
every later cell running under an adapter nothing recorded - or, after a
failed re-weighting, a cell asking for the old weight matching the stale
record and rendering with no adapter
(`test_a_failed_reweighting_forgets_the_adapter_it_had`). The request carries a *name*
(`_bare_name` refuses separators) and `backend/loras.py` is the only place
one becomes a path, resolved under `loras_dir` and checked to still be
inside it. `.safetensors` only: a `.bin` LoRA is a pickle.
**torchao fp8 + PEFT was the unverified part, and it works**: measured on the
card 2026-09-08 (FLUX.1 Krea dev, fp8, model offload, a 172 MB FLUX.1-dev
LoRA) - the adapter changes the image and reproduces, `unload_lora_weights`
restores the base hash exactly, and **weight 0 is byte-identical to no
adapter**, which is what proves the weight reaches the maths rather than
merely being recorded. A three-weight sweep was 17.5/16.3/18.6 s against
15.4 s unadapted: the swap between cells costs nothing measurable. The row
keeps `lora` at weight 0 rather than nulling it - the adapter *was* attached,
the way CFG 0 is recorded as 0 - and `distinct_count` is what says the 0 cell
matched the baseline.

**An adapter for another checkpoint is not offered, and is refused by name.**
The directory is the directory, but a LoRA is a set of deltas addressed to
modules by name, and PEFT injects it by looking those names up on the
denoiser: the one FLUX.1 adapter in `loras/` (Frosting Lane, keys under
`transformer.single_transformer_blocks.*`) was listed on Z-Anime, chosen, and
failed at the first cell with a PEFT traceback naming neither model
(2026-09-20). `loras.mismatch` is that lookup run ahead of time: `targets()`
reads what the file addresses through the pipeline class's own
`lora_state_dict` - so a kohya or ComfyUI layout is seen the way the injection
sees it - and finishes the names with `convert_unet_state_dict_to_peft`
exactly as `load_lora_adapter` does (SDXL's kohya conversion stops at
`attn1.processor.to_q_lora.down.weight`), then compares module names and
widths against a `loras.Denoiser`. A family table was considered and
rejected on the cases it gets wrong: FLUX.1 and FLUX.2 [klein] share every
block name and differ in the count, FLUX.1 and Krea 2 share the names and
differ in the width (3072 against 6144), and only the denoiser's own module
list knows either. The `Denoiser` is the live pipeline's once there is one
(`transformer_name`/`unet_name` names the attribute; a PEFT-wrapped target
is read through its `base_layer`) and before that `loading.denoiser` builds
the class from `model_index.json` and the denoiser's `config.json` under
`accelerate.init_empty_weights` - every name and width, no weights, tens of
milliseconds - which is what lets the listing answer at page open. Illustrious
is read from its cached conversion (`single_file.converted_tree`) or not at
all: a listing must never be what starts the 7 GB conversion. Where no
config can be read the fit goes *unchecked*, not refused - the load that
follows either answers it or fails with the real reason - and the page
fetches the list once more when the status turns ready. The listing carries
each adapter's `detail`; the page hides an entry on it and names it in the
tooltip with the reason, so a file dropped into the directory that never
appears is explained rather than missing - after the tooltip's own sentence
(the directory it reads, what Weight does), not in its place, and without the
file's name twice, since a `detail` starts with it (U118); `/api/generate`, `/api/grid` and
`/api/rerender` answer 422 with the same reason and the CLI exits 2 with it.
Measured on the frosting-lane file against the cached checkpoints: fits
FLUX.1 Krea; 494 modules Z-Image has not got; 454 klein has not got; the
right names at the wrong width on Krea 2; no `transformer` on SDXL.

**The skeleton is never built beside a load** (2026-10-05).
`accelerate.init_empty_weights()` builds on the meta device by replacing
`torch.nn.Module.register_parameter` - for the whole process, every thread,
while it lasts - and puts back what it found on entry. The page asks
`/api/loras` on its first status, so on a cold process the listing built the
denoiser's skeleton while a Load pressed within seconds of opening the page
ran on another thread: the load's parameters went through the patch as
torchao quantized them, and WAI failed three times out of three with
`Float8Tensor.__new__() got multiple values for argument 'qdata'`
(`docs/verified.md`, Behaviour). Two builds at once - two listings - were a
second hazard: the one leaving last restores the other's patch, and every
parameter registered after that, the next load's, would go to meta for the
life of the process. `torch.device('meta')` as a context would patch nothing
shared - its TorchFunctionMode stack is per thread in torch 2.13, and the
one module global it sets, `torch.utils._device.CURRENT_DEVICE`, only
dynamo's guards read - but it puts every tensor a constructor makes on meta,
buffers and intermediates included, where `init_empty_weights` leaves buffers
on the CPU, and a constructor that reads a value it computed (`.item()`,
`.tolist()`) fails there; the catalogue's denoisers were not each checked
against it. So the two are kept apart instead: `loading.weights_loading()`
is held across the whole of `load()`, the single-file conversions that patch
the same way inside it included, and `loading.empty_weights()` wraps the
build. A load waits out a build in progress - tens of milliseconds; a build
asked for during a load raises `LoadInProgress` rather than wait the minutes
out, and the fit goes unchecked until the load, as for a config out of reach,
the listing after the status turns ready answering from the live denoiser;
builds go one at a time. Every other weight load in the process - Expand's
rewriter, the translator - runs with the pipeline loaded, when the fit reads
the live denoiser and builds nothing. `tests/backend/test_conditioning.py` runs each
case on threads; on the card, three fresh WAI processes with Load pressed
0.87 s after the page opened each loaded, the listing logging the fit
unchecked during the load.

**Two integrations refuse adapters by the id, whatever the environment**
(2026-10-05): Anima Turbo and NewBie, whose pipelines are this repo's own
classes with no adapter path. `loading.lora_refusal(model_id)` is that one
refusal, from the loaders' `MODEL_ID` constants and case-insensitive, and
`DiffusersBackend.lora_unavailable_reason` asks it after the Nunchaku check
and ahead of the peft and loader checks. The fake server sets its own
refusal from the same function, so the browser checks see the greyed select
and the 422 at submit the real server gives; until then the fake offered
adapters on both. A grid's LoRA weight axis dead for that reason, or any
other, reads "unavailable" and quotes `/api/loras`' detail once that list has
answered (`loraRefusal`, `syncConditioning`), as the dead Mu axis quotes the
Mu tip, and its syntax help (`gridLoraTipDefault`) comes back where an
adapter can apply.

## The refine pass

**A refine pass keeps the picture, which a direct render at a larger size
cannot.** The size guides had been saying so in the authors' words and the
app had no way to do it: FLUX.1's "render at 1-2 MP and upscale", and WAI's
1024x1344 followed by a 1.5x hires pass at denoising strength 0.35-0.5. What
the app had was Re-render, whose own notes say what it delivers - the latents
are drawn at the requested shape, so the same seed at another size is a new
sample - and the measurements say where a direct large render goes wrong
(Illustrious at 2048 rendering the shelves and omitting the doctor its 1536
kept). A pass is `GenerateRequest.refine`, a gallery id, and `strength`: the
source is resized to the request's width and height, encoded by the VAE,
noised to the point on the schedule the strength names and denoised from
there under the request's own prompt, negative prompt, steps, CFG and seed.

**It runs the sibling pipeline over the components already loaded.**
diffusers ships an image-to-image class beside most text-to-image ones, by
name (`FluxImg2ImgPipeline` beside `FluxPipeline`) and over the same
components, so no extra weights are downloaded or allocated. With model
offload, the source's VAE encode keeps the VAE resident beside the denoiser
through the pass until the final cleanup; the measured WAI and FLUX.1 peaks
are about 0.16 GiB above a direct render at the same size. Sharing weights
does not imply the same peak residency.
`refine.sibling(type(pipe))` is the lookup, and the whole capability: the
name with `Img2Img` in it, only for the class diffusers itself exports under
the pipeline's name (a local class that merely shares one has components
nobody checked), and only where the sibling's `__call__` takes
`refine.REQUIRED` - `image`, `strength`, and the `generator` and
`callback_on_step_end` `load()` insists on - and every argument in
`refine.CARRIED` that the text-to-image call takes. `CARRIED` is the list
`generate()` passes besides the size, held to that function's source by
`tests/backend/test_refine.py`: a sibling that lacked `negative_prompt` or `sigmas`
would have it dropped by the backend's drop loop, at DEBUG, and render a
refine the row then describes wrongly. In diffusers 0.40 that gives FLUX.1
(Krea dev, dev, schnell), SDXL (Animagine, Kohaku, Illustrious, WAI),
Z-Image (Turbo, Z-Anime) and Qwen-Image a pass, and Krea 2, FLUX.2 [klein],
ERNIE-Image and Lumina 2 (NetaYume) none; Anima and NewBie run this repo's
own pipeline classes. The later exact Anima extensions are bounded below;
the other local classes still have no registered sibling. A table of families was not
written: the loader is model-agnostic, and so is this. Each profile carries
`refine_supported` as its guess before a load, `describe()` answers from the
class after it, `/api/status` merges the two like `reference_supported`, and
`tests/backend/test_refine.py` holds every guess to the installed diffusers.
If the live class supports the pass but the profile has no strength, status
reports `refine.DEFAULT_STRENGTH`, matching request defaults and the tooltip.

### Anima's measured same-size passes (2026-11-17)

Three independent private trials measured 1024-square recipes and three
strengths; none measured general enlargement. Their source integration is
limited to RTX 5080, Windows CUDA 0, fp8/model offload, Eager/Native,
diffusers 0.42.1 and 1024-square gallery source and output.

| Variant | Full steps / CFG | Provisional opening | Steps at 0.125 / 0.25 / 0.4 |
| --- | --- | --- | --- |
| Turbo v1.1 | 8 / 1 | 0.25 | 1 / 2 / 4 |
| Aesthetic v1.1 | 30 / 4 | 0.125 | 4 / 8 / 12 |
| 2.9B Preview v1 | 30 / 4 | 0.125 | 4 / 8 / 12 |

Compare 3 uses the server's measured 0.125/0.25/0.4 values. Other sizes,
sampling values and loaders stay held with their reason rather than being
silently normalized into a direct render. The openings are agent-reviewed
conservative choices, not author recommendations or anatomy-repair promises.

Aesthetic/Preview keep ordinary negative conditioning at CFG 4. Separate
bounded card probes checked known empty controls, a nonempty negative that
changed the pixels, exact repeat/recovery, cancellation and an unchanged
direct sample afterwards. The stored `true_cfg=4` is the existing effective
negative CFG, so admission accepts it on replay without exposing a separate
True CFG knob or clearing the user's text. Turbo at CFG 1 still ignores its
negative. Arbitrary text remains subject to the existing encoder limits;
these branch checks do not promise prompt quality.

The three exact local classes are deliberate resolver extensions. Each profile
still describes structure, while `refine_qualification` and the backend's
supplied facts decide admission. An unknown GPU remains held; a normal load
refreshes hardware facts and cold readers only inspect them. Native checks
include late environment/default/registry changes without importing frameworks
from status or Check. Queue, every actual grid combination, per-image planners,
CLI and retained recovery check the same bounds. Then refine's id 1 is only a
stand-in: its future source size comes from its base request, never that row.

`refine_admission` proves the actual PNG size and gallery RGB provenance before
decode/use, including after a queued source changes. A same-size fit may return
its original PIL object, so ownership transfers instead of closing that image.
Each variant frees the loaded owner's hooks after every one-image call, matching the
private measured sequence. Its explicit flow rounding stays separate from Mu;
the server supplies preview step counts and reads start sigma from the same
Anima schedule block on a copy. Existing keys, run ids and stored intent do not
change. CPU/browser checks establish this integration's source behavior; the
real-server card acceptance and measured limits remain in the
[owner](../maintainer/plans/plan-anima-refine.md).

### Tiled Refine on Animagine XL 4.0

Tiled Refine makes one 2048-square result from a 1024-square RGB gallery
source. It enlarges the source with frozen 2× Lanczos preparation and
applies four overlapping SDXL inpaints in order, overlaying each on the
composite seen by the next. Only a finished composite reaches the gallery.
The normal cancel and pause checks run at each denoising callback, and
recovery starts over from the original source. The fixed seed arithmetic,
feather and crop geometry preserve the measured algorithm.

The `tiled_refine` intent stores the original source ID, the full RGB proof
of the original and the independently hashed prepared canvas. Both proofs
travel in the row and PNG. Bundles with tiled passes use format 3 and
re-establish the source by proof when remapping IDs. An unresolved source
retains the recipe and blocks replay. Older ordinary Refine keys keep their
existing layout and meaning.

The explicit choice uses the exact pinned model and loader envelope in the
[tiled Refine plan](../maintainer/plans/plan-tiled-refine.md#4-public-flows-and-release).
The four private comparison scenes showed visible changes to some fine
features and flat fields. A render can redraw details and introduce bands.

### Shared Refine construction and execution

**`refine.build`, not `from_pipe`.** `DiffusionPipeline.from_pipe` is the
library's own way to make one pipeline from another "without reallocating
additional memory", and it ends in `new_pipeline.to(dtype=dtype)` - float32
unless told otherwise - over modules the first pipeline is still using,
torchao-quantized ones among them. The sibling is constructed directly
instead: each constructor parameter from `pipe.components`, or from
`pipe.config` for the plain values (SDXL's `force_zeros_for_empty_prompt`),
and an error naming a required one the pipeline has not got. A constructor
only registers what it is handed. The offload hooks are the modules' own, so
they come along; the scheduler is the same object, which is what lets
`schedule.forced_mu` - patched onto the loaded pipeline's scheduler - reach
a pass, and a static scheduler is handed the pre-shifted `sigmas` exactly as
a text-to-image call is. The adapter goes into the denoiser through the
loaded pipeline (`_apply_lora`) and the sibling shares the denoiser. Built
on the first refine, kept, and dropped on unload - it is a second set of
references to the same modules, and kept past that an unload would free
nothing.

**One call per image, because the VAE's encoding is sampled.** Every other
batch here is one pipeline call with a list of generators, one per image, so
that image *i* is what a solo run of its recorded seed makes. An
image-to-image call encodes the source before it draws the noise, and that
encoding is a *sample* from the VAE's posterior: `FluxImg2ImgPipeline` loops
over the images it was given - one - and draws that sample from the first
generator alone, so image 2 of a batch got image 1's encoding and its own
noise, and its recorded seed reproduced something else. SDXL's sibling
samples per generator and would have been fine. `DiffusersBackend._refine`
makes one call per image with that image's generator (a scalar: the sample,
then the noise, from one stream, on every pipeline), which costs a text
encode and a VAE encode per image instead of per batch and makes the
invariant true by construction rather than per pipeline. Measured on the
card (`docs/verified.md`): image 2 of a batch of two is byte-identical to a solo
run of its seed, on SDXL, FLUX.1 and Z-Image alike. Progress counts through the images
(`batch["index"] * steps + step`), so a batch's bar does not start over.

**The sibling has no hook list, so the loaded pipeline frees the card.**
`enable_model_cpu_offload` was called on the loaded pipeline;
`maybe_free_model_hooks`, which every call ends with, returns at once on a
pipeline that never had it called (`_all_hooks` is absent). After a refine
the last component used - the VAE - would stay on the card until the next
call's first forward. `_refine` calls the *loaded* pipeline's
`maybe_free_model_hooks()` in a `finally`, which resets the chain the way a
text-to-image call's own ending does, after a cancel or a failure too.
Measured: the device reads the same 1.4 GiB after a pass as after a
text-to-image call, and the source's own request renders the same hash after
the passes, a batch and a cancelled pass as before any of them.

**`steps` is the schedule's length; the strength decides how many run.**
The pipeline builds the full `num_inference_steps` schedule and starts part
of the way down it, and how the count rounds is the pipeline's own: SDXL
runs `int(steps * strength)`, the flow pipelines `steps - int(steps -
steps * strength)`, so 28 steps at 0.4 is 11 on SDXL and 12 on FLUX.1. The
row records `steps` as asked - it is what reproduces the pass. Progress and
estimates account for the sliced schedule: the step callback reads
`pipe.num_timesteps` for progress events, while the initial job total uses
`refine.steps_run` with the checkpoint's integer rounding. `refine.start_index`
also makes the duplicate advisory count strengths that begin at the same
step; reproduction keys retain the requested strength. `gallery_reports.step_cost_ms`
uses direct rows only. `gallery_reports.refine_cost_ms` keeps full per-image refine
durations, including encoding and decoding, grouped by actual denoised step
count at the same size and checkpoint. A refine estimate needs matching
history for every count; it does not extrapolate from direct renders or a
different count. SDXL's call raises below one step, so
`GenerateRequest.check_refine_steps()` refuses `int(steps * strength) < 1`
after the capability check, and for a grid checks each expanded cell by name
instead of unused base values. The preview reads its sigma at
`scheduler.begin_index + step + 1`:
a pass starts at the index its pipeline set on the scheduler, and read from
the top the gain was that of a far noisier step than the one just taken.

**The source is covered and cropped, never stretched.** `refine.fitted`
scales the source until it covers the requested size and crops the centre,
Lanczos. The scale buttons multiply the source's size (`refine.scaled`, each
side rounded to 16, half up - written out because `round()` rounds half to
even and the page's `Math.round` does not, and the scale buttons and the
CLI's `--scale` must land on the same size), where the crop is a few pixels
at most; a size of another shape is a reframing, and the size line says
"cropped to this shape" and how much it keeps ("keeping the middle 56% ×
100%"), from `refine.fitted`'s own arithmetic - cover, each side rounded
half to even as Python's `round()` does, the centre cut out - which the
page repeats (`refineKept`) so the number and the frame drawn on the large
source are the pass's. Keep shape, on by default, moves the other side to
the source's shape when W or H is typed: typing one side is how "2000 wide"
is asked for, and alone it reframed the picture. It acts on typed input
only, so a script that sets both sides means the size it sets; off, a
reframing is one keystroke. The resize is in the backend rather than left to
the pipeline because SDXL's image-to-image call takes its size from the
image and has no `width` or `height` at all.

**It opens at a size the checkpoint holds.** The dialog opens at the scale
last run, 1.5x the first time, or the largest smaller factor that the pass
takes and that is not past the tight line (below), else at the source's
own size; a scale it passed over says so on its button, one click away -
"(last run at 2×)" for a remembered one, "(the usual opening size)" for the
1.5x a first open takes (`refineSkipped`) - and while W and H are the size it
opened at, the size line says why, naming the next scale up and the line it is
past (`refineCapNote`: "1.25× and larger go past the 1536×1536 (2.36 MP)
measured on Z-Anime at fp8", or the generic "may run tight on 16GB VRAM").
Pixels grow with the factor, so what holds for that scale holds for every
larger one. Only a remembered scale used to be named: every Z-Anime source
from about 1.5 MP, the author's own 1024x1536 included, and every such FLUX.1
source opened at 1x and said nothing, though a refine pass is expected to
upscale (2026-10-05). The dialog used
to open at 1.5x or the remembered
scale whatever that came to: a 1.5 MP FLUX.1 source opened at 3.5 MP, and
after one 2x pass every later source opened at 2x - past what the card
holds (it fills at 2.4 MP), and on FLUX.1 at a size where the profile's
own 0.1 starts near sigma 0.65-0.92 and repaints the subject. Open and
Enter, the fastest path, ran exactly that. The line is the profile's
measured one where `docs/verified.md` has it, so WAI, which ran 8.6 MP, still
opens at 1.5x; an unmeasured SDXL checkpoint opens capped at the generic
line, one click from 1.5x or 2x. The guard is unchanged and is still the
only refusal. A run at the size the dialog opened at in place of the scale
it was asked for leaves the remembered scale alone (`refineCapped`): that
size was the dialog's choice, and remembered as the user's, one Enter on a
1.5 MP FLUX.1 source opened every later 1 MP source at 1x - the 2x trap
above, turned round. The scale buttons carry `aria-pressed` beside `.active`, as the
panel's size strips do; past the guard they stay `disabled` with the reason,
the documented exception, and they are no roving tab stop.

**Everything else is the reference image's design.** The source is an id,
never a path, resolved through `storage.reference_paths` under its own noun;
refused at submit (`_refuse_unusable_inputs`, and the CLI before its load)
where the checkpoint has no pass or the image is gone, because a night of
refinements that rendered as plain text-to-image at the larger size would be
a night of new pictures. Jobs and the CLI check again after loading, before
any cell renders, and fail if the live capability would drop the requested
source. `applied()` still normalises an unsupported pass away,
with the strength back at its default - a strength with no source is not a
setting, as a LoRA weight with no adapter is not - and with any references,
since the sibling's `image` is the source. `refine` and `strength` are
columns (`_migrate`), keys of the PNG's chunk, `Denoising strength` and
`Refine` in the A1111 block, `refine:` and `strength:` in the search
grammar, `strength` and `refine` in `stats --by`, and the fourth optional
element of `CellKey` (`grid.refine_key`, `id@strength`). Re-render,
`--from-image` and Reuse carry both; a database merge remaps the source id
with the reference ids and drops one whose image did not come across.
PNG-only recovery uses `reference_sources` and `refine_source` descriptors
(filename, decoded-pixel hash and dimensions), recorded by `save_image` and
database merges. It imports each proven source first, then records its new id.
Legacy ids without provenance, mismatches and missing sources are cleared
and counted as unresolved; an unproven id is never used as a destination id.
Changed links are written back into in-place PNG metadata too, without
recompressing pixels, so `--from-image` sees the same links as the rebuilt row.
`GridRequest.strength_axis` (`--grid-strength`) is an axis only beside a
source; on the page it is the Refine dialog's Strength box holding more
than one value. Reuse on a refined record asks `GET /api/images/{id}` for
its source, which the record holds by id alone, and opens the dialog on it.
A source deleted while the dialog is open is the server's to refuse: in the
dialog, where Refine waits for the preview of changed boxes (the preview runs
the submit's checks), and at submit otherwise. The page says it as it names
any image that has gone - "#28 has been deleted, so it cannot be refined."
(`refineSourceGone`: the preview's refusal, Refine's title and the submit's),
with the source line ending "#28 (deleted)" - since the server's "no gallery
image with id 28", under a dialog still titled Refine #28 over its picture,
read as a setting gone wrong. A source binned elsewhere (2026-10-12) was
refused as "source image 28 is in the recycle bin; restore it to use it",
which the dialog showed as it came; it reads "#28 is in the recycle bin;
restore it to refine it." now, bin.js's sentence, the line ending "#28 (in
the recycle bin)".

**A source deleted while its pass runs** (2026-10-05). A cell reads its
source as it begins, so a delete during the cell does not stop it: the pass
lands, made from an image that has gone. `save_image` returned its record
without looking the source up - `refine_missing` is no column, and only
`list_images` and `get_image` asked (`_missing_sources`) - and the page's
`forgetImages` marked only the records it already held, so on the card the
late pass read "refine of #N @ 0.3" with no "(deleted)", and its Reuse
offered the Refine dialog on the source until a reload, beside a pass that
had landed before the delete and said the source had gone. `save_image` now
asks `_missing_sources` in the transaction it inserts in, under the write
lock a delete takes; `jobs.forget_images` marks a job's replayed records
whose source a delete took, as the gallery's are; and the page keeps every
id it has seen deleted (`deletedIds`, from `forgetImages`) and marks an
arriving pass made from one (`markGoneSource`, in the stream's `show`), since
a record saved just before the delete committed reaches the page after it.
A source moved to the recycle bin is missing the same way, with
`refine_binned` beside it (2026-10-11): the page says "(in the recycle
bin)" and offers a Restore, which clears both flags in the gallery and in a
job's replay (`jobs.restore_images`).

The sweep that delete stops cannot resume. On the card, the source deleted
during cell 2 failed cells 3-5 within milliseconds (`ValueError: no gallery
image with id 1`) and the failure rule ended the job; its finish line offered
"Resume the remaining 8 cells", which the server refused at submit as "no
gallery image with id 1", said under Generate as that and nothing more, and
the button stayed live, refused the same at every press. Retry and Resume now
say "#N, this sweep's source, was deleted: the run cannot resume." (Retry:
"its skipped cells cannot run again") and hold, `aria-disabled` with the
sentence as the title and a press saying it again: before sending where the
page saw the delete (`deletedIds`), else on the server's refusal of the
source by id (`startJob`'s `onRefused`).

**A guess says it is one** (2026-10-05). `refine_supported` is the profile's
guess before a load and the loaded class's answer after it, and the status
says which (`refine_settled`). At the time Anima Turbo and NewBie resolved to
`None` through `refine.sibling` before and after loading. The three measured
Anima variants now have bounded app-owned extensions. [Anima Refine plan](../maintainer/plans/plan-anima-refine.md)
The dialog that a refined record's Reuse opens on a checkpoint without a pass
says "a load answers for certain" only while the answer is a guess; a final
one reads as the card's refusal (`REFINE_NONE`). Anima with its model loaded
had still told the user a load would decide. Likewise `refine_strength_profiled`
says whether `refine_strength` is the profile's own or the general default an
unprofiled pipeline with a pass was given, so the page never calls the general
0.4 a checkpoint's.

**A strength is an index into the checkpoint's schedule, so where it starts
is the profile's.** The first version had one default, 0.4, inside the
0.35-0.5 WAI's author documents - and on the card that number was right for
WAI and wrong for FLUX.1 Krea dev, the default checkpoint: at 1.5x of a 1 MP
image the pass kept the composition and repainted the man's face, at 0.4 and
still at 0.2. The pipelines turn a strength into a *step index* and the
schedule's shift then decides the noise level at that index. SDXL's epsilon
schedule at 0.4 starts where the signal-to-noise ratio is that of a flow
sigma of about 0.50 (leading spacing, 28 steps). FLUX.1's shift is dynamic and grows with the size - mu
is 1.15 at 1 MP and 2.0 at the 2.4 MP a 1.5x pass renders - so its 28-step
schedule there spends nearly all its steps at high noise: strength 0.4
starts at sigma 0.85, 0.2 at 0.67, 0.15 at 0.62, 0.1 at 0.47 and 0.05 at
0.37. The 0.85 and 0.67 values are computed from the schedule; 0.62, 0.47 and
0.37 were read off `scheduler.sigmas` at `begin_index` in the logged sweep
and match the formula. The face held at 0.05 and 0.1 and began to change at 0.15.
So `refine_strength` is a profile key, where the Refine dialog's Strength
box starts on the checkpoint, filled in by the schema for a
request that names none (`backend/schemas/generate.py` `default_strength`), and what `applied()`
puts a strength back to when there is no source. Each value starts the pass
at about half noise for a 1.5x pass of a 1 MP image:

| Profile | Start | Basis |
| --- | --- | --- |
| Animagine, Kohaku, Illustrious, WAI (SDXL) | 0.4 | WAI's author's 0.35-0.5; measured on WAI |
| FLUX.1 Krea dev, FLUX.1 dev | 0.1 | measured on Krea dev: sigma 0.47, 3 of 28 steps |
| Z-Anime Base | 0.15 | static shift 6: sigma 0.51, 6 of 40 steps; measured |
| Z-Image, Z-Image Turbo | 0.25 | static shift 3: sigma 0.5; arithmetic only |
| FLUX.1 schnell | 0.5 | unshifted 4-step schedule: 2 steps from sigma 0.5; arithmetic only |
| Qwen-Image | 0.3 | its published dynamic shift (max 0.9 over 8192 tokens) puts 0.3 near 0.53; arithmetic only, and from the config as published - this machine has no copy to check it against |

The rows marked arithmetic have not been run here: they are the installed
scheduler's formula applied to each checkpoint's shift, not a measurement,
and `docs/verified.md` says which are which. Every value leaves at least one step
of its profile's own step count (`tests/backend/test_refine.py`), or the Refine
dialog on a 4-step checkpoint would open on a request the schema refuses. A
checkpoint the table does not know has no number of its own and runs at
`refine.DEFAULT_STRENGTH`. Two consequences are FLUX.1's alone, and the
dialog says both under Strength (the profile's `refine_large` hint) once a
pass is past the tight line, where they bite: 2x redraws more than 1.5x at
one strength (at 4 MP mu is 3.2, and even the schedule's last step starts
near sigma 0.5; measured 2026-10-04, 0.1 at 2x starts at 0.752 and repaints
the man), and a Mu set for the pass moves the index back - measured, Mu 1.15
at strength 0.2 starts at sigma 0.46 with 6 steps where the native
schedule's 0.1 starts at 0.47 with 3, and at 2x it starts at 0.463 and keeps
him. The strength axis exists to put the candidates on one sheet.

**The strength's help is the checkpoint's own numbers.** The Strength tip
is two sentences - what it is, where it starts on this checkpoint - and a
sweep example, all format strings over the profile: the example is
`model_defaults.strength_sweep`, half the profile's strength, it, and half as
much again on the 0.05 grid, less any value that leaves no step (0.05,0.1,0.15
on FLUX.1, 0.2,0.4,0.6 on SDXL). The fixed example it replaced, 0.3,0.4,0.5,
repaints the subject three times on FLUX.1, and so did the old 0.4
placeholder. The dialog's Compare 3 writes the same three values into
Strength - the page's `compareStrengths`, the same arithmetic in the same
order so the floats round alike, at the Steps box's count, half rounding up
on the quotient snapped to six places first - its placeholder is the start
and the sweep, and one visible line says how a sweep is written. The
rounding came from Z-Anime's 0.15, which puts both neighbours on a tie: in
floats 0.5 * 0.15 / 0.05 is 1.4999999999999998 and 1.5 * 0.15 / 0.05 is
4.499999999999999, which floored the sweep to 0.05,0.15,0.2 (-0.10/+0.05)
where 0.1,0.15,0.25 are the three `docs/verified.md` measured. Rounding the
hundredths instead does not fix it, and Python's `round()` is half to even
where `Math.round` is not, so the two copies would have disagreed at 0.25.
The button only fills the box; a sweep is never remembered. The review plan
had strength chips under the box ("0.05 lighter · 0.1 default · 0.2
stronger"); they were not built: Compare 3, the arrow keys and the placeholder
cover what they offered, and on FLUX.1 the planned "stronger" chip was a
strength measured to repaint the face (above, 0.15 already changed it). On a
source made at few steps - a 6-12x2 steps grid makes them - a sweep around
the profile's value can leave no strength a step: at 2 steps the list was
empty, the placeholder read "0.1 or " and Compare 3 wrote an empty Strength
over the user's. Where fewer than two values are left the button is held
(aria-disabled, its title naming the Steps that would give two,
`compareStepsNeeded`), a press says so and writes nothing, the placeholder
is the start alone and the sweep line names no values. Where exactly one
value is left out - 0.05 at 12 steps - the button reads Compare 2, and its
title names the two values and the one left out and why ("0.05 leaves no
step at 12 steps", `compareSweep`): it used to promise "either side" over a
sweep with one side. The label is written only when it changes, since the
dialog syncs on every status poll. ArrowUp
and ArrowDown step a single strength by 0.05 (0.01 with Shift) - one fixed
step, since the profile's half would move SDXL's 0.4 past WAI's documented
0.35-0.5 in one press - and a list or a range is left alone. A strength out
of (0, 1] is refused in words that say what a strength is (`_a_fraction`, a
custom error, since pydantic's own bound read "Input should be less than or
equal to 1" in the dialog), and a single strength of 0.9 or more says in the
preview that the pass keeps (almost) nothing of the source: description, not
a refusal.

**Compare scales is the grid's size axis, not a new list** (UI#34,
2026-10-30). Enlarging a keeper and trying several versions are both rated
Often (`docs/design/preferences.md` H2, H4), and the dialog swept only the
strength. Compare scales marks the dialog as comparing 1x, 1.5x and 2x and
sends GEN#19's `size_axis`, each pair the scale button's own size
(`refineScaled`, the copy of `refine.scaled`), so keys, pricing, the refine
guard and the sheet's Size axis are the server's and no run id changes. A
factor past the guard or the tight line is left out, not offered with a
warning (Matt's choice, 2026-10-29), as `openingRefineSize` never opens
past that line; the title names each one left out. It writes no box, so a
scale button or a typed size is the way back to one size, and a comparison
is never remembered as the scale. The scale row had no room for a fifth
button (each shows its size under the factor), and a line of its own would
have grown the dialog, so it is floated in the Size caption with block
margins that hold the caption to its own height. Whether 2x keeps the
composition on the card is a card stage (the plan's stage 3), not a page
claim.

**Where a pass starts, read off the schedule** (2026-10-05). The preview
says how much noise a pass of one strength starts at ("· starts at 47%
noise", `GridPreview.start_sigma`), since on FLUX.1 one strength means
different things at different sizes: 0.1 starts at sigma 0.47 at 1.5x of 1 MP
and at 0.75 at 2x. It is read off the scheduler by the backend
(`backend.start_sigma`), never computed by a formula in the page.
`schedule.start_sigma` builds a copy of the loaded scheduler from its config,
with the loaded one's static shift, and hands it exactly what the
image-to-image class's call would hand it:

- the module's own `calculate_shift` over the sequence length that call
  measures, with the scheduler config's base and max shift (`SHIFT_CALL`);
- the call's default schedule;
- a requested mu, through `schedule.requested_shift` and `forced_mu`, which
  decide for `generate()` too which of the two ways a pipeline takes it.

That goes through the module's own `retrieve_timesteps`, and the sigma at
`refine.start_index` (times the scheduler's order) is the answer. The
statements the reading copies - each flow image-to-image class's
sequence-length and default-schedule lines in `START_RECIPES`, for
`FluxImg2ImgPipeline`, `QwenImageImg2ImgPipeline` and
`ZImageImg2ImgPipeline`, and `SHIFT_CALL` - are held to the installed
diffusers source the way the analyser's templates are, every flow refine
profile must have a recipe, and `tests/backend/test_refine_schedules.py` reproduces
`docs/verified.md`'s FLUX.1 sigmas on a real `FlowMatchEulerDiscreteScheduler`
with and without Mu. The loaded scheduler is never touched, since a job may be
running on it, and nothing is built over the loaded components outside a job:
the VAE scale is the text-to-image pipeline's, held equal to the sibling's.
There is no reading before a load, on SDXL (whose sigma is no noise
fraction), for a class the table does not know, an unprofiled start index, a
sweep, or a reading that raises - it is advice, and a preview it broke would
refuse the pass. The page asks for the preview again when the model becomes
ready or stops being so (status.js, beside the grid preview's re-ask), so a
load that lands with the dialog open adds the reading without a change to the
boxes, and an unload takes it away. The fake backend reads none.

This reverses the 2026-10-04 decision, which left it out: for FLUX.1 without a
Mu the shift comes from `calculate_shift` inside the pipeline's `__call__`,
and reading it meant re-deriving that outside the pipeline, which
`schedule.forced_mu` exists to avoid, or running the pipeline on the gate. The
objection was to a second formula that could drift from the pipeline's.
Calling the module's own functions over statements held to its source is no
second formula, and a test fails the day diffusers moves one. The measured
tight line and FLUX.1's `refine_large` note stay: they say what was measured,
the reading what this pass will do.

**A pinned opt-in upscaler, 2026-10-18.** Ordinary Refine on WAI v17 and
RouWei offers R-ESRGAN 4x+ Anime6B beside the default Lanczos resize. The
GAN produces 4x pixels before the existing Lanczos fit/crop to the requested
target. It is unavailable for masks and outpaints. WAI names this model;
RouWei names only a GAN upscaler, so this is one implementation of that
kind of preparation, not a claim that its author used Anime6B. Refine still
runs the part of Steps that Strength leaves, rather than the author's
separate hires step count. Qualified on the card 2026-10-21
(`docs/verified.md`, Refine pass, "R-ESRGAN 4x+ Anime6B"): about a second
of GAN, no added peak, deterministic, slightly crisper line work at 0.35,
and its faint tile borders do not survive the refine.

The official v0.2.2.4 asset is 17,938,799 bytes, SHA256
`f872d837d3c90ed2e05227bed711af5671a6fd1c9f7d7e91c911a61f155e99da`,
verified from one bounded author download. The torch-only RRDBNet
architecture follows BasicSR's pinned source; its attribution and licence
are retained with the implementation. A fresh dialog starts at Lanczos,
so a previous selection never opts another source into a first-use
download. Reuse carries a recorded choice where the checkpoint offers it.

GAN sources are capped at 4,194,304 pixels and 4,096 px per side, checked
from the source header before decode, download or allocation. Tiled
inference uses 256-pixel tiles with a 10-pixel context; stitching the full
4x RGB picture therefore has at most 64 Mi pixels (192 MiB of raw RGB,
beside PIL and inference overhead). A small target does not make an
unbounded imported source safe. This limit applies only to the GAN path.

First use stores the verified weights under
`HF_HOME/auradream/upscalers/<SHA256>/`. A download has a strict size
cap and an owned partial file; it is published atomically after verification.
An existing cache file with the wrong size or hash refuses with a repair
reason. Loading uses `weights_only=True` and strict state restoration; no
new Python dependency is required. The net runs in FP32 under `no_grad`,
polls cancellation between tiles, and leaves the device before VAE encoding.
Construction preserves the process RNG state. These pixel-deciding choices
are frozen under the upscaler identifier. GAN timing estimates stay unknown
instead of borrowing ordinary Refine durations.

The choice is part of the request, applied settings, migrated row, PNG
chunk, A1111 Hires upscaler and resume/run identity. Absent choices keep
old identifiers. Re-render, Swap tags, More seeds and Finish retain it;
Mass refine creates a new ordinary pass with Lanczos. PNG settings loaded
into the direct-render composer omit it and explain why. Bundles and
reindex preserve valid provenance and refuse malformed choices; unsupported
checkpoints and masks/outpaints refuse an explicit GAN request.

**CPU tensor evidence, 2026-10-18.** The verified author asset strictly
loaded all 192 `params_ema` tensors into 4,467,779 parameters. A 20x16
synthetic RGB source became 80x64 on CPU with two threads: direct FP32
forward was bit-exact against the retained pinned BasicSR source, and
one padded tile matched the official preprocessing math exactly at
8-bit RGB. RNG state was unchanged; this tiny check took 0.872 seconds.
The output RGB SHA256 was
`7e24983a9c32c50af694a131388937734d5b3517e0781fd537b72d22f9e69048`.
Evidence: temporary `local-diffusion-anime6b-73f0156fd4ad4d0399c6116e73b5456d/`
contains the author metadata, pin, verification script, JSON and tiny PNG.
This is a small CPU equivalence check, not card quality, timing or memory
qualification, nor a full-size tiled seam assessment.

Final combined verification: 3,370 CPU tests passed, 6 environment/platform
checks skipped (73 existing deprecation warnings); WAI 42/42, RouWei 31/31,
SDXL Refine 69/69 and Sheet 205/205 browser expectations passed. The fake
runs used fresh galleries and waited for the exact ready model; an initial
WAI startup-race run is retained as invalid fixture evidence. All owned
fakes and verified leftover browser trees stopped. Card qualification
followed 2026-10-21 (`GEN#5`, `docs/verified.md`, Refine pass).

**A dialog, not a mode of the panel.** The pass first shipped as a field
under Size: the card's Refine button rewrote the panel - prompt, seed,
steps, size - and from then on Generate, Batch, Repeat, the grid and even a
prompt comparison all ran passes until the source chip was removed. That
was confusing in use, and it needed guards of its own: a remembered source
retained across reloads, Generate and Run grid blocked while a retained
source could not run, a comparison clearing a remembered strength axis, a
seed the panel shared between direct renders and passes. Since 2026-10-04
the pass is a modal dialog (`web/scripts/refine.js`), opened by a card's ⤢, the
lightbox's Refine and Reuse on a refined record - and, since the results
viewer gave the image just made the card's tools (U28, U45), by a viewer
result's ⤢ and its column's Refine…, which share the card's handler
(`refineResult`) - and `collect()` never sends a source. The dialog starts from the record itself - its prompt, negative
prompt, steps, CFG, Mu, True CFG, adapter and seed; this checkpoint's
profile instead where the record is another checkpoint's, with the fold
that holds them open to say so. A pass's strength is that checkpoint's
schedule index, so on another checkpoint Strength starts at this one's own -
the profile's, or the general starting strength where the profile names none
or the pipeline is unprofiled (`refine_strength_profiled`) - and
`#refine-reused` says so ("its strength 0.4 was waiIllustriousSDXL_v170's;
Strength starts at FLUX.1 Krea [dev]'s 0.1"; on Anima "... Strength starts at
0.4, the general starting strength"), where it named the old strength beside a
box holding another, and the fold's note counts strength among what is this
checkpoint's. That note names only the knobs this checkpoint has, mu only
where Mu is supported, as Reuse's note does ("steps, CFG and strength are
Anima Turbo v1.1's"): it had named mu on checkpoints whose Mu box is
greyed. The dialog has its own size (scale buttons and
the two boxes), Strength, Versions and Seed. Versions is `num_images`, on
consecutive seeds from the Seed box: a pass is one pipeline call per image,
so they cost time, not VRAM. A Strength box holding a list or a range is
the grid's strength axis instead, with Versions as its seed count, and the
job opens as a sheet when done. The dialog closes once the server has taken
the pass (`startJob`'s `onAccepted`, U83), not on the press: closed first, a
refusal at submit - a source deleted from another tab - landed in the
panel's line and took the dialog's edits with it; it now stays in
`#refine-error` with them. While the POST is out the dialog holds, Refine
reading "Sending…" (the lightbox's section has why). Each change asks `/api/grid/preview` with
the grid-shaped request - the same validation the submit runs - so a size
past the guard or a strength that leaves no step is refused in the dialog,
in the server's words, and Refine is aria-disabled with the reason as its
title. A ⤢ press on a checkpoint with no pass says so and opens nothing
(a card's or a viewer result's ⤢ is aria-disabled there, as the lightbox's
Refine is, and says why over its tile and under the gallery's head);
Reuse on a refined record opens the dialog anyway, with Refine dead and the
reason shown, until a status says the loaded pipeline has one. The dialog
remembers per browser (`auradream.refine.v1`) the scale and versions
last run and, per checkpoint, a single strength the user ran over the
profile's - never a sweep, or the next open would start one; Reset forgets
it with the panel. Ctrl+Enter inside the dialog runs the pass, not
Generate, and its button shows the shortcut (a pseudo-element: `setBusy`
rewrites the label).

**Opened on the picture, at the controls it is opened for.** From 1600 px
the dialog is two panes: the source's own PNG as large as the window allows
on the left - a strength and a scale are judgements about this picture, and
the 72 px cover-cropped thumbnail showed the middle 56% of a 16:9 source -
with the kept region of a reshaped size framed on it and the rest dimmed,
and the controls on the right at the width they have in one column. Under
1600 px it is the one column, the thumbnail showing the whole picture. The
two wrappers are `display: contents` there, so the tab order is the tree's
at every width; the figure spans the grid's rows with the last row the
flexible one, so a tall picture lengthens that row and never spreads the
controls. It is anchored at a fixed top and grows downward: centred, every
change of height - the fold, a sweep's second preview line, a refusal -
moved the controls, the fold's own summary 136 px from under the pointer.
The top margin comes out of `max-height`, so it still scrolls on a short
screen. Focus lands on Strength with its value selected, so a typed number
replaces it, where it used to land on Refine, the last control, and the
first Tab left the dialog; a plain Enter in a one-line box runs the pass,
as a form's submit would, so "open, Enter" still runs what it opened with.
Refine - the button, Enter or Ctrl+Enter - first waits for the preview of
what the boxes hold (`refinePreviewed`, the request the last preview
answered, against the one they make now): the preview is what refuses a
strength past 1 or one that leaves no step, and it is debounced, so
"1.5, Enter" ran ahead of it, closed the dialog, put the server's refusal
in the panel and lost the typed settings with it. A press on a refused
Refine says why once: the preview's own refusal moves to the error line,
in the preview's place and at its size, with Strength focused and marked
`aria-invalid`; a size past the guard keeps its size line and focuses W -
two copies of one sentence read as two problems, and a line of another
height moved Refine from under the pointer. The dialog's column never
shrinks its items (`flex-shrink: 0`): too tall for the window, it squeezed
each to its min-height, a hint's 15 px, and a two-line preview ran over the
line under it.

**Touch dialogs use the visible viewport, 2026-11-07 (P44).** Native Safari
Simulator checks found Refine's Cancel and Refine behind the software
keyboard on iPhone portrait and both iPad orientations. The phone's old
`innerHeight - visualViewport.height - visualViewport.offsetTop` estimate
became 42 px in one failing state and was discarded by its 80 px threshold;
the tablet had no correction at all. Safari can resize and pan together,
so a guessed keyboard height is not the sheet's available space.

`syncSheetViewport` (`phone-sheets.js`) now publishes the visible viewport's
top and height on touch. Phone form sheets take those dimensions directly,
with their existing sticky heads and action rows inside them; the short
delete question ends at the visible foot. Tablet Refine, Inpaint, Outpaint and Edit by instruction keep their widths
and top gaps, but their height caps use the visible viewport and their action
rows stay sticky. Page pinch zoom
clears the properties so the forms keep their normal geometry while the
user magnifies the page; a mouse or a missing viewport API uses the CSS
fallbacks. The phone's opening-focus guard still puts focus on the head's
close button, while the tablet keeps each dialog's opening focus.

**Enough space to edit on a phone held sideways.** A software keyboard
can leave only 94 px, and a later pan can leave just 48 px. Fitting the
sheet to that height alone is not enough: the usual sticky head and
padded footer together cover more than the
available space. Below 200 px of visible height at scale 1, the phone
marks `data-short-sheet`. Each image-pass dialog's head becomes ordinary scrolling content,
its footer loses vertical and bottom-safe-area padding and its two buttons
are 44 px tall. Narrower phones keep this compact footer, with 48 px of
bottom scroll padding.

On a wide phone (coarse pointer, width at least 700 px and height at most
500 px), each image-pass dialog reserves a right-hand space for its two actions.
Its centred-column gutters reset to the safe-area minimum of 16 px, with
204 px plus `--sp-4` added at the right. Cancel and Refine form a fixed
204x44 px row there, vertically centred in the visible viewport, with the
old footer margins, padding and border removed. Scroll padding is 2 px.
A 44 px input and the actions then share the 48 px visible height beside
each other. This layout stays inside the wide-phone query.

Growing the viewport, page pinch zoom or leaving the phone clears the
compact state. The tablet keeps the height cap described above, without
this phone-only layout.

**Keep the field clear of sticky rows at every touch size.** Safari's
focus pan does not account for the sheet's sticky head and footer. The
actions can be above the keyboard while Strength is still covered by the
footer, and a late preview or restored-draft line can move the field
after the keyboard settles. At scale 1, viewport changes, focus changes
and image-pass content updates queue one animation frame to check the focused
keyboard field against the open dialog's band between its sticky head,
if any, and its actions where they overlap horizontally; beside the side
actions the band extends to the dialog's bottom. Only a clipped field
causes a scroll, by the nearest amount needed with up to 4 px clearance.
This changes only that dialog's
`scrollTop`; it moves neither the page nor another dialog and skips
page pinch zoom. An already clear field keeps its place. A text area taller
than the available band is left to Safari's caret pan: trying to reveal
the whole box would alternate between its top and bottom on later updates.
This guard also applies to those four dialogs on the tablet; the compact layout remains
phone-only.

The phone-dialogs smoke supplies height 391 and top 131, checks the sheet
and footer, focuses Strength and checks that the sticky rows do not cover
its vertical edges, including after a late 28 px line appears above it.
It checks the pinch-zoom reset and restores the real viewport.
It also supplies heights 94 and 48 with top 69 in landscape, checks
Strength and Seed clear of the compact side actions with hit tests near
their vertical edges, and checks that Seed ends before the side actions
at 48 px. It then restores portrait and checks that the compact marker
and head reset.
This is a mechanism check. Native control rectangles, software-keyboard
rectangles and screenshots remain the Simulator acceptance evidence in
the [phone review](../maintainer/reviews/review-2026-11-05-phone.md#7-refine-keyboard-correction-2026-11-07);
the other image-pass dialogs' scoped native checks are recorded in the
[follow-up](../maintainer/reviews/review-2026-11-05-phone.md#10-edit-dialog-keyboard-acceptance-2026-11-07).
Physical-device acceptance remains separate. The supplied-viewport checks cover all four
image-pass dialogs, including a 678 px Split View emulation.

**Other phone forms need space for the field too (2026-11-07).** More options
and the setup, snippet and saved-search editors kept 61 px sticky heads and
multi-action footers inside a 48 px visible viewport. Below 200 px these rows
now scroll normally; dismissing the keyboard restores their sticky layout.
Their separate field reveal translates the visible viewport into rendered
coordinates, accounts only for shown sticky/fixed overlays and changes only
the dialog's scroll. Count confirmations already have a bottom anchor, so
their reveal uses the rendered box directly. Their short cap uses the full
48 px without vertical padding, enough for the 44 px count field. Raw drafts,
holds, count validation and Cancel retain their existing behavior. Oversized
textareas keep native caret pan. The image-pass arithmetic and CSS are
unchanged; other tablet forms keep their own layout. The keyboard smoke
checks 88 field/late-content states, including the real count dialog with
Cancel only. These additional phone-form cases are supplied-viewport checks,
not native keyboard acceptance.

**What is around the source.** Opened from Reuse on a pass, the title and a
line of their own name the pass being run again ("Refine #4 as #5 was
made", "Reusing #5: 1344×1728 at strength 0.2, seed 9"), since the dialog
opens on the source. Images are named "#N" as the gallery's ids. The passes
already made from the source are a row of thumbnails, newest first ("Passes
of #4 (3)", the gallery's own `refine:` search on every checkpoint); one
opens in the lightbox with the source ahead of it, so ← and → step between
the pass and what it was made from at the same crop, already compared with
its source (`toggleCompare` after the open): judging the pass against the
source is what the row is opened for, and it had taken an S or another press
(2026-10-05). A close that did not run - Escape,
Cancel, the cross, a pass opened from that row - keeps what was typed for
the next open of the same image on the same checkpoint, in this page's
memory only, and the reopened dialog says so with a Start over; Reuse, any
other image, Reset or a run forgets it. It is never written to
`auradream.refine.v1`, where a sweep would start on another image.

**The pass's own prompt is checked too.** The panel's Check reads the
panel's prompt (`collect()`), which a pass never sends, so the dialog asks
`/api/prompt/analyze` with its own request - the same cold, off-the-gate
route, the strength left to the server - on open and a moment after the
prompt, the negative or what switches it changes, under an epoch of its own.
A line above the preview, outside the fold, says where each encoder stops
reading ("CLIP-L/CLIP-G read 75 of 132 tokens (22 of 42 tags); the rest,
from "outstretched arm", is never read") with Show selecting the rest, and
each rule finding that rewrites its field whole has an Apply that writes
the dialog's box through `replaceBoxText`, never the panel's: on SDXL a tag
added at the end of a long prompt is past the 77-token cut and does nothing,
which a hires-style pass is exactly where people add them. A pooled-only cut
(FLUX.1's CLIP-L) and an encoder's advice are not shown. It never holds
Refine, says it is checking only while a first use fetches the tokenizers,
and is silent when it fails. Show and Apply go dead while the boxes hold
other text than it read or the negative's activation has moved, and one on
the negative prompt is dead, saying why, while the dialog's negative box is
greyed - written there, nothing would run - as the panel's is. The lines
are rebuilt on every reply, a moment after every pause in typing, so they
are no live region: a screen reader re-read all of them each time, mostly
unchanged. A visually hidden line beside them carries their text and is
written only when it changes. On a tag checkpoint the Prompt box grows with
what it holds, and a line under it names the comma items the tag index does
not know, each once, from `/api/tags/validate` - advisory, and silent when
the lookup is unavailable, as the chips are. The source's prompt above is captioned:
the box may hold another by now.

**The pass's prompt box suggests tags, and can take the panel's prompt**
(2026-10-05; the review's U66(d) and its set-aside G4.3). On a tag
checkpoint the box suggests tags for the comma item at the caret from the
chip editor's list (`scheduleEditorSuggestions`, `renderEditorSuggestions`
with `query` the item at the caret, `pick` `applyRefineSuggestion`, `place`
`placeRefineSuggestions`), `#refine-tag-suggestions` under the box, or over it
where the dialog shows no room below for the list as drawn. The panel's rules
hold: the first item is selected only from three typed characters it starts
with; Enter or Tab takes it as an insert, one Ctrl+Z from what was typed; an
Escape the list takes closes only the list - its keydown is prevented, which
keeps the modal dialog's cancel from firing - and the next closes the dialog.
A list already up stays while the next key asks, nothing in it selected until
the answer (`deselectEditorSuggestions`), so Enter cannot take a match for
what was typed before; emptied on every key, it blinked shut as the panel's
never did. A click, or a caret key that stays in the item the list answers,
asks nothing. None of the panel's list, chips or typing state is used; the
chip editor and the dialog share the editor list's timer and epoch, which is
safe only because the dialog is modal.

From panel, at the end of the Prompt caption in the fold, is the way from the
panel's Check, critic and comparison to a pass: a rewrite or a comparison's
winner is put to use in the panel, and a pass opens on its source's prompt.
It writes the panel's prompt and negative into the pass's boxes as typing
would (`writeRefineBox`, through `replaceBoxText`; the negative first, so the
prompt's Ctrl+Z is on top) and never writes the panel. It leaves a greyed
negative alone: a first version woke the box for the write and greyed it
again, and Chromium kept no undo step for an edit to a box greyed straight
after it, so the source's negative was lost for good. While the dialog's
negative is greyed the press copies the prompt alone and says to set True CFG
(or CFG) above the threshold and press again, and the title says so
beforehand (`refineFromPanelPlan`). It is held, aria-disabled with the reason
(`syncRefineFromPanel`), while there is nothing it would write: the boxes hold
the panel's texts already, only a greyed negative differs, or the panel's
prompt is empty. What a press did not do is said on a line of the caption's
own under the button (`#refine-from-note`, `sayRefineFromPanel`), scrolled
into the dialog's view and cleared by the next change, an open and a close:
the dialog's error line, at its foot, is out of the window with the fold open
at 1400x900, and a held press there seemed to do nothing. The Prompt field is
a div with a label for the box, as the panel's negative field is, since a
button inside a label becomes the label's control. Every whole-box write into
the dialog's two boxes - Apply, From panel - goes through `writeRefineBox`,
which leaves a greyed box alone and no suggestion list over the new text.

The Strength, Versions, Seed and dice row sizes Strength to its caption's one
line (`min-width: min-content`). `max-content` had taken the text box's own
20-character width too, which ran the row 15 px past the dialog at 1400x900
and at 125%; smoke-refine and smoke-wide hold the dialog to no sideways
scroll.

**A pass has a size guard of its own.** `max_side` and `max_pixels` are the
largest preset because a direct render past a checkpoint's range composes
badly; a pass takes its composition from the source, so that reason does
not hold for it, and a 4 MP image could not be refined to anything larger.
`refine_max_side` and `refine_max_pixels` are any 2 MP preset at 2x (4448,
and 1776x1184 x 4 = 8,411,136 pixels), read off `sizes.py` like the others;
the page derives the same two numbers from its copy of the table, held to
the server's by `tests/backend/test_profiles.py`. The schema's `width`/`height`
bound is the larger, and `_direct_renders_stay_in_the_presets` holds a
request without a source to the presets' side; `check_budget` holds a pass
to its own pixels and skips the batch budget, which bounds images resident
in one call. It is a typo guard, not a VRAM model, as the preset one is:
measured on 2026-10-04 (`docs/verified.md`), WAI ran 8.6 MP at 5.5 GiB with the
card two-thirds used, Z-Anime filled the card at 4.2 MP and took 715 s at
8.4 MP while spilling into system memory, and FLUX.1 fills it at 2.4 MP.
What fits is quoted, not modelled: a profile's `refine_measured` is the
largest pass `docs/verified.md`'s "Past 4 MP" table ran without spilling - the
row's checkpoint, its quantization and the size: 1536x1536 on FLUX.1 Krea
dev and on Z-Anime, 2560x3360 on WAI, past the guard, so no size the dialog
offers is tight there, all at fp8 - and `tests/backend/test_profiles.py` holds each
to its row. The page gets its pixels as `defaults.refine_tight_pixels` and
its words as `hints.refine_tight`, so past it the size line says "may run
tight on 16GB VRAM, past the 1536×1536 (2.36 MP) measured on FLUX.1 Krea
dev at fp8". The run is named because a profile is shared: FLUX.1 dev and
the lite repos are the flux profile in every number and were never
measured - the same transformer at fp8 on the one, 4-bit under Nunchaku on
the others - and "measured on this checkpoint" said otherwise; so did one
decimal, "past the 2.4 MP measured" on a request it called 2.4 MP. Every
checkpoint whose profile has no row is None and keeps the panel's generic
line past 1600x1600. Animagine, Kohaku and Illustrious run WAI's pipeline,
and until 2026-10-05 were not measured and did not borrow its number; that
day each was measured on its own, one size per run, and each runs the
guard's own top size, 2896x2896, at about 10.3 GB of the card, so that is
their row. The same day gave schnell 1536x1536 (within a gigabyte of the
top, as Krea dev's same transformer), Z-Image Turbo 2048x2048 (12.5 GB with
no CFG; 8.4 MP not run, its growth putting it past the card), the
undistilled Z-Image 1536x1536 (as Z-Anime) and Qwen-Image 1280x1280. Qwen-
Image fits this card only as Nunchaku's NVFP4 re-upload, so `Measured`
took its first non-fp8 quantization there, and the words say "at NVFP4":
the generic 1600x1600 line would have opened its dialog past the 1.6 MP
that ran within 1.4 GB of the top. After that day every catalogued profile
with a pass has a row, and the generic line is an unprofiled pipeline's
alone. The time estimate, from passes already made at that size, is still
the honest per-checkpoint answer.

## Inpainting

**An inpaint is a refine pass with a mask.** F6 of the 2026-10-12 review;
the design is `docs/maintainer/plans/plan-inpainting.md`, which also holds what the installed
classes do with a mask and what the authors say about it (nothing, for any
catalogue checkpoint's base weights). diffusers ships an inpaint class beside
the text-to-image one under the same naming `refine.sibling` already relied
on (`StableDiffusionXLInpaintPipeline`, `ZImageInpaintPipeline`), over the
same components, with `image`, `mask_image` and `strength`. So the source
stays `refine`, the strength `strength`, and every piece of the pass is
reused: the source as a gallery id, `refine.build` instead of `from_pipe`,
one call per image (the classes sample the source's encoding per generator,
as the image-to-image ones do), the schedule index a strength names, the
source deleted or binned mid-pass, `refine_missing`, the merge's id remap,
Against source in the lightbox. `sibling(pipe, kind)` takes `"Inpaint"`
beside `"Img2Img"` under the same exact-export rule, with `mask_image` added
to `REQUIRED`. What is new is the mask, the composite and a capability that
is decided, not only found.

**It runs at the source's size.** The mask is painted on the source's
pixels; a pass at another size would have to resize or crop the mask with
it, and the scale buttons are Refine's. `refine.inpaint_source` loads the
source unresized and refuses another size, and the submit check holds mask,
source and request to one size. Re-render of an inpaint at another size is
therefore refused for the whole selection, naming each inpaint and its
source and the way out (unpick them, or `inpaint:no` in the search) -
`submission.resized_inpaint_detail`, ahead of the per-combination check that
could only name a source the user never picked. Denoising only the masked
area keeps the request's size the source's too (below).

**The class is handed the mask widened to its latent cells.** Both enabled
classes binarise their mask at 0.5 and then shrink it to the latent grid by
nearest sampling - the top-left pixel of each 8x8 cell - so the painted mask
handed over as it was repainted only the cells whose corner was past 128: a
stroke narrower than a cell could repaint nothing, up to seven pixels along
a mask's top and left edges were never repainted, and a feather was
repainted on its brighter half only, leaving a half-strength step where the
composite promised a smooth edge. The composite blends by the painted grey
levels, so what the class repaints has to cover every pixel the composite
gives any weight to: `refine.pipeline_mask` thresholds at > 0 and widens to
whole cells (a max-pool onto the latent grid and back), and the backend
hands that to the class and the painted mask to `refine.composite`. The
repainted cells reach past the painted pixels by up to a cell; the composite
puts the source back there. With > 0 the threshold, a mask with any level
repaints, so the existing "all black" refusal is the right one; the page
sends levels under 8 as black (an eraser's antialiased fringe) and calls a
mask with no level from 128 up "nothing masked". The page's feather blurs a
copy padded with the layer's own border pixels, since a canvas blur counts
the outside as transparent and faded a mask reaching the picture's edge.

**A mask file from outside is read as painted.** `refine.canonical_mask` is
the one reading of a picture as a mask, for `--mask` and the upload route:
Pillow's `convert("L")` clips a 16-bit level instead of scaling it and drops
alpha, so a 16-bit export's near-black "keep" became a blended grey and white
strokes on a transparent white layer an all-white mask. 16-bit levels are
scaled, a picture with transparency is laid on black first, and any mode
that is no picture of levels (`F`, `CMYK`) is refused by name.

**A mask is a stored picture named by its hash, never a path, and never a
gallery image.** It is the first input that is a file outside the `images`
table, so it gets the reference rule's treatment: the request carries
`^[0-9a-f]{64}$`, and `storage.mask_path` resolves it through the `masks`
table, so no request text is ever joined onto a directory. The hash is the
SHA-256 of the size and the `L` levels together (`storage.mask_hash`), not of
the levels alone: an all-white portrait mask and an all-white landscape one
are the same bytes, and would have shared a name with two sizes. Content
addressing means a bundle merge or a reindex never renumbers a mask, the
same picture uploaded after every stroke is one file (`created: false`), and
two identical masks are one. The brush, eraser, feather and invert are baked
into the levels in the browser, so the hash is the whole of what was painted
and there is no blur or invert setting to record. A mask has no row in
`images`, no card, no star and no bin state, and is never a reference or a
source, which keeps U61 B's problem - an imported picture becoming a row
that is no render - out of this feature: `POST /api/masks` accepts any PNG,
but what it stores is only ever usable as a mask over the gallery image it
was sized to.

**The mask rides inside every result's PNG.** The user's answer to the
plan's second question. The `auradream` chunk names it (`mask`,
`mask_source`, `mask_blend`), and its own PNG is base64 in a second text
chunk, `auradream-mask`, so the result alone reproduces the image: a
PNG-only reindex recreates a lost mask file from it, and `--from-image`
reads it where the gallery has no copy. The embed is best effort - an image
whose mask cannot be read still saves, since the hash still says what ran -
and the bundle identity check ignores text chunks, as it already ignored
the settings chunk (tested). Load settings from PNG blanks every chunk but
the settings ones, so the embedded mask never meets its 1 MiB cap and never
carries: it carries no source either.

**The result is always composited over the source.** The classes re-impose
the kept region in latent space every step, but the decoded picture's kept
region is still the VAE's round trip of the source, not its pixels. After
each decode the backend pastes the result over the source with the mask as
alpha through the library's own `VaeImageProcessor.apply_overlay`
(`refine.composite`), so every unmasked pixel is the source's exactly and a
feathered edge blends - the one place a feather does anything, since every
class binarises the mask before the latents. That is what the user is
promised by "kept", so it is no option (the user's answer to question four);
the chunk records `"mask_blend": "overlay"` so a later change of rule can be
told apart, and the `content_hash` is the composite's. Whether the seam it
can leave is worse than the round trip's colour shift is the card's to say.

**SDXL and Z-Image were enabled first.** The library exported a class for
all five families. FLUX.1 initially waited for a memory measurement because
Krea dev already sat near the card's top at 1 MP and its class encodes the
source a second time. The current `model_defaults.INPAINT_DEFERRED` names
klein and Qwen-Image. Klein's class conditions on the source as a reference
on the sequence every step and takes one
`image_reference`, which needs its own refusal and its own schedule reading
(`compute_empirical_mu`). Qwen-Image here uses a Nunchaku transformer under
WSL, where the inpaint class remains unqualified. SDXL has the most
headroom and the plainest path (a 4-channel UNet, the per-step
blend, no sequence growth) and covers six checkpoints; Z-Image's class is
the same shape over a flow schedule. The user widened the plan's "SDXL
first" to both. The first release enabled `inpaint_supported` on those nine
checkpoints. `tests/backend/test_inpaint.py` fails if a profile enables a class that
is missing or deferred, or if a catalogue class is left off without being
in the list, so a deferral is always written down. Deferred profiles also
carry `inpaint_deferred`, which only changes the sentence: "not enabled
yet" rather than "no inpaint pipeline in the installed diffusers". Because a
load can only take an inpaint away (it needs the profile's True and the
class), every False is final before a load (`inpaint_settled`). The Nunchaku
Z-Image repos share the Z-Image profile and so answer True; an inpaint over
a Nunchaku transformer ran on the card 2026-10-25 (Z-Image Turbo and FLUX.1
Krea dev lite under WSL, `docs/verified.md` Inpaint, "Under Nunchaku"): it keeps
every unmasked pixel and costs less of the card than fp8, but like
everything under Nunchaku it does not reproduce bit for bit, not even
within one process.

**FLUX.1 enabled (2026-10-19, INP#3).** The card ran Krea dev's inpaint at
1 MP (`docs/verified.md`, Inpaint, "FLUX.1 Krea dev"): 0.16 GiB allocated over
the text-to-image render, no spill, so no crop is needed there; it
reproduces, cancels and previews through the blend. `FluxPipeline` left
`INPAINT_DEFERRED`, and the three FLUX.1 profiles (Krea dev, dev, schnell,
and the lite and Nunchaku repos resolving to them) carry
`inpaint_supported`, `inpaint_family: "FluxPipeline"` and their own start
(below). Enabling FLUX.1 enables its outpaint too, which runs through the
same class. A 16:9 canvas from a 1 MP source is 1.9 MP, near the upper range
of this family's measured Refine passes. See the [Outpaint results](../verified.md#outpaint)
and [native dev/schnell follow-up](../verified.md#flux-devschnell-refine-inpaint-and-outpaint).
The Nunchaku FLUX.1 repos answer True as the Nunchaku Z-Image ones do.
The class ran over Krea dev's lite transformer on 2026-10-25. The catch-all `flux`
profile also takes hand-entered ids that load as another FLUX.1 class
(Kontext loads as `FluxKontextPipeline`, beside which diffusers ships
`FluxKontextInpaintPipeline`); while `FluxPipeline` was deferred the class
name refused those, so the backend now also needs the loaded class to be
the profile's `inpaint_family`, and an unmeasured class is never run.

**The starting strength is the library's, said as the library's.** No
catalogue author gives one for inpainting, so there is no `inpaint_strength`
profile key. The Strength box starts at the inpaint class's own signature
default, read with `inspect` from the installed class at the load
(`refine.library_strength`, `defaults.inpaint_strength`), never copied into
the code; the tip says it is the installed diffusers' default, not the
checkpoint's. The card measured that default as the right start on WAI v17,
Animagine XL 4.0 and Z-Anime on 2026-10-17 (lower strengths kept the masked
part's colour; `docs/verified.md`, Inpaint), so it stays the number, and what the
note adds is where it was measured: those three profiles carry
`inpaint_strength_measured`, their own label, and `hints_for` words the note
(`hints.inpaint_strength`) as measured there, or as measured on the
checkpoints running the same inpaint class and not on this one - the SDXL
results say nothing of Z-Image's class, so Z-Image Turbo's note names only
Z-Anime. The server words it, since which checkpoints the card ran is a
fact the page has no copy of; the Outpaint dialog shows the same note. Before a load, when
that number is unknown, the box starts at the checkpoint's refine strength
and says so, and a load that answers replaces it where the box is untouched.
A request with a mask and no strength - the CLI's `--mask`, the API - starts
at the same library default, read off the profile's `inpaint_family` (the
text-to-image class it runs, held to the catalogue's by
`tests/backend/test_inpaint.py`) so no load is needed
(`backend/schemas/generate.py` `default_inpaint_strength`): it had run at the refine
strength, so the CLI and the dialog recorded different strengths for one
operation.

**Unless the profile measured its own start: FLUX.1's 0.95.** On Krea dev
the library's default, 0.6, kept the red scarf under the mask and added a
little blue at the collar; 0.8 did the same with more; 0.95 and 1.0 drew
the scarf asked for. FLUX.1 is the first family where the class's default
is not a start that does what someone asking for a change wants, so its
profiles carry `inpaint_start: 0.95` (Matt's choice, 2026-10-19, of the
measured 0.95-1.0) and
`model_defaults.inpaint_start` is asked first everywhere a start is decided:
`default_inpaint_strength` (the CLI's `--mask`, the API before a load),
`DiffusersBackend.inpaint_strength` (and so `describe()`), the status merge
(`defaults.inpaint_strength`, which on FLUX.1 is known before a load, so the
box opens at 0.95 with no stand-in) and the fake server. Only the default
moves: a request that names its strength runs, records and keys as it did,
and `applied()` is still the one normalisation. The status carries
`defaults.inpaint_start` too, so the page's note says it is the checkpoint's
start in place of the installed diffusers' default rather than the
library's number; `hints_for` words the rest - measured on the card on Krea
dev, where the library's 0.6 kept the old colour, or, on dev and schnell,
measured on Krea dev, which runs the same class, not on this checkpoint.
`tests/backend/test_profiles.py` holds the words to `docs/verified.md`'s subsection and
`tests/backend/test_inpaint.py` the 0.6 to the installed class.

**Its own dialog.** The user's answer to the plan's first question, against
the review's plan of a canvas in the Refine dialog. Refine's scale buttons,
W and H, Keep shape and the kept-region frame are all about resizing, which
an inpaint never does, and a mode would have greyed half the dialog. The
Inpaint dialog shares what is the same - the prompt check's lines
(`refine-prompt.js`), the strength box's rules (one value, or a list or
range that is a sheet), Versions, Seed, the server's preview and how a
refusal is said - and is a modal dialog, never a panel mode, as the pass is
("A dialog, not a mode of the panel"). The canvas's bitmap is the source's
pixel size, which at the guard's top is tens of megabytes of RGBA, so undo
replays strokes rather than keeping snapshots, with a cap past which the
oldest are drawn into a base for good. The tools' keys act only while the
canvas has focus, so typing in the prompt never paints and Ctrl+Z in a box
stays the box's; a plain wheel scrolls the dialog as anywhere else, and
Alt+wheel sizes the brush. The mask uploads a moment after each stroke, and
content addressing makes the repeats free. A close that ran nothing keeps
the strokes in page memory for the next open of that image, never in
storage: a mask is the image's, and large.

**The mask is part of the reproduction set wherever a source is.** The
plan's main risk was an image that becomes unreproducible without saying
so, so every place that carries a source also carries the mask. This includes
`images.mask` through `_migrate`, `grid.mask_key` as `CellKey`'s fifth optional
element, `completed_cells`, the job snapshot and bundles. Reindex reads masks
from files, the `--from` gallery or the embedded copy, and counts what it cannot
find. Re-render, More seeds and Swap tags run over the same mask. The CLI
accepts `--mask` and carries the mask with `--from-image`. Mass refine drops
the mask because it makes the result the new source. A mask found nowhere
keeps its hash on the row - it still
says what ran - and Re-render of it is refused naming the image, as Swap
tags and More seeds report it per image (`mask_missing`, "the mask of #N is
missing"). A bundle import looks for it in the result's own PNG before it
counts the row in `masks_missing`, as a reindex does: a mask lost in the
gallery it came from travels only that way. A whole-gallery export leaves
out a file in `masks/` that is no stored mask (another name, another mode,
other pixels than its name) and names it in the preview's
`masks_left_out`, where the verifying read-back would have refused the
whole archive after writing it. `--from-image` carries the source and mask
only where this gallery's row under the id has the pixel hash and size the
PNG's `refine_source` names: an inpaint composites the source back, so the
wrong source would be someone else's picture.

A mask alone leaves the manifest version unchanged. An older v1 reader skips
`masks/` and imports the images and their hashes, leaving it unable to replay
those masked results. [Gallery bundle rules](../rules.md#image-storage-and-gallery-bundles)

**The sweep has three conditions because a mask is in no row while it is
needed.** An uploaded mask waits unused while a dialog is open, and a queued
cell's mask is in no row until the cell lands. So `gallery_delete.sweep_masks`
removes a mask only when no row names it, live or binned (a Restore must
find it), no live job's cell names it, and it is older than the settle window
(a re-upload restarts it) - and only where PNGs are already removed for
good: Empty recycle bin, the per-image delete, a permanent scoped delete and
`clear` (the user's answer to question six). The bin itself never touches a
mask. Every cell also checks its mask file as it begins and fails in words,
the backstop for anything the sweep's rules miss.

A live job's masks are held in the database, not only in the server's
memory: the CLI's `clear --bin` or `--where` cannot ask the server's queue,
and swept the mask of an inpaint queued behind an overnight grid.
`JobManager.submit_cells` writes a `mask_holds` row per mask before the job
is queued (`storage.hold_masks`, under `BEGIN IMMEDIATE` as the sweep's look
is, so either the hold is in first or the mask is named as just gone and the
submit is a 422), `_finish` removes them, and a server's start drops every
one, since no job survives a restart. The sweep reads the holds and the
server's own `masks_in_flight` inside its transaction. An open dialog keeps
its mask the other way: a Reuse and every twenty minutes while open it posts
`/api/masks/{hash}/keep`, which restarts the settle window as a re-upload
would, and a mask that has gone anyway (another tab's Empty bin) is sent
again from the strokes the page still holds. A settle sweep finishes a
mask's `.png.part` only where it decodes to the mask its name says: the
partial of a lost file being written again sits beside a committed row.

**Where an inpaint starts, and its live preview.** `START_RECIPES` holds
`ZImageInpaintPipeline`'s statements, the same as its image-to-image
sibling's, so the Inpaint and Outpaint dialogs say "starts at N% noise" on
Z-Image as Refine does (an outpaint at its padded canvas's size); SDXL's
schedule is no noise fraction and says none, as for Refine. FLUX.1's and
Qwen-Image's inpaint classes make the same statements as their
image-to-image ones and are in the table too: FLUX.1's is asked since its
family was enabled (2026-10-19), Qwen-Image's family is still deferred and
nothing asks; klein's computes its shift with
`compute_empirical_mu` and has no entry. The live preview was never
switched off for an inpaint: the step callback hands the inpaint class and
its latents to `_preview` as a refine's does, and Z-Image's class blends the
kept region back into the latents before the callback, which carries them
in the text-to-image layout - so Z-Image keeps its preview through the
blend (`tests/backend/test_inpaint.py` holds the order to the source). Whether that
preview looks right is the card's to say, and it has not been looked at.

**Why no `inpaint_measured`.** The plan gave a profile one only where it
differs from `refine_measured`. It does not on any measured profile: the
SDXL inpaint rows match their refine rows to a hundredth of a gigabyte (WAI
and Animagine ran the guard's 8.4 MP top), and Z-Anime's inpaint fills the
card at 1536x1536, its `refine_measured` size. The Inpaint dialog has no
tight line of its own either, so a copy of the same number would say
nothing.

**The mask in the facts list (2026-10-17).** The Mask row shows the mask
over the source's thumbnail, as the plan asked, not only the hash's first
16 digits, which said which mask without saying where it was. It is the
dialog's drawing at 80 px: a light tint where it repaints and a line just
inside its edge, so which side is repainted reads at a glance - an outline
alone left an outpaint's band ambiguous. The picture's border is no edge,
so an outpaint's line is only on the band's kept side. The PNG is
resized by the decoder (`createImageBitmap`'s `resizeQuality: 'high'`):
a plain `drawImage` samples a few mask pixels per thumbnail pixel and lost
a thin stroke. Any level above 0 counts, as the server repaints any cell
such a level touches. An outpaint's mask is its canvas, so the box has
the canvas's shape and the source's thumbnail sits in it by the padding.
With the source deleted, the record's own picture (same size as the mask)
goes under it instead of an empty box.

**Only the masked area: the app crops, never the class.** Built
2026-11-03 (plan phase 6, was `INP#9`), on FLUX.1, SDXL and Z-Image, for
inpaints and outpaints. SDXL cropped outpaint was measured 2026-11-11
([results](../verified.md#only-the-masked-area)): about 7x faster at 7.5 MP,
with visibly softer detail and visible joins in the tested scene.
Z-Anime's 4.2 MP crop also fits and reproduces, but leaves a visible
scene/perspective patch at strength 1.0. FLUX.1's sequential-offload crops
on 2.4-8.4 MP fixtures fit at 2.12-2.16 / 2.25-2.29 GiB, reproduce and
preserve unmasked pixels, but also leave visible scene/style patches.
FLUX.1 at FP8/model offload remains `CARD#13`. A tick
asks for just a box around the mask - its extent plus a padding, 32 px by
default - to be denoised at about 1 MP and pasted back, so a small region
gets the checkpoint's full detail and a large picture stays within the
card. The plan first named the classes' `padding_mask_crop`; it is never
passed. Z-Image's class lacks it; the class's `get_crop_region` would make
the recorded region the installed diffusers' to decide, and its coverage
provable only by replaying the class's mask resize and sampling; and its
`apply_overlay` with a feathered mask, followed by the app's composite,
would blend the feather twice. `backend/mask_crop.py` decides the region
instead, by a frozen rule (`bbox16`: the box on the 16 grid, its aspect
held within 12:5, the working size in the box's own aspect - never a
preset's, which `nearest_preset` would refuse off its aspects or stretch by
up to 2%), so the region is a pure function of the content-addressed mask
and the spec: the key needs only the spec, and a lost region is recovered
by recomputing it. Three details make every pixel the composite weights a
pixel the class repainted. The painted mask is binarised before it is
resized, since a level-1 feather averaged down rounds to 0. The resized
mask is thresholded at >0 again. It is then widened by
`max(block, ceil(3*max(1, W/rw, H/rh)))` working pixels, the Lanczos paste
back's reach in both directions - an earlier draft's `ceil(3*W/rw)` fell
short when the box is larger than the working size, so a test proves the
coverage rather than trusting the formula. The box and working size are
results, as the peak memory pair is: on the row (`mask_crop_box`) and in the
chunk, never in a key. The crop is refused where it gains nothing (the box
is the whole picture and no larger than the working size) and where a
recorded region no longer matches what its mask gives under its rule, since
a rerun would paint another region under the same key. A crop alone leaves
the manifest version unchanged. An older v1 reader can carry such rows as
ordinary inpaints of the same mask. A newer one recovers the crop from the
A1111 line where the mask proves its region. [Gallery bundle rules](../rules.md#image-storage-and-gallery-bundles)
A cropped cell is priced only from cropped rows of its tier.

**What this pass leaves.** klein, Qwen-Image and FLUX.1 Fill [dev]
(decided 2026-10-17 to wait on FLUX.1 inpainting on Krea dev being seen on
the card; it was, 2026-10-19, and at 0.95 did what was asked, so Fill
was deferred 2026-10-20 behind FLUX.1 outpaint on the card, which joined
cleanly 2026-10-21, closing it) are later or closed phases of the plan;
the masked-area crop is built (above); FLUX.1 was enabled 2026-10-19 (above);
outpainting is built (below). Memory, time, determinism and what a strength
keeps were measured 2026-10-17 on WAI, Animagine and Z-Anime (`docs/verified.md`,
Inpaint): an inpaint costs a refine pass of its size, and the library
default is the right starting strength there. The [October 20](../verified.md#the-other-sdxl-profiles-and-the-undistilled-z-image-2026-10-20)
and [October 24 follow-ups](../verified.md#z-image-turbo-an-sdxl-lora-the-seam-by-number-2026-10-24)
measured the other SDXL profiles, undistilled Z-Image and Z-Image Turbo.

## Outpainting

**An outpaint is an inpaint over a padded copy of its source.** The design
is `docs/maintainer/plans/plan-outpainting.md` (binding, with its review of 2026-10-13). The
user decided the controls (a pixel box per side on the 16-px grid, presets,
a frame showing where the original lands), the fill (the source's edge
pixels stretched and blurred, by the server), the mask (the new border plus
a feathered band into the original, built by the server; the user sets the
band, never paints), the checkpoints (the inpainting ones, gated on
`inpaint_supported`) and the composite (over the padded source, so every
kept original pixel is the source's).

**Why a dialog of its own, not an Extend mode of Inpaint's.** The Inpaint
dialog's stage is the source under a mask canvas and its tools are all
about painting; in a mode every one would be held, and the stage would
swap for a frame of another shape, moving every control under the pointer
as the tab changed. What is the same is shared by generalising inpaint.js
in place (the sampling boxes' rules, the check's lines, the library
strength, the gone-source words; the stateless parts since in
refine-rules.js) and wearing its box and panes in CSS.

**Why the page does no arithmetic.** The presets' numbers, their held
words ("already 16:9 - the 16:9 preset at 1 MP", "within 16 px"), an
off-grid source and the guard's limits all come from `GET
/api/images/{id}/outpaint-presets`, which the CLI's `--outpaint 16:9`
reads through the same `outpaint.presets`; a copy in the page would drift.
The page rounds what is typed to the grids (16 for a side, 8 for the band)
only so the frame and the preview show what will be sent, and the submit
check says the rest. The one limit it holds itself, the band's kept
rectangle, takes the server's number (`min_kept`) and words: the first
build held only at nothing kept while the server refused under 16 px, so
a one-sided band leaving 8 px read "kept exactly" with Outpaint live, and
the server's refusal said "on both sides" though the band came off one.
`outpaint.band_too_wide` now names the short axis and the padded sides.

**Why To shape… has an Apply.** The list applied its preset on `change`
and snapped back to its placeholder. On Windows a closed select's arrow
keys fire `change` on every press, so a keyboard user applied the first
aspect over their typed sides each time and never reached the second. The
list now only picks; Apply (or Enter in the list) applies, held until a
shape is picked, as the preset buttons are with their `held` words.

**Why a rerun refuses a spec that does not build its mask.** An outpaint
keys by its spec, never its mask hash, so a stamped and an unstamped cell
key alike. A row whose spec does not build the mask it was made under (a
bundle's `masks_missing` row, a reindexed chunk, another build's mask
code) would run again under another mask under the same key, and resume
and More seeds would take the new picture for the same reproduction set.
`--from-image` refused that from the first build; the server's reruns now
do too (`submission.mismatched_outpaints`). `--from-image` with a `--band`
of its own was refused by the same check in the first build - the new
band builds another mask, which is what was asked - so the record's hash is
held only when the band is the record's. For the same reason every way a
stored spec reaches a row holds it to `OutpaintSpec.wellformed()`, so a
row's spec always runs again as a request.

**Why nothing moves.** The frame is a fixed box whatever the canvas's
shape, and the side boxes sit round it at fixed places; the status line,
presets and band rows have fixed heights; the empty preview line keeps its
height and a refusal takes its place; and the dialog keeps its scrollbar
gutter, since a refusal line pushing it past its height brought a
scrollbar that moved every control 7 px sideways (seen in the first smoke).
The lightbox's Refine/Inpaint/Outpaint row's buttons have 4 px side padding
so "⬚ Outpaint…" fits a third of the 280 px column without cutting.

**What this pass leaves.** No card glyph: decided 2026-10-17 (the plan's
open question 1), since the image right-click menu - the Menu key or
Shift+F10 from the keyboard - reaches Outpaint… from a card. The first
build hid the lightbox's Outpaint… with Inpaint… under 901 px, leaving an
older gallery image no way to be outpainted there (Inpaint has the card's
✎; Outpaint had only the lightbox, a fresh result's ⬚ Outpaint… and Reuse
of an outpaint, before the right-click menu); now Inpaint… alone hides and
the pair sit at their own widths. "+25% all round" stays each axis about a
quarter larger, split evenly (1024x1024 to 1280x1280, the size the card
measured), decided the same day. The frame shows no preview of the
server's fill; that stays later (`INP#10`), also decided then.

**The band's 32 px and the strength, measured.** No author documents
outpainting, so the first build's 32 px band was this app's own and the
dialog said nothing measured it. On 2026-10-17 the card ran 0, 32, 64 and
128 px on WAI v17, Animagine XL 4.0 and Z-Anime, one source and prompt
each, judged by eye at the original's edge (`docs/verified.md`, Outpaint): 0
leaves a hard cut, 64 starts a faint double image and 128 a plain one, and
32 joined best of the four. `outpaint.BAND` stays 32, and the band note,
the CLI's `--band` help and `docs/usage.md` say what was measured and on
which checkpoints; not by number, not on Z-Image Turbo or the other SDXL
profiles, and no width between 0 and 64 but 32. The same runs measured the
library default as the strength to start an outpaint at, so the Outpaint
dialog's Strength note is the Inpaint dialog's (`hints.inpaint_strength`,
above), and what inpaint phase 3 built reaches every outpaint unchanged:
the "starts at N% noise" line on Z-Image at the canvas's size, and the live
preview through the blend. FLUX.1's outpaint (enabled with its inpaint,
2026-10-19) starts at the profile's 0.95 like its inpaint, carries the same
note, and says "starts at N% noise" too. FLUX.1 Krea dev's outpaint was
measured 2026-10-21 (`docs/verified.md`, Outpaint): it joined cleanly at the
default, and 32 stays the band. The [November 18 follow-up](../verified.md#flux-devschnell-refine-inpaint-and-outpaint)
measured the bounded native dev and schnell recipes.

**Only the masked area reaches the outpaint unchanged.** The crop
(Inpainting, above) boxes the server-built mask on the canvas - the new
border and the band - so a one-sided outpaint of a large picture denoises
a strip at about 1 MP rather than the whole canvas. Its tick sits at the
end of the band row, which already had room, since a row of its own would
have made the dialog scroll at 1400x900; its box is dotted, as the band's
edge is already dashed. The [November 18 masked-area follow-up](../verified.md#masked-area-crop-follow-up)
closed the bounded `CARD#13` comparison. The canvas guard stays at `refine_max_*`.

## Generate, then refine

**Built 2026-10-24 (`GEN#16`, `docs/maintainer/plans/plan-then-refine.md`).** The SDXL anime
authors' recipe is a render then a hires pass; Matt rates Refine, enlarging
with it, several strengths and Mass refine all Often. Then refine runs a
pass of every image right after its cell, in the same job.

- **A stage in the worker, not a planned cell.** A pass's source is the
  gallery id of an image not yet made, so a pass planned at expand time
  could be no `GenerateRequest`, no `CellKey`, no retained cell and no
  Resume key. Built from the saved record, the pass is Mass refine's own
  (`refine_batch.plan`), and every reader sees an ordinary refine row.
- **A run of its own.** A run has one size (`run_id` hashes it; the Runs
  list reads it off one row), so the passes join `then_refine.pass_run_id`
  of the base run and the spec, the same for every job that continues the
  base run. The pass run keeps no cells; its Finish names its base.
- **One unit.** Pause and the budget wait for a cell's passes, so a budget
  never leaves a finished image without its pass; a cancel stops inside
  one. A failed pass is no failed cell - the cell completed and Finish
  reads cells - but it counts, with its own streak: a base made between
  two failed passes says nothing about whether the pass size fits.
- **Visible while on, never remembered on.** It doubles every press, so the
  opener's words and both buttons say it, and the tick starts off on each
  load (Matt's answer); the numbers are the Refine dialog's.
- **No height.** The plan's fold below Generate added a summary row, and at
  1400x900 that pushed Run grid below the window (`smoke-grid`) and made
  the stage scroll (`smoke-stage`). The opener ends the Notify row instead,
  in the 84 px the row had free, at its height; the controls are a dialog.
- **Built differently from the plan:** passes' failures have their own
  streak (the plan's shared count never reached three when bases
  succeeded between them); the fold's tight-line warning is the guard's
  only (past what a pass renders), not the measured tight line.
- **Finish run adds a missing pass (`GEN#35`, 2026-10-30).** A base saved
  before a cancel or a failed pass is a finished cell, so Finish used to
  say "nothing in this run is missing" and the pass run's own Finish named
  its base: a dead end, with Mass refine over the run the only way back
  (and its passes under Mass refine's run). Finish now builds each live
  base's pass as the worker does (`then_refine.plan_passes`) and keeps
  those the gallery and the queue do not hold - Mass refine's own check,
  so a pass it made counts. They queue as `pass_sources`, units run before
  the first cell, each base re-read at its turn (gone since is a failed
  pass, in words); a run missing only passes is a job with no cells, read
  through its first pass. Two specs in one run (a Resume tick with other
  numbers) are refused in words: one Finish continues one pass run, and
  reconciling two is Mass refine's. A binned base is a discard, never
  refined. A pass the run made and Matt then permanently deleted (Empty
  bin, `DELETE /api/images/{id}`) is missing again, as a deleted cell is:
  each job retains `completed_passes` (the bases whose pass it saved) in
  its outcome, so Finish counts such a pass in `redrawn_passes` and the
  page says "N permanently deleted passes will be redrawn" rather than
  redrawing it unannounced. A binned pass still counts as made. Jobs
  retained before this build carry no such list, so a pass of theirs
  deleted is redrawn as a plain missing pass.
- **More seeds carries the pass (`GEN#37`, 2026-10-30).** More seeds of a
  then-refine run used to add bases only, and the night's new images
  needed a Mass refine afterwards. A base batch now carries the spec the
  jobs of its images retained, so each new base is followed by its pass in
  the run's own pass run (`pass_run_id` is deterministic, so the job
  derives the same id). The spec is read from every mate's job, not the
  template's alone: the template can be a base an earlier More seeds made
  with the tick off, whose job carried none. Mates of two specs (a Resume
  tick with other numbers) and a pass `then_refine.refusal` refuses at the
  batch's size are a `then_refine` status in words, per batch, the rest
  still queuing; the run's More seeds action counts bases, since unticking
  frees such a batch. A pass batch keeps its meaning (more passes of its
  source), and a plain run is untouched. The tick, Refine each new image,
  sits beside the count - shown only where a batch's run has a spec, on at
  every opening as the run's own choice, held where the checkpoint has no
  pass - so nothing in the dialog moves. `queued` stays the images the
  press asks for (the cap counts them); `passes` is beside it, rather than
  folded into `queued` as the plan's sentence could be read.

