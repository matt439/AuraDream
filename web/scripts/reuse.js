// AuraDream's page script: reusing image settings and undoing that reuse, and
// the Reuse button that offers it (its warning, and what will not carry over).
// Declarations only; state.js has the shared-global load-order contract.
'use strict';

// What made a record, into the panel: the prompt pair and the seed, and with
// `sampling` its steps, CFG, true CFG, mu and conditioning too. The size is
// not written here: a refine pass whose source has gone keeps the panel's.
// The two boxes are written as typing writes them (`replaceBoxText`), so
// Ctrl+Z gives back what they held: assigning `.value` emptied their undo
// history, and in Chromium a later Ctrl+Z could then splice the old prompt
// into the new one, which the panel went on to remember. The negative first,
// so the caret ends in the prompt. Synchronous, all of it: the references are
// in place when this returns.
function fillPanel(rec, sampling) {
  rewriteBox(els.negative, rec.negative_prompt ?? '');
  rewriteBox(els.prompt, rec.prompt);
  promptReplaced();
  els.seed.value = rec.seed;
  if (!sampling) return;
  setStepCache('');
  restoreSpatialConditioning(rec.spatial_conditioning);
  ownControls();
  els.steps.value = rec.steps;
  els.cfg.value = rec.guidance_scale;
  // The scale the negative prompt ran at. Only where the box is a knob of its
  // own: on a checkpoint whose CFG is real CFG the record's value *is* the
  // CFG box, and the greyed box would only echo it.
  els.trueCfg.value = trueCfgSupported && rec.true_cfg != null ? rec.true_cfg : '';
  // Turbo's flow shift. Records from a pipeline that derives its own carry null.
  // Only where Mu applies, as True CFG above: on Anima, say, the greyed box
  // showed another checkpoint's 0.8 and the panel remembered it.
  els.mu.value = muSupported ? (rec.mu ?? '') : '';
  // The conditioning that made it, where this server can still apply it: the
  // references are ids in this same gallery, and the adapter has to be a file
  // the select is offering or the request would be refused at submit.
  referenceIds = referenceSupported ? [...(rec.reference ?? [])] : [];
  const listed = [...els.lora.options].some((o) => o.value === rec.lora);
  els.lora.value = loraSupported && rec.lora && listed ? rec.lora : '';
  pendingLora = '';
  els.loraScale.value = els.lora.value ? (rec.lora_scale ?? 1) : 1;
}

// tags.js's `writeBox` - the page's one whole-box write: as typing writes it,
// with no suggestion list or typing state over the new text - with the box
// focused first without the browser's scroll to it. Writing as typing does
// takes the focus, and the browser then scrolled the page to the box as
// though a stuck panel moved with it: half a screen of the gallery lost at
// the page's end, nothing at all for a box focused already. Where the page
// goes after a Reuse is `revealReused`'s, and after its Undo, pressed at the
// panel's foot, nowhere.
function rewriteBox(el, text) {
  el.focus({ preventScroll: true });
  writeBox(el, text);
}

// Use prompt (the image menu's item after Use seed, context-menu.js): a
// record's prompt and negative prompt alone, where Reuse also takes the seed,
// the size and the sampling. An instruction edit's words are about its
// source and are no prompt of their own, so its item is held.
const USE_PROMPT_EDIT = "An instruction edit's instruction is about its source, not a prompt of its own; "
  + 'Reuse reopens the edit.';
const usePromptReason = (rec) => rec.imported_name ? 'An imported image has no saved prompt'
  : rec.edit != null ? USE_PROMPT_EDIT : '';

// The pair into its boxes as typing writes it, the negative first so the
// caret ends in the prompt. A box that holds the text already is left alone:
// no empty step in its Ctrl+Z, and a prompt's translation stays.
function writePromptPair({ prompt, negative }) {
  const changed = els.prompt.value !== prompt;
  if (els.negative.value !== negative) rewriteBox(els.negative, negative);
  if (changed) {
    rewriteBox(els.prompt, prompt);
    promptReplaced();
  } else els.prompt.focus({ preventScroll: true });
  // The negative's caption says whether its text runs here.
  syncCfg();
  schedulePreview();
  scheduleTagValidation(0);
  persistPanel();
}

// Answers false, writing nothing, for a record whose item is held. The
// lightbox is closed first, as its Reuse closes it: a modal keeps the focus
// the write needs. Other text in either box is given back by the note's Undo
// (and by Ctrl+Z in each box); the negative only while it still holds what
// this left there.
function usePrompt(rec) {
  if (usePromptReason(rec)) return false;
  const before = { prompt: els.prompt.value, negative: els.negative.value };
  const after = { prompt: rec.prompt, negative: rec.negative_prompt ?? '' };
  if (els.lightbox.open) closeLightbox();
  // On a phone showing the gallery, the panel is the other view (touch.js).
  showCreateView();
  dropPromptUndo();
  writePromptPair(after);
  // Beside the gallery the panel moves, never the page.
  revealInPanel(els.prompt);
  const lost = (before.prompt.trim() !== '' && before.prompt !== after.prompt)
    || (before.negative.trim() !== '' && before.negative !== after.negative);
  if (lost) {
    offerPromptUndo(`The prompt of #${rec.id} replaced yours.`, () => writePromptPair({
      prompt: before.prompt,
      negative: els.negative.value === after.negative ? before.negative : els.negative.value,
    }), { title: 'Put the prompt and negative prompt back as they were' });
  }
  return true;
}

