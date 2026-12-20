// Refine dialog's scale/strength comparisons and the source's existing passes strip.
// Split out from refine.js; loaded right after refine-tiled.js and before refine.js.
// Declarations only; state.js has the shared-global load-order contract.
'use strict';

// Compare scales: 1×, 1.5× and 2× of the source side by side, as one grid
// whose size axis is those sizes (`size_axis`) - each the scale button's own
// size (`refineScaled`, backend/refine.py's `scaled`), ascending. A factor
// past the pass's guard is left out, and so is one past the tight line, as
// openingRefineSize never opens there; `dropped` names each and why, for the
// button's title. Under two left, there is nothing to compare and the button
// is held. tests/test_profiles.py holds the factors to the scale buttons'.
const REFINE_COMPARE_SCALES = [1, 1.5, 2];
// Pressed: the dialog stands for the comparison, not the boxes' one size. A
// scale button, a typed W or H, an open and Reuse each leave it; never
// remembered (rememberRefine), as no sweep is.
let refineComparing = false;

function compareScales(src = refineSource) {
  const sizes = [];
  const factors = [];
  const dropped = [];
  if (!src) return { sizes, factors, dropped };
  const run = typeof lastDefaults?.refine_tight_pixels === 'number' ? lastHints?.refine_tight : null;
  for (const factor of REFINE_COMPARE_SCALES) {
    const size = refineScaled(src.width, src.height, factor);
    const named = `${factor}× (${size[0]}×${size[1]})`;
    if (!refineFits(size)) dropped.push(`${named} is past what a refine pass renders`);
    else if (refineTight(...size)) dropped.push(run ? `${named} goes ${run}` : `${named} ${tightWords(null)}`);
    else if (!sizes.some(([w, h]) => w === size[0] && h === size[1])) {
      sizes.push(size);
      factors.push(factor);
    }
  }
  return { sizes, factors, dropped };
}

const refineSizesText = (sizes) => sizes.map(([w, h]) => `${w}×${h}`).join(', ');

// Compare 3 uses the server's measured values where it supplies a fixed
// recipe. Otherwise it offers half the checkpoint's strength, it, and half
// as much again, on the 0.05 grid, less any that leaves no step or passes 1.
// model_defaults.strength_sweep is the same arithmetic in the same order, so
// the Strength tip's example and this button's sweep are the same numbers.
// Half rounds up on the quotient snapped to six places: Z-Anime's 0.15 makes
// ties of both neighbours, which float error floored to 0.05,0.15,0.2.
// `dropped` is each value left out and why, for the button's title: a source
// of few steps loses the half first, and its label then counts two.
function compareSweep(steps = refineStepsNow()) {
  const start = refineDefaultStrength();
  if (refineStrengthSuggestions) {
    const matches = steps === refineStrengthSuggestions.steps;
    return {
      start, values: matches ? [...refineStrengthSuggestions.strengths] : [], dropped: [],
      measured: true, reason: matches ? '' : refineStrengthSuggestions.steps_reason,
    };
  }
  const values = [];
  const dropped = [];
  for (const factor of [0.5, 1, 1.5]) {
    const value = +(Math.floor(+(factor * start / 0.05).toFixed(6) + 0.5) * 0.05).toFixed(2);
    if (values.includes(value)) continue;
    const why = value <= 0 ? `half of ${start} rounds to 0`
      : value > 1 ? `${value} is past 1`
        : Math.floor(steps * value) < 1 ? `${value} leaves no step at ${steps} steps` : null;
    if (why) dropped.push(why);
    else values.push(value);
  }
  return { start, values, dropped };
}

function compareStrengths(steps = refineStepsNow()) {
  return compareSweep(steps).values;
}

function refineStepsNow() {
  return +els.refineSteps.value || lastDefaults?.steps || 28;
}

// The least Steps at which Compare 3 has two values to sweep: a source made
// at 2 steps - a 6-12x2 steps grid makes them - left none of 0.05, 0.1 and
// 0.15 a step, and the button wrote an empty Strength.
function compareStepsNeeded() {
  // A measured recipe does not promise another step count. Its hold is the
  // server's sentence, rather than a locally extrapolated minimum.
  if (refineStrengthSuggestions) return null;
  for (let steps = refineStepsNow() + 1; steps <= 1000; steps++) {
    if (compareStrengths(steps).length >= 2) return steps;
  }
  return null;
}

