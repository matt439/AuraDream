// AuraDream's page script: the recycle bin.
// Declarations only; state.js has the shared-global load-order contract.
'use strict';

// Same-page lifecycle requests own either explicit ids or the broad scope of
// Delete unstarred/Empty bin through response application. Bundle & clear has
// separate ownership; other clients and uncertain outcomes have no retry.
const binWriteIds = new Set();
let binBroadOwner = null;

function binBroadWriteReason() {
  const clear = bundleClearHold();
  if (clear) return clear;
  return (binBroadOwner || binWriteIds.size)
    ? 'Wait for the current recycle bin change to finish' : '';
}

function binWriteReason(ids) {
  const clear = bundleClearHold();
  if (clear) return clear;
  if (binBroadOwner) return binBroadWriteReason();
  return ids.some((id) => binWriteIds.has(id))
    ? 'Wait for the current recycle bin change to finish' : '';
}

// The ids are explicit even while a control is detached. Notes can restore a
// whole group, and lineage Restore owns the source's id, not its pass's.
function syncBinWriteButton(button, ids, title = button.dataset.binWriteTitle ?? button.title) {
  button.dataset.binWriteIds = ids.join(',');
  button.dataset.binWriteTitle = title;
  const held = binWriteReason(ids);
  button.setAttribute('aria-disabled', String(!!held));
  button.title = held || title;
}

// A note's own Restore keeps its words, nodes, focus and geometry when held.
// The existing polite gallery/lightbox channel says the wait reason instead.
function showBinWriteHold(held) {
  const restore = document.activeElement?.closest?.('[data-bin-restore]');
  if (restore) sayGalleryAction(held + '.');
  else showError(held + '.', true, { slot: els.galleryError });
}

function syncBinWriteHolds(ids = null) {
  document.querySelectorAll('[data-bin-write-ids]').forEach((button) => {
    const affected = button.dataset.binWriteIds.split(',').map(Number);
    if (!ids || affected.some((id) => ids.includes(id))) syncBinWriteButton(button, affected);
  });
  if (els.lightbox.open && (!ids || ids.includes(lbList[lbIndex]?.id))) syncLightboxBinWriteHold();
  syncDeleteUnstarredHold();
  syncEmptyBin();
  syncRestorePicked();
  syncPickedButton();
  syncBundleControls();
}

// The page's delete - a card's ⌦, the viewer's, the lightbox's Delete and
// Del, Delete unstarred - moves images to the recycle bin rather than off the
// disk (`POST /api/images/bin`), so it asks nothing: the note it leaves under
// the gallery's head has Restore, and the bin itself is a view of the gallery
// (Bin, in the footer row) where an image is restored, or deleted for good
// after a question (Delete permanently, Empty recycle bin). An image in the
// bin is gone from everything live - the gallery, references, refine sources,
// stars, runs - and the server says so; its PNG stays where it was until the
// bin is emptied.
//
// The bin view is the gallery's grid on `/api/gallery/bin` (galleryEndpoint):
// every checkpoint's, newest id first, under the search box. The gallery's
// controls that have no meaning there - Sheet, Starred, Runs, Gallery beside,
// Re-render, Swap tags…, Refine…, More seeds… - are held with BIN_HELD as
// their title, never disabled; Delete unstarred gives its place to Restore
// picked and Empty recycle bin. Not remembered: a reload is the gallery.
let binMode = false;
const BIN_HELD = 'Not in the recycle bin — leave it with Bin';
// The bin's size as the server last said it (`/api/gallery/bin/summary`):
// the footer's count, Empty recycle bin's hold.
let binCount = 0;
let purgingPicked = false;
// The records this page binned, by id, as they were on the page - the grid's,
// the viewer's and #recent's copies, and the grid's query (`galleryEpoch`) at
// the time: a Restore puts each back where it was, while that is still the
// query shown (unforgetImages).
const binnedRecs = new Map();

function keepBinned(rec) {
  const find = (list) => list.find((r) => r.id === rec.id) ?? null;
  binnedRecs.set(rec.id, {
    gallery: find(galleryRecords), viewer: find(viewerRecords), session: find(sessionRecords), epoch: galleryEpoch,
  });
}

