// AuraDream's page script: fast keyboard-driven gallery triage dialog.
// Declarations only; state.js has the shared-global load-order contract.
'use strict';

// ------------------------------------------------------------------ state

let triageState = null;
let triageDiffKey = null;
let triageDiffEl = null;

function createTriageState(records, { total = records.length, hasMore = false } = {}) {
  const items = Array.isArray(records) ? records.map((rec) => ({ ...rec })) : [];
  return {
    items,
    index: 0,
    decisions: new Map(),
    undoStack: [],
    bestId: null,
    comparing: false,
    zoom: 'fit',
    busy: false,
    total: Number.isFinite(total) ? total : items.length,
    hasMore: !!hasMore,
    dirty: false,
    opener: null,
  };
}

function triageCounts(state) {
  let kept = 0;
  let binned = 0;
  let skipped = 0;
  for (const decision of state.decisions.values()) {
    if (decision === 'keep') kept += 1;
    else if (decision === 'bin') binned += 1;
    else if (decision === 'skip') skipped += 1;
  }
  const remaining = Math.max(0, state.items.length - state.decisions.size);
  return { kept, binned, skipped, remaining, total: state.items.length };
}

function triageCurrent(state) {
  if (!state || state.index < 0 || state.index >= state.items.length) return null;
  return state.items[state.index] ?? null;
}

function triageBest(state) {
  if (!state || state.bestId == null) return null;
  const item = state.items.find((rec) => rec.id === state.bestId) ?? null;
  if (!item || item.binned_at || state.decisions.get(item.id) === 'bin') {
    state.bestId = null;
    state.comparing = false;
    return null;
  }
  return item;
}

function triageApplyDecision(state, action, rec = triageCurrent(state)) {
  if (!state || !rec) return null;
  const prevDecision = state.decisions.get(rec.id);
  const entry = {
    kind: action,
    id: rec.id,
    index: state.index,
    prevDecision,
    prevFavorite: !!rec.favorite,
    prevBestId: state.bestId,
    record: rec,
  };
  if (action === 'best') {
    state.bestId = rec.id;
    state.undoStack.push(entry);
    return entry;
  }
  state.decisions.set(rec.id, action);
  if (action === 'keep') {
    rec.favorite = true;
  } else if (action === 'bin') {
    if (state.bestId === rec.id) {
      state.bestId = null;
      state.comparing = false;
    }
  }
  state.undoStack.push(entry);
  state.index = Math.min(state.items.length, state.index + 1);
  return entry;
}

function triageUndoEntry(state) {
  if (!state || !state.undoStack.length) return null;
  return state.undoStack.pop();
}

function triageRevertEntry(state, entry) {
  if (!state || !entry) return;
  if (entry.kind === 'best') {
    state.bestId = entry.prevBestId ?? null;
    if (state.bestId == null) state.comparing = false;
    return;
  }
  if (entry.prevDecision === undefined) state.decisions.delete(entry.id);
  else state.decisions.set(entry.id, entry.prevDecision);
  const item = state.items.find((rec) => rec.id === entry.id) ?? entry.record;
  if (entry.kind === 'keep' && item) {
    item.favorite = !!entry.prevFavorite;
  } else if (entry.kind === 'bin' && item) {
    delete item.binned_at;
    if (entry.prevBestId === entry.id && state.bestId == null) state.bestId = entry.id;
  }
  state.index = Math.max(0, Math.min(state.items.length, entry.index));
}

function triageMove(state, delta) {
  if (!state) return 0;
  state.index = Math.max(0, Math.min(state.items.length, state.index + delta));
  return state.index;
}

function triageAppendItems(state, records, { total: nextTotal, hasMore } = {}) {
  if (!state || !Array.isArray(records)) return 0;
  const have = new Set(state.items.map((rec) => rec.id));
  let added = 0;
  for (const rec of records) {
    if (!rec || rec.binned_at || have.has(rec.id)) continue;
    have.add(rec.id);
    state.items.push({ ...rec });
    added += 1;
  }
  if (Number.isFinite(nextTotal)) state.total = nextTotal;
  if (typeof hasMore === 'boolean') state.hasMore = hasMore;
  return added;
}