// Why the dialog opened below the scale it was asked for, named by the first
// scale above the one it opened at: "1.25× and larger go past the 1536×1536
// (2.36 MP) measured on Z-Anime at fp8". Pixels grow with the factor, so what
// holds for that scale holds for every larger one.
function refineCapNote(src, run) {
  const next = REFINE_SCALES.find((s) => s > refineSkipped.opened);
  if (next === undefined) return '';
  const size = refineScaled(src.width, src.height, next);
  const why = !refineFits(size) ? 'are past what a refine pass renders'
    : run ? `go ${run}` : tightWords(null);
  return `${next}× and larger ${why}`;
}

// Compare 3 pressed: the sweep written into Strength, which the preview then
// prices and Refine runs as one sheet. Never remembered, as no sweep is.
function fillRefineCompare() {
  // Held where Steps leaves no sweep: the press says why, and writes nothing
  // over the user's Strength.
  const values = compareStrengths();
  if (els.refineCompare.getAttribute('aria-disabled') === 'true' || values.length < 2) {
    refineFailed(`${els.refineCompare.title}.`);
    return;
  }
  els.refineStrength.value = values.join(',');
  refineChanged();
  els.refineStrength.focus();
}

// Compare scales pressed: the dialog stands for every size compareScales
// leaves, which the preview prices and Refine runs as one sheet; pressed
// again, for the boxes' one size. Held where fewer than two are left: the
// press says why, and focus stays on it. Nothing is written into a box.
function toggleRefineScaleCompare() {
  if (!refineSource) return;
  if (!refineComparing && (els.refineCompareScales.getAttribute('aria-disabled') === 'true'
    || compareScales().sizes.length < 2)) {
    refineFailed(`${els.refineCompareScales.title}.`);
    return;
  }
  refineComparing = !refineComparing;
  refineChanged();
}

// W or H typed: the size typed, alone.
function leaveRefineScaleCompare() {
  refineComparing = false;
}

// ------------------------------------------------- the source's passes

// The passes already made from this source, newest first - the gallery's own
// `refine:` search, on every checkpoint - so a pass is judged against what it
// was made from before another is run. One opens in the lightbox with the
// source and the other passes beside it and the comparison already on
// (judging the pass against its source is what it was opened for, and it
// took an S or a press more); ← and → then swap between the passes, still
// compared (`stepPass`). The dialog closes for it, keeping what was typed for
// the next open (`refineClosed`).
async function loadRefinePasses(rec) {
  const epoch = ++refinePassesEpoch;
  els.refinePasses.hidden = true;
  els.refinePassList.replaceChildren();
  let page;
  try {
    page = await api(`/api/gallery?limit=${REFINE_PASSES}&all_models=true`
      + `&search=${encodeURIComponent(`refine:${rec.id}`)}`);
  } catch { return; }  // a convenience: the dialog works without it
  if (epoch !== refinePassesEpoch || refineSource !== rec || !page.total) return;
  els.refinePassesHead.textContent = `Passes of #${rec.id} (${page.total})`;
  for (const pass of page.items) {
    const what = `#${pass.id}: ${pass.tiled_refine ? 'Tiled Refine, ' : ''}${pass.width}×${pass.height}`
      + `${pass.strength == null ? '' : ` at strength ${pass.strength}`}, seed ${pass.seed}`;
    const described = what + (pass.upscaler ? `, ${upscalerName(pass.upscaler)}` : '');
    const button = document.createElement('button');
    button.type = 'button';
    button.title = described;
    button.setAttribute('aria-label', `Open the pass ${described} in the lightbox, compared with #${rec.id}`);
    const img = document.createElement('img');
    img.src = pass.thumb_url ?? pass.url;
    img.alt = '';
    img.loading = 'lazy';
    button.append(img);
    button.onclick = () => {
      if (refineSending) return;
      els.refineDialog.close();
      openLightbox(pass, [rec, ...page.items]);
      void toggleCompare();
    };
    els.refinePassList.append(button);
  }
  els.refinePasses.hidden = false;
}
