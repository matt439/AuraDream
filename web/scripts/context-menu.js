'use strict';

// The right-click menu on an image: a gallery card, a result tile in the
// viewer, a contact sheet's cell, the lightbox's picture. Its items are the
// image's own buttons - pressed for you, held and titled as they are, so a
// held item still says why when chosen - plus what no button does: copy the
// prompt, the seed or the picture, and open the PNG in a tab. A picked card - in select mode or
// picked with Ctrl or Shift outside it - gets the picks' actions instead. Shift with the right button, and every text
// box, keep the browser's own menu; the Menu key or Shift+F10 opens this one
// on the image focus is in. One menu, moved into the lightbox while that is
// up: a modal dialog leaves the page under it inert.

const ctxMenu = { host: null, opener: null, expanded: null, keyAt: -Infinity, pressAt: -Infinity, pressId: null, liftAt: -Infinity };

// What a right-click or the Menu key at `target` is over: the lightbox's
// stage, a live gallery card, a viewer result, a sheet's populated cell.
// Null for anything else, the recycle bin's cards and tombstones and a
// sheet's holes included.
function contextTarget(target) {
  if (!target?.closest) return null;
  if (els.lightbox.open) {
    if (!target.closest('#lb-stage')) return null;
    const rec = lbList[lbIndex];
    return rec ? { kind: 'lightbox', rec, host: els.lbStage } : null;
  }
  const card = target.closest('#gallery .card[data-id]');
  if (card) {
    const rec = galleryRecords.find((r) => r.id === +card.dataset.id);
    return rec && !rec.binned_at && !card.classList.contains('gone') ? { kind: 'card', rec, host: card } : null;
  }
  const figure = target.closest('#viewer figure[data-id]');
  if (figure) {
    const rec = viewerRecords.find((r) => r.id === +figure.dataset.id);
    const tile = figure.querySelector('.tile');
    return rec && tile?.querySelector('img') ? { kind: 'result', rec, host: tile } : null;
  }
  const cell = target.closest('#sheet-grid .sheet-cell[data-id]');
  if (cell) {
    const rec = sheetCellRecord(cell);
    return rec && !rec.binned_at ? { kind: 'sheet', rec, host: cell } : null;
  }
  return null;
}

// An item from a button of the page: its words here, its hold and reason
// from the button as they are now, and a choice is the button's press.
// Nothing for a button that is not there, or hidden on purpose.
function buttonItem(label, button, hint = '') {
  if (!button || button.hidden) return null;
  const held = button.getAttribute('aria-disabled') === 'true';
  if (button === els.lbRefine) hint = 'R';
  return { label, hint, held, title: button.title, run: () => button.click() };
}

// An item held as a button built for it would be, by that button's own
// sync function (Outpaint… and ❐ where the place has no such button).
function syncedItem(label, sync, run, hint = '') {
  const scratch = document.createElement('button');
  sync(scratch);
  return { label, hint, held: scratch.getAttribute('aria-disabled') === 'true', title: scratch.title, run };
}

const CLIPBOARD_NONE = 'The browser opens the clipboard only to a page at 127.0.0.1 or localhost';

// Clipboard completion owns feedback only, never the clipboard's actual order.
// The latest press per original host wins. A lightbox scope survives an ordinary
// redraw, but not a walk, a close or a fresh open of even the same record.
const copyFeedbackOwners = new WeakMap();
let lightboxCopyScope = null;

function syncLightboxCopyScope(rec = null, fresh = false) {
  if (!fresh && lightboxCopyScope?.rec === rec) return;
  const note = lightboxCopyScope?.note;
  // showError replaces the text node even for identical words. Preserve a
  // newer unrelated message, including one whose text happens to match ours.
  if (note && els.lbError.firstChild === note.node && els.lbError.textContent === note.text) {
    showError('', false, { slot: els.lbError, mirror: false });
  }
  lightboxCopyScope = rec ? { rec, note: null } : null;
}