function triageKeyAction(event) {
  if (!event || event.repeat) return null;
  if (keyboardEventHeld(event) || keyboardCommandModifier(event) || keyboardEditingTarget(event.target)) {
    return null;
  }
  switch (event.key) {
    case 'f':
    case 'F':
    case 'k':
    case 'K':
      return 'keep';
    case ' ':
    case 'ArrowRight':
      return 'skip';
    case 'x':
    case 'X':
    case 'Delete':
      return 'bin';
    case 'b':
    case 'B':
      return 'best';
    case 'c':
    case 'C':
      return 'compare';
    case 'z':
    case 'Z':
      return 'undo';
    case 'ArrowLeft':
      return 'prev';
    case '0':
      return 'fit';
    case '1':
      return 'one';
    default:
      return null;
  }
}

// ----------------------------------------------------------------- helpers

const triageEl = (name) => $(name ? `triage-${name}` : 'triage-dialog');

function triageLiveGalleryRecords() {
  return galleryRecords.filter((rec) => !rec.binned_at);
}

function triageHeldReason() {
  if (binMode) return 'Leave the recycle bin to triage images';
  if (!triageLiveGalleryRecords().length) return 'No images loaded to triage';
  return '';
}

function syncTriageButton() {
  const button = $('btn-triage');
  if (!button) return;
  const reason = triageHeldReason();
  button.setAttribute('aria-disabled', String(!!reason));
  button.title = reason || 'Triage loaded gallery images with the keyboard';
}

function triageHoldButton(button, reason) {
  if (!button) return;
  button.setAttribute('aria-disabled', String(!!reason));
  button.title = reason || button.dataset.triageTitle || '';
}

function triageShowError(message) {
  const slot = triageEl('error');
  if (!slot) return;
  slot.hidden = !message;
  slot.textContent = message || '';
}

function triageShowStatus(message) {
  const slot = triageEl('status');
  if (!slot) return;
  slot.textContent = message || '';
}

function triageSeedText(rec) {
  return rec.seed_decimal ?? (Number.isSafeInteger(rec.seed) ? String(rec.seed) : '');
}

function triageMetaText(rec) {
  if (!rec) return '';
  const prompt = String(rec.prompt ?? '').trim().replace(/\s+/g, ' ');
  const parts = [];
  if (rec.imported_name) {
    parts.push(`Imported · ${rec.imported_name}`, `${rec.width}×${rec.height}`);
  } else {
    const model = typeof checkpointName === 'function' ? checkpointName(rec.model_id) : rec.model_id;
    if (model) parts.push(model);
    if (rec.width && rec.height) parts.push(`${rec.width}×${rec.height}`);
    if (rec.steps != null) parts.push(`${rec.steps} steps`);
    if (rec.guidance_scale != null) parts.push(`CFG ${rec.guidance_scale}`);
    const seed = triageSeedText(rec);
    if (seed) parts.push(`seed ${seed}`);
  }
  const summary = parts.join(' · ');
  return prompt ? `${prompt} — ${summary}` : summary;
}

function triageImageSrc(img, rec) {
  if (!img) return;
  const next = rec?.url || '';
  if (!next) {
    img.removeAttribute('src');
    img.alt = '';
    return;
  }
  if (img.getAttribute('src') !== next) img.src = next;
  img.alt = rec.imported_name
    ? `Image #${rec.id}: ${rec.imported_name}`
    : `Image #${rec.id}: ${String(rec.prompt ?? '').trim().slice(0, 140)}`;
}

function triageSyncFavoriteEverywhere(id, value) {
  if (typeof markFavorite === 'function') {
    markFavorite(id, value);
  } else {
    for (const list of [galleryRecords, viewerRecords]) {
      for (const rec of list) {
        if (rec.id === id) rec.favorite = value;
      }
    }
  }
  if (typeof globalThis.syncGalleryCardFavorite === 'function') {
    globalThis.syncGalleryCardFavorite(id, value);
  }
}

