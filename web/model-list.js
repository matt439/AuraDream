// AuraDream's page script: the gallery's curated model list, kept by the
// server (`/api/models/list`, backend/model_list.py), this page's pending
// presses until confirmed, inline Undo for rows removed in place, and the
// one-time offer to import any earlier per-browser favourites. The table,
// its modes and the selection are model-switch.js's, loaded before this file;
// each reaches the other only at call time. Declarations only; app.js wires
// the controls, and state.js has the shared-global load-order contract.
'use strict';

// The curated list is the gallery's, on the server (`/api/models/list`): one
// revisioned set every browser, address and device reaching this server shares.
// `modelListRevision` is the newest set this page has read (-1: none yet), so
// an older answer arriving late never undoes a newer one. `modelListChanges`
// holds this page's presses the server has not yet confirmed (canonicalId ->
// { listed, seed }), laid over every set read, and those it refused, kept for
// this page with the reason.
let modelList = new Set();
let modelListRevision = -1;
let modelListInitialized = false;
let modelListMessage = null;
let modelListChanges = new Map();
const modelListSending = new Set();
// Rows removed in place in "Your models" mode while the picker stays open:
// canonicalId -> { model_id, label, height }, keeping their vertical slot and
// showing an inline Undo button until Models closes or enters Add models.
const modelListRemovedInPlace = new Map();
let modelListPromise = null;
// Before the server kept them, earlier model favourites lived in each origin's
// localStorage under this key. It is only read now, for the one-time offer to
// import that set (syncModelListOffer); the import's own key remembers that it
// was taken or declined, so it is never offered again.
const MODEL_FAVOURITES_KEY = 'auradream.model-favourites.v1';
const MODEL_FAVOURITES_IMPORT_KEY = 'auradream.model-favourites-import.v1';
// The page's own memory of the answer when the store refuses to keep it.
let modelListOfferAnswered = false;
let modelListImporting = false;

// The earlier per-browser set, as the server would take it: trimmed text of
// at most 512 characters without control characters, each once.
function parseModelFavourites(raw) {
  try {
    const saved = JSON.parse(raw ?? '[]');
    if (!Array.isArray(saved)) return [];
    return [...new Set(saved.filter((id) => typeof id === 'string')
      .map((id) => id.trim())
      .filter((id) => id && id.length <= 512 && !/\p{Cc}/u.test(id)))];
  } catch { return []; }
}

function modelCanonicalId(modelId) {
  return modelCatalogueDetails[modelId]?.favourite_id || modelId;
}

function modelCurrentCanonicalId() {
  const cur = modelRuntimeSettings?.model_id ?? loadedModel;
  return cur ? modelCanonicalId(cur) : '';
}

function modelInitialSeedIds() {
  return [...new Set(
    [modelRuntimeSettings?.model_id ?? loadedModel, modelOpenSuggestion]
      .filter(Boolean)
      .map(modelCanonicalId),
  )];
}

function modelEffectiveListSet() {
  const effective = new Set(modelList);
  const current = modelCurrentCanonicalId();
  if (current) effective.add(current);
  if (modelOpenSuggestion) {
    const suggested = modelCanonicalId(modelOpenSuggestion);
    const pending = modelListChanges.get(suggested);
    if (!pending || pending.listed) effective.add(suggested);
  }
  return effective;
}

function modelRemoveHold(modelId) {
  const current = modelCurrentCanonicalId();
  if (current && modelCanonicalId(modelId) === current) {
    return 'It is the selected checkpoint. Switch to another checkpoint first';
  }
  return '';
}

function applyUnsavedModelList() {
  for (const [id, change] of modelListChanges) {
    if (change.listed) modelList.add(id);
    else modelList.delete(id);
  }
}

// A set the server answered: taken unless an answer already read is newer.
// True for the page's first set.
function receiveModelList(body) {
  if (!body || !Number.isInteger(body.revision) || !Array.isArray(body.items)) return false;
  if (body.revision < modelListRevision) return false;
  const first = modelListRevision < 0;
  modelListRevision = body.revision;
  modelListInitialized = Boolean(body.initialized);
  modelList = new Set(body.items.filter((id) => typeof id === 'string'));
  applyUnsavedModelList();
  return first;
}

// Read at the page's start and as Models opens, never on a timer. While Models
// is open in list mode under a resting pointer, rows never jump; on the first
// read while closed (or with the pointer off the body), the displayed set
// updates immediately.
async function refreshModelList() {
  try {
    const first = receiveModelList(await api('/api/models/list'));
    if (!modelListChanges.size) modelListMessage = null;
    if (first && modelCatalogueLoaded && (els.modelPicker.hidden || !els.modelPickerBody.matches(':hover'))) {
      if (modelPickerMode === 'list') modelTableDisplayed = new Set(modelEffectiveListSet());
      renderModelOptions(modelChoice());
    } else {
      syncModelListControls();
    }
    if (first && els.modelPicker.hidden) syncModelListOffer();
  } catch (err) {
    // Offline, or signed out (the gate's 401), the topbar already says so.
    if (!err.offline && err.status !== 401) {
      modelListMessage = `The model list could not be read: ${err.message}`;
    }
  }
  syncModelSwitch();
}