// Reuse restores what made a record. A direct render's settings go into the
// panel; a refine pass is the Refine dialog's, so a refined record opens the
// dialog on its source with the pass as it ran (`reusePass`).
// An instruction edit's Reuse opens Edit by instruction… on its source
// (`reuseEdit`). Held recipes and unavailable sources keep their own reason.
function editReuseReason(rec) {
  const edit = rec.edit;
  if (edit == null) return '';
  if (edit.recipe === 'kontext-1024-v1') {
    return '1024-square FLUX.1 Kontext [dev] instruction editing has not been qualified.';
  }
  if (edit.source == null) {
    return 'The source of this instruction edit was never resolved to a gallery image, so the edit cannot be reopened.';
  }
  if (rec.edit_missing && rec.edit_binned) {
    return `#${edit.source}, the source this was edited from, is in the recycle bin; restore it to reopen the edit.`;
  }
  if (rec.edit_missing) {
    return `#${edit.source}, the source this was edited from, has been deleted, so the edit cannot be reopened.`;
  }
  return '';
}

function executionReuseReason(rec) {
  if (rec.imported_name) return 'An imported image has no generation settings to reuse.';
  if (rec.edit != null) return editReuseReason(rec);
  if (rec.tiled_refine != null) {
    const id = rec.tiled_refine.source;
    if (id == null) return 'The recorded Tiled Refine source has not been resolved to a gallery image.';
    if (rec.tiled_refine_binned || binnedIds.has(id)) return sourceGoneWords({ id }, 'binned', 'refine');
    if (rec.tiled_refine_missing || deletedIds.has(id)) return sourceGoneWords({ id }, 'deleted', 'refine');
    return tiledRefineCapabilityReason();
  }
  if (rec.spatial_conditioning) {
    const spatialReason = spatialConditioningReuseReason(rec.spatial_conditioning);
    if (spatialReason) return spatialReason;
  }
  const spec = rec.execution;
  if (spec == null) return '';
  const empty = typeof spec === 'object' && !Array.isArray(spec)
    && Object.keys(spec).every((name) => ['compilation', 'attention_backend', 'step_cache'].includes(name)
      && spec[name] == null);
  return empty ? '' : 'This image uses an execution recipe that is unavailable in this build. Its settings cannot be reused.';
}

function refuseExecutionReuse(rec) {
  const reason = executionReuseReason(rec);
  if (!reason) return false;
  // Keep the composer's current Reuse note and its Undo intact. Card and
  // lightbox presses share the gallery's slot; showError mirrors a modal.
  showError(reason, false, { slot: els.galleryError });
  return true;
}

// A pass's source lookup is an opening intent, not permission to replace
// whatever the user opens or writes while its answer is out. It owns no job.
let reusePassOpening = null;

function reusePassDraftKey() {
  // The existing raw UI snapshot includes transient Resume/Then refine and
  // unsupported performance intent too. Context has its own rules below.
  const draft = JSON.parse(setupComposerState());
  delete draft.model;
  delete draft.revision;
  delete draft.server;
  // A number box can display an unfinished edit while exposing the same
  // empty value as before it. Preserve that intent without parsing a payload.
  draft.badInput = [...panelNumberInputs(), [els.gridSeeds], [els.gridBudget]]
    .map(([el]) => el.validity.badInput);
  return JSON.stringify(draft);
}
const reusePassScopeKey = () => JSON.stringify([
  els.search.value.trim(), els.favOnly.checked, els.allModels.checked, binMode, sheetMode,
]);

// A write the page makes itself (a grid's drawn seed, a LoRA the server no
// longer offers) is not a newer draft: an opening that still matched the
// panel before it keeps its intent, on the panel as written.
function keepReusePassDraft(write) {
  const opening = reusePassOpening;
  const matched = opening && reusePassDraftKey() === opening.draft;
  write();
  if (matched && reusePassOpening === opening) opening.draft = reusePassDraftKey();
}

function cancelReusePassOpening() {
  const opening = reusePassOpening;
  if (!opening) return;
  reusePassOpening = null;
  opening.controller.abort();
}