function triageFavoriteReason(ids) {
  return typeof favoriteWriteReason === 'function' ? favoriteWriteReason(ids) : '';
}

function triageBinReason(ids) {
  return typeof binWriteReason === 'function' ? binWriteReason(ids) : '';
}

// ------------------------------------------------------------------ render

function renderTriage() {
  const dialog = triageEl('');
  if (!dialog) return;
  const state = triageState;
  if (!state) return;

  const current = triageCurrent(state);
  const best = triageBest(state);
  const counts = triageCounts(state);
  const done = !current;
  const comparing = !done && !!state.comparing && !!best;

  const progress = triageEl('progress');
  if (progress) {
    const position = state.items.length
      ? `${Math.min(state.index + 1, state.items.length)} / ${state.items.length}`
      : '0 / 0';
    progress.textContent = state.total > state.items.length
      ? `${position} (${state.total} in gallery)`
      : position;
  }

  const countsEl = triageEl('counts');
  if (countsEl) {
    countsEl.textContent = `Kept ${counts.kept} · Binned ${counts.binned} · Skipped ${counts.skipped}`;
  }

  const zoomFit = triageEl('zoom-fit');
  const zoomOne = triageEl('zoom-one');
  if (zoomFit) zoomFit.setAttribute('aria-pressed', String(state.zoom !== 'one'));
  if (zoomOne) zoomOne.setAttribute('aria-pressed', String(state.zoom === 'one'));

  const body = triageEl('body');
  const doneBox = triageEl('done');
  if (body) body.hidden = done;
  if (doneBox) doneBox.hidden = !done;

  const stage = triageEl('stage');
  if (stage) {
    stage.classList.toggle('comparing', comparing);
    stage.classList.toggle('zoom-one', state.zoom === 'one');
  }

  const currentLabel = triageEl('current-label');
  const currentImg = triageEl('current-img');
  const bestPane = triageEl('best-pane');
  const bestLabel = triageEl('best-label');
  const bestImg = triageEl('best-img');
  const diffEl = triageEl('diff');
  const metaEl = triageEl('meta');

  if (done) {
    triageImageSrc(currentImg, null);
    triageImageSrc(bestImg, null);
    if (bestPane) bestPane.hidden = true;
    if (diffEl) {
      triageDiffKey = null;
      triageDiffEl = null;
      diffEl.hidden = true;
      diffEl.replaceChildren();
    }
    const summary = triageEl('done-summary');
    if (summary) {
      const more = state.hasMore
        ? ` More images exist on the server (${state.items.length} of ${state.total} loaded).`
        : '';
      summary.textContent = `Reviewed ${state.items.length}: Kept ${counts.kept}, Binned ${counts.binned}, Skipped ${counts.skipped}.${best ? ` Best: #${best.id}.` : ''}${more}`;
    }
    triageHoldButton(triageEl('done-starred'), counts.kept ? '' : 'No images were kept in this session');
    triageHoldButton(triageEl('done-bin'), counts.binned ? '' : 'No images were binned in this session');
  } else {
    if (currentLabel) {
      const flags = [];
      if (state.bestId === current.id) flags.push('Best');
      const decision = state.decisions.get(current.id);
      if (decision === 'keep') flags.push('Kept');
      else if (decision === 'bin') flags.push('Binned');
      else if (decision === 'skip') flags.push('Skipped');
      else if (current.favorite) flags.push('Starred');
      currentLabel.textContent = flags.length ? `#${current.id} · ${flags.join(' · ')}` : `#${current.id}`;
    }
    triageImageSrc(currentImg, current);

    if (bestPane) bestPane.hidden = !comparing;
    if (comparing) {
      if (bestLabel) bestLabel.textContent = `Best · #${best.id}`;
      triageImageSrc(bestImg, best);
    } else {
      triageImageSrc(bestImg, null);
    }

    if (diffEl) {
      const bestPrompt = String(best?.prompt ?? '');
      const curPrompt = String(current?.prompt ?? '');
      const showDiff = comparing && best.id !== current.id && bestPrompt !== curPrompt
        && typeof globalThis.renderPromptDiff === 'function';
      if (showDiff) {
        const diffKey = `${best.id}:${current.id}:${bestPrompt.length}:${bestPrompt}\0${curPrompt.length}:${curPrompt}`;
        if (triageDiffEl !== diffEl || triageDiffKey !== diffKey) {
          globalThis.renderPromptDiff(diffEl, bestPrompt, curPrompt, { heading: 'Prompt diff (Best → Current)' });
          triageDiffKey = diffKey;
          triageDiffEl = diffEl;
        }
        diffEl.hidden = false;
      } else {
        triageDiffKey = null;
        triageDiffEl = null;
        diffEl.hidden = true;
        diffEl.replaceChildren();
      }
    }

    if (metaEl) metaEl.textContent = triageMetaText(current);
  }

  const busyWhy = state.busy ? 'Wait for the current action to finish' : '';
  const noItemWhy = done ? 'All loaded images have been reviewed' : '';
  const binnedNow = !!current?.binned_at;
  const binItemWhy = binnedNow ? 'This image is already in the recycle bin' : '';

  triageHoldButton(triageEl('prev'), busyWhy || (state.index <= 0 ? 'This is the first image' : ''));
  triageHoldButton(triageEl('keep'), busyWhy || noItemWhy || binItemWhy);
  triageHoldButton(triageEl('skip'), busyWhy || noItemWhy);
  triageHoldButton(triageEl('bin'), busyWhy || noItemWhy || binItemWhy);
  triageHoldButton(triageEl('best'), busyWhy || noItemWhy || binItemWhy || (state.bestId === current?.id ? 'This image is already pinned as Best' : ''));
  const compareBtn = triageEl('compare');
  if (compareBtn) {
    compareBtn.setAttribute('aria-pressed', String(comparing));
    triageHoldButton(compareBtn, busyWhy || noItemWhy || (!best ? 'Pin a Best image first (B)' : ''));
  }
  triageHoldButton(triageEl('undo'), busyWhy || (!state.undoStack.length ? 'Nothing to undo' : ''));

  const loadMoreBtn = triageEl('load-more');
  if (loadMoreBtn) {
    loadMoreBtn.hidden = !state.hasMore;
    triageHoldButton(loadMoreBtn, busyWhy);
  }
}

