# Design notes — Jobs, grids and CLI

[All design notes](../design-notes.md)

## CellKey and run_id

**Optional reproduction fields widen `CellKey`, and `run_id` survives each.** The key is
(prompt, negative, steps, CFG, mu, true CFG, references, LoRA, refine,
mask, upscaler, execution, canvas/crop, seed), with `grid.reference_key` (ids in order), `grid.lora_key`
(`name@weight`), `grid.refine_key` (`id@strength`) and `grid.mask_key` (the
hash, the inpaint's; `outpaint:<spec>` for an outpaint; either followed by
`+bbox16:32@1` only when just the masked area runs, so the crop took no new
slot and changed no existing id). The composite elements are spelled once and built
from a request in `grid` and from columns in
`storage.completed_cells`. `run_id` names a cell by the **shortest** key
carrying all its non-None optional elements - it drops true CFG, references,
LoRA, refine, mask and upscaler from the right while they are None. Shape is
removed for uniform centered runs, and absent execution is explicitly
removed before that shape handling. An interior None before a mixed-size
or noncenter shape cannot be removed by trailing trim; retaining it would
rename existing runs. The execution slot precedes shape, keeping shape at
`[-2]` and seed last. Thus a grid using none of
them is still named by the six-element key its images have carried since
before any of them existed, and a refine run keeps the id it had before the
mask existed (pinned in `tests/backend/test_conditioning.py`). `duplicate_count`
rewrites the refine element to its start index and keeps every element
after it; it once assumed the seed followed refine directly, which would
have counted two masks over one source as duplicates, and counts two
paddings over one mask as two pictures. A weight axis
with no adapter selected is not an axis: `applied()` puts `lora_scale` back
to 1.0 where `lora` is None, or two cells that differ on a number no pixel
depends on would split the resume key, and `_sampling_values` returns the
single value rather than the parsed list.

## One worker thread

Generation is serialized through a one-thread pool — the GPU cannot usefully
run two at once.

## A job outlives the page; per-stream queues

A job outlives the page that started it. Each SSE stream gets **its own**
queue (`Job.subscribers`): one shared queue is destructive, so a reconnecting
client overlapping the stream it replaces would split the events and only one
reader would ever see `done`. The browser's automatic reconnect is left alone
for the first few failures, and `GET /api/jobs` lists what is still live, so a
reload reattaches instead of orphaning a sweep with no reachable id.

**A stream that gives up asks what became of its job.** It used to say "Lost
the generation stream. The run carries on - reload to pick it up.", which was
false whenever the server had died: a reload found nothing, and an overnight
grid's missing hours went unnoticed. After the five reconnects (or a reply that
was no stream - a restarted server's 404 closes EventSource at once) the page
probes `GET /api/jobs/<id>` (`gaveUp`): still there, it streams again (three
times at most, then says the job runs on but its progress keeps getting lost);
no answer, "Can't reach the server - it may have stopped", how many images
were saved, and the offline state takes over; a 404, "The server restarted,
and this job ended with it after N of M images" (M is the snapshot's
`planned_images`), Generate again or a grid's Resume for the rest, and the
gallery takes in what was saved. The live preview of the unfinished cell goes
with the stream, rather than sitting in the strip like a second result.
Where nothing of the job had reached the strip - its first frame had cleared
it - the viewer was then an empty box, still empty once the server was back,
the only words red in the panel; it holds a card now (`showLostRun`, styled
as a failed load's): what went, the same sentence, and Run it again where
this page sent the request, its refusal said in the card. An answering
server rewords it ("The server is back", or "restarted at 04:58",
`lostRunBack`), and the next job's first frame clears it. While the stream
reconnects, the job says it in the topbar's words, "server not answering -
retrying (2)", and nothing beside them that has stopped being true: no step
count, no time left, no mirror of it in the topbar, the tab's title the same
phrase and the strip's note too ("reconnecting... (2)" sat under the
topbar's phrase with a frozen "~19s left", and the tab said "Lost the job");
the next frame brings the counts back. A give-up with the server gone holds
"Server not answering" in the title.

**When the server does not answer.** The topbar used to stay green, with the
checkpoint's name, for as long as the server was dead, and every action said
"Failed to fetch". `api()` turns a fetch rejection - only that, never an HTTP
error or a slow reply, which a load's CUDA read can cause and `statusPending`
absorbs - into an Error with `offline: true` and "No answer from the Local
Diffusion server - is it still running?". A status poll that gets one turns
the dot red ("server not answering - retrying"), hides Load, and holds
Generate, Run grid, the Refine dialog's Refine and Unload (`aria-disabled`,
titled with the reason; a press says it and polls at once); Refine's preview
fails with the same words.
`showError` remembers which slots hold such a message (`offline`, set from the
text or by the caller), and the first answer clears them (`clearOffline`).
The lightbox's own picture is one of them: one that fails to load asks for its
record, and where the server is not answering (`serverOffline`, or the ask's
`offline` error) `#lb-error` says the same sentence as an offline message -
it had a second wording of its own - which the first answer takes back while
asking for the picture again (`retryLightboxImage`). Otherwise it says
"#N is no longer in the gallery." on an unknown image, "The file of #N could
not be loaded." where the record is still there, and "This image could not be
loaded." for any other refusal; the next picture that loads clears it.
`ModelStatus.started_at` is set once, at import: a changed value is a restart,
with or without a failed poll between, which a quick one leaves none of; the
page then says "The server restarted at HH:MM - the model is not loaded, and
any job that was running ended with it" where the panel's line holds nothing
more particular, forgets the queue, and takes in what the old process saved
(`prependFinished`). Load more stays the retry for a failed page and is not
re-armed.

## Atomic PNG writes

`save_image` writes `<name>.png.part` and renames only after the row commits.
`_write_lock` is per-process and `clear.py` is a separate one: mid-encode, a
plain `.png` is an untracked file for its orphan sweep to delete. The encode
sits *inside* the cleanup guard (a KeyboardInterrupt mid-encode is a
BaseException Pillow does not tidy), the cleanup only runs while the row has
**not** committed - past that the partial is the only copy of an image the
database already names - and the rename is retried over a few hundred
milliseconds, because on Windows a just-closed PNG is exactly what Defender
or an indexer holds open. The orphan sweep and `summarise()` glob the
directory *before* reading the rows (a file the scan saw has a row by then),
and sweep `.part` files only past `PARTIAL_SETTLE_SECONDS` (an hour): a
fresh one may be another process mid-encode. `_migrate` reads
`PRAGMA table_info` on every connection: its once-per-process flag, keyed on
the database path since 2026-09-07, still skipped an older backup restored
over the *same* path, and with `binned_at` in every live read the whole
gallery failed until a restart (review 2026-10-12, R36).

A stale partial is not always debris (2026-10-12). Past the commit the
`.png.part` is the image, and a crash or a failed rename between the row and
the rename leaves exactly that: `storage._settle` renames a stale
`<name>.png.part` whose row exists and whose `<name>.png` does not into
place and discards the rest. Its `thumbnails/<name>.webp.part` is not the
only copy of anything: the PNG is, and reindex's `thumbnail_for` encodes for
rows already tracked, so a kill mid-encode leaves a cut-short WebP that,
renamed into place, would stay the card's broken thumbnail for good (nothing
re-encodes one that exists). It is discarded, and the card shows the PNG. Bundle operations swept only their own leftovers, and the bundle
inventory refuses any `.part`, so one killed save refused the counts,
export and import for good, restarts included, with a message naming
neither the folder nor anything the page could do. `settle_partials` now
covers image and thumbnail partials at startup, at every bundle preview and
before each operation, and `clear_history` settles before its thumbnail
sweep (which would take the thumbnail of a PNG still named `.part`). A
`.part` the inventory still finds is a write in flight, and the refusal
says so with its folder.

A row whose PNG is gone refuses the bundle preview too, and its thumbnail
can outlive it, so the card looks whole. The refusal named only the file,
which no search key matches. `bundles.MissingImage` names `#N`, the folder
and the way out (the file back, or Delete permanently from the bin, which
is the only route that removes a row), and its 422 carries `image_id` and
`binned` beside `detail`, so the dialog's inline **Show #N** can search
`id:N` in the gallery or the bin. Archiving without such rows would be a
silent loss inside an operation that clears the gallery, so it is not done.

## Thumbnails have their own directory

WebP previews used to sit beside full-size PNGs, making a batch selected in
File Explorer include both. PNG filenames, metadata and gallery ids stay the
same; previews now live in `outputs/thumbnails/`, served by the existing
`/outputs` static mount. `init_db` moves only previews belonging to indexed
PNGs that still exist. `thumbnail_for` also moves them during recovery of a
lost index, before deciding whether a new preview needs encoding.

Migration preserves the thumbnail bytes, skips an existing destination and
leaves a locked file in place for a later startup. Record reads prefer the new
location and fall back to the old one, then to the PNG in the browser. Open
tabs should be refreshed after restarting. Both locations participate in
deletion and disk accounting; partial cleanup scans those two directories
with the same one-hour age guard. Directory creation belongs to writes, so a
clear or reindex dry run does not reorganize files.
The CLI's Resume lookup opens its schema-checking connection directly;
`init_db` stays after the generation dry-run guard for the same reason.

## Shutdown has to reach the sweep first

