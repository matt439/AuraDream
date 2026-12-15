// Checkpoint selection and the state that belongs to one model selection.
// The picker's strip of the chosen checkpoint's images is model-shots.js,
// loaded right after this file, and the curated model list model-list.js.
// Declarations only; app.js wires the controls after every script has loaded.
'use strict';

let modelRevision = null;
let modelSwitchSending = false;
let modelSwitching = false;
let modelCataloguePending = false;
let modelCataloguePendingKind = '';
let modelCataloguePendingRequested = null;
let modelCataloguePendingRuntime = '';
let modelCatalogueLoaded = false;
let modelCatalogueEpoch = 0;
let modelCatalogueKind = '';
let modelCatalogueDetails = {};
let modelCatalogueEntries = [];
let modelCatalogueCacheRevision = null;
let modelCacheRevision = null;
let modelCacheFactsPending = false;
let modelStatusEpoch = 0;
let modelSwitchError = null;
// The error line's copy of the last refused switch, which a later accepted one clears.
let modelSwitchRefusal = null;
// An outcome of this page's own press (saved, switched); a load failure or a
// failed switch replaces it.
let modelPickerMessage = null;
// A press on a held action: its reason, said until that action's hold
// changes or the picker reopens.
let modelPressReason = null;
// The settings this page's switch asked for, until the revision it makes
// arrives: that reset keeps the outcome rather than wiping it.
let modelOwnSwitch = null;
// A changed checkpoint's Apply & save returns to this draft only once the
// server confirms the selection. Editing or leaving Models retires it.
let modelPromptAfterSave = null;
// From status: a failed load's detail, a switch that stopped before
// selecting, and what this start's flags or environment set aside.
let modelLoadDetail = null;
let modelServerSwitchError = null;
let modelStartupOverrides = {};
// The picker fields changed here and not yet submitted (model_id,
// quantization, offload, format, load_on_startup). Polls and catalogue
// replies still write every other field.
const modelPickerEditedKeys = new Set();
// The checkpoint last chosen on purpose (a row, the server's selection, a
// switch) and its canonical id. A catalogue for other loading options that
// lacks it chooses it again, or the same checkpoint's build, when it can.
let modelChoiceIntent = null;
// The row a dialog's Open Models… asked the picker to open on
// (showModelPickerAt), until its catalogue answers.
let modelPickerPointAt = null;
// The opening's own catalogue may still admit a performance choice: its reply
// may open the disclosure once, unless the pointer is over the body.
let modelPerformanceOpening = false;
let modelPickerStartupSeen = false;
// The picker opened by itself for an unloaded server, and nothing has been
// saved from it yet: its note recommends Switch & load, since closing saves
// nothing and the next plain start would use the saved or default choice.
let modelPickerOffered = false;
// From status: the open checkpoint the server names for a fresh visit, while
// its selection is the gated built-in default nothing chose and no Hugging
// Face sign-in was found; null otherwise.
let modelOpenSuggestion = null;
// The open checkpoint the automatic opening preselected, as an unsaved
// choice; its note says why while that row stays chosen. Tried once a page.
let modelPickerSuggested = null;
let modelSuggestionTried = false;
let modelRuntimeSettings = null;
let modelExecutionOptions = null;
let modelPickerAppliedSettings = null;
let modelPickerDeferredReset = null;
let modelCatalogueRequested = null;
let modelCatalogueFailedAt = 0;
// The last catalogue read was refused because a gallery bundle operation runs
// (galleryMaintenance): the table gives way to the reason, and bundles.js's
// status poll asks again once it ends (afterGalleryMaintenance).
let modelCatalogueMaintenance = false;
const modelOptionKeys = new WeakMap();
// The picker's two modes: 'list' (Your models, default) and 'browse' (Add
// models: the full supported catalogue).
let modelPickerMode = 'list';
// The canonical ids displayed in 'list' mode for the current opening. Another
// device's change waits for the next opening (or returning from Add models),
// so rows never jump under a resting pointer.
let modelTableDisplayed = null;
// The radio choice preserved across a trip into Add models mode.
let modelListDraftChoice = '';
// The checkpoint inspected for Capabilities and Made with… while in Add models.
let modelBrowseInspected = '';
// A checkpoint pointed at via showModelPickerAt (e.g. Open Models… from Edit
// by instruction), shown in 'list' mode for this opening even if not listed.
let modelPickerPinnedId = null;
// The most recently added checkpoint in Add models mode, revealed on Done.
let modelLastAddedId = null;
// Group by type: rows sit under their Style (Anime, General…) in catalogue
// order. A browser preference; another tab's change waits for the next opening.
const MODEL_GROUPING_KEY = 'auradream.model-grouping.v1';
let modelGroupByType = false;
// Set while a write was refused, so a later read does not undo this page's choice.
let modelGroupingUnsaved = false;
let modelFilterWired = false;

function ensureModelFilter() {
  const input = $('model-filter');
  if (!input || modelFilterWired) return;
  modelFilterWired = true;
  input.addEventListener('input', applyModelFilter);
  input.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && input.value) {
      event.preventDefault();
      event.stopPropagation();
      input.value = '';
      applyModelFilter();
    } else if (event.key === 'ArrowDown') {
      const first = [...els.modelTable.querySelectorAll('.model-row[data-model]:not(.model-row-removed)')].find((row) => !row.hidden);
      if (first) {
        event.preventDefault();
        (first.querySelector('input[name="model-choice"]') ?? first.querySelector('.model-toggle'))?.focus();
      }
    }
  });
}

function applyModelFilter() {
  const input = $('model-filter');
  if (!input) return;
  const raw = input.value.trim();
  const tokens = raw ? raw.toLowerCase().split(/\s+/).filter(Boolean) : [];
  let shown = 0;
  let totalRows = 0;
  for (const row of els.modelTable.querySelectorAll('.model-row[data-model]')) {
    totalRows += 1;
    if (!tokens.length) {
      if (row.hidden) row.hidden = false;
      shown += 1;
      continue;
    }
    const id = row.dataset.model;
    const info = modelCatalogueDetails[id] ?? {};
    const listed = modelEffectiveListSet().has(modelCanonicalId(id));
    const hay = [
      modelLabel(id), id, info.style, info.access, info.refine === 'Yes' ? 'refine' : '',
      modelDownloadWord(info), listed ? 'added listed' : '',
    ].filter(Boolean).join(' ').toLowerCase();
    const match = tokens.every((tok) => hay.includes(tok));
    if (row.hidden !== !match) row.hidden = !match;
    if (match) shown += 1;
  }
  for (const group of els.modelTable.querySelectorAll('.model-group')) {
    let any = false;
    for (let next = group.nextElementSibling; next && !next.classList.contains('model-group'); next = next.nextElementSibling) {
      if (next.dataset.model && !next.hidden) { any = true; break; }
    }
    if (group.hidden !== !any) group.hidden = !any;
  }
  const empty = $('model-filter-empty');
  if (empty) {
    const filterEmpty = tokens.length > 0 && shown === 0;
    const listEmpty = !tokens.length && totalRows === 0 && modelCatalogueLoaded && modelPickerMode === 'list';
    const none = filterEmpty || listEmpty;
    if (empty.hidden !== !none) empty.hidden = !none;
    const msg = filterEmpty
      ? (modelPickerMode === 'list'
        ? `No models in your list match “${raw}”. Choose Add models to search the full catalogue.`
        : `No checkpoints match “${raw}”.`)
      : listEmpty
        ? 'None of your models support these loader options. Choose Add models to browse compatible checkpoints.'
        : '';
    if (empty.textContent !== msg) empty.textContent = msg;
  }
}

function syncModelLoaderDisclosure({ opening = false } = {}) {
  const loader = $('model-loader');
  if (!loader) return;
  const quant = modelOptionLabel(els.modelQuantization, els.modelQuantization.value);
  const format = els.modelQuantization.value === 'nunchaku'
    ? modelOptionLabel(els.modelFormat, els.modelFormat.value) : '';
  const offload = modelOptionLabel(els.modelOffload, els.modelOffload.value);
  const choices = [quant, format, offload].filter(Boolean).join(' · ') || 'Default loader';
  const held = !!modelOptionHold();
  const edited = ['quantization', 'offload', 'format'].some((key) => modelPickerEditedKeys.has(key));
  const note = held ? ' · held for this checkpoint' : edited ? ' · unsaved' : '';
  const choicesEl = $('model-loader-choices');
  const noteEl = $('model-loader-note');
  if (choicesEl && choicesEl.textContent !== choices) choicesEl.textContent = choices;
  if (noteEl && noteEl.textContent !== note) noteEl.textContent = note;
  loader.title = `Loader options: ${choices}${note}`;
  const nonDefault = els.modelQuantization.value === 'nunchaku'
    || (modelRuntimeSettings && ((modelRuntimeSettings.quantization && modelRuntimeSettings.quantization !== 'fp8')
      || (modelRuntimeSettings.offload && modelRuntimeSettings.offload !== 'model')));
  if (opening) {
    loader.open = Boolean(held || edited || nonDefault || modelState === 'error');
  } else if (held && !loader.open) {
    loader.open = true;
  }
}

function renderModelCapabilities(container, chosen, info, { stale, pending }) {
  const key = JSON.stringify([stale, pending, chosen, info?.refine_note ?? '', info?.capabilities_note ?? '', info?.instruction_edit_note ?? '']);
  if (modelOptionKeys.get(container) === key) return;
  modelOptionKeys.set(container, key);
  if (stale) { container.textContent = 'Checkpoint capabilities are unavailable until the catalogue is ready.'; return; }
  if (pending) { container.textContent = 'Reading checkpoint capabilities…'; return; }
  if (!info) { container.textContent = 'Choose a checkpoint to see its capabilities.'; return; }
  const nodes = [];
  const head = document.createElement('strong');
  head.className = 'model-cap-name';
  head.textContent = modelLabel(chosen);
  nodes.push(head);
  const rawCaps = info.capabilities_note || '';
  const split = /^([^.]+)\.\s*(.*)$/.exec(rawCaps);
  const items = split ? split[1].split(';').map((s) => s.trim()).filter(Boolean) : [];
  const restCaps = split ? split[2].trim() : rawCaps;
  if (items.length) {
    const list = document.createElement('ul');
    list.className = 'model-cap-list';
    for (const item of items) {
      const li = document.createElement('li');
      li.className = 'model-cap-item';
      const status = /\byes$/i.test(item) ? 'yes' : /\blimited$/i.test(item) ? 'limited' : 'no';
      li.dataset.status = status;
      li.textContent = item;
      list.append(li);
    }
    nodes.push(list);
  }
  for (const text of [info.refine_note, restCaps, info.instruction_edit_note].filter(Boolean)) {
    const p = document.createElement('p');
    p.className = 'model-cap-line';
    p.textContent = text;
    nodes.push(p);
  }
  container.replaceChildren(...nodes);
}

