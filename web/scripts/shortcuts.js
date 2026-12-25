// Keyboard help describes the existing handlers, grouped by where a key acts.
// Keep this list available before any gallery card or comparison is rendered.
// Native field editing and browser shortcuts keep their own meaning.
'use strict';

function keyboardSubmit(event) {
  return event.key === 'Enter' && event.ctrlKey !== event.metaKey
    && !event.altKey && !event.shiftKey;
}

const SHORTCUT_GROUPS = [
  {
    id: 'help',
    title: 'Help',
    rows: [[['?'], 'Open this help outside text fields; Escape closes it first.']],
  },
  {
    id: 'generate',
    title: 'Generate and passes',
    scope: 'Ctrl/Cmd+Enter follows the focused action dialog or Grid field. Help, settings, menus, Bundles and the lightbox never generate underneath.',
    rows: [
      [['Ctrl/Cmd+Enter'], 'Generate; in an open Grid field, run the grid. In Refine, Inpaint, Outpaint or Edit by instruction, run that pass; in Detail faces/hands, Mass refine, Swap tags or More seeds, queue that action.'],
      [['Enter'], 'Run from a one-line Refine or Inpaint field. In Outpaint, padding and band fields commit their values, the shape field applies its preset, and other one-line fields run the pass.'],
      [['Up', 'Down', 'Shift+Up', 'Shift+Down'], 'In a pass\'s Strength field, step a single value by 0.05, or 0.01 with Shift.'],
      [['Escape'], 'Close the current dialog or menu first.'],
    ],
  },
  {
    id: 'gallery',
    title: 'Gallery and selection',
    scope: 'Click opens an image. Ctrl/Cmd+click toggles a pick; Ctrl/Cmd+Shift+click adds a range; Shift+click alone replaces the picks with the range from the anchor. Select makes clicks pick. These keys act on the focused card; Ctrl/Cmd+A also works on Select.',
    rows: [
      [['Tab'], 'Enter the current card and its controls.'],
      [['Left', 'Right', 'Up', 'Down', 'Home', 'End'], 'Move between card images; moving past the last loaded card can load more.'],
      [['Enter'], 'Open the focused image in the lightbox.'],
      [['/'], 'Focus gallery search from the workspace, leaving the query and filters unchanged. Fields, menus and dialogs keep their keys.'],
      [['M'], 'Open More seeds for the focused image\'s batch. Picks stay unchanged; nothing queues until Queue is pressed.'],
      [['U'], 'Reuse settings of the focused image, as its button does; the panel note\'s Undo puts the panel back.'],
      [['Space', 'Shift+Space'], 'Pick or unpick the focused image; with Shift, add the range from the selection anchor.'],
      [['Ctrl/Cmd+A'], 'Add every loaded gallery card to the selection.'],
      [['Escape'], 'Clear the picks, then leave Select mode on the next press.'],
      [['F'], 'Star or unstar the focused card, except in the recycle bin.'],
      [['T'], 'Open fast keyboard triage over the loaded gallery images.'],
    ],
  },
  {
    id: 'triage',
    title: 'Keyboard triage',
    scope: 'Inside the Triage dialog (opened with T or the gallery Triage button).',
    rows: [
      [['F', 'K'], 'Keep (star) the current image and advance.'],
      [['Space', 'Right'], 'Skip the current image and advance.'],
      [['X', 'Delete'], 'Move the current image to the recycle bin and advance (no confirmation).'],
      [['B'], 'Pin the current image as the Best anchor.'],
      [['C'], 'Toggle side-by-side comparison against the Best anchor (with prompt diff).'],
      [['Z'], 'Undo the last triage action (including restoring a binned image or prior star state).'],
      [['Left'], 'Go back to the previous image.'],
      [['0', '1'], 'Fit the image; show one image pixel per screen pixel.'],
      [['Escape'], 'Close Triage and return to the gallery.'],
    ],
  },
  {
    id: 'sheet',
    title: 'Contact sheet',
    scope: 'Navigation starts on a populated cell; zoom also works on its star.',
    rows: [
      [['Left', 'Right', 'Up', 'Down'], 'Move between populated cells.'],
      [['Home', 'End'], 'Move to the ends of the current row.'],
      [['Ctrl+Home', 'Ctrl+End'], 'Move to the first or last populated cell.'],
      [['Enter', 'Space'], 'Open the focused image in the lightbox.'],
      [['F'], 'Star or unstar the focused cell.'],
      [['M'], 'Open More seeds for the focused cell\'s batch; review and Queue separately.'],
      [['U'], 'Reuse settings of the focused cell\'s image, with Undo in the panel note.'],
      [['Delete'], 'Move the focused cell\'s image to the recycle bin at once; the note has Restore. Holding the key does not repeat.'],
      [['+', '-'], 'Zoom the sheet in or out.'],
      [['0', '1'], 'Reset the sheet zoom; show one image pixel per screen pixel.'],
    ],
  },
  {
    id: 'lightbox',
    title: 'Lightbox and comparison',
    scope: 'Letter and zoom keys do not replace typing or modified browser shortcuts. A select keeps its own arrows.',
    rows: [
      [['Left', 'Right'], 'Browse images, or step through the current picked pair, source passes or comparison values.'],
      [['F', 'R', 'S'], 'Star the image; open Refine; toggle the current comparison.'],
      [['X'], 'Pick or unpick this image for the gallery\'s actions. Not in the recycle bin or over a contact sheet.'],
      [['M'], 'Open More seeds for this image\'s batch. Opening does not queue images.'],
      [['U'], 'Reuse settings, as its button does: the panel takes this image\'s settings, with Undo in its note.'],
      [['Delete'], 'Move this image to the recycle bin. In the bin, ask to delete it permanently. Holding the key does not repeat.'],
      [['+', '-'], 'Zoom in or out.'],
      [['0', '1'], 'Fit the picture; show one image pixel per screen pixel.'],
      [['Shift+Left', 'Shift+Right'], 'Move a swipe divider without leaving the current comparison.'],
      [['PageUp', 'PageDown', 'Home', 'End'], 'With the divider focused, move it by 10% or to either edge.'],
      [['Escape'], 'Close the lightbox and return to the image.'],
    ],
  },
  {
    id: 'prompt',
    title: 'Prompts and tag chips',
    scope: 'Suggestions and chip editors take Escape before the helper or prompt check beneath them.',
    rows: [
      [['P'], 'Focus the prompt box from the workspace, with the caret at the end. Fields, menus and dialogs keep their keys.'],
      [['1', '2', '3'], 'In the prompt assistant, use the matching option from the latest reply. Text fields keep numeric typing; Alt+1/2/3 applies from its message field.'],
      [['Ctrl/Cmd+Z'], 'Undo text inserted or replaced by Apply, Reuse, PNG settings, Expand, Examples, Snippets or a chip edit.'],
      [['Tab', 'Enter'], 'Accept a matching tag suggestion when its list offers one.'],
      [['Up', 'Down'], 'Move through the open suggestion list.'],
      [['Left', 'Right', 'Home', 'End'], 'Move between focused tag chips.'],
      [['Enter', 'F2'], 'Edit the focused chip.'],
      [['Delete', 'Backspace'], 'Remove the focused chip.'],
      [['Alt+Left', 'Alt+Right'], 'Move the focused chip within the prompt.'],
      [['Menu', 'Shift+F10'], 'Insert a tag after the focused chip.'],
      [['Escape'], 'Close the suggestion list or chip editor first, then the helper, then the prompt check.'],
    ],
  },
  {
    id: 'references',
    title: 'Reference images',
    scope: 'Focus a reference chip\'s remove button.',
    rows: [
      [['Delete'], 'Remove that reference.'],
      [['Alt+Left', 'Alt+Right'], 'Move the reference in the ordered list.'],
    ],
  },
  {
    id: 'inpaint',
    title: 'Inpaint picture',
    scope: 'Focus the picture to use these keys; text fields keep normal editing.',
    rows: [
      [['B', 'E', 'I'], 'Choose the brush; choose the eraser; invert the mask.'],
      [['[', ']'], 'Make the brush smaller or larger.'],
      [['0', '1'], 'Fit the whole image in the frame; show one image pixel per screen pixel.'],
      [['H'], 'Toggle Pan mode when zoomed in; drag or use arrow keys to move the image.'],
      [['Ctrl/Cmd+Z'], 'Undo a mask change.'],
      [['Ctrl/Cmd+Shift+Z', 'Ctrl/Cmd+Y'], 'Redo a mask change.'],
      [['Left', 'Right', 'Up', 'Down'], 'Move the brush (or pan the image in Pan mode); hold Shift to move farther.'],
      [['Space'], 'Paint at the brush; hold Space while moving to draw a stroke.'],
    ],
  },
  {
    id: 'queue',
    title: 'Job queue and recovery',
    scope: 'There are no dedicated queue accelerators. Use the visible current-job, queued-row and recovery buttons; each names what it affects.',
    rows: [
      [['Tab', 'Shift+Tab'], 'Move between the available job actions.'],
      [['Enter', 'Space'], 'Activate the focused button, including Cancel, Skip, Move to front or a recovery action. A held button explains its reason.'],
    ],
  },
  {
    id: 'bundles',
    title: 'Gallery bundles',
    scope: 'There are no dedicated bundle accelerators. Ctrl/Cmd+Enter never starts a bundle operation. Bundle & clear still requires the exact gallery-record count.',
    rows: [
      [['Tab', 'Shift+Tab'], 'Move between bundle scope, passwords, confirmation and actions.'],
      [['Enter', 'Space'], 'Activate the focused button; this does not bypass a held action or its safety checks.'],
      [['Escape'], 'Close Bundles; an operation already accepted by the server continues.'],
    ],
  },
  {
    id: 'menus',
    title: 'Menus and settings groups',
    rows: [
      [['Menu', 'Shift+F10'], 'Open actions for a focused gallery card, result image, contact-sheet cell or lightbox image.'],
      [['Up', 'Down', 'Home', 'End'], 'Move through an open menu.'],
      [['Enter', 'Space'], 'Choose the focused menu item or setting button.'],
      [['Escape'], 'Close the menu and return focus.'],
      [['Left', 'Right', 'Home', 'End'], 'Move focus along size presets or a card-view button group without choosing.'],
    ],
  },
];

