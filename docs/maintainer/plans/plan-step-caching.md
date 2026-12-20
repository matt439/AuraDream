# Plan: opt-in First Block Cache on FLUX.1

## Private card results (2026-11-18)

**Current status:** all six fixed Off/On pairs, repeats in a second process,
Off restoration and cached cancellation with subsequent Off/On recovery are
measured on Windows/RTX 5080. The remaining next step is Matt's quality judgment
of the retained pairs; public caching remains unavailable and Off remains the
default. No combined cuDNN/cache or broader model qualification follows.

Matt can judge the six original Off/On pairs in the
[offline blind review](../blind-performance-review.md).

Source `f8f4cf2`, backend SHA256 `c3a85a23...c838274e`, exact FLUX.1 Krea dev,
fp8/model offload, CUDA 0, Batch 1, 1024-square, 28 steps and CFG 3.5, no Mu,
negative, adapter, reference or edit. Software is torch 2.13.0+cu130, torchao
0.18.0, diffusers 0.42.1, accelerate 1.15.0 and transformers 5.16.1; driver
616.92, cuDNN version integer 92000. The fixed three prompts/two seeds and
`fbc-005-v1` threshold 0.05 were unchanged.

Two independently loaded Eager/Native processes run actual `backend.generate`.
Off has no override. A private cached-request token validates only one exact
request, lets its exact execution-cleared copy pass the original production
normalization, restores the same recorded recipe, and leaves actual request
cache ownership/disposal and exceptional offload to the backend. No class,
schema or public guard changes; no HTTP/UI/public recipe qualification.

| Session | First pair Off / On | Other five Off median | Other five On median | Paired median duration reduction |
|---|---:|---:|---:|---:|
| Suite | 42.488 / 33.212 s | 40.802 s | 33.235 s | 18.546% |
| Fresh complete replay | 42.389 / 33.491 s | 40.788 s | 33.209 s | 18.651% |

The medians exclude the first pair, which includes first cache setup. These
are observed sequential matched wall times, without counterbalanced order.
A reuse count alone is not the speed result. Scalar projection observers have
a small cost in both arms and their cost remains in these timings.

Every call computes all 57 blocks on its first step. Each completed image
still has all 28 scheduler steps/callbacks. Cached fixed cases reuse 224-392 of
1,596 possible block passes; uncached calls reuse zero. All twelve recipe/case
outputs and every retained repeat are RGB-identical across processes. All six
Off outputs also exactly match the Native benchmark. Fresh owners close after
each On call; restored Off computes every block and returns its original pixels.
Cached cancellation after step 3 saves nothing, clears hooks/state and returns
all components to CPU with about 32 MiB allocated; subsequent Off/On repeats
match, and unload collects the root and reports not ready.

All six Off/On pairs differ: mean absolute channel difference 0.381-2.228
levels of 255, maximum 87-166 and 51.00-91.95% of pixels changed. Differences and
block decisions repeat exactly. These figures do not judge prompt coverage,
anatomy/interaction, fine detail or text; Matt's visual review remains required
before routine use is considered. No pair was repaired, threshold changed or
failed result rerun to obtain a preferred image.

The two sessions retain 28 PNGs, two loads and one cancellation without save.
All 4,491 raw guard verdicts independently re-evaluate to `ok`, maximum sample
gap 0.274262 s. Whole-card peak was 14,505 MiB over 1,182; maximum process private
40.197 GiB and working set 28.978 GiB, minimum free RAM/commit 19.933/12.367 GiB,
shared rises 82/82 MiB adapter/process. Fresh 40/50 GiB RAM/commit admission and
the unchanged 4 GiB live floors, card/shared limits all held. Owned processes
exited and the fresh card returned to 1,182 MiB at 0% utilization.

The [receipt](../../measurements/perf4-qualification-2026-11-18.json) binds source, PNGs, numeric
comparisons, actual block counts and independent audits. `PERF#4` now routes to
Matt's pair judgment; public availability/release stays separate. Other sizes,
schedules, checkpoints, batches, LoRAs, edits, platforms and combined execution
recipes remain unqualified.

## Source-stage history