function beginReusePassOpening(rec) {
  cancelReusePassOpening();
  const controller = new AbortController();
  const draft = reusePassDraftKey();
  const scope = reusePassScopeKey();
  const revision = modelRevision;
  const model = loadedModel;
  const startedAt = serverStartedAt;
  // A menu proxy or a just-closed lightbox can leave focus elsewhere. Only
  // bind a host that actually carries this image; body/menu items are not hosts.
  const focused = document.activeElement?.closest?.('#gallery .card[data-id], #viewer figure[data-id]');
  const host = focused && +focused.dataset.id === rec.id ? focused : null;
  const fromViewer = !!host?.closest?.('#viewer');
  const viewerContext = viewerRecords[0]?.job_id ?? viewerRecords[0]?.id ?? null;
  const lightboxId = els.lightbox.open ? lbList[lbIndex]?.id ?? null : null;
  const dialogs = [...document.querySelectorAll('dialog[open]')];
  const opening = { controller, draft, valid: () => {
    if (reusePassOpening !== opening || controller.signal.aborted) return false;
    if (modelRevision !== revision || loadedModel !== model) return false;
    if (startedAt != null && serverStartedAt != null && startedAt !== serverStartedAt) return false;
    if (reusePassDraftKey() !== opening.draft || reusePassScopeKey() !== scope) return false;
    if (host && (!host.isConnected || !isShown(host))) return false;
    if (fromViewer && (viewerRecords[0]?.job_id ?? viewerRecords[0]?.id ?? null) !== viewerContext) return false;
    if (lightboxId != null && (!els.lightbox.open || lbList[lbIndex]?.id !== lightboxId)) return false;
    return ![...document.querySelectorAll('dialog[open]')].some((dialog) => !dialogs.includes(dialog));
  } };
  reusePassOpening = opening;
  return opening;
}

function reuse(rec) {
  cancelReusePassOpening();
  if (refuseExecutionReuse(rec)) return;
  // An edit's is Edit by instruction…'s, on its source with its instruction.
  if (rec.edit != null) { void reuseEdit(rec); return; }
  // An outpaint's is the Outpaint dialog's, on its source with its sides -
  // asked first, since an outpaint has a mask as well.
  if (rec.refine != null && rec.outpaint) { void reuseOutpaint(rec); return; }
  // An inpaint's is the Inpaint dialog's, on its source with its mask.
  if (rec.refine != null && rec.mask) { void reuseInpaint(rec); return; }
  if (rec.refine != null || rec.tiled_refine != null) { void reusePass(rec); return; }
  reuseIntoPanel(rec, true);
}

// The note the last Reuse left in the panel - its sentences, the panel as it
// was before and as the Reuse left it, and the Undo button that puts it
// back - or null once there is no Undo to offer.
let reuseNote = null;

// What a Reuse's Undo puts back, as the panel holds it now.
function reuseFields() {
  return {
    prompt: els.prompt.value, negative: els.negative.value, seed: els.seed.value,
    width: els.width.value, height: els.height.value,
    steps: els.steps.value, cfg: els.cfg.value, mu: els.mu.value, trueCfg: els.trueCfg.value,
    owned: { ...owned }, reference: [...referenceIds], lora: els.lora.value || pendingLora, loraScale: els.loraScale.value,
    stepCache: stepCacheValue(),
    spatialConditioning: spatialConditioningDraft(),
  };
}

// The Examples' rule (prompt-note.js's `syncPromptUndo`) for the whole of what the
// Undo restores: it is on offer only while the panel holds what the Reuse
// left there. It used to stay through any later edit, and pressing it then
// threw away the typing, the seed or the Example picked since, and said the
// panel was as it was. So the first change takes the button, and the note's
// sentences stay. Asked by `persistPanel`, which every change of the panel
// reaches - typing, a preset, the dice, an Example (whose own Undo then
// stands alone).
function syncReuseUndo() {
  if (reusePassOpening && reusePassDraftKey() !== reusePassOpening.draft) cancelReusePassOpening();
  const note = reuseNote;
  if (!note || JSON.stringify(reuseFields()) === JSON.stringify(note.after)) return;
  reuseNote = null;
  note.button?.remove();
}

// `name` is what the note calls the record - a gallery id, or a PNG's file
// name for Load settings from PNG (png-settings.js) - and `sampling` false
// writes only the prompt pair and the seed, as `fillPanel` takes it: an
// A1111 block's steps and CFG are another sampler's.
// The words for an edit offered to the panel: its instruction is about its
// source, and means nothing as a prompt of its own.
const EDIT_NOT_PANEL = 'An instruction edit is reopened in Edit by instruction… on its source; '
  + 'its source-dependent instruction never goes into the generation panel.';