function copyItem(label, title, write, host, said, rec) {
  const held = !navigator.clipboard || !window.isSecureContext;
  return {
    label, held, title: held ? CLIPBOARD_NONE : title,
    run: async () => {
      // Allocate at the actual press, not while a menu is merely constructed.
      // Normal menu closure happens before run() and does not retire a copy.
      const lightbox = host === els.lbStage;
      const scope = lightbox ? lightboxCopyScope : null;
      const owner = {};
      copyFeedbackOwners.set(host, owner);
      const current = () => copyFeedbackOwners.get(host) === owner && (lightbox
        ? !!scope && lightboxCopyScope === scope && scope.rec === rec
          && els.lightbox.open && lbList[lbIndex] === rec
        : host.isConnected && host.closest('[data-id]')?.dataset.id === String(rec.id)
          && !host.closest('.gone'));
      const report = (text, short = null) => {
        if (!current()) return;
        if (lightbox) {
          showError(text, true, { slot: els.lbError, mirror: false });
          scope.note = { text, node: els.lbError.firstChild };
        } else if (short) {
          // A card's delayed refusal must not cover an unrelated modal image.
          // One announced sentence; the local gist stays quiet as before.
          showError(text, true, { slot: els.galleryError, mirror: false });
          cardNote(host, short, { quiet: true });
        } else cardNote(host, text);
      };
      if (held) { report(`${CLIPBOARD_NONE}.`, 'No clipboard here'); return; }
      try {
        // Start the existing write inside this press, with no preflight await.
        await write();
        report(said);
      } catch (err) {
        report(`Could not copy: ${err?.message || err}.`, 'Copy failed');
      }
    },
  };
}

// The PNG as one clipboard item: the fetch is handed over as a promise, so
// the write starts inside the click that asked for it.
function copyImage(rec) {
  const png = fetchImageBlob(rec)
    .then((blob) => (blob.type === 'image/png' ? blob : new Blob([blob], { type: 'image/png' })));
  return navigator.clipboard.write([new ClipboardItem({ 'image/png': png })]);
}

// Use prompt: the record's prompt and negative prompt into their boxes
// (reuse.js's `usePrompt`), the seed and every setting left as they are.
// Held, saying why, on an instruction edit. From the lightbox it closes the
// lightbox, as Reuse does, so there is no stage left to say it on.
function usePromptItem(rec, host, lightbox) {
  const reason = usePromptReason(rec);
  return {
    label: 'Use prompt', held: !!reason,
    title: reason || `Put #${rec.id}'s prompt and negative prompt in their boxes; the seed and settings stay`,
    run: () => {
      if (reason) { refuseInCard(host, reason, 'Not a prompt'); return; }
      usePrompt(rec);
      if (!lightbox) cardNote(host, 'Prompt set');
    },
  };
}

function detailerMenuItem(rec) {
  return syncedItem('Detail faces/hands…', (b) => syncDetailerTool(b, rec), () => detailerFromCard(rec));
}

// The sheet shows this run already: its Show run as sheet is held.
const SHEET_SHOWS_RUN = 'The sheet shows this run already';