function restoreModelGrouping() {
  if (!modelGroupingUnsaved) {
    try { modelGroupByType = localStorage.getItem(MODEL_GROUPING_KEY) === 'type'; }
    catch { /* A blocked store keeps this page's choice. */ }
  }
  if (els.modelGroupByType.checked !== modelGroupByType) els.modelGroupByType.checked = modelGroupByType;
}

// The checkbox sits above the table, so regrouping never moves a control
// under the pointer.
function setModelGrouping(byType) {
  modelGroupByType = byType;
  try {
    localStorage.setItem(MODEL_GROUPING_KEY, byType ? 'type' : 'list');
    modelGroupingUnsaved = false;
  } catch { modelGroupingUnsaved = true; }
  modelListRemovedInPlace.clear();
  if (modelPickerMode === 'list') modelTableDisplayed = new Set(modelEffectiveListSet());
  if (modelCatalogueLoaded) renderModelOptions(modelChoice());
}

// The loader selects draw their lists in the page (base-select). Rebuilding or
// reselecting an open one moves its rows under a still pointer, so status
// writes to it and catalogue replies wait for every list to close.
function modelListOpen() {
  if (els.modelPicker.hidden) return false;
  try {
    return [els.modelQuantization, els.modelOffload, els.modelFormat, els.modelCompilation, els.modelAttention]
      .some((select) => select.matches(':open'));
  } catch { return false; } // No :open: a native popup the page cannot see.
}

function whenModelListsClosed() {
  return new Promise((resolve) => {
    const check = () => (modelListOpen() ? setTimeout(check, 150) : resolve());
    check();
  });
}

function setModelAttribute(element, name, value) {
  if (element.getAttribute(name) !== value) element.setAttribute(name, value);
}

// Replace a list's options only when they differ, so an unchanged catalogue
// reply leaves the rows, and any highlight in them, where they were.
function setModelOptions(control, key, build) {
  if (modelOptionKeys.get(control) === key) return;
  control.replaceChildren(...build());
  modelOptionKeys.set(control, key);
}

function selectModelValue(control, value) {
  if (control.value !== value) control.value = value;
}

// The checkpoint table: one radio per model, with its facts beside it.
function modelRadios() {
  return [...els.modelTable.querySelectorAll('input[name="model-choice"]')];
}

function modelChoice() {
  if (modelPickerMode === 'browse') return modelListDraftChoice;
  return modelRadios().find((radio) => radio.checked)?.value ?? '';
}

function modelInspectedId() {
  if (modelPickerMode === 'browse') {
    return modelBrowseInspected || modelListDraftChoice || modelRuntimeSettings?.model_id || loadedModel || '';
  }
  return modelChoice();
}

function inspectBrowseModel(modelId) {
  if (modelPickerMode !== 'browse' || !modelId) return;
  if (modelBrowseInspected === modelId) return;
  modelBrowseInspected = modelId;
  for (const row of els.modelTable.querySelectorAll('.model-row[data-model]')) {
    row.classList.toggle('model-row-inspected', row.dataset.model === modelId);
  }
  syncModelSwitch();
}

function chooseModel(id) {
  if (modelPickerMode === 'browse') {
    modelListDraftChoice = id || '';
    return;
  }
  for (const radio of modelRadios()) {
    const on = radio.value === id;
    if (radio.checked !== on) radio.checked = on;
  }
  syncModelTabStops();
}

function rememberModelChoice(id) {
  if (id) modelChoiceIntent = { id, canonical: modelCanonicalId(id) };
}

// Reveal the choice in the picker's own scroller. On a phone the sheet
// scrolls as a whole and its portrait action bar covers the lower rows.
function revealModelControl(control) {
  const row = control?.closest?.('.model-row');
  if (!row || !els.modelTable.contains(row)) return;
  const phone = isPhone();
  const body = phone ? els.modelPicker : els.modelPickerBody;
  const inner = body.getBoundingClientRect().top + body.clientTop;
  const top = inner + els.modelTableHead.offsetHeight;
  const foot = $('models-foot');
  const bottom = phone && getComputedStyle(foot).position === 'sticky'
    ? foot.getBoundingClientRect().top : inner + body.clientHeight;
  const box = row.getBoundingClientRect();
  if (box.top < top) body.scrollTop -= top - box.top;
  else if (box.bottom > bottom) body.scrollTop += Math.min(box.bottom - bottom, box.top - top);
}

function modelLabel(id) {
  return modelCatalogueEntries.find((entry) => entry.model_id === id)?.label || id;
}

function modelFactCell(label, value, detail, note, { muted = false } = {}) {
  const cell = document.createElement('span');
  cell.className = muted ? 'model-fact model-fact-muted' : 'model-fact';
  if (note) cell.title = note;
  const hidden = document.createElement('span');
  hidden.className = 'sr-only';
  hidden.textContent = `${label}: `;
  cell.append(hidden, value || '—');
  if (detail) {
    const small = document.createElement('small');
    small.textContent = detail;
    cell.append(small);
  }
  return cell;
}

// The name cell's second line: the access label (its note as the title) and
// a state badge that only the server's current checkpoint fills
// (syncModelRowStates). The line is always there, so a badge never makes a
// row taller.
function modelNameCell(entry, info, { radio: withRadio = true } = {}) {
  const name = document.createElement('span');
  name.className = 'model-name';
  if (withRadio) {
    const radio = document.createElement('input');
    radio.type = 'radio';
    radio.name = 'model-choice';
    radio.value = entry.model_id;
    name.append(radio);
  }
  const title = document.createElement('span');
  title.className = 'model-title';
  title.append(entry.label);
  const line = document.createElement('small');
  if (info.access) {
    const access = document.createElement('span');
    access.className = 'model-access';
    access.dataset.access = info.access;
    access.textContent = info.access;
    if (info.access_note) access.title = info.access_note;
    line.append(access);
  }
  // A checkpoint these builds do not fit on the card says so beside it.
  if (info.fit) {
    const fit = document.createElement('span');
    fit.className = 'model-fit';
    fit.textContent = info.fit;
    if (info.fit_note) fit.title = info.fit_note;
    line.append(fit);
  }
  const state = document.createElement('span');
  state.className = 'model-state';
  const dot = document.createElement('span');
  dot.className = 'dot';
  const word = document.createElement('span');
  word.className = 'model-state-word';
  state.append(dot, word);
  line.append(state);
  title.append(line);
  // Reserve one line for disk facts: a completed or failed load can change
  // the wording without moving any row or control under the pointer.
  const download = document.createElement('small');
  download.className = 'model-download';
  title.append(download);
  name.append(title);
  return name;
}

// This gallery's own history of the checkpoint (`gallery_reports.gallery_timing`),
// said in the Speed note only: never a category, a cell's word or a row of
// its own, and labelled as history rather than a measurement.
function modelGalleryTiming(info) {
  const timing = info.gallery_timing;
  if (!timing) return '';
  const seconds = timing.median_ms / 1000;
  const figure = seconds < 10 ? seconds.toFixed(1) : String(Math.round(seconds));
  const steps = `${timing.steps} step${timing.steps === 1 ? '' : 's'}`;
  return `This gallery: ~${figure} s at ${timing.width}×${timing.height}, ${steps} (median of ${timing.images}). `
    + "That is this gallery's history, not a measurement: offload is not recorded per image, "
    + 'and the median keeps a single slow first image from moving the figure.';
}

function modelSpeedNote(info) {
  return [info.speed_note, modelGalleryTiming(info)].filter(Boolean).join(' ');
}

// What else the checkpoint does (`model_info`'s `capabilities_note`: inpaint,
// outpaint, references, LoRA, negative prompt, live preview, Expand), said
// after the Refine note: its cell's title and the radio's description, never
// a column of its own.
function modelRefineNote(info) {
  return [info.refine_note, info.capabilities_note].filter(Boolean).join(' ');
}

function modelNotes(info) {
  return [['Access', info.access_note], ['Memory', info.fit_note], ['Download', info.download_note],
    ['Cache', info.cache_note], ['Refine', modelRefineNote(info)], ['Edit', info.instruction_edit_note],
    ['Size', info.megapixels_note], ['Speed', modelSpeedNote(info)]]
    .filter(([, note]) => note).map(([label, note]) => `${label}: ${note}`).join(' ');
}

function modelDownloadWord(info) {
  return ['complete', 'partial'].includes(info.cache_state) ? info.cache
    : info.cache_state !== 'unknown' && info.download && info.download !== 'Unknown' ? info.download : 'Unknown';
}

// Disk facts change after a load, including one that fetched only some files,
// and the gallery's timing after a render. Write in place so a refresh never
// replaces a row under a resting pointer.
function syncModelDownloadFacts() {
  for (const row of els.modelTable.querySelectorAll('.model-row[data-model]')) {
    const info = modelCatalogueDetails[row.dataset.model] ?? {};
    const badge = row.querySelector('.model-download');
    if (!badge) continue;
    const word = modelDownloadWord(info);
    if (badge.textContent !== word) badge.textContent = word;
    setModelAttribute(badge, 'title', [info.download_note, info.cache_note].filter(Boolean).join(' '));
    setModelAttribute(badge, 'data-cache', info.cache_state || 'unknown');
    const speed = row.querySelector('.model-fact[data-fact="speed"]');
    const speedNote = modelSpeedNote(info);
    if (speed && (speed.title || '') !== speedNote) {
      if (speedNote) speed.title = speedNote;
      else speed.removeAttribute('title');
    }
    const control = row.querySelector('input, .model-toggle');
    const noteId = control?.getAttribute('aria-describedby');
    const notes = noteId ? document.getElementById(noteId) : null;
    const text = modelNotes(info);
    if (notes && notes.textContent !== text) notes.textContent = text;
  }
}

