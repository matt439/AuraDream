# Maintainer records

Feature plans, review findings, implementation checklists, testing runbooks
and audit history live here. Start current work from [TODO.md](../../TODO.md);
a dated finding is not an open work order.

## Working on the code

- [rules.md](../rules.md): every rule in full, the module map and what each smoke
  covers. [AGENTS.md](../../AGENTS.md) is its short version.
- [design-notes.md](../design-notes.md): why things are built as they are, model
  sources, and what went wrong before.
- [source-audit.md](source-audit.md): the file splits and why the long files
  stay whole, pass by pass.
- [ios-simulator.md](ios-simulator.md): the prepared MacBook connection,
  Windows fake server and SSH tunnel, retained native Safari test workflow,
  input pitfalls and cleanup.
- [design/](../design/README.md): the product design study (requirements,
  research, a prototype and trial material).
- `../images/`: the README's screenshots (2026-11-04): a fake server's gallery
  whose PNGs and thumbnails were replaced with drawn stand-in pictures, then
  Playwright at 1600x1000, an iPhone 15 Pro and an iPad Pro 11 in landscape.
- [testing-notes.md](testing-notes.md): observations from use, each marked
  with the commit that closed it; every entry so far is closed.

## Feature plans

Use [TODO.md](../../TODO.md) for current work and the linked plan for
completion criteria and results. The design notes explain what changed during
implementation. Git history retains the plans' original locations before
the 2026-11-11 move and the 2026-12-20 move into `plans/`.

- [November 21 workstation features](plans/plan-workstation-features.md) covers selective restore,
  saved two-pass setups, offline tags, blind comparison, mask editing, manual Detailer
  regions, photo import, ControlNet guidance and region-specific prompts.
- Image passes and models — [Anima Refine](plans/plan-anima-refine.md),
  [checkpoint deletion](plans/plan-model-delete.md), [detailer](plans/plan-detailer.md),
  [inpainting](plans/plan-inpainting.md), [outpainting](plans/plan-outpainting.md),
  [instruction editing](plans/plan-instruction-editing.md) with its
  [carry](plans/instruction-edit-carry.md) and [bundle](plans/instruction-edit-bundles.md)
  checklists, [Then refine](plans/plan-then-refine.md), [Tiled Refine](plans/plan-tiled-refine.md).
- Generation and prompts — [generation presets](plans/plan-generation-presets.md),
  [prompt assistant](plans/plan-prompt-assistant.md), [prompt snippets](plans/plan-prompt-snippets.md),
  [random prompt variables](plans/plan-random-prompt-variables.md),
  [setup portability](plans/plan-setup-portability.md), [size axis and crop anchor](plans/plan-size-axis-crop-anchor.md),
  [snippet portability](plans/plan-snippet-portability.md).
- Queue and run recovery — [continuing a run](plans/plan-continue-run.md),
  [More seeds](plans/plan-more-seeds-ux.md), [queue controls](plans/plan-queue-controls.md),
  [queue estimates](plans/plan-queue-estimates.md).
- Gallery — [automatic backups](plans/plan-automatic-backups.md),
  [area search](plans/plan-gallery-area-search.md), [date ranges](plans/plan-gallery-date-ranges.md),
  [orientation](plans/plan-gallery-orientation.md), [saved searches](plans/plan-saved-searches.md),
  [search exclusion](plans/plan-search-exclusion.md).
- Controls — [button hierarchy](plans/plan-button-hierarchy.md),
  [shortcut workflow](plans/plan-shortcut-workflow.md), [shortcuts](plans/plan-shortcuts.md).
- Performance and tooling — [attention backends](plans/plan-attention-backends.md),
  [card harness](plans/plan-card-harness.md), [fp8 activations](plans/plan-fp8-activations.md),
  [peak VRAM](plans/plan-peak-vram.md), [regional compilation](plans/plan-regional-compilation.md),
  [step caching](plans/plan-step-caching.md), [tooling](plans/plan-tooling.md).

## Dated records

`reviews/` holds dated `review-*.md`, `review-*-findings.json` and review asset
folders written with AI assistance. Raw measurement and evidence JSON receipts
live in [`../measurements/`](../measurements/). Their findings were triaged into
[TODO.md](../../TODO.md) and fixed or deferred there; they are kept as the
provenance that commit messages and the docs cite, not as current
documentation. Paths in them to a "scratchpad" refer to the reviewer's
temporary folder, which is not part of the repository.

[typecheck-baseline-2026-10-26.md](typecheck-baseline-2026-10-26.md) is the
dated first Pyright baseline (`DEV#6`, since brought to zero errors); the
[tooling plan](plans/plan-tooling.md#backend-type-checking) owns the gate.

Other dated probe and session records:
[installer-readiness-2026-11-15.md](installer-readiness-2026-11-15.md),
[open-tab-reconnect-2026-11-15.md](open-tab-reconnect-2026-11-15.md),
[restart-resume-2026-11-15.md](restart-resume-2026-11-15.md) and
[overnight-2026-11-17.md](overnight-2026-11-17.md).