// ----------------------------------------------------------------- actions

async function triageKeep() {
  const state = triageState;
  if (!state) return;
  if (state.busy) { triageShowStatus('Wait for the current action to finish.'); return; }
  const rec = triageCurrent(state);
  if (!rec) { triageShowStatus('All loaded images have been reviewed.'); return; }
  if (rec.binned_at) { triageShowError(`#${rec.id} is in the recycle bin; undo or skip it.`); return; }

  const held = triageFavoriteReason([rec.id]);
  if (held) { triageShowError(`${held}.`); return; }

  state.busy = true;
  triageShowError('');
  if (typeof favoriteWriteIds !== 'undefined') favoriteWriteIds.add(rec.id);
  renderTriage();
  try {
    if (typeof syncFavoriteWriteHolds === 'function') syncFavoriteWriteHolds([rec.id]);
    await api(`/api/images/${rec.id}/favorite?value=true`, { method: 'POST' });
    triageApplyDecision(state, 'keep', rec);
    triageSyncFavoriteEverywhere(rec.id, true);
    state.dirty = true;
    triageShowStatus(`Kept & starred #${rec.id}.`);
  } catch (err) {
    if (typeof imageGone === 'function' && imageGone(err)) {
      const binned = typeof imageBinned === 'function' && imageBinned(err);
      if (typeof forgetImages === 'function') forgetImages([rec.id], { binned });
      if (binned) rec.binned_at = new Date().toISOString();
      state.dirty = true;
      triageShowError(`#${rec.id} was already ${binned ? 'in the recycle bin' : 'deleted'}.`);
    } else {
      triageShowError(err?.message || 'Could not star image.');
    }
  } finally {
    if (typeof favoriteWriteIds !== 'undefined') favoriteWriteIds.delete(rec.id);
    if (typeof syncFavoriteWriteHolds === 'function') syncFavoriteWriteHolds([rec.id]);
    state.busy = false;
    if (triageState === state) renderTriage();
  }
}

