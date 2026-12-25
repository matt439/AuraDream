# Design notes — Architecture and loaders

[All design notes](../design-notes.md)

## The project-owned namespace follows AuraDream

**Only checkpoint and vendor names use Krea.** App-owned configuration uses
`AURADREAM_*`; the default database is `auradream.db`; WSL state
lives under `~/auradream`; browser state uses `auradream.*`; and
new PNGs carry their JSON in an `auradream` text chunk. The PNG reader
still accepts the chunks of earlier names, so existing images survive
without making the old names the write path.

The project wrote its PNG record as `krea` at first, then was Local
Diffusion, and was renamed AuraDream on 2026-10-27, with its repository
moving to `github.com/matt439/AuraDream`. Whatever a gallery, backup or cache
already holds under the old name keeps working, by one of three means
(`backend/legacy_names.py` explains the choice):

- **Read as legacy.** PNGs keep their `local-diffusion` record and
  `local-diffusion-mask` chunks, read beside `auradream` and
  `auradream-mask` (and the older `krea`); new files and record rewrites use
  the new record key, and a rewrite leaves an old mask chunk as it is. A bundle whose manifest says `local-diffusion-gallery` imports
  unchanged. A `local-diffusion.db`, its settings, snippets, backup policy
  and backup receipt sidecars and the `HF_HOME/local-diffusion/` folders (converted checkpoints, the critic,
  upscalers) are used where they are while no new-name copy exists: a rename
  under a running process would split a gallery or cost a re-conversion. WSL
  likewise keeps an existing `~/local-diffusion` home.
- **Moved once.** Browser keys `local-diffusion.*` move to `auradream.*` on
  the first load.
- **Frozen.** A name whose value feeds a hash, a key derivation or a store
  outside the app keeps the old literal, commented as frozen: the bundle
  password check string, the Windows credential target prefix, blob magic and
  username, the random-prompt choice string (it feeds the draw, so changing
  it would change reproduced prompts), the converted-checkpoint and critic
  install markers and the shared bundle-lease marker. The encrypted
  bundle's `.ldbundle` extension is also unchanged.

Environment variables are a clean break: only `AURADREAM_*` is read, and a
leftover `LOCAL_DIFFUSION_*` is named in a start-up warning from the server and each CLI
(`launch.warn_legacy_env`) rather than honoured.

## Why float8 and model offload

Krea 2 is ~13B and needs **~25 GB in bf16**, which does not fit 16 GB. The
default path quantizes transformer + text encoder to float8 via torchao and
uses `enable_model_cpu_offload()`. Peak VRAM lands near 13 GB.

## Quantization goes through quant_mapping

Quantization must go through `PipelineQuantizationConfig(quant_mapping=...)`.
The shorthand `quant_backend="torchao"` form raises `ValueError` on this
pipeline: the text encoder is a *transformers* model (Qwen3-VL) and its
`TorchAoConfig.__init__` signature differs from the diffusers one. Both take a
torchao `AOBaseConfig` **instance** (`Float8WeightOnlyConfig()`), not a string.

## The quantizing load's RAM peak

Found on the card 2026-10-25 (TODO `GEN#22`; `docs/verified.md`, Checkpoints,
"RAM at the load"); fixed in the loader 2026-10-25 and re-run on the card
2026-10-27: FLUX.1 Krea dev fp8 peaked at 27.9 GiB working set, 35.4 private. Every cold fp8 or int8 load tried that day of a FLUX.1-, Krea 2-,
klein 9B- or Qwen-Image-sized checkpoint on Windows took the process to
about 46 GiB working set (53-62 GiB private) and stopped at the harnesses'
4 GiB free-RAM floor before a weight reached the card, from 49-50 GiB free
with the usual apps and WSL resident. int8's peak was fp8's, so it was the
load path, not the dtype.

**The cause: the bf16 files never let go.** safetensors hands each tensor
out as a view of its shard's memory map, and the shard stays mapped while any
view of it lives. torchao replaces each Linear weight with a new quantized
tensor, but everything it leaves unquantized - biases, norms, embeddings,
modulation vectors - is kept by diffusers (`set_module_tensor_to_device` to
the same device is no copy) and by transformers 5 as the view itself. A few
kilobytes per layer therefore held every shard of every quantized
component mapped for the life of the pipeline: the whole bf16 checkpoint
beside its quantized copy. On Windows a touched mapped page is working set,
and the copy-on-write view is charged to commit, which is why the private
figure ran past the working set. FLUX.1's arithmetic matches the stops:
T5-XXL's 9.5 GB mapped plus 4.8 GB quantized, then each 10 GB transformer
shard mapped plus about 5 GB quantized, is about 44 GB at the second shard.
It was not the bf16 weights being materialised before quantizing (they are
quantized one Linear at a time), and `low_cpu_mem_usage` was already on
(a quantization config forces it). On Linux the same pages are clean and
reclaimable, which is why WSL loads never showed it.

**The fix.** `load()` runs a quantizing `from_pretrained` inside
`loading.checkpoint_files_released`, which wraps two diffusers module
globals for the length of the call: `load_model_dict_into_meta`, after
which the shard's unquantized tensors are copied (`own_tensors`), so the
shard goes when diffusers drops its state dict and the next is read; and
`load_sub_model`, after which a transformers component's are copied, so its
files go before the next component loads. Ties survive (T5's `shared` and
`embed_tokens` stay one tensor), torchao subclasses are never touched, and
a bf16 load is left as it was, since its offload pages weights in from the
mapping on purpose. The expected peak for FLUX.1 Krea dev fp8 is the
quantized text encoders plus the transformer quantized so far plus one
shard: roughly 25-28 GB rather than 46+. On the CPU
(`tests/backend/test_quantized_load_ram.py`, and a 2.1 GiB bf16 FLUX-shaped
transformer in 400 MB shards measured by RSS) the peak fell from +3.56 to
+1.78 GiB at fp8 and the resident size after the load from +3.29 to +1.19
GiB; int8 the same. On the card (2026-10-27) the FLUX.1 Krea dev fp8 load
peaked at 27.9 GiB working set; the other checkpoints' loads are still the
card's to say. Their rows (`CARD#4`, `#6`, `#12`) were retired on
2026-11-12 under the K4/K5 Never ratings. The modes stay unmeasured until one
is in use (`docs/verified.md`, "Quantization and offload").

**The Z-Anime override, 2026-11-11.** A guarded `CARD#13` load stopped
at 24.12 GiB working set before rendering. Its replacement Qwen3 encoder
loads directly through Transformers, before the pipeline's
`checkpoint_files_released` scope; Diffusers receives that encoder as an
override and never calls `load_sub_model` for it. The usual component
wrapper therefore cannot release its unquantized shard views. The direct
quantized load now calls the same `own_tensors` helper before loading the
denoiser. BF16 remains mapped; ties, values and quantized tensor subclasses
retain the helper's existing contract. A fresh guarded load completed at
20.34 GiB peak working set / 24.04 private under the same 24/32 GiB
ceilings, then two cropped passes reproduced. The original load stopped
before completion, so this is not a controlled peak comparison. See
[CARD#13's receipts](../verified.md#only-the-masked-area).

## mu, sigmas and the shift that lands

**`sigmas` is an input to the shift, not the shift's result.** `__call__`
takes `sigmas` and no `mu`, but it derives a mu of its own - 1.15 hard-coded
for `is_distilled`, `calculate_shift(image_seq_len, ...)` otherwise - and
passes it to `set_timesteps`, which shifts whatever sigmas it was handed
whenever `use_dynamic_shifting` is set (it is, in both shipped
`scheduler_config.json`s). The shift multiplies the odds `s/(1-s)` by `e^mu`,
so two shifts compose into `mu_a + mu_b`. Pre-shifting the schedule therefore
*added* to the pipeline's mu rather than replacing it, and every Turbo image
made before that was fixed ran at 2.30 instead of 1.15. `DiffusersBackend`
now overrides the value on its way to the scheduler (`schedule.forced_mu`), and only
falls back to an explicit pre-shifted schedule (`schedule.shifted_sigmas`, the same
formula: `sigma' = e^mu / (e^mu + (1/sigma - 1))`) for a scheduler that does
not shift *dynamically*. **A non-dynamic scheduler still shifts, statically**:
`set_timesteps`'s else branch multiplies the odds by `self.shift` (1.0 on
the shipped checkpoints, 3.0 on SD3/3.5, 6.0 on Lumina 2) on top of whatever
sigmas it was handed, so the fallback pre-shifts by `mu - ln(shift)`
(`_static_shift`, read off the instance) and the total is still `e^mu`. At
`shift == 1.0` that is byte-identical, which is exactly why a test pinned to
1.0 hid it. `shift_terminal` and the karras/exponential/beta options
post-process in both branches and get a warning at load. Assert on
`scheduler.sigmas`, never on the list the backend computed - see
`tests/backend/test_schedule.py`.

## Where guidance switches on, and applied()

Turbo is distilled: 8 steps, `guidance_scale=0.0`. **Where guidance switches
on is a property of the pipeline, not the constant 1.0**: `FluxPipeline` runs
an uncond pass only at `true_cfg_scale > 1`, while `Krea2Pipeline` guides from
0 up and substitutes `""` for a missing negative prompt - so the old `> 1.0`
gate silently guided Turbo against an empty prompt in the band `0 < g <= 1`.
The backend keys the threshold off `"true_cfg_scale" in self._call_params`,
and `/api/status` publishes it as `defaults.cfg_threshold` for the UI and the
CLI. Dropping the negative prompt below the threshold saves nothing - neither
pipeline encodes it outside its guidance branch - it exists to keep the
recorded settings honest about what ran, **and that only holds if the drop
reaches the row**: `GenerateRequest.applied()` is the one normalisation
(negative prompt gone where unsupported or at/below the threshold, mu gone
where the pipeline has no way to take one), `backend.applied()` answers it
from the loaded parameter list or, unloaded, from the profile, and both save
paths write `applied()` rather than the request. `backend/api/generate.py` (`expand_grid`) and the CLI
run the same normalisation over the cells before `prune_done`, so a resume
whose negative prompt the pipeline never saw still matches the rows it
wrote. The UI's `collect()` sends null for a greyed-out field, and the field
is gated on the highest CFG the open grid's axis reaches, not the panel's
single value - a grid decides guidance per cell.

## Nunchaku Lite: pre-quantized repos, Linux only