function reuseIntoPanel(rec, withSize, note = '', { name = `#${rec.id}`, sampling = true } = {}) {
  cancelReusePassOpening();
  if (refuseExecutionReuse(rec)) return;
  if (rec.edit != null) { showError(EDIT_NOT_PANEL, false, { slot: els.galleryError }); return; }
  // One Undo on offer at a time: an Example's, for the text this replaces,
  // goes with it.
  dropPromptUndo();
  // Ctrl+Z covers the two text boxes; Reuse also replaces the seed, the size,
  // steps/CFG/mu and which of those the user had taken off the profile, so
  // the note's Undo restores those from this.
  const before = {
    state: panelState(),
    values: { steps: els.steps.value, cfg: els.cfg.value, mu: els.mu.value, trueCfg: els.trueCfg.value },
    owned: { ...owned },
  };
  fillPanel(rec, sampling);
  if (withSize) {
    els.width.value = rec.width;
    els.height.value = rec.height;
  }
  syncSize();
  syncCfg();
  syncConditioning();
  revealActiveSetup();
  syncRuns();
  syncExecutionControls();
  syncSubmitButtons();
  schedulePreview();
  scheduleTagValidation(0);
  persistPanel();
  // Reuse used to replace a half-written prompt with no word, and the work
  // was gone; the note says so whenever there was other text to replace. Its
  // first sentence, the Undo after it, then whatever else there is to say:
  // the note is at the panel's foot, and where the window shows the prompt
  // and only the start of the note, the start is what is in sight.
  const replaced = before.state.prompt.trim() !== '' && before.state.prompt !== rec.prompt;
  const lead = `Settings from ${name} loaded${replaced ? ' - your prompt was replaced' : ''}.`;
  const notes = [note];
  // Steps, CFG and mu are checkpoint-specific: Turbo's 8 / 0 / 1.15 on FLUX is
  // a visibly broken image recorded under FLUX. The checkpoint is part of the
  // reproduction set as much as the seed, so say so - as a note, not a failure.
  // A PNG from another tool names no checkpoint of this app's: its note
  // says itself what does not carry.
  if (loadedModel && rec.model_id && rec.model_id !== loadedModel) {
    // Mu named only where its box can be checked: on Anima it is greyed.
    const knobs = muSupported ? 'steps, CFG and mu' : 'steps and CFG';
    notes.push(
      `These settings were made on ${checkpointName(rec.model_id)}; the server is running ` +
      `${checkpointName(loadedModel)}, whose ${knobs} differ. Prompt` +
      `${withSize ? ', size' : ''} and seed carry over; check the ${knobs} ` +
      'boxes before generating.',
    );
  }
  // What fillPanel could not carry, said: a dropped reference renders a plain
  // text-to-image that looks like a success.
  const references = rec.reference ?? [];
  if (references.length && !referenceSupported) {
    const one = references.length === 1;
    notes.push(
      `Its ${one ? '' : `${references.length} `}reference image${one ? '' : 's'} (${imageNames(references)}) `
      + `${one ? 'is' : 'are'} not used: ${checkpointName(loadedModel) || 'this checkpoint'} takes none, `
      + 'so this renders from the prompt alone.',
    );
  }
  reuseNote = { lead, parts: notes, before, after: reuseFields(), name, button: null };
  showReuseNote();
  revealReused(reuseNote);
  void checkReused(reuseNote, rec);
}

// The Reuse note: its first sentence, the Undo, the rest. Written in the
// panel's slot - Reuse sends the user to the panel - and rewritten when a
// follow-up has more to say.
function showReuseNote() {
  const note = reuseNote;
  reuseSaid = note.lead;
  showError(note.lead, true);
  const undo = document.createElement('button');
  undo.type = 'button';
  undo.className = 'ghost tiny undo';
  undo.textContent = 'Undo';
  undo.title = 'Put the panel back as it was before this Reuse';
  undo.onclick = () => undoReuse(note);
  els.error.append(' ', undo);
  const rest = note.parts.filter(Boolean).join(' ');
  if (rest) els.error.append(` ${rest}`);
  note.button = undo;
}

// The lead of the last Reuse note written, which outlives its Undo: the first
// change takes the button and keeps the words (syncReuseUndo). A Reset takes
// the words too, while they are still what the panel's line says - "Settings
// from #15 loaded - your prompt was replaced" stood over the emptied panel.
let reuseSaid = null;
function clearReuseNote() {
  // Reset reaches this even when its empty draft already matches the panel.
  cancelReusePassOpening();
  if (reuseSaid !== null && els.error.textContent.startsWith(reuseSaid)) showError('');
  reuseSaid = null;
}

// Where a Reuse leaves the page: the prompt in sight below the topbar, its
// label with it, and the note's Undo too where the window has room for both.
// Not the jump to the top of the page there used to be, which beside the
// gallery lost the user's place for nothing.
function revealReused(note) {
  // On a phone showing the gallery, the panel is the other view (touch.js).
  showCreateView();
  const panel = document.querySelector('.panel');
  // The note has just made the panel taller: placed now rather than after
  // the frame, so what is measured below is where the panel stays.
  placePanel();
  // Beside the gallery the panel moves, not the page (panel.js's sticky top).
  revealInPanel(els.prompt);
  if (promptInSight()) { showUndo(note); return; }
  // In the page's flow - a one-column page, or a panel at the page's end,
  // which a sticky top cannot push down - the page moves, as far as puts the
  // panel where it rests: under the topbar as at the top of the page, or at
  // its sticky top.
  const rest = panelPos.top === null
    ? document.querySelector('.topbar').getBoundingClientRect().bottom + parseFloat(getComputedStyle(panel.parentElement).paddingTop)
    : panelPos.rest;
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  scrollTo({ top: scrollY + panel.getBoundingClientRect().top - rest, behavior: reduce ? 'auto' : 'smooth' });
  if (reduce) showUndo(note);
  else addEventListener('scrollend', () => showUndo(note), { once: true });
}