// What the server would refuse an image in the bin - a star, a refine - said
// before asking, where a gallery control says things. True where refused.
function refuseBinned(rec, what) {
  if (!rec?.binned_at) return false;
  showError(`#${rec.id} is in the recycle bin; restore it to ${what} it.`, true, { slot: els.galleryError });
  return true;
}

// The footer's count and title, and Empty recycle bin's hold, from the
// server's summary. Asked at load and after everything that moves the bin.
let binSyncEpoch = 0;
async function syncBin() {
  const epoch = ++binSyncEpoch;
  let found;
  try { found = await api('/api/gallery/bin/summary'); } catch { return null; }
  if (epoch === binSyncEpoch) showBinCount(found);
  return found;
}

function showBinCount(found) {
  binCount = found.records;
  const count = els.bin.querySelector('.count');
  const text = binCount ? ` ${binCount}` : '';
  if (count.textContent !== text) count.textContent = text;
  els.bin.setAttribute('aria-label', binCount ? `Recycle bin, ${plural(binCount, 'image')}` : 'Recycle bin');
  els.bin.title = binCount
    ? `Recycle bin: ${plural(binCount, 'image')} (${humanBytes(found.bytes)}). Restore them, or empty it to delete from disk`
    : 'Recycle bin: empty. Deleted images wait here until it is emptied';
  syncEmptyBin();
}

// Empty recycle bin's age scope (#bin-age): '' for all of it, else the days
// an image must have been in the bin. The server fixes the cutoff and counts
// what it covers when Empty is pressed, so the title cannot give a number.
function binAgeDays() {
  return +els.binAge.value || 0;
}

function syncEmptyBin() {
  const days = binAgeDays();
  const why = binBroadWriteReason() || (binCount ? '' : 'The recycle bin is empty');
  els.emptyBin.setAttribute('aria-disabled', String(!!why));
  els.emptyBin.title = why || (days
    ? `Delete the images binned more than ${days} days ago from disk, after a confirmation that counts them`
    : `Delete all ${plural(binCount, 'image')} in the recycle bin from disk, after a confirmation`);
}

function syncRestorePicked() {
  const ids = selectedIds();
  const n = ids.length;
  const why = !n ? 'Pick images with Select to restore them' : binWriteReason(ids);
  els.restorePicked.setAttribute('aria-disabled', String(!!why));
  els.restorePicked.title = why || `Move the ${n === 1 ? 'picked image' : `${n} picked images`} back to the gallery`;
  syncPurgePicked();
}

function syncPurgePicked() {
  const n = selectedIds().length;
  const why = purgingPicked ? 'Wait for the picked images to be deleted'
    : !binMode ? BIN_HELD : !n ? 'Pick images with Select to delete them permanently' : binWriteReason(selectedIds());
  els.purgePicked.setAttribute('aria-disabled', String(!!why));
  els.purgePicked.title = why || `Delete only the ${plural(n, 'picked image')} from disk, after a confirmation`;
}