async function triageBin() {
  const state = triageState;
  if (!state) return;
  if (state.busy) { triageShowStatus('Wait for the current action to finish.'); return; }
  const rec = triageCurrent(state);
  if (!rec) { triageShowStatus('All loaded images have been reviewed.'); return; }
  if (rec.binned_at) { triageShowError(`#${rec.id} is already in the recycle bin.`); return; }

  const held = triageBinReason([rec.id]);
  if (held) { triageShowError(`${held}.`); return; }

  state.busy = true;
  triageShowError('');
  if (typeof binWriteIds !== 'undefined') binWriteIds.add(rec.id);
  renderTriage();
  try {
    if (typeof syncBinWriteHolds === 'function') syncBinWriteHolds([rec.id]);
    const result = await api('/api/images/bin', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ids: [rec.id] }),
    });
    const missing = Array.isArray(result?.missing) && result.missing.includes(rec.id);
    const already = Array.isArray(result?.already) && result.already.includes(rec.id);
    const wasBest = state.bestId === rec.id;

    if (missing) {
      if (typeof forgetImages === 'function') forgetImages([rec.id]);
      state.dirty = true;
      state.index = Math.min(state.items.length, state.index + 1);
      if (wasBest) { state.bestId = null; state.comparing = false; }
      triageShowError(`#${rec.id} was already deleted.`);
    } else if (already) {
      if (typeof keepBinned === 'function') keepBinned(rec);
      if (typeof forgetImages === 'function') forgetImages([rec.id], { binned: true });
      rec.binned_at = new Date().toISOString();
      state.dirty = true;
      state.index = Math.min(state.items.length, state.index + 1);
      if (wasBest) { state.bestId = null; state.comparing = false; }
      triageShowStatus(`#${rec.id} was already in the recycle bin.`);
    } else {
      if (typeof keepBinned === 'function') keepBinned(rec);
      if (typeof forgetImages === 'function') forgetImages([rec.id], { binned: true });
      rec.binned_at = new Date().toISOString();
      triageApplyDecision(state, 'bin', rec);
      state.dirty = true;
      triageShowStatus(wasBest
        ? `Moved #${rec.id} to the recycle bin. Best cleared.`
        : `Moved #${rec.id} to the recycle bin.`);
    }
    if (typeof loadRuns === 'function') void loadRuns();
    if (typeof syncBin === 'function') void syncBin();
  } catch (err) {
    triageShowError(err?.message || 'Could not move image to the recycle bin.');
  } finally {
    if (typeof binWriteIds !== 'undefined') binWriteIds.delete(rec.id);
    if (typeof syncBinWriteHolds === 'function') syncBinWriteHolds([rec.id]);
    state.busy = false;
    if (triageState === state) renderTriage();
  }
}

function triageSkip() {
  const state = triageState;
  if (!state) return;
  if (state.busy) { triageShowStatus('Wait for the current action to finish.'); return; }
  const rec = triageCurrent(state);
  if (!rec) { triageShowStatus('All loaded images have been reviewed.'); return; }
  triageApplyDecision(state, 'skip', rec);
  triageShowError('');
  triageShowStatus(`Skipped #${rec.id}.`);
  renderTriage();
}

function triageSetBest() {
  const state = triageState;
  if (!state) return;
  if (state.busy) { triageShowStatus('Wait for the current action to finish.'); return; }
  const rec = triageCurrent(state);
  if (!rec) { triageShowStatus('All loaded images have been reviewed.'); return; }
  if (rec.binned_at) { triageShowError(`#${rec.id} is in the recycle bin; restore it to pin as Best.`); return; }
  if (state.bestId === rec.id) {
    triageShowStatus(`#${rec.id} is already pinned as Best.`);
    return;
  }
  triageApplyDecision(state, 'best', rec);
  triageShowError('');
  triageShowStatus(`Pinned #${rec.id} as Best.`);
  renderTriage();
}