// The prompt's field, label and all, between the topbar and the window's foot
// (above the phone's tab bar: `viewBand`).
function promptInSight() {
  const field = els.prompt.closest('.field').getBoundingClientRect();
  const band = viewBand();
  return field.top >= band.top - 0.5 && els.prompt.getBoundingClientRect().bottom <= band.bottom + 0.5;
}

// The Undo, after the note's first sentence: a stuck panel goes up to bring
// it in sight - a gutter clear of the window's foot where there is room for
// that - only as far as the prompt's field stays clear of the topbar. On a
// window too short for both, the prompt is what Reuse is about, and Ctrl+Z
// in it still gives the text back.
function showUndo(note) {
  if (panelPos.top === null || reuseNote !== note || !note.button.isConnected) return;
  const band = viewBand();
  const room = els.prompt.closest('.field').getBoundingClientRect().top - band.top;
  const bottom = note.button.getBoundingClientRect().bottom;
  const lift = Math.min(bottom - (band.bottom - panelPos.gap), room);
  if (lift > 0 && bottom - lift <= band.bottom) setPanelTop(panelPos.top - lift);
}

// What a Reuse could only find out by asking, once the panel is filled: a
// restored reference that has since been deleted - dropped, and only on the
// server's "unknown image", so a passing failure never takes a live one out -
// and why an adapter the record ran with is not in the LoRA box.
async function checkReused(note, rec) {
  const model = loadedModel;
  const revision = modelRevision;
  const extra = [];
  const restored = referenceSupported ? (rec.reference ?? []) : [];
  const answers = await Promise.all(restored.map((id) => api(`/api/images/${id}`)
    .then(() => null, (err) => (imageGone(err) ? id : null))));
  if (loadedModel !== model || modelRevision !== revision) return;
  const dead = answers.filter((id) => id != null);
  if (dead.length) {
    // Part of what the Reuse left, so not a change that retires its Undo.
    if (reuseNote === note) note.after.reference = note.after.reference.filter((id) => !dead.includes(id));
    setReferences(referenceIds.filter((id) => !dead.includes(id)));
    const which = dead.map((id) => `reference image ${restored.indexOf(id) + 1} (gallery #${id})`).join(' and ');
    extra.push(`Its ${which} ${dead.length === 1 ? 'is' : 'are'} no longer in the gallery, so `
      + `${dead.length === 1 ? 'it was' : 'they were'} left out.`);
  }
  if (rec.lora && els.lora.value !== rec.lora) {
    let reason = 'the file is no longer in the adapter directory';
    try {
      const body = await api('/api/loras');
      const entry = (body.loras ?? []).find((e) => e.name === rec.lora);
      if (!body.supported) reason = body.detail || 'this installation cannot load adapters';
      else if (entry?.detail) reason = entry.detail;
      else if (entry) reason = 'the adapter list had not loaded yet; pick it in the LoRA box';
    } catch { /* the plain reason stands */ }
    if (loadedModel !== model || modelRevision !== revision) return;
    extra.push(`Its adapter ${rec.lora} @ ${rec.lora_scale ?? 1} is not applied here - ${reason}.`);
  }
  if (!extra.length) return;
  if (reuseNote === note && note.button?.isConnected) {
    note.parts.push(...extra);
    showReuseNote();
  } else if (reuseNote === note && els.error.hidden) showError(extra.join(' '), true);
}

// The panel as the Reuse found it: the boxes through `replaceBoxText` again,
// so Ctrl+Z still walks back through both, and the seed, the size, the
// sampling values with whose they were, the references, the adapter and an
// expansion's English.
function undoReuse(note) {
  const { state, values } = note.before;
  if (reuseNote === note) reuseNote = null;
  rewriteBox(els.negative, state.negative);
  rewriteBox(els.prompt, state.prompt);
  els.seed.value = state.seed;
  els.width.value = state.width;
  els.height.value = state.height;
  Object.assign(owned, note.before.owned);
  els.steps.value = values.steps;
  els.cfg.value = values.cfg;
  els.mu.value = values.mu;
  els.trueCfg.value = values.trueCfg;
  setStepCache(Object.hasOwn(state, 'stepCache') ? state.stepCache : '');
  restoreSpatialDraft(state.spatialConditioning);
  referenceIds = state.reference;
  els.lora.value = state.lora;
  pendingLora = state.lora && !els.lora.value ? state.lora : '';
  els.loraScale.value = state.loraScale;
  promptReplaced();
  // An expansion's English, where the prompt put back is the one it
  // translates, as Reset's Undo brings it back.
  const t = state.translation;
  if (t && els.prompt.value === t.source) showPromptTranslation(t.source, t.text);
  syncSize();
  syncCfg();
  syncConditioning();
  revealActiveSetup();
  syncRuns();
  syncExecutionControls();
  syncSubmitButtons();
  schedulePreview();
  scheduleTagValidation(0);
  persistPanel();
  showError(`Reuse of ${note.name} undone: the panel is as it was.`, true);
}