function imageItems({ kind, rec, host }) {
  const lightbox = kind === 'lightbox';
  const card = kind === 'card' ? host : null;
  // A sheet cell has its image and its star, nothing else: the card's other
  // buttons are syncedItems over the card's own sync functions.
  const sheet = kind === 'sheet' ? host : null;
  // A result's buttons are its figure's: the tile's row, and the column
  // beside it from 1800 px.
  const own = lightbox ? null : (card ?? sheet ?? host.closest('figure'));
  const find = (selector) => own?.querySelector(selector);
  const starred = !!rec.favorite;
  const at = referenceAt(rec.id);
  const shown = sheet && rec.run_id && sheetShownRun() === rec.run_id;
  const reuseText = `↻ ${typeof globalThis.reuseLabel === 'function' ? globalThis.reuseLabel(rec) : (rec.edit != null ? 'Edit by instruction…' : 'Reuse settings')}`;
  return [
    !lightbox && {
      label: 'Open', title: `Open #${rec.id} in the lightbox`,
      // A cell's own open: the lightbox walking the sheet, as its click does.
      run: () => (card ? openLightbox(rec, galleryRecords) : sheet ? sheet.querySelector('img')?.click()
        : openViewerImage(rec)),
    },
    // A gallery card's on a touch screen, outside Select (phone-select.js):
    // a long press is the way in with the card picked, where a mouse has
    // Ctrl+click. Inside Select a tap picks.
    ...(card && touchQuery.matches && !selectMode ? [{
      label: 'Select', title: `Turn on Select with #${rec.id} picked; then each tap picks or unpicks an image`,
      run: () => selectFromCard(rec),
    }] : []),
    null,
    buttonItem(starred ? '★ Unstar' : '☆ Star', lightbox ? els.lbFav : find('.star'), kind === 'result' ? '' : 'F'),
    // The lightbox's pick (UI#33); a card's is its click and Space. Spread,
    // since a falsy entry is a group's line.
    ...(lightbox ? [{
      label: `${selection.has(rec.id) ? 'Unpick' : 'Pick'} #${rec.id}`, hint: 'X',
      held: !!lightboxPickHeld(rec), title: lightboxPickTitle(rec), run: () => pickFromLightbox(rec),
    }] : []),
    sheet ? syncedItem(reuseText, (b) => syncReuseButton(b, rec, true), () => reuse(rec), 'U')
      : buttonItem(reuseText, lightbox ? els.lbReuse : find('.reuse-settings'), 'U'),
    ...(!rec.imported_name ? [{
      label: 'Use seed', title: `Put ${rec.seed} in the Seed box`,
      run: () => { useSeed(rec.seed); cardNote(host, lightbox ? `Seed ${rec.seed} is in the Seed box.` : 'Seed set'); },
    }] : []),
    usePromptItem(rec, host, lightbox),
    // The lightbox's button where it has one; held as it would be elsewhere.
    lightbox ? buttonItem('More seeds of this batch…', els.lbMoreSeeds, 'M')
      : syncedItem('More seeds of this batch…', (b) => syncMoreSeedsFor(b, rec), () => moreSeedsOfImage(rec, host), 'M'),
    null,
    sheet ? syncedItem('⤢ Refine…', syncRefineTool, () => refineFromCard(rec, host))
      : buttonItem('⤢ Refine…', lightbox ? els.lbRefine : find('.refine-tool')),
    sheet ? syncedItem('✎ Inpaint…', syncInpaintTool, () => inpaintFromCard(rec, host))
      : buttonItem('✎ Inpaint…', lightbox ? els.lbInpaint : find('.inpaint-tool')),
    lightbox ? buttonItem('⬚ Outpaint…', els.lbOutpaint)
      : syncedItem('⬚ Outpaint…', syncOutpaintTool, () => outpaintFromCard(rec, host)),
    detailerMenuItem(rec),
    // Show this specialist pass when the editor is selected or the image
    // already belongs to its lineage; Reuse still opens any saved edit.
    ...((rec.edit || (modelRuntimeSettings?.model_id ?? loadedModel) === EDIT_MODEL_ID)
      ? [syncedItem('✎ Edit by instruction…', (b) => syncEditTool(b, rec), () => editFromCard(rec))] : []),
    // Omit Reference when the active checkpoint takes none and the image is not referenced.
    ...((referenceSupported || at >= 0) ? [syncedItem(at >= 0 ? `❐ Remove reference ${at + 1}` : '❐ Use as reference',
      (b) => syncReferenceTool(b, rec.id), () => toggleReference(host, rec))] : []),
    rec.imported_name ? {
      label: '⊞ Show run as sheet', held: true, title: 'Imported images have no run', run: () => showRecordRun(rec),
    } : shown ? {
      label: '⊞ Show run as sheet', held: true, title: SHEET_SHOWS_RUN,
      run: () => refuseInCard(host, `${SHEET_SHOWS_RUN}.`, 'Shown already'),
    } : { label: '⊞ Show run as sheet', title: 'Show the run that made this as a sheet', run: () => showRecordRun(rec) },
    // A live card's only (UI#37): held, saying why, on a row of no run.
    ...(card ? [{
      label: 'Pick this run', held: !recordRunScope(rec),
      title: recordRunScope(rec) ? `${RUN_PICK_TITLE}, up to ${selectionCap()}` : RUN_NONE,
      run: () => pickRun(rec),
    }] : []),
    {
      label: 'Lineage tree…', title: `Inspect ancestors, derived images and batch-mates for #${rec.id}`,
      run: () => { void openLineage(rec.id, host); },
    },
    null,
    ...(!rec.imported_name ? [
      copyItem('Copy prompt', 'Copy the prompt as text', () => navigator.clipboard.writeText(rec.prompt), host, 'Prompt copied', rec),
      copyItem('Copy seed', `Copy ${rec.seed}`, () => navigator.clipboard.writeText(String(rec.seed)), host, 'Seed copied', rec),
    ] : []),
    copyItem('Copy image', 'Copy the full-size PNG as a picture', () => copyImage(rec), host, 'Image copied', rec),
    {
      label: 'Open PNG in new tab', title: rec.imported_name ? 'The full-size imported image'
        : 'The full-size PNG, with its settings in its text chunks',
      run: () => window.open(rec.url, '_blank', 'noopener'),
    },
    null,
    lightbox && buttonItem('↶ Restore', els.lbRestore),
    dangerItem(lightbox ? buttonItem(rec.binned_at ? '⌦ Delete permanently' : '⌦ Move to recycle bin', els.lbDelete, 'Del')
      : sheet ? syncedItem('⌦ Move to recycle bin',
        (b) => syncBinWriteButton(b, [rec.id], `Move #${rec.id} to the recycle bin`), () => deleteImage(rec), 'Del')
        : buttonItem('⌦ Move to recycle bin', find('.del'))),
  ];
}