// Everything that reads differently in the bin: Bin pressed, the head's
// name, Delete unstarred's place, and the held controls with their reason.
// A checkbox's title is its label's.
function syncBinControls() {
  els.bin.setAttribute('aria-pressed', String(binMode));
  els.bin.classList.toggle('active', binMode);
  els.library.classList.toggle('in-bin', binMode);
  els.galleryTitle.textContent = binMode ? 'Recycle bin' : 'Gallery';
  $('btn-gallery-import').hidden = binMode;
  els.emptyBin.hidden = els.binAge.hidden = els.restorePicked.hidden = els.purgePicked.hidden = !binMode;
  const binAgeLabel = $('bin-age-label');
  if (binAgeLabel) binAgeLabel.hidden = !binMode;
  // Hide structurally inapplicable gallery controls while viewing the recycle bin,
  // while keeping aria-disabled + reason intact for programmatic guards.
  for (const el of [
    els.sheetBtn, els.favOnly.closest('label'), els.allModels.closest('label'),
    els.runList, els.besideTick.closest('label'),
    els.picked, els.swap, els.refineBatch, els.moreSeeds,
  ]) {
    if (el) el.hidden = binMode;
  }
  for (const el of [els.sheetBtn, els.favOnly]) {
    const titled = el.type === 'checkbox' ? el.closest('label') : el;
    if (binMode) {
      titled.dataset.binTitle ??= titled.title;
      titled.title = BIN_HELD;
    } else if (titled.dataset.binTitle !== undefined) {
      titled.title = titled.dataset.binTitle;
      delete titled.dataset.binTitle;
    }
  }
  for (const el of [els.sheetBtn, els.favOnly, els.runList, els.besideTick]) {
    if (binMode) el.setAttribute('aria-disabled', 'true');
    else el.removeAttribute('aria-disabled');
  }
  // Their own titles follow the bin (runs.js, gallery.js).
  syncRunList();
  syncBesideTitle();
  // At once: the bin's buttons take Delete unstarred's place as it goes.
  syncDeleteUnstarred(true);
  // Re-render, and Swap tags, Refine… and More seeds… through it.
  syncRerender(true);
  syncEmptyBin();
  syncRestorePicked();
  if (typeof syncTriageButton === 'function') syncTriageButton();
  // The Picked menu is the gallery's picks' (gallery-select.js).
  syncPickedButton();
}

// A press on a held control: nothing changes, and the gallery's line says
// why. Taken before the control's own handlers - and a checkbox's tick, a
// select's list - can act.
function refuseInBin(e) {
  if (!binMode) return;
  e.preventDefault();
  e.stopImmediatePropagation();
  showError(`${BIN_HELD}.`, true, { slot: els.galleryError });
}

// The gallery's grid on the bin: the selection is the gallery's, and is set
// aside until the bin is left (the bin's picks are its own, for Restore
// picked); an open sheet closes, putting back the search it replaced; the
// search box stays, and narrows the bin as it does the gallery.
function enterBin() {
  if (binMode) return;
  binMode = true;
  outsideView = null;
  stashSelection();
  syncBinControls();
  if (sheetMode) void setSheet(false);
  else void resetGallery();
  void syncBin();
}

// Back to the gallery's own state, for the caller to query: Bin pressed
// again, Show all, a sheet opened, a search from the lightbox, the Models
// picker's See all. The bin's picks go and the gallery's come back, less any
// binned or deleted meanwhile; one restored from the bin is not added.
// Answers whether it was in the bin.
function leaveBin() {
  if (!binMode) return false;
  binMode = false;
  // Read before the gallery's own records replace the bin's: a pick another
  // tab binned is a card this view showed.
  unstashSelection(new Set(galleryRecords.filter((r) => r.binned_at).map((r) => r.id)));
  syncBinControls();
  return true;
}

function toggleBin() {
  if (binMode) { leaveBin(); void resetGallery(); } else enterBin();
}

// "binned today", "binned 1 day ago", "binned N days ago": whole days,
// rounded down, from binned_at (ISO UTC, gallery_delete._now) to the page's
// clock now, so a card saying 7 days is older than Older than 7 days' cutoff.
// Presentation only, never sent back: the server fixes what a scoped Empty
// takes. A future stamp (another machine's clock) is today; one that does
// not parse is '' - a scoped Empty keeps it too. Worked out as the card
// renders, not kept up to date while the bin stays open.
function binnedAge(rec, now = Date.now()) {
  const at = Date.parse(rec.binned_at);
  if (!Number.isFinite(at)) return '';
  const days = Math.max(0, Math.floor((now - at) / 86400000));
  return days === 0 ? 'binned today' : `binned ${plural(days, 'day')} ago`;
}