function modelTableRow(entry, { index = 0 } = {}) {
  const id = entry.model_id;
  const canonical = modelCanonicalId(id);
  const browse = modelPickerMode === 'browse';
  if (!browse && modelListRemovedInPlace.has(canonical)) {
    const removed = modelListRemovedInPlace.get(canonical);
    return buildRemovedModelRow(id, removed.label || entry.label, removed.height || 0);
  }
  const info = modelCatalogueDetails[id] ?? {};
  const row = document.createElement('div');
  row.className = 'model-row';
  row.dataset.model = id;
  if (browse) {
    row.setAttribute('role', 'listitem');
    if (id === modelBrowseInspected) row.classList.add('model-row-inspected');
  }
  const choice = document.createElement(browse ? 'div' : 'label');
  choice.className = 'model-row-choice';
  const name = modelNameCell(entry, info, { radio: !browse });
  const speedDetail = [info.speed_summary, info.speed_basis].filter(Boolean).join(' · ');
  // Only a category timed with these options reads at full strength.
  const speed = modelFactCell('Speed', info.speed_label || 'Unmeasured', speedDetail, modelSpeedNote(info),
    { muted: !['Fast', 'Medium', 'Slow'].includes(info.speed_label) });
  speed.dataset.fact = 'speed';
  // Refine's Yes/No carries a mark the column can be scanned by.
  const refine = modelFactCell('Refine', info.refine, '', modelRefineNote(info));
  if (info.refine === 'Yes' || info.refine === 'No') refine.dataset.refine = info.refine.toLowerCase();
  choice.append(
    name,
    modelFactCell('Style', info.style),
    refine,
    modelFactCell('Size', info.megapixels, info.megapixels_label, info.megapixels_note),
    speed,
  );
  row.append(choice);
  if (info.url) {
    const link = document.createElement('a');
    link.className = 'model-link';
    link.href = info.url;
    link.target = '_blank';
    link.rel = 'noopener';
    link.innerHTML = '<svg class="ico ico-sm" aria-hidden="true"><use href="#ico-external"></use></svg>';
    link.title = `Open ${entry.label}'s model page in a new tab`;
    link.setAttribute('aria-label', `${entry.label} model page (opens in a new tab)`);
    row.append(link);
  }
  const action = document.createElement('button');
  action.type = 'button';
  if (browse) {
    action.className = 'ghost tiny model-toggle';
    action.textContent = 'Add';
    action.setAttribute('aria-label', `Include ${entry.label} in your models`);
  } else {
    action.className = 'ghost model-remove';
    action.innerHTML = '<svg class="ico ico-sm" aria-hidden="true"><use href="#ico-close"></use></svg>';
    action.setAttribute('aria-label', `Remove ${entry.label} from your models`);
  }
  row.append(action);
  // The cells' title notes, for a keyboard or a screen reader too: the row's
  // main control (radio in list mode, toggle in browse mode) is described by them.
  const notes = modelNotes(info);
  if (notes) {
    const described = document.createElement('span');
    described.className = 'sr-only';
    described.id = `model-notes-${index}`;
    described.textContent = notes;
    (browse ? action : name.querySelector('input')).setAttribute('aria-describedby', described.id);
    row.append(described);
  }
  return row;
}

function restoreRemovedModelRow(canonicalId, modelId) {
  const existing = [...els.modelTable.querySelectorAll('.model-row.model-row-removed')]
    .find((r) => r.dataset.model === modelId || modelCanonicalId(r.dataset.model) === canonicalId);
  if (!existing) return;
  const entry = modelCatalogueEntries.find((e) => e.model_id === existing.dataset.model);
  if (!entry) return;
  const rows = [...els.modelTable.querySelectorAll('.model-row[data-model]')];
  const index = Math.max(0, rows.indexOf(existing));
  const restored = modelTableRow(entry, { index });
  existing.replaceWith(restored);
  syncModelListControls();
  syncModelRowStates();
  syncModelDownloadFacts();
  syncModelTabStops();
  restored.querySelector('.model-remove')?.focus({ preventScroll: true });
}

// One tab stop for the table's links and remove buttons in list mode, as for
// its radios: the chosen row's (the first row's while none is), and the row
// holding focus until it leaves. In browse mode, every Add/Added button is
// tabbable and only the model-page links rove on the inspected/focused row.
function syncModelTabStops() {
  const rows = [...els.modelTable.querySelectorAll('.model-row[data-model]')];
  const focused = els.modelTable.contains(document.activeElement) ? document.activeElement.closest('.model-row') : null;
  if (modelPickerMode === 'browse') {
    const home = rows.find((row) => row.dataset.model === modelBrowseInspected) ?? rows[0];
    for (const row of rows) {
      const linkStop = row === home || row === focused ? '0' : '-1';
      for (const link of row.querySelectorAll('.model-link')) setModelAttribute(link, 'tabindex', linkStop);
      for (const toggle of row.querySelectorAll('.model-toggle')) setModelAttribute(toggle, 'tabindex', '0');
    }
    return;
  }
  const activeRows = rows.filter((row) => !row.classList.contains('model-row-removed'));
  const home = activeRows.find((row) => row.querySelector('input')?.checked) ?? activeRows[0];
  for (const row of rows) {
    const stop = row === home || row === focused ? '0' : '-1';
    for (const control of row.querySelectorAll('.model-remove, .model-link')) setModelAttribute(control, 'tabindex', stop);
  }
}

const MODEL_ROW_STATES = {
  ready: ['Loaded', 'The server has this checkpoint loaded'],
  loading: ['Loading…', 'The server is loading this checkpoint'],
  error: ['Load failed', "The server's checkpoint; its last load failed"],
  unloaded: ['Current', "The server's checkpoint; not loaded"],
};

// The server's current checkpoint wears its state in its row. Written in
// place, outside the rebuild key: a poll changes one word, never the rows.
function syncModelRowStates() {
  const current = modelRuntimeSettings?.model_id ?? loadedModel;
  const state = MODEL_ROW_STATES[modelState] ? modelState : 'unloaded';
  const [word, title] = MODEL_ROW_STATES[state];
  for (const row of els.modelTable.querySelectorAll('.model-row[data-model]')) {
    if (row.dataset.model !== current) {
      if (row.hasAttribute('data-state')) row.removeAttribute('data-state');
      continue;
    }
    setModelAttribute(row, 'data-state', state);
    const badge = row.querySelector('.model-state');
    if (!badge) continue;
    setModelAttribute(badge, 'title', title);
    setModelAttribute(badge.querySelector('.dot'), 'class', `dot ${state === 'unloaded' ? '' : state}`.trim());
    const text = badge.querySelector('.model-state-word');
    if (text.textContent !== word) text.textContent = word;
  }
}

function modelDisplayedEntries() {
  if (modelPickerMode === 'browse') return modelCatalogueEntries;
  if (els.modelPicker.hidden || !modelTableDisplayed) modelTableDisplayed = new Set(modelEffectiveListSet());
  const want = new Set(modelTableDisplayed);
  const current = modelCurrentCanonicalId();
  if (current) want.add(current);
  if (modelPickerPinnedId) want.add(modelCanonicalId(modelPickerPinnedId));
  if (modelPickerPointAt) want.add(modelCanonicalId(modelPickerPointAt));
  if (modelPickerEditedKeys.has('model_id') && modelChoiceIntent?.canonical
      && !modelListRemovedInPlace.has(modelChoiceIntent.canonical)) {
    want.add(modelChoiceIntent.canonical);
  }
  if (modelOpenSuggestion) {
    const suggested = modelCanonicalId(modelOpenSuggestion);
    if (!modelListRemovedInPlace.has(suggested)) want.add(suggested);
  }
  for (const removedId of modelListRemovedInPlace.keys()) want.add(removedId);
  return modelCatalogueEntries.filter((entry) => want.has(modelCanonicalId(entry.model_id)));
}

function renderModelOptions(wanted) {
  const entries = modelDisplayedEntries();
  // By type, the groups follow the catalogue's order of each Style's first row.
  const sections = [];
  if (modelGroupByType) {
    const styles = new Map();
    for (const entry of entries) {
      const style = modelCatalogueDetails[entry.model_id]?.style || 'Other';
      if (!styles.has(style)) styles.set(style, []);
      styles.get(style).push(entry);
    }
    sections.push(...styles);
  } else {
    sections.push(['', entries]);
  }
  const key = JSON.stringify([
    modelPickerMode, modelGroupByType, entries,
    entries.map((entry) => Object.fromEntries(Object.entries(modelCatalogueDetails[entry.model_id] ?? {})
      // Gallery timing changes after a render; it is written in place too.
      .filter(([name]) => !name.startsWith('cache') && !name.startsWith('download') && name !== 'gallery_timing'))),
  ]);
  if (modelOptionKeys.get(els.modelTable) !== key) {
    // A rebuild (mode change, new loading options, regrouping) keeps keyboard
    // focus on the same model's control: losing it would close the picker.
    // The body holds it on a first opening, before any row exists.
    const focused = els.modelTable.contains(document.activeElement)
      || document.activeElement === els.modelPickerBody ? document.activeElement : null;
    const focusModel = focused?.closest('.model-row')?.dataset.model;
    const focusKind = focused?.classList.contains('model-remove') ? '.model-remove'
      : focused?.classList.contains('model-undo') ? '.model-undo'
      : focused?.classList.contains('model-toggle') ? '.model-toggle'
      : focused?.classList.contains('model-link') ? '.model-link' : 'input';
    const children = [els.modelTableHead];
    let index = 0;
    for (const [label, groupEntries] of sections) {
      if (!groupEntries.length) continue;
      if (label) {
        const heading = document.createElement('div');
        heading.className = 'model-group';
        heading.textContent = label;
        children.push(heading);
      }
      children.push(...groupEntries.map((entry) => modelTableRow(entry, { index: index++ })));
    }
    els.modelTable.replaceChildren(...children);
    modelOptionKeys.set(els.modelTable, key);
    if (modelPickerMode === 'list') chooseModel(wanted);
    if (focused) {
      const row = [...els.modelTable.querySelectorAll('.model-row')].find((r) => r.dataset.model === focusModel);
      const target = row?.querySelector(focusKind)
        ?? (modelPickerMode === 'browse'
          ? row?.querySelector('.model-toggle') ?? els.modelTable.querySelector('.model-toggle')
          : row?.querySelector('input') ?? modelRadios().find((radio) => radio.checked) ?? modelRadios()[0])
        ?? els.modelPickerBody;
      target.focus({ preventScroll: true });
      // A pointer resting on the body keeps its rows where they are.
      if (!els.modelPickerBody.matches(':hover')) revealModelControl(target);
    }
  }
  // A different weight format can expose a different set of model ids. Then
  // no row is chosen, and the actions say to choose one, rather than silently
  // selecting the head of the list.
  if (modelPickerMode === 'list') chooseModel(wanted);
  syncModelListControls();
  syncModelRowStates();
  syncModelDownloadFacts();
  syncModelTabStops();
  applyModelFilter();
}