function triageToggleCompare() {
  const state = triageState;
  if (!state) return;
  if (state.busy) { triageShowStatus('Wait for the current action to finish.'); return; }
  const best = triageBest(state);
  if (!best) {
    triageShowError('Pin a Best image first (B) to compare.');
    renderTriage();
    return;
  }
  state.comparing = !state.comparing;
  triageShowError('');
  triageShowStatus(state.comparing ? `Comparing with Best (#${best.id}).` : 'Closed Best comparison.');
  renderTriage();
}

async function triageUndo() {
  const state = triageState;
  if (!state) return;
  if (state.busy) { triageShowStatus('Wait for the current action to finish.'); return; }
  const entry = state.undoStack.at(-1);
  if (!entry) { triageShowStatus('Nothing to undo.'); return; }

  triageShowError('');
  if (entry.kind === 'skip') {
    triageUndoEntry(state);
    triageRevertEntry(state, entry);
    triageShowStatus(`Undid Skip on #${entry.id}.`);
    renderTriage();
    return;
  }
  if (entry.kind === 'best') {
    triageUndoEntry(state);
    triageRevertEntry(state, entry);
    triageShowStatus(state.bestId != null ? `Restored Best to #${state.bestId}.` : `Unpinned Best (#${entry.id}).`);
    renderTriage();
    return;
  }
  if (entry.kind === 'keep') {
    const held = triageFavoriteReason([entry.id]);
    if (held) { triageShowError(`${held}.`); return; }
    state.busy = true;
    if (typeof favoriteWriteIds !== 'undefined') favoriteWriteIds.add(entry.id);
    renderTriage();
    try {
      if (typeof syncFavoriteWriteHolds === 'function') syncFavoriteWriteHolds([entry.id]);
      await api(`/api/images/${entry.id}/favorite?value=${entry.prevFavorite}`, { method: 'POST' });
      triageUndoEntry(state);
      triageRevertEntry(state, entry);
      triageSyncFavoriteEverywhere(entry.id, entry.prevFavorite);
      state.dirty = true;
      triageShowStatus(`Undid Keep on #${entry.id}.`);
      if (typeof loadRuns === 'function') void loadRuns();
    } catch (err) {
      triageShowError(err?.message || 'Could not undo Keep.');
    } finally {
      if (typeof favoriteWriteIds !== 'undefined') favoriteWriteIds.delete(entry.id);
      if (typeof syncFavoriteWriteHolds === 'function') syncFavoriteWriteHolds([entry.id]);
      state.busy = false;
      if (triageState === state) renderTriage();
    }
    return;
  }
  if (entry.kind === 'bin') {
    const held = triageBinReason([entry.id]);
    if (held) { triageShowError(`${held}.`); return; }
    state.busy = true;
    if (typeof binWriteIds !== 'undefined') binWriteIds.add(entry.id);
    renderTriage();
    try {
      if (typeof syncBinWriteHolds === 'function') syncBinWriteHolds([entry.id]);
      const result = await api('/api/images/restore', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ids: [entry.id] }),
      });
      const missing = Array.isArray(result?.missing) && result.missing.includes(entry.id);
      triageUndoEntry(state);
      if (missing) {
        if (typeof forgetImages === 'function') forgetImages([entry.id]);
        triageShowError(`#${entry.id} was already deleted and cannot be restored.`);
      } else {
        triageRevertEntry(state, entry);
        if (typeof unforgetImages === 'function') unforgetImages([entry.id]);
        state.dirty = true;
        triageShowStatus(`Restored #${entry.id} from the recycle bin.`);
      }
      if (typeof loadRuns === 'function') void loadRuns();
      if (typeof syncBin === 'function') void syncBin();
    } catch (err) {
      triageShowError(err?.message || 'Could not restore image from the recycle bin.');
    } finally {
      if (typeof binWriteIds !== 'undefined') binWriteIds.delete(entry.id);
      if (typeof syncBinWriteHolds === 'function') syncBinWriteHolds([entry.id]);
      state.busy = false;
      if (triageState === state) renderTriage();
    }
  }
}