// An item that destroys or stops, drawn so where the phone draws it.
const dangerItem = (item) => item && { ...item, danger: true };

// A picked card: keep quick single-image actions for the clicked card in reach
// above the bulk picked actions so right-clicking a picked card never traps it.
function pickedItems(found) {
  const n = selection.size;
  const pick = (act) => {
    const li = els.pickedMenu.querySelector(`[data-picked="${act}"]`);
    const parentHeld = els.pickedBtn.getAttribute('aria-disabled') === 'true';
    const held = parentHeld || li.getAttribute('aria-disabled') === 'true';
    return { label: li.textContent, held, title: parentHeld ? els.pickedBtn.title : li.title, run: () => pickedChoose(li) };
  };
  const single = [];
  if (found?.rec) {
    const { rec, host } = found;
    const find = (sel) => host.querySelector(sel);
    const reuseText = `↻ ${typeof globalThis.reuseLabel === 'function' ? globalThis.reuseLabel(rec) : (rec.edit != null ? 'Edit by instruction…' : 'Reuse settings')}`;
    single.push(
      { heading: `This image (#${rec.id})` },
      { label: 'Open', title: `Open #${rec.id} in the lightbox`, run: () => openLightbox(rec, galleryRecords) },
      buttonItem(reuseText, find('.reuse-settings'), 'U'),
      ...(!rec.imported_name ? [
        copyItem('Copy prompt', 'Copy the prompt as text', () => navigator.clipboard.writeText(rec.prompt), host, 'Prompt copied', rec),
        copyItem('Copy seed', `Copy ${rec.seed}`, () => navigator.clipboard.writeText(String(rec.seed)), host, 'Seed copied', rec),
      ] : []),
      { label: `Unpick #${rec.id}`, title: `Remove #${rec.id} from the picked images`, run: () => toggleSelected(rec) },
      null,
    );
  }
  return [
    ...single,
    { heading: n === 1 ? '1 picked' : `${n} picked` },
    pick('star'), pick('unstar'), pick('compare'), pick('review'), pick('blind'), pick('tier'), pick('seeds'), pick('bin'),
    null,
    // The head's exact-size Re-render, shown while it takes the picks.
    buttonItem(els.rerender.textContent, els.rerender),
    buttonItem('Swap tags…', els.swap),
    buttonItem('Refine…', els.refineBatch),
    buttonItem('More seeds…', els.moreSeeds),
  ];
}