async function ensureModelListLoaded() {
  if (modelListRevision >= 0) return;
  if (!modelListPromise) {
    modelListPromise = refreshModelList().finally(() => { modelListPromise = null; });
  }
  await modelListPromise;
}

function modelListOfferAnsweredHere() {
  if (modelListOfferAnswered) return true;
  try { return localStorage.getItem(MODEL_FAVOURITES_IMPORT_KEY) !== null; }
  catch { return true; } // A blocked store has no earlier set to offer.
}

function answerModelListOffer(answer) {
  modelListOfferAnswered = true;
  try { localStorage.setItem(MODEL_FAVOURITES_IMPORT_KEY, answer); }
  catch { /* This page remembers; the next may ask again. */ }
}

// The earlier set's ids the server's list lacks.
function modelListToImport() {
  let saved = [];
  try { saved = parseModelFavourites(localStorage.getItem(MODEL_FAVOURITES_KEY)); }
  catch { return []; }
  const current = modelEffectiveListSet();
  return saved.filter((id) => !current.has(modelCanonicalId(id)));
}

// The offer above the table: decided while the picker is hidden or as it
// opens, never while it stays open, so it never appears or goes under the
// pointer. A press keeps its line's height until the next opening.
function syncModelListOffer() {
  const offer = els.modelListOffer;
  offer.style.minHeight = '';
  const ids = modelListRevision < 0 || modelListOfferAnsweredHere() ? [] : modelListToImport();
  offer.hidden = !ids.length;
  if (!ids.length) return;
  const count = ids.length === 1 ? 'one earlier model favourite' : `${ids.length} earlier model favourites`;
  els.modelListOfferText.textContent = `This browser kept ${count} from before the server held them. `
    + `Add ${ids.length === 1 ? 'it' : 'them'} to this gallery's model list, which every device shares?`;
  els.btnModelListImport.hidden = false;
  els.btnModelListDismiss.hidden = false;
}

function settleModelListOffer(words) {
  const offer = els.modelListOffer;
  offer.style.minHeight = `${offer.offsetHeight}px`;
  els.btnModelListImport.hidden = true;
  els.btnModelListDismiss.hidden = true;
  els.modelListOfferText.textContent = words;
  // The pressed button is gone: the focus moves to the line saying why.
  offer.focus({ preventScroll: true });
}