function triagePrev() {
  const state = triageState;
  if (!state) return;
  if (state.busy) { triageShowStatus('Wait for the current action to finish.'); return; }
  if (state.index <= 0) {
    triageShowStatus('This is the first image.');
    return;
  }
  triageMove(state, -1);
  triageShowError('');
  renderTriage();
}

function triageSetZoom(zoom) {
  const state = triageState;
  if (!state) return;
  state.zoom = zoom === 'one' ? 'one' : 'fit';
  renderTriage();
}

async function triageLoadMore() {
  const state = triageState;
  if (!state || state.busy) return;
  if (!state.hasMore) {
    triageShowStatus('All gallery images are loaded.');
    renderTriage();
    return;
  }
  state.busy = true;
  triageShowError('');
  triageShowStatus('Loading more images…');
  renderTriage();
  try {
    if (typeof loadGallery === 'function') await loadGallery();
    const added = triageAppendItems(state, galleryRecords, { total, hasMore: galleryMore });
    triageShowStatus(added ? `Loaded ${plural(added, 'more image')}.` : 'No additional images loaded.');
  } catch (err) {
    triageShowError(err?.message || 'Could not load more images.');
  } finally {
    state.busy = false;
    if (triageState === state) renderTriage();
  }
}

function triageDispatchAction(action) {
  switch (action) {
    case 'keep': void triageKeep(); break;
    case 'skip': triageSkip(); break;
    case 'bin': void triageBin(); break;
    case 'best': triageSetBest(); break;
    case 'compare': triageToggleCompare(); break;
    case 'undo': void triageUndo(); break;
    case 'prev': triagePrev(); break;
    case 'fit': triageSetZoom('fit'); break;
    case 'one': triageSetZoom('one'); break;
    default: break;
  }
}

// ---------------------------------------------------------------- lifecycle

function openTriage(opener = document.activeElement) {
  const dialog = triageEl('');
  if (!dialog || dialog.open) return false;
  const reason = triageHeldReason();
  if (reason) {
    showError(`${reason}.`, true, { slot: els.galleryError });
    return false;
  }
  const sheet = $('gallery-more-sheet');
  if (sheet?.open && typeof closeGallerySheetFor === 'function') closeGallerySheetFor(sheet);

  const live = triageLiveGalleryRecords();
  triageState = createTriageState(live, {
    total: Math.max(total, live.length),
    hasMore: galleryMore,
  });
  triageDiffKey = null;
  triageDiffEl = null;
  triageState.opener = opener;
  triageShowError('');
  triageShowStatus('Use F/K to keep, Space/→ to skip, X/Del to bin, B for Best, C to compare, Z to undo.');
  dialog.showModal();
  const stage = triageEl('stage');
  if (stage?.focus) stage.focus({ preventScroll: true });
  renderTriage();
  return true;
}