// The bin's card: its picture opens or is picked as a gallery card's is
// (cardPress), and two tools - ↶ Restore, and ⌦ Delete permanently, last,
// which asks first. No star, Reuse, ❐ or ⊞: the image is gone from all
// they act on until it is restored.
function binCard(div, img, rec) {
  div.classList.add('binned');
  img.removeAttribute('aria-keyshortcuts');
  const restore = tool('↶', `Restore #${rec.id}`, () => { void restoreImages([rec.id]); }, 'Restore', 'ico-undo');
  restore.classList.add('restore');
  syncBinWriteButton(restore, [rec.id]);
  const del = tool('⌦', `Delete #${rec.id} permanently`, () => deleteImage(rec), 'Delete permanently', 'ico-trash');
  del.classList.add('del');
  syncBinWriteButton(del, [rec.id]);
  const tools = document.createElement('div');
  tools.className = 'tools';
  Object.assign(tools.dataset, { n: rec.id, size: `${rec.width}×${rec.height}`, seed: rec.seed });
  // How long ago it was binned, after the seed in the hover/focus caption
  // (styles/bin.css) and in the image's name, which the caption is hidden
  // from. Nothing where binned_at does not parse. A narrow card's caption
  // breaks before the words, never inside them.
  const age = binnedAge(rec);
  if (age) {
    tools.dataset.binned = age.replaceAll(' ', '\u00a0');
    // A phone's card shows the age alone, on its foot ("3 days ago").
    tools.dataset.age = age.replace(/^binned /, '').replaceAll(' ', '\u00a0');
    const subject = rec.imported_name ? `Imported image, ${rec.imported_name}` : rec.prompt;
    img.setAttribute('aria-label', `Open #${rec.id}, ${age}: ${subject}`);
  }
  tools.append(restore, del);
  div.append(img, tools);
  cardStops(div, rec.id === galleryCurrent);
  syncCardSelected(div);
  return div;
}

// The undo for the page's delete: "Moved #12 to the recycle bin." and a
// Restore, under the gallery's head (and over the lightbox, where it is
// noteLightboxDelete's). A run of deletes adds to the one note while it is
// still the one shown; any other message ends it.
let binNote = null;
function noteBinned(recs, { also = '', fromLightbox = false } = {}) {
  const fresh = recs.map((r) => r.id);
  const still = binNote && !els.galleryError.hidden && els.galleryError.textContent === binNote.shown;
  const ids = still ? [...binNote.ids, ...fresh.filter((id) => !binNote.ids.includes(id))] : fresh;
  const names = ids.length > 6 ? plural(ids.length, 'image') : imageNames(ids);
  const text = `Moved ${names} to the recycle bin.${also}`;
  const decorate = (slot) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'ghost tiny';
    button.textContent = 'Restore';
    button.title = `Move ${names} back to the gallery`;
    button.dataset.binRestore = '';
    syncBinWriteButton(button, ids);
    button.onclick = () => { void restoreImages(ids); };
    appendSlotAction(slot, ' ', button);
  };
  if (fromLightbox) noteLightboxDelete(text, decorate);
  else {
    showError(text, true, { slot: els.galleryError });
    decorate(els.galleryError);
  }
  binNote = { ids, shown: els.galleryError.textContent };
}

// Out of the bin and back in the gallery, usable again at once. In the bin
// view each card leaves (a tombstone, "Restored · #N"); a card or tile this
// page binned comes back in its own box (unforgetImages). Answers the
// server's answer, or null where it refused.
async function restoreImages(ids, { fromLightbox = els.lightbox.open } = {}) {
  const slot = { slot: els.galleryError };
  ids = [...new Set(ids)];
  const held = binWriteReason(ids);
  if (held) { showBinWriteHold(held); return null; }
  for (const id of ids) binWriteIds.add(id);
  try {
    syncBinWriteHolds(ids);
    let result;
    try {
      result = await api('/api/images/restore', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ids }),
      });
    } catch (err) {
      showError(err.message, false, slot);
      return null;
    }
    const { restored, not_binned: notBinned, missing } = result;
    // Out of the bin either way: restored here, or elsewhere first, or gone.
    if (binMode) {
      dropFromBinView([...restored, ...notBinned], 'Restored');
      dropFromBinView(missing, 'Deleted');
    }
    // Restored elsewhere first is live all the same; emptied elsewhere is gone
    // for good, which the passes of it and the tombstones now say ("(deleted)").
    unforgetImages([...restored, ...notBinned]);
    const also = missing.length ? forgetImages(missing) : '';
    const are = (list) => (list.length === 1 ? 'was' : 'were');
    // Named up to six, as noteBinned does, else counted: a Restore picked over
    // hundreds was one alert reading out every id.
    const names = (list) => (list.length > 6 ? plural(list.length, 'image') : imageNames(list));
    const said = [
      restored.length ? `Restored ${names(restored)}.` : '',
      notBinned.length ? `${names(notBinned)} ${are(notBinned)} not in the recycle bin.` : '',
      missing.length ? `${names(missing)} ${are(missing)} already deleted.` : '',
    ].filter(Boolean).join(' ') + also;
    if (fromLightbox && els.lightbox.open) noteLightboxDelete(said);
    else showError(said, true, slot);
    // A run comes back to the Runs picker with its images.
    loadRuns();
    void syncBin();
    return result;
  } finally {
    for (const id of ids) binWriteIds.delete(id);
    syncBinWriteHolds(ids);
  }
}