async function importModelList() {
  if (modelListImporting) return;
  const ids = modelListToImport();
  if (!ids.length) {
    answerModelListOffer('imported');
    settleModelListOffer('These models are already in this gallery\'s model list.');
    return;
  }
  modelListImporting = true;
  els.btnModelListImport.setAttribute('aria-disabled', 'true');
  els.btnModelListImport.title = 'Importing this browser\'s earlier favourites…';
  els.btnModelListDismiss.setAttribute('aria-disabled', 'true');
  els.btnModelListDismiss.title = 'Wait for the import to finish';
  try {
    const payload = { model_ids: ids };
    const seed = !modelListInitialized ? modelInitialSeedIds() : [];
    if (seed.length) payload.seed = seed;
    const body = await api('/api/models/list/import', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    receiveModelList(body);
    answerModelListOffer('imported');
    const added = Number.isInteger(body?.imported) ? body.imported : ids.length;
    settleModelListOffer(added === 0 ? 'These models are already in this gallery\'s model list.'
      : added === 1 ? 'Imported one model. It appears the next time Models opens.'
        : `Imported ${added} models. They appear the next time Models opens.`);
    syncModelListControls();
  } catch (err) {
    els.modelListOfferText.textContent = `The models were not imported: ${err.message} `;
  } finally {
    modelListImporting = false;
    els.btnModelListImport.removeAttribute('aria-disabled');
    els.btnModelListImport.title = "Add this browser's earlier model favourites to this gallery's model list";
    els.btnModelListDismiss.removeAttribute('aria-disabled');
    els.btnModelListDismiss.title = "Keep this gallery's model list as it is; this browser won't ask again";
  }
}

function dismissModelListOffer() {
  if (modelListImporting) return;
  answerModelListOffer('declined');
  settleModelListOffer("Not imported. This browser won't ask again.");
}

function buildRemovedModelRow(modelId, label, height) {
  const row = document.createElement('div');
  row.className = 'model-row model-row-removed';
  row.dataset.model = modelId;
  if (height > 0) row.style.minHeight = `${height}px`;
  const text = document.createElement('span');
  text.className = 'model-removed-text';
  text.textContent = `Removed ${label} from your list.`;
  const undo = document.createElement('button');
  undo.type = 'button';
  undo.className = 'ghost tiny model-undo';
  undo.textContent = 'Undo';
  undo.setAttribute('aria-label', `Undo removing ${label}`);
  undo.title = `Keep ${label} in your models`;
  row.append(text, undo);
  return row;
}

function syncModelListControls() {
  const effective = modelEffectiveListSet();
  const count = modelCatalogueEntries.length
    ? modelCatalogueEntries.filter((entry) => effective.has(modelCanonicalId(entry.model_id))).length
    : effective.size;
  const countWords = `${count} in your list`;
  if (els.modelListCount) {
    const showCount = modelPickerMode === 'browse';
    if (els.modelListCount.hidden !== !showCount) els.modelListCount.hidden = !showCount;
    if (els.modelListCount.textContent !== countWords) els.modelListCount.textContent = countWords;
  }
  if (els.modelBrowseSummary) {
    const summary = count === 1 ? '1 model in your list' : `${count} models in your list`;
    if (els.modelBrowseSummary.textContent !== summary) els.modelBrowseSummary.textContent = summary;
  }
  for (const button of els.modelTable.querySelectorAll('.model-remove')) {
    const id = button.closest('.model-row')?.dataset.model;
    if (!id) continue;
    const held = modelRemoveHold(id);
    if (held) {
      setModelAttribute(button, 'aria-disabled', 'true');
      setModelAttribute(button, 'title', held);
    } else {
      if (button.hasAttribute('aria-disabled')) button.removeAttribute('aria-disabled');
      setModelAttribute(button, 'title', `Remove ${modelLabel(id)} from your models (keeps downloaded files on disk)`);
    }
  }
  for (const button of els.modelTable.querySelectorAll('.model-toggle')) {
    const id = button.closest('.model-row')?.dataset.model;
    if (!id) continue;
    const canonical = modelCanonicalId(id);
    const held = modelRemoveHold(id);
    const listed = effective.has(canonical);
    const label = held ? 'Current' : listed ? 'Added' : 'Add';
    if (button.textContent !== label) button.textContent = label;
    setModelAttribute(button, 'aria-pressed', String(listed || !!held));
    if (held) {
      setModelAttribute(button, 'aria-disabled', 'true');
      setModelAttribute(button, 'title', held);
    } else {
      if (button.hasAttribute('aria-disabled')) button.removeAttribute('aria-disabled');
      setModelAttribute(button, 'title', listed
        ? `${modelLabel(id)} is in your models — click to remove (keeps downloaded files on disk)`
        : `Add ${modelLabel(id)} to your models`);
    }
  }
}

// Add or remove one checkpoint from the gallery's model list. Each press sends
// only its own id (a set operation), so it never undoes another device's.
// One id's writes go one at a time, so rapid Remove -> Undo -> Remove never
// reaches the server out of order. A refused write keeps the press for this
// page and says why in the note.
async function setModelListed(modelId, listed, { inPlace = false, row = null } = {}) {
  if (!listed) {
    const held = modelRemoveHold(modelId);
    if (held) {
      modelPressReason = { why: held, load: null };
      syncModelSwitch();
      return false;
    }
  }
  const id = modelCanonicalId(modelId);
  const seed = !modelListInitialized ? modelInitialSeedIds() : null;
  if (listed) modelList.add(id);
  else modelList.delete(id);
  modelListChanges.set(id, { listed, seed });
  if (modelPressReason?.load === null) modelPressReason = null;

  if (inPlace && !listed && row) {
    const height = row.offsetHeight;
    const label = modelLabel(modelId);
    modelListRemovedInPlace.set(id, { model_id: modelId, label, height });
    if (modelChoice() === modelId) {
      const serverModel = modelRuntimeSettings?.model_id ?? loadedModel ?? '';
      modelPickerEditedKeys.delete('model_id');
      if (modelPickerSuggested === modelId) modelPickerSuggested = null;
      chooseModel(serverModel);
      rememberModelChoice(serverModel);
    }
    const stub = buildRemovedModelRow(modelId, label, height);
    row.replaceWith(stub);
    stub.querySelector('.model-undo')?.focus({ preventScroll: true });
    syncModelTabStops();
  } else if (inPlace && listed) {
    modelListRemovedInPlace.delete(id);
    restoreRemovedModelRow(id, modelId);
  } else if (listed) {
    modelLastAddedId = modelId;
  }

  syncModelListControls();
  syncModelSwitch();

  if (modelListSending.has(id)) return true;
  modelListSending.add(id);
  try {
    while (modelListChanges.has(id)) {
      const wanted = modelListChanges.get(id);
      const payload = { model_id: id, listed: wanted.listed };
      if (!modelListInitialized && wanted.seed?.length) payload.seed = wanted.seed;
      let body;
      try {
        body = await api('/api/models/list', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
      } catch (err) {
        modelListMessage = `Model list changed for this page, but the server could not save it: ${err.message}`;
        break;
      }
      // A later press of the same model sends next, from this loop.
      if (modelListChanges.get(id) === wanted) modelListChanges.delete(id);
      receiveModelList(body);
      if (!modelListChanges.size) modelListMessage = null;
    }
  } finally {
    modelListSending.delete(id);
  }
  syncModelListControls();
  syncModelSwitch();
  return true;
}

function ensureModelInList(modelId) {
  if (!modelId) return;
  const id = modelCanonicalId(modelId);
  if (modelListInitialized && modelList.has(id)) return;
  void setModelListed(modelId, true);
}