function initTriage() {
  const dialog = triageEl('');
  if (!dialog) return;

  const rememberTitle = (id) => {
    const el = triageEl(id);
    if (el && el.dataset.triageTitle === undefined) el.dataset.triageTitle = el.title || '';
    return el;
  };

  for (const name of ['prev', 'keep', 'skip', 'bin', 'best', 'compare', 'undo', 'load-more', 'done-starred', 'done-bin']) {
    rememberTitle(name);
  }

  const openerBtn = $('btn-triage');
  if (openerBtn) openerBtn.onclick = () => openTriage(openerBtn);

  const closeBtn = triageEl('close');
  if (closeBtn) closeBtn.onclick = () => dialog.close();
  const doneClose = triageEl('done-close');
  if (doneClose) doneClose.onclick = () => dialog.close();

  const zoomFit = triageEl('zoom-fit');
  if (zoomFit) zoomFit.onclick = () => triageSetZoom('fit');
  const zoomOne = triageEl('zoom-one');
  if (zoomOne) zoomOne.onclick = () => triageSetZoom('one');

  const prevBtn = triageEl('prev');
  if (prevBtn) prevBtn.onclick = triagePrev;
  const keepBtn = triageEl('keep');
  if (keepBtn) keepBtn.onclick = () => { void triageKeep(); };
  const skipBtn = triageEl('skip');
  if (skipBtn) skipBtn.onclick = triageSkip;
  const binBtn = triageEl('bin');
  if (binBtn) binBtn.onclick = () => { void triageBin(); };
  const bestBtn = triageEl('best');
  if (bestBtn) bestBtn.onclick = triageSetBest;
  const compareBtn = triageEl('compare');
  if (compareBtn) compareBtn.onclick = triageToggleCompare;
  const undoBtn = triageEl('undo');
  if (undoBtn) undoBtn.onclick = () => { void triageUndo(); };
  const loadMoreBtn = triageEl('load-more');
  if (loadMoreBtn) loadMoreBtn.onclick = () => { void triageLoadMore(); };

  const doneStarred = triageEl('done-starred');
  if (doneStarred) {
    doneStarred.onclick = () => {
      const counts = triageState ? triageCounts(triageState) : { kept: 0 };
      if (!counts.kept) { triageShowStatus('No images were kept in this session.'); return; }
      dialog.close();
      if (typeof applyGalleryFilter === 'function') {
        void applyGalleryFilter({
          query: '',
          favorites: true,
          all_models: !!els.allModels?.checked,
          bin: false,
        });
      }
    };
  }

  const doneBin = triageEl('done-bin');
  if (doneBin) {
    doneBin.onclick = () => {
      const counts = triageState ? triageCounts(triageState) : { binned: 0 };
      if (!counts.binned) { triageShowStatus('No images were binned in this session.'); return; }
      dialog.close();
      if (typeof enterBin === 'function' && !binMode) enterBin();
    };
  }

  const doneRestart = triageEl('done-restart');
  if (doneRestart) {
    doneRestart.onclick = () => {
      const state = triageState;
      if (!state) return;
      const live = state.items.filter((rec) => !rec.binned_at);
      if (!live.length) {
        triageShowStatus('No remaining live images to restart.');
        return;
      }
      const next = createTriageState(live, { total: state.total, hasMore: state.hasMore });
      next.opener = state.opener;
      next.dirty = state.dirty;
      triageState = next;
      triageShowError('');
      triageShowStatus('Restarted triage from the first remaining image.');
      renderTriage();
    };
  }

  dialog.addEventListener('keydown', (event) => {
    if (event.key === ' ' && event.target?.closest?.('button, a, summary, [role="button"]')) return;
    const action = triageKeyAction(event);
    if (!action) return;
    event.preventDefault();
    triageDispatchAction(action);
  });

  dialog.addEventListener('close', () => {
    if (dialog.open) return;
    const closed = triageState;
    triageState = null;
    triageImageSrc(triageEl('current-img'), null);
    triageImageSrc(triageEl('best-img'), null);
    const diffEl = triageEl('diff');
    triageDiffKey = null;
    triageDiffEl = null;
    if (diffEl) {
      diffEl.hidden = true;
      diffEl.replaceChildren();
    }
    if (closed?.dirty) {
      if (typeof syncGalleryEmpty === 'function') syncGalleryEmpty();
      if (typeof loadRuns === 'function') void loadRuns();
      if (typeof syncBin === 'function') void syncBin();
    }
    syncTriageButton();
    const opener = closed?.opener;
    if (opener?.isConnected && document.activeElement === document.body) {
      opener.focus({ preventScroll: true });
    }
  });

  if (typeof bindDialogBackdropClose === 'function') {
    bindDialogBackdropClose(dialog, () => dialog.close());
  }
  syncTriageButton();
}