// A refined record holds its source's id, not the source: asked for, so the
// dialog has the picture and the size to scale. A source that has been
// deleted cannot be refined again - the prompt and settings still go into
// the panel, at the panel's own size, since the pass's may be past what a
// direct render takes.
async function reusePass(rec) {
  const opening = beginReusePassOpening(rec);
  const tiled = rec.tiled_refine;
  const id = tiled?.source ?? rec.refine;
  try {
    let source;
    try {
      source = await api(`/api/images/${id}`, { signal: opening.controller.signal });
    } catch (err) {
      if (!opening.valid() || err.name === 'AbortError') return;
      // Release before the current fallback: it is this intent's deliberate
      // panel replacement, whose own entry retires any older opening.
      reusePassOpening = null;
      if (tiled) {
        const gone = sourceGoneKind(err, { id });
        showError(gone ? sourceGoneWords({ id }, gone, 'refine') : err.message, false, { slot: els.galleryError });
        return;
      }
      if (!imageGone(err)) { showError(err.message); return; }
      reuseIntoPanel(rec, false,
        `#${rec.refine}, the source this was refined from, is no longer in the gallery, `
        + 'so the pass cannot be made again. The size is left as it was.');
      return;
    }
    if (!opening.valid()) return;
    // openRefine also retires pending lookups. This one has settled and must
    // not cancel its own deliberate open or clear a newer request's token.
    reusePassOpening = null;
    openRefine(source, rec);
  } finally {
    if (reusePassOpening === opening) reusePassOpening = null;
  }
}

function modelsDiffer(modelId) {
  return !!loadedModel && !!modelId && modelId !== loadedModel;
}

// Warn before the click, not only after the panel has already been replaced.
// Gallery cards use a compact glyph; the lightbox has room for the full label.
// The data attributes let the first status response update buttons that were
// rendered while the server was still answering. `rec` is the record, or as
// much of it as the button keeps: its checkpoint, the source of a pass, its
// references and adapter.
// Pass-aware Reuse label shared by buttons (syncReuseButton) and image menus
// (context-menu.js): signals with an ellipsis when Reuse opens an editing
// dialog instead of populating the composer panel.
function reuseLabel(rec) {
  if (!rec) return 'Reuse settings';
  const executionReason = executionReuseReason(rec);
  const tiled = rec.tiled_refine;
  if (executionReason) {
    return rec.edit != null ? 'Reuse instruction edit'
      : tiled ? 'Reuse Tiled Refine' : 'Reuse settings';
  }
  if (rec.edit != null) return 'Reuse instruction edit\u2026';
  if (tiled) return 'Reuse Tiled Refine\u2026';
  const pass = rec.refine;
  const gone = pass != null && !!rec.refine_missing;
  if (pass != null && !gone && rec.outpaint) return 'Reuse outpaint\u2026';
  if (pass != null && !gone && rec.mask) return 'Reuse inpaint\u2026';
  if (pass != null && !gone) return 'Reuse pass\u2026';
  return 'Reuse settings';
}