// The items in order, a null between groups; no group's line at either end
// or doubled where a group came out empty.
function renderContextMenu(items) {
  const menu = els.contextMenu;
  menu.replaceChildren();
  const hint = document.createElement('li');
  hint.className = 'context-key-hint';
  hint.setAttribute('role', 'presentation');
  hint.textContent = 'Enter chooses · Image keys apply outside this menu · ? help';
  menu.append(hint);
  let gap = false;
  for (const item of items) {
    // The key hint, first, is no group: a line after it alone (the
    // lightbox's menu, which has no Open) stood over its first row.
    // A heading alone is no group either: a line under it stood between a
    // phone's action sheet's name and its first row.
    if (!item) { gap = !!menu.querySelector('[role="menuitem"]'); continue; }
    if (gap) {
      const line = document.createElement('li');
      line.setAttribute('role', 'separator');
      menu.append(line);
      gap = false;
    }
    const li = document.createElement('li');
    if (item.heading) {
      li.className = 'heading';
      li.setAttribute('role', 'presentation');
      li.textContent = item.heading;
      menu.append(li);
      continue;
    }
    li.setAttribute('role', 'menuitem');
    li.tabIndex = -1;
    li.title = item.title ?? '';
    if (item.held) li.setAttribute('aria-disabled', 'true');
    // What destroys or stops: in --danger on a phone (styles/phone.css).
    if (item.danger) li.classList.add('danger');
    // A phone's Cancel row (showContextMenu).
    if (item.cancel) li.classList.add('cancel');
    // The choice in force, ticked (a phone's ratio and size menus,
    // phone-compose.js).
    if (item.checked) { li.classList.add('checked'); li.setAttribute('aria-current', 'true'); }
    const label = document.createElement('span');
    label.textContent = item.label;
    li.append(label);
    if (item.hint) {
      const key = document.createElement('kbd');
      key.textContent = item.hint;
      li.append(key);
      li.setAttribute('aria-keyshortcuts', item.hint === 'Del' ? 'Delete' : item.hint);
    }
    li.ctxRun = item.run;
    menu.append(li);
  }
}

// At the point, or for the keyboard at the focused element's corner; kept
// inside the window, turned up or left where it would run off it.
function openContextMenu(found, x, y, byKey) {
  const picked = found.kind === 'card' && selection.has(found.rec.id);
  showContextMenu(picked ? pickedItems(found) : imageItems(found), picked ? 'Picked images' : `#${found.rec.id}`,
    found.host, x, y, byKey);
}

// The menu with `items`, named `label`, for `host`: in the modal dialog
// `host` is in where it is in one (the lightbox, the phone's queue sheet,
// phone.js), since a modal dialog leaves the page under it inert, else the
// page's.
function showContextMenu(items, label, host, x, y, byKey) {
  const menu = els.contextMenu;
  closeContextMenu(false);
  // On a phone it is an action sheet docked at the screen's foot (touch.css),
  // not placed at the finger: named at its head where no heading of its
  // own does, a Cancel row last, over a scrim whose press shuts it alone -
  // a second press of the ⋯ that opened it among them.
  const docked = matchMedia(PHONE_MEDIA).matches;
  const sheet = docked
    ? [...(items.some((item) => item?.heading) ? [] : [{ heading: label }]), ...items, null,
      { label: 'Cancel', title: 'Shut this menu', cancel: true, run: () => {} }]
    : items;
  renderContextMenu(sheet);
  menu.setAttribute('aria-label', label);
  const home = host.closest?.('dialog[open]') ?? (els.lightbox.open ? els.lightbox : document.body);
  if (menu.parentElement !== home) home.append(menu);
  const scrim = $('ctx-scrim');
  if (docked) {
    if (menu.previousElementSibling !== scrim) menu.before(scrim);
    scrim.hidden = false;
  }
  ctxMenu.host = host;
  ctxMenu.opener = document.activeElement;
  // A menu button (aria-haspopup="menu": the phone's topbar ⋯, Shape, the
  // Size chip, a queued row's ⋯) says its menu is open until it shuts.
  if (host.getAttribute?.('aria-haspopup') === 'menu') {
    host.setAttribute('aria-expanded', 'true');
    ctxMenu.expanded = host;
  }
  menu.style.left = docked ? '' : '0px';
  menu.style.top = docked ? '' : '0px';
  menu.hidden = false;
  if (!docked) {
    const { width, height } = menu.getBoundingClientRect();
    const topFloor = home === document.body
      ? Math.ceil((document.querySelector('.topbar')?.getBoundingClientRect().bottom ?? 0) + 4)
      : 4;
    const left = x + width + 4 > innerWidth ? Math.max(4, x - width) : x;
    const top = Math.max(topFloor, y + height + 4 > innerHeight ? y - height : y);
    menu.style.left = `${left}px`;
    menu.style.top = `${top}px`;
  }
  const first = menu.querySelector('[role="menuitem"]');
  if (byKey && first) first.focus({ preventScroll: true });
  else menu.focus({ preventScroll: true });
}