function syncModelPickerChrome() {
  const browse = modelPickerMode === 'browse';
  els.modelPicker.dataset.mode = modelPickerMode;
  if (els.modelPickerLabel) els.modelPickerLabel.textContent = browse ? 'Add models' : 'Your models';
  if (els.btnModelBrowse) {
    els.btnModelBrowse.hidden = browse;
    els.btnModelBrowse.textContent = 'Add models';
    els.btnModelBrowse.title = 'Browse all supported checkpoints to add or remove models from your list';
  }
  const filter = $('model-filter');
  if (filter) {
    filter.placeholder = browse ? 'Filter all checkpoints…' : 'Filter your models…';
  }
  if (els.modelBrowseActions) els.modelBrowseActions.hidden = !browse;
  setModelAttribute(els.modelTable, 'role', browse ? 'list' : 'radiogroup');
}

function setModelPickerMode(mode, { focus = true } = {}) {
  if (mode !== 'list' && mode !== 'browse') return;
  if (mode === modelPickerMode) return;
  const filter = $('model-filter');
  if (filter && filter.value) filter.value = '';
  modelPressReason = null;
  if (mode === 'browse') {
    modelListDraftChoice = modelChoice() || modelRuntimeSettings?.model_id || loadedModel || '';
    modelBrowseInspected = modelListDraftChoice;
    modelLastAddedId = null;
    modelListRemovedInPlace.clear();
    modelPickerMode = 'browse';
    syncModelPickerChrome();
    if (modelCatalogueLoaded) renderModelOptions(modelListDraftChoice);
    syncModelSwitch();
    requestAnimationFrame(refitModelShots);
    if (focus) {
      const target = isPhone()
        ? (els.modelTable.querySelector('.model-toggle') ?? els.modelPickerBody)
        : (filter ?? els.modelTable.querySelector('.model-toggle') ?? els.modelPickerBody);
      target.focus({ preventScroll: true });
    }
    return;
  }
  // Returning from Add models to Your models.
  modelPickerMode = 'list';
  modelTableDisplayed = new Set(modelEffectiveListSet());
  const effective = modelEffectiveListSet();
  let targetChoice = modelListDraftChoice || modelRuntimeSettings?.model_id || loadedModel || '';
  const pinnedCanonical = modelPickerPinnedId ? modelCanonicalId(modelPickerPinnedId) : '';
  if (targetChoice && !effective.has(modelCanonicalId(targetChoice))
      && modelCanonicalId(targetChoice) !== pinnedCanonical) {
    targetChoice = modelRuntimeSettings?.model_id ?? loadedModel ?? '';
    modelPickerEditedKeys.delete('model_id');
    if (modelPickerSuggested && !effective.has(modelCanonicalId(modelPickerSuggested))) {
      modelPickerSuggested = null;
    }
    rememberModelChoice(targetChoice);
  }
  syncModelPickerChrome();
  if (modelCatalogueLoaded) renderModelOptions(targetChoice);
  syncModelSwitch();
  requestAnimationFrame(refitModelShots);
  if (focus) {
    const checked = modelRadios().find((radio) => radio.checked) ?? modelRadios()[0] ?? els.modelPickerBody;
    checked.focus({ preventScroll: true });
    const revealRow = modelLastAddedId
      ? [...els.modelTable.querySelectorAll('.model-row[data-model]')].find((r) => r.dataset.model === modelLastAddedId)
      : null;
    revealModelControl(revealRow ?? checked);
  }
  modelLastAddedId = null;
}

function modelChangeHold() {
  return modelSwitchSending || modelSwitching ? 'Wait for the model settings change to finish' : '';
}

// A press the change holds says so as a note in its slot, and the words go
// once the change ends (`clearModelChangeHolds`, from syncSubmitButtons), as
// the offline ones do: Generate's stayed in red after the switch finished.
const modelHoldNotes = new Map();
function sayModelChangeHold(slot = els.error) {
  const said = `${modelChangeHold()}.`;
  showError(said, true, { slot });
  modelHoldNotes.set(slot, said);
}

function clearModelChangeHolds() {
  if (modelChangeHold()) return;
  for (const [slot, said] of modelHoldNotes) {
    if (slot.textContent === said) showError('', false, { slot, mirror: false });
    if (els.lbError.textContent === said) { els.lbError.hidden = true; els.lbError.textContent = ''; }
  }
  modelHoldNotes.clear();
}

function modelPickerSettings() {
  return {
    model_id: modelChoice(),
    quantization: els.modelQuantization.value,
    offload: els.modelOffload.value,
    format: els.modelFormat.value || undefined,
    load_on_startup: els.modelLoadOnStartup.checked,
    compilation: els.modelCompilation.value,
    attention: els.modelAttention.value,
    execution: loaderExecution(els.modelCompilation.value, els.modelAttention.value),
  };
}

function modelLoaderChanged() {
  const selected = modelPickerSettings();
  return !modelRuntimeSettings || ['model_id', 'quantization', 'offload', 'compilation', 'attention'].some((key) => selected[key] !== modelRuntimeSettings[key])
    || (selected.quantization === 'nunchaku' && selected.format !== modelRuntimeSettings.format);
}

function modelRuntimeIdentity(settings) {
  return settings ? `${settings.model_id}|${modelCatalogueKey(settings)}` : '';
}

function modelCatalogueKey(selected) {
  return `${selected.quantization}|${selected.quantization === 'nunchaku' ? selected.format : ''}|${selected.offload}|${selected.compilation || ''}|${selected.attention || ''}`;
}

// Work in this page a switch waits for; the picker never opens by itself
// over it either.
function modelWorkHold() {
  return modelChangeHold()
    || (submitting ? 'Wait for the job submission to finish' : '')
    || (busy || queuedIds.length ? 'A job is queued or running; switch once the image queue finishes' : '')
    || (elsewhereBusy ? 'A job started in another tab or window is running; switch once it ends' : '')
    || (expandingPrompt ? 'Wait for prompt expansion to finish' : '')
    || (critiquing ? 'Wait for the critic to finish' : '')
    || (assistantRun ? 'Wait for the prompt assistant to finish' : '')
    || (cardHolder ? 'Wait for the current GPU work to finish' : '');
}

// The last request failed and none has succeeded since, its retry included.
function modelCatalogueFailed() {
  return !modelCatalogueLoaded && modelCatalogueFailedAt > 0;
}

// The chosen checkpoint's loader options its card trial never measured (the
// server's `loader_holds`, which only the editor's row has), by list and value.
function modelLoaderHolds() {
  return modelCatalogueDetails[modelChoice()]?.loader_holds ?? {};
}

// Why the quantization or offload chosen is held for the chosen checkpoint,
// in the server's words, or ''.
function modelOptionHold() {
  const holds = modelLoaderHolds();
  const why = holds.quantization?.[els.modelQuantization.value] || holds.offload?.[els.modelOffload.value] || '';
  return why.replace(/\.$/, '');
}

// Each held option is `aria-disabled` with its reason as its title, so the
// list says it before a pick; the pick is still made, and the actions hold
// with the same words (`modelSwitchHold`). Written in place, every sync.
function syncModelOptionHolds() {
  const holds = modelLoaderHolds();
  for (const [select, key] of [[els.modelQuantization, 'quantization'], [els.modelOffload, 'offload']]) {
    for (const option of select.options) {
      const why = holds[key]?.[option.value] || '';
      if (why) setModelAttribute(option, 'aria-disabled', 'true');
      else if (option.hasAttribute('aria-disabled')) option.removeAttribute('aria-disabled');
      const title = why || option.dataset.description || option.textContent;
      if (option.title !== title) option.title = title;
    }
  }
}

function modelSwitchHold({ load = true } = {}) {
  return serverOffline ? 'The server is not answering'
    : modelWorkHold()
    || (modelState === 'loading' ? 'The weights are still loading' : '')
    || (modelCatalogueFailed() ? (modelCatalogueMaintenance ? 'Wait for the gallery bundle operation to finish'
      : 'The checkpoint list could not be loaded; retrying') : '')
    || (!modelCatalogueLoaded || modelCataloguePending ? 'The checkpoint list is still loading' : '')
    || (!modelChoice() ? 'Choose a checkpoint compatible with these settings' : '')
    || modelOptionHold()
    || executionConfigurationHold()
    || (load ? executionPickerUnavailable() : '')
    || (load && !modelLoaderChanged() && modelState === 'ready' ? 'These model settings are already loaded; use Apply & save to remember them' : '');
}

function modelOptionLabel(select, value) {
  return [...select.options].find((option) => option.value === value)?.textContent || value || '';
}

// The server's checkpoint and loading options, as the note names them.
function modelRuntimeLabel() {
  const current = modelRuntimeSettings;
  return [modelLabel(current.model_id), modelOptionLabel(els.modelQuantization, current.quantization),
    ...(current.quantization === 'nunchaku' ? [modelOptionLabel(els.modelFormat, current.format)] : []),
    modelOptionLabel(els.modelOffload, current.offload),
    ...(current.execution ? [modelOptionLabel(els.modelCompilation, current.compilation),
      modelOptionLabel(els.modelAttention, current.attention)] : [])].filter(Boolean).join(' · ');
}