function syncReuseButton(button, rec, compact = false) {
  const modelId = rec.model_id;
  const pass = rec.refine ?? null;
  button.dataset.reuseModel = modelId || '';
  button.dataset.reuseImported = rec.imported_name || '';
  button.dataset.reusePass = pass ?? '';
  button.dataset.reuseMask = rec.mask ?? '';
  // An outpaint's spec by its key (`fill:L,T,R,B@band`), so a status
  // refresh rebuilds an outpaint's button rather than an inpaint's.
  button.dataset.reuseOutpaint = rec.outpaint ? outpaintKey(rec.outpaint) : '';
  // Only the masked area's padding, for a refresh to keep the title's words.
  button.dataset.reuseMaskCrop = rec.mask_crop ? String(rec.mask_crop.pad) : '';
  button.dataset.reuseReference = (rec.reference ?? []).join(',');
  button.dataset.reuseLora = rec.lora || '';
  button.dataset.reuseExecution = JSON.stringify(rec.execution ?? null);
  button.dataset.reuseSpatialConditioning = JSON.stringify(rec.spatial_conditioning ?? null);
  const tiled = rec.tiled_refine;
  button.dataset.reuseTiledRefine = String(!!tiled);
  button.dataset.reuseTiledSource = tiled?.source ?? '';
  button.dataset.reuseTiledGone = String(!!rec.tiled_refine_missing);
  button.dataset.reuseTiledBinned = String(!!rec.tiled_refine_binned);
  button.dataset.reuseEdit = String(rec.edit != null);
  // An edit's recipe, source and availability let a refresh rebuild the
  // edit's button with its hold (`editReuseReason`).
  button.dataset.reuseEditRecipe = rec.edit?.recipe ?? '';
  button.dataset.reuseEditSource = rec.edit?.source ?? '';
  button.dataset.reuseEditGone = String(!!rec.edit_missing);
  button.dataset.reuseEditBinned = String(!!rec.edit_binned);
  button.dataset.reuseCompact = String(compact);
  button.classList.add('reuse-settings');
  button.setAttribute('aria-keyshortcuts', 'U');
  const executionReason = executionReuseReason(rec);
  const label = reuseLabel(rec);
  if (executionReason) {
    button.textContent = compact ? '\u21b6' : label;
    button.setAttribute('aria-disabled', 'true');
    button.setAttribute('aria-label', rec.imported_name ? 'Reuse settings (imported image)'
      : rec.edit != null ? 'Reuse instruction edit (unavailable)'
      : tiled ? 'Reuse Tiled Refine (unavailable)' : 'Reuse settings (unavailable execution recipe)');
    button.title = executionReason;
    button.dataset.tip = 'Reuse unavailable';
    return;
  }
  button.removeAttribute('aria-disabled');
  // An edit's opens Edit by instruction\u2026 on its source with its instruction,
  // seed, steps and guidance (`reuseEdit`) - never the panel, so no
  // checkpoint warning: the dialog says what runs it.
  if (rec.edit != null) {
    button.classList.remove('model-mismatch');
    button.textContent = compact ? '\u21bb' : label;
    button.title = `Open Edit by instruction\u2026 on #${rec.edit.source} with this edit's instruction, seed, steps and guidance`;
    button.setAttribute('aria-label', 'Reuse instruction edit');
    button.dataset.tip = 'Reuse edit\u2026';
    return;
  }
  if (tiled) {
    button.classList.remove('model-mismatch');
    button.textContent = compact ? '\u21bb' : label;
    button.title = `Open Tiled Refine on #${tiled.source} with this pass's recipe, prompt and seed`;
    button.setAttribute('aria-label', 'Reuse Tiled Refine');
    button.dataset.tip = 'Reuse Tiled Refine…';
    return;
  }
  const mismatch = modelsDiffer(modelId);
  // The running checkpoint by the name the topbar gives it (checkpointName):
  // NetaYume v4's repository is named for its parent model.
  const from = checkpointName(modelId);
  const current = checkpointName(loadedModel);
  const warning = `generated with ${from}; the current model is ${current}`;
  button.classList.toggle('model-mismatch', mismatch);
  // A refined record's Reuse opens the Refine dialog on its source with the
  // pass as it ran (`reusePass`), where "Load these settings into the panel"
  // promised the panel and a dialog opened on another image.
  // A pass whose source has been deleted cannot be made again: its Reuse
  // fills the panel (reusePass), and says so before the click rather than
  // promising a dialog on an image that is gone.
  const gone = pass != null && !!rec.refine_missing;
  button.dataset.reusePassGone = String(gone);
  button.dataset.reusePassBinned = String(gone && !!rec.refine_binned);
  // An outpaint's opens the Outpaint dialog on its source with its sides,
  // band and fill (`reuseOutpaint`) - first, since it has a mask as well.
  if (pass != null && !gone && rec.outpaint) {
    button.textContent = compact ? (mismatch ? '⚠' : '↻') : `${mismatch ? '⚠ ' : ''}${label}`;
    button.title = mismatch ? `Warning: ${warning}`
      : `Open the Outpaint dialog on #${pass} with this outpaint's sides, band, strength and seed`
        + (rec.mask_crop ? `, only the masked area at padding ${rec.mask_crop.pad} px` : '');
    button.setAttribute('aria-label', `Reuse outpaint in the Outpaint dialog${mismatch ? ` (warning: ${warning})` : ''}`);
    button.dataset.tip = 'Reuse outpaint…';
    return;
  }
  // An inpaint's opens the Inpaint dialog on its source with its mask
  // (`reuseInpaint`).
  if (pass != null && !gone && rec.mask) {
    button.textContent = compact ? (mismatch ? '⚠' : '↻') : `${mismatch ? '⚠ ' : ''}${label}`;
    button.title = mismatch ? `Warning: ${warning}`
      : `Open the Inpaint dialog on #${pass} with this inpaint's mask, strength and seed`
        + (rec.mask_crop ? `, only the masked area at padding ${rec.mask_crop.pad} px` : '');
    button.setAttribute('aria-label', `Reuse inpaint in the Inpaint dialog${mismatch ? ` (warning: ${warning})` : ''}`);
    button.dataset.tip = 'Reuse inpaint…';
    return;
  }
  if (pass != null && !gone) {
    button.textContent = compact ? (mismatch ? '⚠' : '↻') : `${mismatch ? '⚠ ' : ''}${label}`;
    button.title = mismatch ? `Warning: ${warning}`
      : `Open the Refine dialog on #${pass} with this pass's size, strength and seed`;
    // Led by the words shown ("Reuse pass…"), so a voice command that says
    // what it reads finds the button.
    button.setAttribute('aria-label', `Reuse pass in the Refine dialog${mismatch ? ` (warning: ${warning})` : ''}`);
    button.dataset.tip = 'Reuse pass…';
    return;
  }
  const lost = mismatch ? notCarried(rec) : '';
  const why = !gone ? '' : rec.refine_binned
    ? `; #${pass}, its source, is in the recycle bin - restore it to make the pass again`
    : `; #${pass}, its source, has been deleted, so the pass cannot be made again`;
  button.textContent = compact ? (mismatch ? '⚠' : '↻') : `${mismatch ? '⚠ ' : ''}${label}`;
  button.title = mismatch ? `Warning: ${warning}${lost}${why}` : `Load these settings into the panel${why}`;
  button.setAttribute('aria-label', mismatch ? `Reuse settings (warning: ${warning}${lost}${why})` : 'Reuse settings');
  button.dataset.tip = mismatch ? 'Reuse - other model' : 'Reuse';
}