let shortcutsOrigin = null;

// Read before showModal moves focus and closes an originating menu. Every
// group remains in the inventory, including contexts with no images yet.
function shortcutContext(target) {
  const at = target?.closest ? target : null;
  const context = (label, groups, note) => ({ label, groups, note });
  if (at?.closest('#context-menu')) {
    const source = shortcutContext(ctxMenu.host);
    return context('Image actions', ['menus', ...source.groups], 'Enter chooses a menu item. Image shortcuts apply outside the menu in their listed contexts.');
  }
  if (at?.closest('#prompt-assistant-sidebar')) return context('Prompt assistant', ['prompt'], '1–3 uses the matching latest prompt option outside text fields; Alt+1/2/3 also works while typing. Ctrl/Cmd+Enter sends. Escape closes the sidebar.');
  if (at?.closest('#examples-menu')) return context('Example prompts', ['menus', 'prompt'], 'Enter chooses an example; Escape returns to Examples.');
  if (at?.closest('#picked-menu')) return context('Picked images', ['menus', 'gallery'], 'Enter chooses a picked-image action; Escape returns to Picked.');
  if (at?.closest('#inpaint-canvas')) return context('Inpaint picture', ['inpaint', 'generate'], 'Picture keys act on the mask; text fields keep normal editing.');
  if (at?.closest('#bundles-dialog')) return context('Gallery bundles', ['bundles'], 'Use the focused controls. Ctrl/Cmd+Enter does not start an operation here.');
  const dialog = at?.closest('dialog[open]') || document.querySelector('dialog[open]:not(#shortcuts-dialog)');
  if (dialog === els.lightbox) return context('Lightbox', ['lightbox'], 'Image shortcuts leave text fields and selects alone. Ctrl/Cmd+Enter does not Generate here.');
  if ([els.refineDialog, els.inpaintDialog, els.outpaintDialog, els.editDialog, els.detailerDialog, els.refineBatchDialog, els.swapDialog, els.moreSeedsDialog].includes(dialog)) {
    const groups = dialog === els.inpaintDialog ? ['generate', 'inpaint'] : ['generate'];
    return context(dialog.querySelector('h2')?.textContent.trim() || 'Image action', groups, 'Ctrl/Cmd+Enter runs this action. Help above it never submits underneath.');
  }
  if (dialog) return context(dialog.querySelector('h2')?.textContent.trim() || 'Settings', ['menus'], 'Use the focused controls. Ctrl/Cmd+Enter does not Generate underneath settings.');
  if (at?.closest('#reference-list')) return context('Reference images', ['references'], 'Reference keys act on the focused reference chip.');
  if (at?.closest('#tag-validation, #prompt-analysis, .prompt-editor, #negative-field, #examples, #tag-helper, #tags-menu, #tag-finder, #btn-analyze, #btn-reset, #btn-expand')) {
    return context('Prompt editing', ['prompt'], 'Typing stays in its field; suggestions and chip editors own their keys first.');
  }
  if (at?.closest('#grid-section')) return context('Grid search', ['generate', 'menus'], 'Ctrl/Cmd+Enter runs the grid from a focused field in the open Grid section.');
  if (at?.closest('#progress, #queue-note, #finish-note, #last-run, #btn-new-image')) {
    return context('Job queue and recovery', ['queue'], 'Tab reaches the visible job actions. No global key cancels or reorders jobs.');
  }
  if (at?.closest('#sheet')) return context('Contact sheet', ['sheet'], 'Navigation starts on a populated cell. Image actions are available after opening its lightbox.');
  if (at?.closest('#viewer')) return context('Result image', ['menus', 'gallery'], 'Enter or Space opens a focused result image; M opens More seeds for its batch; U reuses its settings. Menu or Shift+F10 opens its image actions. Gallery navigation keys belong to gallery cards.');
  if (at?.closest('#recent')) return context('Earlier session image', ['gallery'], 'Enter or Space opens this image; M opens More seeds for its batch; U reuses its settings. This strip has no app image-actions menu or gallery-card navigation; open its lightbox for more actions.');
  if (at?.closest('#library, .gallery-head')) {
    if (sheetMode) return context('Contact sheet', ['sheet'], 'Navigation starts on a populated cell. Image actions are available after opening its lightbox.');
    return context(binMode ? 'Recycle bin' : 'Gallery', ['gallery'], binMode ? 'These are the bin\'s picks. Starring and the app\'s image-actions menu are unavailable here.' : 'Card keys act on the focused image; fields keep their normal editing.');
  }
  if (sheetMode && (!at || at === els.shortcuts || at === document.body)) return context('Contact sheet', ['sheet'], 'Navigation starts on a populated cell. Image actions are available after opening its lightbox.');
  return context('Generation settings', ['generate'], 'Keys act where focus is. All shortcut groups remain available below.');
}