// Edits that differ from the server's settings, which Revert puts back.
function modelPickerUnsaved() {
  return modelPickerEditedKeys.size > 0 && !!modelRuntimeSettings
    && (!!invalidLoaderDraftReason() || modelLoaderChanged() || els.modelLoadOnStartup.checked !== modelRuntimeSettings.load_on_startup);
}

const MODEL_PREFERENCE_NAMES = {
  model_id: 'checkpoint', quantization: 'quantization', offload: 'offload', load_on_startup: 'startup load',
  execution: 'performance configuration',
};

function joinWords(words) {
  return words.length < 2 ? words.join('') : `${words.slice(0, -1).join(', ')} and ${words.at(-1)}`;
}

// The server's record of what this start's flags or environment set aside,
// as a sentence: a saved choice does not apply at a start like this one.
function modelOverridesSentence() {
  const entries = Object.entries(modelStartupOverrides ?? {}).filter(([key]) => MODEL_PREFERENCE_NAMES[key]);
  if (!entries.length) return '';
  const sources = [...new Set(entries.map(([, source]) => source))];
  if (sources.includes('--defaults')) {
    return 'This server was started with --defaults, which ignores saved settings; they apply at a start without it.';
  }
  const names = Object.keys(MODEL_PREFERENCE_NAMES).filter((key) => entries.some(([k]) => k === key));
  const model = entries.find(([key]) => key === 'model_id')?.[1];
  return `This server was started with ${joinWords(sources)}, which ${sources.length > 1 ? 'override' : 'overrides'} `
    + `the saved ${joinWords(names.map((key) => MODEL_PREFERENCE_NAMES[key]))} at a start like this one`
    + (model ? `; when ${model} names another checkpoint, its saved loading options are set aside too.` : '.');
}

// What an accepted press did, by name, with the startup choice.
function modelSavedMessage(selected, before, { load, wasReady, startup }) {
  if (selected.execution) {
    return 'Performance configuration saved. It is unavailable in this build; Load and rendering remain held. '
      + 'Choose Eager and Native to load and render.';
  }
  const name = modelLabel(selected.model_id);
  const changed = !before || ['model_id', 'quantization', 'offload'].some((key) => selected[key] !== before[key])
    || (selected.quantization === 'nunchaku' && selected.format !== before.format);
  // A load of the same settings is the state line's to follow.
  const done = load && changed ? `Switched to ${name}; settings saved.`
    : !changed ? `Settings saved.${wasReady && !load ? ` ${name} stays loaded.` : ''}`
    : `Settings saved; ${wasReady ? `${modelLabel(before.model_id)} was unloaded. ${name}` : name} loads on Load, Switch & load or Generate.`;
  return [done, startup ? 'They will load automatically on startup.' : 'Next startup will wait for you to load or generate.',
    modelOverridesSentence()].filter(Boolean).join(' ');
}

// The note: what went wrong or what a press did, then the server's state or
// the unsaved edits (with Revert). Holds stay in the actions' titles until
// one is pressed.
function modelPickerNote() {
  const runtime = modelRuntimeSettings?.model_id ?? loadedModel;
  const current = modelLabel(runtime);
  const lead = modelSwitchError || (modelPressReason ? `${modelPressReason.why}.` : '')
    || modelServerSwitchError
    || (modelState === 'error' && modelLoadDetail ? `Couldn't load ${current}: ${modelLoadDetail}` : '')
    || modelListMessage || modelPickerMessage || executionLoadHold() || '';
  if (modelPickerMode === 'browse') {
    const inspected = modelInspectedId();
    const fitNote = modelCatalogueDetails[inspected]?.fit_note;
    const fit = fitNote ? `${modelLabel(inspected)}: ${fitNote}` : '';
    const guidance = 'Choose models to keep in your list. Removing a model keeps its downloaded files on disk.';
    return { text: [lead, fit, guidance].filter(Boolean).join(' '), unsaved: false };
  }
  const chosen = modelChoice();
  const info = modelCatalogueDetails[modelState === 'loading' ? runtime : chosen] ?? {};
  const firstLoad = info.cache_state === 'complete' ? info.cache_note
    : info.download && info.download !== 'Unknown'
      ? `Full download reference: ${info.download}. ${info.cache_note || ''} Loading into memory takes additional time.`
      : 'Download size and cache completeness are unknown. Missing weights download before loading into memory.';
  const unsaved = modelState !== 'loading' && modelPickerUnsaved();
  const unavailable = executionPickerUnavailable();
  const state = modelState === 'loading' ? `Loading ${current}… ${firstLoad}`
    : unsaved ? `Unsaved changes. ${modelState === 'ready' ? 'Loaded' : "Server's choice"}: ${modelRuntimeLabel()}.`
      + (unavailable ? ` ${unavailable}` : modelLoaderChanged() ? ` ${firstLoad}` : '')
    : lead || modelState === 'error' ? ''
    : modelState === 'ready' ? `${current} is loaded.`
    : `${current} is not loaded. ${firstLoad}`;
  // A chosen build larger than the card says so before Switch & load is
  // pressed, not only in its row's title.
  const fitNote = modelCatalogueDetails[chosen]?.fit_note;
  const fit = fitNote ? `${modelLabel(chosen)}: ${fitNote}` : '';
  const bytes = modelCatalogueDetails[chosen]?.download_bytes;
  const free = modelDownload?.cache_free_bytes;
  const cached = chosen === runtime ? modelDownload?.downloaded_bytes : 0;
  const missing = modelCatalogueDetails[chosen]?.cache_state === 'complete' ? 0
    : Number.isFinite(bytes) ? Math.max(0, bytes - (Number.isFinite(cached) ? cached : 0)) : null;
  const space = Number.isFinite(free) && missing !== null && missing > free
    ? `Cache drive: ${humanBytes(free)} free; this download may need about ${humanBytes(missing)} more. Free space there before loading; other apps may share this cache.` : '';
  // First, on the automatic opening: the finish that saves.
  const offer = modelPickerOffered && !lead && ['unloaded', 'error'].includes(modelState)
    ? 'Switch & load saves this choice for the next start; closing the panel saves nothing.'
    : '';
  // Then why that opening chose an open row over the server's gated default:
  // only while the server still names that row (the same default unchosen,
  // still no sign-in), so a revision elsewhere or a token never leaves it.
  const suggested = offer && modelPickerSuggested && chosen === modelPickerSuggested
      && modelOpenSuggestion === chosen
    ? `No Hugging Face sign-in was found and ${current} needs one, so the open ${modelLabel(chosen)} is chosen.`
    : '';
  return { text: [offer, suggested, lead, fit, space, state, modelExecutionNote()].filter(Boolean).join(' '), unsaved };
}

function syncModelSwitch() {
  // A refusal goes once its action's reason changes.
  if (modelPressReason && modelPressReason.load !== null
      && modelSwitchHold({ load: modelPressReason.load }) !== modelPressReason.why) {
    modelPressReason = null;
  }
  const why = modelSwitchHold();
  const saveWhy = modelSwitchHold({ load: false });
  const configuration = !!modelPickerSettings().execution;
  els.modelSave.textContent = configuration ? 'Save configuration' : 'Apply & save';
  const switchWords = modelPickerOffered && modelChoice()
    ? `Switch & load ${modelLabel(modelChoice())}` : 'Switch & load';
  if (els.modelSwitch.textContent !== switchWords) els.modelSwitch.textContent = switchWords;
  syncExecutionControls();
  syncModelListControls();
  syncModelRowStates();
  syncModelTabStops();
  // Every poll runs this more than once; write only what changed.
  setModelAttribute(els.modelSwitch, 'aria-disabled', String(!!why));
  setModelAttribute(els.modelSwitch, 'title', why || 'Remember these settings and load the selected checkpoint');
  // Apply & save releases a loaded model whose settings it changes.
  const unloads = modelState === 'ready' && !!modelRuntimeSettings && modelChoice() !== '' && modelLoaderChanged();
  const current = modelLabel(modelRuntimeSettings?.model_id ?? loadedModel);
  setModelAttribute(els.modelSave, 'aria-disabled', String(!!saveWhy));
  setModelAttribute(els.modelSave, 'title', saveWhy || (configuration
    ? 'Save this unavailable configuration without loading; changed loaded weights will be unloaded'
    : unloads
    ? `Save and unload ${current} now; ${modelLabel(modelChoice())} loads on Load, Switch & load or Generate`
    : 'Remember these settings without starting a new load'));
  const help = configuration
    ? 'Save configuration remembers these choices without loading. This experimental configuration cannot load or render in this build.'
    : unloads
    ? `Apply & save saves these settings and unloads ${current} now; Switch & load loads ${modelLabel(modelChoice())} now.`
    : 'Apply & save saves these settings without loading them; Switch & load loads them now.';
  if (els.modelPickerHelp.textContent !== help) els.modelPickerHelp.textContent = help;
  // A list that could not be fetched stays, dimmed, rather than moving rows.
  const stale = modelCatalogueFailed();
  if (els.modelTable.classList.contains('model-table-stale') !== stale) els.modelTable.classList.toggle('model-table-stale', stale);
  setModelAttribute(els.modelTable, 'aria-busy', String(stale));
  // Refused by a gallery bundle operation: its reason in the table's place,
  // never an empty or dimmed list with no word on why (UI#53).
  const held = stale && modelCatalogueMaintenance;
  const heldText = held
    ? `${GALLERY_MAINTENANCE_WORDS}, so the checkpoint list cannot be read now. It is read again when the operation ends.` : '';
  if (held && !els.modelTable.hidden) {
    // The reason keeps the shown table's height, so nothing below it (the On
    // disk fold) moves under the pointer as the hold begins, or as the same
    // list comes back when it ends; and a focused row hands its focus to the
    // picker's body rather than dropping it to the page.
    const height = els.modelTable.offsetHeight;
    els.modelTableHeld.style.minHeight = height ? `${height}px` : '';
    if (els.modelTable.contains(document.activeElement)) els.modelPickerBody.focus({ preventScroll: true });
  } else if (!held && els.modelTableHeld.style.minHeight) els.modelTableHeld.style.minHeight = '';
  if (els.modelTableHeld.textContent !== heldText) els.modelTableHeld.textContent = heldText;
  if (els.modelTableHeld.hidden !== !held) els.modelTableHeld.hidden = !held;
  if (els.modelTable.hidden !== held) els.modelTable.hidden = held;
  const formatHidden = els.modelQuantization.value !== 'nunchaku';
  if (els.modelFormatField.hidden !== formatHidden) els.modelFormatField.hidden = formatHidden;
  syncModelOptionHolds();
  for (const select of [els.modelQuantization, els.modelOffload, els.modelFormat]) {
    const option = select.selectedOptions[0];
    setModelAttribute(select, 'title', option?.title || option?.dataset.description || option?.textContent || '');
  }
  for (const [select, help] of [[els.modelQuantization, els.modelQuantizationHelp], [els.modelOffload, els.modelOffloadHelp]]) {
    const text = select.selectedOptions[0]?.dataset.description || '';
    if (help.textContent !== text) help.textContent = text;
  }
  // Which card each Nunchaku format is for, all at once: the choice is the
  // GPU generation's, not a trade-off one option's text explains.
  const formats = [...els.modelFormat.options]
    .map((option) => `${option.textContent}: ${option.dataset.description || option.textContent}`).join('; ');
  if (els.modelFormatHelp.textContent !== formats) els.modelFormatHelp.textContent = formats;
  syncModelLoaderDisclosure();
  if (!els.modelPicker.hidden) {
    const { text, unsaved } = modelPickerNote();
    const chosen = modelChoice();
    const inspected = modelInspectedId();
    const info = modelCatalogueDetails[inspected];
    const facts = $('model-capabilities-text');
    renderModelCapabilities(facts, inspected, info, { stale, pending: modelCataloguePending });
    const continueReady = canContinueToPrompt(chosen, unsaved);
    const continueLabel = continueReady ? 'Continue to prompt' : 'Close Models';
    const close = $('btn-model-continue');
    if (close.textContent !== continueLabel) close.textContent = continueLabel;
    close.classList.remove('primary');
    close.classList.add('ghost', 'btn-quiet');
    els.modelSwitch.classList.add('primary');
    els.modelSwitch.classList.remove('ghost');
    if (els.modelPickerNoteText.textContent !== text) els.modelPickerNoteText.textContent = text;
    const noteBody = els.modelPickerNote.querySelector('.model-picker-note-body') ?? els.modelPickerNote;
    let progress = els.modelPickerNote.querySelector('.model-download-progress');
    if (!progress) {
      progress = document.createElement('span');
      progress.className = 'model-download-progress';
      progress.setAttribute('aria-hidden', 'true');
      noteBody.append(progress);
    }
    const loading = modelState === 'loading'
      ? [modelDownloadAmount(), modelLoadClock()].filter(Boolean).join(' · ') : '';
    progress.textContent = loading ? ` ${loading}` : '';
    setModelAttribute(els.modelPickerNote, 'title', modelExecutionNote());
    if (els.modelRevert.hidden === unsaved) els.modelRevert.hidden = !unsaved;
  }
  // The strip follows the chosen row (a no-op while it already shows it).
  syncModelShots();
}