// The bin view's cards for these ids gone from it, each a tombstone in its
// box, as forgetImages leaves the gallery's: the records, the count, the
// selection, the keyboard's card and focus, and the lightbox walking them.
function dropFromBinView(ids, word) {
  const out = new Set(ids);
  if (!out.size) return;
  const focused = document.activeElement;
  const current = currentCard();
  let lost = null;
  els.gallery.querySelectorAll('.card[data-id]').forEach((el) => {
    if (!out.has(+el.dataset.id)) return;
    const held = el.contains(focused);
    tombstone(el, word);
    if (held) lost = el;
  });
  const before = galleryRecords.length;
  for (let at = galleryRecords.length - 1; at >= 0; at--) if (out.has(galleryRecords[at].id)) galleryRecords.splice(at, 1);
  if (galleryRecords.length !== before) {
    total -= before - galleryRecords.length;
    els.count.textContent = total ? `(${total})` : '';
    syncGalleryEmpty();
  }
  forgetSelected(out, { stashed: false });
  if (current?.classList.contains('gone')) makeCurrent(liveNeighbour(current));
  if (lost) {
    const next = liveNeighbour(lost);
    if (next) next.querySelector('img')?.focus();
  }
  if (lbList === galleryRecords) lightboxAfterGone();
}

// Delete permanently, the bin's ⌦ and the lightbox's Delete on an image in
// the bin: after its question (confirmDelete), the row and the PNG for good.
async function deletePermanently(rec) {
  // Asked before the confirm, so it can name the passes - on any checkpoint.
  // A failed look asks without them; the delete then says what is wrong.
  let passes = null;
  try {
    passes = await api(`/api/gallery?limit=3&all_models=true&search=refine:${rec.id}`);
  } catch { /* asked without */ }
  if (!await confirmDelete(rec, passes)) return;
  // Keep the exact action captured before the question; never wait and then
  // replay a cached Delete after another targeted operation owns its id.
  if (!binWriteIds.has(rec.id) || !deleting.has(rec.id)) {
    showError('The image action changed. Nothing was deleted; look again.', false, { slot: els.galleryError });
    return;
  }
  const fromLightbox = els.lightbox.open;
  let already = false;
  try {
    await api(`/api/images/${rec.id}`, { method: 'DELETE' });
  } catch (err) {
    if (!imageGone(err)) {
      showError(err.message, false, { slot: els.galleryError });
      return;
    }
    already = true;
  }
  const also = forgetImages([rec.id]);
  const said = already ? `#${rec.id} was already deleted.` : `Deleted #${rec.id} (seed ${rec.seed}) from disk.`;
  if (fromLightbox && els.lightbox.open) noteLightboxDelete(said + also);
  else if (already || also) showError((already ? said + also : also).trim(), true, { slot: els.galleryError });
  void syncBin();
}