function shortcutReturnTargets(origin) {
  const targets = [origin];
  if (origin?.closest?.('#examples-menu')) targets.push(els.examplesBtn);
  if (origin?.closest?.('#picked-menu')) targets.push(els.pickedBtn);
  if (origin?.closest?.('#context-menu')) {
    targets.push(ctxMenu.opener, ctxMenu.host?.querySelector('img'));
    if (ctxMenu.host === els.lbStage) targets.push(els.lbClose);
  }
  const dialog = origin?.closest?.('dialog[open]');
  if (dialog) targets.push(dialog.querySelector('button:not([disabled])'));
  targets.push(els.shortcuts);
  return [...new Set(targets.filter(Boolean))];
}

function shortcutFocusReady(target) {
  return target?.isConnected && !target.disabled && !target.closest?.('[hidden], [inert]')
    && target.getClientRects().length > 0 && getComputedStyle(target).visibility === 'visible';
}

function renderShortcuts(context) {
  const order = new Map(context.groups.map((id, index) => [id, index]));
  const groups = [...SHORTCUT_GROUPS].sort((a, b) => (order.get(a.id) ?? 100) - (order.get(b.id) ?? 100));
  const note = document.createElement('p');
  note.id = 'shortcuts-context';
  note.className = 'shortcuts-context';
  note.textContent = `${context.label} shortcuts first. ${context.note} The full list is below.`;
  const sections = groups.map((group) => {
    const section = document.createElement('section');
    section.dataset.shortcutGroup = group.id;
    section.classList.toggle('shortcut-relevant', order.has(group.id));
    const heading = document.createElement('h3');
    heading.id = `shortcuts-group-${group.id}`;
    heading.textContent = group.title;
    section.setAttribute('aria-labelledby', heading.id);
    section.append(heading);
    if (group.scope) {
      const scope = document.createElement('p');
      scope.className = 'shortcuts-scope hint';
      scope.textContent = group.scope;
      section.append(scope);
    }
    const list = document.createElement('dl');
    for (const [keys, action] of group.rows) {
      const term = document.createElement('dt');
      for (const [at, key] of keys.entries()) {
        if (at) term.append(document.createTextNode(' / '));
        const label = document.createElement('kbd');
        label.textContent = key;
        term.append(label);
      }
      const description = document.createElement('dd');
      description.textContent = action;
      list.append(term, description);
    }
    section.append(list);
    return section;
  });
  els.shortcutsBody.replaceChildren(note, ...sections);
}

