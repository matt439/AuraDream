# Design notes

Why the code is the way it is, one section per area. `docs/rules.md` states the
rules in full (`AGENTS.md` the ones that break things silently); this file keeps the reasoning behind each, the history of what went
wrong before the rule existed, and the evidence, in the notes kept while the
code was written. Read the section for an area before changing it. The
measurements quoted here are indexed by date and checkpoint in `verified.md`.

The notes are split by topic under `docs/design-notes/`. Read the topic
file for an area before changing it.

| Topic | File | Lines | Sections |
| --- | --- | ---: | ---: |
| Architecture and loaders | [design-notes/architecture-and-loaders.md](design-notes/architecture-and-loaders.md) | 1,450 | 21 |
| Checkpoints | [design-notes/checkpoints.md](design-notes/checkpoints.md) | 2,231 | 22 |
| Passes and editing | [design-notes/passes-and-editing.md](design-notes/passes-and-editing.md) | 1,803 | 7 |
| Jobs, grids and CLI | [design-notes/jobs-grids-and-cli.md](design-notes/jobs-grids-and-cli.md) | 1,532 | 27 |
| Gallery and storage | [design-notes/gallery-and-storage.md](design-notes/gallery-and-storage.md) | 2,504 | 19 |
| UI layout and viewer | [design-notes/ui-layout-and-viewer.md](design-notes/ui-layout-and-viewer.md) | 2,768 | 22 |
| Prompt guides and assistant | [design-notes/prompt-guides-and-assistant.md](design-notes/prompt-guides-and-assistant.md) | 530 | 2 |
| Prompt analyser | [design-notes/prompt-analyser.md](design-notes/prompt-analyser.md) | 2,120 | 1 |
| Security and operations | [design-notes/security-and-operations.md](design-notes/security-and-operations.md) | 1,056 | 9 |

## Sections by topic

### [Architecture and loaders](design-notes/architecture-and-loaders.md)