**Status, 2026-10-27: CPU contracts, persisted carry, private loader/call ownership,
request-driven dispatch over one Eager load and cold candidate checks are built.**
The unavailable per-render selector, browser persistence, holds and Reset/Reuse/Undo
source are built; real nonempty cache admission and a separately
approved card comparison remain `PERF#4`. This is the
bounded next slice from [R4](../reviews/review-2026-10-25.md#r4-step-caching-for-the-long-undistilled-schedules).
No package installation, runtime model import, weights, tensor allocation
or GPU generation was used for the original 2026-10-27 stages. Public caching stays unavailable
and defaults are unchanged.

The selector stage keeps step cache as composer intent, never a loader preference.
Off is the default; choosing FBC retains the requested recipe while showing its
unavailable reason and holding Generate/grid/comparison before a POST. Ordinary
Eager Reuse explicitly chooses Off and Undo restores the previous intent; known
nonempty stored records retain their existing held Reuse boundary. Unsupported
placement/loader combinations are described by the server rather than inferred
as supported in the page. The shared
[configuration stage](plan-regional-compilation.md#unavailable-performance-configuration)
records source contracts and the partial browser evidence. No actual request can
enable cached rendering, and no quality/time/memory claim follows from selection.

The shared `ExecutionSpec`, nullable SQL/PNG carry and refusal paths are
implemented with `PERF#1`. A recorded `fbc-005-v1` remains unavailable to
render or Reuse. The inactive helper has synthetic ownership tests and an
isolated installed-FBC CPU probe; real model arithmetic, quality, speed and
memory remain unqualified.

## Request-driven private ownership contract

Each resolved cached request uses a fresh call owner over the ordinary Eager
pipeline; the loaded loader recipe remains unchanged. Explicit Off never borrows
a legacy load-owned cache, while omitted legacy private contexts retain their
existing fixture contract. A request context owns one cached forward. Loader
equality and unsupported request/call combinations refuse before preparation or
hooks; no request rewrites or fallback converts the user's recipe.

Success closes only that call's hooks/state and preserves the loaded weights.
Unsafe cleanup detaches the exact expected pipeline and drains only after outer
aliases, sigma and `no_grad` scopes unwind, outside backend locks. Foreign state
is preserved, stale callbacks cannot detach replacements, and a failed cleanup
requires an ordinary fresh load before Off can run again. Public nonempty
admission remains closed; this private source contract grants no qualification.

The dedicated request group passes **51 synthetic cases**; **78 existing
backend/ownership/documentation checks** also passed. Four initial recovery cases
exposed a fake forward whose replacement signature omitted the required generator
and callback; only that fixture was corrected, keeping the loader guard intact.
Independent review accepted the source and tests, pinned Pyright checked 128
backend/tool sources with zero diagnostics, and Ruff passed.

An initial `uv` attempt was denied opening its external cache `.git` file before
pytest started. That cache operation was stopped. The existing repository Python
interpreter ran the approved narrow CPU checks through normal sandbox review,
without accessing that cache. No browser, model, compiler or GPU workload ran;
quality, memory, speed and actual release remain unqualified.

## Inactive ownership helper built

`backends/fbc_cache.py` validates the exact eager FLUX root and joint/single
block classes, installer order, configuration counts and registered output
metadata before setup. It owns a fresh explicit 0.05 configuration for one
call and tracks installed hooks even if installation fails before assigning
the library's cache configuration. State and current context reset before
and after each call. Cleanup removes only those hooks and restores prior
forward attribute ownership, foreign hooks and child-registry caches.
The installed registry caches its child list without invalidating it on
hook changes; the helper invalidates it during setup and restores it on exit.

One identity-based weak claim covers a denoiser shared by base and sibling
pipelines. Duplicate owners refuse. Cleanup failure marks that exact model
unsafe before invoking the caller's shared-pipeline disposal callback;
closing or losing the owner cannot make the same model safe again. A fresh
model identity is required. Valid close releases ownership and references.
Original setup/call failures retain cleanup diagnostics, with no fallback.

All 52 focused synthetic tests pass, including partial setup, cancellation,
reset/removal failure, forward restoration, shared identity races and weak
lifetime cleanup. Ruff and narrow pinned Pyright pass. Independent review
identified the duplicate-owner recovery gap; its regression covers a failed
reset that leaves no visible hooks yet still makes reuse unsafe. These 52 tests stub
the real FBC/class adapter; no real FBC import, tensor, forward or compiler
execution was used. The ordinary test conftest still performs its existing
CUDA-availability check. Loader/generation/UI callers remain absent and
every nonempty execution recipe remains refused.

## Private loader, invocation and deferred disposal

Private cache-only preparation cold-checks the matrix and retains its owner after
ordinary placement/checks, without installing hooks. Pipeline, recipe and owner
transfer together; closed/orphan/mismatched state refuses. Public `load()` still
supplies None and every public nonempty request/applied/generation guard stays
closed. One private base forward requires exact root/owner/layout, batch one,
ordinary guidance and no adapter/compile/attention combination.

Effective Native dispatch is checked read-only using the source-verified lazy
getter and complete processor coverage; empty app metadata alone is insufficient.
Nonnative/unknown state refuses without resetting globals/environment. Each call
owns fresh cache hooks/state. Post-call changes fail the result while preserving
primary errors/cancellations with diagnostics, never retrying.

The expected owner's failure callback immediately detaches unsafe base/sibling/
adapter/recipe state under the backend lock into explicit pending disposal.
It closes no owner/allocator there. Per-call ownership drains once after the
cache helper, sigma/`no_grad` scopes and application aliases unwind, outside locks;
direct private calls own a local boundary. Pending disposal holds load/forward,
and stale callbacks cannot detach replacements. No TLS/admission bypass exists.
Terminal discard weakly invalidates unsafe roots without removing foreign hooks/
cache; ordinary repair semantics remain.

All **49 new isolated cases** pass with `--noconftest`; the broader backend/helper/
execution/refine group passes **745 checks**. Both production modules pass pinned
types with zero errors/warnings, Ruff passes and independent review is clear.
Cases cover partial setup/cleanup/reset/foreign replacement, cancellation, scope/
lock order, stale callbacks, pending not-ready state, weak invalidation and Native
changes during successful/failed/cancelled forwards. An old kwargs-introspection
test now follows the extracted body, preserving exact `refine.CARRIED` equality
and exclusions. All author jobs ended. These are synthetic wiring/lifetime
checks, not real imported dispatcher/FBC/model/device/kernels, memory, pixels or
main-status/card qualification. The combined whole-source gate follows the
concurrent credential-source stage.

## Application readiness after private disposal

The app now derives a returned ready/unloaded state from actual backend readiness
without mutating the load supervisor's cached state. A discarded private pipeline
therefore reports not-ready; a GET starts no replacement load. Loading/error states
and their details remain authoritative. Explicit Load independently checks actual
readiness, including the unchanged-checkpoint Switch & load path, so recovery does
not depend on a preceding status poll. Existing `ensure_loaded` locking and the
generation gate still own the one ordinary reload attempt.

This closes latent app/private lifecycle groundwork in this owner. Today's public
load still supplies None and nonempty generation guards prevent entering private
FBC through a valid public request. Fake readiness tests do not qualify that path,
physical GPU release or real cache arithmetic. Public selection/admission and the
fixed-pair quality/time/memory qualification remain open.

All **175 focused API/model-switch/analysis checks** passed, including 13 new fake
readiness cases with event-held loads and a concurrent request barrier. They prove
returned status is observational, explicit reload needs no preceding GET, loading/
error details remain supervised and retries/coalescing keep selection/preferences
unchanged. The changed production file passes pinned types with zero diagnostics,
Ruff passes and independent review is clear. Every author validation job closed;
no actual private-FBC/public request, model, compiler or GPU run occurred.

The complete offline gate then passed **5,441 tests, eight platform skips and
75 existing warnings** in **235.87 seconds**, using two workers with file-based
distribution on Windows/Python 3.13.15. Whole-scope pinned Pyright checked
**128 production/tool sources with zero errors/warnings**, repository Ruff passed
and all validation jobs closed successfully. This establishes the bounded source/
fake app lifecycle behavior; public selection and card/quality acceptance remain.

## Shared Native attention invariant

The effective-Native implementation was subsequently moved intact to the shared
attention helper, with this module delegating. Regional preparation/calls now
enforce the same invariant instead of trusting a startup warning. The refactor/
regional fix passed **755 focused** and **154 isolated synthetic checks**, pinned
three-source types, Ruff and independent review, without changing cache policy,
environment, eager behavior or public nonempty admission.

## Installed FBC CPU probe

Four focused assertions share one fresh guarded worker using the installed
FBC hooks, CacheMixin, HookRegistry and StateManager on tiny registered CPU
blocks. Only defining model/block bindings and registry bootstrap are
synthetic; no Flux constructor or checkpoint is used. The first call computes
every block, the repeated residual skips later blocks, and a changed leader
residual recomputes them. Exact outputs and call counts verify both tuple
components. Cond/uncond state remains separate; cached/off/cached calls start
fresh, and a propagated cancellation resets context/state and restores ordinary
bound forwards before subsequent off and cached calls.
The context cases use identical numerical inputs: they prove state/miss
separation, not real conditional/unconditional model outputs.

All four checks passed in 5.76 seconds with `--noconftest`, Ruff clean and
narrow pinned Pyright reporting zero diagnostics. The worker forces CUDA
availability false before library decorators, keeps the native initializer
guard installed and reports zero native/lazy CUDA, compute, compile and
network guard calls, uninitialized CUDA and one CPU/inter-op thread. Owned
compiler/debug directories remain empty. The receipt is
`work/pytest-perf4-fbc-runtime-20261026/fbc-runtime0/receipt.json`.
This is installed-library CPU arithmetic/lifetime evidence; real Flux,
offload, GPU behavior, speed and visual quality remain unqualified. There
are still no loader, generation or UI callers, and render admission stays closed.
Independent source review accepted the guard, arithmetic and lifetime coverage
with the conditioning-output limitation above.

**Hosted CPU fixture correction (2026-10-27).** Linux installs the optional
bitsandbytes dependency, whose default backend tries four compile decorators
while importing and catches the worker's guard exceptions. The isolated FBC
worker now models only that unrelated backend as absent. The installed FBC
hooks and arithmetic remain real; compiler, device and network guards remain
unchanged, with zero counters asserted immediately after imports and again
after all cases. A discoverable poison bitsandbytes package with distribution
metadata exercises the dependency boundary on Windows too. All **five**
focused checks pass; this does not qualify bitsandbytes, a real model or a GPU.

Final combined integration passed **4,720 tests, eight skips and 75 existing
warnings** in **212.03 seconds** with two workers on Windows/Python 3.13.15.
The full production-source type gate analyzed **116 files with zero errors or
warnings**, and repository Ruff passed. Ordinary suite fixtures retain their
established CUDA-availability check; none of these results qualifies a real
checkpoint, GPU performance, pixels, Linux or hosted CI.

## Diffusers 0.42.1 private compatibility, 2026-11-16

The installed **0.42.1** FBC and cache APIs were rechecked before admitting
the private experiment on the current app dependency. The existing owner
already covers `CacheContext` and `StateManager.reset`, and snapshots and
restores the child-registry caches that cache enable/disable now invalidate.
Both installed FLUX block metadata entries still return hidden states at
index 1 and encoder states at index 0. No production owner change was needed.

`tests/test_fbc_flux_runtime.py` adds the exact-class integration missing from
the earlier arithmetic probe. It constructs an untrained miniature installed
`FluxTransformer2DModel` with one joint and one single block, **19,396 CPU
parameters**, and calls the production `_api`/layout/owner implementation
against the unmodified installed registry bootstrap and metadata. It manually
loops the real block forwards with fixed conditioning; **SDPA is a recording
stand-in**. It does not call the full transformer or diffusion pipeline.

Real installed FBC hooks compute both blocks on the first call and only the
leader on reuse. Conditional and unconditional contexts remain independent.
The probe checks fresh call state, a cancellation while the installed context
is active, the ordinary forwards after cleanup, and exact restoration of a
pre-existing root registry's child-cache object across enable/disable.
The owner closes without invalidation or shared disposal. Its receipt hashes
the owner and installed transformer/FBC/hook/cache/metadata sources. Native
and lazy CUDA, compute, compiler and network guards all record zero attempts;
CUDA remains uninitialized and compiler directories stay empty.

Only the private cache candidate additionally accepts **exactly 0.42.1**,
alongside its existing 0.40 matrix. The separate attention adapter has its own
source probe. Other 0.42 patches/development/local versions and regional
compilation do not inherit either result. Every public request, load, queue,
generation and replay guard remains closed. This is source integration over
tiny random CPU blocks and stand-in attention, not real checkpoint arithmetic,
kernel support, image quality, speed, memory or repeatability qualification.
The fixed card comparisons below remain `PERF#4`.

The isolated new probe passed **1 check in 7.81 seconds**. Ruff passed over the
three changed Python files, and pinned Pyright checked **215 sources with zero
errors/warnings**. Independent review found no blocking issue. The retained
receipt is
`work/perf4-fbc-0421-real-flux-a1/test_installed_exact_flux_fbc_0/receipt.json`.
The combined execution/candidate/FBC owner/backend/request/arithmetic/new-probe
scope passed **393 checks in 26.32 seconds**, with one existing Starlette
deprecation warning and ordinary test fixtures. Those fixtures retain their
normal availability probe; the new isolated worker's zero-CUDA evidence is
bounded to that worker.

## One algorithm and one undistilled family

Start with diffusers' **First Block Cache (FBC)** on the exact catalogue
id `black-forest-labs/FLUX.1-Krea-dev`, fp8, CUDA, model offload, native
attention and eager execution. This undistilled FLUX.1 integration has
registered block types and a cache-aware pipeline in the installed
diffusers 0.40.0, with the exact 0.42.1 private source check above. Its usual
28-step schedule is the first qualification
case. Krea 2 Raw, klein base and Z-Anime remain later family slices.

Use `FirstBlockCacheConfig(threshold=0.05)` explicitly. This is the
library's documented dataclass default in the
[versioned implementation](https://github.com/huggingface/diffusers/blob/v0.40.0/src/diffusers/hooks/first_block_cache.py),
not a tuned Krea-dev recommendation or measured quality setting. Propose
the fixed recipe id `fbc-005-v1`; no arbitrary threshold box in the first
UI. Another threshold or changed algorithm becomes another recorded
recipe. Off remains the default.

The [original FBC description](https://github.com/chengzeyi/ParaAttention/blob/7a266123671b55e7e5a2fe9af3121f07a36afc78/README.md#first-block-cache-our-dynamic-caching)
uses first-block residual change to decide whether later blocks can reuse
previous residuals. Its benchmarks concern other hardware/settings. The
[Diffusers cache guide](https://huggingface.co/docs/diffusers/main/en/optimization/cache)
also describes approximate reuse. Neither establishes a local speedup or
acceptable Krea-dev quality. Do not adopt the guide's different-model
example threshold as though it were this recipe's measured default.

| Request | First implementation proposal |
|---|---|
| Cache off | Existing capabilities and reproduction behavior |
| Exact Krea dev, fp8/model offload, CUDA, one direct image, ordinary guidance | Candidate FBC recipe; qualify the default schedule first |
| Another family/quantizer/offload, Batch >1, true CFG >1 | Refuse this explicit cache recipe initially; do not drop it in `applied()` |
| LoRA, Refine, inpaint, outpaint, Then refine or Mass refine | Refuse cached passes initially; explain selecting cache off |
| Compilation, nonnative attention or another enabled cache | Separate combination qualification; no silent stacking |

This narrowing bounds the first experiment rather than asserting library
incompatibility. `GEN#22`'s cold fp8 RAM check remains a prerequisite to
the proposed card run. No model download is authorized by this plan.

## Source and reset findings

Inspected installed `diffusers/hooks/first_block_cache.py`, `hooks.py`,
`_helpers.py`, `models/cache_utils.py` and the FLUX pipeline sources:

- FBC always computes the first block, compares its normalized residual
  difference with the threshold, and may reuse cached residuals through
  later blocks. It does not remove scheduler timesteps. Progress,
  cancellation and recorded Steps must retain their existing meanings.
- The generic installer gathers recognized top-level `ModuleList`s in
  child order, selects a leader and tail, and resolves block metadata
  through `TransformerBlockRegistry`. Validate that list, its minimum
  length, block classes and output conventions before installing hooks;
  a matching family substring or an `enable_cache` method is insufficient.
- Both FLUX block types are registered. Flux2/Krea2 block types are not
  registered there; Krea2 and ZImage also lack `CacheMixin` in their
  declared model bases. Those review examples need their own compatibility
  work rather than being added to a support table from architecture names.
- `FluxPipeline` separates `cond` and `uncond` cache contexts. StateManager
  owns a separate state per context and removes states when reset.
  Normal `maybe_free_model_hooks()` resets stateful denoiser hooks, but a
  callback exception can bypass this normal pipeline tail. The installed
  `cache_context` generator does not protect context restoration with a
  `finally`. Application cleanup must cover exceptional exits explicitly.
- `enable_cache` assigns its `_cache_config` after hook installation.
  Partial installation can fail before that assignment, when ordinary
  `disable_cache()` sees no enabled config. The installer must be
  transactional from the app's perspective. `disable_cache` removes the
  FBC leader/block hooks recursively when configuration is present.

These source findings motivate CPU contract tests; they are not a runtime
qualification of FBC under torchao or offload.

## Per-call ownership and failure policy

`execution.cache_candidate_reason` now implements the initial cold request and
distribution matrix from supplied facts: exact model/loader/device/batch, no
adapter/edit pass, no stacked recipe, ordinary guidance, no existing cache and
no nonnative external attention override. It does not inspect a loaded model or
read the environment, import a framework or grant runtime permission. Loaded
APIs, ownership and arithmetic remain separate checks. The shared cuDNN/FBC
slice passed 122 focused tests with `--noconftest`, narrow pinned Pyright and Ruff;
an independent review accepted it. All nonempty recipes remain unavailable.

Keep weights loaded by `ensure_loaded` alone. A cold capability helper
answers whether the request matches the recipe without importing/loading
a checkpoint. After the ordinary load, validate actual cache APIs and
block coverage without installing hooks permanently at startup.
Resolve the effective attention backend, including external overrides;
an empty app setting alone does not prove that native attention will run.

One small backend context owns cache setup for **one pipeline call** after
adapter checks and before entering the denoising loop. It starts with no
app-owned FBC hooks/state, enables a fresh fixed configuration, and always
disables/removes its hooks in `finally`, including cancellation, preview or
pipeline failure. Keep `torch.no_grad`, sigma construction and one seeded
generator per image unchanged. Never reload weights from generation.

Before installation, reject a foreign existing cache or conflicting hook
names. Track exactly the app's added hooks so a partial setup can unwind
only those registrations through `HookRegistry.remove_hook`; protect this
version-sensitive adapter with installed-source tests. Do not rely on a
half-set `_cache_config` or patch library defaults. On cleanup failure,
fail closed: discard the unsafe base and all shared sibling references,
report not-ready, and let the next ordinary `ensure_loaded` perform any
reload. No later cell may render with uncertain hooks under an off recipe.
Preserve the original failure alongside any cleanup error in diagnostics.

**Request integration built, with admission closed.** The private request seam
now owns fresh per-call cache state over one Eager load without changing the
loaded recipe or reloading for a toggle. On/off/on, new seed/cell, cancellation,
foreign state and cleanup/fresh-load recovery have synthetic coverage described
in [request ownership](#request-driven-private-ownership-contract). Public
availability guards remain closed; real quality/time/memory acceptance is CARD.

Fresh ownership prevents state crossing image seeds, prompts, sizes, cells,
jobs, retries, Pause/resume or checkpoints. Do not cache tensors on disk or
serialize them with retained jobs. A cached-to-off-to-cached sequence must
behave as three independent calls; disabling must restore ordinary module
forwards and allow normal offload-hook cleanup.

Sibling pipelines share the denoiser object. Before any uncached sibling
call, prove no app cache remains on that shared object. Later cached-edit
support must set fresh contexts and ownership for each base/pass call,
including the dynamic Then refine sequence, rather than reusing the base
residuals. Qualify every edit schedule, mask/source and peak separately.
LoRA support similarly needs clean state around injection, removal and
reweighting; weight zero still denotes an attached adapter. Initial
refusals preserve these requests rather than approximate them silently.

## Per-render choice and reproduction

Propose nullable `step_cache="fbc-005-v1"` on `GenerateRequest`; absence
means off and leaves existing metadata and identities unchanged. The
single `applied()` validates capability and retains the effective recipe.
The selected model's cold status/profile supplies a capability and reason,
not an implicit opt-in. Add a small off-by-default choice beside Steps,
persist it with composer settings, and carry it in Reuse/Undo/Reset as
other generation settings do. Switching to an unsupported model must show
and resolve the incompatibility before submission.

Add a nullable migration and unguarded row read, both storage insert paths,
PNG chunk, retained jobs and reindex. Carry it through `grid.expand`,
`grid.cell_from_record`, CLI and its deliberate job-loop copies,
`--from-image`, PNG settings, Re-render, Swap tags, More seeds, comparisons,
Resume/completed/planned/duplicate checks and verified bundle export/import.
Mass refine cannot inherit a cached source into an unsupported cached pass;
its planner must refuse or apply an explicit user-requested off conversion.
Do not silently strip a reproduction field because the source is foreign.

Coordinate compilation/attention/cache identity work before implementation:
widen `CellKey` once with a canonical optional execution-recipe extension
whose named fields cannot collide. The empty extension must preserve every
legacy hash/run id; a nonempty cache recipe must distinguish cached and
uncached cells. Include that extension in storage lookups and run hashing,
not just the browser request. Timing estimates must separate recipes or
label an unmatched timing as a reference. Cache hits, measured savings and
RAM/VRAM peaks are results, never reproduction-key components.

## Implementation stages and finite acceptance

1. **CPU carry and refusal contracts.** Cover old rows/PNGs/jobs/preferences,
   nullable migration, legacy and distinct keys, Resume/queued deduplication,
   every rerun/import/export path, CLI/job equality and matrix refusals
   before submission. No weights or network in ordinary tests.
2. **Lifecycle tests and UI.** Small synthetic registered blocks test full
   computation versus reuse, fresh first calls, distinct contexts,
   output conventions, partial setup, cleanup failure, callback cancellation
   and uncached shared-sibling isolation. Fake backend tests cover recipes
   across cells/jobs and unchanged step callbacks; an isolated browser
   smoke covers opt-in, held reasons, switching and Reuse/Undo. Run focused
   CPU checks, docs maps and ruff before card work.
3. **Separately approved card pass.** Complete `GEN#22` first. Fix three
   representative prompts and two seeds each before running: ordinary
   scene, multiple interacting subjects, and fine texture/legible text.
   These are the [fixed comparison cases](#fixed-comparison-cases)
   (`PERF#6`), shared with `PERF#1` and `PERF#3`.
   Use identical 1 MP shape, 28 steps, CFG/mu and eager/native fp8/model
   settings with cache off versus `fbc-005-v1`, one image at a time. Keep
   the first-call cost separate from repeats; do not change the threshold
   after seeing a bad pair without proposing a new recorded recipe.

| Proposed check | Evidence to retain |
|---|---|
| Six matched off/on pairs | PNGs/full metadata; image and step time; number of reused versus computed block passes; working-set/private-commit and allocated/reserved/whole-card/shared peaks |
| Repeated chosen pair, then a new process | Cached and uncached repeat hashes; no cross-call state; first versus repeated time and memory |
| Native/off baseline after a cached image | Same baseline pixels and ordinary forward/hook behavior restored |
| Cancel mid-call, subsequent off/on calls, unload | No cancelled save, no stale state and memory released at ordinary boundaries |
| Quality review of all fixed pairs | Prompt coverage, anatomy/interaction, fine detail and text, with visible pair comparison plus mean/max pixel difference; numerical closeness alone is not acceptance |

Stop at existing RAM/card guard limits or shared-memory spill. A skipped
block count does not prove a wall-time improvement, and a measured speed
gain does not establish acceptable quality. Matt must judge the fixed
pairs before the experiment is offered for routine use. Keep the feature
off by default; other models, schedules, batches and compositions are
separate slices. The fixed card comparison is now measured above; `PERF#4`
routes to Matt's quality review (`USER`) before any routine-use decision.

## Fixed comparison cases

**Status, 2026-10-30: `PERF#6` done.** `tools/perf_cases.py` and
`tests/test_perf_cases.py` are built as [below](#fixture-and-its-checks);
the card runs stay `PERF#1`/`#2`/`#3`/`#4`.

**Status, 2026-10-29: `PERF#6` OPEN** (TODO audit, approved by Matt). The
three speed plans each said to fix their prompts, seeds and shapes before
the card run, and none did. This section fixes them once for `PERF#1`
([regional compilation](plan-regional-compilation.md#implementation-and-acceptance-stages)),
`PERF#3` ([attention](plan-attention-backends.md#bounded-implementation-and-acceptance)),
`PERF#4` (stage 3 above) and `PERF#2`
([fp8 activations](plan-fp8-activations.md#stages-and-completion-criteria)).
They are fixed now so no prompt or seed is picked after a bad pair is seen.
Each card run changes only its recipe. The cases themselves stay as written
here. Preference evidence: K2 "Compare model guidance, timings or
examples" is rated Often (`docs/design/preferences.md:189`). These cases
are where the speed claims shown beside the models will come from.

**Settings held equal in every case.** Checkpoint
`black-forest-labs/FLUX.1-Krea-dev`, `fp8`, model offload, CUDA, Batch 1.
28 steps and CFG 3.5, the profile's own numbers
(`backend/model_defaults.py:352-353`, inherited by `krea-dev` at `:793-799`;
inside Krea's "28-32 steps and CFG 3.5-5", `backend/guides.py:128`). `mu`
is omitted, so the schedule picks its own. No negative prompt (FLUX.1 has
none without True CFG, `guides.py:123-124`). No LoRA, reference, refine,
mask or Then refine.

**Shapes.**

| Shape | Size | Source |
|---|---|---|
| A, the 1 MP case every plan uses | 1024x1024 | `backend/sizes.py:42` (`1:1`, 1 MP); BFL's FLUX.1 reference size (`guides.py:60-61`) |
| B, the second aspect for `PERF#1`/`PERF#3` | 1360x768 | `sizes.py:52` (`16:9`, 1 MP); BFL's other reference size (`guides.py:60-61`). Its short side is below Krea's 1024-1280 px recommendation (`guides.py:131-133`); it is chosen as BFL's documented reference |

**Prompts.** Verbatim author examples from `backend/guides.py`, one per
category in stage 3. `KREA_DEV_GUIDE` comes first; its four examples
(`guides.py:139-146`) have no plain scene, so the scene comes from BFL's
FLUX.1 examples (`guides.py:65-73`). Krea dev is FLUX.1 dev "to every
control" (`model_defaults.py:788-790`).

| Category | Prompt (verbatim) | Author | Where |
|---|---|---|---|
| Ordinary scene | `A tall sharp-featured man in an oversized charcoal wool coat, standing on a wet cobblestone street at night, fashion editorial, moody street lighting` | BFL (FLUX.1) | `guides.py:69-70` |
| Multiple interacting subjects | `Photo of two people having a tea party in a lush garden` | Krea | `guides.py:144` |
| Fine texture / legible text | `Moody night photography, a small store with an orange glowing sign that says 'Black Forest Labs'` | Krea | `guides.py:140-141` |

Each is shorter than the guides' 30-80 words, which their `example_notes`
already say (`guides.py:87-90`, `:147-156`). The prompts are not edited
to lengthen them, so they stay the authors' words. If Matt wants a
category these examples do not cover, or the Krea owl
(`guides.py:142-143`) in place of the scene, he names it before the card
run. The fixture then changes once, in its own commit.

**Seeds.** `4471` and `8823`, fixed now (the values `--seed-list`'s help
uses, `backend/generate.py:258`). Batch 1, so each cell is one image seeded
exactly (AGENTS.md: one generator per image, `seed + i`).

**Counts per recipe.** 3 prompts x 2 seeds = **6 cells per shape**.

| Plan | Recipes compared | Shapes | Images before repeats |
|---|---|---|---|
| `PERF#4` | off vs `fbc-005-v1` | A | 12 (6 pairs) |
| `PERF#1` | Eager vs `regional-v1` | A, B, then A again | 24, plus the return to A and the repeats in its table |
| `PERF#3` | Native vs `cudnn-v1` | A, B, then A again | 24, plus repeats |
| `PERF#2` | `fp8` vs `fp8-dynamic` (a quantization, not a recipe) | A | 12 |

The repeat and new-process rows in each plan's table reuse these cells.
They add no new prompt or seed.

### Fixture and its checks

Add `tools/perf_cases.py`: pure data (checkpoint, settings, shapes,
prompts, seeds) and a helper that returns the `generate.py` arguments for
one prompt and shape. It imports nothing heavy, and no card script hand-types
a prompt. Add `tests/test_perf_cases.py` (CPU, no weights, the throwaway
database from `tests/conftest.py`):

- Each case built as a `GenerateRequest` comes out of `applied()`, called
  with the Krea dev profile's flags (`negative_prompt_supported`,
  `cfg_threshold`, `mu_supported`; `backend/schemas_generate.py:527-533`),
  with the fixture's own values unchanged: steps, CFG, size, prompt, seed,
  and no negative. `applied()` is the one normalisation (AGENTS.md,
  Schedule and profiles).
- The two arms of each recipe give the same `CellKey`s apart from the
  execution extension. The Eager/Off/Native arm's `run_id` equals the one
  computed with no execution field (legacy identity). The other arm's
  differs (AGENTS.md: `CellKey`/`run_id` widen without changing existing
  ids). `GenerateRequest` and `applied()` refuse a nonempty recipe today
  (`schemas_generate.py:325-326`, `:560`), so the recipe arm is built with
  `model_copy(update={"execution": ExecutionSpec(...)})` and keyed through
  `grid.cell_key`/`grid.run_id` without `applied()`, as
  `tests/test_execution.py:78` and `:224-233` already do. The `PERF#2`
  pair differs by quantization, not recipe: its keys are equal and only
  `run_id` differs.
- Every prompt string equals its entry in its guide's `examples`, so an
  edit to a guide fails the test instead of drifting the cases.
- `generate.main([... , "--dry-run"])` with the fixture's arguments, as in
  `tests/test_cli.py:187-194`, returns 0. It loads nothing, writes no row,
  and for each prompt and shape (`--seed-list 4471,8823`) its `output` line
  starts `2 image(s) - 2 run(s) x 1` (`backend/generate.py:1790-1793`), so 6
  per shape. Nonempty recipes are refused before any work today
  (`require_default_execution`, `generate.py:875`, raised through
  `parser.error` at `:1148-1151`), so the test also asserts that
  `--step-cache fbc-005-v1` raises `SystemExit` with code 2 and the
  unavailable reason on stderr. That keeps the fixture from running an unqualified recipe. When
  a recipe is admitted, that assertion becomes a dry-run count for its arm.

**Built, 2026-10-30.** `tools/perf_cases.py` holds the data above and
`generate_args(prompt, shape, recipe=..., quantization=...)`, which names
`--model`/`--quant`/`--offload`, the size, `--steps 28 --cfg 3.5 --batch 1`
and `--seed-list 4471,8823`, plus one flag per recipe field
(`--compilation`, `--attention`, `--step-cache`). Run as a script it prints
the six `backend.generate` command lines for an arm (`--shape`, `--quant`
and the recipe flags narrow it), quoted for PowerShell on Windows and POSIX
elsewhere (`--shell`), so the text case's quoted sign stays one argument;
it runs none. `tests/test_perf_cases.py` (44 cases) checks every bullet above: `applied()` with the krea-dev
profile's flags leaves all six cases as written, each plan's two arms
(`PERF#1`/`#3`/`#4`) differ only in `cell_key`'s execution element, the
empty-recipe arm's `run_id` equals the legacy one (shape A's scene case is
pinned at `18602667a40f`), the `PERF#2` pair differs only by `run_id`, and
`--dry-run` prints `2 image(s) - 2 run(s) x 1` per prompt (6 per shape),
loads nothing and writes no row, while each nonempty recipe exits 2 with
the unavailable reason. Two choices the plan left open were taken while
Matt was away (2026-10-29), revisit if wanted: the argument list carries
the checkpoint/quantization/offload flags and an explicit `--batch 1`, so a
printed line is complete on its own; and the dry-run test points
`config.settings` at the Krea dev fp8/model-offload profile, because the
CLI tests' throwaway settings stand in for what `--model` would select.

**Non-goals.** No new prompts are invented or reworded. No other
checkpoint, step count or CFG. No grid or comparison UI. No card run. The
cases do not decide any quality threshold: Matt judges the pairs.

**Completion.** `PERF#6` closes when the fixture and its test pass in the
ordinary `pytest` run, `ruff` passes, and the three speed plans link here.
The card runs themselves stay `PERF#1`/`#2`/`#3`/`#4`, each needing Matt's
OK.