function openShortcuts() {
  if (els.shortcutsDialog.open) return;
  const origin = document.activeElement;
  const context = shortcutContext(origin);
  shortcutsOrigin = shortcutReturnTargets(origin);
  renderShortcuts(context);
  els.shortcutsDialog.setAttribute('aria-describedby', 'shortcuts-intro shortcuts-context');
  els.shortcutsDialog.scrollTop = 0;
  els.shortcutsDialog.showModal();
  els.shortcutsClose.focus({ preventScroll: true });
}

function closeShortcuts() {
  if (els.shortcutsDialog.open) els.shortcutsDialog.close();
}

function shortcutsClosed() {
  // A queued close event must not restore focus under a help opened again.
  if (els.shortcutsDialog.open) return;
  const targets = shortcutsOrigin ?? [];
  shortcutsOrigin = null;
  for (const target of targets) {
    if (!shortcutFocusReady(target)) continue;
    target.focus?.({ preventScroll: true });
    if (document.activeElement === target) break;
  }
}

function shortcutKey(event) {
  if (els.shortcutsDialog.open) {
    // Wrap at the ends; let the browser traverse the dialog in DOM order.
    if (event.key === 'Tab' && !event.ctrlKey && !event.metaKey && !event.altKey) {
      const controls = els.shortcutsDialog.querySelectorAll('a[href], button:not(:disabled)');
      const first = controls[0], last = controls[controls.length - 1];
      if (document.activeElement === (event.shiftKey ? first : last)) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus({ preventScroll: true });
      }
    }
    return;
  }
  if (event.key !== '?' || keyboardEventHeld(event)
      || event.repeat || keyboardCommandModifier(event) || keyboardEditingTarget(event.target)) return;
  event.preventDefault();
  openShortcuts();
}