// Empty recycle bin: every image in it, every checkpoint's and whatever the
// search shows, deleted from disk after a question that says how many and
// how much, what of the live gallery leans on them, and whether a job is
// running. The images are pinned (`expected`, and `pin` for their ids): an
// image binned meanwhile - in another tab - refuses the whole delete, even
// where a Restore there kept the count the same. With an age in #bin-age,
// only the images binned more than that many days ago: the summary answers
// the cutoff (`before`) the server fixed, its count and pin are theirs, and
// the delete sends it back unchanged, so nothing that ages past it while
// the question is up is taken.
async function emptyBin() {
  const slot = { slot: els.galleryError };
  const held = binBroadWriteReason();
  if (held) { showError(held + '.', true, slot); return; }
  const owner = {};
  binBroadOwner = owner;
  try {
    syncBinWriteHolds();
    const days = binAgeDays();
    let found;
    try {
      found = await api(`/api/gallery/bin/summary${days ? `?older_than_days=${days}` : ''}`);
    } catch (err) {
      showError(err.message, false, slot);
      return;
    }
    // A scoped summary's count is not the bin's: the footer asks for its own.
    if (days) void syncBin(); else showBinCount(found);
    if (!found.bin_records && !found.records) { showError('The recycle bin is empty.', true, slot); return; }
    if (!found.records) {
      showError(`Nothing in the recycle bin was binned more than ${days} days ago.`, true, slot);
      return;
    }
    const n = found.records;
    const stay = days ? found.bin_records - n : 0;
    const inUse = found.sources_in_use.length;
    const message = [
      days ? `Permanently delete the ${plural(n, 'image')} binned more than ${days} days ago (${humanBytes(found.bytes)})?`
        : `Permanently delete all ${plural(n, 'image')} in the recycle bin (${humanBytes(found.bytes)})?`,
      ...(stay ? [`${stay === 1 ? '1 image binned since stays' : `${stay} images binned since stay`} in the recycle bin.`] : []),
      ...(els.search.value.trim() ? ['That is every one of them, not only those this search shows.'] : []),
      ...(inUse ? [`${inUse} of them ${inUse === 1 ? 'is' : 'are'} the source or a reference of an image outside the bin; `
        + `${inUse === 1 ? 'that' : 'those'} can't be made again.`] : []),
      ...(found.job_active ? ['A job is running; a cell that uses one of them will fail.'] : []),
      'This cannot be undone.',
    ].join('\n');
    if (!await askConfirm(message, { okLabel: days ? 'Delete older' : 'Empty bin' })) return;
    if (binBroadOwner !== owner) {
      showError('The recycle bin action changed. Nothing was deleted; look again.', false, slot);
      return;
    }
    let result;
    try {
      const pin = found.pin ? `&pin=${encodeURIComponent(found.pin)}` : '';
      const before = days ? `&before=${encodeURIComponent(found.before)}` : '';
      result = await api(`/api/gallery/bin?expected=${n}${pin}${before}`, { method: 'DELETE' });
    } catch (err) {
      // The bin changed since the question: shown again as it is now.
      if (err.status === 409 && binMode) await resetGallery();
      showError(err.message, false, slot);
      void syncBin();
      return;
    }
    const also = forgetImages(result.deleted);
    // Tombstones over an emptied bin say less than the bin's empty line; an
    // age-scoped one leaves the newer cards where they are, the deleted ones
    // tombstones in their boxes (forgetImages), as Delete picked permanently.
    if (binMode && !days) await resetGallery();
    const went = result.deleted.length;
    showError(days ? `Deleted ${plural(went, 'image')} binned more than ${days} days ago from the recycle bin.${also}`
      : `Deleted ${plural(went, 'image')} from the recycle bin.${also}`, true, slot);
    loadRuns();
    void syncBin();
  } finally {
    if (binBroadOwner === owner) binBroadOwner = null;
    syncBinWriteHolds();
  }
}

function restorePicked() {
  const ids = selectedIds();
  if (!ids.length) { showError('Pick images with Select to restore them.', true, { slot: els.galleryError }); return; }
  void restoreImages(ids);
}