// Revert puts the server's settings back in every field. The focus, which
// the hidden button gives up, goes to the chosen row.
function revertModelPicker() {
  modelPromptAfterSave = null;
  forgetExecutionDraft(modelPickerSettings(), { revert: true });
  // The page's choice is gone; a later click on that row is the user's own.
  modelPickerSuggested = null;
  modelPickerEditedKeys.clear();
  modelPressReason = null;
  applyModelSettings(true);
  syncModelSwitch();
  const target = modelRadios().find((radio) => radio.checked) ?? els.modelPickerBody;
  target.focus({ preventScroll: true });
  revealModelControl(target);
}

function modelPickerEdited(key, { catalogue = false } = {}) {
  modelPromptAfterSave = null;
  // A choice made in the picker outranks an Open Models… still waiting on
  // its catalogue, which would otherwise choose its row over this one.
  modelPickerPointAt = null;
  modelPickerEditedKeys.add(key);
  if (key === 'compilation' || key === 'attention') {
    acceptLoaderChoice(key);
    rememberExecutionDraft();
  }
  if (key === 'model_id') rememberModelChoice(modelChoice());
  if (modelPressReason?.load === null) modelPressReason = null;
  modelSwitchError = null;
  modelPickerMessage = null;
  syncModelSwitch();
  if (catalogue) void refreshModelCatalogue();
}

// The unsaved edits a revision from elsewhere retires, in words: the edited
// checkpoint by name, else the loader edits; none that the new settings match.
function modelDroppedEdits() {
  const selected = modelPickerSettings();
  const lost = [...modelPickerEditedKeys].filter((key) => !['compilation', 'attention'].includes(key) && key in selected
    && selected[key] !== modelRuntimeSettings[key]);
  if (!lost.length) return '';
  return lost.includes('model_id') && selected.model_id
    ? `your unsaved choice (${modelLabel(selected.model_id)}) was dropped`
    : 'your unsaved changes were dropped';
}

// Polls update the current settings without erasing unsubmitted picker edits.
// A changed server revision retires those edits along with the old checkpoint.
function receiveModelSettings(status, { reset = false } = {}) {
  const previous = modelRuntimeSettings;
  modelRuntimeSettings = {
    model_id: status.model_id ?? loadedModel,
    quantization: status.quantization ?? modelRuntimeSettings?.quantization,
    offload: status.offload ?? modelRuntimeSettings?.offload,
    format: status.format ?? modelRuntimeSettings?.format,
    load_on_startup: status.load_on_startup ?? modelRuntimeSettings?.load_on_startup ?? false,
    compilation: status.execution?.compilation ?? '',
    attention: status.execution?.attention_backend ?? '',
    execution: loaderExecution(status.execution?.compilation, status.execution?.attention_backend),
  };
  if (status.startup_overrides) modelStartupOverrides = status.startup_overrides;
  modelOpenSuggestion = typeof status.open_model_suggestion === 'string' ? status.open_model_suggestion : null;
  if (typeof status.cache_revision === 'number') modelCacheRevision = status.cache_revision;
  // A new failure takes the place of an outcome that said all went well.
  const failed = status.state === 'error' ? status.detail ?? null : null;
  const switchError = status.switch_error ?? null;
  if ((failed && failed !== modelLoadDetail) || (switchError && switchError !== modelServerSwitchError)) {
    modelPickerMessage = null;
    modelOwnSwitch = null;
  }
  modelLoadDetail = failed;
  modelServerSwitchError = switchError;
  if (!modelSwitchSending && previous && previous.load_on_startup !== modelRuntimeSettings.load_on_startup) {
    modelPickerMessage = null;
  }
  if (reset) {
    // The controls still hold the edits a change made elsewhere retires.
    const dropped = modelDroppedEdits();
    // A preselection the revision retired is no longer the page's choice.
    modelPickerSuggested = null;
    // The revision this page's own switch made keeps the note saying so.
    const own = modelOwnSwitch && modelRuntimeIdentity(modelOwnSwitch) === modelRuntimeIdentity(modelRuntimeSettings);
    // This page's switch retires only the edits it actually saved. Another
    // tab's selection retires local checkpoint/loader choices as before.
    const draft = modelPickerSettings();
    for (const key of modelPickerEditedKeys) {
      if (own ? draft[key] === modelOwnSwitch[key] : !['compilation', 'attention'].includes(key)) {
        modelPickerEditedKeys.delete(key);
      }
    }
    // Otherwise an unsaved choice went without a word (review, 2026-10-12).
    if (!own) {
      modelPickerMessage = dropped
        ? `${modelLabel(modelRuntimeSettings.model_id)} was selected in another tab or window; ${dropped}.`
          + (modelPickerEditedKeys.size ? ' Your unsaved performance choices were kept.' : '')
        : modelPickerEditedKeys.size ? 'The server selection changed; your unsaved performance choices were kept.' : null;
    }
    modelOwnSwitch = null;
  }
  if (!modelCatalogueLoaded && !modelCataloguePending && !els.modelPicker.hidden && !modelCatalogueMaintenance
      && Date.now() - modelCatalogueFailedAt > 10000) {
    // A failed list retries while the picker is open: a timed read, never use.
    void refreshModelCatalogue({ polled: true });
  }
  if (modelCatalogueLoaded && !modelCataloguePending && !els.modelPicker.hidden
      && modelCacheRevision !== null && modelCatalogueCacheRevision !== modelCacheRevision) {
    void refreshModelCacheFacts();
  }
  retryModelShots();
  applyModelSettings(reset);
}

// Show the server's settings in every field the user has not edited. Only
// fields that changed since the last apply are written, so an unchanged poll
// leaves the controls alone. An open list keeps its own value until it closes; the other
// controls take theirs at once, so a pick made in that list still sits on the
// server's new loading options.
function applyModelSettings(reset) {
  if (!modelCatalogueLoaded) return;
  const edited = (key) => modelPickerEditedKeys.has(key);
  const selected = modelRuntimeSettings;
  const applied = modelPickerAppliedSettings;
  if (!edited('model_id') && (reset || !applied || applied.model_id !== selected.model_id)) {
    chooseModel(selected.model_id);
    rememberModelChoice(selected.model_id);
  }
  let held = false;
  for (const [control, key] of [
    [els.modelQuantization, 'quantization'], [els.modelOffload, 'offload'], [els.modelFormat, 'format'],
    [els.modelCompilation, 'compilation'], [els.modelAttention, 'attention'],
  ]) {
    if (edited(key) || (!reset && applied && applied[key] === selected[key])) continue;
    if (modelListOpen() && control.matches(':open')) held = true;
    else selectModelValue(control, selected[key] ?? '');
  }
  if (held && !modelPickerDeferredReset) {
    // On close, unless the user picked from that list, the held value lands.
    modelPickerDeferredReset = true;
    void whenModelListsClosed().then(() => {
      modelPickerDeferredReset = null;
      applyModelSettings(true);
      syncModelSwitch();
    });
  }
  if (!edited('load_on_startup') && (reset || !applied || applied.load_on_startup !== selected.load_on_startup)) {
    els.modelLoadOnStartup.checked = selected.load_on_startup;
  }
  modelPickerAppliedSettings = { ...selected };
  // Keep edited values, while validating their pair with any unedited loader
  // fields another tab changed. A retained draft is not a retained capability.
  const draft = ['quantization', 'offload', 'format', 'compilation', 'attention'].some(edited);
  const wanted = draft ? modelPickerSettings() : selected;
  const wantedKind = modelCatalogueKey(wanted);
  const wantedRequested = `${wantedKind}|${selected.model_id}`;
  // An unchanged poll must not abort and restart an identical in-flight
  // catalogue fetch (which otherwise loops every 3 s on a slow scan).
  const pendingMatches = modelCataloguePending
    && modelCataloguePendingRuntime === modelRuntimeIdentity(selected)
    && modelCataloguePendingKind === wantedKind
    && (Boolean(modelChoice()) || modelCataloguePendingRequested === wantedRequested);
  // A runtime id missing from its own catalogue (an off-catalogue launch id
  // under other loading options) is asked for once, not on every poll.
  if (!pendingMatches && (modelCatalogueKind !== wantedKind
      || (!modelChoice() && modelCatalogueRequested !== `${modelCatalogueKind}|${selected.model_id}`))) {
    void refreshModelCatalogue({ current: !draft });
  }
}