// Native buttons also repeat Enter clicks. Discrete actions own one press;
// navigation, zoom, numeric stepping and the mask's held stroke still repeat.
function handleDocumentKeydownCapture(e) {
  if (assistantDraftRepeat(e)) return;
  if (keyboardEventHeld(e)) return;
  const activation = e.key === 'Enter' || e.key === ' ';
  const button = e.target.closest?.('button, summary, [role="button"], [role="menuitem"], input[type="button"], input[type="submit"]');
  const nativeButton = e.target.closest?.('button, summary, input[type="button"], input[type="submit"]');
  // Chromium activates a focused button even on Alt+Enter/Shift+Enter. These
  // are not alternate submit bindings; only the exact primary chord routes.
  if (activation && nativeButton && (keyboardCommandModifier(e) || e.shiftKey) && !keyboardSubmit(e)) {
    e.preventDefault();
    return;
  }
  if (!e.repeat) return;
  const repeatControl = e.target.closest?.('#lb-prev, #lb-next, #lb-fit, #lb-one, #lb-cfg-lower, #lb-cfg-higher, #lb-steps-lower, #lb-steps-higher, .sheet-zoom button');
  if (activation && button && !repeatControl && !keyboardCommandModifier(e) && !e.shiftKey) {
    e.preventDefault();
  }
  if (e.key === 'Escape' && !keyboardCommandModifier(e) && !e.shiftKey) e.preventDefault();
}