// Only the bin's picks, pinned before the question. A changed local pick set
// or a restored/deleted row in another tab refuses the entire operation;
// missing rows still retire through forgetImages, as every permanent delete
// does, so the gallery's stashed picks and all held copies stay consistent.
async function purgePicked() {
  const slot = { slot: els.galleryError };
  syncPurgePicked();
  if (els.purgePicked.getAttribute('aria-disabled') === 'true') {
    showError(els.purgePicked.title + '.', true, slot);
    return;
  }
  const expected = selectedIds().sort((a, b) => a - b);
  for (const id of expected) binWriteIds.add(id);
  purgingPicked = true;
  try {
    syncBinWriteHolds(expected);
    let found;
    try { found = await api('/api/gallery/bin/summary'); }
    catch (err) { showError(err.message, false, slot); return; }
    const inUse = found.sources_in_use.filter((id) => expected.includes(id)).length;
    const message = [
      `Permanently delete the ${plural(expected.length, 'picked image')} from the recycle bin?`,
      'Only these picked images are deleted; other images in the recycle bin are kept.',
      ...(inUse ? [`${inUse} of them ${inUse === 1 ? 'is' : 'are'} the source or a reference of an image outside the bin; `
        + `${inUse === 1 ? 'that' : 'those'} can't be made again.`] : []),
      ...(found.job_active ? ['A job is running; a cell that uses one of them will fail.'] : []),
      'This cannot be undone.',
    ].join('\n');
    if (!await askConfirm(message, { okLabel: 'Delete permanently' })) return;
    const ids = selectedIds().sort((a, b) => a - b);
    if (!binMode || ids.length !== expected.length || ids.some((id, at) => id !== expected[at])
        || expected.some((id) => !binWriteIds.has(id))) {
      showError('The picked images changed. Nothing was deleted; look again.', false, slot);
      return;
    }
    let result;
    try {
      result = await api('/api/images/purge', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ids, expected_ids: expected }),
      });
    } catch (err) {
      const missing = err.body?.missing || [];
      const live = err.body?.not_binned || [];
      if (missing.length) forgetImages(missing);
      if (live.length) {
        dropFromBinView(live, 'Restored');
        unforgetImages(live);
      }
      const names = (list) => list.length > 6 ? plural(list.length, 'image') : imageNames(list);
      const also = [
        missing.length ? `${names(missing)} ${missing.length === 1 ? 'was' : 'were'} already deleted.` : '',
        live.length ? `${names(live)} ${live.length === 1 ? 'is' : 'are'} no longer in the recycle bin.` : '',
      ].filter(Boolean).join(' ');
      showError(`${err.message}${also ? ` ${also}` : ''}`, false, slot);
      void syncBin();
      return;
    }
    const also = forgetImages(result.deleted);
    showError(`Deleted ${plural(result.deleted.length, 'picked image')} permanently from the recycle bin.${also}`, true, slot);
    loadRuns();
    void syncBin();
  } finally {
    purgingPicked = false;
    for (const id of expected) binWriteIds.delete(id);
    syncBinWriteHolds(expected);
  }
}

function setupBin() {
  els.bin.onclick = toggleBin;
  els.emptyBin.onclick = () => {
    syncEmptyBin();
    if (els.emptyBin.getAttribute('aria-disabled') === 'true') {
      showError(els.emptyBin.title + '.', true, { slot: els.galleryError });
      return;
    }
    void emptyBin();
  };
  els.binAge.onchange = syncEmptyBin;
  els.restorePicked.onclick = restorePicked;
  els.purgePicked.onclick = () => { void purgePicked(); };
  onSelectionChange(syncRestorePicked);
  for (const el of [els.sheetBtn, els.favOnly, els.besideTick]) el.addEventListener('click', refuseInBin, true);
  els.runList.addEventListener('mousedown', refuseInBin, true);
  els.runList.addEventListener('keydown', (e) => {
    if (e.key !== 'Tab' && e.key !== 'Escape' && e.key !== 'Shift') refuseInBin(e);
  }, true);
  els.lbRestore.onclick = () => { const rec = lbList[lbIndex]; if (rec) void restoreImages([rec.id]); };
  els.emptyBin.classList.add('danger-ghost');
  els.purgePicked.classList.add('danger-ghost');
  syncBinControls();
  void syncBin();
}