// The first usable status decides once. A later unload or recovery must not
// reopen a picker the user dismissed, and an automatic open never takes the caret.
function offerModelPicker(status) {
  if (modelPickerStartupSeen) return;
  modelPickerStartupSeen = true;
  if (!['unloaded', 'error'].includes(status.state) || modelWorkHold() || status.active_jobs?.length) return;
  showModelPicker(true, { focus: false, offered: true });
}

function canContinueToPrompt(chosen = modelChoice(), unsaved = modelPickerUnsaved()) {
  return (modelState === 'ready' || (modelState === 'unloaded' && !modelPickerOffered))
    && chosen === loadedModel && !modelChangeHold() && !executionLoadHold() && !textToImageReason && !unsaved;
}

function leaveModelPicker() {
  const toPrompt = canContinueToPrompt();
  showModelPicker(false);
  if (toPrompt) {
    showCreateView();
    els.prompt.focus({ preventScroll: true });
  }
}

function finishModelSaveHandoff() {
  if (!modelPromptAfterSave || modelSwitchSending || modelSwitching) return;
  const { selected, previousRevision } = modelPromptAfterSave;
  // A status read begun during the POST can deliver the old, idle selection
  // after the accepted switch. Changing checkpoints advances the revision.
  if (modelRevision === previousRevision && !modelServerSwitchError) return;
  modelPromptAfterSave = null;
  if (els.modelPicker.hidden || modelServerSwitchError || !canContinueToPrompt()
      || modelRuntimeIdentity(selected) !== modelRuntimeIdentity(modelRuntimeSettings)) return;
  leaveModelPicker();
  if (modelPickerMessage) showError(modelPickerMessage, true);
}

function focusModelChoice() {
  const target = modelRadios().find((radio) => radio.checked) ?? modelRadios()[0] ?? els.modelPickerBody;
  target.focus({ preventScroll: true });
  revealModelControl(target);
}

function showModelPicker(on, { focus = true, offered = false } = {}) {
  modelPromptAfterSave = null;
  modelPickerStartupSeen = true;
  modelPickerOffered = on && offered;
  modelPickerPointAt = null;
  modelPickerPinnedId = null;
  modelLastAddedId = null;
  modelListRemovedInPlace.clear();
  modelPickerMode = 'list';
  syncModelPickerChrome();
  els.modelPicker.hidden = !on;
  els.models.setAttribute('aria-expanded', String(on));
  if (on) {
    ensureModelFilter();
    if (modelPickerMessage && els.error.textContent === modelPickerMessage) showError('');
    // An opening starts from the state, not an earlier press's words.
    modelPressReason = null;
    modelPickerMessage = null;
    // Each opening snapshots the gallery's model list and grouping as they are now.
    modelTableDisplayed = new Set(modelEffectiveListSet());
    restoreModelGrouping();
    syncModelListOffer();
    // Another device's list changes since the last read show in place.
    void refreshModelList();
    if (modelCatalogueLoaded) renderModelOptions(modelChoice() || modelRuntimeSettings?.model_id);
    syncModelSwitch();
    syncModelLoaderDisclosure({ opening: true });
    syncPerformanceDisclosure({ opening: true });
    modelPerformanceOpening = true;
    // The chosen row's images as they are now, in place of the last opening's.
    syncModelShots({ fresh: true });
    void refreshModelCatalogue();
    if (focus) focusModelChoice();
    else if (offered) {
      revealModelControl(modelRadios().find((radio) => radio.checked));
    }
  } else {
    modelPerformanceOpening = false;
    const filter = $('model-filter');
    if (filter && filter.value) {
      filter.value = '';
      applyModelFilter();
    }
    stopModelShots();
    if (focus && els.modelPicker.contains(document.activeElement)) els.models.focus({ preventScroll: true });
  }
}

// The automatic opening's first catalogue: with no sign-in the server names an
// open checkpoint for its gated default, chosen here as a click on its row
// would be (unsaved; Revert puts the default back). Never with a choice
// already made or focused; only the picker's own scroller moves to the choice.
function suggestOpenModel() {
  if (modelSuggestionTried || !modelPickerOffered || !modelCatalogueLoaded || modelCataloguePending) return;
  modelSuggestionTried = true;
  const id = modelOpenSuggestion;
  // A signed-in or explicitly selected checkpoint also needs its selected
  // row in view when the first catalogue arrived after the automatic open.
  revealModelControl(modelRadios().find((radio) => radio.checked));
  if (!id || els.modelPicker.hidden || modelPickerEditedKeys.has('model_id') || !modelRuntimeSettings
      || modelChoice() !== modelRuntimeSettings.model_id) return;
  if (!modelRadios().some((radio) => radio.value === id)) return;
  chooseModel(id);
  modelPickerEdited('model_id');
  modelPickerSuggested = id;
  syncModelSwitch();
  revealModelControl(modelRadios().find((radio) => radio.checked));
}

// A dialog's Open Models… for the one checkpoint it needs: the picker opens
// with that row chosen, focused and in view - an unsaved choice, as a click
// on it is - and switches nothing. Once the opening's catalogue has answered;
// a list without the row leaves the choice as it was.
function showModelPickerAt(modelId) {
  showModelPicker(true);
  modelPickerPinnedId = modelId;
  modelPickerPointAt = modelId;
  if (modelCatalogueLoaded) renderModelOptions(modelChoice() || modelRuntimeSettings?.model_id);
  pointModelPicker();
}

function pointModelPicker() {
  const id = modelPickerPointAt;
  if (!id || !modelCatalogueLoaded || modelCataloguePending) return;
  modelPickerPointAt = null;
  if (els.modelPicker.hidden) return;
  const radio = modelRadios().find((r) => r.value === id);
  if (!radio) return;
  if (!radio.checked) {
    chooseModel(id);
    modelPickerEdited('model_id');
  }
  radio.focus({ preventScroll: true });
  revealModelControl(radio);
}

// A completed load changes disk facts, not the available checkpoints. Refresh
// only these fields, without holding Switch or rewriting draft loader options.
async function refreshModelCacheFacts() {
  if (modelCacheFactsPending) return;
  modelCacheFactsPending = true;
  const epoch = modelCatalogueEpoch;
  const [quantization, format, offload] = modelCatalogueKind.split('|');
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries({ quantization, format, offload })) {
    if (value) query.set(key, value);
  }
  try {
    // Asked by a status poll, and again at every poll after a failure: the
    // page's own timer, never someone using it (POLL_HEADER).
    const body = await api(`/api/models${query.size ? `?${query}` : ''}`, polledRead());
    if (epoch !== modelCatalogueEpoch) return;
    for (const entry of modelCatalogueEntries) {
      const info = body.details?.[entry.model_id];
      if (!info) continue;
      const facts = Object.fromEntries(Object.entries(info)
        .filter(([key]) => key.startsWith('cache') || key.startsWith('download')));
      modelCatalogueDetails[entry.model_id] = { ...modelCatalogueDetails[entry.model_id], ...facts };
    }
    modelCatalogueCacheRevision = body.cache_revision ?? modelCacheRevision;
    syncModelDownloadFacts();
    syncModelSwitch();
  } catch { /* Keep the checked facts; a later status poll retries. */ }
  finally { modelCacheFactsPending = false; }
}