// P's route back to the prompt: the caret at the end, the text, Undo, Check
// and the suggestions as they were (those open on input, a click or caret
// keys). Brought into view as `/` brings the search, only where the narrow
// layout left the box under the topbar or below the window.
function focusPromptBox() {
  const box = els.prompt;
  box.focus({ preventScroll: true });
  box.setSelectionRange(box.value.length, box.value.length);
  const rect = box.getBoundingClientRect();
  const band = viewBand();
  if (rect.top < band.top || rect.bottom > band.bottom) {
    box.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'auto' });
  }
}

function handleDocumentKeydown(e) {
  if (keyboardEventHeld(e)) return;
  shortcutKey(e);
  if (e.defaultPrevented) return;

  // The event's modal owns its commands. An unknown settings dialog blocks
  // background actions too; adding another dialog cannot opt into Generate.
  const dialog = e.target.closest?.('dialog[open]');
  const modal = dialog || document.querySelector('dialog[open]');
  if (els.shortcutsDialog.open || els.snippetsDialog.open || els.setupsDialog.open || els.savedSearchDialog.open) {
    if (keyboardSubmit(e)) e.preventDefault();
    return;
  }
  if (modelListOpen()) return;
  // An automatic Models suggestion deliberately leaves the draft caret (or
  // body focus) alone. Its selected checkpoint is still only a draft.
  if (!modal && !els.modelPicker.hidden && keyboardSubmit(e)) {
    e.preventDefault();
    if (!e.repeat && !els.modelPicker.contains(document.activeElement)) focusModelChoice();
    return;
  }
  // This companion is nonmodal: workspace keys retain their normal routes.
  if (!modal && assistantSidebarOpen() && els.assistantSidebar.contains(e.target)) {
    if (assistantDraftKey(e)) return;
    if (keyboardSubmit(e)) {
      e.preventDefault();
      if (!e.repeat) void askPromptAssistant();
    } else if (e.key === 'Escape' && !keyboardCommandModifier(e) && !e.shiftKey && !e.repeat) {
      e.preventDefault(); closePromptAssistant();
    }
    return;
  }
  const inMenu = e.target.closest?.('[role="menu"], [role="listbox"]');
  if (keyboardSubmit(e)) {
    e.preventDefault();
    if (e.repeat || inMenu || e.target.closest?.('.tag-editor')
        || (!dialog && e.target.closest?.('[role="dialog"], #model-picker'))) return;
    if (modal) {
      if (dialog === els.refineDialog) void runRefine();
      else if (dialog === els.inpaintDialog) void runInpaint();
      else if (dialog === els.outpaintDialog) void runOutpaint();
      else if (dialog === els.editDialog) void runEdit();
      else if (dialog === els.detailerDialog) void runDetailer();
      else if (dialog === els.refineBatchDialog) void runRefineBatch();
      else if (dialog === els.swapDialog) void queueSwap();
      else if (dialog === els.moreSeedsDialog) void runMoreSeeds();
    } else if (els.gridSection.open && e.target.closest?.('#grid-section')) els.gridRun.click();
    else pressGenerate();
    return;
  }
  // Native Escape cancels the top dialog; only the lightbox has a custom
  // close path so that browsing returns focus to the image actually reached.
  if (modal && dialog !== els.lightbox) return;
  const plainEscape = e.key === 'Escape' && !keyboardCommandModifier(e) && !e.shiftKey && !e.repeat;
  if (plainEscape && els.lightbox.open) { dismissLightbox(); return; }
  if (!modal && plainEscape) {
    if (!els.modelPicker.hidden) {
      e.preventDefault();
      if (modelPickerMode === 'browse') setModelPickerMode('list');
      else showModelPicker(false);
      return;
    }
    if (!els.examplesMenu.hidden) { showExamples(false); return; }
    if (!els.tagsMenu.hidden) { showTagHelper(false); return; }
    if (!els.tagFinderMenu.hidden) { showTagFinder(false); return; }
    if (!els.promptAnalysis.hidden && !(e.target.matches?.('input[type="search"]') && e.target.value)) {
      escapeAnalysis();
      return;
    }
  }
  // Three small routes, scoped to the current work. A literal slash may need
  // Shift on a localized keyboard; M is an unshifted image command, and P
  // (either case, so Caps Lock still works) an unshifted way back to the
  // prompt - nothing in a modal, the lightbox included.
  const popup = e.target.closest?.('[role="dialog"], #model-picker')
    || (!modal && !els.modelPicker.hidden)
    || (!els.examplesMenu.hidden && e.target.closest?.('#examples'))
    || (!els.pickedMenu.hidden && e.target.closest?.('#picked'));
  if (!e.repeat && !inMenu && !popup && !keyboardEditingTarget(e.target) && !keyboardCommandModifier(e)) {
    if (e.key === '/' && !modal) { e.preventDefault(); focusGallerySearch(); return; }
    if (!e.shiftKey && !modal && e.key.toLowerCase() === 'p') { e.preventDefault(); focusPromptBox(); return; }
    if (!e.shiftKey && !modal && e.key.toLowerCase() === 't') { e.preventDefault(); openTriage(e.target); return; }
    if (!e.shiftKey && e.key.toLowerCase() === 'm' && openMoreSeedsFromKey(e.target)) {
      e.preventDefault();
      return;
    }
    if (!e.shiftKey && e.key.toLowerCase() === 'u' && reuseFromKey(e.target)) {
      e.preventDefault();
      return;
    }
  }
  if (!els.lightbox.open || inMenu || keyboardEditingTarget(e.target) || keyboardCommandModifier(e)) return;
  // Shift+arrows belongs to an active swipe. Alt/Ctrl/Meta arrows keep their
  // browser/OS meaning, and fields/selects retain all of their editing keys.
  if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
    e.preventDefault();
    const delta = e.key === 'ArrowLeft' ? -1 : 1;
    if (e.shiftKey ? nudgeSplit(delta) : stepPicked(delta) || stepPass(delta) || stepLadder(delta)) return;
    void stepLightbox(delta);
    return;
  }
  const key = e.key.toLowerCase();
  if (['f', 'r', 's', 'x', 'delete'].includes(key)) {
    if (e.shiftKey || e.repeat) return;
    e.preventDefault();
    if (key === 'f') { const rec = lbList[lbIndex]; if (rec) void setFavorite(rec, !rec.favorite, { say: true }); }
    else if (key === 'x') pickFromLightbox();
    else if (key === 'r') els.lbRefine.click();
    else if (key === 's') void toggleCompare();
    else els.lbDelete.click();
  } else if (e.key === '+' || e.key === '=') { e.preventDefault(); zoomLightbox(ZOOM_STEP); }
  else if (e.key === '-' || e.key === '_') { e.preventDefault(); zoomLightbox(1 / ZOOM_STEP); }
  else if (!e.shiftKey && e.key === '0') { e.preventDefault(); zoomFit(); }
  else if (!e.shiftKey && e.key === '1') { e.preventDefault(); zoomOneToOne(); }
}