- [The project-owned namespace follows AuraDream](design-notes/architecture-and-loaders.md#the-project-owned-namespace-follows-auradream)
- [Why float8 and model offload](design-notes/architecture-and-loaders.md#why-float8-and-model-offload)
- [Quantization goes through quant_mapping](design-notes/architecture-and-loaders.md#quantization-goes-through-quant_mapping)
- [The quantizing load's RAM peak](design-notes/architecture-and-loaders.md#the-quantizing-loads-ram-peak)
- [mu, sigmas and the shift that lands](design-notes/architecture-and-loaders.md#mu-sigmas-and-the-shift-that-lands)
- [Where guidance switches on, and applied()](design-notes/architecture-and-loaders.md#where-guidance-switches-on-and-applied)
- [Nunchaku Lite: pre-quantized repos, Linux only](design-notes/architecture-and-loaders.md#nunchaku-lite-pre-quantized-repos-linux-only)
- [torch 2.13's Triton kernels under WSL, and the xet downloader](design-notes/architecture-and-loaders.md#torch-213s-triton-kernels-under-wsl-and-the-xet-downloader)
- [Native Linux: a server on the network](design-notes/architecture-and-loaders.md#native-linux-a-server-on-the-network)
- [Krea 2's components and offload order](design-notes/architecture-and-loaders.md#krea-2s-components-and-offload-order)
- [Loading happens in one place](design-notes/architecture-and-loaders.md#loading-happens-in-one-place)
- [Switching checkpoints while the server stays open](design-notes/architecture-and-loaders.md#switching-checkpoints-while-the-server-stays-open)
- [The loader is model-agnostic](design-notes/architecture-and-loaders.md#the-loader-is-model-agnostic)
- [Browser settings and the optional start-up menu](design-notes/architecture-and-loaders.md#browser-settings-and-the-optional-start-up-menu)
- [no_grad, never inference_mode](design-notes/architecture-and-loaders.md#no_grad-never-inference_mode)
- [Seeds fit in a double](design-notes/architecture-and-loaders.md#seeds-fit-in-a-double)
- [One generator per image](design-notes/architecture-and-loaders.md#one-generator-per-image)
- [AURADREAM_DEVICE reaches the offload hooks](design-notes/architecture-and-loaders.md#auradream_device-reaches-the-offload-hooks)
- [Peak memory per image](design-notes/architecture-and-loaders.md#peak-memory-per-image)
- [Opening AuraDream while the PC is silent](design-notes/architecture-and-loaders.md#opening-auradream-while-the-pc-is-silent)
- [Releasing the model after idle minutes](design-notes/architecture-and-loaders.md#releasing-the-model-after-idle-minutes)

### [Checkpoints](design-notes/checkpoints.md)

- [Newer checkpoints and the diffusers 0.42 bump](design-notes/checkpoints.md#newer-checkpoints-and-the-diffusers-042-bump)
- [FLUX 3 [Klein]: an app-owned pipeline over pinned folders](design-notes/checkpoints.md#flux-3-klein-an-app-owned-pipeline-over-pinned-folders)
- [Anima Turbo: a standard interface over modular inference](design-notes/checkpoints.md#anima-turbo-a-standard-interface-over-modular-inference)
- [Anima Aesthetic v1.1: a distinct selection from the same repository](design-notes/checkpoints.md#anima-aesthetic-v11-a-distinct-selection-from-the-same-repository)
- [Anima 2.9B Preview v1: the expanded community checkpoint](design-notes/checkpoints.md#anima-29b-preview-v1-the-expanded-community-checkpoint)
- [Nova Anime AL v8.0 (2.9B)](design-notes/checkpoints.md#nova-anime-al-v80-29b)
- [Profiles key off the checkpoint id](design-notes/checkpoints.md#profiles-key-off-the-checkpoint-id)
- [mu is Turbo-only](design-notes/checkpoints.md#mu-is-turbo-only)
- [True CFG is its own field](design-notes/checkpoints.md#true-cfg-is-its-own-field)
- [FLUX.2 klein: no negative prompt, and the threshold rule](design-notes/checkpoints.md#flux2-klein-no-negative-prompt-and-the-threshold-rule)
- [FLUX.1 dev and schnell, Z-Image Turbo, Qwen-Image](design-notes/checkpoints.md#flux1-dev-and-schnell-z-image-turbo-qwen-image)
- [ERNIE-Image Turbo: the prompt rewriter, and a mu with no way in](design-notes/checkpoints.md#ernie-image-turbo-the-prompt-rewriter-and-a-mu-with-no-way-in)
- [Animagine XL 4.0: an SDXL schedule is not a Mu](design-notes/checkpoints.md#animagine-xl-40-an-sdxl-schedule-is-not-a-mu)
- [Illustrious XL v2.0-STABLE: a single file converted once](design-notes/checkpoints.md#illustrious-xl-v20-stable-a-single-file-converted-once)
- [NoobAI-XL V-pred 1.0: pinned SDXL with an explicit V-prediction schedule](design-notes/checkpoints.md#noobai-xl-v-pred-10-pinned-sdxl-with-an-explicit-v-prediction-schedule)
- [RouWei 0.8 epsilon: an author checkpoint with hybrid prompting](design-notes/checkpoints.md#rouwei-08-epsilon-an-author-checkpoint-with-hybrid-prompting)
- [WAI Illustrious v17: an author checkpoint through a pinned mirror](design-notes/checkpoints.md#wai-illustrious-v17-an-author-checkpoint-through-a-pinned-mirror)
- [Z-Anime Base: a nested Diffusers tree](design-notes/checkpoints.md#z-anime-base-a-nested-diffusers-tree)
- [Kohaku XL Zeta: ordinary SDXL with its own hybrid prompt guide](design-notes/checkpoints.md#kohaku-xl-zeta-ordinary-sdxl-with-its-own-hybrid-prompt-guide)
- [NetaYume Lumina v4: pinned denoiser and standard Lumina 2 components](design-notes/checkpoints.md#netayume-lumina-v4-pinned-denoiser-and-standard-lumina-2-components)
- [NewBie Exp0.1: pinned components and an explicit sampling recipe](design-notes/checkpoints.md#newbie-exp01-pinned-components-and-an-explicit-sampling-recipe)
- [Four anime checkpoint integrations (2026-12-13)](design-notes/checkpoints.md#four-anime-checkpoint-integrations-2026-12-13)

### [Passes and editing](design-notes/passes-and-editing.md)

- [Reference images, by gallery id](design-notes/passes-and-editing.md#reference-images-by-gallery-id)
- [Instruction editing starts with a distinct source contract](design-notes/passes-and-editing.md#instruction-editing-starts-with-a-distinct-source-contract)
- [LoRA adapters are the environment's and are hot-swapped](design-notes/passes-and-editing.md#lora-adapters-are-the-environments-and-are-hot-swapped)
- [The refine pass](design-notes/passes-and-editing.md#the-refine-pass)
- [Inpainting](design-notes/passes-and-editing.md#inpainting)
- [Outpainting](design-notes/passes-and-editing.md#outpainting)
- [Generate, then refine](design-notes/passes-and-editing.md#generate-then-refine)

### [Jobs, grids and CLI](design-notes/jobs-grids-and-cli.md)

- [CellKey and run_id](design-notes/jobs-grids-and-cli.md#cellkey-and-run_id)
- [One worker thread](design-notes/jobs-grids-and-cli.md#one-worker-thread)
- [A job outlives the page; per-stream queues](design-notes/jobs-grids-and-cli.md#a-job-outlives-the-page-per-stream-queues)
- [Atomic PNG writes](design-notes/jobs-grids-and-cli.md#atomic-png-writes)
- [Thumbnails have their own directory](design-notes/jobs-grids-and-cli.md#thumbnails-have-their-own-directory)
- [Shutdown has to reach the sweep first](design-notes/jobs-grids-and-cli.md#shutdown-has-to-reach-the-sweep-first)
- [A cell's failure is the cell's](design-notes/jobs-grids-and-cli.md#a-cells-failure-is-the-cells)
- [Cooperative cancellation](design-notes/jobs-grids-and-cli.md#cooperative-cancellation)
- [Runs, not batches, for many 2K images](design-notes/jobs-grids-and-cli.md#runs-not-batches-for-many-2k-images)
- [A job is a list of cells](design-notes/jobs-grids-and-cli.md#a-job-is-a-list-of-cells)
- [Seeds are the outermost loop](design-notes/jobs-grids-and-cli.md#seeds-are-the-outermost-loop)
- [The prompt is an axis: variables](design-notes/jobs-grids-and-cli.md#the-prompt-is-an-axis-variables)
- [Random-choice prompt variables](design-notes/jobs-grids-and-cli.md#random-choice-prompt-variables)
- [Grid preview and the per-step estimate](design-notes/jobs-grids-and-cli.md#grid-preview-and-the-per-step-estimate)
- [Resume keys on settings](design-notes/jobs-grids-and-cli.md#resume-keys-on-settings)
- [Pause](design-notes/jobs-grids-and-cli.md#pause)
- [The browser's queue](design-notes/jobs-grids-and-cli.md#the-browsers-queue)
- [Two tabs on one server](design-notes/jobs-grids-and-cli.md#two-tabs-on-one-server)
- [Time budget](design-notes/jobs-grids-and-cli.md#time-budget)
- [The variable assignment is recorded](design-notes/jobs-grids-and-cli.md#the-variable-assignment-is-recorded)
- [The CLI reads PNGs and probes the server](design-notes/jobs-grids-and-cli.md#the-cli-reads-pngs-and-probes-the-server)
- [The seed axis is a count or a list](design-notes/jobs-grids-and-cli.md#the-seed-axis-is-a-count-or-a-list)
- [waiting_on and the ETA](design-notes/jobs-grids-and-cli.md#waiting_on-and-the-eta)
- [The CLI's loop, and jobs.submit's](design-notes/jobs-grids-and-cli.md#the-clis-loop-and-jobssubmits)
- [events() opens with done](design-notes/jobs-grids-and-cli.md#events-opens-with-done)
- [Reviewing unfinished work (2026-11-15)](design-notes/jobs-grids-and-cli.md#reviewing-unfinished-work-2026-11-15)
- [Finding older unfinished runs (2026-11-15)](design-notes/jobs-grids-and-cli.md#finding-older-unfinished-runs-2026-11-15)

### [Gallery and storage](design-notes/gallery-and-storage.md)

- [job_id, run_id and _migrate](design-notes/gallery-and-storage.md#job_id-run_id-and-_migrate)
- [Two writers, one INSERT; strict scope; disk estimates](design-notes/gallery-and-storage.md#two-writers-one-insert-strict-scope-disk-estimates)
- [Gallery bundles: verify before clearing, stage before merging](design-notes/gallery-and-storage.md#gallery-bundles-verify-before-clearing-stage-before-merging)
- [date: is a local day](design-notes/gallery-and-storage.md#date-is-a-local-day)
- [Re-render](design-notes/gallery-and-storage.md#re-render)
- [Swap tags](design-notes/gallery-and-storage.md#swap-tags)
- [Mass refine](design-notes/gallery-and-storage.md#mass-refine)
- [More seeds](design-notes/gallery-and-storage.md#more-seeds)
- [More seeds where the run ends](design-notes/gallery-and-storage.md#more-seeds-where-the-run-ends)
- [Delete unstarred](design-notes/gallery-and-storage.md#delete-unstarred)
- [Recycle bin: why the per-image confirm went](design-notes/gallery-and-storage.md#recycle-bin-why-the-per-image-confirm-went)
- [The morning after: runs and finished jobs](design-notes/gallery-and-storage.md#the-morning-after-runs-and-finished-jobs)
- [The gallery is the running checkpoint's](design-notes/gallery-and-storage.md#the-gallery-is-the-running-checkpoints)
- [Paging by id](design-notes/gallery-and-storage.md#paging-by-id)
- [The gallery's cards](design-notes/gallery-and-storage.md#the-gallerys-cards)
- [The gallery selection](design-notes/gallery-and-storage.md#the-gallery-selection)
- [The search grammar](design-notes/gallery-and-storage.md#the-search-grammar)
- [Named gallery searches](design-notes/gallery-and-storage.md#named-gallery-searches)
- [Content hashes and duplicate counts](design-notes/gallery-and-storage.md#content-hashes-and-duplicate-counts)

### [UI layout and viewer](design-notes/ui-layout-and-viewer.md)

- [Per-control defaults and Reuse](design-notes/ui-layout-and-viewer.md#per-control-defaults-and-reuse)
- [Load settings from PNG](design-notes/ui-layout-and-viewer.md#load-settings-from-png)
- [Prompt labels on the sheet](design-notes/ui-layout-and-viewer.md#prompt-labels-on-the-sheet)
- [The lightbox zooms](design-notes/ui-layout-and-viewer.md#the-lightbox-zooms)
- [The sheet exports client-side](design-notes/ui-layout-and-viewer.md#the-sheet-exports-client-side)
- [Panel persistence](design-notes/ui-layout-and-viewer.md#panel-persistence)
- [The contact sheet](design-notes/ui-layout-and-viewer.md#the-contact-sheet)
- [The results viewer](design-notes/ui-layout-and-viewer.md#the-results-viewer)
- [The running batch on wide screens](design-notes/ui-layout-and-viewer.md#the-running-batch-on-wide-screens)
- [The gallery beside the viewer](design-notes/ui-layout-and-viewer.md#the-gallery-beside-the-viewer)
- [Named generation and grid setups](design-notes/ui-layout-and-viewer.md#named-generation-and-grid-setups)
- [Personal prompt snippets](design-notes/ui-layout-and-viewer.md#personal-prompt-snippets)
- [Keyboard shortcut help](design-notes/ui-layout-and-viewer.md#keyboard-shortcut-help)
- [The ? badges are named](design-notes/ui-layout-and-viewer.md#the--badges-are-named)
- [Headings and landmarks](design-notes/ui-layout-and-viewer.md#headings-and-landmarks)
- [The settings panel's sticky top](design-notes/ui-layout-and-viewer.md#the-settings-panels-sticky-top)
- [Design tokens](design-notes/ui-layout-and-viewer.md#design-tokens)
- [The panel's Sampling and Output rows](design-notes/ui-layout-and-viewer.md#the-panels-sampling-and-output-rows)
- [The live preview](design-notes/ui-layout-and-viewer.md#the-live-preview)
- [The page scripts share one classic scope](design-notes/ui-layout-and-viewer.md#the-page-scripts-share-one-classic-scope)
- [First-time polish and cold operational feedback (2026-11-11)](design-notes/ui-layout-and-viewer.md#first-time-polish-and-cold-operational-feedback-2026-11-11)
- [Use prompt](design-notes/ui-layout-and-viewer.md#use-prompt)

### [Prompt guides and assistant](design-notes/prompt-guides-and-assistant.md)

- [The prompting guide](design-notes/prompt-guides-and-assistant.md#the-prompting-guide)
- [A local prompt-writing assistant](design-notes/prompt-guides-and-assistant.md#a-local-prompt-writing-assistant)

### [Prompt analyser](design-notes/prompt-analyser.md)

- [The prompt analyser](design-notes/prompt-analyser.md#the-prompt-analyser)

### [Security and operations](design-notes/security-and-operations.md)

- [CI compares the whole change range](design-notes/security-and-operations.md#ci-compares-the-whole-change-range)
- [CI runs a commit once](design-notes/security-and-operations.md#ci-runs-a-commit-once)
- [uv.lock's hand-pinned torch hashes](design-notes/security-and-operations.md#uvlocks-hand-pinned-torch-hashes)
- [The log file](design-notes/security-and-operations.md#the-log-file)
- [A passcode beyond loopback](design-notes/security-and-operations.md#a-passcode-beyond-loopback)
- [Refusal codes the page reads](design-notes/security-and-operations.md#refusal-codes-the-page-reads)
- [The smoke driver hears page errors](design-notes/security-and-operations.md#the-smoke-driver-hears-page-errors)
- [An injected accessibility audit](design-notes/security-and-operations.md#an-injected-accessibility-audit)
- [HTTPS without weakening the origin check (2026-11-11)](design-notes/security-and-operations.md#https-without-weakening-the-origin-check-2026-11-11)