// `refocus`: back to where focus was when it opened - after Escape or a
// choice, not after a press somewhere else, which has put focus there.
function closeContextMenu(refocus = true) {
  const menu = els.contextMenu;
  if (menu.hidden) return;
  const inside = menu.contains(document.activeElement);
  menu.hidden = true;
  $('ctx-scrim').hidden = true;
  const opener = ctxMenu.opener;
  ctxMenu.host = null;
  ctxMenu.opener = null;
  ctxMenu.expanded?.setAttribute('aria-expanded', 'false');
  ctxMenu.expanded = null;
  if (refocus && inside && opener?.isConnected && opener !== document.body) opener.focus({ preventScroll: true });
}

function chooseContextItem(li) {
  const run = li?.ctxRun;
  if (!run) return;
  closeContextMenu();
  void run();
}

function contextMenuEvent(e) {
  // The menu the Menu key opened already (contextMenuKey) is this event's.
  if (performance.now() - ctxMenu.keyAt < 400) { e.preventDefault(); return; }
  // And the one a finger's long press opened (Android sends this as well).
  if (performance.now() - ctxMenu.pressAt < 1000) { e.preventDefault(); return; }
  if (e.target.closest?.('#context-menu')) { e.preventDefault(); return; }
  if (e.shiftKey || e.target.closest?.('input, textarea, select, [contenteditable="true"]')) return;
  const found = contextTarget(e.target);
  if (!found) { closeContextMenu(false); return; }
  e.preventDefault();
  // A finger's long press that the browser answered first: the timer's menu
  // would be this one again, and the lift's click is still the menu's.
  if (longPress) {
    ctxMenu.pressId = longPress.id;
    contextMenuTouchEnd();
    ctxMenu.pressAt = performance.now();
    if (found.kind === 'lightbox') lbForgetPress();
  }
  openContextMenu(found, e.clientX, e.clientY, false);
}

function contextMenuKey(e) {
  const asked = (e.key === 'ContextMenu' && !e.shiftKey) || (e.key === 'F10' && e.shiftKey);
  if (!asked || keyboardEventHeld(e) || keyboardCommandModifier(e)) return;
  // In the lightbox, from any of its controls but a field: its picture is
  // what the menu is about, and the stage takes no focus of its own.
  const at = document.activeElement;
  const field = keyboardEditingTarget(at) || at?.closest?.('#context-menu');
  const found = contextTarget(els.lightbox.open && els.lightbox.contains(at) && !field ? els.lbStage : at);
  if (!found || field) return;
  e.preventDefault();
  if (e.repeat) return;
  ctxMenu.keyAt = performance.now();
  const box = (found.host.contains(at) ? at : found.host).getBoundingClientRect();
  openContextMenu(found, box.left + Math.min(16, box.width / 2), box.top + Math.min(16, box.height / 2), true);
}

// The menu's keys are a menu's, as the Picked menu's are, and go no further:
// its Escape is not the lightbox's.
function contextMenuKeydown(e) {
  if (keyboardEventHeld(e) || keyboardCommandModifier(e) || keyboardEditingTarget(e.target)) return;
  // A real question mark can include Shift. Snapshot this menu's origin
  // before focusout closes it and clears its return target.
  if (e.key === '?' && !e.repeat) {
    e.preventDefault(); e.stopPropagation(); openShortcuts(); return;
  }
  // Shift+Tab still dismisses the menu before normal backward navigation.
  if (e.shiftKey && e.key !== 'Tab') return;
  if (e.repeat && ['Enter', ' ', 'Escape'].includes(e.key)) {
    e.preventDefault(); e.stopPropagation(); return;
  }
  if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closeContextMenu(); return; }
  if (e.key === 'Tab') { e.preventDefault(); e.stopPropagation(); closeContextMenu(); return; }
  if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('[role="menuitem"]')) {
    e.preventDefault(); e.stopPropagation(); chooseContextItem(e.target); return;
  }
  const items = [...els.contextMenu.querySelectorAll('[role="menuitem"]')];
  const at = items.indexOf(document.activeElement);
  const next = { ArrowDown: at + 1, ArrowUp: at < 0 ? items.length - 1 : at - 1, Home: 0, End: items.length - 1 }[e.key];
  e.stopPropagation();
  if (next === undefined || !items.length) return;
  e.preventDefault();
  items[(next + items.length) % items.length].focus({ preventScroll: true });
}

