// The Models picker's checkpoint table: filtering, grouping, row rendering,
// capabilities panel, mode switching (Your models / Add models) and focus.
// Split out from model-switch.js; loaded right after it.
// Declarations only; app.js wires the controls after every script has loaded.
'use strict';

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