`AURADREAM_QUANT=nunchaku` loads a checkpoint that is *already* quantized (Nunchaku
Lite, SVDQuant W4A4; `quant_method: nunchaku_lite` in the transformer's
`config.json`, bitsandbytes NF4 in the text encoder's) and passes diffusers no
quantization config at all - the repo's own configs name the quantizer, and
torchao on top would be wrong. The CUDA ops arrive through the `kernels`
package from `rootonchair/nunchaku-lite-kernels` (branch `v2`, pinned by
diffusers), which publishes x86_64 **Linux** builds only - torch 2.11-2.13 for
cu126/cu130/cu132 - so on this machine the mode means WSL 2. NVFP4 needs
Blackwell (sm_120 qualifies); the `int4` repos are for older cards.
`loading.nunchaku_preflight` refuses off Linux, without `kernels`/`bitsandbytes`, or
on a repo whose transformer is not pre-quantized, *before* any download: the
bf16 case otherwise loads fine and OOMs at the first image. diffusers reads
`DIFFUSERS_TRUST_REMOTE_KERNELS` once, at import, so `config.py` sets it
(`setdefault`) - it is imported before diffusers everywhere, the CLI included.
Under WSL, `wsl/env.sh` moves the venv (`UV_PROJECT_ENVIRONMENT`), the gallery
(`AURADREAM_OUTPUTS_DIR`, `AURADREAM_DB_PATH`) and the HF cache off `/mnt/c`: 9P is slow
and SQLite cannot lock over it. The original `nunchaku` engine is a different
package with its own transformer classes and no torch 2.13 wheel; not used.

The same file exports `AURADREAM_QUANT=nunchaku` and a lite-infer model
id, and six tests written against the default checkpoint and fp8 failed under
WSL because of it: the suite read whatever the shell had. `tests/conftest.py`
now drops every `AURADREAM_*` except `OUTPUTS_DIR`, `DB_PATH` and
`LORAS_DIR` before its first `backend` import - a fixture is too late, since
`settings` reads the environment once, on import - and asserts that nothing
imported `backend.config` ahead of it. The paths stay so that a test which
fails to redirect them writes to this environment's gallery rather than the
Windows one under `/mnt/c`.

## torch 2.13's Triton kernels under WSL, and the xet downloader

**torch 2.13 runs some CUDA ops as Triton kernels in eager mode** (`torch._native`
overrides `aten::bmm` and others), and Triton compiles a C helper on first use.
A fresh WSL Ubuntu has no C compiler, so the Qwen3-VL text encoder's rotary
embedding died on the first step with "Failed to find C compiler". `wsl/env.sh`
sets `TORCH_DISABLE_NATIVE_JIT=1`, which torch honours by declaring those
overrides unavailable and dispatching to ATen. Verified 2026-09-05: Krea 2
Turbo NVFP4 via Nunchaku on the 5080, 8 steps, model offload: 1 MP in 15 s at
8.1 GiB peak, 2 MP in 24 s at 8.6 GiB. `AURADREAM_OFFLOAD=none` does **not** fit
this checkpoint: 14.7 GiB at 1 MP, 18.7 at 2 MP, and the WDDM driver spills
the excess into system RAM through WSL just as it does natively - the images
then took 26 s and 72 s. Offload's per-image weight transfer costs ~5 s and is
the cheaper of the two. The same file pins the xet downloader's
concurrency (`HF_XET_CLIENT_ENABLE_ADAPTIVE_CONCURRENCY=false`), because its
adaptive controller collapsed to one connection and stalled a 12 GB checkpoint
twice on this connection.

## Native Linux: a server on the network

The third route (2026-11-03) is a Linux PC with its own NVIDIA card that
serves the page to browsers on other machines: `linux/setup.sh`,
`linux/install-service.sh` and `linux/update.sh`, with `backend/keep_awake.py`
for the part only a headless server needs.

**The venv and the gallery stay in the checkout.** Under WSL, `wsl/env.sh`
moves the venv, the gallery and the Hugging Face cache off `/mnt/c`, because
9P is slow and SQLite cannot lock over it, and because the Windows `.venv`
in the same folder is not a Linux one. A native checkout is on the machine's
own filesystem and has no Windows twin, so the defaults work as they are:
`.venv`, `auradream.db`, `outputs/` and `auradream.settings.json` in the
checkout, `~/.cache/huggingface` for the downloads. The scripts set no
`UV_PROJECT_ENVIRONMENT` and no gallery paths, and `update.sh` copies the
database where Windows's `update.ps1` would find it. That gallery is
separate from any Windows or WSL one.

**`TORCH_DISABLE_NATIVE_JIT` is not set by default.** `wsl/env.sh` sets it
because a fresh WSL Ubuntu had no C compiler and torch 2.13's eager Triton
overrides died at the first step ("Failed to find C compiler"). A native
install almost always has gcc, and the Triton kernels are what torch picked,
so `setup.sh` checks for `cc`/`gcc` and, without one, says to install it or
to set the variable in the service's environment file. Nothing turns the
kernels off where they would compile.

**The service is a user unit, not a system one.** The checkout, `.venv`, the
Hugging Face sign-in and the gallery belong to the user who cloned it, so
`install-service.sh` writes `~/.config/systemd/user/auradream.service` and
never needs root; lingering (`loginctl enable-linger`, printed for the user
to run) makes it start at boot with nobody logged in. Its settings go in a
separate environment file the script writes once and never rewrites, so
rerunning it to pick up a new unit never loses a hand edit. The file lists
loopback first in `AURADREAM_ALLOWED_HOSTS`, because a second start, the
doctor and the CLI ask the server at `127.0.0.1`, and only exact lowercase
names: the host check compares exactly, browsers send names lowercased, and
the origin check refuses every write from a wildcard name the host check
might have let in. The doctor's LAN rows warn about each.

**Keeping the PC awake.** A server that suspends after a spell of idleness
(logind's `IdleAction`) sees no keyboard or mouse while a browser on another
machine drives it, so it could suspend in the middle of a load, a render or
a gallery bundle. Wrapping `ExecStart` in `systemd-inhibit` would hold it
awake for ever; the server holds it only while there is a reason:

- The hold is a child process, `systemd-inhibit --what=sleep:idle
  --who=AuraDream --mode=block cat`, whose `cat` reads a stdin pipe only the
  server holds. Releasing closes the pipe (then terminate, then kill), and
  so does the server dying in any way, so nothing is ever left holding the
  PC awake.
- Refusal is the common failure: polkit may refuse a block lock to a service
  with no session, and there may be no logind or system bus. `systemd-inhibit`
  then exits, so a child gone within `START_WAIT` (0.5 s), or dead within
  `SHORT_LIFE` (60 s) of starting, was refused: logged once, reported as
  wanted but not holding with its first error line, and tried again after
  `RETRY_AFTER` (five minutes) rather than respawned every tick. The
  doctor's Keep awake row runs the same hold around `true` and prints the
  polkit rule that allows it.
- Reasons come from providers `main` registers (the job queue, the card's
  holder, the load, a switch, a bundle operation), read on the event loop
  only, since `JobManager.active()` is not safe from another thread. The
  model load's and the critic's downloads run on daemon threads that outlive
  a cancelled request, so they hold through a counted `busy(reason)` for as
  long as the thread works, which no provider could see.
- After the work, an idle grace: `AURADREAM_KEEP_AWAKE_IDLE_MINUTES` (20)
  after the last request someone made, so the PC does not suspend between
  one image and the person's next click. The page's own timed requests are
  excluded (`counts_as_activity`: the 3 s status poll, the bundle and backup
  status reads, the job streams and listings, the mask keep-alive, the
  page's files), or an idle open tab would hold the PC awake for ever.
  Starting the server counts as a request.
- The controller ticks every 15 s as an asyncio task and at once (`wake`)
  when a counted hold starts or a write arrives, so a job is held as it is
  queued; the blocking hold and release run through `asyncio.to_thread`,
  and `/api/status` reads the last check's answer, never a subprocess.

The activity note was first `@app.middleware("http")`. That wraps every
response, the job streams included, in another task and memory stream, and
on the Ubuntu server under `-n 8` the extra hop delayed a stream's attach
enough that the instant fake finished its first image first: two stream
tests failed in two of three full runs, against none on main. It is now
`keep_awake.ActivityMiddleware`, a plain ASGI layer that passes every
response straight through, and the two tests stopped assuming the stream
attaches before the first image (79c18a8). `backend.generate` takes the same
hold (`hold_while`) from its load to its last cell; under `--via-server` the
server holds it.

**Keeping the Windows PC awake (2026-11-10).** `platform_inhibitor` held
nothing off Linux, while the 5080 PC had come to be driven from a phone with
no keyboard or mouse touched. Windows now gets a holder of its own behind
the same `Holder` shape, so the providers, the counted holds, the idle
minutes, `counts_as_activity`, the status field and the doctor's row are
the ones above, unchanged:

- The hold is a power request: `PowerCreateRequest` with the reason as a
  simple string, then `PowerSetRequest(PowerRequestSystemRequired)`.
  Release is `PowerClearRequest` and `CloseHandle`. Windows closes the
  handle when the process dies in any way, which is the pipe's guarantee
  on Linux: nothing is left holding the PC awake.
- `SetThreadExecutionState` was not used. Its state belongs to the calling
  thread, and the controller runs `hold` and `release` through
  `asyncio.to_thread`, on whichever worker thread is free: a release on
  another thread would clear nothing, and the hold would end when its
  thread did. A handle belongs to the process.
- Only the system is asked for, matching Linux's `sleep:idle`: the display
  may turn off. A sleep someone asks for (the Start menu, the power button,
  a lid) is not an idle sleep and still happens. No power setting or plan
  is read or changed, and nothing runs `powercfg`.
- A refused call raises `OSError` in Windows' words (the call, the error
  code, `FormatError`'s text), is `wanted` but not `holding` in the status,
  and is not asked again for `RETRY_AFTER`, so the log line's "tried again
  every 5 minutes" is true of both holders. A handle Windows gave before
  refusing to set it is closed.
- The four calls sit behind `PowerApi`, and `Kernel32Power` binds kernel32
  at its first call, so building a `PowerRequest` loads nothing and the
  tests fake the calls on any system. `REASON_CONTEXT`'s fields are fixed
  32-bit ones (`c_ulong` is 64 bits on Linux), so its layout is tested
  there too.
- The status's `kind` gains `power-request`. The page reads no part of
  `keep_awake`, so nothing changes there.

The review's done sound and an action when the queue empties were cut and
are not built. What is not measured: that the PC stays awake past its sleep
timer while the request is held. The one real call made (2026-11-10, this
PC) was a request Windows accepted and that was released at once.

**Keeping the PC awake under WSL (2026-11-12, `GEN#66`).** A server started
by `wsl/serve.sh` is `linux` to `sys.platform`, so `platform_inhibitor`
took `systemd-inhibit`. That blocks only the VM's logind; the Windows
host's sleep timer, the one that matters, never sees it, while the status
said `holding` and the doctor passed. The 2026-11-12 audit found it.

- WSL is detected by its interop entry
  (`/proc/sys/fs/binfmt_misc/WSLInterop`, or `WSLInterop-late`) or
  `microsoft` in the kernel release, and then `systemd-inhibit` is never
  taken: a hold that holds nothing is worse than none, because it is
  reported as one.
- The hold is Windows' own power request, the same system-required one as
  `PowerRequest`, made by Windows PowerShell 5.1 (`powershell.exe`) through
  interop: a short script compiles four kernel32 calls with `Add-Type`,
  sets the request, prints `held <pid>` (or `refused: <Windows' words>`)
  and reads its stdin until it ends, then clears the request and closes
  the handle. The stdin is a pipe only the server holds, so the pipe's
  guarantee is Linux's `cat`'s: release closes it (then terminate, then
  kill), and the server dying in any way closes it too. Windows closes the
  handle when powershell.exe ends however it ends.
- The script goes as `-EncodedCommand` (UTF-16LE, base64): one argument
  that neither WSL's command-line building nor Windows' parsing can split
  or unquote, where the C# needs double quotes. Nothing is written to disk
  and no execution policy is read or changed.
- Waiting for `held` rather than a fixed delay: `Add-Type` compiles at each
  start (about half a second here, up to `START_WAIT`, 30 s, on a slow
  PC), and only `held` proves the request was set. A refusal, silence or
  an early end is refused for `RETRY_AFTER`, as the other holders are.
- Without interop (or powershell.exe) nothing can reach Windows. Nothing is
  held, the status's `kind` is `none` with `detail` saying why
  (`WSL_NO_HOLD`), the server logs it once at start, and the doctor warns
  with the interop setting and the sleep timer as fixes.

Tried from WSL 2 on this PC (2026-11-12, no GPU): the request was accepted
in about 0.45 s; on release the script exited 0, and when its WSL process
was killed with SIGKILL the Windows process was gone by the next check.
On 2026-11-14 Matt read `powercfg /requests` from an administrator's
prompt: with the WSL server busy, SYSTEM listed Windows' `powershell.exe`
with "AuraDream is in use" (and no `systemd-inhibit` stand-in), and once
the server was no longer busy the entry was gone. The native Windows
server's hold read the same way the same day, listed under `python.exe`.

**A timed retry is a poll (2026-11-12, `GEN#67`).** The excluded polls
were a list of paths, and a path is not enough: `GET /api/models` is read
when someone opens Models, and again every 10 s by the page itself after a
failed read, while the picker stays open; the cache facts a status poll
asks for (again at every poll after a failure) and the pictures strip's
5 s retry (`GET /api/gallery`) are the same. Each counted as use, so an
idle tab after a refused catalogue read held the PC awake, and since
`GEN#51` delayed idle release too. The page now marks those reads with
`X-AuraDream-Poll` (`polledRead` in `state.js`), and `counts_as_activity`
leaves a marked GET out; a write counts whatever it carries, so the header
cannot excuse a change. Backing off the retry instead would still have
counted each one. `smoke-idle-activity` holds it in the browser: the fake
records what the real rule would count (`/api/fake/activity`, the fake's
own keep-awake being off) while each polling surface stays open with
nothing pressed, and fails with the marker taken out. A review then found
one write the page sends by itself: a status poll that sees the model load
or unload asks the open grid section's preview (and a comparison's, and
an open Refine, Inpaint or Outpaint dialog's) again, a `POST
/api/grid/preview`, so idle release's own unload restarted the clock it
had just run out. That route writes nothing, so it alone accepts the
marker on a POST; a debounced preview carries it only when no edit asked
for one meanwhile (`markPreview` in `state.js`).

**Who may frame the page.** A page on another site that frames the app gets
the app's own origin inside the frame, so a click it steers there is a
same-origin write: the Host header is the app's and so is the `Origin`, and
both checks pass it. The peer review of 2026-11-10 found no response said
otherwise (`DEV#31`). `response_headers.ResponseHeadersMiddleware` now adds
`Content-Security-Policy: frame-ancestors 'self'` and
`X-Content-Type-Options: nosniff` to every response. It is a plain ASGI
layer for the reason the activity note is, and the last one `main` adds, so
the outermost: the Host check's 400 and the cross-site 403 carry the
headers as the routes and both mounts do. `'self'` and not `'none'`,
because the smokes open a second tab as an iframe of `/`. No
`X-Frame-Options` beside it: every browser the page runs in reads
`frame-ancestors`, and the older header can only say the same thing less
exactly. nosniff has one cost: a browser then refuses a script not served
as JavaScript, and `StaticFiles` asks `mimetypes`, which on Windows reads
the registry over its own table, where some programs register `.js` as
`text/plain`. The module pins `.js` and `.css` so such a machine still gets
a page. Starlette's own 500 for an unhandled error comes from a layer
outside every one an app can add, so it would carry neither header. The
layer therefore answers an unhandled error itself, with the same status and
the same "Internal Server Error" text, and raises the error again:
Starlette's layer finds a response already begun, sends nothing and raises
it on, so the server logs the traceback as before. An error after a
response began is only raised on. A full `script-src` policy is a separate,
larger item and was not opened.

**The running commit (`DEV#36`, 2026-11-10).** The version is a static
`0.1.0` and nothing is tagged, so the commit is the only version there is.
`control.sh status` printed the checkout's, which after a `git pull`
without a restart is no longer what the process runs. The process now
reads its own once, at import (`main.COMMIT`, from
`build_info.read_commit`), and never again: reading it per request would
report the checkout's new commit for old code, the very thing it exists to
tell apart. It is in the start-up log, `/api/status` (`commit`),
`control.sh status` and the doctor's Commit row, which asks the running
server on loopback and warns when this folder has moved on. It is git's
own answer rather than a parse of `.git`, which has packed refs, worktree
files and detached heads to get wrong; without git, or in a folder with no
`.git` of its own, it is None and each place says "unknown". A dirty tree
is not reported. The page shows nothing: an in-page Machine check was cut
by the review.

**The 8 GB card.** The measured Linux machine has an RTX 3070 (8 GB,
compute capability 8.6), where the 5080 has 16 GB. torchao's fp8
weight-only quantization (`Float8WeightOnlyConfig`) runs there: the weights
are stored in fp8 and dequantized to bf16 for each matmul, so it needs no
fp8 tensor cores (Animagine XL 4.0 at 1024x1024 peaked at 4.2 GiB, 4,289
MiB, of the whole card). What does not fit is size: model offload keeps a whole
transformer on the card, and the FLUX-size ones are larger than 8 GB at
fp8 (the default peaked at 12.0 GiB on the 5080). The doctor's VRAM row
warns under that figure and names the lighter checkpoints; the Models
panel's fit badge sizes a build from the card (`GEN#43`, 2026-11-05):
under a FLUX-size checkpoint's need, its row says "Over 8 GB" (from the
card's own size) with the 5080's measured peak, or a sibling's or the
transformer's size where its own is unmeasured, said so; at BF16 the
lighter checkpoints whose measured BF16 peak passes the card (Z-Image
Turbo, Z-Anime, klein 4B) say so too; an INT4 lite row,
unmeasured, says "Likely over" from its NVFP4 build; an unknown card or a
16 GB one changes nothing. The refine and inpaint "measured" words say
whose card they were measured on (`GEN#44`, 2026-11-05): on a card of
another size the Refine dialog's tight line keeps the 5080's measured pass,
scaled nothing, and says it was "on a 16 GB card; this card has 8 GB"
(the panel's generic 1600x1600 line too), and the inpaint Strength note's
"measured on the card" reads "measured on a 16 GB card"; an unknown card or
a 16 GB one changes nothing. Nunchaku's nvfp4 repos need
compute capability 10.0, so a 3070 needs the int4 ones, which the setup
script and the doctor name; whether the published kernels include sm_86 is
not measured. A Nunchaku load with no format chosen takes the card's
(`GEN#42`, 2026-11-05): int4 below compute capability 10.0, nvfp4 on
Blackwell or when the card is unknown (`loader_choices.default_format`,
from `card_facts`), in the Models panel, a switch and the `--menu`'s
default, and the format help marks the card's "(this card)"; a chosen
format, or a lite repo already selected, is kept. The `--menu` imports
torch for it only once Nunchaku is picked. The measured sizes are
`GEN#44`.

## Krea 2's components and offload order

Components are `text_encoder` (Qwen3-VL), `transformer` (Krea2Transformer2DModel),
`vae` (AutoencoderKLQwenImage). Offload order is `text_encoder->transformer->vae`.

## Loading happens in one place

**Sign-in help follows the installed CLI (2026-11-10, `DEV#43`, `DEV#44`).**
`hf_sign_in.login_instructions` keeps the page's Hub failures and the doctor
on the same folder-aware instructions: browser login first, Read-token paste
as a hidden-input fallback, or stop AuraDream and rerun `install.cmd` on
Windows. The installer and setup guide name the actual menu rather than
asking for a token before its browser-first choice. Replacing a refused
saved sign-in uses `--force`, because both the CLI and installer otherwise
skip an existing sign-in. The installed Hub library supplies the lifetime;
browser OAuth metadata can include a refresh token, so the docs explain
renewal and reauthentication without inventing a fixed expiry. Tests stub
the installed menu, CLI and token-save boundary; no real login was performed.

**Memory failures say which memory and what to try (2026-11-10, `GEN#60`).**
`error_text.generation_error` recognises PyTorch's typed `OutOfMemoryError`
through the MRO and exception chain without importing torch. A load suggests
Sequential offload or a lighter checkpoint; a render also suggests a smaller
image or batch. A load's `MemoryError`, `ENOMEM` or Windows error 1455 names
RAM/paging-file space, closing other apps, a lighter checkpoint and Windows'
paging-file/free-disk check. A size change cannot fix the weights failing to
load, so that advice stays on renders. Unknown exceptions retain `short_error`.
The load, cell and Then refine failure sites still log the original exception
and traceback, and the existing skip/stop rules and retry path remain intact.
CPU-constructed exceptions through the real HTTP/job paths check the wording
and retained diagnostics; no memory exhaustion or card run was induced.

**Backend publication and failure ownership (2026-10-26, `PERF#1`).** The eager
backend now holds returned component overrides and a pipeline in one unpublished
candidate until every preparation step and weights context has completed. The
live pipeline is assigned last. Both unload forms detach shared siblings, adapters
and future registration ownership through one path, preserving compatibility
caches and console preference. Failed application containers are cleared before
allocator release without replacing the primary error; library traceback frames
can still retain their arguments. Synthetic weak-reference tests establish that
bounded ownership result, not physical card memory release. The
[compilation plan](../maintainer/plans/plan-regional-compilation.md#backend-publication-and-teardown-ownership)
records this preparation stage; no new loader choice or experimental render is
enabled.

Loading happens in exactly one place: `main.ensure_loaded()`, which holds an
asyncio lock across the whole load. Jobs `await` it rather than calling
`backend.load()` from the worker thread — doing both raced two concurrent
loads per request and produced duplicate tracebacks. `generate()` raises
rather than loading a missing pipeline, so that rule is enforced rather than
merely documented, and `POST /api/model/unload` answers 409 while any job is
live: unloading under a running job freed nothing (the worker holds its own
reference) and had the next run of a sweep reload from the gen thread.

**A load waits out the generation gate before it moves the weights.** A
queued job awaits `ensure_loaded()` *before* it takes the gate, and the load
itself never took it, so a job submitted while the prompt critic held the
gate (its `llama-server` has ~5 GB of the card) started loading 13 GB beside
it - `tests/api/test_api_analysis.py` recorded `load` before `critique done`
with the fix removed. `ensure_loaded()` now awaits `jobs.wait_for_gate()`
inside `_load_lock`, once it knows a load is needed: the gate is acquired and
released at once, which waits out whatever holds it without keeping it. That
covers every load - a job's, `POST /api/model/load`'s, Expand's - and, being
inside the lock, the critique route's "the image model is loading" refusal
covers the wait too. `asyncio.Lock` serves waiters in order, so a critique
that has passed its second busy check either holds the gate already or is
queued ahead of any later load. It cannot deadlock because nothing that holds
the gate awaits the load lock: `_run` loads before it enters, and
`run_when_idle`'s operations are synchronous work that never calls
`ensure_loaded`. (Expand's first use does register ERNIE's rewriter inside
the gate, but through the backend, not the load lock.) The cost: a job that
waits out a critique reports `waiting_on="load"` while the status does not
yet say `loading`, for the critique's fifteen seconds or so.

**A failed load says what to do, once, where the work is.** The default
checkpoints are gated, so a new user's first Generate most often ends in
huggingface_hub's `GatedRepoError`, whose text was a request id, a URL to
`model_index.json` and "Please log in" - six red lines under Generate,
re-posted on every 3 s poll over whatever else the line said, mirrored into
the lightbox, and repeated by the morning-after banner after a reload.
`ensure_loaded`'s except maps the exception by class name over its MRO, and
over its `__cause__`/`__context__` chain (a loader's OSError raised from the
Hub's error), as `prompt_encoding._reason` does for tokenizers:
`GatedRepoError`, `RepositoryNotFoundError`, `OfflineModeIsEnabled`,
`LocalEntryNotFoundError` (`main._load_failure`). Each becomes a sentence with
the steps - for a gate, the catalogue's own word for it (`launch.CHECKPOINTS`:
a click-through, or the authors' approval), `uv run hf auth login`, then Retry
load - and `ModelStatus.detail_kind` and `detail_url` (the model page) beside
`detail`; known memory failures use `generation_error` as described above,
and other failures keep `short_error`. The log keeps the
library's words. It is raised on as `jobs.LoadFailed(detail)` from the
original, so the job that ended at the load carries the same sentence as the
status (`_run`) and Expand answers with it too. The page puts it in the
viewer's empty state - a card with the sentence, a link to the model page and
a primary Retry load, the topbar's Load handler, which reads Retry load
meanwhile - and says it in the panel's line only where the viewer holds images,
once per failure (a retry that fails again counts as a new one) and never in
the lightbox (`syncLoadFailure`). A job that ended at the load posts nothing
of its own, but it forgets the detail posted (`shownLoadDetail`): the press
that queued it cleared the panel's line, and a Generate on a gated
checkpoint with images in the viewer used to end in silence, the steps gone
from the page and never posted again. The banner skips such a job while the
status still says the same. A card that goes with focus in it - its Retry
load pressed, the load on its way - hands focus to Generate, or to the new
card's Retry load where the detail changed, not to the page's body.

**`HF_HUB_OFFLINE` is named wherever the Hub's miss came from it**
(2026-10-05). For an uncached file under `HF_HUB_OFFLINE`, huggingface_hub
1.29's request hook refuses the HEAD with `OfflineModeIsEnabled` and
`_raise_on_head_call_error` raises `LocalEntryNotFoundError` *from* it.
`_hub_failure` took the first class on the chain, so the card said "Hugging
Face cannot be reached: connect to the network" while the network was up
and the variable was the cause (`docs/verified.md`, Behaviour). It now
prefers `OfflineModeIsEnabled` wherever it is on the chain, and is
first-found otherwise. The test builds the chain with the library's own
`hf_hub_download` under its offline switch (`tests/api/test_api.py`), so a
release that chains it differently fails there rather than on the card.

**What became of the job, and where the load stands now** (2026-10-05). A
Generate that ended at the load sent the panel back to Generate with no word
of the image it had queued. Its finish line now says "Not made: the model
could not load - why, and Retry load, are in the viewer" (or "why is said
below" where the viewer holds images and the panel's line has the reason), a
`.not-made` span (`notMadeText`), said once on the hidden polite `#job-said`
where the card holds the reason, since the card is no live region. That
sentence went stale: retried here or in another tab, or unloaded since, the
card and the Retry load it pointed at were gone, and it went on saying so
over a ready topbar while the other tab kept the red detail in its panel's
line. So once the status leaves `error`, in every tab, `syncLoadFailure`
rewords it ("could not load then; it is loading now", "it has loaded since",
"it is not loaded now") and takes back the detail it posted to `#error`
(`loadDetailInError`, that one only). Expand answers a load that fails as a
503 carrying the status's sentence, which the page turns into a pointer to the
card where the card is shown (ERNIE-Image Turbo, below). The topbar's Load
and the card's Retry load clear the previous refusal or Expand's pointer
(`loadLine`) and Expand's words about the load under the prompt (`aboutLoad`).
The status poll owns its sentence. A fast failure can reach the poll before
the Load reply returns, and clearing it on that reply would leave the panel
blank while the load still shows as failed.

## Switching checkpoints while the server stays open

**Unavailable performance intent (2026-10-26).** Models can now inspect/save
compilation and attention recipes without granting their execution. The runtime
snapshot also owns canonical loader intent and any fixed invalid-startup diagnostic;
an execution-only change participates in revision, unload and exact-byte rollback.
V2 startup preferences read v1 as Eager; omission preserves intent and an explicit
empty recipe chooses Eager/native. Separate per-render FBC lives in composer
settings with Reset/Reuse/Undo. All nonempty load/render admission remains closed,
including legacy clients omitting execution and already-ready Eager weights.
The [configuration owner](../maintainer/plans/plan-regional-compilation.md#unavailable-performance-configuration)
records these source changes and their validation limits; this changes no global
attention setting or measured model capability.

The browser's **Models > Switch & load** selects another catalogue checkpoint
without restarting the process (2026-10-08). Startup `Settings` remains frozen;
`model_selection` owns one immutable checkpoint/revision/quantization/offload
snapshot with canonical loader intent and its startup diagnostic, and
`current_model_id(settings)` supplies the model to defaults, the loader, jobs,
saved metadata, resume lookups and gallery scope. `current_settings(settings)`
supplies a frozen copy with the effective loader options. Quantization and
offload can change through the same exclusive operation, even for the same
checkpoint; the revision advances so old requests are refused. Nunchaku offers
its nvfp4/int4 catalogue on Linux. An explicit startup id outside the catalogue
remains available under its startup quantization for switching back;
the HTTP API cannot introduce arbitrary repository ids or paths.

Switching requires no queued, running or paused jobs, no load or card holder,
and no model-dependent request in flight. That last condition starts at HTTP
middleware, before Pydantic fills checkpoint defaults: a Generate waiting on
adapter or source validation must not resume under a new model. It also covers
CPU prompt checks and scoped bulk deletion. Those requests in flight are
waited out for up to `SWITCH_DRAIN_SECONDS` (10 s), new ones refused
meanwhile, before the switch refuses: refusing at once failed the switch
whenever it was pressed just after a load landed, when the page's own adapter
list, token count and tag check are out (a first tokenizer fetch or a slow
Danbooru holds those for seconds on the real server), and the refusal then
stayed in the picker and the error line though nothing was busy any more
(2026-10-09). A refusal after the wait names the paths still counted, and a
later accepted switch clears the earlier refusal from the error line. The
browser sends its observed
revision so an old tab cannot submit old controls, or confirm a bulk deletion,
against the model another tab just selected. Status and model-list reads stay
available. The switch reserves its state before yielding, stops the prompt
helpers and then releases the old weights under the load lock, updates the
selection, then loads only through `ensure_loaded`. A background task keeps
that reservation if the browser disconnects. Load failures retain the selected
checkpoint and normal Retry load behavior. LoRA compatibility caches are
invalidated by checkpoint id.

A teardown failure once unloaded A, left it marked "error" with a bare
`RuntimeError`, and kept B in the saved file, so the next start auto-loaded
the choice that had failed (review, 2026-10-09). Helpers now stop first - a
critic that will not die aborts with A still loaded - and anything failing
before `select()` restores the previous preference file and auto-load flag and
reports `switch_error` ("Could not switch to B: ...; A is still selected")
instead of a load error. Revisions start from the process's start time, so
a long-hidden tab's revision 0 is no longer accepted by a restarted server.

The reservation used to last through the load too, so for a Switch & load's
whole load - a first download can take many minutes - Check, tag lookup,
LoRAs and Generate all answered 409 "the checkpoint is switching", while
Apply & save followed by Load reached the same state with all of them
working and Generate queued behind the weights (review, 2026-10-12). Nothing
needed the hold: the selection is committed at `select()`, and a second
switch is refused by the load lock and then the loading state anyway. The
switch now clears `_switching` under the lock once it has selected and set
the state to loading, so the rest is the Load button's load; `switch_error`
still reports only failures before `select()`, and a failed load after it
is the load's own error.

The page follows both the model id and revision, including an A-to-B-to-A
change between polls. It retires old prompt answers and prepared Refine state,
refreshes guides, controls, adapters and gallery scope, and restores sampling
remembered for that checkpoint. Prompts and saved images remain. Old submissions
can retry only after switching back to their checkpoint. `api()` once kept its
own copy of the middleware's guarded routes, held equal by nothing, so a route
added on one side alone lost its stale-tab refusal (review, 2026-10-09). It now
sends the revision on every `/api/` request and the server decides; only the
advisory routes' after-the-answer check stays in the page.

The same picker now replaces the terminal questions (2026-10-08). **Switch &
load** and **Apply & save** atomically remember model, quantization, offload and
the startup-load checkbox in `auradream.settings.json`, beside the
database. Save happens before unloading: a write failure leaves usable weights
in place and reports the error. Apply & save unloads changed settings without
starting a download; saving only the checkbox leaves an unchanged ready model
alone. Preload is false initially. An enabled checkbox loads through the same
background `ensure_loaded` path on the next launch, keeping the browser available
for progress and recovery. Prompts and sampling continue using their existing
browser persistence.

The first **About** disclosure repeated long guide paragraphs in small type and
pushed the load buttons down when opened. The picker now shows a fixed row of
compact facts instead: a short style label, Refine support, recorded speed and upper MP
guidance. The user preferred maximum recommendations to starting sizes, so
the size fact shows one upper figure. Its label distinguishes a recommendation,
documented/native maximum or reference/example size; the tooltip carries the
source and qualifications. An author's example does not become a guaranteed
maximum, and a documented range is not a measured quality ranking. A custom
launch id gets unknown/after-load facts rather than another model's guide.
Each model card stays one link away; full prompting guidance stays beside the
prompt controls.

The Speed fact is the retained card samples' alone. `GEN#38` (2026-10-29)
owns adding this gallery's own median timing to the Speed note, labelled
as history and never setting the category; rows record neither offload nor
a process's first image, so the note says so rather than filtering
([review-2026-10-29-backlog.md](../maintainer/reviews/review-2026-10-29-backlog.md#gen38-gallery-timing-in-the-model-picker)).

The checkpoint is chosen from a table that shows every model's facts at once
(2026-10-08). With a dropdown and one facts block, comparing meant choosing
each model in turn. The picker is opened rarely, mostly at launch, so a large
panel (up to 900 px wide, its body scrolling under fixed actions) costs little.
Each row is a radio (Model, Style, Refine, Size with its label, Speed
with its sample and basis), its star and its model-page link; the label is
`display: contents` on a shared column template, so cells line up and a
press anywhere on the facts chooses the row. Below 700 px the facts take a
second line, and below 480 px two facts a line. Quantization and offload sit
side by side above the table, since they decide which checkpoints it offers
and which timings its Speed column shows; their explanations reserve their
height. Compilation and Attention sat beside them as a second pair
(2026-10-26) though no choice but Eager and Native is admitted in this
build; since 2026-11-03 (DEV#30, the persona review's S1-01) they wait under
a collapsed **Performance** summary line between the pair and the table,
naming the current choices on one line of fixed height. It opens by itself
only where nothing in view moves: while the picker is hidden, as it opens, or
on the opening's catalogue reply with the pointer off the body, and only when
an option the server sends is admitted (a value with no unavailable or
configuration reason) or a draft or saved choice is not the default or is
invalid, so what holds loading stays beside Revert. A status refresh with the
picker open never opens or closes it, and it never closes by itself. A press
on a row's gaps chooses the row, and the picker body takes the
focus for presses on its empty space, so the focusout check keeps it open.

A review of the table (2026-10-09) found it hard to read past the first
screen and hard to use without a mouse. The changes:
- The column names scrolled away after one wheel step, leaving 14 rows of
  bare values. The heading row is sticky in the picker body; its offset takes
  back the body's padding, and the body's `scroll-padding-top` keeps a row
  the arrow keys reach from scrolling in under it.
- Nothing marked the server's checkpoint, so after another row was chosen the
  loaded one looked like the rest. Its row now carries `data-state` and a dot
  and a word (Loaded, Loading…, Load failed, Current). They sit on the name
  cell's second line, which every row keeps for its access label, so the
  badge never shifts a name or a row. `syncModelRowStates` writes it in place
  outside the rebuild key, so a poll changes one word, never the rows.
- The header said Max size over values labelled Reference size or Largest
  example. It now says Size; the row labels keep the distinction, and the
  header's Refine, Size and Speed carry titles.
- The cells' notes (sources, caveats, no GPU memory guarantee) lived only in
  `title`s, which keyboard, touch and screen readers never reach. Each radio
  is now described by a hidden span joining them. A row under the pointer or
  focus dots the noted labels; on every row at once, 23 underlines were noise.
- Each row's star and link were tab stops: 44 between a radio and Switch &
  load. They are now one roving stop, the chosen row's (the first row's while
  none is), as the gallery grid has one stop. The row holding the focus keeps
  its stop until focus leaves, so a star pressed by keyboard stays reachable.
- A row drawn in Favourites has a hidden "Favourite, " before its name, from
  the opening's grouping, so a star toggled meanwhile does not rename the
  radio. Groups are not `role=group` wrappers, which would break the
  `display: contents` grid. The second group is Other models, since the
  gallery's All models tick means something else.
- The section is named Models after its opener. The Checkpoint heading names
  only the radiogroup. The model link says it opens a new tab.
- A Reference or Unmeasured speed reads muted; only a category timed with
  these loading options reads at full strength.
- The Nunchaku format list said which card each format is for only in its
  options' titles. A line under it now lists both ("NVFP4: RTX 50
  (Blackwell); INT4: RTX 20 to 40") and describes the select. It sits
  outside the select's label, which would otherwise add it to the name too.
- From 1800 px the picker grows with the wide tier's type, to 1200 px, so the
  Speed basis no longer wraps to three lines.
- The picker's rules moved to `styles/model-picker.css`, linked right after
  `style.css`, the position they held in it.

On a fresh browser visit, the first accepted status opens Models if the server
is idle and unloaded or has a load error. A ready model, an active load or work
elsewhere keeps it closed. This decision is made once per page visit: later
polls, manual Unload and a dismissed picker never reopen it. Generation waits
while the picker is open, even if focus was on the page body when it opened.
Otherwise Ctrl+Enter could submit a restored draft to the previous
checkpoint while the suggested checkpoint appeared selected.

Closing that automatic opening used to read as an equal finish beside Switch
& load: Generate then loads the running checkpoint, but only the switch route
saves, so a server started with `--model` on an open checkpoint went back to
the saved or gated default at the next plain start (first-run review F2).
The automatic opening's note now leads with "Switch & load saves this choice
for the next start; closing the panel saves nothing." while unloaded or
failed, unless a failed load's detail or another message leads, until a press
is accepted or the picker closes; a hand opening never says it. It is a sentence
in the note's reserved height, beside Switch & load's existing primary
styling, so nothing moves.

Hovering a row in the open checkpoint list made the highlight jump a few rows,
first up, then (after a fix that stopped polls reassigning unchanged values)
down. That fix had the wrong cause. Chromium's source shows a same-value
assignment never reaches an open native popup, and on any refresh its list
re-selects the row under the last pointer position. A still pointer can only
land on another row when the rows move: the popup is a separate window that
Chromium re-anchors (rewritten in M154), or rows are added or removed. Page
code cannot correct the window's placement, so the picker's selects now use
`appearance: base-select` (Chromium 135+) and draw their lists in the page,
where hover is plain `:hover`. Other browsers keep native lists. (The
checkpoint dropdown has since become the table above; the loader selects
keep this treatment.)

An in-page list moves under the pointer (and loses its focus) if its options
are rebuilt while open, so while any picker list matches `:open` catalogue
replies and a status write to that list wait for it
to close, then land. The other controls take a server change at once, so a
checkpoint picked from the open list still sits on the new loading options.
Its keys now reach the page, which leaves them all to the list: Escape closes
the list rather than the picker or the prompt check, and Ctrl+Enter runs nothing. Unchanged catalogue
replies keep the existing option nodes. `modelPickerAppliedSettings` still
limits poll writes to fields that changed; a catalogue reply records what it
installed, or the id it asked for when the list lacks it, so an off-catalogue
runtime id is requested once instead of rebuilding the list on every poll.
Edits made while a poll's own catalogue refresh is in flight are merged, not
replaced, and a failed list retries every ten seconds while the picker is open.

The speed fact uses the retained RTX 5080 records in `docs/verified.md`, including
the October 5 Animagine sample that the anime guide previously omitted. It
shows Fast (up to 15 s), Medium (over 15 through 45 s) or Slow (over 45 s), based
on the upper time of the recorded roughly 1 MP sample, plus that sample's
time and area. WAI retains its 1.38 MP portrait. Exact checkpoint variants and
quantization/format/platform/offload determine whether the sample matches.
Until 2026-10-09 an unmatched setup kept the sample's category and changed only
its basis ("NVFP4 reference"), so on Windows Krea 2 Turbo read Fast ~15 s for
FP8, and for BF16 with sequential offload too, from a 4-bit Linux sample. The
category is now only a matched sample's. Otherwise the word is Reference, or
Unmeasured for BF16 or sequential offload (too far from any sample to call),
with the sample's time kept and a plain basis naming what differs ("timed on
4-bit Linux build", "timed with FP8, model offload"). The closest sample is
picked by exact quantization/format, then its family (4-bit against torchao),
then platform, then offload, so INT8 on Linux borrows the Windows FP8 sample
rather than NVFP4. Busy-CPU first-image samples say First run, busy PC, and since 2026-10-12
get no category either, only Reference with the time kept: Animagine and
Illustrious, SDXL twins at 0.22 s a step, read Medium and Fast from them,
and schnell's 27.3 s, 19.5 s of it the first step, read barely faster than
Krea dev's warm 42 s. Their notes give the recorded per-step figures and no
longer call them upper bounds (Illustrious took 15 s at the same settings
on 2026-09-17). The 2026-10-25 quantization and offload table's identical
repeats (fp8, model offload, Windows, other apps running) replaced the busy
first runs of Animagine (7.60 s), Illustrious (7.61 s) and Z-Image Turbo
(10.17 s), and gave FLUX.2 klein base 4B (57.95 s, Slow) and ERNIE-Image
Turbo's FP8 (13.14 s) their first Windows samples, each note naming the
process's first render too (`GEN#70`, 2026-11-13). Only schnell keeps a busy
first run. The table's repeats for checkpoints that already had a warm
sample (klein 4B 4.70 s against 10.2 s, Kohaku 7.85 s against 9.68 s, the
other SDXL and Anima rows) were left as they were: the category is the same
either way, and those samples were already warm repeats.
Missing timings say Unmeasured and show default steps, never an extrapolated
speed from those steps. The tooltip preserves settings, date and warm/cold
caveats, without file paths. These are single prior runs, not a controlled
comparison, live ETA or measurements at the maximum MP shown beside them.

Since 2026-10-30 (GEN#38) the Speed note also gives this gallery's own
history of the checkpoint under the chosen quantization: the median seconds
per image at its most-used size and step count, over its latest direct Eager
renders. It is labelled as history, never a category: rows record neither
the offload mode nor whether an image was a process's first, so neither can
be filtered out, and the median is what keeps one slow first image from
moving the figure. It goes in the note and the description only, written in
place, so no row grows or is rebuilt under the pointer after a render.

The catalogue also reports Hugging Face access (2026-10-09). The `--menu`
printed each entry's gate, but the browser picker that replaced it did not, so
Krea 2 Turbo's manual approval surfaced only as a failed load, after the
switch had already released the working model. `details_for` maps the gate
word: click-through is Accept licence, manual approval is Needs approval
(which can take days), other entries and lite-infer re-uploads Open, a custom
id Unknown; the note says what to do on the model page. It is a catalogue
fact, not a Hub or cache check: a network check would hold up the cold
catalogue.

The gate word says a repo is gated, not whether this sign-in has been let
in, so a switch now asks before it lets go (2026-10-19, `hub_access.py`).
Switch & load and Apply & save to another checkpoint call
`main._refuse_hub_access` after the cheap busy refusals and before anything
is saved, reserved or unloaded. Files already complete in the cache
(`model_info.download_facts`' "complete", the same inventory the picker's
cache fact reads) ask nothing. Otherwise each Hub source the checkpoint's
download recipe (`model-downloads.json`) names is asked once: a HEAD on one
required file at the recipe's revision, a descriptor where one is listed, so
a pinned commit, a single-file repo (NetaYume, WAI, Anima) and a second
source the load borrows from (Z-Anime's Z-Image) are checked as the loader
fetches them; a recipe without a file list, or a custom id off the
recipe, gets the repository's auth check; a local path gets nothing. A
`GatedRepoError`, a 401/403, a missing repository or a missing pinned
revision refuses the switch (403, or 404 for not found) with a sentence
naming the checkpoint, the refusing repo (when it is not the checkpoint's
own), the catalogue's gate step on the model page, `uv run hf auth login`,
and "<running model> is still selected"; the page shows it as any refused
switch, in the picker note and the error line, so no page code changed.

An answer that settles nothing never blocks: offline, `HF_HUB_OFFLINE`, a
connection error, a 5xx, a file the repo lacks, or no answer within
`hub_access.CHECK_SECONDS` (9 s; each request 4 s) lets the switch go on as
before, and its load then says what failed (the load-failure card). One
inconclusive source does not hide a refusal from the next. The check runs
on a daemon thread (`detached`) and awaits; since admission is not yet
reserved, the route rechecks the revision header, `_switching`/draining and
`_refuse_busy_switch` after it. A change of loading options alone on the
same checkpoint asks nothing. The picker's access label stays the static
catalogue word: checking every row would put the network in the cold
catalogue. Tests never reach the Hub (`conftest.no_hub` stubs
`hub_access._ask`; unanswered, a switch goes on); the fake server never
asks it either, and `POST /api/fake/model {access: "gated"|"not_found"}`
refuses its switches for the page checks. Not checked on the real Hub from
here: the wording against a real refusal on a machine without access.

**Capability flags in the notes, and one table (2026-11-10, `GEN#56`).**
The picker said Style, Refine, Size and Speed; whether a checkpoint
inpaints, takes references or a LoRA, has a negative prompt, draws a live
preview or expands a prompt was found by loading it, and no document held
the catalogue side by side. The flags went into a note, not columns, as
the review asked: seven more cells a row would not fit beside the four the
table has. Each flag already has one place that decides it, so
`model_info.capabilities_for` asks those places by id and adds no
knowledge of its own. Two things had no cold answer. Expand's rule by id
lived inside the backend's method, so it moved to
`loading.prompt_expander_by_id` and the backend and the fake call it. The
live preview is decided by the loaded VAE's class, so `_LATENTS` names each
catalogue entry's latents in `latent_preview`'s own key and the flag is
whether a map is fitted for it; an entry added without one fails a test.
That table is from the loaders and docs/verified.md's records: frames were
seen on the card for FLUX.1 Krea [dev], Z-Image Turbo, Z-Anime, the three
Anima variants, NetaYume and NewBie, and their absence for SDXL, ERNIE and
FLUX.2 [klein]; the other rows carry their family's answer, unlooked at.
docs/usage.md's table is generated from the same function and a test
holds the document to it. A change to usage.md alone runs no tests (it is
documentation to `tools/ci_changes.py`), so a hand edit inside the markers
is caught at the next code change, not in its own pull request;
`tests/tools/test_ci_changes.py` names that exception. Closing it means adding
the file to `_TESTED_PROSE`, a CI-definition change left for Matt.

That Qwen-Image fits this card only as its 4-bit Nunchaku build was said
only in a code comment; on Windows its row offered FP8, INT8 and BF16 with
the first-load sentence and nothing else, so a first try could start a
download of tens of GB that ends in an out-of-memory error or a spill
(review, 2026-10-12). `details_for` now carries a `fit` word and note from
the catalogue's own record for the official repo ("Over 16 GB"; the 20B
transformer is about 20 GB at one byte a weight), shown beside the access
label and in the picker note while the row is chosen. Switch & load is not
held for it: sequential offload was unmeasured, not known to fail, and the
note is in front of the button before the press. Measured 2026-10-25
(`docs/verified.md`, Checkpoints, "RAM at the load"): on this 64 GB machine the
fp8 load with sequential offload stopped at a 4 GiB free-RAM guard at
transformer shard 6 of 9 (46.0 GiB working set, 56.1 private), before
anything reached the card. BF16 with sequential offload was not tried; by
estimate its weights exceed the free RAM. The button is unchanged; the note
(and `docs/rules.md`) said it 2026-10-25, in place of "unmeasured".

The INT8 description said "slightly softer", which nothing on the card
measured and the loader's own comment contradicts (int8 tends to be more
accurate, fp8 keeps more range). It now says what is known: the same size as
FP8, not yet compared on this card. Compared on the card 2026-10-25 on
sixteen checkpoints (`docs/verified.md`, Checkpoints, "Quantization and
offload": the card cost of FP8, 3-10% faster a step, nearer BF16 by mean
difference on 14 of 16); not FLUX.1, Krea 2 or klein 9B, whose int8/fp8
loads stopped at the RAM guard or were not tried, nor Qwen-Image, no mode of
which was measured on Windows. The wording in
`loader_choices.py`, `docs/rules.md` and `docs/usage.md` was updated
2026-10-25: the same size as FP8 and, "where compared (not FLUX.1, Krea 2,
klein 9B or Qwen-Image)", a little faster and usually nearer BF16. So were the other
lines those runs made stale: `docs/rules.md`'s "never run over Nunchaku"
for the inpaint profiles (no code refused it; the class ran over Nunchaku
Z-Image Turbo and Krea dev), and its and `model_info.py`'s "sequential
offload is unmeasured" for Qwen-Image (fp8 with sequential offload stops at
the RAM guard during the load; BF16 sequential untried).

The quantization and offload explanations were vaguer in the browser than in
the menu, while the menu's figures were Krea 2's (~13 GB peak, ~25 GB in BF16)
and would be wrong for the SDXL rows. `loader_choices.py` now words both once:
FP8 and Model offload are recommended for a 16 GB card, BF16 and No offload
need the most VRAM (24 GB+ for FLUX-size models), with no per-model figures.
Changing draft offload settings refreshes these facts as changing quantization
does, without applying either setting or loading a model.

Each row's star saves a favourite on the server immediately (`UI#52`,
2026-11-12; below). The table groups
Favourites first and Other models after, without duplicating rows, but only when
it is drawn for an opening (or while the picker is closed): a star pressed in
an open picker changes in place, because regrouping then would move the row,
and the next one, under the pointer. The canonical catalogue id keys the star so
ordinary and Nunchaku formats share it; Anima Turbo and Aesthetic retain their
distinct identities. Starring preserves the choice and unsaved loader edits,
does not load weights, and keeps button focus. A table rebuilt for new loading
options returns focus to the same model's control, since losing it would close
the picker. A refused write keeps the press for this page and says so in the
note. Another device's stars arrive at the next read (the page's start and
each opening), changing stars in place and the grouping at the next opening;
the page's first set, when a slow or refused start read leaves it to an
opening, is no exception, since a finger, the focus or an open list may be
on a row (`:hover` follows none of them).

Favourites moved from per-origin localStorage to the server on 2026-11-12
(`UI#52`): the LAN address, the HTTPS route and the phone each had their own
set. `backend/model_list.py` (which replaced `backend/model_favourites.py`) keeps one set of canonical ids per gallery
database, in `auradream.model-list-<db>.json` beside it (reading a legacy
`auradream.model-favourites-<db>.json` read-only as a fallback until the first
list write), as saved
searches keep theirs: bounded (200 ids of at most 512 characters), atomic
replace, its own cross-process reservation, independent of gallery
maintenance, model admission and the GPU gate, and behind the passcode like
every route. A press sends only its own entry (`{model_id, listed, seed}`,
`ModelListChange` in `backend/schemas/model_list.py`, replacing the earlier
`{model_id, favourite}` payload), a set
operation, so it never undoes another device's star and needs no expected
revision; the set's revision moves only when the set changes, and the page
takes an answer only when it is not older than one it has read, so a late
reply never undoes a newer one. One star's writes go one at a time: a press
while that star's write is on its way only records the wish, sent when the
answer comes if it still differs, since two quick presses sent together
could reach the server's threads in either order and leave the star against
the last press. The old localStorage set is only read now,
for a one-time offer (explicit, dismissible, never automatic) to merge it in;
its answer is remembered in `auradream.model-favourites-import.v1`. The offer
is decided as the picker opens, never while it stays open, and a press keeps
its line's height until the next opening, so nothing moves under the pointer.

Group by type (2026-10-31) lists rows under their Style column's word
(Photorealism, General, Anime, Stylised anime…) in catalogue order.
On 2026-12-15, as the supported catalogue grew past 30 checkpoints, the Models
panel replaced Favourites with a curated **Your models** list backed by
`backend/model_list.py` (`/api/models/list`, `auradream.model-list-<db>.json`)
and an inline **Add models** catalogue mode (`data-mode="browse"`). Existing
`auradream.model-favourites-<db>.json` files carry over read-only until the
first list write; removing a row in Your models is list-only (never deleting
cached weights), held on the active checkpoint, and keeps its row height with
an inline **Undo** until Models closes so nothing below shifts under the
pointer. Download state needed no grouping:
each row's third line already says On disk, Part cached or Not cached.

These details require no weights or tokenizer load. Unsaved picker edits
survive status polling; a changed server revision retires them. Another
tab's switch did that without a word: the chosen row simply moved to the
new checkpoint (review, 2026-10-12). The note now says "<new> was selected
in another tab or window; your unsaved choice (<old>) was dropped." (or
"your unsaved changes were dropped" for loader edits alone), unless the
new settings are what was chosen. Until
2026-10-09 one dirty flag froze every field, so after an offload edit another
tab's checkbox-only save (no revision change) never showed, and the next
Apply & save sent the old checkbox back. Edits are now per field, and the
others keep following the server. A choice lost to a catalogue for other
loading options also stayed lost: changing back left no row chosen. The last
deliberate choice (`modelChoiceIntent`) now returns by exact id, or by
canonical id to the same checkpoint's other build (Nunchaku formats).
Quantization catalogue requests use an epoch so delayed responses cannot
restore an obsolete list.

The first opening focused the body until the rows arrived, and the rebuild
put the focus back before checking the chosen row, so it landed on the
first row: one arrow key changed the checkpoint to one never looked at.
And `preventScroll` left a chosen row low in the table out of sight, with
nothing visible checked or focused. The rebuild now checks first, and
opening (or a rebuild's refocus, unless the pointer is on the body) scrolls
the picker's own body to the focused row below the sticky head. That is the
newly opened popover showing its current entry, not page scrolling: the
window never moves, and a hovered body is left alone.

The note under the actions said the wrong thing at the wrong time (review,
2026-10-09). "Settings saved" was wiped by the revision its own switch made,
a few seconds later, and named nothing; a failed Switch & load left it or the
generic first-load line, with the failure only in the viewer under the
picker; a refusal stayed after its reason had gone; a failed catalogue read
"still loading"; the live note repeated the first-load sentence on every
opening; and Apply & save unloaded a loaded model without a word. The note
now holds a request error, a refusal while its reason holds, the server's
`switch_error`, a failed load's detail, or an accepted press's outcome by
name with the `startup_overrides` that beat it, then Loading, the unsaved
edits or the server's state. Holds stay in titles. The revision reset keeps
the outcome only for this page's own switch; a failure replaces it. There is
no load timer: status has no load start, and a page clock would disagree
with another tab's. Apply & save's title and the table's help say what it
unloads. The startup checkbox moved from under 23 rows to the footer, and the
help went `.sr-only`, read with the table but not announced. Edits kept
across a closing looked like the running settings; the note now says
"Unsaved changes" with the server's settings and a Revert floated into its
first line, where its scrolling never hides it. `startup_overrides` reports
only which preferences an explicit model set aside, not whether it was the
saved model, so the sentence says both cases.
CPU and fake-browser checks establish these transitions, not real GPU load
times, memory release or image quality.

The picker shows the chosen row's own images (2026-10-09). The table's Style
column says "Photorealism" or "Anime" in a word; what a checkpoint actually
makes, at the settings this machine used, is best answered by the pictures it
made. They are in the gallery already, but the picker covers the gallery,
and finding them there meant closing the picker, ticking All models and
typing a search, then opening the picker again to choose. So the strip is
inside the picker, under the table and above the startup checkbox, or a
column on its left on a wide enough window (below): "Made with
<name> (<count>)", the newest pictures, and See all. It follows the
chosen row, not the server's checkpoint, and changes nothing until a press:
choosing a row only reads. See all is the explicit way out, closing the
picker and pointing the real gallery at that checkpoint.

Which images belong to a checkpoint is the server's: `/api/gallery?model=`
is the gallery's own exact scope (`model_id = ?`, Anima's are not
Anima@aesthetic-v1.1's), in place of the running checkpoint's and of
`all_models`. See all writes the same scope as one search word,
`model:=<id>`, since the box's `model:` is a substring and
`model:circlestone-labs/Anima` would also count the Aesthetic variant; the
grid's count is then the strip's. It is a gallery read, not model work, so it
is in no model-route list: it answers while the server is cold, loading or
switching, and under a stale revision. Bundle maintenance refuses it like
every gallery read; the strip says so in its own box and a status poll asks
again. The strip asks for only the pictures its grid holds whole (up to 24:
the grid's resolved columns times the rows its height takes, measured when
the request goes), after a 180 ms pause on a new choice, so
arrowing through the rows asks once; a newer choice aborts the older request,
and an epoch drops a reply that still arrives. The old pictures wait dimmed
and inert until then, rather than leaving a gap.

Under the table the strip has a fixed height (a head line and one row of
`--model-shot` pictures, smaller on a window under 640 px tall), filled,
empty, failed or waiting alike, so the checkbox and the actions never move
under the pointer. There it took about 95 px from the table at 1400x900,
and its 64 px squares (40 on a short window) were too small to tell one
picture from another; the gallery's own smallest cards are 150 px. The
gallery under the open picker is covered and cannot be used anyway, so on
a window with room (from 1280 px wide, 2026-10-09) the strip is a column
on the picker's left instead: the picker grows leftward by it, the pictures
are `--model-shot-side` (the gallery's S density: 150 px, 150-180 px from
1800), two across, three from 1800, in as many whole rows as the picker's
height holds - four rows of two (8 pictures) at 1400x900, six of three (18)
at 2560x1305. The table side keeps its 900 px (900-1200 px from 1800) and
its layout and gets the strip's height back: its body shows 653 px at
1400x900, nine rows from FLUX's. The column is out of the flow (absolute in
the picker's padding box, which `padding-left` reserves), so the table side
alone sets the picker's height and the column clips to it; nothing it holds
moves the table side. The 900 px table, the 341 px column and a gutter
each side make 1277 px, and `100vw` counts a classic 17 px scrollbar that
the right-aligned picker's containing block does not, so the picker's
width keeps 17 px back from it: from 1294 px all of it fits whole. The
first cut was 1300 px, which left a 1280 px window - a 1920 px laptop
screen at 150%, a common one - with the 64 px strip; from 1280 the table
side gives up to 14 px instead (886 px at 1280), which it already does on
any window under 936 px with the strip, and the left edge keeps its
gutter. Under 1280 the strip stays under the table. This is the picker's
own layout breakpoint, not the wide tier's scale, which is why it is not
at 1800. Between 1280 and about 1850 px the wider picker also covers part
of the settings panel, not only the gallery (from 465 px at 1400x900 its
left edge goes to 126, over the panel's last 222 px): the picker already
closes on a press outside it, and the panel cannot be used through it
either way, so nothing is lost that a press elsewhere did not already
give back. Three columns from 1800 make the picker 1399-1407 px of 1764
there and 1756 of 2524 at 2560; a fourth would leave about 200 px of the
window at 1800. The DOM, and so the tab order (link, See all, one picture
stop, checkbox), is the strip's in both places. Whole rows leave a band
under the last at most a picture high (about 145 px at 1400x900, under
four rows of two); a cut row would say there is more to see in a way the
count and See all already do.

The first column did not follow a resize while the picker was open: a
picker opened at 1200 px (twelve in one row) and widened to 1400 drew those
twelve into a two-across column holding eight, its fifth row cut through,
and one made shorter kept a bottom row clipped from view but still in the
arrow keys' walk. `refitModelShots`, on the window's resize, now drops the
oldest at once when fewer fit (newest first, so what stays is what a
request would answer) and, when more fit, asks again in place after the
resize rests, the pictures shown staying undimmed meanwhile.

The column also made a press on the picker's blank space a way to lose a
choice. A press on something unfocusable moves the focus to the nearest
focusable ancestor, or to the page; the picker's focusout close then saw
the focus leave and closed it, unsaved choice and all. `#model-picker-body`
was already `tabindex="-1"` for this; the strip's band under the table had
the same gap but was 64 px high, while the column's blank space under a
short set of pictures, or its empty or failed line, is most of the
picker's height. The footer, which holds the strip and so the column, is
`tabindex="-1"` too (no outline on it). The pictures
are one tab stop (arrow keys walk them), like the
table's stars and links, so Tab still reaches the actions in a few presses. A
picture opens in the lightbox, which is modal and above the picker; the
picker's outside-press and focus-out closes ignore it while it is open, the
user's own close focuses the picture again, and a close that hands the page to
something else (Reuse, Refine, a search) closes the picker too. A delete
anywhere (`forgetImages`) asks again for what is left.

A first visit with no Hugging Face sign-in (`GEN#41`, 2026-11-03) used to
meet the gated default first: Switch & load, the recommended finish, then
failed after a wait with the gated message. The open Z-Image Turbo is now
preselected in that case, but only as the picker's unsaved choice, not as
a new server default: changing `DEFAULT_MODEL_ID` would move the CLI, the
environment's meaning and every existing user's plain start, and a
sign-in made later would not bring the default back. The server decides
when (`open_model_suggestion`: the default, chosen by nothing, nothing
saved since, no token by its presence alone) and the page only presents
that id. The token is never read: a present but refused token still
meets the default and the switch's own access check, as before. The row is
not scrolled to, since the catalogue answers after the picker has
appeared and a scroll then could move a row under the pointer; the note
names it.

## The loader is model-agnostic

**Custom checkpoint class admission (2026-10-27, `INP#11`).** The optional
`loading.unused_components` read deliberately falls back to loading everything
when an index is unavailable. It cannot guard instruction editors: a transient
read failure could otherwise download/load an editor before the post-load
class check refused it. Non-catalogue Hub ids and local trees now require a
separate successful index/class inspection before any pipeline weights move.
Unreadable, malformed or unavailable editor identity fails that load; a retry
must pass the same inspection. Known catalogue ids and their enumerated
Nunchaku variants keep their existing path. The official Kontext and base
Qwen-Image-Edit ids also refuse immediately, including case variants. No
editor is added to the catalogue or enabled by these guards.

The loader is model-agnostic: `DiffusionPipeline.from_pretrained` resolves the
class from `model_index.json`, and `_component_libraries()` reads the same file
to decide which components to quantize and with whose `TorchAoConfig`. FLUX
layouts therefore pick up `text_encoder_2` (T5) automatically.

## Browser settings and the optional start-up menu

**A bare `python -m backend.main` starts without questions** and restores the
browser's saved loader settings. Explicit `--model`, `--quant` and `--offload`
flags win over explicit `AURADREAM_*`, then saved settings, then defaults.
The saved values are one choice for one checkpoint: filled one by one, a small
model saved with BF16, no offload and auto-load turned `--model
krea/Krea-2-Turbo` into a ~25 GB unoffloaded auto-load. An explicit model other
than the saved one now sets all four aside, with a warning; explicit loader
flags still apply. The launcher records which values were explicit
(`AURADREAM_STARTUP_OVERRIDES`, reported as `startup_overrides`) so the
page can say a saved choice will not apply to a start like this one.
`--defaults` skips the saved file; `--menu` opts into the legacy terminal picker.
A missing or malformed preference file does not block startup, and a saved
Nunchaku configuration is ignored on Windows so the browser can open and repair
it. Preference writes use a same-directory temporary file and atomic replace.
`settings` is frozen at
import, so `launch.configure()` runs from a `__name__ == "__main__"` guard
placed *before* `main.py`'s own package imports - the same reason
`generate.py` applies its flags before importing `backend.config`. Both entry
points take the flags from `launch.add_model_arguments`, so they cannot
drift. Imported `backend.main` (tests or a custom uvicorn entry point) still uses
its supplied environment directly; remembered launch behavior belongs to the
documented `python -m backend.main` entry point. The optional menu asks
quantization first because it decides the repo family:
`nunchaku` (offered on Linux only) lists the lite-infer re-uploads for the
families that have one and asks nvfp4 or int4; the environment's values are
the marked defaults, so `wsl/env.sh` still gets what it set on a bare Enter.
The saved choice fills those defaults too, so the menu's model never met
the saved one: with Anima saved as BF16, no offload and auto-load, Enter,
FLUX.1 Krea [dev], Enter auto-loaded FLUX in BF16 unoffloaded, while the
command the menu printed for the same start would not have, and the page
said the saved options were set aside (review, 2026-10-12). A menu pick of
another checkpoint now sets the saved auto-load aside, recorded as `--menu`,
as an explicit `--model` does; quantization and offload are the menu's own
answers.
`wsl/serve.sh` forwards its arguments. `wsl/env.sh` marks loader values it supplied
as defaults, allowing saved browser settings to replace those unchanged defaults;
actual environment overrides keep precedence. The standalone CLI still receives
the WSL defaults and never reads browser preferences.

The Linux server launcher prepares remote-kernel trust before diffusers freezes
its import-time flag, because Nunchaku can now be chosen later in the browser.
An explicit false remains in effect and Nunchaku is refused before unloading.
This does not import diffusers or load kernels on startup; only an explicit
Nunchaku selection reaches that loader. The standalone CLI retains its original
startup-quantization behavior.

The page names the running checkpoint by this catalogue's label
(`ModelStatus.model_label`, by exact id, through the page's `checkpointName`,
which the topbar, the prompt check's head, the facts' Model row, the load
card, a Reuse's note and its ⚠ title, Expand's running line and the Refine
dialog's lines share), not the repository's last segment: NetaYume v4 read
"NetaYume-Lumina-Image-2.0", the parent's name, and Z-Anime Base and Anima
Turbo v1.1 lost their versions (2026-10-05); a Reuse's note and the dialog's
lines still did after the topbar had changed. Off the catalogue it is still
the id's last part, and another checkpoint's records are named by their id's
last part, since the status labels only the running one. The public id stays
in every title, row and PNG chunk.

## no_grad, never inference_mode

**Use `torch.no_grad()`, never `torch.inference_mode()`, around the pipeline
call.** Model offload moves components across devices inside `forward()`, and
torchao's quantized tensor subclasses trip torch 2.13's storage-aliasing guard
when that happens under inference_mode. The failure surfaces deep in
`torchao/utils.py -> return_and_correct_aliasing` as "Attempted to set the
storage of a tensor on device cuda:0 to a storage on different device cpu".
This is also what the `Unable to import torchao Tensor objects` startup warning
is pointing at.

## Seeds fit in a double

Seeds are drawn from `2**53 - 1` (minus the largest sweep), not `2**63 - 1`:
JSON numbers are doubles, so a 19-digit seed came back from `res.json()`
rounded and Reuse then generated a *different* image while claiming to
reproduce one. The wrap modulus stays at `2**63 - 1`, the seed column's
bound, so a hand-entered `2**60` is still itself. Both live in
`backend/seeds.py` because the draw, the per-image offset and the generator
must not drift apart.

That holds from the CLI. The page holds a seed as a JavaScript number, so a
Seed typed past `2**53 - 1` - 9007199254740993, or a 64-bit seed pasted from
another tool - was sent as its rounded neighbour, which ran and was
recorded while the box still showed the one typed (2026-10-12 review, R24).
`startJob` now refuses an integer seed that is not `Number.isSafeInteger`
("use a smaller seed, or the CLI"), and the Seed box's `max` is that bound.
The refusal is the smaller change: the rest of the page holds seeds as
numbers, so sending the box as a string would fix one path of many. It
refuses the few seeds past that bound a double does hold exactly (`2**60`)
too: once a seed is a number, the page cannot tell one that was itself from
one already rounded - a CLI record's 19-digit seed comes back from
`res.json()` rounded, and Use seed would put that neighbour in the box.

## One generator per image

A batch gets **one generator per image**, seeded `seed + i`. diffusers draws
each sample from its own generator and collapses a one-element list back to
the scalar path, so image *i* is identical whether it came out of a batch or
a solo run of its recorded seed. One shared generator made the per-image
seeds in the gallery unreproducible.

## AURADREAM_DEVICE reaches the offload hooks

The offload hooks are handed `AURADREAM_DEVICE` explicitly (when it is a CUDA
device) and `describe()` reads that card's name and memory: given no device,
diffusers resolves its own accelerator, which is always GPU 0, so `cuda:1`
used to load onto cuda:0 while the status line described cuda:0 as if that
were the setting.

## Peak memory per image

**Built 2026-10-24 (`GEN#15`, `docs/maintainer/plans/plan-peak-vram.md`).** Each image
records the most GPU memory PyTorch's caching allocator held during the
`generate()` call that made it, allocated and reserved, in bytes, on the
row and in the chunk; the lightbox's Created row shows the allocated
figure. Matt hand-recorded peaks in `docs/verified.md` while nothing in the
app read `max_memory_allocated`; now every ordinary render is a note.

- **Per call, not per image.** A text-to-image batch is one pipeline call,
  its images indistinguishable in memory, so a batch's rows share the
  call's pair and the facts say "of its batch". A refine batch, one call
  per image, shares the cell's too: per-image peaks there would differ by
  call order (the first VAE encode leaves the VAE resident), not by image.
  The duration divides by the image count; a maximum does not.
- **In the backend.** Neither the worker nor the CLI imports torch, and the
  fake must be able to answer, so `last_peak()` is an optional backend
  method like `start_sigma`, rather than a changed `generate()` return
  type. The counters reset before the LoRA swap and the Anime6B pre-pass,
  which count; the load's own allocations are before the reset.
- **Bytes, absent when unknown.** Exact, as torch answers; no "unknown" on
  every old row, and a chunk without the keys reads the same as one from
  before them. A result, so a bad value anywhere is NULL, never a refusal.
- **Not a fit test.** The allocator sees neither the CUDA context nor
  workspaces outside it, the desktop's share, another process (the critic's
  `llama-server`), nor Windows' spill into shared memory as such: a spilled
  run shows a plausible peak and a slow time. A CARD run still reads
  whole-card and shared memory.
- **Not searchable**, by Matt's rating of that kind of search (Never), and
  no part of the reproduction set, so no key, run id or Resume count moves.

## Opening AuraDream while the PC is silent

Added 2026-11-04 at Matt's request ("offline and app feel"): opening the
home-screen icon while the PC slept showed Safari's "can't connect to the
server" after a long wait, which read as a broken app. A page already open
had its own words for it (`goOffline`, "server not answering — retrying"),
but nothing answered a fresh visit.

`web/sw.js` is a service worker that answers only the navigation to `/`.
The network always goes first; only a network error, or no answer within
six seconds (a PC asleep on Wi-Fi leaves the connection hanging much
longer), gets `offline.html`, which names the host, says what to check,
retries every five seconds and at once when the phone wakes, and opens the
page on the first answer. Any answer is the server's, a 400 from the host
check or a 500 included, so the worker never hides a real refusal behind
"not answering".

What was not taken, and why:

- Caching the app shell (cache first, or stale while revalidate). The page
  is 70-odd scripts and stylesheets that change with every `git pull`, and
  the server keeps no compatibility with older pages: a cached page talking
  to a newer server would fail in ways no test covers. On a LAN the shell
  costs little; one revalidated navigation adds next to nothing. A cached shell with the server gone would also show a gallery and
  composer that can do nothing.
- Serving the cached app instead of a page of its own. Booting the whole
  page against a silent server leaves every panel's first request failed,
  and recovering it means running the boot again: a reload, which the
  offline page does anyway.
- Leaving the worker's fetch to the HTTP cache. `/` sends no
  Cache-Control, so Chrome treated the page as fresh by its Last-Modified
  and, in the first browser check, served the whole app from the HTTP cache
  with the server stopped: the topbar's red "server not ans…" over a page
  that could do nothing. The worker's fetch is `no-cache` (a 304 when
  unchanged); the page's own headers are left as they were, so a browser
  without the worker behaves as before.
- `/static/sw.js`. A worker's scope is its own directory, so it could not
  answer `/` without a `Service-Worker-Allowed` header; `/sw.js` is a route
  of its own, `no-cache`, and not activity for keep-awake.

A service worker needs a secure context: 127.0.0.1, localhost or HTTPS.
A phone opening `http://192.168.x.y:7860` is not one, and Safari refuses to
register the worker there, so on the phone the offline page needs AuraDream
behind HTTPS (a reverse proxy with a certificate the phone trusts, for
example); `app.js` does not try elsewhere. The open page's topbar state
works on every origin.

## Releasing the model after idle minutes

`GEN#50` is opt-in through `AURADREAM_IDLE_UNLOAD_MINUTES` (0, off).
One event-loop timer checks every 15 seconds and calls the same unload
operation as the Models button. Its activity clock is KeepAwake's, including
its exclusions for timed page polls; turning off the power inhibitor does
not turn off activity tracking when idle unload is enabled. Time spent
busy never counts towards the idle interval: a long job gets a full idle
interval after it finishes.

It waits while any job, card holder, load, switch, bundle, counted worker
hold or model-dependent request is present. Unload reserves the selection
before its first threaded await, so a new Generate, Load or switch cannot
enter during cleanup. The timer is stopped and any admitted unload drained
before shutdown tears down the worker. A refusal is retried at the next
tick; a failed attempt is logged once until a successful check.

Status reports the configured minutes and whether this process most recently
unloaded for idleness. The page says "released after N idle minutes" beside
the checkpoint. An explicit Load or switch clears that explanation. This
releases the model and the prompt helpers as manual Unload does; it promises
neither a process-RAM reduction nor a measured card result. CPU/fake tests
own admission, activity, cleanup and lifecycle; no GPU run is needed to
enable the default-off setting.