// A press anywhere else closes it. On the lightbox's stage the press is the
// menu's alone: a click there closes the lightbox, and dismissing the menu
// should not.
function contextMenuPointerDown(e) {
  if (els.contextMenu.hidden || els.contextMenu.contains(e.target)) return;
  const stage = ctxMenu.host === els.lbStage && e.button === 0 && els.lbStage.contains(e.target);
  const scrim = $('ctx-scrim');
  const onScrim = e.target === scrim;
  closeContextMenu(false);
  if (stage) e.stopPropagation();
  // A phone's scrim stays under the finger until its click: hidden at the
  // press, the lift's click went to what was under it - the lightbox's
  // backdrop, which closed it.
  if (onScrim) {
    scrim.hidden = false;
    const away = () => { clearTimeout(timer); if (els.contextMenu.hidden) scrim.hidden = true; };
    const timer = setTimeout(away, 600);
    scrim.addEventListener('click', away, { once: true });
  }
}

// Scrolling under it, the window resized or left: it closes, as a native
// one does. Its own scroll, where it is taller than the window, is its own.
function contextMenuAway(e) {
  if (!els.contextMenu.hidden && !els.contextMenu.contains(e.target)) closeContextMenu(false);
}

// A finger's long press is the right-click: iOS Safari never sends
// `contextmenu` for one (Android does, and the menu that press opened
// already takes that event - `ctxMenu.pressAt`). Half a second held still on
// an image opens the menu at the finger; a move past the slop, a second
// finger, a scroll (pointercancel) or a lift before then is no press. The
// lift, and the click it would make on the card or the lightbox's stage, are
// the menu's: they neither open the image nor close the lightbox, nor choose
// the item the menu put under the finger.
const LONG_PRESS_MS = 500, LONG_PRESS_SLOP = 10;
let longPress = null;

function contextMenuTouchDown(e) {
  clearTimeout(longPress?.timer);
  longPress = null;
  // A new press: the last lift's click, if the browser made one, has been.
  ctxMenu.liftAt = -Infinity;
  if (e.pointerType !== 'touch' || !e.isPrimary) return;
  if (e.target.closest?.('#context-menu, input, textarea, select, button, a, [contenteditable="true"]')) return;
  const found = contextTarget(e.target);
  if (!found) return;
  const press = { id: e.pointerId, x: e.clientX, y: e.clientY };
  press.timer = setTimeout(() => {
    if (longPress !== press) return;
    longPress = null;
    ctxMenu.pressAt = performance.now();
    ctxMenu.pressId = press.id;
    // The lightbox's own handling of this finger stops here: its lift is no
    // tap, its moves no swipe (lightbox.js).
    if (found.kind === 'lightbox') lbForgetPress();
    // A little below the finger, so the first rows are not under it.
    openContextMenu(found, press.x, press.y + 16, false);
  }, LONG_PRESS_MS);
  longPress = press;
}

function contextMenuTouchMove(e) {
  if (!longPress) return;
  if (e.pointerId !== longPress.id) { contextMenuTouchEnd(); return; }
  if (Math.hypot(e.clientX - longPress.x, e.clientY - longPress.y) > LONG_PRESS_SLOP) contextMenuTouchEnd();
}

function contextMenuTouchEnd(e) {
  clearTimeout(longPress?.timer);
  longPress = null;
  if (e?.type === 'pointerup' && e.pointerId === ctxMenu.pressId) {
    ctxMenu.pressId = null;
    ctxMenu.liftAt = performance.now();
  }
}

// The click a long press's lift makes, where the browser makes one: it lands
// wherever the finger is now - the menu's own row under it, as often as not.
function contextMenuPressClick(e) {
  if (performance.now() - ctxMenu.liftAt > 300) return;
  ctxMenu.liftAt = -Infinity;
  e.preventDefault();
  e.stopPropagation();
}

// The mousedown before that click, likewise: on a phone the menu is docked at
// the screen's foot, so the finger lifts on the picture, not the menu, and a
// mousedown there moved the focus out of the menu just opened - to the
// lightbox's stage - which closed it.
function contextMenuPressMouseDown(e) {
  if (performance.now() - ctxMenu.liftAt > 300) return;
  e.preventDefault();
  e.stopPropagation();
}
