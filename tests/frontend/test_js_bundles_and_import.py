"""Direct Node vm tests for bundle-browser.js, bundle-restore.js,
gallery-import.js, and ask-dialog.js.
"""
from __future__ import annotations

from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _run_node(tmp_path: Path, name: str, script: str) -> None:
    node = shutil.which("node")
    assert node is not None, "Node is required for the frontend JS checks"
    file = tmp_path / f"{name}.cjs"
    file.write_text(script, encoding="utf-8")
    result = subprocess.run(
        [node, str(file), str(ROOT)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    assert result.stdout.strip().endswith("passed")


ASK_DIALOG_SCRIPT = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = process.argv[2];
const source = fs.readFileSync(path.join(root, 'web', 'scripts', 'ask-dialog.js'), 'utf8').replace(/\r\n/g, '\n');

class ClassList {
  constructor() { this.set = new Set(); }
  toggle(name, force) {
    const on = force === undefined ? !this.set.has(name) : Boolean(force);
    if (on) this.set.add(name);
    else this.set.delete(name);
    return on;
  }
  contains(name) { return this.set.has(name); }
}

function makeEl(tag = 'DIV') {
  return {
    tagName: tag,
    textContent: '',
    value: '',
    hidden: false,
    open: false,
    returnValue: '',
    style: { margin: '', top: '', left: '', right: '', bottom: '' },
    children: [],
    classList: new ClassList(),
    focused: 0,
    focus() { this.focused += 1; },
    replaceChildren(...nodes) { this.children = nodes; },
    getBoundingClientRect() { return this._rect || { left: 0, top: 0, right: 0, bottom: 0, width: 0, height: 0 }; },
  };
}

function makeHarness({ phone = false, docW = 1000, docH = 700, onClose } = {}) {
  const confirmDialog = makeEl('DIALOG');
  confirmDialog._rect = { left: 0, top: 0, right: 300, bottom: 160, width: 300, height: 160 };
  confirmDialog.showModal = () => { confirmDialog.open = true; };
  confirmDialog.close = (rv = '') => {
    confirmDialog.open = false;
    confirmDialog.returnValue = rv;
    if (onClose) onClose(sandbox);
  };
  const els = {
    confirmDialog,
    confirmTitle: makeEl('H2'),
    confirmText: makeEl('DIV'),
    confirmCountField: makeEl('LABEL'),
    confirmCountLabel: makeEl('SPAN'),
    confirmCount: makeEl('INPUT'),
    confirmOk: makeEl('BUTTON'),
    confirmCancel: makeEl('BUTTON'),
  };
  const body = makeEl('BODY');
  const document = {
    body,
    activeElement: body,
    documentElement: { clientWidth: docW, clientHeight: docH },
    createElement: (tag) => makeEl(tag.toUpperCase()),
  };
  const sandbox = vm.createContext({
    console,
    els,
    document,
    PHONE_MEDIA: '(max-width: 600px)',
    matchMedia: () => ({ matches: phone }),
  });
  new vm.Script(source, { filename: 'ask-dialog.js' }).runInContext(sandbox);
  return { sandbox, els, document };
}

(async () => {
  // 1. confirmDialog defaults, OK/Cancel/Escape, blank lines stripped & trimmed
  {
    const { sandbox, els } = makeHarness();
    const p1 = sandbox.confirmDialog('Delete permanently?\n\n  Cannot be undone.  \n   \n  Second line.');
    assert.equal(els.confirmDialog.open, true);
    assert.equal(els.confirmTitle.textContent, 'Delete permanently?');
    assert.deepEqual(els.confirmText.children.map((p) => p.textContent), ['Cannot be undone.', 'Second line.']);
    assert.equal(els.confirmCountField.hidden, true);
    assert.equal(els.confirmCountLabel.textContent, '');
    assert.equal(els.confirmOk.textContent, 'Delete');
    assert.equal(els.confirmOk.classList.contains('destroy'), true);
    assert.equal(els.confirmCancel.focused, 1);
    assert.equal(els.confirmCount.focused, 0);
    els.confirmDialog.close('ok');
    sandbox.askClosed();
    assert.equal(await p1, true);

    const p2 = sandbox.confirmDialog('Re-render picked?\nQueues 3 jobs.', { okLabel: 'Queue', destroy: false });
    assert.equal(els.confirmOk.textContent, 'Queue');
    assert.equal(els.confirmOk.classList.contains('destroy'), false);
    els.confirmDialog.close('');
    sandbox.askClosed();
    assert.equal(await p2, false);

    // askClosed when nothing is open is a safe no-op
    sandbox.askClosed();
  }

  // 2. countDialog parses last line as label, focuses input, returns typed text or null
  {
    const { sandbox, els } = makeHarness();
    els.confirmCount.value = 'stale';
    const p1 = sandbox.countDialog('Delete unstarred?\nLine one\n\nType count:');
    assert.equal(els.confirmTitle.textContent, 'Delete unstarred?');
    assert.deepEqual(els.confirmText.children.map((p) => p.textContent), ['Line one']);
    assert.equal(els.confirmCountField.hidden, false);
    assert.equal(els.confirmCountLabel.textContent, 'Type count:');
    assert.equal(els.confirmCount.value, '');
    assert.equal(els.confirmCount.focused, 1);
    assert.equal(els.confirmCancel.focused, 0);
    els.confirmCount.value = '12';
    els.confirmDialog.close('ok');
    sandbox.askClosed();
    assert.equal(await p1, '12');

    // Empty typed text with OK returns '' (not null)
    const pEmpty = sandbox.countDialog('Title\nCount:');
    els.confirmCount.value = '';
    els.confirmDialog.close('ok');
    sandbox.askClosed();
    assert.equal(await pEmpty, '');

    // Cancel returns null even when user typed something
    const pCancel = sandbox.countDialog('Title\nCount:');
    els.confirmCount.value = '99';
    els.confirmDialog.close('');
    sandbox.askClosed();
    assert.equal(await pCancel, null);
  }

  // 3. Replacing an open dialog cancels the earlier one and ignores delayed close
  {
    let syncCloses = 0;
    const { sandbox, els } = makeHarness({
      onClose: (s) => { syncCloses += 1; s.askClosed(); },
    });
    const first = sandbox.confirmDialog('First?');
    const second = sandbox.countDialog('Second?\nType:');
    assert.equal(await first, false, 'replaced dialog must resolve false');
    assert.equal(syncCloses, 1);
    assert.equal(els.confirmDialog.open, true);

    // Delayed close event from replaced dialog arriving while second is open must be ignored
    let secondSettled = false;
    second.then(() => { secondSettled = true; });
    sandbox.askClosed();
    await Promise.resolve();
    assert.equal(secondSettled, false, 'late askClosed must not resolve active replacement');

    els.confirmCount.value = '4';
    els.confirmDialog.close('ok');
    assert.equal(await second, '4');
  }

  // 4. placeAsk: phone, missing/zero-size anchor, body focus, ancestor lookup, 4 placements & clamping
  {
    // Phone skips inline positioning and clears old styles
    const phone = makeHarness({ phone: true });
    Object.assign(phone.els.confirmDialog.style, { margin: '0', top: '10px', left: '20px', right: 'auto', bottom: 'auto' });
    const btn = makeEl('BUTTON');
    btn._rect = { left: 100, top: 100, right: 140, bottom: 130, width: 40, height: 30 };
    phone.document.activeElement = btn;
    phone.sandbox.placeAsk(btn);
    assert.equal(phone.els.confirmDialog.style.top, '');
    assert.equal(phone.els.confirmDialog.style.left, '');
    assert.equal(phone.els.confirmDialog.style.margin, '');

    // Body focus & zero-size rect leave styles cleared
    const desk = makeHarness({ docW: 1000, docH: 700 });
    Object.assign(desk.els.confirmDialog.style, { margin: '0', top: '5px', left: '5px', right: 'auto', bottom: 'auto' });
    desk.sandbox.placeAsk(null);
    assert.equal(desk.els.confirmDialog.style.top, '');

    const zero = makeEl('BUTTON');
    zero._rect = { left: 10, top: 10, right: 10, bottom: 10, width: 0, height: 0 };
    desk.sandbox.placeAsk(zero);
    assert.equal(desk.els.confirmDialog.style.left, '');

    // Closest .card ancestor used rather than button
    const card = makeEl('DIV');
    card._rect = { left: 200, top: 100, right: 400, bottom: 300, width: 200, height: 200 };
    const cardBtn = makeEl('BUTTON');
    cardBtn._rect = { left: 210, top: 110, right: 230, bottom: 130, width: 20, height: 20 };
    cardBtn.closest = (sel) => (sel.includes('.card') ? card : null);
    desk.sandbox.placeAsk(cardBtn);
    // Below: top = 300 + 8 = 308; left = 200 + 100 - 150 = 150
    assert.equal(desk.els.confirmDialog.style.top, '308px');
    assert.equal(desk.els.confirmDialog.style.left, '150px');
    assert.equal(desk.els.confirmDialog.style.margin, '0');
    assert.equal(desk.els.confirmDialog.style.right, 'auto');
    assert.equal(desk.els.confirmDialog.style.bottom, 'auto');

    // Above when no room below
    const nearBottom = makeEl('DIV');
    nearBottom._rect = { left: 300, top: 500, right: 500, bottom: 650, width: 200, height: 150 };
    desk.sandbox.placeAsk(nearBottom);
    // Above: top = 500 - 8 - 160 = 332
    assert.equal(desk.els.confirmDialog.style.top, '332px');
    assert.equal(desk.els.confirmDialog.style.left, '250px');

    // Right when no room below or above
    const tallLeft = makeEl('DIV');
    tallLeft._rect = { left: 50, top: 100, right: 250, bottom: 650, width: 200, height: 550 };
    desk.sandbox.placeAsk(tallLeft);
    // Right: left = 250 + 8 = 258; centreY = 375 - 80 = 295
    assert.equal(desk.els.confirmDialog.style.left, '258px');
    assert.equal(desk.els.confirmDialog.style.top, '295px');

    // Left when no room below, above, or right
    const tallRight = makeEl('DIV');
    tallRight._rect = { left: 750, top: 100, right: 960, bottom: 650, width: 210, height: 550 };
    desk.sandbox.placeAsk(tallRight);
    // Left: left = 750 - 8 - 300 = 442
    assert.equal(desk.els.confirmDialog.style.left, '442px');
    assert.equal(desk.els.confirmDialog.style.top, '295px');

    // Fallback clamps below into viewport when nowhere fits and ignores scrollbar width
    const full = makeEl('DIV');
    full._rect = { left: 0, top: 0, right: 1000, bottom: 700, width: 1000, height: 700 };
    desk.sandbox.placeAsk(full);
    assert.equal(desk.els.confirmDialog.style.top, `${700 - 160 - 8}px`);
    assert.equal(desk.els.confirmDialog.style.left, '350px');

    // Dialog wider/taller than viewport clamps to room (8px)
    const tiny = makeHarness({ docW: 200, docH: 100 });
    tiny.sandbox.placeAsk(full);
    assert.equal(tiny.els.confirmDialog.style.left, '8px');
    assert.equal(tiny.els.confirmDialog.style.top, '8px');
  }

  console.log('passed');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""


GALLERY_IMPORT_SCRIPT = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = process.argv[2];
const source = fs.readFileSync(path.join(root, 'web', 'scripts', 'gallery-import.js'), 'utf8').replace(/\r\n/g, '\n');

function makeEl(id) {
  const listeners = {};
  return {
    id,
    open: false,
    hidden: false,
    value: '',
    title: '',
    textContent: '',
    files: [],
    attrs: {},
    focused: 0,
    clicked: 0,
    onclick: null,
    onchange: null,
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return this.attrs[k]; },
    focus() { this.focused += 1; },
    click() { this.clicked += 1; },
    showModal() { this.open = true; },
    close() {
      this.open = false;
      this.dispatch('close', {});
    },
    addEventListener(type, fn) {
      (listeners[type] ||= []).push(fn);
    },
    dispatch(type, event) {
      for (const fn of listeners[type] || []) fn(event);
    },
  };
}

function makeEvent(extra = {}) {
  return {
    defaultPrevented: false,
    propagationStopped: false,
    preventDefault() { this.defaultPrevented = true; },
    stopPropagation() { this.propagationStopped = true; },
    ...extra,
  };
}

function makeHarness({ apiImpl, phone = false } = {}) {
  const byId = {};
  for (const id of [
    'btn-gallery-import', 'btn-gallery-more', 'gallery-import-dialog',
    'gallery-import-choose', 'gallery-import-file', 'gallery-import-run',
    'gallery-import-view', 'gallery-import-close', 'gallery-import-status',
  ]) {
    byId[id] = makeEl(id);
  }
  const calls = { api: [], resetGallery: 0, openLightbox: [] };
  const ownImageIds = new Set();
  const els = { lightbox: { open: false } };
  const sandbox = vm.createContext({
    console,
    $: (id) => byId[id] || null,
    els,
    ownImageIds,
    galleryRecords: [],
    pageDrag: false,
    isPhone: () => phone,
    resetGallery: async () => { calls.resetGallery += 1; },
    openLightbox: (rec, list, mode) => { calls.openLightbox.push({ rec, list, mode }); },
    api: async (url, opts) => {
      calls.api.push({ url, opts });
      if (apiImpl) return apiImpl(url, opts);
      return { id: 77, imported_name: 'photo.png' };
    },
  });
  new vm.Script(source, { filename: 'gallery-import.js' }).runInContext(sandbox);
  return { sandbox, byId, calls, ownImageIds, els };
}

(async () => {
  // 1. syncGalleryImport + stageGalleryImport transitions
  {
    const { sandbox, byId } = makeHarness();
    sandbox.syncGalleryImport();
    assert.equal(byId['gallery-import-choose'].getAttribute('aria-disabled'), 'false');
    assert.equal(byId['gallery-import-run'].getAttribute('aria-disabled'), 'true');
    assert.equal(byId['gallery-import-run'].title, 'Choose, drop or paste an image first');
    assert.equal(byId['gallery-import-view'].hidden, true);

    // Empty list does nothing
    sandbox.stageGalleryImport([]);
    assert.equal(byId['gallery-import-status'].textContent, '');

    // Single file stages it
    const f1 = { name: 'cat & dog.png', size: 12 };
    sandbox.stageGalleryImport([f1]);
    assert.equal(byId['gallery-import-status'].textContent, 'cat & dog.png');
    assert.equal(byId['gallery-import-run'].getAttribute('aria-disabled'), 'false');

    // Empty list preserves already staged file
    sandbox.stageGalleryImport([]);
    assert.equal(byId['gallery-import-status'].textContent, 'cat & dog.png');
    assert.equal(byId['gallery-import-run'].getAttribute('aria-disabled'), 'false');

    // Multiple files clears staged file and explains why
    sandbox.stageGalleryImport([f1, { name: 'two.png' }]);
    assert.equal(byId['gallery-import-status'].textContent, 'Choose, drop or paste one image at a time.');
    assert.equal(byId['gallery-import-run'].getAttribute('aria-disabled'), 'true');

    // Running without staged file shows refusal reason and skips API
    await sandbox.runGalleryImport();
    assert.equal(byId['gallery-import-status'].textContent, 'Choose, drop or paste an image first');
  }

  // 2. Successful import, pending guards, retryable failure
  {
    let release;
    let mode = 'pending';
    const h = makeHarness({
      apiImpl: () => new Promise((resolve, reject) => {
        if (mode === 'fail') reject(new Error('Unsupported format'));
        else release = resolve;
      }),
    });
    h.sandbox.setupGalleryImport();
    const f1 = { name: 'a b/c.png', size: 5 };
    h.sandbox.stageGalleryImport([f1]);

    const runPromise = h.sandbox.runGalleryImport();
    assert.equal(h.byId['gallery-import-status'].textContent, 'Importing a b/c.png…');
    assert.equal(h.byId['gallery-import-choose'].getAttribute('aria-disabled'), 'true');
    assert.equal(h.byId['gallery-import-run'].getAttribute('aria-disabled'), 'true');

    // Staging, choosing, closing, and double-running while pending
    h.sandbox.stageGalleryImport([{ name: 'other.png' }]);
    assert.equal(h.byId['gallery-import-status'].textContent, 'Importing a b/c.png…');
    h.byId['gallery-import-choose'].onclick();
    assert.equal(h.byId['gallery-import-file'].clicked, 0);
    assert.equal(h.byId['gallery-import-status'].textContent, 'Wait for the image to finish importing');
    await h.sandbox.runGalleryImport();
    assert.equal(h.calls.api.length, 1);

    // Close dialog mid-flight does not wipe pending staged/imported state
    h.byId['gallery-import-dialog'].open = true;
    h.byId['gallery-import-dialog'].close();

    release({ id: 42, imported_name: 'c.png' });
    await runPromise;

    assert.equal(h.calls.api[0].url, '/api/gallery/import?name=a%20b%2Fc.png');
    assert.equal(h.calls.api[0].opts.method, 'POST');
    assert.equal(h.calls.api[0].opts.headers['Content-Type'], 'application/octet-stream');
    assert.equal(h.calls.api[0].opts.body, f1);
    assert.equal(h.ownImageIds.has(42), true);
    assert.equal(h.calls.resetGallery, 1);
    assert.equal(h.byId['gallery-import-status'].textContent, 'Imported c.png as #42.');
    assert.equal(h.byId['gallery-import-view'].hidden, false);
    assert.equal(h.byId['gallery-import-run'].getAttribute('aria-disabled'), 'true');

    // View button opens lightbox with fallback record when not yet in galleryRecords
    h.byId['gallery-import-dialog'].open = true;
    h.byId['gallery-import-view'].onclick();
    assert.equal(h.byId['gallery-import-dialog'].open, false);
    assert.equal(h.calls.openLightbox.length, 1);
    assert.equal(h.calls.openLightbox[0].rec.id, 42);
    assert.equal(h.calls.openLightbox[0].mode, 'import');

    // Failed import keeps staged file for retry and unlocks controls
    mode = 'fail';
    const f2 = { name: 'bad.bin' };
    h.sandbox.stageGalleryImport([f2]);
    assert.equal(h.byId['gallery-import-view'].hidden, true, 'staging clears previous imported image');
    await h.sandbox.runGalleryImport();
    assert.equal(h.byId['gallery-import-status'].textContent, 'Unsupported format');
    assert.equal(h.byId['gallery-import-choose'].getAttribute('aria-disabled'), 'false');
    assert.equal(h.byId['gallery-import-run'].getAttribute('aria-disabled'), 'false', 'failed import keeps file staged for retry');
  }

  // 3. View button uses visible galleryRecords entry when present
  {
    const h = makeHarness();
    h.sandbox.setupGalleryImport();
    h.sandbox.stageGalleryImport([{ name: 'ok.png' }]);
    await h.sandbox.runGalleryImport();
    const visible = { id: 77, imported_name: 'photo.png', extra: true };
    h.sandbox.galleryRecords = [visible, { id: 78 }];
    h.byId['gallery-import-dialog'].open = true;
    h.byId['gallery-import-view'].onclick();
    assert.equal(h.calls.openLightbox[0].rec, visible);
    assert.equal(h.calls.openLightbox[0].list, h.sandbox.galleryRecords);
    assert.equal(h.calls.openLightbox[0].mode, null);
  }

  // 4. Open, file input, drag/drop, paste, close focus restoration (desktop vs phone & lightbox open)
  {
    const desk = makeHarness({ phone: false });
    desk.sandbox.setupGalleryImport();
    desk.sandbox.galleryImportNote('old');
    desk.byId['btn-gallery-import'].onclick();
    assert.equal(desk.byId['gallery-import-dialog'].open, true);
    assert.equal(desk.byId['gallery-import-status'].textContent, '');
    assert.equal(desk.byId['gallery-import-choose'].focused, 1);

    // Calling open again while already open is a no-op
    desk.byId['btn-gallery-import'].onclick();
    assert.equal(desk.byId['gallery-import-choose'].focused, 1);

    // File input onchange stages and resets input.value
    const fileEl = desk.byId['gallery-import-file'];
    fileEl.files = [{ name: 'picked.png' }];
    fileEl.value = 'C:\\fakepath\\picked.png';
    fileEl.onchange();
    assert.equal(fileEl.value, '');
    assert.equal(desk.byId['gallery-import-status'].textContent, 'picked.png');

    // Drag/drop ignores pageDrag and non-Files
    const dialog = desk.byId['gallery-import-dialog'];
    desk.sandbox.pageDrag = true;
    const evPage = makeEvent({ dataTransfer: { types: ['Files'], files: [{ name: 'x.png' }], dropEffect: '' } });
    dialog.dispatch('drop', evPage);
    assert.equal(evPage.defaultPrevented, false);
    desk.sandbox.pageDrag = false;

    const evText = makeEvent({ dataTransfer: { types: ['text/plain'], files: [], dropEffect: '' } });
    dialog.dispatch('dragover', evText);
    assert.equal(evText.defaultPrevented, false);

    const evDrag = makeEvent({ dataTransfer: { types: ['Files'], files: [], dropEffect: '' } });
    dialog.dispatch('dragover', evDrag);
    assert.equal(evDrag.defaultPrevented, true);
    assert.equal(evDrag.propagationStopped, true);
    assert.equal(evDrag.dataTransfer.dropEffect, 'copy');

    const evDrop = makeEvent({ dataTransfer: { types: ['Files'], files: [{ name: 'dropped.png' }], dropEffect: '' } });
    dialog.dispatch('drop', evDrop);
    assert.equal(evDrop.defaultPrevented, true);
    assert.equal(desk.byId['gallery-import-status'].textContent, 'dropped.png');

    // Paste ignores empty files, stages real files
    const evEmptyPaste = makeEvent({ clipboardData: { files: [] } });
    dialog.dispatch('paste', evEmptyPaste);
    assert.equal(evEmptyPaste.defaultPrevented, false);
    assert.equal(desk.byId['gallery-import-status'].textContent, 'dropped.png');

    const evPaste = makeEvent({ clipboardData: { files: [{ name: 'pasted.png' }] } });
    dialog.dispatch('paste', evPaste);
    assert.equal(evPaste.defaultPrevented, true);
    assert.equal(desk.byId['gallery-import-status'].textContent, 'pasted.png');

    // Close clears staged file and focuses btn-gallery-import on desktop
    desk.byId['gallery-import-close'].onclick();
    assert.equal(desk.byId['gallery-import-dialog'].open, false);
    assert.equal(desk.byId['btn-gallery-import'].focused, 1);
    assert.equal(desk.byId['gallery-import-run'].getAttribute('aria-disabled'), 'true');

    // Phone focuses btn-gallery-more; lightbox open skips focus restore
    const phone = makeHarness({ phone: true });
    phone.sandbox.setupGalleryImport();
    phone.byId['gallery-import-dialog'].open = true;
    phone.byId['gallery-import-dialog'].close();
    assert.equal(phone.byId['btn-gallery-more'].focused, 1);
    phone.els.lightbox.open = true;
    phone.byId['gallery-import-dialog'].open = true;
    phone.byId['gallery-import-dialog'].close();
    assert.equal(phone.byId['btn-gallery-more'].focused, 1);
  }

  console.log('passed');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""


BUNDLE_RESTORE_SCRIPT = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = process.argv[2];
const source = fs.readFileSync(path.join(root, 'web', 'scripts', 'bundle-restore.js'), 'utf8').replace(/\r\n/g, '\n');

function makeNode(tag = 'DIV') {
  return {
    tagName: tag,
    id: '',
    type: '',
    className: '',
    hidden: false,
    disabled: false,
    checked: false,
    title: '',
    textContent: '',
    dataset: {},
    attrs: {},
    children: [],
    focused: 0,
    onclick: null,
    onchange: null,
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return this.attrs[k]; },
    focus() { this.focused += 1; },
    append(...nodes) { this.children.push(...nodes); },
    replaceChildren(...nodes) { this.children = nodes; },
    querySelectorAll(sel) {
      const out = [];
      const walk = (node) => {
        for (const c of node.children || []) {
          if (typeof c === 'object' && c) {
            if (sel === 'input' && c.tagName === 'INPUT') out.push(c);
            walk(c);
          }
        }
      };
      walk(this);
      return out;
    },
    querySelector(sel) {
      if (sel.startsWith('#')) {
        const target = sel.slice(1);
        return this._parts?.[target] || null;
      }
      return this.querySelectorAll(sel)[0] || null;
    },
  };
}

function makeTemplate() {
  const makePanel = () => {
    const panel = makeNode('SECTION');
    panel.id = 'bundle-restore-panel';
    panel.hidden = true;
    panel._parts = {};
    for (const part of ['title', 'status', 'confirm', 'retry', 'cancel', 'replay', 'dependencies']) {
      const el = makeNode(part === 'dependencies' ? 'UL' : (['confirm', 'retry', 'cancel'].includes(part) ? 'BUTTON' : 'DIV'));
      el.id = 'bundle-restore-' + part;
      el.textContent = part[0].toUpperCase() + part.slice(1);
      if (part === 'retry' || part === 'replay') el.hidden = true;
      panel._parts[el.id] = el;
    }
    return panel;
  };
  return { content: { firstElementChild: { cloneNode: () => makePanel() } } };
}

function makeHarness({ apiImpl, startOpImpl, hold = '' } = {}) {
  const calls = { api: [], startOp: [], errors: [], closed: 0, expired: 0 };
  const template = makeTemplate();
  const sandbox = vm.createContext({
    console,
    AbortController,
    BUNDLE_BROWSE_PATH: '/api/gallery/bundles/browse',
    bundleView: null,
    $: (id) => (id === 'bundle-restore-template' ? template : null),
    document: { createElement: (tag) => makeNode(tag.toUpperCase()) },
    excerpt: (text, max) => (text.length > max ? text.slice(0, max - 1) + '…' : text),
    bundleActionHold: () => hold,
    armBundleBrowserExpiry: () => { calls.expired += 1; },
    bundleBrowserError: (view, err) => { calls.errors.push({ view, err }); },
    closeBundleBrowser: () => { calls.closed += 1; },
    api: async (url, opts) => {
      calls.api.push({ url, opts });
      if (apiImpl) return apiImpl(url, opts);
      return { dependencies: [] };
    },
    startBundleOperation: async (url, opts, op) => {
      calls.startOp.push({ url, opts, op });
      sandbox.syncBundleRestoreControls();
      if (startOpImpl) return startOpImpl(url, opts, op);
      return { status: { state: 'running' } };
    },
  });
  new vm.Script(source, { filename: 'bundle-restore.js' }).runInContext(sandbox);
  const view = { token: 'tok-abc', detail: null };
  sandbox.bundleView = view;
  const restore = sandbox.bundleRestoreControl(view, { id: 10 });
  view.detail = { id: 10, restore };
  return { sandbox, view, restore, calls, setHold: (v) => { hold = v; } };
}

function nodeText(node) {
  if (typeof node === 'string') return node;
  if (!node) return '';
  return (node.children?.length ? node.children.map(nodeText).join('') : node.textContent) || '';
}

(async () => {
  // 1. Constants + empty dependencies + sync no-op without active restore
  {
    const h = makeHarness();
    assert.equal(vm.runInContext('BUNDLE_RESTORE_PATH', h.sandbox), '/api/gallery/bundles/browse/restore');
    h.restore.preview = { dependencies: [] };
    h.sandbox.renderBundleRestoreDependencies(h.restore);
    assert.equal(h.restore.list.hidden, true);
    assert.equal(h.restore.status.textContent, 'This image has no replay dependencies.');
    assert.equal(h.restore.replay.hidden, true);

    h.sandbox.bundleView = null;
    h.sandbox.syncBundleRestoreControls(); // safe no-op
  }

  // 2. Grouping, unproven uses, mixed statuses, masks, binned, excerpt, transitive toggle hints
  {
    const h = makeHarness();
    h.restore.preview = {
      dependencies: [
        { kind: 'image', id: 20, status: 'available', role: 'refine', used_by: 10, prompt: 'source twenty' },
        { kind: 'image', id: 20, status: 'available', role: 'refine', used_by: 10, prompt: 'source twenty' }, // dup role
        { kind: 'image', id: 20, status: 'available', role: 'reference', used_by: 10, prompt: 'source twenty' },
        { kind: 'image', id: 20, status: 'missing', role: 'edit', used_by: 10 }, // different status stays separate
        { kind: 'image', id: null, status: 'missing', role: 'controlnet', used_by: 10 }, // unproven stays separate
        { kind: 'image', id: null, status: 'missing', role: 'controlnet', used_by: 10 },
        { kind: 'image', id: 30, status: 'present', role: 'reference', used_by: 10, binned: true },
        { kind: 'mask', id: 'abcdef0123456789', status: 'available', role: 'mask', used_by: 10 },
        { kind: 'mask', id: null, status: 'missing', role: 'mask', used_by: 20 },
      ],
    };
    h.sandbox.renderBundleRestoreDependencies(h.restore);
    assert.equal(h.restore.list.hidden, false);
    assert.equal(h.restore.list.children.length, 7);
    assert.equal(h.restore.status.textContent, 'Choose any archived source images to include.');
    const texts = h.restore.list.children.map(nodeText);
    assert.ok(texts[0].includes('Include image #20'));
    assert.ok(texts[0].includes('Refine source for #10 · Reference for #10'));
    assert.equal(texts[0].split('Refine source for #10').length - 1, 1, 'duplicate purpose deduplicated');
    assert.ok(texts[0].includes('source twenty'));
    assert.ok(texts[1].includes('Image #20 · Unavailable'));
    assert.ok(texts[2].includes('Source image · Unavailable'));
    assert.ok(texts[3].includes('Source image · Unavailable'));
    assert.ok(texts[4].includes('Image #30 · Already present'));
    assert.ok(texts[4].includes('In the recycle bin'));
    assert.ok(texts[5].includes('Mask abcdef012345 · Available in the archive'));
    assert.ok(texts[6].includes('Mask · Unavailable'));

    // Initial hint for #10: available #20 unselected, missing, binned
    assert.equal(h.restore.replay.hidden, false);
    assert.equal(
      h.restore.replay.textContent,
      'Include required source images to keep replay available. An unavailable source or mask may prevent replay. Bring required images out of the recycle bin before replay.',
    );

    // Transitive dependency test: selecting #20 clears available warning and activates #20's own missing mask
    h.restore.preview = {
      dependencies: [
        { kind: 'image', id: 20, status: 'available', role: 'refine', used_by: 10 },
        { kind: 'image', id: 21, status: 'available', role: 'reference', used_by: 20 },
        { kind: 'mask', id: 'mask20', status: 'missing', role: 'mask', used_by: 20 },
      ],
    };
    h.sandbox.renderBundleRestoreDependencies(h.restore);
    assert.equal(h.restore.replay.textContent, 'Include required source images to keep replay available.');

    const inputs = h.restore.list.querySelectorAll('input');
    assert.equal(inputs.length, 2);
    inputs[0].checked = true;
    inputs[0].onchange();
    assert.equal(h.restore.selected.has(20), true);
    assert.equal(
      h.restore.replay.textContent,
      'Include required source images to keep replay available. An unavailable source or mask may prevent replay.',
    );
    inputs[1].checked = true;
    inputs[1].onchange();
    assert.equal(h.restore.replay.textContent, 'An unavailable source or mask may prevent replay.');

    // Unchecking #20 deactivates #20's transitive missing mask warning
    inputs[0].checked = false;
    inputs[0].onchange();
    assert.equal(h.restore.selected.has(20), false);
    assert.equal(h.restore.replay.textContent, 'Include required source images to keep replay available.');
  }

  // 3. readBundleRestorePreview: success, non-fatal error + retry, bundle_view_closed, abort & stale view
  {
    const h = makeHarness({
      apiImpl: async () => ({ dependencies: [{ kind: 'image', id: 5, status: 'present', role: 'reference', used_by: 10 }] }),
    });
    await h.sandbox.readBundleRestorePreview(h.view, h.restore);
    assert.equal(h.calls.api[0].url, '/api/gallery/bundles/browse/restore/preview');
    assert.equal(h.calls.api[0].opts.headers['X-Bundle-View'], 'tok-abc');
    assert.deepEqual(JSON.parse(h.calls.api[0].opts.body), { image_id: 10 });
    assert.equal(h.calls.expired, 1);
    assert.equal(h.restore.read, null);
    assert.equal(h.restore.status.textContent, 'Replay dependencies for this image.');
    assert.equal(h.restore.confirm.getAttribute('aria-disabled'), 'false');

    // Non-fatal preview error shows message and Retry button
    const hErr = makeHarness({ apiImpl: async () => { throw new Error('Archive unreadable'); } });
    await hErr.sandbox.readBundleRestorePreview(hErr.view, hErr.restore);
    assert.equal(hErr.restore.status.textContent, 'Archive unreadable');
    assert.equal(hErr.restore.retry.hidden, false);
    assert.equal(hErr.restore.confirm.getAttribute('aria-disabled'), 'true');
    assert.equal(hErr.restore.confirm.title, 'Read the restore preview first');

    // bundle_view_closed routes to bundleBrowserError
    const closedErr = Object.assign(new Error('View closed'), { code: 'bundle_view_closed' });
    const hClosed = makeHarness({ apiImpl: async () => { throw closedErr; } });
    await hClosed.sandbox.readBundleRestorePreview(hClosed.view, hClosed.restore);
    assert.equal(hClosed.calls.errors.length, 1);
    assert.equal(hClosed.calls.errors[0].err, closedErr);

    // Stale view response discarded
    let resolvePreview;
    const hStale = makeHarness({ apiImpl: () => new Promise((r) => { resolvePreview = r; }) });
    const pending = hStale.sandbox.readBundleRestorePreview(hStale.view, hStale.restore);
    hStale.sandbox.bundleView = { token: 'other' };
    resolvePreview({ dependencies: [] });
    await pending;
    assert.equal(hStale.restore.preview, null);
    assert.equal(hStale.calls.expired, 0);
  }

  // 4. confirmBundleRestore + toggle/cancel/retry lifecycle + double-submit guard + hold precedence
  {
    let resolveOp;
    const h = makeHarness({
      apiImpl: async () => ({ dependencies: [{ kind: 'image', id: 20, status: 'available', role: 'refine', used_by: 10 }] }),
      startOpImpl: () => new Promise((r) => { resolveOp = r; }),
      hold: 'Wait for another bundle op',
    });

    // Toggle opens panel & starts preview
    h.restore.button.onclick();
    assert.equal(h.restore.panel.hidden, false);
    assert.equal(h.restore.button.getAttribute('aria-expanded'), 'true');
    assert.equal(h.restore.title.focused, 1);
    await new Promise((r) => setTimeout(r, 0));
    assert.equal(h.restore.confirm.getAttribute('aria-disabled'), 'true');
    assert.equal(h.restore.confirm.title, 'Wait for another bundle op');

    // Confirm while held refuses with title + '.'
    await h.sandbox.confirmBundleRestore(h.view, h.restore);
    assert.equal(h.calls.startOp.length, 0);
    assert.equal(h.restore.status.textContent, 'Wait for another bundle op.');

    // Lift hold, select dependency, start restore, test sending locks & double-submit
    h.setHold('');
    const cb = h.restore.list.querySelectorAll('input')[0];
    cb.checked = true;
    cb.onchange();
    const confirmPromise = h.sandbox.confirmBundleRestore(h.view, h.restore);
    assert.equal(h.restore.sending, true);
    assert.equal(cb.disabled, true);
    assert.equal(h.restore.cancel.getAttribute('aria-disabled'), 'true');
    assert.equal(h.restore.button.getAttribute('aria-disabled'), 'true');

    // Cancel and second confirm are both blocked while sending
    h.restore.cancel.onclick();
    assert.equal(h.restore.panel.hidden, false);
    assert.equal(h.restore.status.textContent, 'The restore request is being sent.');
    await h.sandbox.confirmBundleRestore(h.view, h.restore);
    assert.equal(h.calls.startOp.length, 1);
    assert.deepEqual(JSON.parse(h.calls.startOp[0].opts.body), { image_id: 10, include_ids: [20] });

    resolveOp({ status: { state: 'running' } });
    await confirmPromise;
    assert.equal(h.restore.sending, false);
    assert.equal(h.calls.closed, 1);

    // Cancel while preview is idle aborts read, hides panel, focuses button
    const hCancel = makeHarness({ apiImpl: () => new Promise(() => {}) });
    hCancel.restore.button.onclick();
    const activeRead = hCancel.restore.read;
    assert.equal(activeRead.signal.aborted, false);
    hCancel.restore.button.onclick(); // second click acts as cancel
    assert.equal(activeRead.signal.aborted, true);
    assert.equal(hCancel.restore.panel.hidden, true);
    assert.equal(hCancel.restore.button.getAttribute('aria-expanded'), 'false');
    assert.equal(hCancel.restore.button.focused, 1);

    // Retry focuses title and re-reads
    hCancel.restore.retry.onclick();
    assert.equal(hCancel.calls.api.length, 2);

    // Error on confirm (ordinary and bundle_view_closed)
    const hConfirmErr = makeHarness({ startOpImpl: async () => ({ error: new Error('Disk full') }) });
    hConfirmErr.restore.preview = { dependencies: [] };
    await hConfirmErr.sandbox.confirmBundleRestore(hConfirmErr.view, hConfirmErr.restore);
    assert.equal(hConfirmErr.restore.status.textContent, 'Disk full');
    assert.equal(hConfirmErr.calls.closed, 0);

    const closedErr = Object.assign(new Error('Expired'), { code: 'bundle_view_closed' });
    const hConfirmClosed = makeHarness({ startOpImpl: async () => ({ error: closedErr }) });
    hConfirmClosed.restore.preview = { dependencies: [] };
    await hConfirmClosed.sandbox.confirmBundleRestore(hConfirmClosed.view, hConfirmClosed.restore);
    assert.equal(hConfirmClosed.calls.errors.length, 1);
  }

  console.log('passed');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""


BUNDLE_BROWSER_SCRIPT = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = process.argv[2];
const source = fs.readFileSync(path.join(root, 'web', 'scripts', 'bundle-browser.js'), 'utf8').replace(/\r\n/g, '\n');

function makeNode(tag = 'DIV') {
  const listeners = {};
  return {
    tagName: tag,
    id: '',
    type: '',
    className: '',
    value: '',
    checked: false,
    hidden: false,
    open: false,
    scrollTop: 99,
    title: '',
    alt: '',
    textContent: '',
    dataset: {},
    attrs: {},
    children: [],
    focused: 0,
    scrolled: 0,
    onclick: null,
    oninput: null,
    onchange: null,
    setAttribute(k, v) { this.attrs[k] = String(v); if (k === 'src') this._src = String(v); },
    getAttribute(k) { return this.attrs[k]; },
    hasAttribute(k) { return k === 'src' ? this._src !== undefined : k in this.attrs; },
    get src() { return this._src || ''; },
    set src(v) { this._src = String(v); },
    focus() { this.focused += 1; },
    scrollIntoView() { this.scrolled += 1; },
    click() { if (this.onclick) this.onclick(); },
    showModal() { this.open = true; },
    close() {
      this.open = false;
      this.dispatch('close', {});
    },
    append(...nodes) { this.children.push(...nodes); },
    replaceChildren(...nodes) { this.children = nodes; },
    contains(target) {
      if (target === this) return true;
      return this.children.some((c) => typeof c === 'object' && c?.contains?.(target));
    },
    addEventListener(type, fn) { (listeners[type] ||= []).push(fn); },
    dispatch(type, event) { for (const fn of listeners[type] || []) fn(event); },
  };
}

function makeHarness({ apiImpl, tokenByte = 0xab } = {}) {
  const byId = {};
  const parts = ['', 'name', 'status', 'close', 'filters', 'prompt', 'run', 'starred', 'list', 'details', 'pages', 'prev', 'next', 'recovery', 'password', 'retry'];
  for (const part of parts) {
    const id = part ? `bundle-browser-${part}` : 'bundle-browser';
    byId[id] = makeNode(part === '' ? 'DIALOG' : (['close', 'prev', 'next', 'password', 'retry'].includes(part) ? 'BUTTON' : 'DIV'));
  }
  const timers = new Map();
  let nextTimer = 1;
  let now = 1_000_000;
  let urlSeq = 0;
  const calls = {
    api: [],
    fetch: [],
    revoked: [],
    syncControls: 0,
    focusUnlock: 0,
    facts: [],
    restoreAborts: 0,
  };
  const els = {
    bundleUnlock: { value: '' },
    bundlesDialog: makeNode('DIALOG'),
  };
  const document = {
    hidden: false,
    activeElement: null,
    listeners: {},
    createElement: (tag) => makeNode(tag.toUpperCase()),
    addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); },
    dispatch(type) { for (const fn of this.listeners[type] || []) fn(); },
  };
  const window = {
    listeners: {},
    addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); },
    dispatch(type) { for (const fn of this.listeners[type] || []) fn(); },
  };
  const sandbox = vm.createContext({
    console,
    AbortController,
    Uint8Array,
    crypto: { getRandomValues: (arr) => arr.fill(tokenByte) },
    URL: {
      createObjectURL: () => `blob:test-${++urlSeq}`,
      revokeObjectURL: (u) => calls.revoked.push(u),
    },
    Date: { now: () => now },
    setTimeout: (fn, delay) => {
      const id = nextTimer++;
      timers.set(id, { fn, delay });
      return id;
    },
    clearTimeout: (id) => { timers.delete(id); },
    $: (id) => byId[id] || null,
    els,
    document,
    window,
    fetch: (url, opts) => {
      calls.fetch.push({ url, opts });
      return Promise.resolve({ ok: true });
    },
    syncBundleControls: () => { calls.syncControls += 1; },
    focusBundleUnlock: () => { calls.focusUnlock += 1; },
    factsList: (rec, opts) => {
      calls.facts.push({ rec, opts });
      const node = makeNode('DL');
      node.textContent = 'FACTS';
      return node;
    },
    bundleRestoreControl: (view, rec) => {
      const restore = {
        id: rec.id,
        button: makeNode('BUTTON'),
        panel: makeNode('SECTION'),
        read: { abort() { calls.restoreAborts += 1; } },
      };
      return restore;
    },
    api: async (url, opts, kind) => {
      calls.api.push({ url, opts, kind });
      if (apiImpl) return apiImpl(url, opts, kind);
      throw new Error(`unexpected api ${url}`);
    },
  });
  new vm.Script(source, { filename: 'bundle-browser.js' }).runInContext(sandbox);
  const expectedToken = tokenByte.toString(16).padStart(2, '0').repeat(32);
  return {
    sandbox,
    byId,
    els,
    document,
    window,
    calls,
    timers,
    expectedToken,
    getView: () => vm.runInContext('bundleView', sandbox),
    advanceNow: (ms) => { now += ms; },
    flushTimersByDelay: (delay) => {
      for (const [id, t] of [...timers.entries()]) {
        if (t.delay === delay) {
          timers.delete(id);
          t.fn();
        }
      }
    },
  };
}

function collectByTag(node, tag, out = []) {
  if (node?.tagName === tag) out.push(node);
  for (const c of node?.children || []) if (typeof c === 'object') collectByTag(c, tag, out);
  return out;
}

(async () => {
  // 1. Pure helpers
  {
    const h = makeHarness();
    assert.equal(h.sandbox.bundleBrowserImageURL('a/b c'), '/api/gallery/bundles/browse/thumb/a%2Fb%20c');
    assert.equal(h.sandbox.bundleBrowserImageLabel({ id: 5, favorite: false, settings: {} }), '#5');
    assert.equal(h.sandbox.bundleBrowserImageLabel({ id: 5, favorite: true, settings: {} }), '#5 · Starred');
    assert.equal(
      h.sandbox.bundleBrowserImageLabel({ id: 5, favorite: true, settings: { binned_at: '2026-01-01' } }),
      '#5 · Starred · In recycle bin',
    );
    const factsRec = h.sandbox.bundleBrowserFactsRecord({
      id: 9,
      prompt: 'real prompt',
      run_id: 'r1',
      favorite: true,
      settings: { prompt: 'stale', steps: 20, model_id: 'm1' },
    });
    assert.equal(factsRec.id, 9);
    assert.equal(factsRec.prompt, 'real prompt');
    assert.equal(factsRec.run_id, 'r1');
    assert.equal(factsRec.favorite, true);
    assert.equal(factsRec.steps, 20);
  }

  // 2. openBundleBrowser: protected success clears password, 4xx skips DELETE, 5xx & bad token send DELETE, stale open revoked
  {
    const h = makeHarness({
      apiImpl: async (url, opts, kind) => {
        if (url === '/api/gallery/bundles/browse') return { token: h.expectedToken, idle_seconds: 300 };
        if (url.endsWith('/images')) return { total: 1, images: [{ id: 1, prompt: 'fox', run_id: 'r1', favorite: false, settings: {} }] };
        if (kind === 'blob') return { size: 10 };
        throw new Error(url);
      },
    });
    h.els.bundleUnlock.value = 'secret';
    await h.sandbox.openBundleBrowser('archive.ldbundle', true);
    assert.equal(h.byId['bundle-browser'].open, true);
    assert.equal(h.byId['bundle-browser-name'].textContent, 'archive.ldbundle');
    assert.equal(h.els.bundleUnlock.value, '', 'protected password cleared on successful open');
    assert.equal(h.byId['bundle-browser-filters'].hidden, false);
    assert.equal(h.calls.api[0].opts.headers['X-Bundle-View'], h.expectedToken);
    assert.deepEqual(JSON.parse(h.calls.api[0].opts.body), { name: 'archive.ldbundle', password: 'secret' });
    assert.equal(h.byId['bundle-browser-status'].textContent, '1–1 of 1 image');
    assert.equal(h.byId['bundle-browser-pages'].hidden, true);
    assert.equal(h.calls.revoked.length, 0);

    // Close revokes blob URL, sends DELETE with keepalive, resets filters & syncs controls
    h.sandbox.closeBundleBrowser();
    assert.equal(h.byId['bundle-browser'].open, false);
    assert.equal(h.calls.revoked.length, 1);
    assert.equal(h.calls.fetch.length, 1);
    assert.equal(h.calls.fetch[0].opts.method, 'DELETE');
    assert.equal(h.calls.fetch[0].opts.keepalive, true);
    assert.equal(h.calls.fetch[0].opts.headers['X-Bundle-View'], h.expectedToken);
    assert.equal(h.byId['bundle-browser-filters'].hidden, true);
    assert.ok(h.calls.syncControls >= 1);

    // 4xx rejection clears token so no DELETE is sent
    const h403 = makeHarness({
      apiImpl: async () => { throw Object.assign(new Error('Wrong password'), { status: 403 }); },
    });
    h403.els.bundleUnlock.value = 'nope';
    await h403.sandbox.openBundleBrowser('secret.ldbundle', true);
    assert.equal(h403.byId['bundle-browser-status'].textContent, 'Wrong password');
    assert.equal(h403.byId['bundle-browser-recovery'].hidden, false);
    assert.equal(h403.byId['bundle-browser-password'].hidden, false);
    assert.equal(h403.calls.fetch.length, 0, '4xx must not DELETE unacquired token');

    // 5xx failure DOES send DELETE for preallocated token
    const h500 = makeHarness({
      apiImpl: async () => { throw Object.assign(new Error('Server error'), { status: 500 }); },
    });
    await h500.sandbox.openBundleBrowser('plain.zip', false);
    assert.equal(h500.byId['bundle-browser-password'].hidden, true);
    assert.equal(h500.calls.fetch.length, 1);
    assert.equal(h500.calls.fetch[0].opts.headers['X-Bundle-View'], h500.expectedToken);

    // Mismatched receipt.token revokes both receipt.token and preallocated token
    const hMismatch = makeHarness({
      apiImpl: async () => ({ token: 'wrong-token', idle_seconds: 60 }),
    });
    await hMismatch.sandbox.openBundleBrowser('plain.zip', false);
    assert.equal(hMismatch.byId['bundle-browser-status'].textContent, 'The server returned an unexpected bundle view. Open the bundle again.');
    assert.deepEqual(hMismatch.calls.fetch.map((f) => f.opts.headers['X-Bundle-View']), ['wrong-token', hMismatch.expectedToken]);

    // Closing mid-verification discards late reply and revokes receipt.token
    let resolveOpen;
    const hLate = makeHarness({
      apiImpl: () => new Promise((r) => { resolveOpen = r; }),
    });
    const openP = hLate.sandbox.openBundleBrowser('slow.zip', false);
    hLate.sandbox.closeBundleBrowser();
    resolveOpen({ token: hLate.expectedToken, idle_seconds: 60 });
    await openP;
    assert.equal(hLate.getView(), null);
    assert.equal(hLate.calls.fetch.length, 2);
  }

  // 3. Pagination, details, technical details, prev/next nav, back button, thumb concurrency & detail live update
  {
    let activeThumbs = 0;
    let maxThumbs = 0;
    const thumbResolvers = new Map();
    const h = makeHarness({
      apiImpl: async (url, opts, kind) => {
        if (url === '/api/gallery/bundles/browse') return { token: h.expectedToken, idle_seconds: 300 };
        if (url.endsWith('/images')) {
          return {
            total: 26,
            images: [
              { id: 1, prompt: 'first', run_id: 'r1', favorite: true, settings: { steps: 10, custom_flag: true, nested_meta: { a: 1 }, empty_val: '' } },
              { id: 2, prompt: 'ignored', run_id: 'r2', favorite: false, settings: { imported_name: 'ext.png' } },
              { id: 3, prompt: 'third', run_id: 'r3', favorite: false, settings: {} },
              { id: 4, prompt: 'fourth', run_id: 'r4', favorite: false, settings: {} },
            ],
          };
        }
        if (kind === 'blob') {
          activeThumbs += 1;
          maxThumbs = Math.max(maxThumbs, activeThumbs);
          return new Promise((resolve, reject) => {
            thumbResolvers.set(url, {
              resolve: (val) => { activeThumbs -= 1; resolve(val); },
              reject: (err) => { activeThumbs -= 1; reject(err); },
            });
          });
        }
        throw new Error(url);
      },
    });
    const openP = h.sandbox.openBundleBrowser('many.zip', false);
    await new Promise((r) => setTimeout(r, 0));
    assert.equal(h.byId['bundle-browser-status'].textContent, '1–4 of 26 images');
    assert.equal(h.byId['bundle-browser-pages'].hidden, false);
    assert.equal(h.byId['bundle-browser-prev'].getAttribute('aria-disabled'), 'true');
    assert.equal(h.byId['bundle-browser-next'].getAttribute('aria-disabled'), 'false');
    assert.equal(maxThumbs, 3, 'thumb loader must cap concurrency at 3');

    // Open details for card 1 BEFORE its thumb finishes loading
    const cards = h.byId['bundle-browser-list'].children;
    assert.equal(cards[1].children[2].textContent, 'Imported · ext.png');
    cards[0].onclick();
    assert.equal(h.byId['bundle-browser-details'].hidden, false);
    assert.equal(h.byId['bundle-browser-list'].hidden, true);
    assert.equal(h.byId['bundle-browser-filters'].hidden, true);
    assert.equal(h.byId['bundle-browser'].scrollTop, 0);

    // Technical details shows only non-shown non-empty keys
    const dts = collectByTag(h.byId['bundle-browser-details'], 'DT').map((n) => n.textContent);
    const dds = collectByTag(h.byId['bundle-browser-details'], 'DD').map((n) => n.textContent);
    assert.deepEqual(dts, ['Run ID', 'Custom flag', 'Nested meta']);
    assert.deepEqual(dds, ['r1', 'true', JSON.stringify({ a: 1 }, null, 2)]);

    // Resolving thumb 1 updates both card thumbnail and open detail image
    thumbResolvers.get('/api/gallery/bundles/browse/thumb/1').resolve({ size: 1 });
    await new Promise((r) => setTimeout(r, 0));
    const detailImg = collectByTag(h.byId['bundle-browser-details'], 'IMG')[0];
    assert.equal(detailImg.src, 'blob:test-1');

    // Nav buttons: Previous disabled on first card, Next navigates & aborts restore.read
    const navButtons = collectByTag(h.byId['bundle-browser-details'], 'BUTTON').filter((b) => b.textContent.includes('Previous') || b.textContent.includes('Next'));
    assert.equal(navButtons[0].getAttribute('aria-disabled'), 'true');
    navButtons[1].onclick();
    assert.equal(h.calls.restoreAborts, 1);
    assert.equal(h.getView().detail.id, 2);

    // Failing thumb 2 updates detail image alt to 'Thumbnail unavailable'
    thumbResolvers.get('/api/gallery/bundles/browse/thumb/2').reject(new Error('404'));
    await new Promise((r) => setTimeout(r, 0));
    const detail2Img = collectByTag(h.byId['bundle-browser-details'], 'IMG')[0];
    assert.equal(detail2Img.alt, 'Thumbnail unavailable');

    // Back button aborts restore.read, restores list & pages & status, focuses card 2
    const backBtn = collectByTag(h.byId['bundle-browser-details'], 'BUTTON')[0];
    backBtn.onclick();
    assert.equal(h.calls.restoreAborts, 2);
    assert.equal(h.byId['bundle-browser-details'].hidden, true);
    assert.equal(h.byId['bundle-browser-list'].hidden, false);
    assert.equal(h.byId['bundle-browser-pages'].hidden, false);
    assert.equal(h.byId['bundle-browser-status'].textContent, '1–4 of 26 images');
    assert.equal(cards[1].focused, 1);
    assert.equal(cards[1].scrolled, 1);

    // Finish remaining thumbs
    thumbResolvers.get('/api/gallery/bundles/browse/thumb/3').resolve({ size: 1 });
    await new Promise((r) => setTimeout(r, 0));
    thumbResolvers.get('/api/gallery/bundles/browse/thumb/4').resolve({ size: 1 });
    await openP;
  }

  // 4. initBundleBrowser: debounce filter, aria-disabled prev/next, expiry via visibilitychange, password & retry buttons
  {
    const h = makeHarness({
      apiImpl: async (url) => {
        if (url === '/api/gallery/bundles/browse') return { token: h.expectedToken, idle_seconds: 10 };
        if (url.endsWith('/images')) return { total: 0, images: [] };
        throw new Error(url);
      },
    });
    h.sandbox.initBundleBrowser();
    await h.sandbox.openBundleBrowser('demo.zip', false);
    assert.equal(h.byId['bundle-browser-status'].textContent, 'No matching images.');

    // Filter debounce schedules single read after 160ms without firing expiry timer
    const beforeCalls = h.calls.api.length;
    h.byId['bundle-browser-prompt'].value = 'fox';
    h.byId['bundle-browser-prompt'].oninput();
    h.byId['bundle-browser-run'].value = 'r1';
    h.byId['bundle-browser-run'].oninput();
    h.byId['bundle-browser-starred'].checked = true;
    h.byId['bundle-browser-starred'].onchange();
    assert.equal(h.calls.api.length, beforeCalls, 'filter reads must be debounced');
    h.flushTimersByDelay(160);
    await new Promise((r) => setTimeout(r, 0));
    assert.equal(h.calls.api.length, beforeCalls + 1, 'multiple filter edits coalesce to one read');
    assert.deepEqual(
      JSON.parse(h.calls.api[beforeCalls].opts.body),
      { prompt: 'fox', run: 'r1', starred: true, offset: 0 },
    );

    // Disabled prev click explains reason without reading
    h.byId['bundle-browser-prev'].setAttribute('aria-disabled', 'true');
    h.byId['bundle-browser-prev'].title = 'This is the first page';
    const apiCountBefore = h.calls.api.length;
    h.byId['bundle-browser-prev'].onclick();
    assert.equal(h.byId['bundle-browser-status'].textContent, 'This is the first page.');
    assert.equal(h.calls.api.length, apiCountBefore);

    // visibilitychange before deadline does NOT expire; after deadline expires
    h.advanceNow(5_000);
    h.document.hidden = false;
    h.document.dispatch('visibilitychange');
    assert.notEqual(h.getView(), null);
    h.advanceNow(6_000);
    h.document.dispatch('visibilitychange');
    assert.equal(h.getView(), null);
    assert.equal(h.byId['bundle-browser-status'].textContent, 'This bundle view expired. Close it and choose Browse to open it again.');
    assert.ok(h.byId['bundle-browser-close'].focused >= 2);

    // Protected retry: empty password redirects to password focus; filled password preserves it across reopen
    const h2 = makeHarness({
      apiImpl: async (url) => {
        if (url === '/api/gallery/bundles/browse') return { token: h2.expectedToken, idle_seconds: 10 };
        if (url.endsWith('/images')) return { total: 0, images: [] };
        throw new Error(url);
      },
    });
    h2.sandbox.initBundleBrowser();
    h2.els.bundleUnlock.value = 'pw';
    await h2.sandbox.openBundleBrowser('locked.ldbundle', true);
    h2.byId['bundle-browser-retry'].onclick();
    assert.equal(h2.calls.focusUnlock, 1);
    assert.equal(h2.byId['bundle-browser'].open, false);

    h2.els.bundleUnlock.value = 'pw-first';
    await h2.sandbox.openBundleBrowser('locked.ldbundle', true);
    h2.els.bundleUnlock.value = 'pw-retry';
    h2.byId['bundle-browser-retry'].onclick();
    await new Promise((r) => setTimeout(r, 0));
    const lastOpen = h2.calls.api.filter((c) => c.url === '/api/gallery/bundles/browse').at(-1);
    assert.deepEqual(JSON.parse(lastOpen.opts.body), { name: 'locked.ldbundle', password: 'pw-retry' });
    assert.equal(h2.els.bundleUnlock.value, '', 'successful retry clears unlock field');
  }

  console.log('passed');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""


@pytest.mark.parametrize(
    ("name", "script"),
    [
        pytest.param("ask_dialog", ASK_DIALOG_SCRIPT, id="ask_dialog"),
        pytest.param("gallery_import", GALLERY_IMPORT_SCRIPT, id="gallery_import"),
        pytest.param("bundle_restore", BUNDLE_RESTORE_SCRIPT, id="bundle_restore"),
        pytest.param("bundle_browser", BUNDLE_BROWSER_SCRIPT, id="bundle_browser"),
    ],
)
def test_js_bundles_and_import(tmp_path: Path, name: str, script: str) -> None:
    _run_node(tmp_path, name, script)