**Shutdown has to reach the sweep before uvicorn drains connections.**
uvicorn closes listeners, waits for open connections, and only *then* runs
the lifespan shutdown - and the browser's EventSource stays open until the
job emits `done`. So `jobs.shutdown()` (the cancel) sat behind the stream
that was waiting for it, and Ctrl-C printed "Waiting for connections to
close" for the rest of a grid. `main.Server`, the `uvicorn.Server` subclass
`main.run()` serves with, stops every active job in `handle_exit`, i.e. on
the signal itself (`jobs.stop_all("shutdown")`: `cancel_requested`, through
the cancel path as a budget stop is, with `stopped_by` "shutdown", which
`shutdown()` sets too), and starts the critic's stop on a thread of its own.
The `stopped_by` is for the page: a shutdown read as a plain cancel, which a
second tab then reported as one pressed somewhere else (Two tabs on one
server); it says the server's stop now. `run()` sets
`timeout_graceful_shutdown=30` for a client
that stops reading. A job still queued is finished there and then, as
`cancel()` finishes one (`_finish` on the jobs' loop, `call_soon_threadsafe`
from the signal's thread): one waiting on a first load otherwise held its
stream until the load ended - a Ctrl-C a minute into a load waited out the 30
s, and the stream was cut with no `done`, which the page later called a lost
job rather than the server's stop. `Server` sits at module level so
`tests/api/test_api_analysis.py` can call `handle_exit`; that file also pins the
lifespan's order: the critic's server, then `jobs.shutdown()`, then the
weights. Lifespan calls `backend.try_unload()` (non-blocking lock acquire)
off the loop rather than `unload()`, which blocks behind a load in progress
and then discards what it built; `POST /api/model/unload` answers 409 while
a load is in flight for the same reason.

The load runs on a **daemon thread** (`detached.detached`), not
`asyncio.to_thread`: that pool is joined at interpreter exit, so a Ctrl-C
four minutes into a 32 GB download waited the download out. The critic's
`prepare()` runs on one too (`critic-prepare`), for the same reason: a first
use downloads about 5 GB. Since 2026-09-28 Check's analysis and the
critique's analysis and lint do as well (`prompt-check`), and each tokenizer
load runs on a daemon thread of its own (`prompt_encoding._fetch`), because a
first use's Hub fetch has no HTTP timeout; uvicorn still answers an open Check
before it stops, which `LOAD_WAIT` bounds.
`test_prepare_and_the_load_run_on_daemon_threads` drives the critique and the
load through `httpx.ASGITransport` on a loop in pytest's main thread, as
uvicorn runs its loop, not through TestClient: TestClient runs the app's loop
on a daemon thread, every thread that loop starts inherits the flag, and an
`asyncio.to_thread` or Starlette threadpool worker would pass for a daemon
there. After the calls it checks that each ran on a daemon thread that is not
in `concurrent.futures.thread._threads_queues` - the interpreter joins every
thread in that registry at exit whatever its flag, and a worker is added
only once it has started.

Unload stops the critic's server too, and all three stops go through
`main._stop_critic`. Unload's runs off the event loop - a stop waits up to
twice `STOP_TIMEOUT`, which on the loop would stall every progress stream
(`test_unload_says_unloaded_before_the_analyser_and_critic_let_go` holds it).
`prompt_critic.unload()` raises `CriticError` when a kill is not waited out.
Raised through the lifespan, that skipped `jobs.shutdown()`, `try_unload()`
and the tokenizers' unload; on the signal's thread it was an unhandled
thread exception; through `POST /api/model/unload` it made the route a 500
over weights already gone and left the tokenizers cached. It is logged and
the rest goes on. Unload still answers with the status, which stays true:
"unloaded" is the image model's state, and `vram_used_mb` is read off the
image model's card (`torch.cuda.mem_get_info` on `settings.device`,
device-wide), so on this app's one card, the memory `llama-server` still
holds shows there rather than being claimed free. `llama-server` is pinned to
no card, so on a second GPU only the ERROR log line, with its pid, says so.
No field of its own was added for a case that needs a kill to fail.

Once shutdown is complete, uvicorn re-raises the signal it captured, so a
Ctrl-C reaches `main.run()` as KeyboardInterrupt. `uvicorn.run()` swallows
it, but `run()` calls `Server(config).run()` directly for `handle_exit`, and
every Ctrl-C ended in a traceback after "Application shutdown complete".
`run()` exits 130 instead, as the start-up menu does on Ctrl-C;
`test_ctrl_c_ends_the_server_with_130_and_no_traceback` sends a real SIGINT
to a started server. Launched from a script without job control, a
background server has SIGINT ignored, and there the re-raise is a no-op that
exits 0.

## A cell's failure is the cell's

**A cell's failure is the cell's, not the night's.** `_generate` catches
`Exception` after `Cancelled`, records it on the job (`failures`, `error`),
skips the cell and continues; three failures in a row, or more than a third
of the grid, re-raise and end the job. A finished job with failures reports
`done` with an `error` line the UI shows. Every job logs a line when queued,
one per cell and one at the end, and carries `created_at`/`started_at`/
`finished_at`/`last_progress_at` as float seconds in its snapshot
(json-native; a datetime would raise mid-job on the SSE path). `_generate`
returns whether it left the loop early, and the terminal status comes from
that rather than from the
cancel flag - a cancel that lands after the last step used to relabel a
complete run "cancelled". Every terminal transition goes through `_finish`,
which owns the `done_sent` guard for state *and* event: a queued job the
endpoint had cancelled used to be rewritten to `error` when its load then
failed. `generate.py` mirrors the per-cell rule and exits 1 when any cell
was skipped. `Job.snapshot(images=False)` is what the per-cell status event
and `/api/jobs` send: the per-cell event used to carry every record so far,
258 MiB over a 1000-cell grid.

