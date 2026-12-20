# Plan: face and hand detailer

**Status, 2026-11-16:** Matt commissioned implementation as an active goal.
This supersedes the earlier commissioning holds for the necessary CPU,
source and browser work, including the bounded detector search and isolated
CPU trial. Card execution remains separately authorized. The implementation
uses a single source and supported SDXL checkpoint; optional picked-image
batches and Then detail remain later work, not part of this commission.
Stages 1-3 are built and locally checked; stage 4 remains unrun.

**Status, 2026-10-27:** Matt requested a plan for `INP#12`. This document
commissions no implementation, dependency installation, detector download,
gallery scan or card run. Detector selection and qualification are open
(the 2026-11-12 status below records the desk half since).
The proposal follows [R10](../reviews/review-2026-10-25.md#r10-a-face-and-hand-detailer);
the existing machinery is described in [Inpainting](../../design-notes/passes-and-editing.md#inpainting)
and [Generate, then refine](plan-then-refine.md).

**Status, 2026-11-12:** Matt commissioned Stage 1's desk half only. Its
results are [below](#stage-1-desk-results-2026-11-12): one photographic
face detector and one photographic hand detector pass the desk check; both
anime-trained candidates stop on their terms. The CPU detection trial is
not scheduled and needs a later decision.

## Outcome and proposed first slice

Choose one gallery image, find candidate faces or hands, review the marked
regions, and queue an inpaint of each accepted region. Keep the source and
every completed pass. Detection locates a region; it neither establishes
that a face/hand is wrong nor guarantees an improvement.

The proposed first slice is a gallery action with a region review, not a
default generation step. Faces and hands are separate capabilities: qualify
and expose either only when its detector works on the intended images.
Review lets Matt deselect a false positive and see the number of passes
before Queue. This interaction is a proposal, not a recorded preference.

Start with one source and one supported SDXL checkpoint. Use its existing
inpaint, whole-canvas size and prompt/negative, with explicit strength,
steps and seed. A generated mask is a padded, feathered box, not semantic
segmentation. Choose padding/feather/threshold values through trials;
publish no unsourced claim that they repair anatomy or preserve identity.

Do not include outside-image import (`GEN#8`), training, a new image model,
automatic aesthetic scoring, automatic acceptance, generation-wide defaults,
or a permanent detector resident on the GPU. Picked-image batches and a
Then detail pass come after the single-image path has useful evidence.

## Detector feasibility comes first

*Written on 2026-10-27; for the four assets it names, the
[2026-11-12 desk results](#stage-1-desk-results-2026-11-12) supersede the
open questions below, including the Ultralytics row's review.*

Primary sources checked on **2026-10-27** establish candidates, not a winner:

| Candidate | What is established | What remains |
|---|---|---|
| MediaPipe Face Detector / BlazeFace | The task returns face boxes/keypoints. Its documented models target camera imagery. [Task and model descriptions](https://developers.google.com/edge/mediapipe/solutions/vision/face_detector). | Anime, profiles, small faces and deliberately malformed faces need a representative detection trial. |
| MediaPipe Hand Landmarker | It uses a palm detector and a landmark model; output includes hand landmarks and handedness. Turning those into a full-hand box is app policy. [Task and models](https://developers.google.com/edge/mediapipe/solutions/vision/hand_landmarker). | Occluded, extra/missing-finger and stylized hands may be missed; a returned landmark set is not a correctness verdict. |
| MediaPipe runtime | The repository code carries Apache-2.0. [Code licence](https://github.com/google-ai-edge/mediapipe/blob/master/LICENSE). Python tasks load a separately obtained model asset. [Python setup](https://developers.google.com/edge/mediapipe/solutions/vision/face_detector/python). | Record the exact asset's licence separately. Repository/code-sample licensing does not establish a downloaded weight file's licence. Check Windows/Python 3.13 packaging and dependency compatibility. |
| Usual Ultralytics-based detailer models | Ultralytics offers AGPL-3.0 and enterprise licensing. [Vendor licensing](https://www.ultralytics.com/license). | Do not add these under an assumption that exporting weights removes obligations. Exact code/weight provenance and terms would need a separate review; no paid licence or repository relicensing is proposed. |

This plan has **not verified the exact candidate weight licences**. Stage 1
must locate their authoritative terms and preserve the required notices;
missing or ambiguous terms stop that candidate. A model-card claim, runtime
licence, exporter licence and training-data description are separate facts.
An alternative detector is acceptable only with equivalent evidence.

The first research slice is bounded: inspect at most two face and two hand
assets, their original sources, exact versions, sizes, hashes where
published, code/weight terms and available Windows/Python 3.13 wheels.
Read metadata without installing or importing a detector. Do not alter
torch, diffusers or the pinned environment to make a candidate fit.
If none passes, report the missing evidence and stop; no unbounded search
or detector-training project follows automatically.

After a candidate passes that inspection, an explicitly commissioned CPU
trial should use a small, frozen, permission-cleared test set, separated
into photographic/anime faces, hands, occlusion, tiny regions and negatives.
Label intended boxes before tuning; retain a holdout. Record missed regions,
false positives, box coverage, latency and process RAM, including failures.
Agree usefulness targets before selecting thresholds; no score is claimed
here. A face-only result can justify a face-only slice, leaving hands out.

## Stage 1 desk results, 2026-11-12

Commissioned on 2026-11-12 ([Matt's answers](../reviews/review-2026-11-12-todo.md#matts-answers-2026-11-12))
as the desk half only. Everything below is metadata read on the web that
day: PyPI's JSON API, Hugging Face's model API (file sizes and LFS SHA-256),
GitHub's contents API (Git LFS pointer files), model cards, licence files,
and `HEAD` requests to Google's model bucket (size, MD5, CRC32C). Nothing
was installed, imported or downloaded: no package and no weight bytes. The
pinned environment is unchanged. The bound held: two face and two hand
assets were inspected; a third face asset, BlazeFace, was screened out
from its model card alone.

**Screened out first.** The MediaPipe BlazeFace (short range) card scopes
the model to camera images and says "Face bounding box sides should be at
least 20% of the corresponding image sides" ([card](https://storage.googleapis.com/mediapipe-assets/MediaPipe%20BlazeFace%20Model%20Card%20(Short%20Range).pdf),
Apache-2.0, June 2021). A detailer is for the small faces this excludes,
so BlazeFace was not one of the two face assets inspected.

| Asset | Terms (code / weights) | Provenance and domain | Exact bytes | Desk verdict |
|---|---|---|---|---|
| Face: YuNet, `face_detection_yunet_2026may.onnx` ([OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet), added in commit `26cc381e4d25` on 2026-05-22) | The model directory's [LICENSE](https://huggingface.co/opencv/face_detection_yunet/blob/main/LICENSE) is MIT (Copyright 2020 Shiqi Yu); the zoo repository is Apache-2.0; the training code, [libfacedetection.train](https://github.com/ShiqiYu/libfacedetection.train), is BSD-3-Clause. | Trained on WIDER Face (photographs). The README says it detects "faces of pixels between around 10x10 to 300x300". The 2026may file is the 2023mar export with dynamic height/width for OpenCV 5's ONNX Runtime engine; 2023mar has a fixed shape. WIDER Face's own terms are unresolved: its primary page was unreachable (certificate mismatch), and the [Hugging Face dataset card](https://huggingface.co/datasets/CUHK-CSE/wider_face) lists CC BY-NC-ND 4.0. | 2026may: 229,738 bytes, SHA-256 `ebafce4e3c118d6554634be5c27ab333b4c047a9a8c3faf1d7cf93101c22f0f0` (LFS pointer). 2023mar: 232,589 bytes, SHA-256 `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4` (the zoo pointer and the [Hugging Face mirror](https://huggingface.co/opencv/face_detection_yunet) at `3cc26e7f` agree). | **Passes** for photographic faces. Anime faces are untested. |
| Face: [deepghs/anime_face_detection](https://huggingface.co/deepghs/anime_face_detection), `face_detect_v1.4_s/model.onnx` (repository commit `784dc4c0`) | Tagged MIT; none of its 123 files is a licence file. Its `model_artifacts.json` records `"ultralytics_version": "8.0.20", "model_type": "yolov8"`. [Ultralytics](https://www.ultralytics.com/license) says "All Ultralytics YOLO trained models fall under the AGPL-3.0 License by default." | Trained on anime images (its dataset, `deepghs/anime_face_detection`, is tagged MIT; the card describes no sources). The card gives F1 0.95 for v1.4_s at threshold 0.307. | v1.4_s: 44,583,229 bytes, SHA-256 `403b5bc93b6ff789b7d183418df4a1364049bac00c24acd927604a7ff6891483`. v1.4_n: 12,102,558 bytes, SHA-256 `fd860b650a4377046842c3cd80d01b0b408bdfbdb4acee5759630f82c6ef04a9`. | **Stopped.** The MIT tag conflicts with the vendor's AGPL-3.0 claim on trained models, so the weight terms are ambiguous. |
| Hand: MediaPipe Hand Landmarker, `hand_landmarker.task` float16 ([task page](https://developers.google.com/edge/mediapipe/solutions/vision/hand_landmarker)) | Code: [Apache-2.0](https://github.com/google-ai-edge/mediapipe/blob/master/LICENSE). Weights: the [model card](https://storage.googleapis.com/mediapipe-assets/Model%20Card%20Hand%20Tracking%20(Lite_Full)%20with%20Fairness%20Oct%202021.pdf) (October 2021) says "LICENSED UNDER Apache License, Version 2.0". | A 192x192 palm detector plus a 224x224 landmark model, trained on consented smartphone AR images. The card puts these out of scope: gloves, occlusion, a "hand is holding objects", and decoration such as jewellery or tattoos. It also says the model "has been trained on limited datasets and is meant for experimental usage." | 7,819,105 bytes, MD5 `15318430ea3851670fe9914116a9cfad`, last modified 2023-04-26. The versioned path `float16/1/` and `latest` have the same size and MD5. Google publishes no SHA-256. | **Passes** for photographic hands. Getting a box from landmarks stays app policy. |
| Hand: [deepghs/anime_hand_detection](https://huggingface.co/deepghs/anime_hand_detection), `hand_detect_v1.0_s/model.onnx` (repository commit `dba2c5be`) | Tagged `openrail`, which names no OpenRAIL variant, and the repository has no licence file. `model_artifacts.json` records Ultralytics 8.0.20 / YOLOv8, as for the face model. | Trained on anime images; the card describes no training sources. Published F1 is 0.79 for v1.0_s (the best is 0.799, for v0.6_s). | 44,583,229 bytes, SHA-256 `408750ad39645fcdc0c5e774aa45a73941b2e785fc5611fb7d3d9790a41899c0`. | **Stopped**, as for the face model, and the `openrail` tag names no terms. |

**Runtimes and wheels.** Each entry below is the version current on PyPI
on 2026-11-12. The dependency delta is measured against `uv.lock`.

- [`mediapipe`](https://pypi.org/project/mediapipe/) 1.2.3, released
  2026-11-11 under Apache 2.0. It ships one `py3-none-win_amd64` wheel
  (25,678,743 bytes, SHA-256
  `2e2ebc8ae2c11ae032753bc3cafad5142ef0b755448509122bc6c1442bd19676`) and
  lists Python 3.13 in its classifiers. It requires `absl-py`,
  `certifi`, `numpy`, `flatbuffers`, `sounddevice`,
  `opencv-contrib-python` and `matplotlib` (which pulls in `contourpy`,
  `cycler`, `fonttools`, `kiwisolver`, `pyparsing` and
  `python-dateutil`). The lock already has `certifi`, `numpy`, `pillow`,
  `packaging` and `cffi`; the delta is the rest. PyPI lists
  seven 1.x releases, from 1.0.0 on 2026-07-27 to 1.2.3, so a trial pins
  one exactly.
- [`opencv-python`](https://pypi.org/project/opencv-python/) 5.0.0.93
  (Apache 2.0) holds YuNet's runtime, `cv::FaceDetectorYN`. Its
  `cp37-abi3-win_amd64` wheel is 44,000,345 bytes, SHA-256
  `f90ba04b8f73bc5c3814037699739f0156f597338a98f05956c684e7c3ca10d2`, and
  it requires `numpy>=2` (the lock has 2.5.2). It must not be installed
  beside `opencv-contrib-python`, which MediaPipe requires: both provide
  `cv2`. With both detectors, `opencv-contrib-python` 5.0.0.93 (53,822,579
  bytes, also abi3) serves both.
- The anime candidates' library,
  [`dghs-imgutils`](https://pypi.org/project/dghs-imgutils/) 0.19.0 (MIT),
  requires `numpy<2`, which conflicts with the pinned environment. Running
  their ONNX files directly would need
  [`onnxruntime`](https://pypi.org/project/onnxruntime/) 1.31.1 (MIT;
  `cp313-cp313-win_amd64`, 14,888,304 bytes) and the app's own YOLO
  decoding. This is recorded only because both candidates stopped on
  their terms first.

**What the desk half establishes.** It does not establish detection on
the gallery's images. The default open checkpoint is Animagine XL 4.0, so
most images are illustrations, and neither passing detector was trained on
them. A face-only result, a hands-only result or no capability are all
plausible outcomes of the trial. No anime-trained candidate has clear
terms. Finding one would be a new bounded search (non-Ultralytics
provenance and a stated weight licence), which needs Matt's decision; it
does not follow automatically.

**What the CPU trial would need, if commissioned.** The trial is not
scheduled.

1. Matt's approval to download two assets: YuNet (pin the SHA-256 above
   and choose 2026may or 2023mar for the installed OpenCV engine) and
   `hand_landmarker.task` from its versioned `float16/1/` path (pin its
   size and MD5, and record the SHA-256 at the first download).
2. Matt's approval to install `mediapipe` 1.2.3 and `opencv-contrib-python`
   5.0.0.93 into a throwaway virtual environment, never the project's.
   A dependency change to `pyproject.toml` waits for Stage 2's
   commissioning.
3. The frozen, permission-cleared test set described above, with
   illustrated faces and hands weighted to match the gallery, labelled
   boxes and a holdout. Agree the usefulness targets before any threshold
   is tuned.
4. CPU only. Record misses, false positives, box coverage, latency and
   process RAM per detector, then make the explicit face/hand capability
   decision that ends Stage 1.

## Current implementation seams and the crop boundary

- `refine.inpaint_source` requires the source's original dimensions;
  `refine.pipeline_mask` widens the nonzero mask to latent cells and
  `refine.composite` restores every unmasked source pixel. Reuse those
  contracts, including the hash of the composited result.
- `storage.store_mask` names size plus luminance levels by SHA-256. The
  mask is not a gallery image; every request uses a gallery source id and
  a mask hash, never detector paths or an arbitrary input filename.
- `JobManager._passes` demonstrates serial work after saving a base;
  `refine_batch.plan` and `grid.cell_from_record` demonstrate turning a
  record into a normalized pass. They do not currently implement a detailer.
- An inpaint runs the whole canvas unless only the masked area is asked:
  built 2026-11-03 (was `INP#9`), the app's own crop at about 1 MP
  (`mask_crop`, never `padding_mask_crop`), on SDXL, FLUX.1 and Z-Image,
  with small-region detailing still unmeasured on the card;
  the 2026-11-11 [outpaint and large-source crop slices](../../verified.md#only-the-masked-area)
  do not qualify small-region detailing. First qualification must test
  whether a whole-canvas SDXL pass helps small regions enough to be useful.
  If not, compare the masked-area crop before proceeding, after
  `CARD#13` has measured it.
  Do not silently resize an existing mask/source or claim a crop gain.
- Detection and diffusion quality are different gates. A good box finder
  can still feed an inpaint that changes identity, adds fingers or harms
  the image. The card comparison decides that second question.

## Proposed frozen detection and render contract

Use a pure, versioned detailer planner plus a lazy detector adapter. The
detector receives decoded RGB pixels, not a path supplied by the browser.
The proposed preview runs CPU detection through admitted idle work using
`jobs.run_when_idle`, on a daemon worker; it must not create a second
generation worker or load diffusion weights. Status/capability reads stay
cold and list missing assets without fetching them.

1. Resolve the live gallery source and its pixel hash/dimensions. Freeze
   detector id, runtime/version, asset revision/SHA-256, preprocessing,
   orientation/colour handling, image-mode settings and inference provider.
   Explicitly use CPU initially; no implicit GPU delegate.
2. Map boxes/landmarks back to original pixel coordinates. Freeze rounding,
   clipping, minimum region size, padding, feather and mask algorithm name.
   Reject NaN, inverted, off-image or empty regions. Bound source pixels,
   candidate count, accepted regions, response bytes and cached previews.
3. Apply deterministic duplicate suppression before review. Record class,
   box, confidence and suppression/threshold parameters. Sort accepted
   regions by a documented total order (class, top, left, bottom, right,
   then a stable tie-break). Do not rely on detector iteration order.
4. Show any overlap in the review. The proposal preserves overlapping
   accepted regions and runs them in the displayed order; later passes
   see earlier edits. Do not merge or reorder boxes invisibly. Deselecting
   a box freezes a new accepted order and therefore a new plan identity.
5. On Queue, revalidate source identity, selected model revision, actual
   inpaint capability, image bounds and all accepted masks/settings.
   Bind a bounded preview receipt to that source and configuration; stale
   or reused admission must not duplicate a chain or silently redetect.
6. Draw and store all full-size masks before job admission, then reserve
   them for the entire job, including future dynamic passes. Every render
   request still passes the ordinary `GenerateRequest.applied()` path.

No detections, or deselecting every region, gives a clear empty result and
queues no GPU work or duplicate gallery image. A corrupt asset, detector
exception, timeout or invalid output is an error, never an empty success.
First-use download is explicit and bounded with pinned bytes/hash checks,
an atomic cache and cancellation; do not download during startup or polls.
The dependency and asset-download implementation belongs to a later stage.

## Serial pass chain, identity and recovery

The proposed storage model is a **chain of ordinary saved inpaints**. Region
1 uses the chosen source; region 2 uses region 1's saved output, and so on.
Boxes are detected once on the original source, in unchanged full-canvas
coordinates. Every pass keeps its direct source id, mask hash, prompt pair,
seed, strength, sampling settings, model id, quantization, execution recipe
and peak result just as an inpaint does. Save intermediate outputs visibly as part
of the detail operation; the last completed pass is not labelled final if
the chain stopped early. Do not silently replace the chosen source.

Each region gets its own generator and a seed derived from a frozen base
seed plus accepted ordinal with the existing `seeds.py` range/wrap rules.
Record both base and actual seeds; no detector output consumes diffusion
RNG state. Rerendering an individual saved pass uses its saved mask/source
and seed, not a rerun of detection. A deliberate new detection is a new
operation with a new preview, even if the image is a previous result.

Add optional versioned detailer provenance to the row and PNG: original
source descriptor, detector/asset facts, frozen candidate/accepted geometry,
mask algorithm, ordered masks, recipe, group identity and this pass index.
Define its stored schema separately from request limits so later settings
cannot make old rows unreadable. Add a `_migrate` entry for any new column.
Bound the manifest and do not store model weights in PNGs or bundles.

The orchestration/run identity must include the frozen accepted plan,
source provenance and resolved sampling recipe. If detailer intent extends
`CellKey`, include it only when present and pin all old keys/run ids. Actual
pass keys must agree between saved rows, rerender and completed-cell reads;
elapsed time, detector confidence summaries and GPU peaks are results, not
reproduction controls. Finalize this encoding in Stage 2 before implementation.

Carry the new provenance through storage/metadata, `ImageRecord`, reindex,
PNG replay, bundles, source-id remapping and every rerun action. Keep
content-hash/dimension proof before restoring source links. Bundle selection
must explain whether it contains only selected children or their source
chain; it must not invent missing ancestors or treat an unavailable chain
as reproducible. Retain and verify all referenced masks; extend mask sweep,
holds and embedded-mask handling for the manifest's mask references.

Re-render and More seeds of one saved pass can reuse its ordinary inpaint
inputs; changing seed creates new actual seed provenance. Swap tags changes
the explicit per-pass prompt while retaining its mask/source. Mass refine
starts a new ordinary pass of the selected result and drops the old
detailer recipe as execution intent. Reuse may offer a new detailer review
but must not execute a whole chain silently. Load settings from PNG stays
text/settings only and grants no source or mask link without existing
provenance proof. Specify these routes and refusals before enabling them.

## Jobs, cancellation and partial results

Use the existing single worker/gate and normal load lifecycle. Do not load
or switch an extra checkpoint for a detail pass. Capability is checked
both before queuing and after load. CPU detection/asset work must check
cancellation between bounded operations; diffusion continues to poll its
step callback. No blocking `Event.wait()` and no preview callback raises.

Report detection separately from rendering, then region `i/N` and the
ordinary per-pass step count. One source has at most the admitted region
count of calls; estimates use matched history or say unavailable. Cancel
keeps committed passes, drops the current incomplete pass, skips remaining
regions and releases every mask hold through `_finish`. Pause is at a
documented region boundary. Hold Skip during a dependent chain initially,
with a reason, until an explicit skip/recovery policy exists.

A failed region stops that source's dependent chain: do not proceed using
an older intermediate as if the failed pass ran. Keep prior saved outputs
and mark partial/error with the last completed region. A source deleted
or binned before a dependent pass is checked under existing source rules.
Retry/Finish of the chain needs a retained frozen plan plus the verified
last completed child; until durable orchestration recovery exists, offer
explicit restart/new review only, without promising automatic Finish.

## Stages and completion criteria

1. **Detector evidence, CPU only.** Complete the bounded source/licence and
   package inspection, then separately commission the small CPU trial.
   Exit: exact code/weight terms, versions, dependency delta, asset bytes,
   measured CPU/RAM/quality report and an explicit face/hand capability
   decision. No candidate passing means the feature remains deferred.
2. **Pure contract and persistence.** Specify/freeze boxes, masks, overlap,
   ordering, seeds, preview receipts, manifests and per-route replay policy.
   Implement only when commissioned, with fake detections and throwaway
   storage. Exit: deterministic plan fixtures; legacy keys unchanged;
   corrupt/missing masks, stale receipts, source remaps, migration, PNG,
   bundle/reindex round trips and deletion/holds tested.
3. **Single-source backend and dialog.** Build the admitted preview and
   serial inpaint chain with fake detector/backend tests. Add a real-browser
   smoke using isolated fake data: no detections, box selection/overlap,
   unchanged draft, held reasons, stale source/model, cancel/failure/partial
   status, focus return and narrow/standard/wide layout. Run focused tests,
   Ruff, pinned type gate and the affected inpaint/queue/bundle smokes.
4. **Separate card qualification.** After `GEN#22` where its loader applies,
   agree one checkpoint/loader, one existing measured size, fixed sources,
   settings, region bound and finite comparisons. Record load/render RAM,
   commit headroom, VRAM/shared GPU memory, latency, kept-pixel equality,
   seams, anatomy and identity preservation against the untouched source
   and a manually selected inpaint baseline. Stop before shared-memory
   spill or the agreed host-RAM bound. No proposed size is a fit claim.
5. **Optional batch/Then detail.** Only after the first path helps Matt,
   propose picked-image admission and/or a post-generation stage, extending
   retained run definitions, bounds, cancellation and partial-result
   accounting. Do not add it implicitly to Then refine or enable by default.

## Implementation, 2026-11-16

The single-source path is built. An image's right-click menu opens
**Detail faces/hands…**. It leaves the main draft alone, reads cold detector
status, and offers an explicit verified download before CPU detection.
Cached assets also offer **Verify/repair detector**, which checks hashes and
downloads only missing or changed files; this repairs same-size corruption
without making the status poll hash or fetch weights.
The dialog draws the server's exact padded mask extents, numbers the canonical
order, names overlapping masks and lets Matt deselect regions. No detections
and an empty selection queue nothing. The current request bound is sixteen
accepted regions from at most 128 candidates, on a source up to 4,194,304
pixels (also held to the ordinary inpaint guard). These are request ceilings,
not measured diffusion fit claims.

**Detector decision.** Use three experimental CPU region finders: nagadomi's
MIT LBP cascade for illustrated faces, YuNet 2023mar for photographic faces,
and the separately Apache-licensed OpenCV Zoo palm/21-landmark hand exports.
The normal dependency is `opencv-python-headless==4.13.0.92`. OpenCV 5 was
rejected in the trial because it removed the cascade API. NumPy, Torch and
Diffusers lock versions are unchanged. No MediaPipe Python runtime or GPU
delegate is installed. Exact licence notices are retained in `LICENSES/`
and `NOTICE`; assets are not distributed with the application.

The [CPU receipt](../../measurements/detailer-cpu-2026-11-16.json) records source permissions,
hashes, approximate predeclared labels, fixed recipes, boxes, failures,
latency and sampled process memory. The repeatable command is
`uv run python tools/detailer_trial.py --download --work work/detailer-trial`.
It downloads only its pinned public trial files and assets, never opens the
gallery and never loads diffusion. A repeat performs 24 CPU calls. The
final project-runtime repeat sampled 321.47 MiB process RSS at its highest sample;
this is not a hard memory bound.

The evidence supports a deliberately experimental region-review feature,
not general generated-anime detection. YuNet found the frontal photographic
face, the hand port found a visible full hand in its upstream example, and
LBP found two of three small comic faces. Both separate anime portraits,
the illustrated hands and two gesture panels were missed. The original
holdout failed; the known-positive palm example and comic page were later
exploratory additions. No thresholds were tuned and those additions do not
become an independent holdout. All misses remain in the receipt. The comic
source is for detection evidence only and must not become a diffusion/card
fixture. Every result still needs Matt's review; detection never judges
anatomy or promises improvement.

**Frozen behavior.** `detailer-v1` retains the original RGB descriptor,
detector runtime/asset/preprocessing facts, candidates and accepted order,
mask hashes, base seed and resolved sampling/loader recipe. Normalization
floors left/top, ceils right/bottom, clips to the source, rejects invalid or
off-image boxes, uses threshold 0.5 and same-class greedy NMS at IoU 0.5,
then orders by class/top/left/bottom/right/detector/id. The minimum valid
region is a nonempty integer pixel box; each native detector also records
its own minimum/threshold preprocessing. `box-feather-v1` pads by sixteen
pixels, clips at the source boundary and applies an inward integer alpha
ramp of up to eight pixels, limited by the box's smaller side. This is not
Gaussian blur. These UI values are provisional choices, not quality targets;
a changed raster algorithm requires a new rule name.

The preview cache holds at most sixteen reviews for ten minutes. It binds
source pixels and selected model revision, reserves a receipt before awaits
and consumes it on successful admission. Correcting an invalid recipe can
retry the same review; successful or simultaneous repeated admission cannot
duplicate the chain. Source/model changes refuse before queuing. All masks
are built and held before admission. The ordinary single worker saves each
inpaint before substituting its id as the next region's source. It proves
each direct source's full RGB pixels and each mask's pixels/hash before its
call. A failure stops the chain; cancel keeps committed passes; pause is
between regions and Skip is held. A full disk uses the ordinary held-image
save/resume path.

**Carry and recovery.** A nullable migrated `detailer` column and PNG field
hold the versioned plan plus pass index. The operation has a separate
24-character identity; per-pass `CellKey`s and legacy run ids are unchanged.
Individual reruns and More seeds use the saved direct source/mask, with one
image per call, without redetection. Historical detection provenance stays
distinct from each row's actual seed/prompt/sampling fields. Mass refine,
Then refine or an explicitly replaced source/mask starts an ordinary new
pass. Missing direct sources refuse replay. Whole or selected bundles and
reindex preserve proof-based original-source remaps or an unresolved
descriptor, check SQL/PNG agreement, and rebuild/verify every frozen mask.
Saved and binned manifests and queued individual replays retain all their
masks against sweeping. Selected sources and intermediates travel only when
selected too; masks and provenance cannot recover omitted images.
Original-chain Finish is held, including after import/restart. Partial
results name what completed and require a new explicit review to restart.

### Drawing and correcting regions

Draw face and Draw hand start a box on the source, including when no
detector is installed or the detector found nothing. Drag on the image or
enter left, top, right and bottom in source pixels, then apply the box.
Redraw replaces a region's bounds. Reset restores its detected bounds.
Remove drops a drawn region. Each change returns the server's updated mask
extents, overlaps and pass order under a new receipt. The previous receipt
can no longer queue its geometry.

Edited reviews use `detailer-v2`. Each drawn region stores its kind and
final bounds with `origin: "drawn"`. Each corrected region stores its
final bounds, original detected bounds and detector facts with
`origin: "corrected"`. Detection-only reviews retain the `detailer-v1`
manifest and operation identity. Both versions use the same mask rule and
ordinary inpaint cell identity. The stored operation on the gallery row
and in its PNG survives whole and selected bundle imports and reindex,
including source remaps and mask reconstruction. Individual reruns still
resolve the saved direct source and mask without detecting or editing
regions again.

### Local validation, 2026-11-16

- `uv run --group dev pytest -n 4 --durations=15 -q --tb=short`:
  **10,030 passed, 325 skipped**, 85 warnings, 490.54 seconds on Windows.
  A subsequent cache-repair availability/UI correction passed all 27 focused
  detector/API tests and the native detailer browser smoke.
- Ruff passed, and pinned Pyright checked 208 Python files with zero errors.
  The classic-script guard checked all 79 scripts.
- Seven affected smokes passed: `smoke-detailer`, `smoke-inpaint`,
  `smoke-queue-controls`, `smoke-bundles`, `smoke-context-menu`,
  `smoke-more-seeds` and `smoke-bin`. The final detailer run included a real
  press of Verify/repair against a cached detector. Standard 1400x900,
  narrow 800x900 and wide 1900x1000 screenshots were inspected: numbered
  mask extents, review and Queue remain visible without clipping.
- The public-image trial was repeated after the repair correction:
  24 CPU calls, identical regions, exact current source hashes in the
  receipt. No private gallery scan, diffusion load or GPU render ran.

The first full run exposed an isolated copy-feedback fixture missing the
new unrelated menu adapter, and the rules section exceeded its allowance.
The fixture was updated without replacing the actual copy handlers; the
rules were split at whole bullets under bounded headings. Both pass in the
full result above. A CLI save fixture's unrelated fixed-time gallery hold
also raced the test load; it now releases on the actual busy refusal.

### Remaining card acceptance

Stage 4 remains unrun and separately authorized. Use one supported, already
measured SDXL checkpoint and one existing measured square source size; start
with Animagine XL 4.0 unless Matt chooses another. Matt picks the source
images, rather than scanning his gallery. Freeze a small region bound,
seeds, prompt pair and ordinary inpaint settings first. Compare the original,
a manually selected ordinary inpaint, and the detailer result at matched
settings; keep every intermediate. Check outside-mask pixel equality, seams,
identity and anatomy as well as load/render RAM, commit headroom, device
VRAM/shared memory and time, using the project's guard. Stop before shared
GPU spill or the agreed host-RAM limit. Small-region improvement and the
whole-canvas recipe are unqualified until that comparison. Batch and Then
detail remain optional later work.

The review's `L+card` was an initial estimate, not measured effort. The
implementation and evidence above supersede the initial commissioning holds;
the remaining card comparison decides whether the render is useful.