// What a Reuse here leaves behind, as fillPanel decides it - references where
// the checkpoint takes none, an adapter the LoRA box does not offer - for the
// warning to name before the click; the note after it says so again.
function notCarried(rec) {
  const references = rec.reference?.length && !referenceSupported;
  const adapter = rec.lora && !(loraSupported && [...els.lora.options].some((o) => o.value === rec.lora));
  const what = [
    references && `its reference image${rec.reference.length === 1 ? '' : 's'}`,
    adapter && 'its adapter',
  ].filter(Boolean);
  return what.length ? `; ${what.join(' and ')} will not carry over` : '';
}

// U (UI#56): Reuse settings from the keyboard, scoped as M is
// (openMoreSeedsFromKey): the lightbox's image, by its button's press so its
// hold and its words apply; else the focused card, result, sheet cell or
// recent image. reuse() says why where it is held and leaves its Undo note.
function reuseFromKey(target) {
  if (els.lightbox.open) {
    if (els.lbReuse.hidden || !lbList[lbIndex]) return false;
    els.lbReuse.click();
    return true;
  }
  const own = target.closest?.('#gallery .card[data-id], #viewer figure[data-id]');
  const button = own?.querySelector('.reuse-settings');
  if (button) {
    if (button.hidden) return false;
    button.click();
    return true;
  }
  let rec = null;
  const cell = target.closest?.('#sheet-grid .sheet-cell[data-id]');
  const recent = target.closest?.('#recent img[data-id]');
  if (cell) rec = sheetCellRecord(cell);
  else if (recent) rec = sessionRecords.find((r) => r.id === +recent.dataset.id);
  if (!rec || rec.binned_at) return false;
  reuse(rec);
  return true;
}

function reuseButton(rec, compact = false) {
  const button = tool('', '', () => reuse(rec));
  syncReuseButton(button, rec, compact);
  return button;
}

function syncReuseButtons() {
  document.querySelectorAll('.reuse-settings').forEach((button) => {
    const kept = button.dataset;
    syncReuseButton(button, {
      model_id: kept.reuseModel,
      imported_name: kept.reuseImported,
      refine: kept.reusePass ? +kept.reusePass : null,
      mask: kept.reuseMask || null,
      outpaint: parseOutpaintKey(kept.reuseOutpaint),
      mask_crop: kept.reuseMaskCrop ? { pad: +kept.reuseMaskCrop } : null,
      refine_missing: kept.reusePassGone === 'true',
      refine_binned: kept.reusePassBinned === 'true',
      reference: kept.reuseReference ? kept.reuseReference.split(',').map(Number) : [],
      lora: kept.reuseLora || null,
      execution: JSON.parse(kept.reuseExecution || 'null'),
      spatial_conditioning: JSON.parse(kept.reuseSpatialConditioning || 'null'),
      edit: kept.reuseEdit === 'true'
        ? { source: kept.reuseEditSource ? +kept.reuseEditSource : null, recipe: kept.reuseEditRecipe }
        : null,
      edit_missing: kept.reuseEditGone === 'true',
      edit_binned: kept.reuseEditBinned === 'true',
      tiled_refine: kept.reuseTiledRefine === 'true'
        ? { source: kept.reuseTiledSource ? +kept.reuseTiledSource : null } : null,
      tiled_refine_missing: kept.reuseTiledGone === 'true',
      tiled_refine_binned: kept.reuseTiledBinned === 'true',
    }, kept.reuseCompact === 'true');
  });
  // More seeds… is held on another checkpoint's images the same way.
  syncMoreSeedsTools();
}