**Skipped-cell recovery before phase 2** - the finish line's Retry and
Resume, which resent the page's own payload - is recorded in
[`plan-continue-run.md`](../maintainer/plans/plan-continue-run.md#phase-1-as-built-superseded-by-phase-2);
Finish run took their place. What that work built still holds: `Job.failed_cells` (label, seed and
error, on the full snapshot only), the failure rule's `stopped_by`
"failures" and its "Stopped at cell 4 of 5 after 3 cells failed" lead,
a plain job's own units, and the finish line, `#finish-note`, kept apart
from the cell line until the next job's end, focus handed on to its first
button (`finishTakesFocus`).

What the job's end says in the panel's line, `#error` - cancelled, a time
budget, an error, the skipped cells, the failure rule's stop - is that job's
outcome (`showOutcome`, `jobOutcome`) and lasts as the finish line does: led
by "Previous job: " while another job runs (`#error.previous`, a generated
`::before`, so the alert is not read out again) and taken away when the next
job's end is drawn (`finishJob`). It used to stay until the next press of
Generate, and with a queue "Cancelled before anything finished." sat under
the next job's own "Finished 1 image" as though it were its outcome. A press
on a held Pause, Unload, Expand or Ask the critic says why in the same line
(`showJobNote`; Expand's through `expandSay`, which puts it under the prompt
while a Reuse's Undo holds the line), which goes when the job ends: "A single
batch has no pause point" outlived the job and the button it explained. Every
held press says its reason as a sentence with a closing stop (2026-10-05);
Pause's, Unload's and Expand's titles are the same reason without it, and the
critic's titles are whole sentences already. The critic's press during a job
had been a red error that outlived the job, and Pause's and Unload's notes
their bare titles, with no stop, beside Expand's sentence.

A screen reader hears the job's end once (2026-10-05). `#finish-note` is no
live region - its "Previous job:" lead is rewritten at every job's start - so
the finish line's sentence, without its buttons, is written on a visually
hidden polite line (`#job-said`, `sayJob`) unless `#error`, an alert, says the
outcome already: a cancel, an error, skipped cells, or a load's detail where
the viewer holds images. So is "Queued: <job>" when a press queues one behind
the watched job, since the queue's rows are no live region either. A shutdown
reads "Stopped: the server is shutting down", never a cancel.

## Cooperative cancellation

Cancellation is **cooperative**. A diffusion step cannot be interrupted from
outside, so `POST /api/jobs/{id}/cancel` only sets `Job.cancel_requested`; the
backend polls it from `callback_on_step_end` and raises `Cancelled`, which
unwinds out of the denoising loop. A cancel therefore lands within one step,
and everything already written to disk is kept and reported. A job still in
the queue is finished off by the endpoint itself rather than waiting for the
job ahead of it, so `_finish()` guards the terminal SSE event against being
emitted twice.

**Ordinary text-to-image offload after cancellation (2026-11-18).** A guarded
FLUX.1 Krea dev comparison exposed a missed cleanup: the installed pipeline
calls `maybe_free_model_hooks` only at its successful tail. A callback's
`Cancelled` can leave the transformer on CUDA; starting the next prompt added text
encoder memory and the unchanged card guard stopped at 15,768 MiB. The ordinary
production call had the same gap. Refine and instruction edits already owned
exceptional loaded-pipeline cleanup.

The ordinary text-to-image exception boundary now runs after request cache
close/disposal and after no_grad/sigma unwind. It offloads only the same loaded
owner with no attached or pending cache state, preserving the primary exception.
An offload failure adds notes and logs one ERROR plus a DEBUG traceback, then
fails closed by detaching that exact pipeline and its siblings and releasing
outside the lock. Diagnostic-retirement failure uses a captured candidate and
the same pure reference-clear operation; replacements and uncertain cache
ownership stay untouched. Successful rendering is unchanged. Repeating an
app-owned pipeline's exceptional cleanup is benign under the installed
idempotent offload helper; exact-one-call measurement below is FLUX.1 only.

A guarded actual `backend.generate` check then returned all four components
to CPU and 32.001 MiB allocated after step-3 cancellation; the next image was
pixel-identical to the original Native control. This checks backend generation,
not HTTP/job/UI behavior. [The measurement](../verified.md#ordinary-text-to-image-cancel-and-recovery-2026-11-18)
and its receipt retain both the stopped comparison and the targeted result.

## Runs, not batches, for many 2K images

`request.runs` loops `jobs._generate` over N sequential pipeline calls with
base seed `seed + i * num_images`. That is the *only* way to get many 2K
images out of 16 GB: `num_images` holds the whole batch in VRAM at once, runs
hold one. Each image is emitted as its own `image` SSE event as it lands, so a
64-run sweep fills the page as it goes.

The batch-wide pixel ceiling is a typo guard, not a VRAM formula: peak memory
varies substantially by checkpoint, quantizer and conditioning. Its default is
the larger of two maximum-size 4 MP presets and a full batch (`MAX_BATCH` in
`seeds.py`, the one number the schema, the Batch box and the budget read) at
the largest 1 MP preset aspect. The original two-at-4-MP ceiling was 8,411,136
pixels, which accidentally rejected eight 3:4 or 4:3 images from the nominal
1 MP row; a measured batch of seven used only 10.7 GB of the 16 GB card. The
cap itself was 8 until 2026-09-12, when eight 1 MP images on Animagine XL 4.0
read 9.6 GB of the 16 as read off the card; it is 12 now, which the same
reading puts at roughly 13 GB on that checkpoint. A heavier checkpoint at
Batch 12 is the user's call, as it was at 8: the ceiling was never a VRAM
model. Large batches are still refused, and a machine with different headroom
can set `AURADREAM_MAX_BATCH_PIXELS` explicitly. The refusal says what
to do instead where the request came from (`check_budget`): "use Repeat
instead of Batch" from the panel, "lower Batch" on a grid, which refuses a
repeat (its seeds are its runs), and `--runs`/`--batch` from the CLI. It said
"use Runs" until 2026-10-12, a control the panel calls Repeat and the
gallery's run picker is named after (2026-10-12 review, R25). A refine pass is
outside it: it makes one pipeline call per image, so its batch never holds
more than one image at once ("A pass has a size guard of its own").

The panel labels the count **Repeat**; `request.runs`, the `runs` box id, its
remembered key and the CLI's `--runs` keep the name. "Run" is the
submission everywhere else on the page - the gallery's Runs picker lists one
Repeat-3 Generate as one run, `run:` searches for it, the last-run banner
reports it - and a panel box of the same name counted something inside it
(U88). Batch has a badge saying why Repeat exists, and the line under the
boxes says batches, not passes, which is the Refine dialog's word. In one
column (under 901 px) the badge's tip opens leftwards: there the badge is
600 px along an 800 px row, and a tip opening rightwards ran past the window
and widened the page.

## A job is a list of cells

A job runs a **list of cells**, not a request and a run count. A plain request
expands to `runs` cells of identical settings; a grid (`POST /api/grid`) to
the cartesian product of its axes. `_generate` cannot tell them apart, so
cancellation, the progress events and the per-image seed maths are written
once. `Job.total_steps` is the *cell's*, since a grid varies it between them.

## Seeds are the outermost loop

In a grid, **seeds are the outermost loop**. A night that ends early - a
cancel, a crash, a power cut - has then finished every parameter combination
for the seeds it reached, which is the comparison that was wanted; the other
order leaves every seed part-done and nothing comparable. Cells are built as
real `GenerateRequest`s, so an axis value outside the schema fails at submit
with the schema's own message rather than sixty images in.

## The prompt is an axis: variables

**The prompt is an axis too**, through `{name}` placeholders and a block of
`size = big | small` lines (`grid.parse_variables`). Values split on `|`, not
on the comma the numeric axes use: `a big, fluffy dog` is one prompt fragment,
and splitting it the other way turns a value into two cells of nonsense. The
names cross with each other and with steps/CFG/mu, so two variables of two
values is four prompts. Both halves of a mismatch are refused at submit rather
than found in the morning: a variable no placeholder mentions multiplies the
night by a value that changes nothing, and a placeholder with no variable
renders the literal `{ground}` into every image of the run - **including
when the variables box is empty**, which used to short-circuit past both
checks (a plain prompt with no placeholders still expands to itself). A
value that names a declared variable (`a = {b} hat`) is refused the same
way (GEN#63, 2026-11-12): `substitute()` makes one pass, so it resolved to
`{b} hat, red` with the braces at the encoder. Refusing beat a second pass
with cycle detection: no substitution order to define, and `CellKey` and
run ids untouched. The refusal carries no code - the page only shows it. The
product of the variables is **counted before it is built**
(`math.prod` against `max_grid_images`): `MAX_AXIS_VALUES` caps values per
variable, nothing capped the variables, and eighteen binary lines built
262,144 dicts on the event loop per preview keystroke. `none` is a
value - the word is simply not said - and `substitute()` closes the gap it leaves,
so `{size} dog` is `dog` rather than ` dog`, and nothing else. The prompt loop
sits just inside the seed loop, for the reason seeds are outermost: a night
that ends early has swept every setting for the prompts it reached, which is a
comparison.

**The preview measures each resolved prompt** (PA#15, 2026-11-12). Check
reads the prompt box, so on a grid it counted the `{name}` template, and one
value could carry its prompt past T5's or CLIP's budget, where the pipeline
cuts in silence. `/api/grid/preview` now answers `budgets`
(`grid_budgets.measure_cells`): `prompt_encoding.measure` over each distinct
resolved (prompt, negative-as-`applied()`) pair, so the same exact strings
Check measures. Only where something is substituted (a grid with no
variables is the prompt Check already counts). Cold as Check is - the CPU
tokenizers on a daemon thread, never the model or the gate - and bounded,
because the preview runs at every pause in typing and can resolve to a
thousand prompts: the first `MAX_MEASURED` (128) distinct pairs, and one
`WAIT` (5 s) for a cold tokenizer across the whole preview rather than
Check's 30 s per call, after which `detail` says the counts are unknown.
A tokenizer that cannot be read (gated, offline, still loading) stops the
measuring at the first prompt it misses: `prompt_encoding` caches only a
load that succeeded, so each later prompt would start the load again and
wait its share - a review found an unaccepted gate costing every preview
its full 5 s in tens of failed Hub requests. One try per preview, as
Check makes one per check; the page then says the reason, not the cap.
The server decides what is lost (a pooled-only encoder's cut, FLUX.1's
CLIP-L, is not) and which values tip a prompt over: a value whose every
measured prompt is cut while some other prompt is not. With every prompt cut
the template is long and no value is named. The page puts the per-encoder
range as the listing box's last row, so the preview grows no further toward
Run grid (the box scrolls inside itself), and the cut as a warning note.
`EncoderReport` moved to the leaf `backend/schemas/encoder.py` so `GridPreview`
can carry it: `backend/schemas/prompt.py` imports `backend/schemas/generate.py`.

**`none` closes only its own hole** (2026-10-05). One space goes with the
word (`grid._close_hole`): the one after it where the word followed a space or
opened a line, a bracket or an XML element (`<appearance>{hair} long_hair`),
else, at a line's end, the one before; a placeholder alone on its line empties
that line and keeps the line count. It used to collapse every doubled space in
the prompt and strip every line whenever any value was empty. On an indented
XML prompt - NewBie's, pasted from its card - the none cell then lost every
line's indentation, 21 of the 25 Gemma 3 tokens it differed by, and the
comparison was no longer the word alone. `red_eyes, {hair}long_hair` keeps its
one space, and punctuation that belongs to the value still belongs inside it
(`mood = , at dusk | none`). A grid started before this change whose none cell
read differently - its `none` beside doubled spaces, indentation or trailing
spaces, or right after `(`, `<tag>` or a quote - gets a new run id on Resume,
and its none cells render again: the old cell was not the comparison it
claimed.

The one mistake neither check catches is a variable that does not vary.
`size = big, small` is legal - one value, `big, small` - and the night runs
`a big, small fox` on every cell. The preview listed the resolved prompts
only from two up, so it went quiet exactly when the substitution failed. It
now lists the prompt whenever the variables box has text (one as `prompt:
...`), and the page marks any line of one value in the warning colour,
naming the comma when that is why. That warning is the page's alone and
advisory: the `|` split, and the parser that decides, stay the server's.

The placeholders are also why **Ctrl+Enter goes where the focus is**. It
used to generate from anywhere, so pressed in a grid box it rendered the
literal `{size}` as one image, and the night's grid never started. From a
box of the open fold it now presses Run grid (its click, so the guards are
the button's), in the Refine dialog it runs the pass, and anywhere else it
generates. Generate itself refuses, in the page only, while the fold is
open, its variables box has text and either prompt holds a `{name}`: the
server never refuses braces, which in a plain prompt can be text or pasted
`{tag}` emphasis. Both buttons show the shortcut as generated content with
empty alt text, since `setBusy` rewrites their labels as text.

## Random-choice prompt variables

The [random-choice plan](../maintainer/plans/plan-random-prompt-variables.md) adds `GEN#17`'s
alternative to crossing every variable value. `prompt_mode="random"` draws
each variable from an image seed and the variable's name using a versioned
SHA-256 recipe. Reordering variable lines or sampling axes cannot change a
seed's choices. The chosen text, rather than the template, is what existing
cells, gallery rows, PNG chunks and Resume keep.

A batch normally shares one scalar prompt and assignment. Random mode must
give each image its own, so Batch N becomes N single-image cells at the usual
wrapped seeds. Each image's parameter sweep completes before the next image;
budget counts still group the original seed-axis batches. The preview says
these images run separately and counts their actual single-image cells.
Without an explicit seed or seed list, its prompt text is an example: Run
grid chooses another base. Expansion happens once per request, so the shown
prompts and counts describe the same sample. Existing Cartesian run identities
and the default mode stay unchanged.

## Grid preview and the per-step estimate

`POST /api/grid/preview` runs the same expansion without queueing it, so the
panel's count, its resolved axes and its error text are the run's own. Its
direct-render duration estimate is per *step* (`gallery_reports.step_cost_ms`), measured
from recent direct gallery rows at the same size **on the same checkpoint** (klein's step is half
of Turbo's at 1 MP): a grid's cells disagree about step count, so an average
image duration would misstate most of them. Refine estimates instead use full
per-image durations for the matching denoised step count, as described in
the refine section. No matching history, no estimate.

Typing six seeds over one could leave the one-image estimate visible until
after submission. The form now retires totals as soon as its request changes.
Run grid and Ctrl+Enter use the current preview, and a press during
recalculation asks the user to review the new total. The submit route also
checks the reviewed count after expansion. This matters for Resume, where
another tab can queue or finish cells after the preview.

`grid.describe` names every axis, ones included, with an ASCII `x`: it is
the CLI's log line as well, and its tests hold it to that. The page trims
the factors of one but the seeds from the preview's first line and writes
the sign as `×`, since the axes line under it lists every value anyway. That
first line - the count, the time, the disk - is what decides whether to
start a night, so it reads at body size; the axes and notes stay hint text.
Under the prompts come the notes: cells already in the gallery (below), a
variable that never varies, Repeat above one (a grid steps its own seeds,
so the panel's `runs` is sent as 1 and the preview says it does not apply),
and a time budget. The budget line says how many seeds the minutes complete,
warning at none, as the server counts them (`GridPreview.budget_seeds`,
`gallery_reports.seeds_within_budget`) by the job's own stop rule: each cell priced as
the estimate prices it, in the order the job runs them, a cell starting while
the deadline has not passed and running to its end. It had divided the
budget by a seed's share of the estimate, which counts only the seeds that
end in time; the seed whose last cell starts before the deadline completes
past it, and on the card the line said 4 of 6 for a grid that made 5, its
fifth seed's last cell begun at 110 s of 120 (2026-10-05). It needs the
estimate, and is left out under Resume, whose seeds are no longer alike. The budget runs from submission (`jobs.submit_cells` sets the
deadline), so the line says the load counts too while the model is not
loaded, and the jobs ahead while the page is watching one: a Run grid
pressed then queues, and its minutes go on the wait as well.

The preview is asked again whenever something it reads moves, and not all
of that is a box: `setBusy` asks on a job's start and end (the gallery
holds a finished job's cells, and the queue ahead has emptied), and
`refreshStatus` when the model becomes ready or stops being so. Before,
only the boxes asked, and the two lines added for after a night - the
cells already in the gallery, the load - stayed as they were before it.
The first reply after the fold is opened by hand reveals Run grid again
(`gridRevealPending`): the reply lands under the pointer that opened the
fold, where the panel holds still (`panelResized`), and its lines pushed
Run grid back below the window the opening had just brought it into.

**Closing Grid retires its pending preview** (`UI#29`, 2026-10-29).
The native toggle's closed branch clears CFG reach immediately. It also
advances the preview epoch before returning, so an older success cannot
restore the grid-only negative affordance and an older error cannot replace
preview text. A reopened grid owns its new request. The existing payload,
debounce and rendering paths stay intact; this fixes presentation ownership,
not model output. [The dated review](../maintainer/reviews/review-2026-10-28-grid-preview-close.md)
records source evidence, controls and separate browser qualification.

**The resolved prompts are a box of their own** (2026-10-05), between the axes
line and the notes (`promptListing`, `#grid-preview .prompts`), at most eight
lines tall and scrolling inside itself: a nested scroller, never overflow on
the panel, which would clip the Examples menu, the tag menu and the tips.
Printed whole, three resolved copies of NewBie's 29-line XML grew the preview
to about 2,260 px at QHD and put Run grid 2,200 px under the window. A prompt
written over lines is listed by the lines a `{variable}` is on, whole - a value
is read in its line, which is what the listing is for - and numbered
("prompts, line 4 of 29:"), so the rest is known to be there. That rests on
`grid.substitute` keeping every line in place: values are one line, and a
dropped one empties its line rather than removing it. A prompt that does not
line up, or whose variables are the negative's alone, is listed whole. The box
is an inline-block, so the preview's own line breaks (`pre-line`) around it
hold; `.totals` stays the first child, and the notes and the line `sheet.js`
appends still follow as text. Typing the variables after opening the fold by
hand still grows the preview under the held panel, by up to the box's eight
lines - the panel holding still under the pointer.

**The examples are the checkpoint's** (2026-10-05). The grid's Steps and CFG
boxes had shown Krea 2 Turbo's 6-12x2 and 0,0.5,1 on every checkpoint - far
outside Z-Anime's 28-50 steps and CFG 3-5, where CFG 0 turns guidance and the
negative off, and outside schnell's 4 steps. `gridExamples` (from
`applyDefaults`) gives a quarter of the profile's steps either side, and a
step of CFG either side of its CFG, clamped to the boxes:

- A CFG at or below a threshold that is CFG's own (Anima Turbo and ERNIE
  Turbo at 1, guidance off) sweeps upward, 1,2,3: 0,1,2 spent a cell on a copy
  of the profile's own image.
- A CFG-0 profile keeps 0,0.5,1, since one below is negative.
- Where the CFG box never reaches the model (`cfg_ignored`: the distilled
  klein, schnell, Qwen-Image) there is no example: 1,2,3 there was three
  copies of one image, and on klein a walk into the pipeline's warning above
  CFG 1. The profile says `cfg_ignored` exactly where its CFG tip opens
  "Ignored" (`test_cfg_ignored_is_exactly_where_the_cfg_tip_says_ignored`).

Mu's is `none,<profile mu>` where the profile has one, as before (mu is
Turbo-only). The tips stay syntax help.

Axis messages lead with the name of the box they came from - `Steps`,
`CFG`, `Mu`, `LoRA weight`, the Refine dialog's `Strength`, `Seed list` -
since the preview prints them under the whole fold. A range may be typed
with spaces (`6 - 12 x 2`): `parse_axis` closes up a `-` or an `x` between
two numbers before it splits on whitespace, which had cut `2 - 5` into a
`-` refused as a none token everywhere but Mu, where `0.8 - 1.2` silently
became three cells. Closed up, `0.8-1.2` is a range with no step, counted in
ones - the one value 0.8, which the trimmed totals would not show either -
so a range its ones never sweep is asked for its step (`needs a step, e.g.
0.8-1.2x0.1`), typed with the spaces or without. A `-` with no number on
both sides is still Mu's none, and `6..12` or `6 to 12` is answered with the
syntax this one uses.

A value past the request's own bounds is refused the same way, by the box
and with the value: "CFG: 25 is above 20, the most it takes" (`grid._within`,
reading the bounds off `GenerateRequest`'s fields, so they cannot drift).
It used to reach pydantic when the cells were built and read
"guidance_scale: Input should be less than or equal to 20" - the field's
name under a box labelled "CFG (distilled)", and no value (2026-10-12
review, R26). A `nan` still got there, passing every bound, until
`parse_axis` refused a value that is no finite number as "not a number",
`inf` with it (`GEN#69`, 2026-11-13). The Prompt variables block's 2,000
characters (a saved setup's too) are likewise a model check under the box's
name with the count, not the field bound pydantic worded "prompt_axis:
String should have at most 2000 characters". The panel's size line says a side off the 16 grid the same
way before Generate does ("1000 is not a multiple of 16: 992 or 1008"), and
the schema's refusal is now those words too.

## Resume keys on settings

**Resume keys on settings, not on the job.** `storage.completed_cells()` reads
back (prompt, negative prompt, steps, CFG, mu, seed) for the *distinct
prompts* a grid resolved to, at a size on a checkpoint **under a quantizer**
- a list, because a prompt grid renders several - and `grid.prune_done()`
subtracts them, so a night that died is continued by a *new* job and a cell
rendered by hand earlier counts too. A cell with `num_images > 1` is done
only when **every** per-image seed is present (`grid.cell_keys`): the rows
are per image, and one committed image of four used to mark the cell done.
Quantization is part of the reproduction set (same seed, different quantizer,
different pixels), so it is recorded on the row and in the PNG and scopes the
lookup; rows from before the column match any quantizer. Both sides round to
the six decimals `parse_axis` produces, so a float that has been through
SQLite's REAL still matches. Resume **requires an explicit seed** — a random
base would match none of the run it means to continue and would silently
render the whole grid again — and an entirely-finished grid answers 409
rather than queueing a job that reports "done" having drawn nothing. The seed
is the one setting the client is never given back by the images: every row
carries a *derived* seed (`base + seed_index * num_images`, plus the batch
offset), so `JobAccepted` and `Job.snapshot()` publish the base, the UI
writes it into a blank Seed box after `Run grid`, and the recovery
instruction everywhere says the *oldest* image of the run, never "any".

Without Resume, the preview still asks the same lookup and reports what it
found as `GridPreview.in_gallery`, dropping nothing: Run grid again after a
night with a failed cell rendered the whole night again, with nothing
before the press saying that Resume would not. Only where the seeds are
fixed - an explicit base or a list - since a random base matches nothing
and a lookup for it would be a scan per keystroke for a zero.

## Pause

**Pause is cooperative, like cancel, and lands between cells.**
`POST /api/jobs/{id}/pause?value=` sets `pause_requested`; `_generate`
answers at the top of the next cell by setting `paused` (a worker-written
acknowledgement - the UI flips its label on *that*, never on the click,
because a denoise may still be running), calls `backend.free_cache()`
(torch's `empty_cache`: under model offload nearly all the card holds
between cells is allocator reserve) and polls `pause_requested` every
quarter second. Polled, never `Event.wait()`: a bare wait deadlocks
`shutdown()`, which cancels and then joins the thread, and makes `cancel()`
a no-op on a paused job. `busy()` is unchanged, so unload still 409s - the
weights are needed for the resume - which is the cheap half of the design;
a full unload-while-paused only matters for `AURADREAM_OFFLOAD=none`.

The click is answered at once all the same: on the card a cell can take tens
of seconds, and a button still reading Pause - its "pausing after this cell…"
overwritten by the next step - invited a second press or Cancel. It reads
"Pausing…" until the acknowledgement, which "claims nothing"; a press on it
withdraws the request. Each change to `pause_requested` has its own SSE
frame so every tab watching the job updates the control and cell note
without resetting the current step. The opening status also carries the
request for a reattached page. A frame that contradicts the page's own
press while its POST is still out is held back (`pauseAsking`). Once an
agreeing request frame arrives, another tab's withdrawal can update the
page while the original POST reply is still on the way. A press at a job's
start lands before the stream's opening snapshot, which read Pause again
over the pause on its way; the
next press then asked for the pause a second time rather than withdrawing
it, and the job stayed paused (smoke-jobs' tab B, intermittently). The
label is the state, with no `aria-pressed` beside it: a toggle's label
must not change, and the first cut, pressed on both "Pausing…" and "Resume", was read as "Resume, pressed" - as if
resumed. That is the page's one rule for buttons with a state: a button whose
words say the state (Pause / Pausing… / Resume) has no `aria-pressed`, and a
toggle with `aria-pressed` (a star, a card's ❐) keeps one name in every state,
the state carried by `aria-pressed` and its glyph, and in words by its title
(The star is a button). The cell line says "pausing
after this image…", and once paused "Paused after image 1/3 · GPU handed
back", while the counter beside the bar stays the counter - written there, the
long text squeezed the bar to 5 px. A running job of one cell has no boundary
to stop at (a queued one does: `_generate` checks before cell 0), so its Pause
is `aria-disabled` and a press says why. A queued job's pause is kept and holds
it before its first unit once its turn comes, keeping the gate as any pause
does; its cell line says "will hold before its first image" and Pause's title
"Hold this job before it starts" - "pausing after this image…" named an image
that had not started. A pause past a minute says how long it has held the
gate - "Paused after image 1/3 for 4 min", "⏸ Paused 4 min" in the title,
and "The job ahead has been paused for 4 min" in the tab waiting behind it -
from `Job.paused_at`, which `_hold` stamps, and a waiting job's
`ahead_paused_at`, the holder's stamp (10-12 F17, 2026-10-17). A paused job
keeps the gate, and "⏸ Paused" said nothing of whether that was a minute or
the night. Whole minutes, moved on by the 3 s status poll rather than a
ticker of its own; nothing in the first minute, where the words are as
before. Counted on the server's clock - the status's `server_time` less the
page's, from the last poll - since the progress frames' `elapsed` is the
server's for the same reason: a WSL server's clock is a VM's, and drifts from
the host's over the very sleep an overnight pause spans. A plain job's units are images, or
batches where a repeat makes several (`unitWord`, from the snapshot's `grid`
and `planned_images`): "cell" is a grid's word, and "run 2/3" was a fourth
meaning of run.

## The browser's queue

**A queued job says what it should take (2026-10-30, `GEN#32`).** A queued
row used to say what the job was and nothing of how long it would take, and
the only estimate on the page was the running job's own pace. Now
`JobManager.submit_cells` prices every job once, off the loop and without
a PNG stat. It uses the execution units the worker will run, Then refine's
stand-in passes included, from the same history and rules as the grid
preview. The price is stored on the job: `snapshot()` only reports it, and
a failed pricing is `None`, never a refused job. It is presentation, not a
reproduction field, so it never touches a run id, a key, `applied()`, a row
or a PNG. The page writes the figure into each row in the same text write
as its label, because a figure arriving later would move a row under the
pointer. `#queue-text` gives a total only when every row is priced: "all
done in" with the live ETA, "of queued work" while there is none (a pause
holds the gate). History stands in for the cell line's own-pace figure only
until that figure exists. [Plan](../maintainer/plans/plan-queue-estimates.md).

**An accepted job still owes its outcome (2026-10-26, `GEN#25`).** An actual
browser review queued a successful image and an immediately failing image
behind a paused job. Both finished before the next active-job listing; the
page kept the successful job's finish line and lost the failure and its
recovery action. The queue now retains this tab's accepted, unseen request
receipts through resync. When an active listing misses one, bounded server
history finds its terminal snapshot and the existing stream/finish path
shows its outcome once, in receipt order. A transient history failure is
retried by idle polling. Ownership remembered after reload is not a replay
list, and another tab's finished work or an explicitly cancelled queue row
does not take the viewer. Missing server history is not reconstructed.
The isolated browser regression covers these transitions; no real GPU or
device behavior is established by the fake.

**Queued cancellation keeps its receipt until acknowledged.** A row's x and
Cancel queued reserve their exact ids before sending. Decoded success or an
explicit missing-job response settles an id; a refused, lost or unreadable
reply leaves its accepted request tracked for the same once-only outcome
recovery, with no automatic cancellation retry. Pending rows survive listing
changes without becoming the watched job's own row. Listing/history replies and Move queue-order snapshots predating a
cancellation transition cannot settle the newer queue state.
[The cancellation recovery review](../maintainer/reviews/review-2026-10-28-queued-cancel-recovery.md)
records the source repair and its separately qualified checks.

The [queue controls plan](../maintainer/plans/plan-queue-controls.md) implements `GEN#18`.
The manager now owns an explicit admission list, rather than relying on the
gate lock's waiter order. Move to front puts queued work next without
interrupting a running job, a pause or an editor operation. Loading stays
outside the gate, and a job checks admission again after acquiring it.
The API listings and browser rows use that same order. Delayed Move/status
replies preserve a newer local submission, and reordering preserves focus on
the same row action. A watched job can itself be queued, so its progress row
also carries a Move button whose slot stays while the job runs.

Skip uses a token for the exact active call and the existing cooperative
`Cancelled` path. Its missing cell is recorded separately from a failure and
does not advance the failure stop rule. Earlier saved images stay; Finish
finds the skipped cell later. Cancel takes priority, and a late Skip cannot
spill into another call. The call-ending status holds the button before a
slow save. Pause, loading and the intervals between calls have no active call
to skip. Dynamic Then refine passes are held explicitly because Finish can
recover only their base cells; a standalone Refine remains an ordinary cell.

**Watched actions own their replies (2026-10-28).** Cancel and Pause bind each
request to the watched job, its request token and the server start identity
known at the press. A reply for a predecessor job cannot rewrite its successor's
progress, error or controls. A late Pause failure also cannot undo a newer
Pause/Resume press on the same job; only the current token releases its pending
state and redraws. New jobs remain independently actionable while old replies
wait. Watched cancellation attribution is cleaned only by its exact per-id owner.
These are page-local response guards, with no automatic retry, timeout or
guarantee across reload; backend cooperative behavior is unchanged.

**The browser can hold a queue.** `startJob` no longer refuses while busy:
a submission during a job is POSTed and its id kept in `queuedIds`, the
buttons are held (`aria-disabled`) only for the POST itself as the
double-submit guard, and `watchNext()` attaches to the next job when the
watched stream ends. `resumeActiveJob` attaches to the running job, else
the first queued job in the manager's admission order. Cancel acts on the
watched job; "Cancel queued" on the rest.

**One watch per job** (2026-10-05). When a job ends the page asks
`/api/jobs` which job to watch next. `watchNext` checked `busy` before that
request and never after it, so a Generate pressed while the request was out
took the page and streamed its own job, and the listing then found the same
job and streamed it again: two tiles of one image, a grid's Retry or Resume
lost to the second finish line, and the next job watched twice too. A checker
reproduced it in 8 of 60 back-to-back submissions, and `smoke-grid` had spaced
its two renders 300 ms apart to step around it (the 2026-10-04 record left it
as it was). `resumeActiveJob` had the same shape at load. `startJob` also
decided whether to queue before its POST, so when the watched job ended while
the POST was out, either the new job ran unwatched - no progress, no finish
line, its id later listed as "Next:" behind another job - or the listing
adopted it and it was also its own "Next:" row, whose × cancelled the running
job (a race the record had missed).

Both listings now go through `adoptListedJob`. While it is out it is
published as `jobListing`; it checks `busy` again once it answers, and opens
the adopted job's stream itself, so anything waiting on it finds the job
watched whatever order their continuations run in, and it catches what it
throws, as `resumeActiveJob`'s own catch did at load. A submission made
meanwhile queues instead of taking the page, and after its POST waits for any
listing still out. A job the listing made the watched one is awaited through
its stream (`jobStreams`), so `await startJob(...)` still resolves when the
job ends: a first fix returned at the POST's answer, and 22 of 30
back-to-back awaited pairs came back with the job still running. A job
watched to its end before its answer landed is forgotten (`forgetJob`).
Otherwise `startJob` takes the page if nothing is watched, and else queues an
id that is not queued already. No id is streamed twice: `watchedJobs` holds
every id a stream was opened for. The listing decides, rather than a bare
`busy` re-check: with a re-check alone, a Generate during the listing would
take the page while a job this page had queued earlier ran, and that job
would read "Next:". The stream reads a pass's stand-in again at each progress
event until it is there, because the listing can adopt a submission before its
POST's answer registers it (The live preview). `announceLastRun` returns while
`busy`, so its banner does not come up over a job started while its requests
were out. `smoke-jobs` holds each ordering open with gated fetches and asserts
that the race window was actually reached; `smoke-grid` no longer spaces its
renders.

**Every job is named.** With a queue the prompt box held another job's text,
"1 more job queued behind this one" named none, and Cancel stopped the job the
page did not show. The snapshot carries what the job is - `prompt` (its first
120 characters), `refine`, `width`, `height`, `planned_images`, `grid`, and a
grid's own prompt, its variables unfilled (`prompt_template`, from
`/api/grid`) - so a page that did not submit it can name it too. A grid is
named by that: by its first cell's prompt, the line named a cell that had
long finished for the rest of the night ("grid · a fox, {mood}", Cancel's
title "Stop this grid"; a re-render, whose cells are its records', is "re-
render"). A "Now:" line over the bars and Cancel's title name the watched one,
as "3 images · 1024×1024 · a fox in the snow": the count and the size first,
since they tell two jobs apart and the line is cut at its end - put last, the
count was the first thing cut, even at 2560 - while the prompt is whole in the
title. The line is one line, cut to the panel's width, and Pause and Cancel sit at its end - wrapped to two lines, with the
buttons on a row of their own, it pushed Cancel and the queue below a 1040 px
window. Under the bars a row per queued job (a
submission's own words until `nameJob` has the server's: "1 image ·
1536×1536 · refine of #10", in the Now line's order) carries an × that cancels that job alone, `aria-disabled`
while its POST runs, focus moving to the next row's; one waiting is a single
"Next:" row with no heading, and Cancel queued stays for two or more.
An XML prompt opens with the same tags in every job (`<character_1> <n>…</n>
<gender>…`), so jobs and runs that differed in an attribute read alike in the
Now line, the queue rows, Cancel's title and the Runs picker, and a queued
row's × did not say which job it cancelled. They are named by their words
instead (2026-10-05): `promptGist` drops `<name>` and `</name>` tags before
`snippet` cuts, and the Runs label reads one line before `clip`. It drops
nothing else, so prose, Qwen's `<|…|>` control text and `<lora:…>` forms stay,
and a prompt of nothing but tags keeps them. The Now line's title keeps the
prompt as written, markup and all, as far as the snapshot's 120 characters go.
`startJob`'s `onAccepted(jobId)` runs once the server has taken a
job, before `startJob` watches it (a listing between jobs may have adopted
it already: One watch per job) - the Refine dialog closes there, so a refusal at
submit leaves it open with the reason in its own line - and its `placeholder`
is what the viewer shows of that job until a frame arrives (The live preview),
keyed to the job so a pass queued behind another cannot paint over that one.

**The job is in view wherever the eye is.** The tab's title follows it ("54%
· image 2/4", "⏸ Paused", "✓ Finished 4 images" until the tab is looked at
again - focus, a press or a key), and the topbar carries the same counters in
one `aria-hidden` line, with a 2 px line along its foot: the panel's bar was
113 px of 11 px text a column from the image, and at 125% below the fold.
Pause and Cancel sit on the Now line, so the bars take the panel's width. The
cell line is inside the progress block and the finish line is its own line
after it (A cell's failure is the cell's); either takes no room while empty,
where an empty one was a 47 px hole between the progress and the queue.
A job of this page's hides the morning-after banner without dismissing it
(The morning after). Under 700 px a load's state did not fit the bar: the
status and the free space wrapped to two lines each, and the mirror was cut to
"loading weights · …" - the part cut being the clock, which tells a slow load
from a hang, while in one column the mirror is the job's only readout in view.
At 700 px and below the free space is hidden while a job is mirrored
(`.topbar:has(#job-mirror:not([hidden])) .vram`), the mirror's
`margin-right: auto` keeping the actions at the bar's end; wider,
everything fits and it stays.

**A finished job joins the gallery at its head.** It used to reset the
gallery: a user browsing old images during the wait was scrolled to the top,
the pages scrolled in dropped, at every job's end. `prependFinished(made)` asks
for the newest page under the same search, Starred tick and scope - `made` plus a
page, the sheet's ceiling at most - once any page in flight has landed, drops
the answer if the filters changed meanwhile, and puts the records newer than
the head in front, in place (an open lightbox on the gallery keeps its image);
the paging anchor, the last record, is untouched, and scroll anchoring keeps
the rows in view. The new cards get the day's lines as `loadGallery` draws
them, and the old head's day is read off the grid's first card itself
(`data-made`, which a tombstone keeps): worked out from `galleryRecords[0]`,
it took the day of the first live record while the first card was a deleted
head's tombstone, and drew a second line over it. The grid's one tab stop
moves to the newest image where the stop was the grid's default - no card
chosen since the last query (`galleryChosen`) - or the old head with focus
elsewhere: kept on the old head, Tab into the grid skipped everything the job
had just made. A card the user chose further down keeps it. Where the answer does not join up with what the page holds,
or the gallery is empty, it resets as before; never in sheet mode, whose sheet
lays itself out from the whole run. The head's numbers - its count,
`other_models`, Re-render, Delete unstarred and a gallery lightbox's counter -
are drawn as the page lands, and `prependFinished` answers the page's ids, so
`noteOutsideView` says its line at once; the cards go in through
`joinFinished`, which may wait for the pointer to leave the cards (The gallery
beside the viewer). The viewer may now be a screen above: a
job's first image or frame landing out of sight shows New image (↑ or ↓; a
pill under the topbar in one column) under the progress, whose press scrolls
the viewer into view (reduced motion honoured) and focuses the newest image,
or the live tile that hands focus on to it - never a scroll of the page's
own - and which goes once the viewer is in view. The finish line offers what comes next: a plain
job's seed with Use seed (the Seed box alone - Reuse rewrites the prompt and
size too - after which, as after a grid's write-back, the run hint says the
seed is fixed and the dice frees it), Show sheet for a grid that does not open
its own (grids are never opened for the user), the deleted count beside what
the job made, and the Retry above.

**New image in one column** (2026-10-05). There the viewer sits under the
whole static panel, so it is as often a screen below as above: a Generate
pressed at the page's top put the image 150-800 px under the window's foot,
and New image, in the panel's flow, was never offered for it; for a viewer
above, it sat in the panel as far out of view. `viewerOutOfSight` now answers
above or below at any width, and `syncNewImage` writes the arrow and its
aria-label to match and follows a scroll that jumps past the viewer without
showing it (End, Home). Its press is still the page's only scroll. Under 901 px
it is a pill centred under the sticky topbar. It first sat in the window's
corner, over the right end of Generate, which is the panel's full width and
rests at the window's foot at the page's top: a press there scrolled to the
viewer and queued nothing, after the job as well as during it. Under the
topbar it lies over whatever has scrolled under it once the page moves - the
prompt's first line, Check - so once the job has ended, the user's own press
in the panel or typing in one of its boxes withdraws it
(`newImageBackToPanel`), the finish line still naming the result. Focus
arriving does not: the finish line takes focus itself, and a Tab towards the
pill passes through the panel. While the job runs it stays, since the image is
still coming. Before any image has landed the press focuses the live preview's
tile (or a pass's stand-in), which `streamJob` hands on to the image that
replaces it, or to Generate where nothing does; with nothing in the viewer it
focuses the viewer itself (tabindex -1, let go on blur) or its held line.
Focusing only an `img[data-id]` had left focus on the button as it hid, and so
on `<body>`. It goes (`withdrawNewImage`, focus on it handed on, never to
`<body>`) once the viewer is in view, when a job's first frame or stand-in
clears the strip (`landed`), and when a job whose first frame cleared the strip
ends or gives up with nothing of it in the strip - cancelled or failed after
its first frame, before any image, there is no image to go to. Not at
`setBusy(true)`, where it used to go: a job that never reaches the strip, such
as another tab's job picked up over this page's results, leaves it pointing at
this page's image, which is still there (2026-10-05). A refusal from Generate in one
column is still said in the panel's line under it, without a scroll: scrolling
to it would move the prompt being typed out of view.

## Two tabs on one server

**A second tab sees the server's jobs, and does not take them** (2026-10-05
area review). Every hold and every job word was keyed on the page's own
`busy`, and the page attached to a job only at load or after a job of its
own. A second tab said nothing was running, offered Unload, the critic and
Expand - each refused by the server in words naming a job it did not show -
and its gallery missed the other tab's images until a reload. The status now
carries the live jobs' ids, oldest first (`ModelStatus.active_jobs`, cheap on
the 3 s poll), which `followServerJobs` reads on every poll. A page watching
none of them sets `elsewhereBusy` and holds what the server would refuse, with
that reason: Unload, Ask the critic and Expand, aria-disabled - Expand too,
since a hold that arrives with a poll, at a moment no one chose, must not take
a keyboard user's focus. Unload and Expand are titled "A job started in
another tab or window is running; Unload|Expand once it ends", and Ask the
critic "A job started in another tab or window is running. The critic needs
the card to itself, so it waits for that job to finish." Each press says it as
a sentence until that job ends (`elsewhereNote`): in `#error`, and Expand's
through `expandSay`. Generate stays live: the server queues it. The topbar says
"· busy in another tab" beside the checkpoint's name while the model is ready
(`#status-aside`), aria-hidden and outside the name's live region, since it
comes and goes with jobs nobody in this tab started, and hidden at 600 px and
under, where the name would wrap. When the flag clears, the gallery and the
Runs picker catch up (`prependFinished(0)`, `loadRuns`) - never under a sheet
(a run's or a search's), which would be laid out again whole, every cell and
control rebuilt, at a moment no one chose; Sheet off resets the gallery, which
takes the images in then. Where a job of this page's own took over while
another tab's ran (`setBusy(true)` clears `elsewhereBusy` quietly), the
catch-up is owed (`elsewhereCatchUp`). That job's end takes it, whatever the
job made, a cancel before its first image included - such a job left the
other tab's images out until a reload. A stream that gives up takes it too,
and the server answering again clears it, since that answer takes everything
in. The page does not attach to such a job: watching it would take its viewer.

**A job that ends between two polls is seen by the gallery's newest id**
(2026-10-12). `active_jobs` only says what is live at the moment of the poll.
A job queued, run and ended inside the 3 s between two - a turbo checkpoint's
single image on the card, a scripted fetch, the fake at full speed - never
set `elsewhereBusy`, so its end never caught up, and its images stayed out
of this tab's gallery and CFG ladders until something else reset them. The
CFG smoke had been paced with `/api/fake/step` to outlast a poll, and
smoke-jobs' second-tab section failed at `--step 0.15`, for this reason. The
status now also carries `newest_image_id`, the gallery's highest id, and a
page catches up (`followGalleryHead`) when it moves past the last one said
and the page's own watched jobs do not explain it - the same
`prependFinished(0)` as another tab's job's end, with its rules for a
sheet, the bin, a filter and the pointer, and no duplicates. The server
decides what is new; the page only compares two numbers.

It counts every row, the bin's included, because the question is "was
anything inserted": ids are AUTOINCREMENT and stay monotonic across a clear
and a replaced database, so every new image lands above the value, and
nothing else raises it. A live-only maximum would fall when the newest is
binned and rise again at its restore, a catch-up for an image the page
already knew; a permanent delete of the newest lowers it either way, which
the page only remembers, since the next insert lands above the old value.
The page keeps the last value said rather than the highest seen, so a
gallery that starts again from 1 (a database deleted by hand) still moves
it. `MAX(id)` on the rowid is one b-tree descent, cheap enough for the poll;
the read takes the gallery reservation as every read does but waits only
0.2 s for it and answers None, "unknown", rather than stall the status
(exempt from maintenance admission) behind a bundle operation or a clear.
The route lists the live jobs before it reads the id, so a job absent from
`active_jobs` has all its rows counted: a job's saves commit before it ends.

What the page's own jobs made it knows by id (`ownImageIds`, from the
stream's images and the finished snapshot), and a rise that is all its own
is only remembered: those images land through `finishJob`. A rise while one
of its own jobs runs is owed to that job's end (`elsewhereCatchUp`), as an
ended other tab's job is; while it submits or lists, or another tab's job is
live, the rise waits for the poll after, since each of those ends with a
catch-up of its own. The first status, a restart, the server answering
again, a checkpoint change and another tab's job ending in the same answer
only set the baseline: each of those has just taken everything in.

Review of that change (2026-10-12) moved five things. The baseline came
from the first status, a read separate from the first gallery page, so an
image saved between the two was counted as seen and never shown; the
gallery page now carries the newest id read under its own reservation
(`list_images_at_head`), and that sets it. A rise during another tab's job
waited for that job's end, which for a chain of its jobs (a queue of
Generates, Mass refine split into several) was the end of the last one,
hours for a grid, so rises are now taken in while another tab's job runs
too, and its images come in job by job. The catch-up's page was the newest
48, so an import of a hundred rows in another tab did not join up and every
idle tab reset its gallery, emptying the grid under a pointer; the rise is
now passed as `made`, and a page that still does not join up resets only
once the pointer has left the column. The ladders learnt of new images only
through `fresh`, which a sheet, the bin, Starred or a search leave empty,
so every catch-up now asks every held ladder again (`noteUnseenImages`).
And the status poll's file lock, a millisecond or two every 3 s per tab,
could refuse a CLI `clear` or `reindex` whose single attempt landed inside
it; maintenance now polls the file lock for `MAINTENANCE_GRACE` (0.25 s)
before refusing, which rides out any read and still refuses a real holder
at once to a person.

Under load (eight fake servers and their browsers at once) that change
broke three smokes, two of them by a catch-up landing late. The setup of
smoke-compare-cfg and smoke-delete is a script's jobs, which the page never
watched, then a reset of the gallery; the status that saw the newest id
move could arrive seconds later, under the lightbox or after a delete. It
asked every ladder again, so a held CFG comparison said "Looking for other
CFG values…" for a moment in place of its "No other CFG value" note; and
its `prependFinished` on a grid emptied by Delete unstarred - or with that
delete's reset still out - reset the gallery again, which clears the
gallery's line, taking away "Moved 2 images" or "The selection changed".
Both reads had the images already. A ladder answer now keeps the newest id
its first page read (`head`), and `noteUnseenImages(newest)` drops only
those read before; the grid keeps the newest id its own page read
(`galleryReadHead`), and a catch-up up to it does nothing, while one that
meets a reset's page in flight waits for it before deciding. The third,
smoke-model-switch, failed every time and was the server's: the status
route read the newest id with an await after its revision/`switching`
retry loop, so a switch could run to its end in between, and Apply & save's
own answer came back as the old checkpoint and revision with `switching`
false. The page took that for a switch with no background revision, forgot
it was its own, and the revision that followed cleared the outcome ("Settings
saved; … was unloaded", "Switched to …"). The id is now read in the same
thread as the description, inside the loop.

A page that picks up another tab's job when its own ends (`watchNext`), while
its viewer holds this session's own results (`isForeign`), shows it in the
progress row only - no `clearResults`, frame or stand-in - names it "Another
tab's job:" in the Now line, the mirrors and the title, and says its end,
"Another tab's job finished: N images.", once on `#job-said` alone, with no
Use seed and no held title. Its first frame used to clear the image just made,
its finish line offered the other tab's seed as this page's, and its progress
wrote over this tab's own unseen outcome in the title, which its end now gives
back (`titleHeld`). It leaves this page's own finish line alone - its last job,
Use seed and all, with its lead as it was (`staleBefore`, saved as the stream
starts) - and New image too, which only a job whose first frame clears the
strip withdraws (`landed`): its finish line had replaced this page's, and its
start had taken New image away from an image still there. A
reload's attach, with nothing of this page's in the viewer, is shown as
before. A page busy with its own job takes its queue rows from the server
(`resyncQueue` through `setQueue`, the rows' one writer, which keeps focus as
a row's × does, and keeps the ids it listed after the poll was asked,
`queuedAt`): a row cancelled elsewhere goes, and a job queued elsewhere is
listed as "Another tab's job: …" ("Next, another tab's job: …" alone), its ×
"Cancel another tab's queued job: …", Cancel queued's title saying it takes
another tab's too - since both now reach another tab's work. A row the poll
adds or takes out changes the list's height, which moved everything under it:
at 2560x1305 the Grid search summary went 138 px down from under a pointer
resting on it, and the new row's × - another tab's job cancelled - was under
it instead. So the poll's change waits while the pointer is on the list or
anything it would move (`queuePointer`, from the page's pointerover: the
panel's foot, and in one column the whole page under it), and is asked again
with the latest status as the pointer leaves (`queueWaiting`,
`releaseQueue`). A poll that finds the queue back as it is shown drops the
held change: replayed, a job queued and cancelled elsewhere under the
pointer came in as it left, its × a cancelled job's, and went at the next
poll. The panel's own rule - nothing moves while the pointer is
over it - held the panel's place only, not what reflows inside it. This
page's own rows, a submission or an ×, are its own presses and go in at once.
A cancel this
page did not ask for (`cancelledHere`: Cancel, a row's ×, Cancel queued; a POST
that got no answer is not one) reads "Cancelled from another tab or window —
…" and holds the title "Cancelled elsewhere", and a shutdown says it is the
server's stop (`stopped_by` "shutdown"). Which jobs and cancels are this tab's
is kept in sessionStorage (`TabJobIds`: `auradream.own-jobs`,
`auradream.cancelled-jobs`, read once at load, the newest 50, every
access in try/catch), which a reload keeps and another tab does not share:
without it a reload's listing called the tab's own queued jobs another tab's,
and a Cancel pressed just before a reload was reported as another tab's.

Three more things crossed tabs. A reference deleted elsewhere is asked about
(Reference images, by gallery id). A failed load retried in one tab is
reworded in every tab's finish line, as is one unloaded since, and its detail
leaves the panel's line (Loading happens in one place). And the panel's store
is shared: a write merges (Panel persistence). The pages are checked in one
browser by an iframe of the page in `smoke-jobs`, whose lexical globals a step
reaches through `contentWindow.eval`; it shares the top page's sessionStorage,
which each page reads only at load.

## Time budget

**A grid can have a time budget.** `GridRequest.budget_minutes` reaches the
job through `submit_cells(budget_minutes=)` - GridRequest-only fields are
gone by the time cells are built - as an absolute `Job.deadline` from
submission (the load counts). `_generate` checks it at the top of every
cell ("start no cell after"), sets `stopped_by = "budget"` and returns
early through the *cancel* path: a fourth terminal status would have left
`active()`/`busy()` holding on and unload answering 409 for the session.
The UI reads `stopped_by` to say the plan worked and a Resume finishes the
rest; the CLI's `--budget` mirrors it and exits 130 like any other stop
short of the full count. A pause stops the budget's clock: `_hold` moves the
deadline on by as long as it held, before the resume's frame, so the page's
"left (budget)" moves with it. Fixed at submission, a grid paused past its
deadline ended at the Resume with no cell run, "Time budget reached". Its count is `run`, which at a budget stop is already
the cells finished (the deadline is checked before `run` moves on) - the page's
`run - 1` said 34 beside 35 images - and the banner says "stopped at its time
budget" rather than "was cancelled".

## The variable assignment is recorded

**The variable assignment is recorded.** `Cell.variables` reaches
`save_image(variables=)` from both writers and lands in a `variables TEXT`
column (JSON; `_migrate`), the `auradream` chunk and `ImageRecord.variables`.
Both reproductions - `/api/rerender`, and the CLI's `--from-image` while the
prompt pair is unchanged - hand a row's variables to the cells they build.
The sheet builds one axis per variable name seen (`axesFor` in `sheet.js`)
and **suppresses** the flat prompt and negative axes when any record
carries variables - kept as fallbacks, a 4-value prompt axis would beat a
2-value variable axis in `chooseAxes` and turn a single-variable run into a
diagonal. `""` (the `none` value) reads as `none`; a record without
variables in a mixed search reads as null. The axis list is rebuilt per
render and the names are part of the layout signature. `completed_cells`
and `CellKey` are untouched: the resolved prompt is what ran.

**A prompt variant records its label as the variable `variant`.**
`GridRequest.prompt_variants` - the prompt analyser's original, reordered and
rewritten versions of one idea - is a list of whole prompts, and each cell
records `variables={"variant": label}`, so a label rides the column, the chunk
and the sheet with no new field. That stretches `variables` from "what the
placeholders were set to" to "which version of the prompt this is"; a label is
not substituted anywhere. Variables could not carry the versions themselves:
`prompt_axis` stops at 2,000 characters where one prompt may be 4,000 (three
long Krea 2 prompts overrun it), `|` splits a value and parsing is a line per
variable, so NewBie's XML - all newlines - cannot be one value, and `none`
and its siblings become empty. A variant is therefore taken verbatim: nothing
is substituted into it, and a `{` in pasted JSON is text, not a placeholder
with no values. The request's own prompt is not rendered; its negative prompt
runs beside every variant, and a placeholder left in *that* is still refused,
since nothing would fill it. Verbatim is also why the page refuses a version
holding a `{name}` the open grid's variables declare (`compareUnfilled`,
comparison.js: "The comparison runs each version as written; fill or remove
{size} first."), in the preview and at Run comparison, as Generate refuses
the same prompt: the checked prompt with the grid open is a template, and
the comparison rendered its braces into every image (2026-10-12 review,
R23). Undeclared braces - JSON - still pass, and the guard is the page's,
as Generate's is. Labels are stored trimmed and a label of only
spaces is refused. Identical variant texts are not refused - counted as
duplicates in the preview, as `_expand` treats duplicates elsewhere - and the
page drops them before submitting. `CellKey`, `run_id`, resume and the
duplicate count read the variant's text, so renaming the variants changes
nothing about the run. In particular, swapping original and yours on the
same seeds shares a run, although the labels now mean different prompts.
The comparison therefore opens `job:<id>`, its own submission, and its
statistics recipe uses `--job`. This keeps existing run ids and partially
completed runs resumable. When a sheet reads several such submissions, the
flat Prompt axis remains available if a complete variable assignment names
more than one prompt: otherwise its (variant, seed) cell would silently keep
only the newest. Ordinary variable grids still suppress that redundant axis.

**The sheet lists a variable's values in the order the grid wrote them.**
`sheetValues` used to sort a `var:` axis with `localeCompare`, which read a
`size = small | big` grid as big, small - against the declared order
`parse_variables` promises. (The comparison's own labels - original,
reordered, rewrite, yours - happen to sort alphabetically in the order the
page sends them, so they never showed it; an earlier version of this note
said alphabetical put `original` below `reordered`, which it does not.) It
orders by the oldest image carrying each value: the grid renders values as
declared and variants in the order given, seeds outermost, so the first
image of each is in written order. Numeric and flat-prompt axes are
unchanged. The oldest *loaded* image is only the oldest a filter kept: star
the winners, tick Starred, and the order was whichever survived (a
`size = small | large` grid over seeds 20 and 21, with s20-large and
s21-small starred, read large, small). So when Starred is ticked, or the
search is anything but `run:<id>`, a sheet of one run with variables asks
once more for that run unfiltered before it renders (`learnSheetOrder`, from
`loadGallery`: the one extra request) and orders by the whole run's oldest
ids; if that request fails, the loaded images order themselves.
`chooseAxes` gives a varying `var:variant` axis the rows whenever anything
else varies: widest-first alone made the variants rows only while the seeds
outnumbered them (3 x 3, 3 x 2 and 8 x 4 all turned them into columns, the
tie going to the `var:` axes because `axesFor` lists them first). The
variants and the axis across them are placed from every varying axis, not
from what the listlike rule left. With one image per version loaded (a star
each under Starred, or what Delete unstarred kept), that rule dropped the
variants when each version had one image, or the seeds when each image had
its own seed, and the pin that took their place showed one image of the
comparison. Alone, the variants stay a strip in the columns, because rows
with nothing across are one column of full-width images. A variable a user
names `variant` by hand gets the rows too - the one name the sheet
recognises, held equal to `grid.VARIANT` by `tests/backend/test_grid.py`. Known gap:
ordering by oldest id still moves a value down for the run when its first
cell failed (a job skips a failed cell), when a resume rendered it later, or
when Delete unstarred removed the rows that carried it first, since the
server no longer has them to ask for. Recording each cell's declared index
would close all three; it would need a new column and is not done.

## The CLI reads PNGs and probes the server

**The CLI reads PNGs and probes the server.** `--from-image` reads
the app's PNG metadata from `.info` - not `.text`, which decodes every pixel -
through `png_settings.image_settings`, which the page's Load settings from
PNG shares (see "Load settings from PNG"), and
fills what the flags left unset *before* `apply_env`, so the record's
checkpoint reaches `AURADREAM_MODEL_ID`; quantization is deliberately not
carried (a Nunchaku PNG on Windows would ask for a mode the machine cannot
run) and job/run ids are displayed, never reused. `_server_holds_gpu`
probes `/api/status` after the `--dry-run` guard: `ready`/`loading` or a
timeout refuses with exit 4, connection refused is the ordinary no-server
case, `--ignore-server` overrides; the test fixture stubs it, or the suite
would refuse to run beside the developer's own server. `keep_rates` groups
on the same six-decimal rounding `completed_cells` uses and always includes
size; free text in its scope is refused rather than sent through the
fuzzy LIKE fallback.

**Windows closed-port refusal budget (2026-11-17).** A guarded standalone
CLI acceptance attempt stopped before loading because a closed loopback
port took about 2.03 seconds to return `WSAECONNREFUSED`; the old two-second
card-check deadline expired first and conservatively called it a server
that did not answer. `_server_holds_gpu` now allows five seconds per
request. Connection refusal still means no server; a real timeout, unreadable
status, ready/loading checkpoint or refused passcode still prevents a second
load. Authenticated requests retain the same no-redirect opener. This changes
the CLI's card check only, not the shared title/status probe defaults. The
regression models the delayed refusal without sleeping; the native read-only
probe and the failed scratch attempt are retained under
`work/standalone-launcher-cpu-20261117/` and
`work/turbo-standalone-cli-20261117-v1/`. The latter's missing logs were a
separate diagnostic-launcher problem: a Windows child with unspecified
stdio used character handles instead of its parent's redirected files.
Explicit forwarding fixes that harness; it never bypasses the server check.

**`--from-image` carries the variables** (`_image_variables`), as
`/api/rerender` does, because they are the only place a comparison
version's name lives. They carry only while the prompt pair is the image's
own, compared as text after the fill so a retyped prompt keeps them, and
never beside a `--grid-prompt` that holds a variable (a blank one is no
axis): a variable may have filled either half, and a label on another text
names a version it is not. A comparison version (`{"variant": label}`) goes
back through `expand(variants=[...])` as a one-variant prompt axis, so its
prompt is taken verbatim and a `{word}` in it is text, not a placeholder
with no values. A `{var}` assignment is already substituted into the prompt
and is attached to each cell as it is, leading the cell's log label as a
grid's own does. So is a `variant` value that is no label a comparison
could have recorded, because a user's own grid may name its variable
`variant`: its `none` value is empty and a long one is past
`PromptVariant`'s 40 characters, and the schema refusing it is what picks
the attach route. Known gap, older than that carry: every CLI run goes
through `expand()`, whose placeholder check `/api/generate` skips (see "The
CLI's loop, and jobs.submit's"), so a plain prompt holding a literal
`{word}` - typed, or read back by `--from-image` from an image Generate
made - exits 2 with `prompt: {word} has no values`; only a carried
comparison version is taken verbatim.

**`stats --by variant`.** It groups on `json_extract(variables, '$.variant')`
(`grid.VARIANT`), a comparison's version by its label. `--by prompt`, the
recipe first written for a comparison, printed one identical row per
version: a cell holds 37 characters plus `...`, and reorders share their
opening words. An XML prompt's newlines also broke the table; `_cell` folds
whitespace to single spaces. Rows rank by rate, then count, then first
appearance (`MIN(id)`), so a tie - an untouched comparison at 0% everywhere -
reads in written order, not in the label-alphabetical order of the GROUP BY.
The ranking itself is the table's contract, so versions are not forced into
written order. A comparison is read with `--job`, since run identity ignores
labels. A broader scope that gives a complete variable assignment two prompt
texts is refused with advice to use `--by variant,prompt` or a narrower job.
The check canonicalizes variable key order and stays within each emitted
stats group, so an ordinary `variant` by `colour` grid can aggregate colours,
and an explicit seed or steps grouping can separate different meanings.

**The CLIs write UTF-8 when redirected.** `generate`, `clear`, `stats` and
`reindex` reconfigure stdout to UTF-8 (`errors="backslashreplace"`) at the
top of `main()`: on Windows always, elsewhere when stdout is not a terminal.
Redirected or piped on Windows, stdout encodes with the locale's code page
(cp1252); a CJK or emoji prompt, or a CJK `--from` folder name, was then a
UnicodeEncodeError partway through the output, and `stats ... > out.txt`
exited 1 with only its header in the file. `isatty()` cannot be the Windows
test: `> NUL` is a character device, answers True and still encodes with
the code page, while the console itself is UTF-8 already
(`_WindowsConsoleIO`), so reconfiguring it changes nothing. A stream with no
`reconfigure` is left alone - a StringIO, or pythonw's `None`, where a
scheduled `clear --yes` must still run; the first version called `isatty()`
before that check, which made it an AttributeError. `reindex`'s per-file
lines go to `out`, bound to the same stream when the module is imported, and
reconfigure changes that stream in place, so they are covered too.
`tests/backend/test_cli.py` holds the four copies to one setup. Windows PowerShell's
own `>` is beyond it: that re-decodes a program's bytes with
`[Console]::OutputEncoding` before writing the file, and the README says how
to set that to UTF-8.

## The seed axis is a count or a list

**The seed axis is a count or a list.** `GridRequest.seed_axis` (the UI's
Seed list box, the CLI's `--seed-list`, exclusive with `--grid-seeds`) goes
through `grid.parse_seeds` - `parse_axis` with an int cast - and `expand()`
takes `seed_list`, which wins over `seeds` and the base seed. The ceiling
counts whichever applies. Listed values are **not** wrapped: the schema's
`ge=0, le=MAX_SEED` on the cell is what turns a typo'd `-5` into the
schema's own error rather than a valid 9.2-quintillion seed. A listed grid
is determinate on its own, so `_resume_needs_a_fixed_seed` waives the base
seed for it, and the UI does not write the first listed seed back into the
Seed box. The preview's `values.seed` is the list, or `[]` for a count.

## waiting_on and the ETA

**A queued job says what it waits on.** `Job.waiting_on` is `"load"` while
the weights are on their way and `"queue"` behind another job - a field
beside `status`, not a fourth state, because `cancel()` keys its instant
path on `queued` and a new state would have turned Cancel-during-load into
a multi-minute no-op. The label is set only when a load is actually
needed. Progress events carry `elapsed` (server clock, since the job
started running); the UI's ETA is the job's own pace over the fraction of
cells done, rather than the gallery's per-step median, so a run that has
slowed shows it. It runs from the end of the job's first progress event
(`etaFrom`: `(elapsed - e1) * (1 - f) / (f - f1)`), once a second has
landed, and there is none before that (2026-10-05): the first step carries
what no later one does - a pass's VAE encode of its source, the denoiser's
move onto the card under offload - and extrapolated from the job's start a
WAI pass said 28 s at step 1 for 9.5 s, FLUX.1's first image ~13 min. A
one-step cell's next event is the next cell's, whose own encode every later
cell carries too; a one-step job has nothing to estimate. The `done` summary goes into the
finish line, `#finish-note`, which sits outside the element `setBusy` hides
and which the next job's start does not clear.

The load's wait is on the page's clock instead, from the submission, since the
server's `elapsed` starts only when the job runs: "loading weights · 0:42",
ticking each second, "The first load of a session takes a few minutes." under
it, the bar indeterminate (a sliding stretch; still under reduced motion, no
`aria-valuenow`), and the topbar "<checkpoint> · loading…" - asked for as soon
as the POST returns - where it used to drop the name. The clock is an
`aria-hidden` span inside `#progress-text`: that is a status, and the whole
text rewritten each second was read out each second for minutes; "loading
weights" is said once, and the topbar and the title carry the clock. The
stream's error handler stops the ticker - it wrote "loading weights" over
"reconnecting…" every second while the topbar said the server was not
answering - and the snapshot a reconnect opens with starts it again. A cancel
during the load says the weights keep loading, which they do. Unload has one
writer, `syncUnload` (busy, another tab's job, Expand, the critic, a load, no
server), held with
`aria-disabled` and the reason as its title, which a press says (as Generate's
does: disabled, the reason was out of a keyboard's reach), and hidden while
Load is shown; an Unload refused by a load goes when the state turns ready.
The two take each other's place, so the press that hides one hands focus to
the other rather than to the page's body.
Under a budget the estimate is held to it, on the server's clock alone:
`deadline - started_at - elapsed`, "~1 min left (budget)" where that is the
sooner - the budget means "start no cell after", so the end is up to a cell
later.

While the strip is empty - its idle or held line - the viewer's line mirrors
the clock too (`viewerWaiting`, 2026-10-05; the review's U27 option): "Loading
weights · m:ss - the first load of a session takes a few minutes.", the clock
aria-hidden, one line. After Generate the eye is on the viewer, where "Nothing
generated this session" had stood for the minutes a first load takes. The
line's own nodes are kept and put back when the ticker stops - at the first
progress event after the load, not at the first frame: a checkpoint with no
preview map sends no frames (SDXL too, before 2026-11-12),
and the clock would have frozen there.

**What a queued job is behind** (2026-10-05). A paused job keeps the gate, so
a job queued behind it from another tab read "waiting for the job ahead…" for
as long as the pause lasted, and the tab that could press Resume showed
nothing waiting; a job submitted during another tab's critique said the same,
with no job ahead at all. The manager now keeps who holds the gate
(`JobManager._holder`: a job's id, or `run_when_idle`'s `holder`, "critic" or
"expand", which the two routes pass, with the ticket an editor action was sent
with, `_ticket`; `JobManager.card()` answers ("job" | "critic" | "expand" |
None, ticket) for the status's `card_holder` and `card_ticket`, which Expand's
running line reads), and a queued job's `waiting_on` is read
off it: `paused`, `critic`, `expand`, or `queue` behind a running job, and
None for a lone job's first frame on an idle server. The label must follow
the holder, not only the moment a job arrives: the second of two jobs queued
during a critique went on saying "critic" for the whole of the first job's
run. So every job past its load and waiting at the gate (`_at_gate`) is
relabelled, with a status frame, when a job takes the gate - which also
catches a job that looked at the gate between its release and the next
holder's start and saw nothing ahead - and, by `_hold`, after a pause and after
a resume. Both run on the event loop, which owns the job table the worker must
not walk. The page says "waiting: job ahead paused" with a line on where to
resume it, and "waiting for the critic…" or "waiting for Expand…" with whose
they are; the paused tab lists the job behind it, from the server, and its
cell line counts what waits. What a queued job waits on, in words (the job
ahead paused, another tab's critic or Expand, the first load), rides in
`cellArgs` (`showCell`'s `note`), so the queue's redraw (`setQueue`) and a
Pause press say it again: they had wiped it under a progress line still
saying "waiting" (2026-10-05).

**The live regions say only what changes.** `#progress-text` keeps its coarse
state and is written only when its spoken text changes (`setProgressText`;
the load's `tick` writes "loading weights" and its aria-hidden clock itself),
and a single image's step count is an aria-hidden shown half (`.seen`) beside
a visually hidden "denoising…" (`.said`), as the load's clock is; the mirrors
and the title read `progressShown()`. The topbar's name was rewritten with the
same words at every 3 s poll, a new node in a live region all session, and is
now written only when it changes. A job's end and a job joining the queue are
said once on `#job-said` (A cell's failure is the cell's).

## The CLI's loop, and jobs.submit's

`generate.py` duplicates the sweep loop from `jobs._generate` rather than
importing it: that method is welded to a `Job`, an event loop and an SSE
queue, none of which exist in a CLI. What it no longer duplicates is *which
images to make*: the CLI and `/api/grid` both call `grid.expand()`, which
with no axes set yields exactly the old runs loop (`seed + index *
num_images`, same wrap helper), so a grid cell in the browser and one in the
terminal cannot drift apart. **`jobs.submit()` - the plain `/api/generate`
path - is the one remaining copy of that seed loop**, kept inline
deliberately: routing it through `expand()` would apply the grid's
placeholder check to an ordinary prompt with braces in it. Its arithmetic is
asserted equal to the CLI's in `tests/backend/test_cli.py`. The CLI still owns the
per-image `seed + offset` and the `save_image` call, and shares
`gallery_reports.estimate_seconds` with the preview. Nor does it duplicate settings:
`--model/--quant/--offload` are written into `os.environ` *before* the first
import of `backend.config`, because `settings` is a frozen dataclass whose
fields are evaluated at import time.

## events() opens with done

`events()` opens with a `done` event, not `status`, for a job that has already
finished — otherwise a stream attached after the fact (a reload, or a queued
job the cancel endpoint ended) leaves the client waiting on an event that will
never come.

## Reviewing unfinished work (2026-11-15)

An empty volatile Jobs list after restart must not make a retained partial
run undiscoverable. The existing Runs picker knew historical outputs, and
Finish already knew exact replay eligibility, but finding the right entry
and then the Finish control required prior knowledge. Review unfinished
work connects those existing contracts without inventing a recovery API.

This is a bounded review, not an inferred unfinished-only list. Recent run
summaries cannot tell whether low output count means interruption, deletion,
a completed small run, or a held replay. We show the latest 20 scoped runs,
then read exact details only when a person checks a row. Retained/binned
counts and the Finish refusal remain visible beside the action. A separate
View saved outputs path shows all live outputs of the reviewed run. A sheet
opened this way temporarily lifts gallery filters that would hide those
images and restores the earlier view on close. Bundle & clear links to
the cross-checkpoint review before removing the local plans. Image bundles
restore saved output and do not carry the cells needed by Finish.
No image generation is automatic and the current composer remains untouched.

The list and row reads own a dialog epoch plus the server/checkpoint/scope.
A change away and back still requires Refresh. Finish checks that ownership
both before and after its asynchronous eligibility read. This is distinct
from proving a surviving tab reconnects: the outcome here is a discoverable,
deliberate user control after a fresh page, not API-driven completion.

The desktop entry sits with the generation panel's recovery/status controls,
not inside the gallery header. Adding a full-label button to that constrained
row changed its wrap thresholds: selection could no longer keep Delete
unstarred and Re-render in stable slots, and cards moved down far enough to
clamp the context menu. Preserve the gallery's established geometry instead
of shrinking search/Runs or weakening its selection/menu regression checks.
The same recovery button moves into Gallery Filters on a phone.


## Finding older unfinished runs (2026-11-15)

A retained partial run and a never-started zero-image run remain recoverable
through existing API contracts after restart. But after 21 later completed
runs the review's initial 20 summaries exclude both, with no route to older
entries. An owned CPU worker/browser reproduction confirmed this: the API's
bounded 200-run list contained 23 runs, while the actual dialog hid both
recoverable ones. This was a discovery gap, not a generation/replay defect.

Include older runs now deliberately reads the existing maximum of 200
summaries. Find in loaded runs filters their prompt/run ID locally; the
screen says its loaded-count and history boundary, including no matches.
Expansion does not issue any per-run details/preview calls. Each run still
needs an explicit Check, and Finish retains all prior pins and guards.
Refresh retries a failed expanded read at the same cap, but changed scope
and a reopened dialog reset to 20. Expanding replaces the summary list, so
checks must be deliberately requested again. This is not exhaustive history
pagination and does not imply a run beyond the latest 200 is accessible here.

Finish feedback belongs to its run row, so filtering to a different unfinished
run cannot carry over another run's "nothing missing" message.