async function refreshModelCatalogue({ current = false, polled = false } = {}) {
  const epoch = ++modelCatalogueEpoch;
  modelCataloguePending = true;
  // A failed catalogue request must not make its retry use the old runtime
  // quantization while the controls still show the user's edited choice.
  const selected = { ...(!els.modelQuantization.options.length || current ? modelRuntimeSettings : modelPickerSettings()) };
  // The runtime this request was asked under. A status that changes it while
  // the request is in flight can find the catalogue already of its new kind
  // and ask for none, so this reply would put the old loader back in the
  // picker - the runtime's own, or a draft's unedited fields taken from it.
  const runtimeAsked = modelRuntimeIdentity(modelRuntimeSettings);
  for (const [key, control] of [['compilation', els.modelCompilation], ['attention', els.modelAttention]]) {
    if (modelPickerEditedKeys.has(key)) selected[key] = control.value;
  }
  const requestedKind = modelCatalogueKey(selected);
  modelCataloguePendingKind = requestedKind;
  modelCataloguePendingRequested = `${requestedKind}|${selected.model_id || modelRuntimeSettings?.model_id || loadedModel}`;
  modelCataloguePendingRuntime = runtimeAsked;
  syncModelSwitch();
  const query = new URLSearchParams();
  if (selected?.quantization) query.set('quantization', selected.quantization);
  if (selected?.format) query.set('format', selected.format);
  if (selected?.offload) query.set('offload', selected.offload);
  query.set('compilation', (performanceChoiceInvalid(els.modelCompilation) ? modelRuntimeSettings?.compilation : selected?.compilation) || 'eager');
  query.set('attention', (performanceChoiceInvalid(els.modelAttention) ? modelRuntimeSettings?.attention : selected?.attention) || 'native');
  try {
    // `polled`: the timed retry after a failure (receiveModelSettings).
    const body = await api(`/api/models${query.size ? `?${query}` : ''}`, polled ? polledRead() : undefined);
    if (epoch !== modelCatalogueEpoch) return;
    if (modelListRevision < 0) {
      await ensureModelListLoaded();
      if (epoch !== modelCatalogueEpoch) return;
    }
    if (modelListOpen()) {
      await whenModelListsClosed();
      if (epoch !== modelCatalogueEpoch) return;
    }
    if (runtimeAsked !== modelRuntimeIdentity(modelRuntimeSettings)) {
      // Asked again as the picker and runtime are now; that request's epoch
      // keeps the picker pending, so Switch stays held until it answers.
      void refreshModelCatalogue({ current, polled });
      return;
    }
    const wanted = { ...(selected ?? body) };
    // Keep edits made while this request was in flight or a list was open,
    // including a checkpoint picked during a poll's own refresh and the
    // startup checkbox, neither of which asks for a catalogue of its own.
    const edits = modelPickerSettings();
    for (const key of modelPickerEditedKeys) {
      if (edits[key] !== '' && edits[key] !== undefined) wanted[key] = edits[key];
    }
    modelCatalogueEntries = body.models ?? [];
    modelCatalogueDetails = body.details ?? {};
    if (!modelTableDisplayed || !modelTableDisplayed.size) {
      modelTableDisplayed = new Set(modelEffectiveListSet());
    }
    modelExecutionOptions = body.execution_options ?? null;
    modelCatalogueCacheRevision = body.cache_revision ?? modelCacheRevision;
    const wantedModel = wanted.model_id ?? loadedModel;
    // Only the server decides which checkpoint/loader combinations are valid.
    // A list for other loading options that lacks the choice takes the last
    // deliberate one, else the same checkpoint's build it lists, else none.
    const listed = (id) => modelCatalogueEntries.some((entry) => entry.model_id === id);
    let chosen = wantedModel;
    if (!current && !listed(chosen) && modelChoiceIntent) {
      const { id, canonical } = modelChoiceIntent;
      chosen = listed(id) ? id
        : modelCatalogueEntries.find((entry) => modelCanonicalId(entry.model_id) === canonical)?.model_id ?? chosen;
      if (chosen !== wantedModel) modelPickerEditedKeys.add('model_id');
    }
    renderModelOptions(chosen);
    for (const [control, key, choices] of [
      [els.modelQuantization, 'quantization', 'quantizations'],
      [els.modelOffload, 'offload', 'offloads'],
      [els.modelFormat, 'format', 'formats'],
    ]) {
      const entries = body[choices] ?? [];
      setModelOptions(control, JSON.stringify(entries), () => entries.map((entry) => {
        const option = new Option(entry.label, entry.value);
        option.dataset.description = entry.description || entry.label;
        option.title = option.dataset.description;
        return option;
      }));
      const value = wanted[key] ?? body[key];
      if ([...control.options].some((o) => o.value === value)) selectModelValue(control, value);
    }
    for (const [control, key] of [[els.modelCompilation, 'compilation'], [els.modelAttention, 'attention']]) {
      selectModelValue(control, wanted[key] ?? body.execution?.[key === 'attention' ? 'attention_backend' : key] ?? '');
    }
    // Unless edited, the server's checkbox as it is now: a poll may have
    // brought another tab's save while this request was in flight.
    els.modelLoadOnStartup.checked = (modelPickerEditedKeys.has('load_on_startup') ? wanted.load_on_startup
      : modelRuntimeSettings?.load_on_startup ?? body.load_on_startup) ?? false;
    // Remember what this reply installed. If the server changed while it was
    // in flight, the next status still reconciles that change. A checkpoint the
    // list lacks is recorded as asked for, so polls stop rewriting it.
    modelPickerAppliedSettings = { ...modelPickerSettings(), model_id: modelChoice() || wantedModel };
    modelCatalogueKind = modelCatalogueKey(modelPickerSettings());
    modelCatalogueRequested = `${modelCatalogueKind}|${wantedModel}`;
    modelCatalogueLoaded = true;
    modelCatalogueMaintenance = false;
    modelSwitchError = null;
    if (modelPerformanceOpening) {
      modelPerformanceOpening = false;
      syncExecutionControls();
      if (!els.modelPickerBody.matches(':hover')) {
        syncModelLoaderDisclosure({ opening: true });
        syncPerformanceDisclosure({ opening: true });
      }
    }
  } catch (err) {
    if (epoch !== modelCatalogueEpoch) return;
    // A bundle operation's refusal is said in the table's place, not the note.
    modelCatalogueMaintenance = galleryMaintenance(err);
    modelSwitchError = modelCatalogueMaintenance ? null : err.message;
    if (modelCatalogueMaintenance) afterGalleryMaintenance('model-catalogue', () => refreshModelCatalogue({ polled: true }));
    modelCatalogueLoaded = false;
    // The opening's catalogue did not answer: a later retry never moves the
    // choice, or the picker's body, by itself (nor opens the disclosure).
    modelPickerPointAt = null;
    modelPerformanceOpening = false;
    modelCatalogueFailedAt = Date.now();
  } finally {
    if (epoch === modelCatalogueEpoch) {
      modelCataloguePending = false;
      modelCataloguePendingKind = '';
      modelCataloguePendingRequested = null;
      modelCataloguePendingRuntime = '';
      syncModelSwitch();
      pointModelPicker();
      suggestOpenModel();
    }
  }
}

async function switchModel({ load = true } = {}) {
  const why = modelSwitchHold({ load });
  if (why) {
    modelPressReason = { why, load };
    syncModelSwitch();
    if (serverOffline) void refreshStatus();
    return;
  }
  const selected = modelPickerSettings();
  const { compilation: _compilation, attention: _attention, ...payload } = selected;
  const before = modelRuntimeSettings ? { ...modelRuntimeSettings } : null;
  const wasReady = modelState === 'ready';
  modelSwitchError = null;
  modelPickerMessage = null;
  modelPressReason = null;
  modelOwnSwitch = selected;
  modelPromptAfterSave = !load && before && selected.model_id !== before.model_id && !selected.execution
    && !els.modelPicker.hidden ? { selected, previousRevision: modelRevision } : null;
  // Flush this checkpoint's edits while its identity still describes them.
  clearTimeout(panelTimer);
  writePanel();
  modelSwitchSending = true;
  ++modelStatusEpoch; // A status already in flight describes the old selection.
  syncPromptExpansion();
  try {
    const status = await api('/api/model/switch', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...payload, load }),
    });
    const draft = modelPickerSettings();
    for (const key of modelPickerEditedKeys) {
      if (draft[key] === selected[key]) modelPickerEditedKeys.delete(key);
    }
    const newer = [...modelPickerEditedKeys];
    forgetExecutionDraft(selected);
    rememberModelChoice(newer.includes('model_id') ? draft.model_id : selected.model_id);
    ensureModelInList(selected.model_id);
    modelPickerOffered = false;
    receiveStatus(status, Date.now());
    // No switch in the background: no revision of its own will come.
    if (!status.switching) modelOwnSwitch = null;
    modelPickerMessage = modelSavedMessage(selected, before, { load, wasReady, startup: status.load_on_startup })
      + (newer.length ? (newer.every((key) => ['compilation', 'attention'].includes(key))
        ? ' Your newer performance choices remain unsaved.' : ' Your newer choices remain unsaved.') : '');
    // An earlier press's refusal ("wait for it to finish") is answered now;
    // the error line must not go on saying it beside the switch it allowed.
    if (modelSwitchRefusal && els.error.textContent === modelSwitchRefusal) showError('');
    modelSwitchRefusal = null;
    syncModelSwitch();
  } catch (err) {
    modelPromptAfterSave = null;
    modelOwnSwitch = null;
    modelSwitchError = err.message;
    modelSwitchRefusal = err.message;
    showError(err.message);
  } finally {
    modelSwitchSending = false;
    syncPromptExpansion();
    syncModelSwitch();
    finishModelSaveHandoff();
    void refreshStatus();
  }
}

// Also used for a switch made in another tab, including A -> B -> A between
// polls. Epochs retire CPU answers and adapter lists that began before it.
// `nextModel` is the checkpoint the status brought, before `loadedModel`
// takes it.
function checkpointChanged(previousModel, nextModel = loadedModel) {
  modelSwitchError = null;
  assistantCheckpointChanged();
  if (previousModel) {
    if (els.confirmDialog.open) els.confirmDialog.close('');
    keepSampling(previousModel);
    for (const key of Object.keys(owned)) owned[key] = false;
    samplingRestored = null;
    els.trueCfg.value = '';
    for (const key of SAMPLING_AXES) els[key].value = '';
    clearReuseNote();
    if (resetNote) retireResetUndo(resetNote);
    unsentRefine = null;
    if (refineSource) {
      // A pass prepared under the old schedule cannot be submitted unchanged.
      refineSource = null;
      refineReturn = null;
      els.refineDialog.close();
      showError('The checkpoint changed. Reopen Refine to use its new sampling settings.', true);
    }
    inpaintCheckpointChanged();
    outpaintCheckpointChanged();
    editCheckpointChanged(nextModel);
    detailerCheckpointChanged();
    els.gridResume.checked = false;
    pendingLora = '';
    els.lora.replaceChildren(new Option('none', ''));
  }
  clearAnalysis();
  ++comparePreviewEpoch;
  tagMeasured = null;
  tagSlots = null;
  tagVerdicts = { model: null, results: new Map() };
  ++tagMeasureEpoch;
  ++tagValidationEpoch;
  ++tagSuggestionEpoch;
  ++tagEditorSuggestionEpoch;
  hideTagSuggestions();
  hideNegativeSuggestions();
  hideGridSuggestions();
  hideSwapSuggestions();
  ++refineEpoch;
  ++refineCheckEpoch;
  ++refineTagEpoch;
  ++previewEpoch;
  ++loraEpoch;
  lorasLoaded = false;
  lorasLive = false;
  loraRefusal = null;
  if (previousModel) {
    showExamples(false);
    showTagHelper(false);
    showTagFinder(false);
  }
}

function submissionModelHold(submitted) {
  return submitted.model && submitted.model !== loadedModel
    ? `This request was prepared for ${checkpointName(submitted.model)}. Switch back to that checkpoint before running it again.`
    : !submitted.model && submitted.revision !== undefined && submitted.revision !== modelRevision
      ? 'The checkpoint selection changed since this request was prepared. Use the panel to submit a new request.'
    : '';
}
