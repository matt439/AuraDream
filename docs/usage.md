# Using AuraDream

For a first install, follow [first-time setup](setup.md); for launch options,
sizes and environment variables, see the [README](../README.md). The [anime model guide](anime-model-guide.md) helps
choose a checkpoint; [verified.md](verified.md) records measured performance.

## Quick questions

**Where are my images?** Every finished image is saved automatically in
Gallery and as a PNG in the project's `outputs/` folder unless you changed
`AURADREAM_OUTPUTS_DIR`. Keep the PNGs and `auradream.db` together for a full
backup. Binning an image keeps it recoverable until you empty the bin.

**Why is the first image slow?** The first load downloads a checkpoint,
sometimes converts it, then moves it into memory. Later loads reuse those
files. Generating after **Unload** still needs to load them again. Models
shows the selected checkpoint's full download size and cache state when
available. During a download, the loading line can show an approximate count
of cached bytes. The server window shows the download library's progress.
[Setup](setup.md#7-start-the-server-and-make-an-image) explains
the first load.

**Which model should I start with?** Use the starting settings of the model
you choose. Animagine XL 4.0 is a smaller download and uses less memory,
especially on an 8 GB card; its style is anime. FLUX.1 Krea [dev] is the
larger default for general pictures and needs a Hugging Face sign-in and
accepted terms. The [anime model guide](anime-model-guide.md) compares
those styles, and the capability table below says which actions each supports.

**My picture looks wrong.** Start with **Examples** for your selected
checkpoint: models expect different prompting styles. Try its default
settings, then change one thing at a time. **Check** can explain prompt
issues. For a failed load or memory error, see
[setup troubleshooting](setup.md#if-something-goes-wrong); for help reporting
a problem, see [Getting help](setup.md#getting-help).

## A short glossary

- **Checkpoint / model:** the downloaded weights that determine the image's
  style and supported actions. Models lists the choices.
- **Steps:** how many rounds the model uses to make a picture. More takes
  longer and is not always better; start with the checkpoint's default.
- **CFG / Guidance:** how strongly the model follows the prompt. Too much
  can spoil the picture. The meaning and useful range depend on the model.
- **True CFG:** a separate prompt-versus-negative comparison on models that
  support it, usually with extra work per step. It is distinct from a
  distilled model's ordinary Guidance control.
- **Mu:** a shift in when the model spends its work during generation, on
  models with the supported flow schedule. Leave the starting value unless
  the checkpoint's guide recommends another.
- **Quantization:** storing model weights with fewer bits to reduce memory.
  **fp8** is the default; other choices can change speed, memory and results.
- **Offload:** moving weights between RAM and the GPU to reduce video memory.
  **Model** moves whole components; **Sequential** moves smaller pieces and
  is usually slower. **None** keeps them on the GPU and needs more room.

## Load and switch models

**Load** loads the selected checkpoint; **Generate** loads it automatically when
needed. First use may download weights or convert a checkpoint, taking several
minutes. **Unload** releases the image weights and prompt helpers.

The server starts without asking questions in the terminal. **Models** opens
automatically when the browser first connects to an idle server with no model
loaded, or a failed load. It stays closed if the server is already loading,
ready or busy; closing it keeps it closed for that page visit. Choose **Models**,
select a checkpoint, quantization and offload, and press **Switch & load** to
apply them without restarting the server or closing the page. Compact
facts show **Style**, **Refine** support, **Speed** and the upper recommended size in
megapixels. The size label distinguishes a recommendation from a documented or
native maximum, reference size or largest example. The tooltip explains its
source and limits; a published example is not a guaranteed maximum, and equal
MP does not guarantee equal quality for every aspect ratio. The model-page link opens the source card.
Finish or cancel the
image queue first, including paused jobs, and wait for any current load, prompt
check, critic or Expand request to finish. The old weights are released before
the selected checkpoint loads. While it loads, Check, tag lookup and adapters
work, and Generate queues behind the load. A failed load shows its reason and
**Retry load**; you can also select another checkpoint.

On that automatic opening the line under the buttons says **Switch & load**
saves the choice for the next start and closing the panel saves nothing.
If no Hugging Face sign-in is found and the default checkpoint needs one
(a plain start with nothing saved), the picker suggests **Animagine XL 4.0**.
**Switch & load** or **Apply & save** accepts the choice. **Revert** puts
the default back. While Models is open, Generate and its Ctrl+Enter shortcut
wait for you to finish choosing.

Prompts and saved images stay available. Sampling starts from that checkpoint's
defaults or its remembered settings, and the guide, supported controls, adapters
and gallery scope update. **All models** shows images from the other checkpoints.
Reopen an existing Refine dialog after a switch to use the new schedule. Finish run for an earlier submission requires switching back to its checkpoint.
Other open tabs follow the server's selection too.

**Models** opens on **Your models**, showing only the checkpoints you keep in
your list (plus the currently selected checkpoint, and on a fresh unsigned
visit the open suggestion). Press **Add models** to browse the full supported
catalogue with search, **Group by type**, all facts, capabilities and **Made
with** previews; press **Add** or **Added** on any checkpoint and **Done** to
return. Your list is saved immediately on the server beside the gallery
database, so every browser and device shares it, and ordinary and Nunchaku
builds share one entry; any earlier server-saved favourites carry over
automatically. Removing a model from your list never deletes downloaded weights
(**On disk** still handles file deletion), cannot remove the currently selected
checkpoint, and shows an inline **Undo** in place until Models closes.

If this browser still holds an even older per-browser favourites set, Models
offers once, as it opens, to add it to this gallery's model list: **Import**
adds the missing entries and removes none; **Don't import** leaves them out.

**Made with** shows the newest images the chosen checkpoint has made in this
gallery and how many there are, so its style can be judged from its own
pictures: on a window 1280 px or wider in a column on the picker's left, at
the size of the gallery's small cards, and on a narrower one in a row under
the table. It follows the row you choose and works while nothing
is loaded. Click a picture (or Tab to the pictures, use the arrow keys and
press Space) to open it in the viewer; closing the viewer goes back to the
picker. **See all** closes the picker and shows every image made with that
checkpoint in the gallery (it ticks **All models**, clears **Starred** and
searches for `model:=<id>`). A checkpoint with no images says so instead.

**Quantization** and **Offload** (and **Nunchaku format** when shown) sit
behind the collapsed **Loader:** disclosure by default; its summary line names
the current choices and opens automatically when a choice is non-default, held,
or after a load error. **Quantization** trades memory for precision: FP8 and INT8 keep 8-bit weights
(the same size; on the sixteen checkpoints compared, INT8 was 3-10% faster
a step and nearer BF16 on fourteen, and FLUX.1, Krea 2, klein 9B and
Qwen-Image were not compared),
BF16 is full precision and the largest, and Nunchaku
4-bit builds are the smallest but run only on Linux (native or WSL). **Offload** trades
memory for speed: Model offload keeps one component on the GPU at a time,
Sequential moves smaller pieces and is much slower, and No offload is fastest
but needs 24 GB or more for FLUX-size models. FP8 with Model offload is
recommended for a 16 GB card; each choice's note says the same under its menu.
Under them, the **Performance** line names the current compilation and
attention (**Eager, Native**) and says no other choice is available yet;
click it to show the **Compilation** and **Attention** menus. **Compilation**
offers **Eager** and **Attention** **Native (default)**; their **Regional v1
(unavailable)** and **cuDNN v1 (unavailable)** entries are listed but cannot
run in this build, as the note under each menu says. The line opens by
itself, when you open Models, if a saved or unsaved choice is not Eager and
Native or is unreadable (so you can see what holds loading and choose Eager
and Native, or **Revert**), or once a build admits another choice.

The server's checkpoint says
**Loaded**, **Loading…**, **Load failed** or **Current** under its name. A dotted
label has a note: hover it, or a screen reader reads it with the row. Only the
chosen row's star and model page are tab stops (Shift+Tab and Tab from its
radio), so Tab reaches the actions without passing every row. Opening the
picker focuses the chosen row and scrolls the table to it. If a quantization
or format has no build of the chosen model, no row is chosen; the model is
chosen again when a list has it. A field you changed keeps your value until
you apply it; the others follow changes saved in another tab. A switch made
in another tab drops your unsaved changes, and the line under the buttons
says which choice was dropped. Open **Selected checkpoint capabilities** for
its supported image actions. **Apply & save** returns to your draft after
the server selects a different text-to-image checkpoint. After **Switch & load**,
**Continue to prompt** returns to the editor when the checkpoint is ready.

**Speed** uses recorded RTX 5080 samples around 1 MP (WAI's portrait is 1.38 MP):
**Fast** is up to 15 seconds, **Medium** over 15 through 45 seconds, and **Slow**
over 45 seconds. The sample time and area appear below the category. A
category appears only when the sample used your chosen quantization, offload
and platform. Otherwise the word is **Reference**, or **Unmeasured** for BF16
or sequential offload, and "timed with FP8" or "timed on 4-bit Linux build"
says how the sample differs; these read dimmer than a category. **First run, busy PC** marks the busy-CPU first
images, which are **Reference** too: a first image is not a warm timing. The tooltip gives steps, settings and date. **Unmeasured** models
without a sample show default steps instead of an invented timing. These are
previous runs, not estimates for your current prompt, size or steps; loading
time is separate.

The Models table's badge shows the full download size, **On disk**,
**Part cached** or **Unknown**. Its tooltip and cache note explain absent
files when the badge shows a size. This is an offline file check, not a
download or integrity test. The size is the full sourced cost, not the
amount still missing. Cached files may reduce the actual download.
Unknown means the app cannot establish a complete reference, including
some gated models and custom checkpoints.
An On disk model still takes time to load or convert. Facts refresh after
successful or failed loads without moving the chosen row or its controls.

Some checkpoints are gated on Hugging Face. FLUX.1 Krea [dev], FLUX.1 [dev],
FLUX 3 [Klein] and Klein Base need their licence accepted on the model page
(FLUX 3's prompt upsampler is open); Krea 2 Turbo and Raw need the
authors' approval, which can take days. Then sign in once with
`uv run hf auth login`. The 4-bit lite-infer builds are not gated. Each
row says **Open**, **Accept licence** or **Needs approval** under the name.
Qwen-Image's row also says **Over 16 GB**: only its 4-bit Nunchaku build (Linux
or WSL) fits a 16 GB card, and choosing it under FP8, INT8 or BF16 says so under the
buttons before you press one.
**FLUX.1 Kontext [dev]**, listed last, only edits (its licence is accepted
like FLUX.1 Krea [dev]'s): it loads only inside its measured envelope and
Generate is held on it; see [Edit by instruction](#edit-by-instruction).
Before a switch to another checkpoint lets the running one go, the server
asks Hugging Face whether your sign-in can download it (nothing is asked
when its files are already cached). If the answer is no - gated and not yet
accepted or approved, or no such repository - the switch is refused with
what to do, and the running model stays selected and loaded. If Hugging
Face cannot be reached, or does not answer within a few seconds, the switch
goes ahead as before.
Until access is granted, loading a gated model fails and says why; a page
opened after that failure shows the picker with the reason. Choose an open
model in **Models**, or press **Retry load** once access is granted. A token
that Hugging Face refuses (invalid, expired, or without read permission) is
said in the same words as the switch's refusal: check access on the model
page and sign in again. If PyTorch cannot use CUDA, the load says to check
that `nvidia-smi` runs and shows CUDA Version 13.0 or later (adding the
card's compute capability when PyTorch can read it), and how to run on the
CPU instead.

**Apply & save** applies changed settings without loading their weights: a
loaded model whose checkpoint or loading options change is unloaded at once,
and its button's tooltip says so. Saving only the startup preference leaves
an already loaded model in place. Both buttons remember the model and loading
options on the server for next time. Check **Load automatically on startup**
(beside the buttons) to load them when the server starts; leave it unchecked
to load only when you press Load, Switch & load or Generate. The checkbox
takes effect after pressing either save button.

The line under the buttons says what the server has loaded, what a press did
and what went wrong: a held button's reason when pressed, a failed load or
switch, and a load in progress. Changes not yet applied read **Unsaved
changes**, with the running settings and **Revert** to put them back; they
stay while the picker is closed. If the server was started with flags or
variables that beat the saved choice, the saved message names them.

The list follows the chosen quantization. Nunchaku offers its mapped checkpoints
and an nvfp4/int4 weight format on Linux (native or WSL); below an RTX 50
card choose int4, since nvfp4 needs compute capability 10.0 or higher. Explicit launch flags and environment
variables override remembered settings. Starting with a different model
(`--model` or `AURADREAM_MODEL_ID`) ignores the whole saved choice,
since its quantization, offload and auto-load were picked for its own model.
`--defaults` ignores the saved file and `--menu` opens the optional terminal
picker, with the saved choice as its defaults; picking another model there
does not load automatically at startup either. `--open` opens the page in
the default browser once the server is listening; without it nothing opens.
Starting a second time while the server is already running says so and
exits (opening the page under `--open`); a port held by another program
is named, with `AURADREAM_PORT` to choose a free one. If a switch cannot release the running model, that model stays
selected and loaded and the saved settings are left as they were. The preference file is
`auradream.settings.json`, beside the gallery database.

### What each checkpoint can do

Open **Selected checkpoint capabilities** in Models to check Refine,
inpaint, outpaint, references, LoRA, a negative prompt, live preview and
Expand for the selected checkpoint. The table below covers the catalogue.

<!-- capability-table: generated by tools/capability_table.py --write -->
| Checkpoint | Refine | Inpaint | Outpaint | References | LoRA | Negative prompt | Live preview | Expand | Tiled Refine |
|---|---|---|---|---|---|---|---|---|---|
| FLUX.1 Krea [dev] | Yes | Yes | Yes | No | Yes | Yes | Yes | No | No |
| Krea 2 Turbo | No | No | No | No | Yes | Yes | Yes | No | No |
| Krea 2 Raw | No | No | No | No | Yes | Yes | Yes | No | No |
| Animagine XL 4.0 Opt | Yes | Yes | Yes | No | Yes | Yes | Yes | No | Limited |
| Kohaku XL Zeta | Yes | Yes | Yes | No | Yes | Yes | Yes | No | No |
| Illustrious XL v2.0-STABLE | Yes | Yes | Yes | No | Yes | Yes | Yes | No | No |
| WAI Illustrious v17 | Yes | Yes | Yes | No | Yes | Yes | Yes | No | No |
| RouWei 0.8 epsilon | Yes | Yes | Yes | No | Yes | Yes | Yes | No | No |
| NoobAI-XL V-pred 1.0 | Yes | Yes | Yes | No | Yes | Yes | Yes | No | No |
| Z-Anime Base | Yes | Yes | Yes | No | Yes | Yes | Yes | No | No |
| Anima Turbo v1.1 | Yes | No | No | No | No | Yes | Yes | No | No |
| Anima Aesthetic v1.1 | Yes | No | No | No | No | Yes | Yes | No | No |
| Anima 2.9B Preview v1 | Yes | No | No | No | No | Yes | Yes | No | No |
| NetaYume Lumina v4 | No | No | No | No | Yes | Yes | Yes | No | No |
| NewBie image Exp0.1 | No | No | No | No | No | Yes | Yes | No | No |
| FLUX.1 [dev] | Yes | Yes | Yes | No | Yes | Yes | Yes | No | No |
| FLUX.1 [schnell] | Yes | Yes | Yes | No | Yes | Yes | Yes | No | No |
| FLUX.2 [klein] 4B | No | Not yet | Not yet | Yes | Yes | No | No | No | No |
| FLUX.2 [klein] 9B | No | Not yet | Not yet | Yes | Yes | No | No | No | No |
| FLUX.2 [klein] base 4B | No | Not yet | Not yet | Yes | Yes | No | No | No | No |
| FLUX.2 [klein] base 9B | No | Not yet | Not yet | Yes | Yes | No | No | No | No |
| Z-Image Turbo | Yes | Yes | Yes | No | Yes | Yes | Yes | No | No |
| Qwen-Image | Yes | Not yet | Not yet | No | Yes | Yes | Yes | No | No |
| ERNIE-Image Turbo | No | No | No | No | Yes | Yes | No | Yes | No |
| FLUX 3 [Klein] | No | No | No | Yes | No | No | No | Yes | No |
| FLUX 3 [Klein] Base | No | No | No | Yes | No | Yes | No | Yes | No |
| Nova Anime AL v8.0 (2.9B) | No | No | No | No | No | Yes | Yes | No | No |
| Anima Turbo v1.2 | No | No | No | No | No | Yes | Yes | No | No |
| Z-Anime Distill-8-Step | Yes | Yes | Yes | No | Yes | Yes | Yes | No | No |
| Krea 2 Anime-tuned Turbo | No | No | No | No | Yes | Yes | Yes | No | No |
| MossYume v0.2 | No | No | No | No | No | Yes | No | No | No |
| FLUX.1 Kontext [dev] | No | No | No | No | No | No | Yes | No | No |
<!-- /capability-table -->

The words are the app's answer from the checkpoint's id before anything is
loaded, not measurements; `docs/verified.md` lists what has run on the card.

- **Not yet** means diffusers ships an inpaint class for the family and the
  app has not enabled it.
- **LoRA** is for the official repository at FP8, INT8 or BF16. No Nunchaku
  4-bit build takes an adapter, and peft must be installed.
- **Live preview** is Yes where a latent-to-RGB map is fitted for the
  checkpoint's VAE. FLUX.2's VAE (FLUX.2 [klein], ERNIE, FLUX 3) has none,
  so those renders show progress without a picture. SDXL's picture is softer
  than FLUX's: its VAE has four channels to draw from.
- **Expand** downloads its own weights on first use (ERNIE's rewriter, FLUX
  3's upsampler).
- FLUX.1 Kontext [dev] only edits: see [Edit by instruction](#edit-by-instruction).
  Its Models row says whether an edit can run now.
- A checkpoint outside the catalogue has no row; its loaded pipeline decides.

The table is generated (`python tools/capability_table.py --write`), and a
test fails while it differs from the catalogue.

### Inspect model storage

Open **On disk** at the foot of the Models panel (collapsed by default) to
see what the model cache holds, and to delete a checkpoint you no longer
need. It reads the cache only when you open it, press its **Refresh** or
delete something, never on a timer. It
shows the Hub cache total, free space on its drive, converted copies,
incomplete downloads, the bytes no catalogue download names, each catalogue
checkpoint with files in the cache, and other repositories there. A
checkpoint downloaded at a different commit from the one AuraDream records
shows **Unknown** with its size: the files are its, but which of them a load
would use is not known. A checkpoint's Nunchaku 4-bit files are a line
under its row ("Krea 2 Turbo, Nunchaku NVFP4 files"), including those
downloaded under lite-infer's newer repository name.

Each checkpoint's row ends in **Delete…**. It reads what the delete would
take and asks first: how much it frees (downloaded files and the converted
copy), what it keeps because another checkpoint on disk still uses it
("Kept: … shared with …"), what it removes with the last checkpoint that
used it, ERNIE's prompt rewriter (Expand) when it is cached, how many
gallery images used it, and that it cannot be undone. Confirmed, the row
becomes the result ("Deleted …: about … freed") and stays there until you
close the fold or press Refresh, so nothing below it moves. A checkpoint's
Nunchaku files go with it; on Windows that is only this PC's cache, never a
WSL or Linux server's own. Delete… is held, with the reason as its tooltip,
for the selected or loaded checkpoint, the one saved to load on the next
start (choose another checkpoint first), and while a job, load, switch,
critique, Expand, gallery bundle operation or another delete runs.

Checkpoints that share a repository are deleted file by file: Anima Turbo
and Anima Aesthetic are two versions in one repository, and the Anima
three share their text encoder files, as Illustrious, WAI and RouWei share
SDXL base's configuration and tokenizer files. Deleting one takes only its
own files; the shared ones stay while another of them still has files on
disk, is selected, loaded or saved to load on the next start, and go with
the last (the question says "Also removes … shared with …"). When the
shared files go, a row shown only for them becomes a line saying so, in
place.

A download still writing into it, or a file open in another program,
refuses the delete with nothing removed; if the cache changed since the
question was asked, it asks again. If a file inside a shared repository is
opened by another program partway through, the delete stops there and says
what stayed: the files already removed are downloaded again by the next
load, and pressing Delete… again later takes the rest.

What stays: gallery images and their settings, setups, presets, favourites,
saved searches, LoRAs, the prompt critic, the translator, the upscalers,
repositories no catalogue checkpoint names, and other caches. Using the
checkpoint again downloads it again, which needs your Hugging Face access
to its licence; deleting does not withdraw that access or touch images made
under it. Other apps using the same Hugging Face cache lose these files too:
stop them first. The Hub's Xet chunk cache (`HF_HOME\xet`) is not attributed
to any one checkpoint and is left alone; `hf cache` commands manage it. For
repositories no catalogue checkpoint names, or another cache, follow
[Free disk space](setup.md#free-disk-space).

The same inventory is the read-only JSON at `/api/models/storage` on the
same server (signed in, when a passcode is asked). It runs only when
requested, off the server's request loop, and never deletes anything. It lists measured cached bytes
for each catalogue selection, converted copies, shared bytes, the Hub cache
total, incomplete downloads and free space on the cache drive. Model rows
can share the same files, so adding their totals double-counts them.
Unknown selected-file lists have a null `cached_bytes` rather than a guess.

Repositories and revisions show which retained catalogue references name
them. **Unreferenced does not mean safe to delete:** prompt helpers and
other apps can need those files, and the retained lists can lag a mutable
upstream branch. `store_only_bytes` is the Hub's shared-store data with no
scanned snapshot; it is reported separately. These are file bytes rather
than allocated disk space; incomplete/corrupt repositories may be omitted
with a warning, and Xet's chunk cache is outside the inventory. The numbers
can change during a download. A delete that met an open file names what it
left beside the Hub cache as a warning; the next delete removes it. For
manual cleanup while stopped, follow [Free disk space](setup.md#free-disk-space).

## Generate and manage jobs

Enter a prompt, choose a size and press **Generate**. The checkpoint supplies
its starting Steps, CFG and Mu, which the **Sampling** fold's summary shows
(see [Compact setup](#compact-setup)). The **?** badges explain each control and
which settings the model uses. A blank Seed draws a new seed; a fixed Seed
lets you compare settings. Reproduction also depends on the checkpoint,
quantizer, size and other inputs. Nunchaku is not bitwise reproducible.

- **Batch** makes several images together, using more VRAM.
- **Repeat** makes that many batches sequentially, with consecutive seeds.
  Batch 2 and Repeat 3 make six images, holding only one batch at a time.
  Use Repeat for many large images; the batch pixel limit does not guarantee
  that a particular checkpoint fits in VRAM.
- **Generate** and **Run grid** can queue work behind a running job. Queued
  jobs have individual cancel buttons. Inspect a row's submitted settings
  before moving or cancelling it. **Cancel queued** shows how many waiting
  jobs it will cancel, including work submitted from other tabs.
  Jobs survive closing or reloading the browser, but a server restart ends them.
- **Cancel** stops after the current denoising step and keeps saved images.
  Once a job's cancel is requested, its Cancel reads **Stopping…**, held,
  in every tab watching that job.
- **Pause** waits for the current cell to finish. It needs a job with another
  cell to run; a single batch has no such boundary. Resume continues it.
  Pressed on a queued job, it holds that job before its first image once its
  turn comes, keeping its place in the queue.
  The model remains loaded, so Unload is unavailable while paused. A pause
  past a minute says how long it has lasted, in the tab's title and, in a
  tab whose job waits behind it, the note under the bars.
  A full disk pauses the job by itself and says so: the image just made is
  held in memory, not lost. Free some space, then press **Resume** to save
  it and carry on; Cancel ends the job without that one image.

Queued rows have a **Move to front** arrow: it puts that job next without
interrupting current work. The progress row has the same arrow when the
watched job is queued. **Skip** stops only the current image, batch or grid
cell after its next step and continues with the next one. Earlier images
stay, and **Finish run** can check the missing work later. Skip explains why
it is held while loading, paused, saving or between cells. A Then refine pass
also holds Skip because Finish currently recovers its base cells only.

If a job fails without saving an image, its viewer message identifies any
previous result still on screen. If only part of a batch succeeds, the viewer
keeps the images it made. Expand the failure message for the reason and
available job controls.

**Notify when done** below progress is off until you opt in. Tick it to
request browser notification permission. It notifies when this tab is hidden
and its own watched job ends, with distinct messages for failure, cancellation
and budget stops. Visible or replayed finishes do not alert again. The
browser preference is separate from generation settings; blocked or
unsupported notifications show a reason beside the checkbox. Where the page
has its service worker (127.0.0.1, localhost or HTTPS) the notification goes
through it, which Android's Chrome needs, and tapping it brings AuraDream
forward. Desktop permission and delivery depend on your browser and
operating system.

The browser remembers prompts and controls; sampling settings are remembered
per checkpoint. **Reset** restores defaults. Resume is never remembered as
ticked. **Reuse settings** on an image restores its settings; check the warning when
reusing one from another checkpoint. Prompt replacements support Ctrl+Z.

If the page itself fails, a red line under Generate says **Page error:**
with the error and where it came from, and asks you to reload if something
has stopped working (on a phone it sits over the bottom bars, or under the
gallery's search row in the Gallery view). It is a fault in AuraDream, not
in your settings: reloading the page is safe, since jobs run on the server
and the panel is remembered. The line's text is what to quote in a report.

### Save generation and grid setups

Use **Examples > Saved setups…** to keep several named drafts for the selected
checkpoint. **New** prepares a name; **Save current** saves the current composer
as a new setup. Selecting an item shows its saved text and settings beside the
effective sampling values. **Rename** keeps its saved settings, **Update from
current** replaces them with the current composer, and **Delete** removes only
that setup. **Show other checkpoints** reveals the rest of the library.

Opening or selecting a setup keeps the current draft. **Restore** checks it
again, then replaces the composer without queueing work. The note's **Undo**
restores the previous whole draft, including conditioning, grid and Then refine;
the first later edit retires it. Ctrl+Z still restores prompt text. A setup from
another checkpoint holds Restore and offers **Open Models**; choosing and
loading that checkpoint remain separate actions.

Setups retain exact Prompt/Negative text, size, profile defaults or explicit
sampling overrides, a random or fixed Seed, Batch/Repeat, and an unexpanded
grid definition. Generate setups can also save **Then refine**, including
its scale, strength and whether its steps follow Generate. The preview shows
both stages before Restore. A saved grid leaves Resume off and uses its seed
axis with Repeat 1. A setup saved without a second stage restores with Then
refine off. Save holds when LoRA or references would be omitted. Setups
require Eager, native attention and Step cache Off. A held or invalid
performance choice stays intact when Save or Restore refuses it.

Saved setups are shared by tabs on this server and stay through a gallery
clear. They live in `auradream.presets.json` beside the gallery database,
separate from gallery bundles; include the sidecar in a settings backup.
If another tab changed an item, the dialog keeps your unsaved name: **Reload
list**, then select that item again to read its latest saved revision.

**Export…** downloads every checkpoint's saved setups as
`auradream-generation-setups.json`; the file contains prompt text and excludes
the unsaved name. **Import…** previews a file before saving: each item shows
its checkpoint, Generate or Grid, and its saved settings. Choose Skip, Add,
Add as copy (with an editable name) or Replace one explicitly selected saved
setup on the same checkpoint, then **Preview** any changed choices before
**Import**. Your composer, setup name and Undo stay unchanged, and nothing is
queued or loaded; an imported setup from another checkpoint is stored as is.
If the selected setup was replaced, select it again before changing it. If
another tab changed the list or a reply was lost, preview again and check what
is already saved; uncertain copies need a fresh action choice.

### Load settings from a PNG

Drop a PNG anywhere on the page, or press **Load settings from PNG…** under
**Generate**, to fill the panel from a file - a PNG from another gallery
(Windows, WSL and a native Linux server each keep their own), from a
backup, or from another tool. It works like Reuse: the note offers **Undo**, Ctrl+Z gives
back the prompt boxes, and a PNG made on another checkpoint says so.

- An **AuraDream PNG** (including one made before the rename from Local
  Diffusion) gives back every setting it was made with:
  prompt, negative prompt, size, steps, CFG, Mu, seed and adapter. Its
  reference images come along only if this gallery holds the very same
  pictures under the same numbers; a refine pass fills the panel as a
  normal render at the panel's own size.
- An **A1111, Forge or Civitai PNG** (its `parameters` text) gives the
  prompt, negative prompt and size. Its steps, sampler, CFG scale, seed and
  checkpoint do not carry over: another tool's sampler and checkpoint do not
  make the same picture from the same numbers, so the panel keeps its own,
  and the note lists them. Whether its negative prompt runs is judged at
  the panel's own CFG.
- A JPEG, a ComfyUI PNG (its workflow is not settings this app reads) or a
  PNG without settings is refused with a reason.

Only the PNG's text is read and sent to the server; the image itself is not
uploaded, not added to the gallery and not used as a reference. Dragging a
gallery image onto the panel does nothing: use its **Reuse settings** instead.

## Write and check prompts

Use **Examples > Personal snippets…** beside the prompt to open the **Prompt
snippets** dialog and save
your own named text for Prompt, Negative prompt or Grid variables. **New**,
**Save** and **Delete** manage the saved list. **Insert** appends or prepends
the editor's text; Ctrl+Z restores the box. A Grid variables snippet holds
`name = a | b` lines and goes into Grid search's Prompt variables box, which
opens for it; put the `{name}` placeholders in the prompt yourself. Snippets
are shared by tabs on this server
and stay through a gallery clear. They are kept separately from gallery
bundles. **Export…** downloads the saved list as `auradream-snippets.json`;
the file contains personal prompt text, and excludes an unsaved editor draft.
**Import…** previews a file before saving. Choose Skip, Add as copy, or Replace
one explicitly selected saved snippet, then **Preview** any changed choices
before **Import**. Your prompt boxes and snippet editor stay unchanged.
If another tab changes the list or a reply is lost, preview again and check
what is already saved; uncertain copies need a fresh action choice.

For an uncertain Save or Delete in either saved-library dialog, **Reload
list** and inspect what is saved, then select an item or choose **New** before
writing again. Your draft stays until that explicit choice; Reload does not
retry the write. Snippet Reload also keeps text you enter while it is reading.

**Examples** supplies the authors' prompts; templates select the first slot
to fill. **Tags**, where available, supplies the checkpoint's own vocabulary
and recommended negative prompt. Its comma chips can be reordered or removed.
On Anima Turbo, **Start with masterpiece, best quality, score_7, safe**
writes the card's recommended prefix ahead of the prompt: only the tags it
has not got, never `safe` beside `sensitive`, `nsfw` or `explicit`, and
Ctrl+Z takes it back. Anima Aesthetic offers no prefix or score tags, since
its card advises against `score_*` tags.
The negative prompt is inactive when the current guidance settings do not
use it; the caption explains how to enable it. On a checkpoint with a
**True CFG** box (Qwen-Image and the FLUX.1 family), while True CFG is
above 1, a negative box holding only spaces sends a single space, which
still runs True CFG - Qwen-Image's guide asks for one when there is nothing
to remove - and the image's facts list it as "a single space". An empty box
sends none, and elsewhere blank always means no negative prompt.

**Check** measures the prompt with the checkpoint's own tokenizers and checks
its documented guidance. It runs on the CPU without loading image weights,
including while images generate. The first use may download tokenizer files
(megabytes); after a 30-second wait, any unfinished download continues for
the next check. Encoder rows show token counts and where reading stops.
Order checks apply to supported comma-tag prompts; prose ordering advice
does not imply every sentence has been checked. On Anima a sentence may
stand anywhere among the tags, as its card allows, and is never moved by
**Use reordered**; an `@` artist goes in the Artist step. Recheck after
editing.

Live tag suggestions and relevant checks query Danbooru with tag text.
On Anima, the lookup uses comma clauses because its order and artist checks
read them. Images and generation settings stay on the server. Under
**Tags → Offline tag index**, download a dated index for autocomplete
and checking without the network. It includes up to 10,000 commonly used
tags, their active aliases and categories. A missing term is marked absent
from that snapshot.
You can refresh the snapshot or return to live lookup. The checkpoint's
own tag guidance remains available in both modes.

Network failures leave live tags unchecked. Tag advice never blocks
generation. Ordinary prompt checking and the critic run locally.
Prompt weighting syntax such as `(word:1.2)` is literal text here.

**Suggest improvements** under **Check → Prompt improvements** uses local Qwen3-4B through llama.cpp to suggest issues,
a rewrite and sometimes a reordering, citing the supplied author sources.
Validation removes unsupported citations and invalid reorders, but suggestions
can still misread a source or add unwanted details. Review the rewrite before
using it. **Use rewrite**, **Use reordered** and **Apply** replace the prompt;
Ctrl+Z restores it.

First use downloads about 0.6 GB of llama.cpp and 4.3 GB of Qwen3-4B Q8_0
into the Hugging Face cache, verified against pinned hashes. Later uses start
from disk; measured critiques take roughly 10–20 seconds and 5.5 GiB VRAM.
The critic is unavailable during an image load, queued/running jobs or Expand.
While it runs, generation submissions are held, including its initial
download and any prompt recheck. Its process stops after answering.
Supported platforms and custom binaries are described in
[Settings](../README.md#settings); `AURADREAM_CRITIC=false` disables it.

Open **Assistant** at the right end of the desktop top bar. On a phone,
tap **Assistant** in the toolbar below the prompt to open it full-screen.
At narrow desktop sizes Tab stays within the open Assistant. Escape returns
to its opener. Wider windows keep the prompt editor available alongside it.
**Create** develops a rough idea into drafts. **Improve** revises the current
prompt to your instruction. **Find tags** suggests candidate Danbooru tags
and checks their names. The conversation stays local. Find tags may look up
suggested names on Danbooru. With a tag-based checkpoint, Create and Improve
may also check individual comma-separated items in draft prompts there.
Choose a task, write a message and press **Send**.
You can change tasks and send follow-ups in the same conversation. Review
each answer for invented or missing details. **Use prompt** applies a draft
and rebases the conversation on the applied prompt. Ctrl+Z restores the
editor. The latest prompt options are numbered **1-3**. Press the matching number
while focused in the assistant outside a text field, or **Alt+1/2/3** from its
message box, to use that prompt. Ctrl/Cmd+Enter in the sidebar sends; Escape
there closes it.

If you edit the prompt or negative prompt in the main editor, including by
undoing an applied draft, choose **Continue…** in Assistant before sending
another message. On a phone, close Assistant to reach the editor, then reopen
it after editing. In the dialog, review **Current prompt**. A changed or
cleared negative prompt opens **Current negative prompt** for review. Edit
**Brief for the next replies** and choose **Continue with current prompt**.
Earlier messages stay visible. The next reply starts from the current editor
text, the reviewed brief and your pinned requirements. Send another message to
get a draft you can apply. Continue also lets you review a new brief when
the chat runs out of room.

Open **Requirements** below the message box to pin exact lettering, a subject
count, a pose or details to exclude. Enter up to eight requirements, one per
line with at most 200 characters each. They accompany each message and survive
Continue. Expand the draft's phrase checks to see which exact, case-sensitive
phrases are present. Review the draft's meaning and the resulting images
yourself. After editing the requirements, send another message to get options
that use the revised list.

Draft explanations appear directly below each prompt. **About the local assistant** at the
bottom explains context, downloads and tag verification without moving the
message box when opened.
For tag prompts, each option shows **Added** tags in green with a **+**, and
**Removed** tags in red with a **−**, compared with the prompt sent for that
reply. The comparison stays the same after applying an option. Reordering alone
shows **No tags added or removed**; prose and mixed or structured prompts omit this view.
If the model repeats its drafts in its reply, that extra prose is tucked into
**Assistant note** below the cards; each draft is shown once by default.

**Assistant model** selects the local writing model and remembers your choice
in this browser. The default is the model used by Suggest improvements.
Optional **Qwen3-8B Q4_K_M** and **Qwen3.5-4B Q8_0** use separate downloads
of about 5.0 GB and 4.5 GB, plus the shared llama.cpp runtime if missing.
Send downloads the selected model on first use; opening the sidebar checks
what is already installed. These sizes describe downloads, not required VRAM.
You can switch between replies and keep the conversation; each answer names
its model. The choice is held while an answer runs. The selected image
checkpoint continues to supply its prompting guide.

The assistant waits for image jobs, loads and other prompt GPU work,
and releases its process after each answer. **Stop**, or closing the sidebar,
requests cancellation. Closing and reopening keeps the conversation in this
page. **New chat** clears it. Switching image checkpoints clears the chat
and comparison selections. It keeps the main prompt, typed message and pinned
requirements. Candidate tag names go to Danbooru for verification. The
conversation is local. An unavailable lookup leaves tags unchecked.
Prompt quality, latency and memory for this new
workflow still await GPU testing; the critic's measurements above are not
assistant measurements.

To compare Assistant drafts, choose **More → Add to comparison** on each of
two or more different drafts from the current chat. Earlier replies are eligible.
Choose **Compare options** below the message box and review the captured
settings. **Generate comparison** renders one image per draft on each of four
shared seeds using the same negative prompt, references, LoRA and generation
settings. Two drafts make eight images. The results open as a contact sheet.

In **Check**, open **Details: encoders, order and comparison** for **Compare
on the same seeds**. It renders selected versions of the checked prompt,
including any critic reorder or rewrite, and **Your version** on four or
eight shared seeds.
Two versions on four seeds make eight images. Comparison **Batch** changes
how many run together; the main panel's Batch and Repeat do not apply.
Only a pure reordering isolates word order; a rewrite changes other things.
Four seeds are a first look, not strong evidence. The results open as a
contact sheet with one row per version, scoped to that submission.

On ERNIE, **Expand** rewrites a short prompt into detailed Chinese for review.
First use downloads the separate 7.7 GB rewriter and 312 MB translator.
The English translation is a reading aid; the Chinese text is the prompt
used for generation and saved with the image. Generation does not rewrite
silently. Edits made during Expand
are preserved, with its result offered separately. Expand also holds
generation submissions while it runs. **Stop** beside its running note
abandons the answer and preserves your prompt and Undo. A download or model
call already underway may finish; the server keeps its GPU gate until that
stage ends. Generate can then queue behind it, and another Expand has its
own ticket. Unload explains when an abandoned expansion is still finishing.

On FLUX 3 [Klein] and Klein Base, **Expand** runs BFL's prompt upsampler,
which turns a short request into the full English scene caption these models
are trained on, for review in the prompt box; nothing is translated. It runs
only when pressed, never inside an image. First use downloads the 18.8 GB
upsampler, which is loaded at one byte a weight and needs model or sequential
offload (Expand is held with the reason under offload none). The first
Expand is the costly one: reading and quantizing the upsampler took the
server to about 41 GiB of RAM with Klein loaded (measured on the 5080 with
64 GB of RAM), so close other programs first (it ran with 47.8 GiB
available and not with about 39); it took
about 80 s, later captions about a minute. Stop ends it at the next token.

## Use references and adapters

FLUX.2 [klein] and FLUX 3 [Klein] accept up to four gallery images as references (one reference
was measured on Klein at fp8 and int8 and on Klein Base at fp8; at bf16 the card
guard stopped Klein's near the 16 GB card's limit, so use fp8 or int8 for references). Add them with
the card's **Reference** button or `--reference 12,15` in the CLI. Their order
defines “image 1”, “image 2” in the prompt; drag chips or use Alt+Left/Right
to reorder them.

Press **Import image…** (short label **Import…** when narrow) at the end of
the row under the gallery search box, after **Bundles…**, to bring in a photo or sketch. Choose a PNG,
JPEG or WebP file, or drop or paste one into the dialog, then press
**Import**. A still image can be up to 32 MiB and 32 megapixels. The gallery
keeps its orientation and displays transparent areas on white. Use it with
**Reference** or **Refine** on a checkpoint that supports the action.
**Load settings from PNG…** remains available for copying prompt and sampling
settings from an image's metadata.

Deleted references are removed after verification; submit again to run
without them. An image in the recycle bin cannot be used as a reference or
a refine source until it is restored.

Place `.safetensors` LoRAs in `loras/`, then select an adapter and weight.
Weights can be swept without reloading the checkpoint. Incompatible adapters
are hidden/refused; unreadable compatibility information is reported as
unchecked. LoRAs are unavailable with Nunchaku and on the checkpoints whose
pipeline is the app's own (the Anima variants, NewBie and FLUX 3 [Klein]);
[the capability table](#what-each-checkpoint-can-do) lists every checkpoint.
The app records references, adapter and weight for Reuse and Resume.

## Guide pose, depth and regions

On Animagine XL 4.0, **ControlNet** uses a prepared 1024×1024 pose or depth
map. Import the map into the gallery if needed, choose the guide type,
enter the guide's gallery ID and press **Preview guide**. Check the
picture, set **Strength** and press **Generate**. The pose mode uses an
OpenPose-style skeleton map. The depth mode uses a grayscale depth map.
Choose a map you already have. A first render may download about 2.5 GB
for pose or 320 MB for depth. The render records the guide's pixel proof,
weight revision and strength. Keep the guide when backing up a render
you intend to replay.

**Region prompts** applies local text inside rectangles. Write the
whole-image prompt in the Prompt box, then add up to three rectangles
using percentage coordinates. Each region uses the whole-image prompt
and its own text. Where rectangles overlap, AuraDream averages their
attention contributions. Use **Reuse** on a result to restore the layout
and local prompts.

Both controls use the measured RTX 5080 Windows recipe with Animagine XL
4.0, FP8, model offload, Eager, Native, a square 1024×1024 canvas, Batch 1,
28 steps and CFG 5. They apply to direct Generate and can be used one at
a time. [Card measurements](verified.md#spatial-guidance-on-animagine-xl-40)

## Refine an existing image

**Anima Refine** currently redraws a 1024×1024 gallery image at that same
size. Each variant was measured independently on an RTX 5080 with Windows,
fp8/model offload, Eager/Native and diffusers 0.42.1. Turbo uses 8 steps and
CFG 1, opening at strength 0.25; Aesthetic and 2.9B Preview use 30 steps and
CFG 4, opening at 0.125. Compare 3 offers the measured 0.125, 0.25 and 0.4
values. Other values and enlargements stay held with their reason. An unknown
GPU remains held until card discovery or loading verifies it.
At CFG 4, Aesthetic and Preview preserve the negative prompt in the pass and
its saved settings. Turbo at CFG 1 ignores it, as it does in direct generation.
These strengths can redraw details and do not promise to repair anatomy.
For Mass refine or Then refine, use scale 1 and the same measured settings.

**Crop anchor** chooses which part of a differently shaped source Refine
keeps: the center, an edge or a corner. It applies to ordinary Refine, and is
kept when loading or rerunning its settings. Inpaint and outpaint use their
own source geometry.

Open **Refine** on a gallery image. Its dialog starts from the source's prompt,
sampling settings and seed, independently of the main panel. Choose a scale
and **Strength**; lower strengths retain more of the source, higher strengths
redraw more. Start with the checkpoint's default: the same strength means
different things on different schedules. **From panel** copies the panel's
prompt pair when you want to use a revised prompt.
For a source from another checkpoint, the dialog keeps its prompt and seed
but uses the running checkpoint's sampling defaults.

**Versions** makes one, two or four passes on consecutive seeds, one image at
a time. Enter `0.05,0.1,0.2` or `0.05-0.2x0.05` in Strength for a sweep;
**Compare 3** supplies nearby values that leave enough denoising steps.
**Compare scales** (in the Size caption) runs 1×, 1.5× and 2× of the source
side by side as one contact sheet with a Size axis, leaving out any factor
past the pass's limit or the card's measured line (the button's tooltip
names them); it is held when fewer than two fit. A scale button or a typed
size goes back to one size, and a comparison is never remembered as the
scale.
Changing aspect ratio crops the source instead of stretching it. The size
guard permits up to any 2 MP preset at 2× (about 8.4 MP), but the dialog's
measured-size warning is the better guide to VRAM use.

Availability depends on the pipeline and is confirmed after loading.
Refine defaults to a Lanczos resize. On WAI v17 and RouWei, **Upscaler**
also offers opt-in **R-ESRGAN 4x+ Anime6B**: an approximately 18 MB verified
author download on first use, a tiled 4x upscale, then a Lanczos fit to the
target. Each fresh pass starts at Lanczos; Reuse carries an available
recorded choice. Closing keeps an unsent draft for that source; **Start
over** resets its choice. GAN sources are limited to 4,194,304 pixels and 4,096 px
per side. The option is unavailable for Inpaint and Outpaint. Its quality,
timing and memory on this card remain unmeasured.
Direct rendering at a larger size changes the noise shape and composition
even with the same seed. In the lightbox, **Compare with source** shows a
divider or side-by-side comparison. Deleting the source leaves its passes
in the gallery, but they can no longer be reproduced from that source; a
source in the recycle bin is named as such, and restoring it makes its
passes reproducible again.

### Tiled Refine

Open **Refine** on a 1024×1024 RGB gallery image and choose **Tiled Refine**.
It enlarges the source to 2048×2048 and redraws four overlapping regions in
order with 28 full steps, CFG 5 and strength 0.35. You can edit the prompt,
negative prompt and seed and choose how many versions to make. Each version
reports 36 denoising steps across the four regions and saves one image.

The option requires Animagine XL 4.0 with its pinned checkpoint revision,
FP8, model offload, Eager/Native and diffusers 0.42.1 on a Windows RTX 5080
using CUDA 0. With that configuration AuraDream loads the pinned revision
when available. The button gives the reason whenever the option is held.
The redraw can change fine details or leave visible bands or joins. Use
**Compare with source** to inspect the result.

Keep the original source to use **Reuse**, **More seeds** or **Finish run**.
The pass records both its original source and the prepared canvas proof.
An unfinished version starts again from the source. Tiled Refine has no
size or strength grid, Mass refine, Then refine, or size-changing Re-render
mode. Use Reuse on a gallery result or `--from-image` in the CLI to reopen
its recorded recipe. Browser **Load settings from PNG** holds tiled recipes.

### Then refine: refine every image as it is made

**Then refine** runs a refine pass of each image right after the image is
made - the two-stage "render, then a hires pass" recipe in one press. Open
it from **Then refine: off** at the end of the Notify when done line under
Generate, tick **Refine each image as it is made** and choose Strength,
Scale and Steps (blank: each image's own), as in Mass refine. While it is
on, that line reads, for example, **Refine 1.5× · 0.4**, and the buttons read
**Generate + refine** and **Run grid + refine**. The tick starts off every
time the page loads; the scale and strength are the ones last used in Refine
on this checkpoint.

Each pass is exactly what Mass refine would make of that image: its own
prompt, negative prompt, seed, CFG, mu and LoRA, resized with Lanczos. The
images Generate makes are the same as without Then refine. The passes are
saved under a run of their own, so the Runs list shows the images and their
passes as two runs. A grid refines every cell, and its preview counts the
passes and adds their time and disk. Pause and the time budget wait for an
image's pass; Cancel during a pass keeps the image. A pass that fails keeps
its image and counts towards the job's failure rule. Finish run makes the
missing images and their passes, and a pass missing beside an image already
made. **More seeds…** of such a run refines each new image too, under the
same run of passes: its dialog's **Refine each new image** tick, on when it
opens, makes the images alone when unticked. Then refine is held, with the reason, on checkpoints without a refine pass. From the
terminal: `--then-refine-scale 1.5 [--then-refine-strength S]
[--then-refine-steps N]`.

## Inpaint part of an image

**Inpaint…** repaints only the part of a gallery image you paint over and
keeps the rest exactly. Open it from the lightbox, a card's or a result's
**✎**, or the right-click menu. It runs on the SDXL checkpoints (Animagine,
Illustrious, Kohaku, WAI, RouWei, NoobAI), the Z-Image family (Z-Image,
Z-Image Turbo, Z-Anime) and FLUX.1 (Krea dev, dev, schnell).
The button's tooltip explains when the action is unavailable. FLUX.2
[klein] and Qwen-Image are not enabled yet.

Paint the area to redraw over the picture. With the picture focused:
B brush, E eraser, `[` and `]` (or Alt+wheel) size the brush, I inverts,
Ctrl+Z and Ctrl+Shift+Z/Ctrl+Y undo and redo, and the arrow keys move the
brush with Space painting. These keys act only while the picture has focus,
so typing in the prompt never paints. **Feather** softens the mask's edge;
**Show mask** hides the overlay. **Clear** empties the mask, and Undo brings it back.
Choose **1:1** for actual pixels and **Pan** to move around the source
without adding a stroke. Return to **Brush** or **Eraser** to edit the mask.
**Fit** shows the whole image again. With focus on the picture, press
`0` for Fit, `1` for actual pixels or `H` for Pan.

The dialog starts from the source's prompt, seed and sampling settings, with
**Strength**, **Versions** and **Seed** working as in Refine; the prompt and
sampling boxes are under **Prompt and sampling**. Strength says how much of
the masked area is redrawn. It starts at the installed diffusers inpaint
class's own default (about 1 on both families), since no checkpoint author
gives one; the note under it says where the card measured that default as the
right start (WAI v17, Animagine XL 4.0 and Z-Anime). FLUX.1 starts at 0.95
because 0.6 kept the old colour under the mask in the Krea dev trial.
An RTX 5080 follow-up ran dev and schnell at 0.95 on one 1024×1024 source
per checkpoint in Windows FP8 with model offload. Feathering softened
the painted edge in those tests and left some colour blur.
[FLUX.1 measurements](verified.md#flux-devschnell-refine-inpaint-and-outpaint)

On Z-Image and FLUX.1 checkpoints the preview line also says how much noise
the pass starts at, as Refine's does. Several comma-separated values run
side by side and open as a sheet. Ctrl+Enter runs.

**Only the masked area** denoises just a box around your mask - its extent
plus **Padding** (0-256 px in steps of 8, starting at 32) - at about 1 MP,
then pastes it back. A small region of a large picture gets the
checkpoint's detail at the crop's working size. The preview gives the box
and working size, and the picture shows the box. Outside the mask nothing
changes either way. The crop is refused if its box covers the whole picture
and the picture is no larger than 1 MP.

Windows FP8 trials covered cropped outpaint on Animagine and inpaint on
Z-Anime with a 2048×2048 source and 32 px of crop padding. The follow-up
tested Krea dev, Z-Image Turbo and Z-Image on CPU-resized sources of
1536, 2048 and 2896 px square. It tried
32 px of padding at each size and 0 and 64 px at 2048×2048. Kept pixels
were exact. Several cropped results had visible joins or patches.
[First crop measurements](verified.md#only-the-masked-area) ·
[November 18 crop follow-up](verified.md#masked-area-crop-follow-up)

An inpaint always keeps the source's size. Afterwards the result is laid
over the source through the mask, so every unmasked pixel is the source's
own and a feathered edge blends. The mask is stored by its hash. The result
PNG embeds the mask so a bundle import or reindex can recover it. Reuse and
`--from-image` need the matching original source in the gallery to rerun
the pass. Keep the source PNG when you back up the result. Closing without
running keeps your strokes until the page reloads. Re-render,
More seeds and Swap tags rerun an inpaint with its mask. A Re-render at
another size refuses it (unpick it, or search `inpaint:no`), and Mass
refine drops the mask. Search `inpaint:yes`
for inpaints, `mask:<hash prefix>` for one mask's, `maskcrop:yes` for
those that ran only the masked area. Reruns keep the masked area with the
mask; one whose recorded box no longer matches its mask is refused.

On the card, an inpaint costs about what a refine pass of the same size
costs: SDXL runs the guard's 8.4 MP top with room to spare, while Z-Anime
fills the card at 2.4 MP, and FLUX.1 Krea dev runs at 1 MP near the card's
top. Lower strengths keep the masked area's old colours, so the starting
strength is the place to start. [Inpaint measurements](verified.md#inpaint)

## Detail faces and hands

Open a gallery image's right-click menu and choose **Detail faces/hands…**.
On a phone, open the image, then choose **Edit → Detail faces/hands…**.
This action currently uses supported SDXL checkpoints. Choose a detector,
read its image-domain limits, and press **Download detector** if its pinned
assets are missing. Downloads happen only at that press. **Detect regions**
runs on the CPU while the server is idle and does not load an image model.
For a cached detector, **Verify/repair detector** checks its assets and may
download changed or corrupt files again, within the stated size bound.

Review the numbered mask areas and the matching checkbox list. Each area
includes the detector's box plus its padding, with feathering inside the
marked boundary. Untick false
positives or regions you want to keep. Draw a box for a missed face or hand,
or adjust a detected box before queueing. You can draw boxes even when the
detector finds nothing. The server fixes the order shown. Overlapping
regions are kept separate, and later passes see earlier edits. The detector
finds candidate regions for you to review.
The detector's confidence is not an image-quality score.

**Prompt and sampling for these passes** opens the source's prompt pair.
Strength, Steps, CFG and Base seed apply to the detail passes; consecutive
regions use consecutive seeds. A blank Base seed draws a random one. The
main prompt, seed and references stay as they were. **Queue detail passes**
runs one whole-canvas inpaint per selected region, preserving every unmasked
source pixel. Each result is saved; the next region starts from that saved
result, and the original stays in the gallery.

Pause takes effect between regions. Cancel keeps completed passes, discards
the unfinished pass and stops the rest. A failed region stops the chain too.
Skip and automatic Finish are unavailable for a dependent detail chain;
open **Detail faces/hands…** on an image for a new review. A changed source,
checkpoint or expired review needs fresh detection before Queue.

Each saved pass keeps its source, mask, final box and detail settings in its
gallery record and PNG, including whether you drew or adjusted the box.
Rerunning an individual pass uses those saved inputs without
redetection. A picked or starred bundle includes source images and
intermediate passes only if you select those too; its masks and detail
settings travel, but an omitted source prevents replay.

CPU detection and fake-browser checks do not qualify small-region render
quality, seams, identity or anatomy on the card. That comparison remains a
separate acceptance step in the [detailer plan](maintainer/plans/plan-detailer.md).

## Outpaint an image

**Outpaint…** extends a gallery image's canvas past its edges and paints the
new area, on the same checkpoints as Inpaint. Open it from the lightbox, a
fresh result's **⬚ Outpaint…**, the right-click menu, or Reuse of an
outpainted image.

Type how far to extend each side (**Top**, **Left**, **Right**, **Bottom**),
in steps of 16 px; the frame shows the new canvas with the original in
place and the new area hatched. **+25% all round**, **to 16:9** and
**to 2:3** replace all four sides. **To shape…** picks another aspect,
and **Apply** applies it. A preset already met says so and stays held. The server
fills the new area from the source's stretched and blurred edge pixels, then
builds the mask: the new border plus a feathered **Band** reaching that far
into the original (0-256 px in steps of 8). The starting 32 joined best of
0, 32, 64 and 128, judged by eye on WAI v17, Animagine XL 4.0 and Z-Anime:
0 leaves a hard cut at the original's edge, 64 a faint double image across
the band, and 128 a plain one. You never paint it. A wider band blends the seam over
more of the original. Inward of the band, the original is kept pixel for pixel.

Strength, Versions, Seed and the prompt work as in Inpaint. The new area
starts as the server's rough fill, so expect a high strength there. The
pass runs at the source's size plus the padding, within the size guard.
**Only the masked area**, at the end of the Band row, works as in Inpaint:
it denoises just the new border and the band, plus Padding, at about 1 MP
and pastes it back, so a one-sided outpaint of a large picture runs a strip
rather than the whole canvas. The size guard stays the same.
Search `outpaint:yes` for outpaints or `inpaint:yes outpaint:no` for painted
inpaints alone. Lower strengths let the blurred fill show through.

On Windows FP8, Krea dev joined both sides cleanly on the measured
1024×1024 source extended to 16:9. The dev and schnell follow-up used the
same source size, strength 0.95 and bands of 0, 32, 64 and 128 px.
On the tested scene, dev's wider bands ghosted roof and mast details.
Schnell showed partial duplicate figures and scene mismatches.
[Outpaint measurements](verified.md#outpaint) ·
[FLUX.1 dev and schnell follow-up](verified.md#flux-devschnell-refine-inpaint-and-outpaint)

## Edit by instruction

**✎ Edit by instruction…** in a gallery image's right-click menu opens a
dialog that changes that image by a written instruction ("make it night,
keep the composition"). Reuse of an edit opens it again on its source, with
its instruction. It runs only on **FLUX.1 Kontext [dev]**, an edit-only
checkpoint listed last in **Models**. The menu item is there on every
checkpoint; elsewhere the dialog says what holds it, and **Open Models…**
opens the picker on the editor's row without switching. The instruction and
seed you typed survive that switch. Choose **Continue editing #N** to reopen
the source and review the instruction. In the lightbox, **Compare with source**
opens the comparison when the original source still matches.

The whole picture is redrawn: there is no mask, Strength or negative
prompt, and the panel's prompt is not used. **Seed** (blank or the dice:
random), **Steps** and **Guidance** start from the server's preview of the
source, which also says the size it renders at. The line under the
instruction says what the card measured: the rest of the picture still
drifts. Ctrl+Enter runs, as **Edit** does.

Kontext loads and edits only inside the envelope the card measured: FP8,
Model offload, CUDA, Windows, Eager, diffusers 0.42.1, and square (1:1)
sources, rendered at 512x512. Another quantization or offload is held in
Models with its reason, and a source of another aspect is held in the
dialog with its reason; nothing is quietly moved to the measured choice.
Generate is held on the editor, which has no text-to-image call.

The envelope follows the diffusers the app installs, 0.42.1, which the
card re-measured with Kontext on 2026-11-10 (pixel-identical to the 0.40.0
it was first measured on). Any other diffusers is held with a reason naming
both versions, for example "diffusers 0.40.0 (only 0.42.1 was) is not
measured".

An edit keeps its source, and a proof of the source's pixels, on its row
and in its PNG. Each queued edit proves its source again as it starts: a
source binned, deleted or changed meanwhile fails that edit with the
reason. **More seeds…** of an edit makes new seeds of the same instruction
on the same source, with no time estimate. Re-render refuses an edit (use
More seeds or Reuse), Swap tags leaves it out, Finish run is held, and Mass
refine leaves it out as a pass unless **Skip refine passes** is unticked.
Search `edit:yes` for edits, `edit:no` for everything else.

The November 18 real-server browser trial ran Edit, More seeds,
cancellation, recovery and Unload on the RTX 5080. A fresh process
reproduced the same output pixels for the fixed source and seed. The
source was a synthetic scene, and broader visual acceptance remains open.
The trial for larger square outputs and wider source aspects completed
fake-browser rehearsals. Its card trial stopped at preflight before
starting a server or loading weights.
[Released recipe trial](verified.md#kontext-real-server-and-browser-acceptance-2026-11-18) ·
[Larger candidate preflight](verified.md#larger-kontext-browser-trial-admission-2026-11-20)

## Sweep settings with Grid search

Blank axes use the main panel's value; populated axes cross with one another.
The preview shows resolved prompts, image count, existing cells and, when
previous renders provide measurements, time and disk estimates.
Changing the grid clears the previous totals. Review the updated count before
pressing **Run grid** or Ctrl+Enter.

| Axis | Syntax | Example |
| --- | --- | --- |
| Steps, CFG | Single value, comma list, range with optional step | `6-12x2`, `0,0.5,1` |
| Mu | The same, plus `none` for the checkpoint's default shift | `none,1.15` |
| Seeds | Count of consecutive seeds crossed with all settings | `4` |
| Seed list | Explicit seeds instead of Seeds and the panel's Seed | `4471,8823`, `100-103` |
| LoRA weight | Numeric axis with an adapter selected | `0-1x0.25` |
| Sizes | Width x height pairs, separated by commas | `1024x1024, 768x1024` |
| Budget | Minutes before starting no further cell | `420` |

A range without a step counts in ones; write `0.8-1.2x0.1` for decimals.
Mu `none` preserves the checkpoint's schedule, including any fixed shift;
it differs from explicit `0`. Unavailable controls stay unavailable in grids.
Each axis is limited to 64 values and the default whole-grid limit is 1,024
images. Review warnings about duplicate effective settings before running.

Prompt variables use `{name}` placeholders and pipe-separated values:

```text
Prompt: {size} dog sitting on {ground}

size = big | small | none
ground = grass | dirt
```

This makes six prompts. `none` removes that fragment; commas remain part of
a value. On a Danbooru-tag checkpoint the box suggests tags for the value
you are typing, as the prompt box does. Unused variables and placeholders
without values are refused, as is a value naming another variable
(`hat = {size} hat`): values are filled in once, so its braces would reach
the model.
The preview counts each resolved prompt's tokens per text encoder, as Check
counts the prompt box, on the listing's last line. Where a value carries a
prompt past what an encoder reads, a warning names the encoder and the value
(or the prompts) that lose their end.
To keep a block of variables for another day, save it as a Grid variables
snippet under **Examples > Personal snippets…**.
The default **Cross all values** tries every combination. **One choice per
image** instead draws one value for each variable from the image's seed,
keeping those choices across the numeric axes. With Batch above one, those
images run separately and are saved as batches of one. Fix Seed or use Seed
list to repeat the same choices; with neither set, the preview labels its
prompts as examples and Run grid chooses another base. The terminal option
is `--grid-prompt-mode random` alongside `--grid-prompt`.

Use **Run grid** to substitute variables, not Generate. Seeds are the outer
loop: each seed is tried across all settings before moving to the next.

To continue, restore the same grid, size, checkpoint, quantizer and starting
seed, then tick **Resume**. A Seed list needs no separate starting seed.
The panel's **Resume** tick skips settings the gallery already holds,
including matching images from other jobs and live queued work. An entirely
completed grid is refused. A hand-built Resume still needs the original
prompt, axes and base seed in the panel.

Sizes cross with the other axes and keep each image's seed. **+ panel size**
beside the Sizes label adds the panel's current width x height to the box
(once: a size already listed is not added twice). Each size must
meet the usual bounds; a larger canvas never borrows another size's timing
estimate. The run and contact sheet show its distinct sizes.

**Finish run** on a finish line, last-run banner or run sheet uses the
server's stored cells instead. It works after a tab reload or server restart,
including stopped Repeat/comparison jobs and runs that made no image. Your
current composer stays as it is. The last-run banner and the run sheet's
line also say its counts as text ("Finish run: 3 missing cells" on the
banner, on a line of its own above its buttons, "Checking Finish run…" until
the server answers). Its preview states missing images/cells,
redraws of permanently deleted successful cells, and the original budget.
Binned images count as present. Model/quantization changes, unreadable older
cells, missing sources/masks/LoRAs and already queued work give a held reason.
Older/imported runs without stored cells still use the panel's Resume tick.

Budget includes loading and queued waiting, but not time spent paused; a
cell started before expiry finishes. Saved images remain after cancellation,
a failure or a restart. Finish uses the same budget again and pins the
checked missing set before queueing it. It never adds new seeds; **More
seeds** remains the separate action for that.

## Browse, compare and keep results

Use **View** on a narrow desktop to change the thumbnail size or choose
**Fit** to see the whole frame and **Crop** to fill each tile. Wide desktops
show those controls directly.

The gallery initially shows the running checkpoint. Tick **All models** for
the rest, or **Starred** for favorites. **Runs** opens a run and its sheet.
`run:` includes all resumptions of a grid; `job:` selects one submission.
Changing the checkpoint or **All models** rereads Runs; the old list is not
offered while that new list loads. If it fails, choose **Retry loading runs**
inside the picker. A failed background refresh keeps its current runs usable
and offers the same deliberate retry. Retry leaves your search and sheet alone.
Search combines these terms with free text matching the prompt:

| Search | Matches |
| --- | --- |
| `run:ab12cd`, `job:ab12cd` | Run or submission |
| `id:412`, `id:400-420`, `seed:42` | Image ids or seed |
| `steps:6-12`, `cfg:<=1`, `tcfg:1.5` | Sampling values; `tcfg:none` means no active negative guidance |
| `cfg:1e-7`, `mu:1e-7` | Exact very small sampling values in scientific notation |
| `mu:none`, `quant:fp8`, `model:flux` | Default shift, quantization, model substring |
| `model:=circlestone-labs/Anima` | One checkpoint's whole id exactly (a leading `=` on any text key) |
| `refine:412`, `refine:none`, `strength:0.3-0.5` | Passes from a source, direct renders, strength |
| `inpaint:yes`, `outpaint:no`, `mask:3f9a` | Inpaints, outpaints, one mask's by hash prefix (`mask:none` is no inpaint) |
| `maskcrop:yes`, `maskcrop:no` | Inpaints and outpaints that ran only the masked area, or everything else (`maskcrop:no inpaint:yes` is the whole-picture inpaints) |
| `lora:ink`, `lora:none` | LoRA name substring, or images made without one (`lora:=none` is an adapter named `none`) |
| `hash:3f9a` | Identical pixels by hash prefix |
| `size:1024x768` | Width and height exactly |
| `size:portrait`, `size:landscape`, `size:square` | Taller, wider or equal stored dimensions across all resolutions |
| `size:>=1.5mp`, `size:<2mp` | Actual pixel area, with 1 MP equal to 1,000,000 pixels |
| `date:today`, `date:yesterday`, `date:2026-10-07` | A day in the server's local timezone |
| `date:2026-10-26..2026-10-28` | October 26 through 28, including both dates in the server's local timezone |
| `-blonde`, `-seed:42`, `-lora:ink` | Leaves those images out; images without the value (no LoRA, no mu) stay in, so `-lora:ink` keeps the ones without a LoRA |

Orientation values compare the stored width and height. Combine them with
prompt words or other filters, such as `size:portrait seed:42`.

A prompt word matches the start of a word, so the gallery narrows as you
type: `drag` finds "dragon" and "drag race" but not "snapdragon". Every
word must match, in any order. An excluded word is exact: `dra -drag`
keeps the dragons and leaves out "drag race". Words like AND, OR and NOT
are searched as words, and a search holding an odd double quote (`26"`)
matches the same way.

A leading `-` leaves images out: `fox -blonde` is the foxes whose prompt does
not have "blonde", and `seed:>10 -seed:12` every seed above 10 but 12. A lone
`-`, a word starting `--` (`--ar`) and a quoted `"-x"` are still prompt text.
Delete unstarred and `clear --where` take `-key:value` but refuse `-word`,
which goes through the fuzzy prompt index; on the command line write
`--where=-seed:42` when the exclusion comes first. Delete unstarred also
takes plain words, matched as the gallery matches them (`fox` takes
foxglove too); `clear --where` does not.

MP comparisons use the exact, unrounded stored pixel area. For example,
`size:>1mp` includes 1024x1024 (1.048576 MP), while `size:>=1mp` excludes
1536x640 (0.983040 MP); both dimensions belong to the nominal 1 MP preset
tier. Use `<`, `<=`, `>` or `>=` and a nonnegative number followed by `mp`.
Two terms such as `size:>=1mp size:<2mp` form an interval.

A date range needs two absolute `YYYY-MM-DD` dates in order, with no spaces
around `..`. Both dates are included; the following local midnight is excluded.
Combine it with prompt words or other filters as usual. Two separate `date:`
terms still intersect; they do not join different days into a range.

**Saved searches** in the gallery footer keeps named filters. Use current
filter copies the query, Starred and All models into its editor; Save keeps
that definition. Selecting an entry fills the editor, and **Apply to gallery**
uses its filter while retaining your picks. A name already in use offers an
explicit **Update named search** action.

If a saved-search write result is **uncertain**, your editor is kept. Use
**Reload list**, then select a saved search or choose **New** before saving
or deleting again. Reopening alone does not resolve it. You can still Apply
the valid editor filter while checking whether its saved definition changed.

**Re-render** renders the filtered images at the panel's size with their
recorded settings and skips completed or already queued cells - or, with cards picked with
**Select**, exactly those, whatever the filter ("Re-render 2 selected at
1024×1024"). A picked image moved to the recycle bin or deleted since is
left out and named. It refuses images from another checkpoint (picked ones
by number, to unpick). Star favorites at a smaller size, filter by Starred
or pick the keepers, and choose a larger size; expect new compositions for
direct renders. Where the row has no room for both, **Delete unstarred**
gives Re-render its place while cards are picked, so a pick never moves the
gallery; Clear brings it back (once the pointer has left the gallery, where
bringing it back would move the row under it).
**Picked ▾ > Re-render picked at N MP…** (also on a picked card's
right-click menu) renders each pick again at the panel's megapixel tier,
each at its own aspect's size, and asks first with the sizes. Picks that
include an instruction edit, or an inpaint the new size would resize, are
refused with the ids to unpick.

**Sheet** lays out varying settings as rows, columns and selectors. Prompt
comparison versions take the rows; refine sweeps include their source.
**Fill width** enlarges cells, **Export PNG** saves the current sheet with
labels and settings, and **Export all** includes every pinned slice, splitting
large exports. For a prompt comparison, use its `job:` scope so version labels
retain their meaning. Star images directly on the sheet or in the lightbox.
While a star change is waiting, that image's Star and overlapping **Star
picked/Unstar picked** actions ask you to wait. Other images and the Picked
menu's Compare, Bin and Seeds actions remain available. After the change
finishes, you can deliberately star or unstar it again.

In the lightbox, **PNG** beside the zoom controls (aria-label "Download
full-size PNG") saves the full-size PNG with its settings intact, named by image
id, short model name and seed. **Lineage** beside the close button opens the
image's derivation tree; see [Lineage tree](#lineage-tree).

The Created row also gives the most GPU memory the render held, such as
"3.89 GiB peak", with the reserved figure in its tooltip. Images made
together in one batch share their batch's number ("peak of its batch").
It is what PyTorch itself allocated, not the whole card: the desktop, the
driver and any spill into shared system memory are not counted, so a
number close to 16 GB is no proof the render fitted. Images made before
this was recorded, or without a GPU, show no number.

**Select** (after **Picked ▾** in the row under the search box) picks cards
for an action on several images: in select mode a click picks a card,
Shift picks a range from the last card picked, and Enter still opens the
lightbox. In either mode Space picks or unpicks the focused card and
Shift+Space adds the range. Without Select, a plain click opens the large image without changing
the picks. Ctrl+click (Cmd+click) picks or unpicks one card; Ctrl+Shift+click
(Cmd+Shift+click) adds the range from the last card toggled. Shift+click alone
replaces the picks with that range. The selection survives searches, filters and paging; its count
says how many picked images the current view does not show. **Review picked**
shows their thumbnails and IDs in pick order. Remove individual picks there
and close the review to return to the same search and filters. **Clear** or
Esc empties it, and a second Esc leaves select mode. Pick exactly two images, then choose **Picked > Compare picked** (also in
the picked-card context menu). Matching aspect ratios are required; their
checkpoints or pixel sizes may differ. The first picked image stays left;
Swipe/Side by side, zoom, divider keys and arrows work on the pair. Labels
show recorded settings that differ and prompt changes. Refine and Cancel
restore the pair unless a member was binned/deleted in the meantime.

**Picked → Blind comparison…** opens a shuffled A/B pair with the prompts
and settings hidden. For two variants rendered across seeds, pick the
results or open their contact sheet and choose **Blind comparison…**.
AuraDream pairs by exact seed and lists unmatched seeds. Zoom and pan both
images together, choose A, B or Tie, then **Reveal** to read the settings,
inline prompt/negative diff and preference totals.

**Visual Prompt Diff** highlights added and removed words or comma tags using a
bounded LCS diff (capped at 400 differing tokens between the first and last
match; structured XML/JSON prompts diff by words). It appears inline in
lightbox comparisons, in blind comparisons after **Reveal**, in keyboard triage
when comparing against the Best anchor, and as `+`/`−` count badges (with
hover tooltip) on contact-sheet prompt and negative-prompt axis headers.

### Keyboard triage

Press **Triage** in the gallery head, or **T** outside fields, menus and
dialogs, to review loaded live gallery images quickly in a modal dialog.
**Fit** (`0`) and **1:1** (`1`) control zoom; **← Prev** (`←`) steps back.
**Keep** (`F`/`K`) stars the image and advances, **Skip** (`Space`/`→`)
advances without changing it, and **Bin** (`X`/`Del`) moves it to the recycle
bin without confirming and advances. **Set Best** (`B`) pins the current image
as an anchor, **Compare Best** (`C`) toggles a side-by-side comparison against
it with an inline prompt diff, and **Undo** (`Z`) reverses the last triage
action (restoring a binned image or prior star state). **Load more** fetches the
next gallery page when available. When you finish, the summary offers **Show
starred**, **View bin**, **Restart remaining** and **Close**. On a phone,
**Triage** moves into **Filters**; on tablet portrait (`700px–900px` coarse
pointer) the toolbar button is hidden to keep the two-row header compact, though
**T** still works with a hardware keyboard.

### Lineage tree

Press **Lineage** in the lightbox header or **Lineage tree…** in an image's
right-click menu to inspect its derivation graph (served by
`GET /api/images/{id}/lineage`, including binned rows). The dialog shows
ancestors, descendants and same-run batch-mates across `refine`, `inpaint`,
`outpaint`, `tiled_refine`, `edit`, `detailer`, `reference` and `controlnet`
edges, capped at 120 nodes and 24 same-run batch-mates with status notes when a
graph is truncated or references a missing image. Select a node to open it in
the lightbox or compare it directly against the focus image.

**Picked → Seeds to grid**
opens the grid and fills its Seed list with distinct picked seeds, in picked
order. Other axes and composer fields stay as they are. Unsafe browser
numbers are held with a reason; the normal server preview reports grid
limits and Batch duplicates. It never trims your picked list. Deleted images, and
images moved to the recycle bin, leave the selection on their own.

**Ctrl/Cmd+A** from a card or the Select button, whether or not Select is
on, adds every loaded card up to the selection cap. Picks hidden by another filter stay
picked; unloaded results are not fetched. In the bin it adds only bin cards.

**Pick this run** on a live card's right-click menu adds the images of the
run that made it - every checkpoint's, whatever the search or Starred shows -
to the picks, up to the selection cap; the note says how many it added of the
run's total. Its tooltip names that scope and the cap. Picks made under
other filters stay. It is held, with the
reason, on an image from before runs were grouped. If the picks are cleared
or replaced, or the recycle bin opened, before the server answers, nothing is
added.

**Picked ▾** (between **Clear** and **Select**; just ▾, with Clear a ✕,
where the row is narrow) is a menu for the picked cards: **Star picked**
and **Unstar picked** star or unstar all of them at once, and **Bin
picked** moves them to the recycle bin at once, as a card's ⌦ does - the
note it leaves has **Restore** for all of them. It is held, with the
reason, while nothing is picked and in the recycle bin. F still stars only
the card it is pressed on, in select mode too. There is no sheet of the
picked cards: a sheet lays out what the search box finds, and a run's
`run:` or `job:` search is the way to one.

**Swap tags…** (beside **Select**) runs the selected images again - or,
with nothing selected, what the filter matches - with some tags swapped:
each row finds comma-separated tags and puts its replacement where the
first of them sat (an empty replacement removes them), in the prompt or the
negative prompt. Case, spacing, underscores and a weight wrapping the
whole tag do not matter, and the replacement keeps the tag's underscores
and weight. Inside a prose prompt a single tag also matches as a phrase.
An image has to have every tag of every row; the dialog lists, per image,
what it would run (the swap marked, and what it takes out struck through
under it) or why it is left out - a missing tag,
already rendered, already queued, a deleted source or LoRA, the same as another image.
Each image keeps its own seed, size and settings; one job is queued per
size. A listed row notes when it is an inpaint or outpaint, and when only
its masked area runs; an instruction edit is left out with its reason.
On a Danbooru-tag checkpoint the Find and Replace boxes suggest tags as the
prompt box does, and a replacement or added tag the index does not know is
named under the rows and outlined in amber once you move on from it - a
warning only: **Queue** still puts it in.

**Refine…** (beside **Swap tags…**) runs a refine pass of each selected
image - or, with nothing selected, of what the filter matches - from its
own pixels, at one strength and one scale; each keeps its own prompt,
negative prompt, seed, CFG, mu and LoRA, and Steps left blank keeps each
image's own. It opens at the scale last run, lowered where the largest
image would go past what fits on the card, and lists per image the pass it
makes or why it is left out: a refine pass itself (untick **Skip refine
passes** to refine those again), another checkpoint's (tick **Include
other checkpoints**: they take this checkpoint's steps, CFG and mu), too
large at this scale, no step left at this strength, a missing file or
LoRA, already refined, or this pass already queued. One job is queued per size.
A listed row notes when it is an inpaint, outpaint, masked-area pass or
edit, and that the new pass refines it whole as an ordinary image, its mask
not used.

**More seeds…** (beside **Refine…**) makes more images of each batch the
selection holds - or, with nothing selected, of each batch the filter
matches. A batch is the images of one run that differ only in their
seed - one cell of a grid - so picking one image of a Batch 4 takes all
four, and picking two of them still asks for one set more. Type how many
more each batch gets (4 to start, then the number last queued); where that
number times the batches is more than one press may queue (1024), the
dialog opens saying so, for a smaller number. Each new
image keeps the batch's prompt, size and settings, takes the next seed
after the batch's highest - stepping over any seed already made or still
queued at those settings - and runs at the Batch the batch was made with;
images from before the Batch was recorded run at the panel's **Batch**,
and a Batch too large for the size runs fewer at a time. The dialog lists
each batch's seeds now and the seeds it will get, or why it gets none
(another checkpoint's, a deleted refine source or LoRA), and notes a batch
that is an inpaint, outpaint, masked-area pass or edit. One job is
queued per run, and the new images join it: the **Runs** list, `run:` and
the run's sheet show them as one set. The same dialog opens where a run
ends, on that run's images rather than the selection; see
[Continue a run](#continue-a-run).

### Continue a run

"Continue a run" is one of two things, and each button names which:

- **Finish run** renders missing stored cells, including work a Repeat,
  comparison or grid did not reach. It is on finish lines, the last-run
  banner and run sheets. Reload/restart and an unrelated composer do not
  change its definition. Its preview names missing work, deleted successful
  cells to redraw, original budget and holds. Binned or queued cells are
  not duplicated. Finish needs the original cell plan. An image bundle
  restores saved outputs, and an imported run can only use Finish if this
  gallery still has its plan. To recreate missing work without a plan,
  set up the original grid in the panel and review its **Resume** preview.
- **More seeds…** makes new images with the same settings and the next
  seeds, joining the run. **More seeds…** on the finished-job line (after
  **Use seed** on a plain Generate's) takes the batches that job made: a
  plain Generate, a More seeds job, or a single refine, inpaint or outpaint
  pass. **More seeds of
  this batch…** - in an image's right-click menu, beside **Reuse settings** in the
  lightbox, and as **More seeds…** beside a fresh result at 1800 px and
  wider - takes the image's batch. **More seeds of this run…** - on a
  finished grid's line after **Show sheet**, as **More seeds…** on the
  last-run line beside **Show run**, and in the run's sheet beside **Finish run** - takes every image of the run, starred or not, whatever the
  gallery's filter; its dialog leads with what it will queue ("2 more of
  each of 6 cells = 12 images · seeds 8–9 · Starred ignored"). "N more" is
  N more images of every cell, not N more seed values crossed with the
  grid.

These open at the batch's own Batch where its batches agree on one (the
footer's More seeds… keeps the number last queued from it), and Enter
queues. They are held, with the reason as their tooltip, for images in the
recycle bin, another checkpoint's images, and while the server is not
answering - all but the last-run line's, which is held only while the
server is not answering: its dialog marks the cells another checkpoint
made and queues none of them. Pause and **Resume** on a running job are a different thing:
they hold and carry on the job itself. A run's sheet ends with a line
naming the run, its image count and the checkpoint it was made on.

### Compact setup

Aspect and MP presets stay direct. Open **Custom dimensions** for W, H and
Orientation; its summary always shows the current dimensions, with size warnings
below it. **LoRA & references** contains adapter/weight and reference controls;
its summary names active or retained inputs. Restore and Reuse reveal relevant
setup, and an incomplete number reveals its field before focusing it. Closing
a group keeps every setting. Status updates preserve your chosen open state.

**Sampling** holds Steps, CFG, Mu and True CFG. Its summary always shows the
values a Generate will use, such as `28 steps · CFG 3.5 · Mu auto`:
a blank box shows the checkpoint's default, Mu shows `auto` or the
checkpoint's fixed shift, True CFG appears once you set it (marked
`(unused)` until a negative prompt is there for it to run), and a number
the box cannot read shows as `check steps` (or the field's name). This
browser remembers whether you last opened or shut it from its summary, and
it starts shut.
Reuse, Reset, Saved setups and Load settings from PNG change the values
without opening it. Only a press that needs one of its boxes opens it: an
unfinished number at Generate, Run grid or Run comparison, or **Set CFG** /
**Set True CFG** under a greyed negative prompt; that opening is not
remembered. On a phone it is the first row of **More options**.

### Keyboard and lightbox

Press **?** outside a text field, or the **Help and keyboard shortcuts** button in the
top bar, for the full list. The current context comes first; every other group
remains below it. **Escape** closes help and returns focus to where you opened
it, or the visible opener of a menu that closed. Help can be opened above a lightbox or dialog without closing it.

| Where | Keys |
| --- | --- |
| Main workspace | Ctrl/Cmd+Enter generates; inside an open Grid field runs the grid; in Refine, Inpaint, Outpaint or Edit by instruction runs that pass; in Detail faces/hands, Refine… (Mass refine), Swap tags or More seeds… queues that action. P, outside fields, menus and dialogs, goes back to the prompt box with the caret at the end, changing no text |
| Gallery | `/` focuses search outside fields, menus and dialogs. T opens keyboard triage over loaded live images. M opens More seeds for the focused image's batch without queuing; U reuses its settings, as its Reuse settings button does. Tab enters the cards; arrows/Home/End navigate, Enter opens, F stars; Space picks (in either mode), Shift+Space picks a range, Ctrl/Cmd+A adds every loaded card, Esc clears |
| Triage | F/K keeps (stars) and advances, Space/→ skips and advances, X/Delete bins and advances, B sets Best anchor, C toggles comparison with Best and prompt diff, Z undoes, ← goes back, 0 fits, 1 shows 1:1, Esc closes |
| Lightbox | Left/Right browse, F stars, X picks/unpicks this image (not in the bin or over a sheet), R opens Refine, M opens More seeds without queuing, U reuses its settings, S toggles the picked pair, or otherwise compares a pass with its source or an image with its CFG neighbour, Shift+Left/Shift+Right moves a swipe divider, PageUp/PageDown/Home/End move a focused divider by 10% or to either edge, Delete moves the image to the recycle bin (in the bin: asks to delete it permanently), Esc closes |
| Lightbox zoom | Wheel or +/− zoom, drag pans, 0 fits, 1 or double-click shows actual pixels |
| Right-click an image | A menu of its actions: Star, Reuse settings, Use seed, Use prompt (its prompt and negative prompt into their boxes, the seed and settings left as they are; Ctrl+Z or the note's Undo gives your own text back), More seeds of this batch…, Refine…, Inpaint…, Outpaint…, Detail faces/hands…, Edit by instruction… (shown when FLUX.1 Kontext [dev] is selected or the image already belongs to its lineage), reference, Show run as sheet, Pick this run (a live card), Lineage tree…, Copy prompt / seed / image, Open PNG in new tab, Move to recycle bin. On a picked card: the picks' actions. The Menu key or Shift+F10 opens it from the keyboard; Shift+right-click gives the browser's own menu |
| Contact sheet | Arrows move between populated cells; Home/End use row ends, Ctrl+Home/End the corners. Tab reaches the current cell's star; Enter/Space opens its lightbox, F stars, M opens More seeds, U reuses its settings, Delete moves the image to the recycle bin, +/− zooms, 0 resets zoom, 1 shows 1:1 |
| Prompt/tag chips | Tab/Enter accepts a suggestion after three matching characters; Alt+Left/Right reorders chips, Delete removes, Enter edits |
| Prompt replacements | Ctrl+Z restores text after Apply, Reuse settings (or a loaded PNG), Expand, Examples, Snippets or a chip edit |
| Inpaint | With the picture focused: B brush, E eraser, `[` `]` or Alt+wheel size, I invert, 0 fit, 1 actual pixels, H pan, Ctrl+Z / Ctrl+Shift+Z undo and redo, arrows move the brush, Space paints; Ctrl/Cmd+Enter runs (Outpaint, Edit by instruction and Detail faces/hands too) |
| Refine | Enter in a one-line field runs; Strength arrows step by 0.05, or 0.01 with Shift |

Settings dialogs, menus, help, Bundles and the lightbox keep Ctrl/Cmd+Enter
from generating underneath. Use the exact chord without Alt or Shift.
Queue and Bundles use their visible buttons and native Tab/Enter/Space; there
is no dedicated queue, archive or import accelerator. Image-menu key hints apply
when back on the image; Enter/Space chooses an open menu item.
Fields/selects keep editing and browser keys; discrete actions ignore held-key
repeats while navigation and zoom still repeat.

Lightbox zoom and position carry between images of the same shape, useful
for comparing a detail across seeds or settings. Its facts include source,
references and run links, plus **Use seed** and **Use these references**.
**More seeds…** beside **Reuse settings** makes more of the image's batch, the dialog
opening over the lightbox (Esc closes the dialog first); at 900 px wide or
narrower it is in the right-click menu instead.
**⌕** beside a setting (model, size, sampling, LoRA, source, seed, day, run)
adds it to the gallery search; a value of the same kind replaces the old
one. **⌕ Search for this prompt** replaces the search's text with the
prompt's words and keeps its filters and exclusions; it finds prompts containing all of
those words in any order.

On desktop, the lightbox's **Compare** controls stay collapsed behind a
**Compare** toggle until you click it or activate a comparison (`S`, **Compare
picked**, **Swipe CFG** or **Swipe steps**). When a comparison is active and
the prompts or negative prompts differ, an inline **Visual Prompt Diff** appears
under the comparison controls. **Compare CFG** in the lightbox sets the image beside another that differs
from it only in CFG: the same prompt, negative, seed, steps, size, mu, LoRA,
references and checkpoint, such as the cells of a CFG grid or two Generates
at one seed. The lower CFG is on the left (or on top), with **Swipe** or
**Side by side** as for a pass. **← Lower CFG** and **Higher CFG →** step
along the values found, and **Against** picks the other image. S turns it on
and off on any image that is not a refine pass. Where no other CFG value is
found the button is held and its tooltip says why; the gallery is searched
in its newest images, so the tooltip says when more may be further back.

**Compare steps** beside it does the same across steps: the image beside
another that differs from it only in its step count, such as the cells of a
steps grid. The fewer steps are on the left; **← Fewer steps** and **More
steps →** step along the counts found, and **Against** lists them while it
is on. A contact sheet with CFG laid out as columns or rows has **Swipe
CFG**, and one with Steps laid out has **Swipe steps**: either opens the
cell the keyboard was last on (or the first that can be compared) in the
lightbox with that swipe on, ← → stepping along that column or row.

## Generate from the terminal

The CLI uses the same backend and gallery without a browser:

```powershell
uv run python -m backend.generate "a lighthouse in fog"
uv run python -m backend.generate "a lighthouse in fog" --aspect 16:9 --mp 2 --runs 12 --seed 42
uv run python -m backend.generate "{size} dog" --grid-prompt "size = big | small | none" --grid-steps 6-12x2 --grid-seeds 4 --seed 42 --resume
uv run python -m backend.generate --from-image outputs/example.png --refine 412 --scale 1.5
uv run python -m backend.generate --help
```

`--dry-run` prints resolved settings without loading weights; `--quiet`
prints one path and seed per saved image. `--true-cfg`, `--reference 12,15`,
`--lora style.safetensors --lora-scale 0.8` and `--grid-lora-scale 0-1x0.25`
match the browser controls. `--no-mu` (mutually exclusive with `--mu`) lets the
pipeline pick its own shift. `--step-cache` selects the per-render cache recipe
(`off` by default; `fbc-005-v1` is listed in the parser but nonempty recipes
remain unavailable). Refine supports `--strength`, `--grid-strength` and
`--crop-anchor` (`center`, `top`, `bottom`, `left`, `right`, `top-left`,
`top-right`, `bottom-left` or `bottom-right`; default `center`, for ordinary
`--refine`).
For ordinary WAI/RouWei passes, `--upscaler realesrgan-x4plus-anime6b` opts
into the pinned GAN; `--upscaler lanczos` explicitly uses the default resize,
including when overriding a PNG's recorded choice. Both work via the server.
`--refine 412 --mask mask.png` inpaints: white repaints, black keeps, grey
blends, at the source's own size. `--refine 412 --outpaint 0,0,256,0` (left,
top, right, bottom) or `--outpaint 16:9` / `--outpaint +25%` outpaints, with
`--band` setting the band (default 32). Beside either, `--mask-crop 32`
denoises only the masked area with that padding.
`--from-image` restores PNG settings; explicit flags override them. Add
`--scale` explicitly to enlarge its recorded size. Quantization is not carried
over, allowing a PNG made under WSL or on a Linux server to be used on
Windows, and differences are reported.

Use `--tiled-refine 412` to select Tiled Refine from gallery image 412.
Select Animagine XL 4.0 with `--model cagliostrolab/animagine-xl-4.0
--quant fp8 --offload model` for a standalone run. `--from-image` carries
the tiled recipe and requires the original gallery source to match its
recorded proofs. Use `--batch` or `--runs` for additional images. With
`--via-server`, select the same checkpoint and loader in Models first.

Without `--via-server`, the CLI loads its own weights. It first probes the
configured server and stops if it is ready, loading or times out; use
`--via-server` or unload the server model first.
`--ignore-server` overrides this advisory check, which cannot see a server
across the Windows/WSL boundary or on another machine. The CLI holds
the PC awake (`systemd-inhibit` on Linux, a power request on Windows) from its load to its last cell, unless
`AURADREAM_KEEP_AWAKE=false`; under `--via-server` the server holds it. Ctrl+C cancels cooperatively and preserves
saved images. Exit codes: 0 complete, 130 cancelled, 2 bad arguments, 1 failed
load or skipped cells, 4 server holding the GPU. Failed cells are reported
and skipped; repeated failures stop the run. If another AuraDream
process holds the gallery (a bundle export, say) when an image is ready, the
CLI says once that it is still waiting to save and keeps the image until the
gallery is free; a second Ctrl+C ends it. A full disk is held the same
way: the CLI says once that the disk is full and the image is held in
memory, then tries the save again every few seconds, so freeing space is
enough to carry on. Ctrl+C stops instead, without that image (exit 130);
`--resume` renders it again, except a Then refine pass whose base image
was saved: refine that image yourself.

Redirected CLI output is UTF-8. In Windows PowerShell, set
`[Console]::OutputEncoding = [Text.Encoding]::UTF8` before using `>` or `|`
to preserve non-ASCII prompts.

### Scripting the running server

Keep the browser server open and queue scripts through it:

```powershell
uv run python -m backend.generate "a fox" --via-server --seed 42 -q
uv run python -m backend.generate "a fox" --via-server --seed 42 --grid-steps 20,30 --grid-seeds 4 --resume
```

The address comes from `AURADREAM_HOST` and `AURADREAM_PORT`,
defaulting to `http://127.0.0.1:7860`. The client maps `0.0.0.0` and `::`
to `127.0.0.1`. In the client's environment, `AURADREAM_SSL_CERTFILE`
selects HTTPS. To trust a private CA on that client, see the
[HTTPS setup recipe](setup.md#https-for-a-phone).

The server supplies defaults and normalizes requests. Explicit model,
quantization and offload flags or environment values must match its current
choices. Select them in Models first. Each submission pins the model
revision. Nothing loads weights locally or switches the server.
`--quiet` prints the full server PNG URL and seed for each saved image.
Ctrl+C cancels only this invocation's job and waits for its step boundary;
a second Ctrl+C stops waiting. An unconfirmed submission is never retried
automatically: inspect the reported jobs URL before submitting again.

Grid, Resume, budget, gallery references, Refine, mask upload and Outpaint
use the public routes and the server's source provenance checks. PNG-carried
grid/comparison labels cannot pass through these generation routes and are
refused; define a new grid or use the direct CLI for those records.
`--dry-run` and `--ignore-server` are alternatives to `--via-server`.
The API explorer is at `/docs`, with its schema at `/openapi.json` on the
same server. Successful completion exits 0; cancellation (including an incomplete budget
stop) exits 130, bad arguments/refusals 2, and runtime failures 1. Saved
images remain available.

Without a passcode these routes ask for nothing. To reach the server from
another machine, set `AURADREAM_HOST` and name the address the browser uses
in `AURADREAM_ALLOWED_HOSTS`, but only on a network you trust: anyone who
can reach it can read and delete the gallery, import bundles and make the
machine download checkpoints with its Hugging Face token.

Set `AURADREAM_PASSCODE` in the environment with 8–256 characters. The
server asks for it when `AURADREAM_HOST` or a name in
`AURADREAM_ALLOWED_HOSTS` reaches beyond loopback. This includes the
server PC's browser and a proxy on the same machine. When signed out,
`/` serves the sign-in page with HTTP 200. The manifest and its icons
remain available. Gallery files, protected API routes and job streams
return 401.

The session lasts thirty days across restarts. Opening the page or using
an open tab refreshes the session when its cookie is over a day old. Timed
checks and job streams leave expiry as it was. **Sign out** is in the
Models panel. If the session ends while the page is open, the top bar
says "signed out" with a **Sign in** button and keeps your draft.
Scripted callers send `Authorization: Bearer <passcode>`.
`generate --via-server`, the doctor and
the Linux scripts read it from `AURADREAM_PASSCODE` in their own
environment. After five wrong passcodes in a row each further try, a right
one too, waits out a lock of up to a minute; signed-in browsers are not
affected.

What the passcode is worth over plain http:

- The passcode, its cookie and every prompt and image cross the network
  unencrypted. Anyone who can capture that network's traffic reads all of
  it and can sign in afterwards.
- So it keeps out people who can merely reach the address: the household, a
  guest on the Wi-Fi. It is not protection on a network that is not
  trusted, and never a reason to forward the port to the internet.
- HTTPS encrypts that traffic; use the [HTTPS recipe](setup.md#https-for-a-phone)
  or a trusted VPN.
- Do not reuse a password from anywhere else: it sits in plain text in the
  environment file and the process's environment.
- There is one passcode and no accounts. Changing it and restarting signs
  every device out.

Behind a proxy, list its public hostname in `AURADREAM_ALLOWED_HOSTS`
and its exact origin in `AURADREAM_ALLOWED_ORIGINS` (for example,
`https://dream.home.arpa`). A proxy on 443 can then forward to loopback
7860. Other hosts and origins remain refused; origins contain no path or
wildcard. Direct TLS instead uses `AURADREAM_SSL_CERTFILE` and
`AURADREAM_SSL_KEYFILE` together. The [setup recipe](setup.md#https-for-a-phone)
covers certificates and client trust. At start-up the server logs a warning whenever it binds to anything
other than loopback with no passcode, and with one, a line saying it is
asked and what plain http leaves readable. Every response says the page may be framed only by
itself (`Content-Security-Policy: frame-ancestors 'self'`) and that a file's
type is not to be guessed (`X-Content-Type-Options: nosniff`), so another
site cannot show the page inside its own and steer clicks into it; a proxy
in front should pass both headers through.

### Keep the PC awake

The server holds the PC awake while it is busy, so a PC that sleeps when
idle does not do so in the middle of a load or a render driven from a phone
or another machine. On Linux the hold is `systemd-inhibit`'s (a block on
sleep and idle, named `AuraDream` in `systemd-inhibit --list`). On Windows
it is a power request: Windows is asked not to sleep on its idle timer, and
nothing else. The display may still turn off, a sleep you ask for (the Start
menu, the power button, closing a lid) still happens, and no power setting
is changed; `powercfg /requests`, from an administrator's prompt, lists the
request under SYSTEM with its reason while it is held. It holds while a job is queued or running, a model loads or a
switch is under way, something holds the card, a gallery bundle operation
runs, or the model's or the critic's download is still working (a download
outlives a cancelled request, and holds until it ends). It also holds for
`AURADREAM_KEEP_AWAKE_IDLE_MINUTES` (default 20) after the last request
someone made: a page load or an API call. The page's own timed requests are
not one - the status poll, the bundle dialog's and automatic backup's status
reads, the job streams and listings, an inpaint's mask keep-alive, the
Models panel's own retries after a failed read, and its files and
thumbnails - so a tab left open on an idle server lets the PC
sleep after the idle minutes. `0` holds only while busy;
`AURADREAM_KEEP_AWAKE=false` holds nothing. On Linux without
`systemd-inhibit`, or on any other system, nothing is held.

Under WSL (`wsl/serve.sh`) the PC that sleeps is Windows, and
`systemd-inhibit` would hold only the Linux VM, so it is never used there:
the server asks Windows for the same power request through WSL interop, by
running Windows' own `powershell.exe`, which holds it until the server lets
go or stops (`powercfg /requests` lists it under SYSTEM). With interop
turned off, nothing can reach Windows: nothing is held, the status says so
in `detail`, and the doctor warns.

`GET /api/status` reports it as `keep_awake`, from the last check (the poll
starts no process): `kind` (`systemd-inhibit`, `power-request` on Windows,
`wsl-power-request` under WSL, `none` where nothing can be held, or `off`),
`holding`, `wanted` (there is a
reason to hold), `reasons` (such as `in use (a request in the last 20
minutes)` or the job's), `detail` (why the last hold was refused, until one
works, or why nothing can be held under WSL) and `idle_minutes`. A hold that polkit or Windows refuses is `wanted`
but not `holding`, is logged once and is tried again every five minutes. The
doctor's **Keep awake** row tries the same hold and lets go at once: on
Linux it prints a polkit rule that allows a refused one, on Windows and
under WSL it gives Windows' own words, and under WSL without interop it
warns that nothing can keep the PC awake. Waking a suspended PC from the
network is outside AuraDream.

To release the image model automatically after use, set
`AURADREAM_IDLE_UNLOAD_MINUTES` to a whole number of minutes and restart
(default `0`, off). Timed page polls do not count as use. Jobs, loading,
prompt work, bundles and model requests finish first, followed by a full
idle interval. The page says when it released the model; Generate or Load
loads it again. It uses the same activity clock even with keep-awake off.
This gives back model resources, without promising that the process's RAM
returns to its startup size.

The Windows hold has been tried only as a call that Windows accepted and
released (2026-11-10); that the PC then stays awake past its sleep timer
has not been measured. The WSL hold has been tried the same way from WSL 2
(2026-11-12): accepted, then let go when released and when its WSL process
was killed. Both holds have been read in `powercfg /requests` (2026-11-14):
under SYSTEM, "AuraDream is in use" by `python.exe` for the Windows server
and by `powershell.exe` for the WSL one, gone once the server was no longer
busy.

A page opened by a LAN address over plain `http` is not a secure context, so
the context menu's copy items and **Notify when done** are held there with
their reasons. Encrypted automatic backups and backup cleanup are Windows
only; unencrypted automatic backups use the ordinary bundle path on Linux
(not run there yet).

## Review starred rates

```powershell
uv run python -m backend.stats
uv run python -m backend.stats --run ab12cd --by steps,cfg,prompt --min 3
uv run python -m backend.stats --job ab12cd --by variant --min 4
uv run python -m backend.stats --where "model:turbo steps:>=8"
```

The default scope is the newest run. `--where TERMS` accepts `key:value` terms
in the gallery's own search grammar (mutually exclusive with `--run`, `--job`
and `--all`). Rates compare made versus starred,
excluding groups below `--min` (default 5). An untouched run is 0% starred,
not evidence of rejection. `--all` covers the gallery but mixes prompts and
conditions, so its results are only indicative. Use `--job` for comparisons;
if labels have different meanings across jobs, narrow the scope or group by
`variant,prompt`.

## Gallery bundles

Press **Bundles…** in the row under the search box (before **Import image…**)
to open the
Gallery bundles dialog. Its counts cover the
entire gallery: every checkpoint, every favourite and the recycle bin,
regardless of the current search or filters; the preview says how many of
the records are in the recycle bin.

**Back up (keep gallery)** saves and verifies a bundle and leaves the
gallery exactly as it was: no count to type, nothing removed. Choose what it
holds under **Bundle**:

- **Entire gallery**: everything Bundle & clear would take (below).
- **Picked (N)**: the cards picked with **Select**, whatever the search or
  filter. Picks made before opening the recycle bin still count while it is
  shown. A picked image binned or deleted since is left out, and the result
  says how many were.
- **Starred (N)**: the starred images of every checkpoint, outside the
  recycle bin (up to the grid limit, 1024 by default).

A picked or starred bundle holds those images, their thumbnails and their
gallery records only: no other prompt travels in it, which makes it the way
to give someone ten images with their settings. A refine source or a
reference image travels only when it is chosen too; the result counts the
links that point outside the bundle, and an import of it says the same and
leaves those links empty.

To move the whole gallery out, keep **Entire gallery**. An archive restores
saved images but does not store the cell plans that **Finish run** uses.
Choose **Review unfinished work** before clearing to check which runs you
want to finish first. When ready, type the displayed record count and press
**Bundle & clear gallery**. The receipt beside the action includes **Download**.
To protect the bundle, enter a password twice first: the bundle is
then saved as an encrypted `.ldbundle` file that only AuraDream can
open (file names included). The password is not saved anywhere and cannot be
recovered, and the gallery is cleared after export, so keep it safe. Finish or cancel generation first; loading and other gallery work
must also finish before this operation can start.
Bin, Restore and delete actions on this page wait until the clear's result
has finished updating the page, even if you close the dialog. If its outcome
cannot be confirmed, those actions and new bundle starts stay held. Let any
server operation finish, inspect the gallery and saved bundles, keep any
unsent draft, then manually reload the page. Reloading does not cancel the
server operation or prove the clear never ran; avoid repeating it as a check.

The server saves the bundle (a ZIP, or with a password an encrypted
`.ldbundle`) in `bundles/` beside its gallery database (or in
`AURADREAM_BUNDLES_DIR` when set), reads it back and
checks every file against its checksum (decrypting and authenticating every
part of a protected bundle), and only then removes the original PNGs and
thumbnails. The old database is replaced with a compact empty gallery, ready
for new images. The bundle includes the database, full-size PNGs, thumbnails
and unindexed PNGs; generation settings, favourites, timings and image
relationships are retained, and images in the recycle bin come back in it.
Before uninstalling or deleting the project folder, **Download** the bundle
or copy it outside that folder. A saved bundle inside `bundles/` would be
deleted along with the app.
Model weights, LoRAs and browser preferences are not part of a gallery
bundle.

The dialog lists saved bundles newest first and shows the date and size.
Choose **Browse** beside a filename to verify that archive and see its
images. For a **Protected** archive, fill in **Import password** first.
Search by part of a prompt or run ID, select **Starred**, or open a thumbnail
to inspect its saved generation settings. The view includes records that
were in the recycle bin when archived. To bring back one image, open its
thumbnail and choose **Restore**. The preview lists its source images,
references and masks, and says which are in the archive, already present
locally or unavailable. Tick the archived images you also want to bring back.
The restore carries available masks with their passes when the required
sources are included. A source or reference left out can prevent the exact
pass from being replayed. Images retain their recycle-bin state.
The result shows the image's local ID, which may differ from its archive ID.
Restore uses the verified view for a protected bundle, so you enter its
password when opening Browse. To merge the entire archive, choose **Import**
in the saved list and supply the password again if needed.

Views expire after ten minutes without a read, or when the server restarts.
The server can hold two views at once. Browsing supports catalogues up to
64 MiB and archived images up to 33,554,432 pixels each.
**Download** and **Import** remain available for larger archives.
You can also choose a bundle file from your computer and import it. Saved
bundles marked **Protected**, and selected `.ldbundle` files, need the
password under **Import password**; a wrong password is
refused before a selected file is uploaded. Import
merges into the current gallery, keeps existing images, remaps source-image
links, and skips images already present (an image already present keeps
this gallery's star and recycle-bin state). An image the gallery still lists
but whose file is gone is restored from the bundle when the bundle holds that
same picture. Different files using the same name
are refused before changing the gallery. Source images the bundle does not
hold cannot be linked; the result counts those links, which are left empty.

**Delete** on a saved bundle's row removes that one file from the server
after a question naming it and its size, like Empty bin: it cannot be
undone, and a bundle the gallery was cleared into may be the only copy of
those images. The gallery itself is not changed. Each file is deleted on
its own; nothing deletes saved bundles automatically or several at once.
The delete waits, with the row kept and the reason in the status line,
while that file is being downloaded or imported, while a bundle
operation is running, or, on Windows, while another program holds it
open. A copy the automatic startup backup still counts is left to its own
retention: that row's Delete is held and says so, and every row's is held
while the backup's receipts cannot be read. A file the server has no
permission to delete is refused in those words.

After import, **Show new gallery images** opens the newly added live rows;
**Show new images in bin** opens additions that were binned when bundled.
These actions clear old search, Starred and model filters. No new rows means
no navigation action, even when missing files of known rows were restored.

Keep the server running until the operation finishes; closing the dialog or
browser does not cancel it. **Cancel upload** stops a selected file only
while it is still being sent (so does closing the tab then); nothing is
imported and the partial upload is removed. Once the upload has arrived the
import is the server's to finish. If another AuraDream process (such as
a running `reindex`) is using the gallery, the operation fails at once and
can be retried when it ends. Creating and importing a bundle need free space
for the archive and staged files: the bundle on its configured drive, database
working copies on the database's drive, uploads and unpacked images in `.auradream-staging`
on the images' drive. An export without room for every file it would copy
(the images, the database and its working copies) is refused before it
writes anything. If an image is locked or files change during
export, the verified bundle remains available and the dialog lists what was
not cleared. The status line shows the current step and how far it has got. Review that result before removing anything by hand.
A gallery image whose PNG is missing from disk stops the counts: the line
names it as `#N` with its file name, and **Show #N** closes the dialog and
searches the gallery (or the recycle bin) for it. Put the file back, or
move the image to the recycle bin and delete it permanently there. A
`.part` file in the images folder is an image still being written: try
again when the render finishes. One left by a crash or a power cut is
settled an hour after it was written, at the next server start or dialog
refresh: put in place when it is an image the gallery already lists,
removed otherwise. Windows, WSL and a native Linux server each have their
own: the saved-bundle directory belongs to the server environment whose
gallery is open.

To move saved bundles to another drive, stop the server, copy the existing
archives to a real directory outside `outputs/`, and compare their SHA-256
hashes before removing the originals. Set `AURADREAM_BUNDLES_DIR` to
that directory before restarting; the dialog shows the configured location.
This moves only archive storage: the gallery database, generated images and
import staging keep their existing locations. Symbolic links and junctions
are refused. Include the new location in any backup scope that previously
covered the old `bundles/` directory.

For example, in PowerShell, persist the Windows setting and also apply it to
the current terminal before starting the server:

```powershell
[Environment]::SetEnvironmentVariable('AURADREAM_BUNDLES_DIR', 'D:\AuraDream\bundles', 'User')
$env:AURADREAM_BUNDLES_DIR = 'D:\AuraDream\bundles'
auradream
```

Existing terminals inherit their old environment; open a new terminal or set
the variable there too. WSL can use its own Linux path via an explicit export;
a Linux service takes it in its environment file
(`~/.config/auradream/auradream.env`), as an absolute path.

Automatic backups are off by default and stay so: Matt declined unattended
backups on 2026-10-29
([plan](maintainer/plans/plan-automatic-backups.md#matts-choices-for-unattended-backups)).
Manual and password-protected bundles are unchanged. The dialog therefore
does not show the **Automatic startup backup** section unless this gallery
already has something saved for it: a settings file (enabled, off again
after being saved, or needing repair), an offline credential profile from
`tools/backup_credential.py setup`, an installed shared archive mode or a
pending cleanup - so anything already configured stays in sight. To reach
it deliberately before anything is saved, open the page with
`?automatic-backup` after the address (for example
`http://127.0.0.1:7860/?automatic-backup`); once settings are saved there
it shows on every later opening. While hidden, opening Bundles reads only
the server's cached status, which touches no file, to decide.

## Clear or recover a gallery

Deleting an image in the browser - a card's **⌦**, a result's **Delete**,
the lightbox's **Delete** or its Delete key - moves it to the **recycle
bin** without asking. The note it leaves ("Moved #12 to the recycle bin.")
has a **Restore** button; deletes in a row gather into one note. Nothing
leaves the disk until the bin is emptied. While an image is in the bin it
is left out of the gallery, the runs list, search results, `stats` and
every action on several images; it cannot be starred, used as a reference
or refined from, and a queued job that uses it fails that image. A starred
image keeps its star in the bin and gets it back when restored, but while
binned it does not protect the images it was made from.

**Bin** (in the footer row, between **More seeds…** and **Bundles…**) shows
how many images the bin holds and opens it: every checkpoint's binned
images, newest first, narrowed by the search box. Each card offers
**Restore** and **Delete permanently**, which asks first; **Restore picked**
restores the cards picked with **Select** in the bin; cards picked in the
gallery are kept aside and picked again when you leave it.
**Delete picked permanently** confirms and deletes only those bin picks.
If a pick was restored, deleted elsewhere or changed while confirming,
nothing in the requested set is deleted; review the picks and try again.
While a single-image or picked Bin, Restore or permanent delete is underway
on this page, another of those actions on the same images waits. Its tooltip
says why; a held Restore note keeps its button and announces the wait. You can
act on other images, and cancelled confirmations release the hold. Try the
action again when the current operation finishes.
Delete unstarred and Empty recycle bin wait while any of those image actions
is pending. While either broad action is checking, confirming or refreshing
its result, other Bin, Restore and permanent-delete actions on this page wait.
The existing count and confirmation still apply; no action is queued for you.
**Empty recycle bin** deletes
every image in the bin from disk, whatever the search shows, after a
confirmation that gives the count and size and says which of them a live
image was made from (those can no longer be made again). The select before
it chooses what it takes: **All** (the default), **Older than 7 days** or
**Older than 30 days** - only the images binned more than that long ago.
The cutoff is fixed by the server when you press Empty, so an image that
ages past it while the question is open is not taken; the question says
how many images binned since stay in the bin, and its OK reads **Delete
older**. The newer cards stay where they are. An image whose bin time
cannot be read is left for a whole Empty. The choice is not remembered:
opening the page again starts at **All**. Actions that work
on live images are held while the bin is open, the **Runs** picker among
them; typing in the search box narrows the bin rather than leaving it.
Press **Bin** again or **Show all** to leave it, or follow a search or run
link from an image. There is no automatic purge.

**Delete unstarred** moves unstarred images matching the current gallery
scope to the recycle bin after showing a preview and asking for the count.
It preserves starred images and their sources/references, and leaves images
already in the bin alone. Use an empty search, words or `key:value`
terms. A word matches as the gallery's search does, so `fox` also takes
foxglove and foxes: read the sample prompts in the dialog. An excluded
word (`-blonde`) and a word with a stray double quote are refused for
deletion. With All models off, deletion stays within
the current checkpoint. From the terminal:

```powershell
uv run python -m backend.clear --dry-run
uv run python -m backend.clear --where "run:ab12cd" --keep-favorites
uv run python -m backend.clear --keep-favorites
uv run python -m backend.clear --bin
uv run python -m backend.clear --bin --older-than 30
```

`clear` previews and asks before deleting; `--yes` skips confirmation. It
deletes for good, and reaches the recycle bin as well: the whole clear and
`--where` delete binned images like any other (the preview says how many),
and `--keep-favorites` does not keep a starred image that is in the bin.
`--bin` empties the recycle bin alone, as **Empty recycle bin** does; it
takes neither `--where` nor `--keep-favorites`. `--older-than DAYS`
narrows `--bin` to the images binned more than DAYS days ago, as the age
select does; it needs `--bin` and takes a whole number of days, 1 or more.
`--where` and `--bin` delete the images covered by their preview. If the
selection changes while the prompt waits, even with the same count, the
command exits 1 without deleting any images. **Delete unstarred** and
**Empty recycle bin** also ask for a fresh preview when the selection changes.
Without `--where`, it also removes orphan PNGs, which have no favorite flag
to preserve. Scoped deletion removes matching rows and files without that
orphan sweep. The Windows, WSL and native Linux galleries are separate; run
the command in the environment whose gallery you intend to clear.

```powershell
uv run python -m backend.reindex --dry-run
uv run python -m backend.reindex
uv run python -m backend.reindex --from D:\backup\outputs --database D:\backup\auradream.db
```

Reindex rebuilds the index from AuraDream PNG metadata, or copies in
another gallery with `--from`. Existing filenames are skipped and conflicts
reported without overwriting. PNG-only recovery loses favorites and durations,
and brings images that were in the recycle bin back into the gallery.
It restores reference/refine links only when recorded source identities can
be verified; older or missing sources lose those links and refine strength.
Use `--from` with the matching `--database` to preserve favorites, the recycle
bin and durations and remap source ids. Remapped ids are also written into PNG metadata.
Keep both the database and PNGs for a complete backup. See
[design notes](design-notes.md) for implementation details and limitations.
