# Plan: regional compilation of FLUX.1

**Current status, 2026-11-18: `PERF#1` USER.** The bounded private Windows
card table is measured, including early-request latency and artifact-local
recovery/control replay. V6's historical RGB gate remains failed; the separate
v7 uncancelled control reproduces its recovery RGB with the exact retained
artifacts. No precise cross-build cause or general cold-rebuild bit identity
is established. Matt's image-pair judgment and source/release/artifact-rebuild
policy remain; public admission and default compiler installation stay closed.
Earlier dated statuses below describe their source stage.

Matt can judge the twelve retained Eager/Regional pairs in the
[offline blind review](../blind-performance-review.md).

**Status, 2026-10-27: CPU contracts, persisted carry, private loader/call wiring,
backend publication/teardown, startup compiler-cache ownership and unavailable
selector/settings/status/UI, composer/replay resolution and bounded diagnostic
source/presentation are implemented. Real nonempty admission,
optional toolchain setup and card qualification remain
`PERF#1`.** This is the next slice from
[R1](../reviews/review-2026-10-25.md#r1-compile-the-denoisers-repeated-blocks), not a
speed result or approval to load a model. No package, model or compiler was
installed. The isolated CPU policy probe and its earlier native-CUDA initialization
failure are recorded below; no model or GPU generation was run.

## Unavailable performance configuration

Models now offers inspectable Eager/Regional v1 and Native/cuDNN v1 choices.
`Settings.loader_execution` and one immutable selection snapshot retain their
canonical named intent. V2 startup preferences read legacy v1 as Eager, preserve
explicit overrides and write the recipe atomically. Named `--compilation`/
`--attention` flags and matching app-owned environment variables carry the same
choices; none changes global Diffusers attention settings. Per-render FBC stays
in composer settings instead of becoming a loader option.

Configuration and execution are deliberately distinct. `load=false` may save
a structurally compatible unavailable recipe; unsupported model/placement or
stacked recipes are refused with their chosen values intact. Save configuration
does not download or load. Omission retains the current loader recipe, whereas
explicit null/empty chooses Eager/native. An execution-only change participates
in unload, equality, revision, stale-tab refusal and rollback. Descriptor workers
read one frozen snapshot, rather than mixing a concurrent switch into option rows.

Every real load/render boundary still refuses nonempty intent, even when working
Eager weights are already ready or a request omits execution. Queue checks precede
stamps/holds/retained work; public backend load forwards only after its closed
availability guard. Pure codecs and record normalization remain independent of
runtime selection. Request/base/grid construction retains omission versus an
explicit Eager replay, and normalization never erases a known recipe if a future
caller has independently established availability. CLI flags/environment refuse
before source/project reads; the remote CLI checks server intent before reference
lookups and preserves explicit Eager flags/replay on the wire.

Malformed execution-bearing saved preferences or explicit environment choices
keep a fixed diagnostic and refuse loading/rendering instead of falling back to
Eager. Exact bounded prior bytes, including invalid preferences, survive failed
repair before selection. Explicit valid replacement or `--defaults` can repair
the configuration. No saved profile, browser draft or automatic-start checkbox
grants runtime permission or actual qualification.

The browser says configuration only and holds Load/Generate with a reason. Drafts
survive polling, reload, another tab's placement changes and edits during Save.
FBC persists per browser and participates in Reset/Reuse/Undo; nonempty recorded
recipes retain their existing held Reuse behavior. Known choices remain off by
default. The four unrelated product decisions stay undecided.

Unknown or malformed browser performance choices are also retained: fixed
placeholders and action holds never serialize arbitrary payload into labels,
URLs or requests. Explicit replacement/Revert/Off resolves that intent; Reset,
Eager Reuse and Undo deliberately replace or restore it. The final 84-step smoke
contains these cases. It went unrun after the browser denial, then passed on
2026-10-27 once access was restored ([tooling](plan-tooling.md#browser-smokes-in-ci)).

Focused execution/storage/replay/grid/CLI/map checks passed 574 cases before two
new assertion-only failures; the corrected CLI/admission group then passed all
155. Selector/model APIs passed before an oversized parameter-ID fixture hit a
Windows environment-length limit; the final startup/preferences group passed
123 cases after short IDs, without changing payloads or assertions. Independent
backend/admission/UI source review is clear. The browser/visual limitation is
recorded in [tooling](plan-tooling.md#browser-smokes-in-ci): one diagnostic run
reached 74 steps and five inspected screenshots, but the corrected final smoke
was blocked before step 1 by an actual Windows access denial. No full browser,
GPU, memory, speed, pixels or quality acceptance is claimed.

Final CPU/source validation passed **5,490 tests, seven platform skips and 75
existing warnings** in **273.85 seconds**, with two workers. This explicitly
excluded every `tests/test_browser*.py` file and `tests/test_run_smoke.py`; it is
not a claim that the normal whole-suite/browser gate passed. A separate cold
Node/output/map group passed **60 checks** without a real browser, and all
**53 classic scripts** passed the syntax/shared-scope guard. Whole-scope pinned
Pyright checked **128 sources with zero errors/warnings**, and repository Ruff
passed. An initial broader command was rejected by automatic approval review
before execution over browser-launch risk; the narrower scope was accepted.
All test processes closed, and no denied browser action was retried.

**Runtime resolution contract.** Omitted execution means a fresh composer whose
resolved recipe includes the selected loader. Present execution means a complete
replay, including null/empty as legacy Eager; its loader portion must match the
selected loader exactly. A separate submission-only step-cache choice belongs to
the composer and cannot accompany a replay field, even when explicitly Off.
Cache-only replay metadata therefore never inherits a different selected loader.
Resolution must precede planned, duplicate and run identities. Portable record
codecs remain independent of runtime selection, and unsupported combinations are
refused without conversion. Resolution grants no runtime availability.

The resolver now feeds Generate/grid, queue admission, retained-run Finish,
backend/fake boundaries and both CLI modes before identities or source/device
effects. Submission subtypes cannot hide an unconsumed cache choice from direct
callers or normalization. Older AuraDream PNGs and retained cells remain
explicit Eager replay; A1111 prompt/settings extraction remains fresh composer
input. Stamped masks use narrow copies. Public nonempty guards remain closed.

Independent source review accepted the resolver. Its final targeted runtime/docs
group passed **262 checks**; another **45 disjoint pure-diagnostic helper checks**
passed in that process but belong to the next slice. The earlier wider affected
group passed 487 cases before cold private-state guards exposed an ordering
regression; those guards now refuse before typed request resolution, preserving
the existing no-device-work assertions. A prior omission assertion now distinguishes
raw input from deliberately resolved output. Pinned Pyright checked 128 sources
with zero diagnostics and Ruff passed. These checks use fake/CPU source paths;
browser and real execution qualification remain incomplete.

## Registration and first-call observations

Diagnostics describe one published regional registration and its first attempted
forward. The bounded states are pending, running, returned, failed and cancelled.
Preflight or policy-entry refusal leaves pending because no forward was attempted.
Returned requires successful post-call ownership checks and strict-policy exit.
A job cancelled after a returned forward can still report call returned beside
job cancelled; these observations describe different boundaries.

Snapshots carry a per-load identity, fixed recipe/registration names and an
optional fixed failure stage. They contain no error, traceback, timing, model
reference, cache-hit or qualification claim. The pure owner uses first-call tokens
and retirement so stale completion cannot update a replacement. API reads stay
cold, and terminal jobs retain frozen scalar observations rather than a backend
or pipeline reader. None of these fields participates in reproduction identity.
A registration or returned first call proves no warm kernel, disk-cache hit,
speed, memory fit, output quality or repeatability.

All **159 focused checks** passed: 45 pure-helper, 67 backend, 23 ownership,
10 API, eight job and six documentation-map cases. These include held fake
forwards before callbacks, successful/failed/cancelled calls, failing or
suppressing policy exit, original cause preservation, retired/stale readers,
same-checkpoint reloads and frozen terminal jobs. Pinned Pyright checked all
128 backend/tool sources with zero diagnostics, Ruff passed and independent
review is clear. No compiler/model/GPU workload or browser was run; ordinary
test setup retains its existing availability guard. Public admission is closed.

**Bounded page presentation.** Models labels the actual loaded checkpoint's
registration and first-call observation in its existing fixed-height note,
separately from an unsaved selection. Progress preserves its image/batch/cell
counter and adds the watched job's own last reported first-call state; terminal
jobs keep their frozen observation. Fixed detail is available as a title and
accessibility description, cleared by ordinary progress/finish writes. Missing
or invalid data clears the caption, delayed snapshots cannot reverse one load's
terminal state, and a different load/server replaces the observation. Pending
describes the last report: a lazy first call may already be running before its
next callback. No new polling, controls, loading or qualification is inferred.

Source review caught and corrected a lost multi-image counter, stale diagnostic
tooltips and overly definitive pending wording. Node VM checks use inert DOM and
EventSource stubs; they neither boot the page nor launch a browser. Screen-reader
behavior remains unverified; the Windows browser smokes passed once access was
restored on 2026-10-27. Request-driven caching and conservative attention policy
source are built in their owners. Nonempty render admission, compiler/toolchain/
cache qualification and the card pass remain separate gates.

The focused page/static/maps group passed **44 checks**. The broad CPU run then
found one stale expanded-cell assertion expecting a raw empty recipe; it now
expects resolved Eager while checking that the caller's validated object stays
untouched. All **192 affected queue/resolver/page/static/maps checks** passed.
The initial Node fixture's nested slash escaping was corrected without changing
production behavior. All 53 classic scripts pass the syntax/shared-scope guard,
Ruff passes, and the unchanged Python runtime sources retain their zero-diagnostic
pinned type result over 128 sources. These checks grant no browser acceptance.

The final two-worker CPU/static/fake regression run passed **5,749 tests, seven
platform skips and 75 existing warnings in 272.70 seconds**. It explicitly excluded
all `tests/test_browser*.py` files and `tests/test_run_smoke.py`, and used the existing
repository interpreter with fresh task-owned scratch. Its receipt is
`work/performance-source-cpu-root-a2.txt`. This is a passing restricted CPU result,
not a normal whole-suite, browser or card qualification result. Independent
source review and the remaining-TODO audit found no further unblocked source
slice after this presentation work; `PERF#1` is CARD with the documented access,
toolchain and qualification prerequisites unchanged.

## CPU contracts, admission and persisted carry

`backend/execution.py` defines one frozen, extra-forbid `ExecutionSpec`
with the three named recipe fields, canonical empty/key helpers, installed
distribution facts and the pure first-regional-candidate matrix. Even a
matching candidate cannot run. `GenerateRequest` recognizes the shared
field and refuses every nonempty recipe; submission, queue admission,
`applied()` and direct real/fake backend boundaries also refuse internal
requests which bypass schema validation. Queue admission checks the whole
cell list before mask stamping/holds, retained work or loading, even with
an explicit run id. The real direct-generation guard precedes device/peak
queries and pipeline work. Unknown fields or recipe names are rejected,
including unvalidated copies of the execution specification itself.

The switch request now also recognizes the typed execution extension instead
of letting Pydantic ignore it. Cold selection validation refuses every nonempty
or malformed recipe before resolving loader/catalogue options, checking Hub
access, saving preferences or unloading working weights. Direct/copied internal
callers use the same guard. Omitted, null and empty specifications remain Eager;
this boundary adds no public selector or nonempty runtime permission.

The focused model-switch/startup group passed **146 checks**, including all
three recipe fields and their combination for both current/other checkpoints
and both load flags, malformed/direct/copied inputs, unchanged preference bytes,
empty Eager spellings and stale revisions. Independent review is clear. The
first run's request assertions passed but a test sentinel intercepted legitimate
lifespan unload; limiting it to the request corrected the fixture without
changing production behavior. The passing run used fresh task-owned scratch.

Raw validated requests may retain an empty specification; its canonical key is
None. Runtime resolution and `GenerateRequest.applied()` normalize that spelling
to None using narrow copies, avoiding whole-request validation of a stamped outpaint.
The nullable `images.execution` column migrates on every connection. Shared
codecs carry canonical named JSON through records, PNG chunks, verified
bundles and both reindex paths. Known recipes remain inspectable and
portable without becoming executable. Unknown names and explicit SQL/PNG
disagreements are refused; a field absent from an older schema may recover
the other source's recipe. Gallery ids may remap or sources disappear
without dropping the recipe. Same-filename imports cannot replace another
recipe's identity. File-based readers explicitly refuse app-owned text after
PNG image data instead of missing a late recipe through Pillow's header-only
metadata view. A bounded keyword/header scan restores the source position
and adds no pixel decoding or second full archive read.

CellKey has one shared execution element before canvas/crop, keeping shape
at `[-2]` and seed last. An absent recipe is explicitly removed from hashed
run definitions before legacy shape/extension compaction; trailing-None
trimming alone would rename mixed-size and noncenter runs. Six pre-change
layout hashes are pinned, including comparison grids. Empty execution
remains SQL NULL and absent from PNG chunks. Existing eager identities and
metadata bytes remain unchanged.

Re-render, Swap tags, Mass refine, More seeds, retained Finish, PNG settings
and CLI replay refuse unavailable recipes rather than render eagerly.
Browser Reuse is held with its reason before composer/Undo changes or
source lookup; a held lightbox press keeps the dialog open. No Models,
environment or CLI selection, compiler installation or runtime compilation
is included.

Checked on Windows/Python 3.13.15: 605 focused execution, queue, grid, API,
inpaint/outpaint and CLI tests pass. The six affected production modules
pass the pinned Pyright basic check; metadata/import checks load no torch,
diffusers or Hub module in a fresh subprocess. No model or GPU acceptance
follows from these results. The carry stage additionally passed 537 focused
foundation/regression checks and 30 replay checks. Edge passed the new
synthetic-record `smoke-execution-reuse` and existing `smoke-png-settings`;
the former is a browser fixture over an eager fake image, never a compiled
render. Runtime and separately approved card stages must land before a
nonempty recipe can become available.

Final integration evidence: the complete offline CPU suite passed **4,405
tests, eight platform skips**, in **211.01 seconds** with two workers on
Windows/Python 3.13.15. The pinned checker analyzed **108 Python sources
with zero errors/warnings**, and repository ruff passed. Independent review
fixed retained-destination SQL/PNG disagreement and a held Reuse press
removing an existing Undo; the expanded fixtures cover both. No Linux,
hosted CI, model load, compiler execution or GPU qualification is claimed.

## Inactive registration and policy helpers

`backend/backends/regional_compile.py` now validates the exact defining
FLUX model and both repeated-block classes, complete declarations, callable
APIs and fresh root/region compile state before mutation. It registers
`backend="inductor", fullgraph=True, dynamic=False, mode="default"` inside
the installed context-local strict policy. Setup failures, including
cancellation and policy exits, discard the unpublished candidate exactly
once while preserving the original exception. A handle records region
counts and drops only its own references on close; it cannot unwrap a
partially registered model or reset another caller's compiler state.

All **32 helper tests** passed, with Ruff and narrow pinned Pyright clean.
Tests use strict defining-class/registration stubs and the installed
`ConfigModule.patch` on a synthetic two-flag module to check nested/thread
restoration. A reviewer caught the precompiled-root case; its regression
proves no policy entry or model/block registration occurs before refusal.
The helper cases use no real Flux or Dynamo import graph, compiler, tensor,
model or cache operation and reject new device calls. The normal test
conftest still ran its established Windows CUDA-availability guard; that is
no model or performance qualification. Real lazy imports,
fallback/recompilation behavior, toolchain/cache setup, loading/call wiring
and card qualification remain. There are no production callers and every
nonempty execution recipe remains refused.

## Backend publication and teardown ownership

The real eager `DiffusersBackend.load` now uses an unpublished candidate for
returned component overrides and the complete pipeline. It owns those references
through shard-context entry/exit, placement, VAE options, callback validation,
progress/diagnostics and weights-context exit. Publication happens last, transferring
parameters, effective recipe and an optional owned regional registration together.
No loader calls the regional registration helper and no public selection is added.

A failed construction can already have loaded overrides, so their argument mapping
is cleared even if shard-context entry or `from_pretrained` fails. Failed-load
frames retain the candidate rather than a separate pipeline/VAE/bound-method alias.
Candidate cleanup drops its application references before the existing allocator
release outside the backend and weights locks. Cleanup failures attach diagnostics
without replacing the primary exception. Retained arbitrary library exception
frames may still own their arguments; this is not a guarantee of physical GPU
reclamation or permission to strip useful tracebacks.

Both unload forms use one detach path for base/sibling pipelines, adapters,
parameters, recipe and registration. Compatibility caches and console preference
remain; a contended `try_unload` mutates nothing. A privately supplied nonempty or
malformed loaded recipe cannot make an ordinary eager request reach device, peak
or pipeline work, including direct private generation. Ordinary request admission
and every nonempty-render refusal remain unchanged.

All **23 isolated synthetic checks** passed with `--noconftest`; the combined
ownership/runtime-settings/execution/profile/upscaler group passed **195 tests**. The changed
production source passed pinned Pyright and Ruff. Independent review fixed retained
load aliases, ownership of overrides before pipeline construction, context-entry
cleanup and a test assertion which cleanup-error preservation could otherwise
swallow. Weak-reference results are now asserted outside the exception context.
Tests use synthetic loaders/runtime modules and release hooks, never model weights,
real compilation or device execution. A fresh subprocess also forbids framework
imports while checking loaded-recipe refusals. Full regional setup, actual execution
under strict compiler policy, selection/loader controls and card qualification
remain separate stages.

The complete offline CPU gate then passed **4,920 tests, eight platform skips
and 75 existing warnings** in **225.12 seconds** with two workers. Pinned Pyright
checked **120 production/tool sources with zero errors/warnings**, and repository
Ruff passed. The first full run found an old upscaler fixture constructing the
backend with `__new__`, bypassing its initialized execution fields. It now uses
the ordinary cold constructor; its unsupported-upscaler and no-normalization
assertions are unchanged. No production guard was weakened.

## Private loader and invocation wiring

The public no-argument `load()` now delegates to `_load_prepared(None)`, so the
ordinary eager path uses the same transaction as private regional preparation.
An explicit private regional specification is canonically revalidated and checked
against the cold dependency/model/placement matrix before weights or framework
imports. A fixed nonnative external-attention startup warning also refuses that
private experiment without echoing or changing the environment. This does not
settle later environment mutation/effective-import precedence for public selection.

After normal placement, VAE options and mandatory callback/progress checks, the
candidate registers its transformer and validates the returned owned handle and
fixed discovery facts. Failed setup invalidates the candidate immediately;
allocator release remains with the outer transaction after backend/weights locks
exit. The registration and recipe transfer together only at final publication.

Both actual direct and refine pipeline calls now use `_invoke_pipeline`. Eager
forwards once without entering compiler policy; its existing `no_grad`, schedule,
refine generator and hook-cleanup scopes stay outside the wrapper. A private
regional call requires its exact live base root/registration/fixed facts, one
image and no adapter, and enters strict policy around one forward. Success,
compiler failure and cooperative cancellation restore policy without eager retry.
Every public nonempty request, applied and direct-generation refusal is unchanged.
This wiring adds no selector, dependency install, warm-up or permission to render.

All **29 new isolated tests** passed with `--noconftest`. The focused ownership,
execution/runtime-settings, regional, schedule, refine/inpaint/upscaler and module
map group passed **394 checks**. Tests use synthetic pipelines, blocks and runtime
modules; a fresh subprocess forbids framework imports during cold refusal. Both
changed production sources pass pinned types with zero errors/warnings, Ruff is
clean and independent review is clear. These checks establish wiring and failure
ownership, not real registration, kernels, memory, pixels or fallback-free card
execution. Public admission, optional compiler/cache setup and the card protocol
remain separate stages.

The complete offline suite then passed **5,060 tests, eight platform skips and
75 existing warnings** in **223.40 seconds** with two workers, including the
new Windows mutation mechanism. Pinned Pyright analyzed **123 production/tool
sources with zero errors/warnings**, and repository Ruff passed. All owned
validation processes ended successfully. No real model, compiler or GPU
generation was used for this private-wiring stage.

## Shared Native attention invariant

The later shared Native invariant fix adds read-only effective-dispatch and
complete processor checks before regional registration/publication and before/
after one strict forward. A startup warning alone cannot exclude import-frozen
or later nonnative overrides. The common guard lives in `attention_selection`,
with FBC delegation; it neither resets defaults nor chooses public override
precedence. Changed successful results fail, while primary errors/cancellations
retain identity plus diagnostic notes. Eager and all public guards are unchanged.
The fix passed **755 focused checks** and **154 isolated synthetic checks**,
three-source pinned types with zero diagnostics, Ruff and independent review.
All jobs ended. Broader fixtures retain their ordinary availability guard; actual
dispatcher/model/device/kernel behavior remains unqualified.

## Startup compiler-cache ownership

`compiler_cache.py` defines a pure gallery/runtime/recipe namespace and separate
Inductor/Triton artifact directories outside gallery outputs, bundles and the
served static tree. The private default is `auradream.compile-cache` beside
the database, ignored by Git and excluded from gallery exports. A private root
override is validated without relocating or sweeping existing cache contents.
This supplies a source contract, not an installed toolchain or cache-hit result.

Only the owned `python -m backend.main` bootstrap has a one-use initialization
window, after launcher configuration and before project workers/requests. Imported
ASGI hosts and direct backend construction seal it; None and failed initialization
seal it too. None creates no directory or environment value. A module-prefix
observation refuses already imported compiler consumers, but does not prove that
an unrelated host has no importing thread. Embedded hosts cannot establish that
startup guarantee by invoking a hot loader.

Initially present compiler cache variables are preserved and refused even when
their text equals the proposed path: matching text does not establish ownership.
Successful initialization fixes both environment values and directory identities
for process lifetime. Existing links, served/gallery overlap and malformed plans
are refused. Scratch usability probes use Windows handle-owned deletion or an
anonymous Linux file, with no pathname-unlink fallback. Partial initialization
retains its operation/ownership receipt; unknown closes are never retried, external
values are never overwritten and created directories are not swept after failure.

Private regional preparation requires that existing binding before weights move;
same-recipe reload and pre/post-forward checks also refuse environment, directory,
runtime or protected-path drift without repair. Primary forward errors/cancellation
retain identity with diagnostic notes. Unload and failed model setup retain the
process cache binding. Eager remains cold and all public nonempty-render guards
remain closed. Optional compiler installation, actual lazy compilation, Windows/
Linux cache behavior, retained-cache reuse and card performance remain unqualified.

Independent review is clear. The final six-file synthetic lifecycle group passed
**255 checks** with real Torch/Diffusers/Triton/Hub imports blocked, plugin autoload
off and `--noconftest`; this includes owned Windows scratch probes, uncertain
close/no-retry and zero/unavailable inode refusals. Three changed production
sources passed pinned types with zero diagnostics and focused Ruff passed.
An earlier broader guarded batch reached 253 passing checks plus 84 setup errors
because two unchanged helper fixtures require importing real Torch. The final
bounded group kept the strict guard and excluded those helper files; it added no
shim or weakened assertion. Their established checks belong to the normal full
CPU gate, which retains its existing availability guard. No new OS denial or
real compiler/model/card qualification occurred.

The combined offline integration gate then passed **5,428 tests, eight platform
skips and 75 existing warnings** in **232.61 seconds**, with two workers and
file-based distribution on Windows/Python 3.13.15. Whole-scope pinned Pyright
checked **128 production/tool sources with zero errors/warnings**, repository
Ruff passed, and every owned validation process closed successfully. The complete
suite covers the established helper fixtures excluded from the stricter isolated
batch. This is CPU/source integration evidence, not real compiler-cache reuse,
GPU performance, Linux or hosted acceptance.

## Installed CPU compiler-policy probe

One isolated worker now exercises the actual installed Dynamo configuration
and `strict_compiler_policy` with tiny float32 CPU arithmetic modules and a
custom Python graph backend. Its diagnostic uses `fullgraph=False`, static
shapes and isolated recompilation state: fullgraph has a separate hard-error
path which would not isolate the policy flag. Under a subprocess-local limit
of one graph, the same shape runs twice through that graph, a new shape raises
`FailOnRecompileLimitHit` without another backend execution, and an intentionally
failing backend propagates `BackendCompilerFailed` with its original cause.
Nested contexts and both error paths restore the caller's actual flags.

The worker runs with one CPU thread, owned temporary/cache/debug paths and
inherited Dynamo/compiler repro controls removed. CUDA availability is
explicitly mocked false to model CPU-only CI. A native `_cuda_init` guard,
as well as Python aliases, must remain untouched; the final receipt records
no initialization attempts, an intact guard and uninitialized CUDA. No
checkpoint, Diffusers model, Inductor backend or toolchain runs.

The first trial's incomplete Python-only guard did reach native CUDA
initialization while Dynamo preserved RNG state, despite CPU inputs. That
child exited with an error before its graph backend; no GPU tensor or
generation was requested. Its stderr is retained under
`work/pytest-regional-cpu-policy-20261026/test_real_strict_policy_propag0/worker.stderr`.
The corrected final guarded run passed its one subprocess test in 3.84 seconds,
with Ruff clean and independent review accepted. Its receipt is under
`work/pytest-regional-cpu-policy-20261026-3/test_real_strict_policy_propag0/`.
This proves the bounded CPU failure policy, not regional kernels, native CUDA
behavior, model compatibility, fallback-free card execution or performance.
Runtime admission remains closed.

## Diffusers 0.42.1 registration compatibility, 2026-11-17

The installed `FluxTransformer2DModel`, joint/single blocks and
`ModelMixin.compile_repeated_blocks` still match the private registration
owner. A new isolated CPU probe builds one tiny exact block of each family,
then runs the production inspector and `register_regions` through the real
Diffusers registration method and real `nn.Module.compile`. Only the
`torch.compile` boundary is replaced by a recording stand-in. It observes
`backend="inductor"`, fullgraph/static/default arguments and the actual scoped
Dynamo flags; it never invokes a compiler backend or a forward.

The probe checks no root compilation, exact per-block registration, refusal
of already registered regions before another mutation, reference-only close,
and a deliberately failed second registration which preserves its cause,
discards the unpublished candidate once and restores caller flags. Framework
imports after Torch's initial import are guarded against compiler, CUDA and
network activity; all counters stay zero and CUDA remains uninitialized.
The receipt hashes installed FLUX, ModelMixin and the actual
`torch/nn/modules/module.py` source, with exact runtime versions. This is
registration/source compatibility only: no model weights, Inductor backend,
Triton compiler, CUDA kernel, quantized/offloaded pipeline or card result.

The private regional candidate now additionally accepts **exact 0.42.1**;
other patches/development/local variants still refuse, and the original
0.40 matrix is retained. Its pinned Triton requirements and all public
nonempty admission guards remain unchanged. The current Windows environment
has neither Triton distribution installed, so actual private preparation still
refuses in the missing-toolchain words; source compatibility is not a bypass.
No dependency, environment or cache policy was changed.

Validation: **419 focused execution, registration, backend ownership and cache
checks passed**, one existing Starlette warning, 40.22 seconds. The final
guarded real-class receipt is
`work/regional-0421-focused-a1/test_installed_flux_registers_0/receipt.json`.
Independent source review found no blocking issue. The existing CPU Dynamo
policy probe remains a separate check of actual scoped failure semantics;
neither probe establishes toolchain, kernel, cache-hit, speed or card fit.
`PERF#1` remains at CARD for those requirements.

Final candidate/runtime/documentation checks passed 166 tests, Ruff passed,
and pinned Pyright checked 215 sources with zero diagnostics. The broader
full-suite gate will run again with the next integrated feature slice; the
419 focused checks above cover this source-only private-matrix change.

## Tiny Windows CUDA toolchain, 2026-11-17

A separate, guarded **tiny toolchain probe passed** on the RTX 5080. It used
one fresh Python 3.13.15 child in a cached, offline uv overlay containing
`triton-windows==3.7.1.post27`, torch 2.13.0+cu130, torchao 0.18.0 and
diffusers 0.42.1; driver 616.92, CUDA runtime 13.0 and cuDNN version integer
92000. The base environment still has neither Triton distribution. The
[compact audited receipt](../../measurements/perf1-tiny-toolchain-2026-11-17.json) owns the
exact versions, hashes, measurements, guards and remaining limits.

The overlay's package files live outside its temporary `sysconfig.platlib`.
Worker-local `CC` and `CUDA_PATH` therefore explicitly selected the
RECORD-verified bundled TinyCC and NVIDIA directory; both runtime resolutions
and imported compiler paths were checked. TinyCC reported
`0.9.28rc 2026-03-07_mob@05bb793`, ptxas `12.8.93`. No persistent PATH change,
base-environment dependency/lock change or application admission change was made. This result
applies to that explicit overlay/tool selection; an ordinary default compiler
installation was not tested.

| Check | Result |
|---|---|
| Direct Triton JIT, 4,096 float32 values | Addition exactly matched Torch CUDA; retained PTX 8.7 targeting `sm_120a` and an 8,992-byte CUDA ELF cubin. Phase cost 7.054 s. |
| Actual Inductor, fixed elementwise shape | Exact first/warm outputs; one backend graph, two attempted/returned compiled calls, one logical generated-kernel metric. Phase cost 27.854 s. |
| Strict policy and changed-shape diagnostic | Flags and `compile_threads=1` scope restored. Separate isolated `fullgraph=False`, recompile limit 1: 4096 to 2048 raised `FailOnRecompileLimitHit`, with no additional graph/call or returned result. |
| Artifact audit | All 62 cache files (63,657,243 bytes), six direct-kernel artifacts and 287 hashed installed RECORD entries rechecked. Cache includes five PTX/cubin pairs and autotune variants; a logical-kernel count is not a binary count. |

These are diagnostic phase costs, including setup/imports and warm calls,
not model speed measurements. Captured result hashes also match independently
constructed CPU float32 expectations; tensor result bytes were not retained
and the audit reran no GPU work. Python outgoing DNS/connect/sendto remained
blocked with zero attempts. The published wheel digest remains an artifact
reference; the installed files and imported native compiler were separately
identified by their verified RECORD and hashes.

The session required 16 GiB available RAM and commit headroom. Two earlier
attempts stopped before permit with the original 2,000 MiB idle ceiling
configured. The first combined refusal lacked its original admission sample
and specific cause (its later 2,143 MiB reading is not substituted for it).
The second retained 2,024 MiB above that ceiling. Root inspected
the quiet desktop around 2,020 MiB after test-worker CUDA contexts ended,
with ordinary DWM/browser/Codex surfaces and no AuraDream orphan browsers.
It selected an explicit **2,500 MiB idle allowance for this tiny no-model
session**. Both refused attempts remain evidence. The live limits stayed
15,500 MiB whole-card, adapter/process shared rises 1,024/512 MiB and
4 GiB RAM/commit floors.

All 201 finite guard samples independently re-evaluate to `ok`, at mean
0.250482 s and longest gap 0.283531 s. Whole-card peak was **2,369 MiB** over
a 2,010 MiB baseline; shared rises were 83.273 MiB adapter and 82 MiB process.
Sampled process-tree peaks were **0.951 GiB working set / 1.686 GiB private**;
minimum available RAM/commit headroom **29.996 / 24.894 GiB**. The allocator's
observed peak was 64.125 MiB allocated / 66 MiB reserved. Final allocator
readings were zero, the post-exit card was 2,010 MiB and the owned Windows
power request released.

This meets the tiny toolchain prerequisite only. Regional model execution,
FP8/offload, application compiler-cache startup binding and new-process
retained-cache reuse, image quality, model performance and public admission
remain unqualified. `PERF#1` still owns the complete guarded model table and
`PERF#7` still waits on that evidence. Raw local artifacts remain under
`work/perf1-tiny-toolchain-20261117-idle2500/`; no model weights or real
gallery were opened by this probe.

## Private regional model and retained cache (2026-11-18)

Three guarded one-load Windows/RTX 5080 processes completed in a cached,
offline `triton-windows==3.7.1.post27` overlay, torch 2.13.0+cu130,
diffusers 0.42.1 and torchao 0.18.0. The recorded Python facts are 3.13;
CUDA runtime is 13.0 and cuDNN reports 92000. Worker-local CC and CUDA_PATH
selected verified bundled TinyCC/NVIDIA files; 287 hashed installed RECORD
entries and actual imported tool paths were checked. The published wheel
digest is a reference, not a newly rehashed archive. No default environment,
lockfile or persistent PATH change was made.

The private harness enters actual `backend.main` as `__main__`, supplying
the private startup cache factory before compiler consumers. It intercepts
Server.run with a finite local experiment and opens no HTTP listener.
`main.ensure_loaded` retains the real load lock/gate; one instance load
wrapper prepares the private recipe. Actual images use `backend.generate`,
production applied/generator/no_grad/schedule/callback/cancellation/cleanup.
A narrow instance execution guard validates the exact loaded private recipe
and frozen ordinary request; global/public admission stays closed.

All calls use the fixed `tools/perf_cases.py` Krea dev fp8/model recipe:
one image, 28 steps, CFG 3.5, automatic Mu, no negative, LoRA, reference or
pass. Full arms cover three author prompts, two seeds and 1024-square plus
1360x768, with same-case repeats, shape return, step-3 cancellation and
recovery. There are 40 completed images in total, 42 generation calls and
two step-3 cancellations across three loads.

| Session | Load | First image | Warm image observations | Generated model evidence |
|---|---:|---:|---|---|
| Empty-cache Regional probe | 63.35 s | 71.84 s | 30.86 / 30.34 / 30.16 s, identical RGB | 55 kernels, 3 graphs / 272 captured calls; 3 cache misses; 520 hashed cache files, including 55 PTX and 55 ELF cubins targeting sm_120a |
| Eager full table, separate context | 55.47 s | 57.59 s | 40.55–41.21 s | Zero generated Inductor kernels; first image exactly matches historical Native RGB `d62ee9fc…` |
| Fresh-process Regional, retained probe cache | 55.33 s | 50.91 s | 29.82–30.80 s | Actual fxgraph cache hits = 3, first RGB exactly `e54b9ba5…` from the cold probe; second shape adds 3 misses, reaching 6 graphs / 110 kernels |

Each Regional process logged one initial hidden_states stride specialization/
recompile (12582912 to 14155776). The retained process added three graph
specializations when the second aspect was introduced. Warm counters stayed
stable; the process did not have zero recompilation overall. The cold shape's
32 external graph calls are not eager fallback (64 across the final two-shape
retained graph set). New-shape first image took 37.40 s; the return to the first shape
was exact in 29.94 s without added graphs. Scoped compiler policy restored.

Across the same 16 completed warm images per arm, excluding each arm's
first image and its first second-aspect image, wall-time medians are
40.637 s Eager versus 30.280 s Regional (25.49% less time). Median wall
intervals between production callbacks are 1.3028 versus 0.9287 s; these
are callback wall intervals, not CUDA-event kernel timings. This is one
bounded ordered comparison on this stack, not a generalized speed claim.

All twelve fixed Eager/Regional image pairs differ numerically. Their mean
absolute differences range from 0.723 to 7.290 / 255. The first pair keeps
the same subject/composition with visible detail/shading differences.
Retain all pairs for Matt's quality judgement; numerical differences and an
agent inspection do not establish acceptance. Full pair metrics are in
`.artifacts/gpu-20261118/perf1/eager-regional-pair-metrics.json`.

| Session | Guard samples | Whole-card peak | Tree RSS/private peak | Minimum free RAM/commit | Adapter/process shared rise |
|---|---:|---:|---|---|---|
| Cold Regional probe | 938 | 13,829 MiB | 26.47 / 44.49 GiB | 22.66 / 10.24 GiB | 95.86 / 82 MiB |
| Eager full table | 3,283 | 14,209 MiB | 28.16 / 44.15 GiB | 20.99 / 10.62 GiB | 83.52 / 82 MiB |
| Retained Regional full table | 2,573 | 13,703 MiB | 28.03 / 45.85 GiB | 21.12 / 8.94 GiB | 107.14 / 82 MiB |

All 6,794 finite guard rows independently re-evaluate to ok. Mean sample
periods are approximately 0.25028 s; the longest gap is 0.26227 s. The live
15,500 MiB card, 1,024/512 MiB shared rises and 4/4 GiB RAM/commit floors
stayed unchanged. Every process ended with the card at 973 MiB and its
owned power request released. After the owned stdlib loop's local wakeup
socket was initialized, the guarded outgoing-attempt count was zero in
each completed session.

Eager/Regional step-3 calls elapsed 7.71 / 6.30 s in total; their last
callback-to-return observations were 1.62 / 1.81 s. Both following images
recovered the exact initial RGB. In the v2 Regional run, all four
components' registered parameters/buffers were CPU after cancellation and
the allocator read 32 MiB. Native processor/dispatcher/SDPA state matched
the initial state after every call.

The observer boundary differs by harness version. The cold probe and Eager table use
v1: they record allocator unload readings and post-process card state,
not explicit root reclamation. The v2 retained table drops the tester guard
closure before normal unload and GC: backend readiness/owners/siblings/
parameter sets clear, diagnostic readers retire, Native/SDPA state restores,
pipeline and transformer weakrefs collect, and allocator reads 32/32 MiB.
There was no manual offload shim or global Dynamo reset to force those results.

`regional-probe-a1` is retained separately. Before any weights or forward, its
socket guard blocked the Windows asyncio Proactor's stdlib socketpair while
creating loops for ensure_loaded and shutdown. The corrected harness
initializes one owned stdlib loop before blocking outgoing calls and reuses
it, without granting app/third-party code a loopback whitelist. This was a
harness bootstrap stop, not a failed model compilation or a guard trip.

The [completed-matrix receipt](../../measurements/perf1-completed-matrix-2026-11-18.json)
binds source, guards, cached artifacts, images and the retained stopped attempt.

Remaining gates:

- The [early-request follow-up](#cold-first-call-cancellation-follow-up-2026-11-18)
  observed latency and safe cleanup but failed its historical recovery RGB gate.
  The separate [v7 control](#retained-artifact-uncancelled-control-v7-2026-11-18)
  reproduced that recovery RGB twice without cancellation in a fresh process
  with the exact retained artifacts. This covers the bounded artifact-local
  comparison, not a precise rebuild cause or general cross-build determinism.
  Source/reproduction policy must keep those limits honest before release.
  The earlier v4 stayed unrun under its 53.9 GiB admission; no compiler-overlap
  interval was instrumented by the later attempts.
- General future overlay planning requires 55.9 GiB free commit: measured
  45.852 + 4 GiB hard live floor + 6 GiB preferred reserve, rounded up.
  Historical admission values remain as actually run. A later narrowly capped
  experiment must retain its own actual admission, cap and live-floor evidence;
  it cannot establish a general lower budget or release policy.
- Matt's image-pair quality judgment and a public/default-installation release
  remain separate. Full checkpoint byte hashes/an explicit Hub snapshot revision
  were not captured by this harness; it used existing offline cached weights.
  No other checkpoint, quantizer, batch, pass, GPU or platform is qualified.

## Cold first-call cancellation follow-up (2026-11-18)

The separately reviewed v5 OS-capped protocol passed native waiting admission but
stopped at the immutable permit parser before framework imports, model loading or
forward work. Its producer sent an extra version field; that bootstrap failure
is retained unchanged. New frozen v6 changed only the protocol label and permit to the shared
consumer's exact `{"begin": true}` schema; the actual producer/consumer cold
integration and negative schema cases passed before the new attempt.

The v6 attempt made one load and two generation calls: an early cancellation and
one completed recovery image. It then **failed the frozen historical RGB gate**
and stopped. One PNG was saved; the planned third repeat was not run. This is a
failed recovery qualification, not a new completed matrix or accepted replacement
hash. The metadata's `exact_repeat: true` is first-seen bookkeeping with a null
prior hash; it supplies no within-v6 repeat evidence.

The independent request occurred 3.00036 s after the planned call start and
preceded the first callback. Request-to-first-observing-poll was **40.049995 s**;
request-to-backend-return was **42.853372 s**. Only the first callback was reached
before cancellation. The request, poll, callback and return timestamps establish
that latency; no compiler interval was instrumented, so request/compilation
overlap was not measured.

The recovery RGB SHA-256 is `1d66cce4…6118`, versus the frozen historical
`e54b9ba5…f7cf`. CPU decoding confirms the saved PNG's hash. The applied request,
effective private recipe, prompt/shape/seed, 14 common runtime/helper source hashes,
distribution facts and recorded compiler inventory match earlier evidence.
Complete weight-byte hashes and an explicit Hub snapshot revision were not
captured by either harness. The mismatch's cause is **not isolated**.

The OS job's 47.5 GiB private-commit cap and kill-on-close flags were read back.
Three exact CURRENT/all-member waiting observations yielded conservative capacity
**52.582043 GiB**, over the independently frozen 52 GiB target, with fresh free
RAM at least 45 GiB. Peaks and RSS supplied no admission credit. All **605** live
guard rows re-evaluate to ok; the final job peak was **43.994347 GiB**, with no
observed cap attempt, and exact-job RSS peaked at **26.417858 GiB** under 32 GiB.
The whole-card peak was **13,911 MiB**. The unchanged 15,500 MiB whole-card,
1,024/512 MiB shared rises and 4 GiB RAM/commit floors held. Global free RAM/commit
minima were 22.439613/8.569191 GiB. This distinct capped experiment does not change
the general 55.9 GiB or historical prepared v4 53.9 GiB planning policies.

After cancellation, registered component parameters/buffers were CPU and the
allocator read about 32 MiB. Failure cleanup reports cleared backend owners,
siblings, parameter sets and diagnostic readers, collected pipeline/transformer
weakrefs and unchanged Native/SDPA state. The power request released and the saved
post-exit card reading was 1,182 MiB. There was no manual offload shim or Dynamo
reset. **No v6 `policy-restoration.json` was written**: the frozen source has scoped
unwind paths, but after-failure Dynamo flags were not directly observed. This
differs from the observed Native/SDPA and ownership cleanup. Socket-attempt
counts apply after the owned stdlib wakeup socket was initialized before the guard.

CPU artifact comparison supplies a confounder, not a cause: **4 of 23** selected
kernel/config-family groups, covering **5 of 24** selected occurrences, have
changed configurations and ELF `.text` hashes. One layer-normalization selection
changed from R0_BLOCK 4096/16 warps to 1024/8 warps. Duplicate same-operation/
same-shape entries were compared as multisets. The three `output_code.py` wrappers
match after path normalization, and readable FX/pre/post-fusion IR match bytes;
this does not mean all generated files match (two runnable FX files still differ
after normalization). Matmul TF32/float32 and cuDNN precision/determinism flags
were not explicitly captured. Machine-text changes and matching IR alone do not
establish arithmetic equivalence or explain the image difference. There is no
completed uncancelled image from the new v6 context at this handoff.

At the close of this v6 attempt, the separate two-call uncancelled retained-cache
control had not run. Its later [v7 result](#retained-artifact-uncancelled-control-v7-2026-11-18)
is recorded below. That later result preserves this strict failed gate and the
unrun third v6 repeat; it does not retrospectively turn v6 into a pass.

The [addendum receipt](../../measurements/perf1-bootstrap-and-cancel-addendum-2026-11-18.json)
binds both attempts, the independent CPU audit and artifact comparison. It
preserves the earlier completed-matrix receipt unchanged.

## Retained-artifact uncancelled control, v7 (2026-11-18)

The separately approved v7 control completed one fresh-process load and exactly
two normal uncancelled renders of the fixed scene/A1024-square/seed4471 Krea dev
fp8/model recipe. Production `backend.generate` received `should_cancel=None`.
Both decoded RGB hashes are `1d66cce4…6118`: they match the v6 recovery and each
other, and differ from the earlier `e54b9ba5…f7cf` build. The applied request,
effective private execution, 17 common runtime/helper hashes and recorded runtime/
compiler facts match v6. No other cell, shape, checkpoint or mode was added.

The actual retained v6 context was fixed in the CLI. All **520 files**, **24 selected
best-config records**, **55 total cubins** and **24 selected cubins** match the frozen
baseline byte-for-byte before load, after each render and after both calls. An
independent CPU rehash after the process ended confirms the same exact state.
Runtime counters show **three actual FX graph-cache hits**, zero misses, zero new
kernel saves, zero static-autotuner saves and three Dynamo graphs. Counters remain
unchanged on the second render. Other observed activity was:
`async_compile_cache_miss=76`, `async_compile_cache_hit=38`,
`triton_bundler_load_static_autotuner=38`, and both
`benchmarking.InductorBenchmarker.benchmark=4` and `benchmark_gpu=4`.
Their exact causes were not traced. Do not say all compile caches hit or that
there was zero runtime compilation, benchmarking or autotuning activity.
Full cubin byte identity includes their serialized ELF `.text` bytes; this and
the actual FX-use counters supply artifact-local evidence, not a promise about
future recompilation, cross-build arithmetic or other inputs.

The independent three-snapshot CURRENT accounting replays to conservative capacity
**52.535225 GiB**, against the 52 GiB target, with no peak/RSS credit and fresh
free physical RAM at least 45 GiB. The OS job private cap remains 47.5 GiB and the
sampled tree-RSS cap 32 GiB. All **606** raw live guard rows re-evaluate to ok;
job peak is **43.974918 GiB** and no cap attempt is recorded. Whole-card
peak is **13911 MiB**; free RAM/commit minima are
**21.851025/9.017208 GiB**. Native Job limit/current/peak and
terminal/before-close veto receipts are retained. The unchanged 15,500 MiB card,
1,024/512 MiB shared-rise and 4 GiB RAM/commit floors held. Load took
61.74 s; the two control calls took 51.25/30.57 s. These are control observations,
not additional benchmark arms.

Unlike the failed v6 path, v7 directly observed final Dynamo-policy flags, which
matched their initial values. Native/SDPA state, cleared backend owners/siblings/
parameter sets, retired readers and collected pipeline/transformer weakrefs are
also observed. The power request released and post-exit card was 1,182 MiB.
No repair/reset, manual offload shim or extra render was used. No serialized
retained artifact changed; the observed runtime activity above remains distinct.
Socket-attempt counts retain the earlier scope: after the owned stdlib wakeup
socket was created before the outgoing guard.

The v6 strict historical equality failure remains a **failure**: one early cancel,
one saved recovery PNG and no third repeat. Its request preceded callback 1;
request-to-poll/return were 40.05/42.85 s, without a measured compiler-overlap
interval. Its missing after-failure Dynamo-flag receipt remains missing; v7's
observed flags do not retroactively fill it.

The new controlled result establishes that **`1d66…` reproduces without cancellation
in a fresh process with the same retained artifacts**. The old `e54…` gate failure
alone therefore did not isolate persistent in-process cancellation damage. Do not
say the mismatch was caused by cancellation, the OS cap, autotuning or any one
compiler setting. The earlier CPU artifact comparison still records 4 of 23
config-family groups (5 of 24 selected occurrences) with differing configurations
and ELF `.text`; wrapper path-normalization/readable-FX/IR observations do not
prove full arithmetic equivalence. Earlier precision flags and full weight-byte/
Hub-revision identity were not captured. General cross-build determinism remains
unqualified, and this control does not establish a broader absence of cancellation
effects.

The owner's **bounded card-stage table is now measured**, including early request
latency and this artifact-local recovery comparison. Stop listing an unrun early
GPU trial as the next action. The remaining work is Matt's image-pair judgement
and explicit release/source/artifact-rebuild policy. Public nonempty execution,
default compiler installation and any capability broadening remain closed.

The [v7 receipt](../../measurements/perf1-v7-retained-artifact-control-receipt-2026-11-18.json)
binds the independent 606-row/admission audit, artifact rehash and final cleanup.
The completed matrix and failed v5/v6 addendum remain separate, unchanged receipts.

## Initial slice and refusal matrix

Propose an explicit, experimental loader choice: **Eager** (the unchanged
default) or **Regional v1**. Start with the exact catalogue id
`black-forest-labs/FLUX.1-Krea-dev`, ordinary torchao fp8, CUDA and model
offload. Qualify text-to-image at one image per call before adding another
checkpoint, quantizer, batch size or pass. The cold Windows fp8 load still
needs `GEN#22`'s separately approved RAM check before a compiled card run.

| Selection or operation | Regional v1 first implementation |
|---|---|
| Exact Krea dev id, fp8, model offload, CUDA, text-to-image, Batch 1 | Candidate; available only after dependency preflight |
| Eager | Existing behavior and capabilities |
| Sequential offload, no offload or CPU | Refuse before unload or download |
| Nunchaku, BF16, INT8, another checkpoint or an unknown local model | Refuse explicitly; do not infer support from a class name |
| LoRA, including weight zero | Refuse this combination before submission; keep the requested adapter intact |
| Refine, inpaint, outpaint, Then refine or Mass refine | Refuse while Regional v1 is selected; offer selecting Eager |
| Re-render, Swap tags, More seeds, comparisons, grids | Permit only cells meeting the same matrix; preserve their recipe |
| Missing/incompatible Triton or unsupported runtime | Refuse the selection with the exact missing requirement; keep working weights |

These restrictions bound the first implementation; they do not change
Eager's current LoRA or edit support. Cold capability descriptions, direct
API requests and the CLI must agree. Do not normalize an explicitly
requested unsupported recipe or pass into another operation.

## Source inspection and dependencies

Read from this Windows environment on 2026-10-26: Python 3.13.15,
torch 2.13.0+cu130, diffusers 0.40.0, torchao 0.18.0, accelerate 1.14.0 and
peft 0.20.0. Distribution metadata reports neither `triton` nor
`triton-windows` installed. These checks read metadata and source files;
they establish no compiler or device compatibility.

- Installed `diffusers/models/modeling_utils.py`,
  `ModelMixin.compile_repeated_blocks`, discovers modules by the names in
  `_repeated_blocks` and calls each module's in-place `compile` with the
  supplied arguments. Empty declarations or no matching module raise.
  `models/transformers/transformer_flux.py` names both
  `FluxTransformerBlock` and `FluxSingleTransformerBlock`. The library
  therefore provides the intended regional boundary; no local block-class
  patch or full-pipeline compilation is needed.
- Installed `torch/__init__.py`, `compile`, documents guard-based
  recompilation and eventual eager fallback at the per-code-object limit.
  `torch/_dynamo/config.py` has `fail_on_recompile_limit_hit` and
  `suppress_errors`; first implementation must test a scoped failure policy
  rather than label an unnoticed eager fallback compiled.
- Diffusers documents regional compilation through
  [`compile_repeated_blocks`](https://huggingface.co/docs/diffusers/optimization/fp16#regional-compilation).
  Its [quantization/offload example](https://huggingface.co/docs/diffusers/optimization/speed-memory-optims#quantization-torchcompile-and-offloading)
  installs model-offload hooks before compiling the transformer. This is
  API guidance, not evidence for this app's torchao recipe or RTX 5080.

Current primary-source wheel check, without downloading: the
[Triton Windows maintainer's matrix](https://github.com/triton-lang/triton-windows#3-pytorch)
maps PyTorch 2.13 to Triton 3.7 and lists consumer Blackwell sm120 as
supported. [PyPI's 3.7.1.post27 files](https://pypi.org/project/triton-windows/3.7.1.post27/#files)
include `triton_windows-3.7.1.post27-cp313-cp313-win_amd64.whl`, released
2026-06-21, SHA-256
`e8ed215c02afc85a81f0097196f8bebdf6f68085f1bc0fe8771b9a74783f15ab`.
That is a candidate pin for an optional Windows compiler extra, not proof
that this torch/torchao/CUDA pairing compiles. Do not use the newest 3.8
wheel merely because it is newer.

Before implementation exposes the option, settle the optional dependency
and lockfile treatment; check the candidate wheel's actual toolchain needs
and license notices. Before the card pass, install it only with the
appropriate authorization and run a tiny compiler smoke in that same
environment. Windows and WSL are separate qualifications. For WSL, record
the environment's actual torch/Triton versions and C compiler, keep the
compiler cache on ext4, and account for `wsl/env.sh`'s
`TORCH_DISABLE_NATIVE_JIT=1`. That eager-kernel workaround does not establish
that Inductor works without a C compiler. No WSL inspection was run here.

### CPU dependency preparation

`DEV#8` · OPEN, added after the 2026-10-28 TODO audit at Matt's request.
This is the remaining dependency-preparation slice before `PERF#1`'s
toolchain/card qualification. It can start without a model or GPU run.

Deliver a reviewed optional-dependency and lockfile proposal for the initial
Windows recipe, with a separate WSL account. Recheck the recorded candidate
pin against the maintainer's primary sources and inspect the wheel's declared
dependencies, bundled toolchain and license notices. Record the artifact hash,
Python/torch/CUDA/platform constraints, compiler prerequisites and any unresolved
questions. The pin above is the earlier candidate, not a new compatibility claim.

Choose and document an explicit opt-in install command and how it interacts with
ordinary `uv sync`, the CUDA index and the existing exact runtime preflight.
Keep the compiler out of default installation. Update dependency/lock/notice
files only where the verified metadata supports the choice; leave an unsupported
pair refused rather than relaxing admission to match an available wheel.

Completion is a reproducible dependency proposal, justified pin/notices and
cold checks that ordinary Eager operation requires no compiler. Validate any
packaging edits with resolution/metadata inspection in isolation and the
existing cold execution tests. Do not install a compiler into the workstation,
alter WSL, load weights, compile CUDA code or open public execution as part of
this slice. Actual installation and the qualification protocol below remain
`PERF#1`; Windows and WSL results are separate.

### Dependency proposal and remaining artifact check (2026-10-28)

Primary metadata still supports **`triton-windows==3.7.1.post27`** as the
Windows candidate. [PyPI's versioned metadata](https://pypi.org/pypi/triton-windows/3.7.1.post27/json)
declares the CPython 3.13 x64 wheel
`triton_windows-3.7.1.post27-cp313-cp313-win_amd64.whl`, 49,684,257 bytes,
SHA-256 `e8ed215c02afc85a81f0097196f8bebdf6f68085f1bc0fe8771b9a74783f15ab`,
and Python `>=3.10,<3.15`. Its only runtime dependency is
`importlib-metadata; python_version < '3.10'`, inactive for this project's
Python 3.13. No build/test/tutorial extra is needed. The published digest is
not a locally checked artifact. The [maintainer's matrix](https://github.com/triton-lang/triton-windows#3-pytorch)
maps torch 2.13 to Triton 3.7 and lists consumer Blackwell sm120; that does
not qualify this application's torchao/CUDA recipe.

The [tagged toolchain manifest](https://github.com/triton-lang/triton-windows/blob/v3.7.1-windows.post27/cmake/nvidia-toolchain-version.json)
names ordinary ptxas 12.8.93 and a separate Blackwell ptxas 13.1.80, plus
cuobjdump/nvdisasm/cudacrt/cudart 13.1.80 and cupti 12.8.90. The tagged
[NVIDIA compiler](https://github.com/triton-lang/triton-windows/blob/v3.7.1-windows.post27/third_party/nvidia/backend/compiler.py)
selects ordinary ptxas; the special selector is commented. These are source
facts, not a wheel inventory. [Tagged setup.py](https://github.com/triton-lang/triton-windows/blob/v3.7.1-windows.post27/setup.py)
downloads TinyCC `v0.9.28rc-05bb793`. Triton's [MIT license](https://github.com/triton-lang/triton-windows/blob/v3.7.1-windows.post27/LICENSE),
TinyCC's [LGPL 2.1 notice](https://github.com/woct0rdho/tinycc/blob/05bb793/COPYING)
and [NVIDIA's CUDA terms](https://docs.nvidia.com/cuda/eula/index.html) are
distinct; do not label a bundled binary toolchain MIT-only. Actual included
notices, toolchain paths and RECORD entries still need inspection. The
maintainer also requires CPython headers/libraries, the VC++ runtime and a
working driver; `CUDA_PATH`/`CC` can override bundled tools. CPU-targeted
compilation has separate C++ compiler needs.

The optional source packaging, **prepared and checked offline on 2026-10-28**, is:

```toml
[project.optional-dependencies]
regional-compiler = [
  "triton-windows==3.7.1.post27; sys_platform == 'win32' and platform_machine == 'AMD64'",
]
```

Keep the compiler outside default dependencies/groups, resolved from PyPI;
retain the explicit CUDA index only for torch/torchvision. After artifact
inspection and separate toolchain-install authorization, the explicit command
is `uv sync --locked --extra regional-compiler`. Ordinary `uv sync --locked`
omits the extra and exact sync can remove it. `uv run` is inexact by default
and may retain an installed extra; request it explicitly with
`uv run --locked --extra regional-compiler ...` when intended. These are
[uv's optional dependency](https://docs.astral.sh/uv/concepts/projects/dependencies/#optional-dependencies)
and [sync semantics](https://docs.astral.sh/uv/concepts/projects/sync/#syncing-optional-dependencies),
not installation commands run during this task. The extra and matching lock
metadata now exist, but the compiler remains uninstalled and unqualified.

The candidate lock was constructed from the verified published metadata,
not newly resolved from an index. In an isolated project copy with scratch
`UV_CACHE_DIR`/`UV_PROJECT_ENVIRONMENT`, uv 0.12.7 accepted
`uv lock --offline --check` (112 package records). Locked offline sync
dry-runs planned 73 Windows packages by default and 74 with
`--extra regional-compiler`; the sole addition is the exact compiler pin.
An extra-enabled Linux-target dry-run (`--python-platform
x86_64-manylinux_2_28`) planned official `triton==3.7.1` and no
triton-windows. This was plan emulation on Windows, not a WSL operation.
Marker checks also exclude Windows ARM64. No environment was created and
no archive was downloaded, installed, imported or executed.

Deep TOML comparison preserves all 110 existing non-root package records,
default root dependencies, runtime versions, CUDA sources and current wheel
hashes. Only the root optional edge/metadata and one compiler record were
added. The three torch wheel entries and Windows torchvision entry still
lack the historical hand-added hashes described in the design notes; do not
invent or restore them without artifact verification. Actual artifact and
fresh online resolver acceptance remain distinct from these successful
offline freshness/install-plan checks. Do not sync the workstation as part
of dependency preparation.

**Separate Linux/WSL account.** `uv.lock` already has official Linux
`triton==3.7.1` through torch. Its CPython 3.13 x86_64 manylinux 2.27/2.28
wheel is 197,729,241 bytes, SHA-256
`58c0e131da05134a2a4788ccbcc0c1105cf0f54c8e98f19e34cd465396dc15eb`,
matching [the published metadata](https://pypi.org/pypi/triton/3.7.1/json).
Do not add triton-windows on Linux: both provide the `triton` namespace.
No WSL command or installation was attempted. Its actual compiler/headers,
driver and ext4 cache ownership remain separately unverified; keep
`wsl/env.sh`'s `TORCH_DISABLE_NATIVE_JIT=1` workaround and do not infer that
it removes Inductor's C compiler requirement. The Nunchaku default is also
outside the first fp8/model-offload regional candidate.

**Artifact and resolution check (2026-10-29), closing `DEV#8`.** The exact
[published Windows wheel](https://files.pythonhosted.org/packages/ec/28/f0b2801c2cfd79be5878bf429e82b5da00fb78f046a9c21ba946681cc467/triton_windows-3.7.1.post27-cp313-cp313-win_amd64.whl)
was downloaded into its own empty scratch directory and read as untrusted
data with `python -I` and `zipfile`. Nothing was installed, imported,
extracted or executed. Its 49,684,257 bytes hash to SHA-256
`e8ed215c02afc85a81f0097196f8bebdf6f68085f1bc0fe8771b9a74783f15ab`, matching
PyPI and `uv.lock`.

- **Metadata.** `METADATA` declares `Requires-Python >=3.10,<3.15`, MIT, and
  one runtime dependency inactive on 3.13. Its `build`/`tests`/`tutorials`
  extras are not needed. `WHEEL` is `cp313-cp313-win_amd64`, not purelib.
  All 286 `RECORD` rows are hashed except `RECORD` itself.
- **Bundled toolchain.** `triton/_C/libtriton.pyd` (111 MB). One NVIDIA
  `ptxas.exe`, whose embedded string is "Cuda compilation tools, release
  12.8, V12.8.93", plus `include/cuda.h`, `lib/libdevice.10.bc` and
  `lib/x64/cuda.lib`. The manifest's separate Blackwell ptxas 13.1.80,
  cuobjdump, nvdisasm, cudart and cupti are **not** in the wheel. TinyCC
  (`tcc.exe`, `libtcc.dll`) and its 113 header/lib files are also bundled.
- **Notices.** The only notice file is Triton's MIT
  `dist-info/licenses/LICENSE`. The NVIDIA components (CUDA EULA) and TinyCC
  (LGPL 2.1) ship without their own notices, so the wheel must not be
  described as MIT-only. AuraDream does not redistribute this wheel: the
  opt-in extra installs it from PyPI onto the user's machine. The repository
  NOTICE/LICENSES therefore stay unchanged, and this paragraph records the
  third-party terms the user accepts by opting in.

**Fresh online resolution.** In an isolated copy of `pyproject.toml` and
`uv.lock`, with a scratch uv cache and no environment, `uv lock --refresh`
re-resolved all 112 packages online. It reproduced the lock exactly except
one cosmetic line: the hand-built compiler record's `upload-time` was written
with microseconds (`…24.901003Z`), where uv writes `…24.901Z`. The repository
lock now carries uv's own form, and `uv lock --refresh --check` passes
online. The hand-added torch/torchvision hashes are untouched. A locked
`--extra regional-compiler` dry run plans 74 packages, adding only
`triton-windows==3.7.1.post27`.

**Cold Eager.** With triton-windows not installed, the 18 execution,
compiler-cache, regional and diagnostics test files pass (850 tests). This
covers cold behaviour only. Installing the compiler, the toolchain, the
cache, the card and release admission remain `PERF#1`. WSL remains its own
separate, unverified account.

## Loader, first call and teardown

Keep a small compilation helper separate from the model-specific loaders.
Its cold validator reads the explicit selection and installed dependency
metadata without a pipeline load, model download or trial CUDA operation.
It is called by browser-switch validation and the CLI before weights move.
Recheck the loaded transformer type and repeated-block declarations after
the normal `from_pretrained`; fail through the normal load-failure path if
the component contradicts the advertised capability.

Keep loading exclusively in `main.ensure_loaded()` after
`jobs.wait_for_gate`, under the existing asyncio and backend locks.
`loading.checkpoint_files_released` still encloses the quantizing load and
`loading.place_pipeline` still selects the device. After that placement,
before publishing `_pipe`, configure the repeated blocks in place with an
explicit recipe, initially `backend="inductor"`, `fullgraph=True`,
`dynamic=False`, default optimization mode. Leave text encoders, VAE,
scheduler, prompt expansion and all surrounding Python eager. Preserve
`torch.no_grad()` and the current scheduler/sigma behavior.

The helper registers compilation at load; actual kernel compilation is
lazy on the first image call. Report this distinction in Models and job
progress. A successful Load is not a warm image. The single job worker and
its gate own the first call; do not run a synthetic warm-up generation at
startup or compile beside a critic/Expand. An immediate setup failure
goes through `main._load_failure`; a lazy compiler failure fails the cell
through the existing job transition, saves no image and explains how to
select Eager. Do not silently retry or save it as another recipe.

Cancel/Skip stay cooperative: check before entering the pipeline and at
every existing `callback_on_step_end`. The compiler may delay the first
callback; document that latency, and check cancellation again before
saving. Do not promise instant compiler interruption or kill the shared
server process. Pause remains a cell-boundary operation.

Changing compilation mode is a real loader change. Reserve idle state,
save the validated preference, unload and increment selection revision
using the existing switch lifecycle. Both `unload` and `try_unload` drop
the compiled pipeline, sibling references, adapter state and per-load
compile diagnostics. Re-selecting Eager constructs clean modules; do not
try to unwrap a partially compiled pipeline in place.

## Shapes, cache and LoRA lifecycle

Use static compilation in the first recipe so behavior is explicit. A new
resolution can compile again; Batch >1 is initially refused. Instrument
the qualification harness with compiler guard/recompile diagnostics and
compare an unchanged image, a second resolution and a return to the first.
Do not increase Dynamo's global cache limit to hide churn. Use a scoped
`fail_on_recompile_limit_hit=True` with error suppression off while the
worker runs compiled code, restoring prior values afterward; test this
against the installed version before relying on it. If that cannot safely
prevent a compiled record from falling back to eager, keep the feature
unavailable until an observed, honest effective-mode policy is implemented.

Keep runtime/compiler diagnostics separate from reproduction data. Proposed
disk-cache root: `auradream.compile-cache` beside the database,
with a platform/runtime/recipe namespace and an explicit environment
override. Set compiler cache configuration before compiler imports and
never redirect it while the worker is live. Cache write failure refuses
Regional v1 with a repairable reason; do not change the gallery or remove
another cache. Retain generated cache across ordinary unload/restart, with
no cache export in gallery bundles or automatic deletion in this slice.
PyTorch documents version/GPU compatibility checks for its
[compiler caches](https://docs.pytorch.org/tutorials/recipes/torch_compile_caching_tutorial.html);
cache reuse and restart latency still require measurement here.

Current `_apply_lora` injects lazily in `generate`, reweights with
`set_adapters`, and unloads on an adapter change or removal. That changes
the module structure after compilation. Diffusers'
[compiled hotswap guidance](https://huggingface.co/docs/diffusers/tutorials/using_peft_for_inference#compiled-models)
requires enabling hotswap before the first adapter, then loading that
adapter before compiling; rank and target-layer coverage matter, and
text-encoder LoRAs are unsupported by that hotswap route. This is why the
first slice refuses LoRAs instead of guessing a maximum rank or promising
recompile-free changes. A later LoRA slice must design one persistent
adapter slot, metadata-only rank/target preflight, weight zero/removal,
failed-injection cleanup and sibling ownership, then measure them.

`refine.build` constructs siblings over the same component objects and
keeps their existing offload hooks. Compiled blocks would therefore be
shared too; building a sibling is not a separate eager escape. A later
pass slice must qualify each sibling's shapes and shared hook cleanup,
including base/refine alternation, before removing the initial refusals.

## Selection and reproduction carry

Use one nullable recipe id, proposed `compilation="regional-v1"`; absent
means Eager and preserves all existing ids. An immutable runtime selection
owns it alongside checkpoint/quantization/offload. Add it to `Settings`,
environment/CLI configuration, `model_selection` equality and validation,
Models request/status/catalogue, saved startup preferences and their
explicit-override rules. Read old preference schema as Eager and write the
new schema atomically. Never mutate frozen startup settings or choose an
incompatible mode when a saved model changes.

Assume different arithmetic until the card proves otherwise: carry the
recipe through the request's single `applied()` normalization, image row,
PNG chunk, `CellKey`, `run_id`, duplicate/Resume/planned-key lookup and
retained job recovery. Add a nullable migration and unguarded row read;
keep legacy keys/hashes unchanged when the recipe is absent. Include
`grid.cell_from_record`, CLI save/`--from-image`, PNG settings, Reuse and
Undo, Re-render, Swap tags, More seeds, reindex and verified bundle
export/import. A recorded recipe incompatible with the current loader is
an explicit refusal or a clearly requested conversion, never silently lost.
Make any later dynamic-shape or optimization-mode change a new recipe.

Coordinate this carry with [attention](plan-attention-backends.md) and
[step caching](plan-step-caching.md): use one canonical optional execution
extension with named recipe fields, widened once. The empty extension
preserves legacy identities; independent features must not claim the same
positional key slot.

For that later carry, inserting the shared slot before shape preserves the
current penultimate shape position, but is not sufficient to preserve
hashed definitions. Explicitly omit absent execution from canonical run
serialization even when nonempty shape follows it. Pin legacy uniform,
mixed-size, noncenter and comparison hashes before widening; test them
all. Metadata/record validation must preserve a known specification while
normalizing older fields without granting runtime permission. Do not add
a blanket availability bypass to load a record or rebuild a stamped pass.

For a new composer submission, `applied()` stamps the selected effective
recipe after ordinary validation; a replay carries its recorded recipe
and is checked for equality. Request construction must distinguish these
intents so an old Eager image cannot acquire a compiled identity merely
because the current server changed. The same admission check belongs to
browser/API and CLI paths. The selection revision guard continues to
reject stale tabs before submission and validation races during switches.
Record compiler/runtime versions with qualification evidence; do not put
first-call latency, RAM, VRAM peaks or cache hits in the recipe or cell key.

## Implementation and acceptance stages

1. **CPU contracts and carry.** Implement cold matrix/preflight and the
   nullable recipe end to end. Fake-backed tests cover every refusal before
   unload/download, old preferences/rows/PNGs, new migration, unchanged
   Eager hashes, distinct compiled keys, Resume/queued deduplication,
   reruns/PNG/CLI/reindex/bundle round trips and stale switch revisions.
   Follow the existing CLI-vs-job cell equality checks.
2. **Backend and browser wiring.** Stub repeated blocks to prove exactly
   the intended compile arguments, order after quantization and placement,
   setup/lazy failure cleanup, cancellation and teardown. Exercise a small
   CPU module with a non-Inductor test backend only where needed to prove
   scoped recompilation/failure semantics; this proves no CUDA speed.
   A scratch-fake browser smoke checks Models save/load, held reasons,
   unsupported LoRA/pass selection, old/new record reuse and another tab's
   revision. Run focused tests, docs maps and ruff; retain the ordinary CPU
   gate. Missing optional compilers must not weaken Eager tests.
3. **Separately approved card qualification.** Complete `GEN#22` first,
   then run one shape at a time with no concurrent project/GPU workload.
   Use identical checkpoint/quantizer/steps/CFG/mu/prompt/seed and native
   SDPA; change only compilation. The prompts, seeds and the two 1 MP
   shapes are the [fixed comparison cases](plan-step-caching.md#fixed-comparison-cases)
   (`PERF#6`). Never pass the existing RAM/VRAM guard or
   accept shared-memory spill as a fit result. Populate the table below in
   `verified.md` with versions, toolchain, driver, cache state and date.
   Keep `PERF#1` OPEN for implementation, then CARD while these runs remain.

| Proposed run | Separate evidence required |
|---|---|
| Eager baseline, first and repeated 1 MP image | Load and image time; process working-set/private-commit peak; allocator allocated/reserved peak; whole-card/shared memory |
| Regional v1, empty task-owned compiler cache, same image | Setup time, first-image compile/wall time and guard/recompile log; RAM/commit and card peaks |
| Same regional image, at least three repeats | Per-image and per-step warm time; no unexpected recompiles; pixels repeat exactly across runs |
| Second 1 MP aspect, then return to first | New-shape first time, repeated time, cache reuse, recompiles and all peaks separately |
| New process, retained compiler cache | Load, first-image and warm times; cache validation/reuse rather than an assumed cache hit |
| Eager versus compiled at the same seed | Hash, mean/max channel difference and differing-pixel count; retain both PNGs and complete recipe metadata |
| Cancel during first call, subsequent job, unload/reload | Cooperative latency, no cancelled save, hooks/resources released and next result's recipe honest |

An observed warm speedup alone is insufficient if cold startup, compiler
RAM/commit or spill makes the workstation worse. Do not advertise a timing
or broaden the capability matrix before those results are recorded.

## Decisions left explicit

These are questions before exposing or promoting the opt-in, not a requirement
for another conversation approval before ordinary source implementation and
fake-based checks. Loader/selection/status lifecycle work may continue while
every nonempty-render admission boundary remains closed. Package/toolchain
installation and actual model/card execution remain separate actions.

The implementation proposal above keeps defaults Eager and excludes LoRAs
and sibling passes initially. Supporting another quantizer/family,
LoRA hotswap or any edit pass is a bounded follow-up with its own evidence,
not implied acceptance from the first checkpoint's result.

### Matt's questions

**Current status, 2026-11-20: `PERF#7` DECISION.** The first fixed card table,
cold/warm timings, retained-cache reuse and image differences are now
[measured](#private-regional-model-and-retained-cache-2026-11-18).
Matt can judge question 1 from that evidence; it is no longer blocked on a
missing table. His choice does not complete `PERF#1`'s separate image-acceptance,
source/release or compiler-artifact/rebuild-policy work. Models/runtime admission stays held
until the selected release work and its qualification are complete.

**Answered 2026-10-29 (Matt took the recommendations):** 1 waits on the
`PERF#1` card table; if the numbers pay off, Matt leans to (a), an opt-in
Models choice with Eager the default. 2: keep the cache beside the gallery
database, as built. 3: (c), clear it when torch, Triton or the driver
changes. 4: static shapes stay. At that date, question 1 remained blocked on
the card; the current decision is recorded above.

**Status, 2026-10-29: `PERF#7` DECISION** (TODO audit, approved by Matt).
These are Matt's choices. No agent answers them, and nothing below changes
a default. Questions 2 to 4 can be answered now. Question 1 waits for the
`PERF#1` card table above, run on the
[fixed comparison cases](plan-step-caching.md#fixed-comparison-cases).
Preference context: K2 "Compare model guidance, timings or examples" and
K8 "Configure automatic loading at startup" are rated Often. K4 "Change
quantization" and K5 "Change offload mode" are rated Never
(`docs/design/preferences.md:189-195`). A loader option Matt never touches
is worth its place only if it pays off on its own once chosen.

1. **Is the restricted experiment useful, and where is it offered?** The
   first recipe covers only FLUX.1 Krea dev, fp8, model offload, CUDA,
   Batch 1, with no LoRA and no refine/inpaint pass
   ([initial slice](#initial-slice-and-refusal-matrix)). It pays a compile
   on the first image of each process and shape
   ([loader and first call](#loader-first-call-and-teardown)). Once the
   card shows its cold and warm times, Matt chooses one of:
   (a) admit the Models choice that already lists Regional v1, held today
   ([unavailable performance configuration](#unavailable-performance-configuration)),
   opt-in, with Eager as the default;
   (b) admit it only through the launch/CLI flag and environment
   (`--compilation regional-v1`, `backend/launch.py:227`;
   `AURADREAM_COMPILATION`), keeping the Models row held or removing it;
   (c) not shipped: every admission boundary stays closed.
   An agent recommends only after the numbers exist. A warm gain that a
   slower cold start, compiler RAM/commit or spill cancels out does not
   count.
2. **Compiler-cache location.** The built default is
   `auradream.compile-cache` beside the gallery database, with a private
   override ([startup compiler-cache ownership](#startup-compiler-cache-ownership)).
   Keep that, or use another fixed place, such as a per-user cache folder
   shared by every gallery. Beside the database means each gallery
   compiles its own kernels again. A shared folder means one gallery's
   files outlive it.
3. **Compiler-cache size policy.** This slice never deletes cache files
   and never exports them in bundles
   ([shapes, cache and LoRA lifecycle](#shapes-cache-and-lora-lifecycle)).
   Choose one of: (a) unbounded, with its size shown in Models and a
   manual Clear; (b) a cap in GB, deleting oldest first when idle;
   (c) cleared whenever torch, Triton or the driver changes. Either way,
   gallery `clear` and Empty bin leave it alone.
4. **Dynamic shapes.** `regional-v1` is static (`dynamic=False`). A new
   resolution compiles again, and Batch > 1 is refused. Should a later
   recipe (a new id, never a change to `regional-v1`) try dynamic shapes,
   if the card's second-aspect row shows the recompile cost is high? Or do
   static shapes stay, as in the size presets Matt uses?
5. **Dependency pin: settled, no question left.** `DEV#8` closed on
   2026-10-29 with `triton-windows==3.7.1.post27` behind the
   `regional-compiler` extra, after the artifact was checked and the lock
   re-resolved online
   ([artifact check](#dependency-proposal-and-remaining-artifact-check-2026-10-28)).
   Installing that extra on the workstation means accepting the bundled
   NVIDIA (CUDA EULA) and TinyCC (LGPL 2.1) terms. It is `PERF#1`'s
   toolchain step and needs Matt's OK at that time. It is not a separate
   decision now.

The [attention](plan-attention-backends.md#bounded-implementation-and-acceptance)
and [step-caching](plan-step-caching.md#implementation-stages-and-finite-acceptance)
plans ask question 1 again for cuDNN and FBC, each from its own card
result. The cache questions 2 and 3 are compilation's alone.

Recording: Matt's answers go here under each question, dated. A Models
choice (1a) or a cache policy (3a/3b) then becomes an OPEN source row
whose first stage is fake/browser checkable. The first table is now available
for Matt's `PERF#7` decision about release and placement. The remaining
`PERF#1` qualification and release work follows its own checklist.
