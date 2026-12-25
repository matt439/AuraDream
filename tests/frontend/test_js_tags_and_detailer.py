"""Direct Node vm tests for tag-finder.js, tag-lists.js, prompt-note.js, detailer-drawing.js.

Loads each real script from web/scripts/ (plus page-helpers.js where needed)
with minimal DOM, timer, and api shims—no browser or server.
"""
from __future__ import annotations

from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _run_node(tmp_path: Path, name: str, script: str) -> subprocess.CompletedProcess[str]:
    node = shutil.which("node")
    assert node is not None, "Node is required for the frontend JS tests"
    path = tmp_path / name
    path.write_text(script, encoding="utf-8")
    return subprocess.run(
        [node, str(path), str(ROOT)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
        check=False,
    )


PROMPT_NOTE_SCRIPT = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = process.argv[2];
const source = fs.readFileSync(path.join(root, 'web', 'scripts', 'prompt-note.js'), 'utf8');

function makeNode(tag, id = '') {
  const node = {
    tagName: tag.toUpperCase(),
    id,
    hidden: false,
    textContent: '',
    title: '',
    dataset: {},
    parentElement: null,
    children: [],
    focusCalls: [],
    append(...items) {
      for (const item of items) {
        if (item.parentElement) {
          item.parentElement.children = item.parentElement.children.filter((c) => c !== item);
        }
        item.parentElement = this;
        this.children.push(item);
      }
    },
    contains(target) {
      if (!target) return false;
      if (target === this) return true;
      return this.children.some((c) => c.contains(target));
    },
    focus(opts) {
      this.focusCalls.push(opts || {});
      doc.activeElement = this;
    },
  };
  return node;
}

const home = makeNode('div', 'home');
const altHost = makeNode('div', 'alt-host');
const throwingHost = makeNode('div', 'throwing-host');
const moveBeforeCalls = [];
altHost.moveBefore = function (child, before) {
  moveBeforeCalls.push({ child, before });
  this.append(child);
};
throwingHost.moveBefore = function () {
  throw new Error('moveBefore unsupported');
};

const promptEl = makeNode('textarea', 'prompt');
promptEl.value = 'initial';
const promptNote = makeNode('div', 'prompt-note');
promptNote.hidden = true;
const promptNoteText = makeNode('span', 'prompt-note-text');
const promptNoteUndo = makeNode('button', 'prompt-note-undo');
const promptNoteDiscard = makeNode('button', 'prompt-note-discard');
const promptExpandStop = makeNode('button', 'prompt-expand-stop');
promptNote.append(promptNoteText, promptNoteUndo, promptNoteDiscard, promptExpandStop);
home.append(promptNote);

const doc = { activeElement: promptEl };

let nextTimerId = 1;
const timers = new Map();
const microtasks = [];
let expandStopCalls = 0;
let expandStopSnapshots = [];

const sandbox = vm.createContext({
  console,
  document: doc,
  expandingPrompt: false,
  els: {
    prompt: promptEl,
    promptNote,
    promptNoteText,
    promptNoteUndo,
    promptNoteDiscard,
    promptExpandStop,
  },
  syncExpandStop: () => {
    expandStopCalls += 1;
    expandStopSnapshots.push(sandbox.readPromptUndo());
  },
  setTimeout: (fn, ms) => {
    const id = nextTimerId++;
    timers.set(id, { fn, ms });
    return id;
  },
  clearTimeout: (id) => {
    timers.delete(id);
  },
  queueMicrotask: (fn) => {
    microtasks.push(fn);
  },
});

new vm.Script(
  source
    + '\nthis.readPromptUndo = () => promptUndo;'
    + '\nthis.readPromptNoteHome = () => PROMPT_NOTE_HOME;',
  { filename: 'prompt-note.js' },
).runInContext(sandbox);

function flushMicrotasks() {
  while (microtasks.length) microtasks.shift()();
}

function fireAllTimers() {
  const entries = [...timers.entries()];
  for (const [id, entry] of entries) {
    if (!timers.has(id)) continue;
    timers.delete(id);
    entry.fn();
  }
}

// 1. Initial state.
assert.equal(sandbox.readPromptUndo(), null);
assert.equal(sandbox.readPromptNoteHome(), home);

// 2. showPromptNote reveals live region BEFORE writing textContent, sets defaults.
const events = [];
let rawText = '';
Object.defineProperty(promptNoteText, 'textContent', {
  get() { return rawText; },
  set(value) {
    events.push({ hiddenWhenWritten: promptNote.hidden, value });
    rawText = value;
  },
  configurable: true,
});

const note1 = sandbox.showPromptNote('Applied example');
assert.equal(events.length, 1);
assert.equal(events[0].hiddenWhenWritten, false);
assert.equal(events[0].value, 'Applied example');
assert.equal(promptNote.hidden, false);
assert.equal(promptNote.dataset.kind, 'write');
assert.equal(promptNote.dataset.at, 'field');
assert.equal(promptNoteUndo.hidden, true);
assert.equal(promptNoteUndo.textContent, 'Undo');
assert.equal(promptNoteUndo.title, '');
assert.equal(promptNoteDiscard.hidden, true);
assert.equal(promptExpandStop.hidden, true);
assert.equal(note1.after, 'initial');
assert.equal(timers.size, 1);
assert.equal([...timers.values()][0].ms, 15000);
assert.equal(sandbox.readPromptUndo(), note1);

// 3. Auto-drop timer respects focus inside note.
doc.activeElement = promptNoteUndo;
fireAllTimers();
assert.equal(promptNote.hidden, false, 'timer must not drop note while focused inside');
assert.equal(sandbox.readPromptUndo(), note1);

// 4. Replacing note drops prior note (onDrop + clear timer), installs new note before microtask runs.
const order = [];
let dropped1 = 0;
doc.activeElement = promptEl;
sandbox.showPromptNote('First', { onDrop: () => { dropped1 += 1; order.push('drop1'); }, ms: 5000 });
const firstTimerCount = timers.size;
assert.equal(firstTimerCount, 1);
expandStopSnapshots = [];
microtasks.length = 0;

sandbox.expandingPrompt = true;
const undoFn = () => order.push('undo2');
const discardFn = () => order.push('discard2');
const note2 = sandbox.offerPromptUndo('Second', undoFn, {
  label: 'Use it',
  title: 'Restore text',
  discard: discardFn,
  at: 'box',
  ms: 0,
});
assert.equal(dropped1, 1);
assert.equal(timers.size, 0, 'ms=0 must schedule no timer and clear previous timer');
assert.equal(promptNote.dataset.at, 'box');
assert.equal(promptNoteUndo.hidden, false);
assert.equal(promptNoteUndo.textContent, 'Use it');
assert.equal(promptNoteUndo.title, 'Restore text');
assert.equal(promptNoteDiscard.hidden, false);
assert.equal(promptExpandStop.hidden, false);
flushMicrotasks();
assert.equal(expandStopSnapshots.at(-1), note2, 'syncExpandStop must observe replacement note');

// 5. offerPromptUndo's explicit undo argument overrides options.undo.
let explicitUndo = 0;
let optionUndo = 0;
sandbox.offerPromptUndo('Override test', () => { explicitUndo += 1; }, {
  undo: () => { optionUndo += 1; },
  ms: 0,
});
sandbox.undoPromptWrite();
assert.equal(explicitUndo, 1);
assert.equal(optionUndo, 0);
assert.equal(sandbox.readPromptUndo(), null);

// 6. Host relocation uses moveBefore when present, falls back to append when it throws, returns home.
sandbox.showPromptNote('In alt', { host: altHost, ms: 0 });
assert.equal(moveBeforeCalls.length, 1);
assert.equal(moveBeforeCalls[0].child, promptNote);
assert.equal(moveBeforeCalls[0].before, null);
assert.equal(promptNote.parentElement, altHost);

sandbox.showPromptNote('In throwing', { host: throwingHost, ms: 0 });
assert.equal(promptNote.parentElement, throwingHost);

sandbox.showPromptNote('Back home', { ms: 0 });
assert.equal(promptNote.parentElement, home);

// 7. dropPromptUndo returns focus to prompt when focus was inside the note, and leaves it otherwise.
promptEl.focusCalls.length = 0;
const nFocus = sandbox.showPromptNote('Focus me', { undo: () => {}, ms: 5000 });
doc.activeElement = promptNoteUndo;
sandbox.dropPromptUndo();
assert.equal(promptNote.hidden, true);
assert.equal(promptEl.focusCalls.length, 1);
assert.equal(promptEl.focusCalls[0].preventScroll, true);
assert.equal(doc.activeElement, promptEl);
assert.equal(timers.size, 0);

// Note's again() re-displays the same message and options.
nFocus.again();
assert.equal(promptNote.hidden, false);
assert.equal(promptNoteText.textContent, 'Focus me');
assert.equal(promptNoteUndo.hidden, false);

// Timer fires when focus is outside -> drops note.
doc.activeElement = promptEl;
promptEl.focusCalls.length = 0;
fireAllTimers();
assert.equal(promptNote.hidden, true);
assert.equal(sandbox.readPromptUndo(), null);
assert.equal(promptEl.focusCalls.length, 0);

// 8. syncPromptUndo drops only 'write' and 'info' when prompt value changes.
promptEl.value = 'abc';
sandbox.showPromptNote('Write note', { kind: 'write', ms: 0 });
sandbox.syncPromptUndo();
assert.equal(promptNote.hidden, false);
promptEl.value = 'abcd';
sandbox.syncPromptUndo();
assert.equal(promptNote.hidden, true);

sandbox.showPromptNote('Info note', { kind: 'info', ms: 0 });
promptEl.value = 'changed';
sandbox.syncPromptUndo();
assert.equal(promptNote.hidden, true);

for (const kind of ['reset', 'running', 'held']) {
  sandbox.showPromptNote(`Kind ${kind}`, { kind, ms: 0 });
  promptEl.value = `changed-${kind}`;
  sandbox.syncPromptUndo();
  assert.equal(promptNote.hidden, false, `syncPromptUndo must keep ${kind}`);
}

// 9. undoPromptWrite: 'write' checks prompt matches `after`; non-'write' runs regardless; drops before calling.
const undoOrder = [];
promptEl.value = 'same';
sandbox.offerPromptUndo('Write undo stale', () => undoOrder.push('stale'), { kind: 'write', ms: 0 });
promptEl.value = 'edited';
sandbox.undoPromptWrite();
assert.equal(promptNote.hidden, true);
assert.deepEqual(undoOrder, [], 'stale write undo must not run');

promptEl.value = 'match';
sandbox.offerPromptUndo('Write undo fresh', () => {
  undoOrder.push({ hidden: promptNote.hidden, active: sandbox.readPromptUndo() });
}, { kind: 'write', ms: 0 });
sandbox.undoPromptWrite();
assert.equal(undoOrder.length, 1);
assert.equal(undoOrder[0].hidden, true);
assert.equal(undoOrder[0].active, null);

promptEl.value = 'before';
sandbox.offerPromptUndo('Reset undo', () => undoOrder.push('reset-ran'), { kind: 'reset', ms: 0 });
promptEl.value = 'after-edit';
sandbox.undoPromptWrite();
assert.equal(undoOrder.at(-1), 'reset-ran');

// No-op when no pending note or no undo.
sandbox.undoPromptWrite();
sandbox.showPromptNote('No undo', { ms: 0 });
sandbox.undoPromptWrite();
assert.equal(promptNote.hidden, false);

// 10. discardPromptNote drops before invoking discard; safe without note or discard.
const discardOrder = [];
sandbox.showPromptNote('Discard me', {
  discard: () => discardOrder.push({ hidden: promptNote.hidden, active: sandbox.readPromptUndo() }),
  ms: 0,
});
sandbox.discardPromptNote();
assert.equal(discardOrder.length, 1);
assert.equal(discardOrder[0].hidden, true);
assert.equal(discardOrder[0].active, null);
sandbox.discardPromptNote();

// 11. Stale timer callback (promptUndo !== note) is a no-op.
let staleCallback;
const origSetTimeout = sandbox.setTimeout;
sandbox.setTimeout = (fn) => { staleCallback = fn; return 999; };
sandbox.showPromptNote('One', { ms: 100 });
const cb1 = staleCallback;
sandbox.setTimeout = origSetTimeout;
const noteKeep = sandbox.showPromptNote('Two', { ms: 0 });
cb1();
assert.equal(sandbox.readPromptUndo(), noteKeep);
assert.equal(promptNote.hidden, false);

console.log('passed');
"""


def test_prompt_note_state_and_undo(tmp_path: Path):
    done = _run_node(tmp_path, "prompt_note.cjs", PROMPT_NOTE_SCRIPT)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.strip() == "passed"


TAG_FINDER_SCRIPT = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = process.argv[2];
const source = fs.readFileSync(path.join(root, 'web', 'scripts', 'tag-finder.js'), 'utf8');

function makeEl(tag, className = '') {
  return {
    tagName: tag.toUpperCase(),
    className,
    id: '',
    type: '',
    value: '',
    textContent: '',
    title: '',
    placeholder: '',
    maxLength: 0,
    hidden: false,
    dataset: {},
    attrs: {},
    children: [],
    parentElement: null,
    classList: {
      set: new Set(),
      toggle(name, force) {
        if (force === undefined) {
          if (this.set.has(name)) { this.set.delete(name); return false; }
          this.set.add(name); return true;
        }
        if (force) this.set.add(name); else this.set.delete(name);
        return !!force;
      },
      contains(name) { return this.set.has(name); },
    },
    focusCalls: [],
    append(...nodes) {
      for (const n of nodes) { n.parentElement = this; this.children.push(n); }
    },
    appendChild(n) { n.parentElement = this; this.children.push(n); return n; },
    replaceChildren(...nodes) {
      this.children = [];
      this.append(...nodes);
    },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return this.attrs[k]; },
    focus(opts) { this.focusCalls.push(opts || {}); doc.activeElement = this; },
    contains(target) {
      if (!target) return false;
      if (target === this) return true;
      return this.children.some((c) => c.contains(target));
    },
    querySelector(sel) {
      return this.querySelectorAll(sel)[0] || null;
    },
    querySelectorAll(sel) {
      const out = [];
      const walk = (node) => {
        for (const c of node.children || []) {
          if (sel.startsWith('.') && c.className.split(/\s+/).includes(sel.slice(1))) out.push(c);
          else if (sel === '[data-tag]' && c.dataset && 'tag' in c.dataset) out.push(c);
          walk(c);
        }
      };
      walk(this);
      return out;
    },
  };
}

const doc = {
  activeElement: null,
  createElement: (tag) => makeEl(tag),
};

const promptEl = makeEl('textarea');
const tagFinderMenu = makeEl('section');
tagFinderMenu.hidden = true;
const tagsMenu = makeEl('section');
tagsMenu.hidden = true;
const examplesMenu = makeEl('section');
examplesMenu.hidden = true;
doc.activeElement = promptEl;

const calls = {
  hideTagSuggestions: 0,
  showTagHelper: [],
  showExamples: [],
  applyTagSuggestion: [],
  togglePromptTag: [],
  apiUrls: [],
};

let apiImpl = async () => ({ available: true, results: [] });

const sandbox = vm.createContext({
  console,
  document: doc,
  encodeURIComponent,
  tagHelper: { name: 'animagine' },
  tagVocabularyEnabled: true,
  els: {
    prompt: promptEl,
    tagFinderMenu,
    tagsMenu,
    examplesMenu,
  },
  GALLERY_MAINTENANCE_WORDS: 'A gallery bundle import, export, backup or clear is running',
  galleryMaintenance: (err) => err?.code === 'gallery_maintenance',
  hideTagSuggestions: () => { calls.hideTagSuggestions += 1; },
  showTagHelper: (open) => { calls.showTagHelper.push(open); tagsMenu.hidden = !open; },
  showExamples: (open) => { calls.showExamples.push(open); examplesMenu.hidden = !open; },
  applyTagSuggestion: (suggestion, range) => calls.applyTagSuggestion.push({ suggestion, range }),
  togglePromptTag: (text, opts) => calls.togglePromptTag.push({ text, opts }),
  humanCount: (v) => (v >= 1000 ? `${(v / 1000).toFixed(1)}k` : String(v)),
  promptTagParts: () => promptEl.value.split(',').map((s) => s.trim()).filter(Boolean),
  api: (url) => { calls.apiUrls.push(url); return apiImpl(url); },
});

new vm.Script(
  source
    + '\nthis.readState = () => tagFinder;'
    + '\nthis.readEpoch = () => tagFinderEpoch;',
  { filename: 'tag-finder.js' },
).runInContext(sandbox);

function deferred() {
  let resolve, reject;
  const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

(async () => {
  // 1. tagFinderState resets and bumps epoch when tagHelper changes.
  const s1 = sandbox.tagFinderState();
  s1.query = 'cowlick';
  const e1 = sandbox.readEpoch();
  assert.equal(sandbox.tagFinderState(), s1);
  sandbox.tagHelper = { name: 'other' };
  const s2 = sandbox.tagFinderState();
  assert.notEqual(s2, s1);
  assert.equal(s2.query, '');
  assert.ok(sandbox.readEpoch() > e1);

  // 2. Opening finder closes helper and examples, builds form, focuses input.
  tagsMenu.hidden = false;
  examplesMenu.hidden = false;
  promptEl.value = '1girl, cowlick sticking up, smiling';
  apiImpl = async () => ({
    available: true,
    results: [
      { text: 'ahoge', post_count: 12500, definition: 'A single lock of hair sticking up.' },
      { text: 'cowlick', post_count: null, definition: '' },
    ],
  });
  sandbox.openTagFinderFor({ start: 7, end: 26, query: 'cowlick sticking up' });
  await new Promise((r) => setImmediate(r));
  assert.equal(calls.hideTagSuggestions, 1);
  assert.deepEqual([...calls.showTagHelper], [false]);
  assert.deepEqual([...calls.showExamples], [false]);
  assert.equal(tagFinderMenu.hidden, false);
  const input = tagFinderMenu.querySelector('.tag-finder-input');
  assert.equal(input.type, 'text');
  assert.equal(input.value, 'cowlick sticking up');
  assert.equal(doc.activeElement, input);
  assert.equal(input.focusCalls.at(-1).preventScroll, true);
  assert.equal(calls.apiUrls.at(-1), '/api/tags/describe?q=cowlick%20sticking%20up');

  const status = tagFinderMenu.querySelector('.tag-finder-status');
  assert.equal(status.textContent, '2 tags whose Danbooru wiki mentions “cowlick sticking up”. Select one to insert it at the caret.');
  const list = tagFinderMenu.querySelector('.tag-finder-results');
  assert.equal(list.hidden, false);
  assert.equal(list.children.length, 2);
  const btns = tagFinderMenu.querySelectorAll('[data-tag]');
  assert.equal(btns[0].dataset.tag, 'ahoge');
  assert.equal(btns[0].querySelector('.tag-count').textContent, '12.5k');
  assert.equal(btns[1].querySelector('.tag-count').textContent, '');
  assert.equal(
    list.children[1].querySelector('.tag-finder-definition').textContent,
    'Its wiki page opens with no sentence to show.',
  );

  // 3. First pick replaces the whole comma item and focuses button; second pick toggles at caret.
  btns[0].onclick();
  assert.equal(calls.applyTagSuggestion.length, 1);
  assert.equal(calls.applyTagSuggestion[0].suggestion.text, 'ahoge');
  assert.deepEqual(
    { ...calls.applyTagSuggestion[0].range },
    { start: 7, end: 26, text: 'cowlick sticking up' },
  );
  assert.equal(doc.activeElement, btns[0]);
  assert.equal(btns[0].focusCalls.at(-1).preventScroll, true);
  btns[1].onclick();
  assert.equal(calls.togglePromptTag.length, 1);
  assert.equal(calls.togglePromptTag[0].text, 'cowlick');

  // 4. pickFoundTag does NOT replace when prompt edited or range is not a whole comma item.
  promptEl.value = '1girl, cowlick sticking up, smiling';
  sandbox.readState().typed = { start: 7, end: 26, text: 'cowlick sticking up' };
  promptEl.value = '1girl, cowlick sticking ups, smiling';
  sandbox.pickFoundTag('ahoge', btns[0]);
  assert.equal(calls.applyTagSuggestion.length, 1, 'must not replace after prompt edited');
  assert.equal(calls.togglePromptTag.length, 2);

  promptEl.value = 'my cowlick sticking up';
  sandbox.readState().typed = { start: 3, end: 22, text: 'cowlick sticking up' };
  sandbox.pickFoundTag('ahoge', btns[0]);
  assert.equal(calls.applyTagSuggestion.length, 1, 'must not replace partial comma item');
  assert.equal(calls.togglePromptTag.length, 3);

  // 5. syncTagFinderSelection matches case-insensitively and ignores hidden menu.
  promptEl.value = '1girl, AHOGE, blue eyes';
  sandbox.syncTagFinderSelection();
  assert.equal(btns[0].classList.contains('active'), true);
  assert.equal(btns[0].getAttribute('aria-pressed'), 'true');
  assert.equal(btns[1].classList.contains('active'), false);
  assert.equal(btns[1].getAttribute('aria-pressed'), 'false');

  // 6. Empty/whitespace query clears results and does not hit api.
  const urlsBefore = calls.apiUrls.length;
  await sandbox.findTags('   ');
  assert.equal(calls.apiUrls.length, urlsBefore);
  assert.equal(list.hidden, true);
  assert.equal(status.textContent, 'Type what the tag should show, such as cowlick.');

  // 7. Whitespace collapsed, singular wording, no results, unavailable with/without detail.
  apiImpl = async () => ({
    available: true,
    results: [{ text: 'ahoge', post_count: 42, definition: 'Hair tuft.' }],
  });
  await sandbox.findTags('  hair   tuft  ');
  assert.equal(calls.apiUrls.at(-1), '/api/tags/describe?q=hair%20tuft');
  assert.equal(status.textContent, 'One tag whose Danbooru wiki mentions “hair tuft”. Select one to insert it at the caret.');

  apiImpl = async () => ({ available: true, results: [] });
  await sandbox.findTags('nonexistent');
  assert.equal(status.textContent, 'No general tag\'s Danbooru wiki mentions “nonexistent”. Try fewer or other words.');

  apiImpl = async () => ({ available: false, results: [], detail: 'HTTP 503' });
  await sandbox.findTags('ahoge');
  assert.equal(status.textContent, 'Danbooru unreachable, so nothing was found: HTTP 503');

  apiImpl = async () => { throw new Error('network down'); };
  await sandbox.findTags('ahoge');
  assert.equal(status.textContent, 'Danbooru unreachable, so nothing was found: network down');

  apiImpl = async () => ({ available: false, results: [], detail: '' });
  await sandbox.findTags('ahoge');
  assert.equal(status.textContent, 'Danbooru unreachable, so nothing was found.');

  // 8. Gallery maintenance refusal uses server wording, not Danbooru unreachable.
  apiImpl = async () => {
    const err = new Error('busy');
    err.code = 'gallery_maintenance';
    throw err;
  };
  await sandbox.findTags('ahoge');
  assert.equal(
    status.textContent,
    'A gallery bundle import, export, backup or clear is running; search again when it ends.',
  );

  // 9. Stale-request guard: newer query wins, and tagHelper switch drops pending response.
  const d1 = deferred();
  const d2 = deferred();
  let reqN = 0;
  apiImpl = () => (++reqN === 1 ? d1.promise : d2.promise);
  const p1 = sandbox.findTags('first');
  const p2 = sandbox.findTags('second');
  d2.resolve({ available: true, results: [{ text: 'second_tag', post_count: 10, definition: 'Two.' }] });
  await p2;
  d1.resolve({ available: true, results: [{ text: 'first_tag', post_count: 10, definition: 'One.' }] });
  await p1;
  assert.deepEqual(
    tagFinderMenu.querySelectorAll('[data-tag]').map((b) => b.dataset.tag),
    ['second_tag'],
  );

  const d3 = deferred();
  apiImpl = () => d3.promise;
  const p3 = sandbox.findTags('before-switch');
  sandbox.tagHelper = { name: 'switched' };
  d3.resolve({ available: true, results: [{ text: 'stale_after_switch', post_count: 1, definition: 'Old.' }] });
  await p3;
  assert.deepEqual([...sandbox.readState().results], []);

  // Maintenance error from stale epoch is also ignored.
  const d4 = deferred();
  const d5 = deferred();
  let reqM = 0;
  apiImpl = () => (++reqM === 1 ? d4.promise : d5.promise);
  const pm1 = sandbox.findTags('stale-maint');
  const pm2 = sandbox.findTags('fresh-ok');
  d5.resolve({ available: true, results: [{ text: 'fresh_tag', post_count: 5, definition: 'Fresh.' }] });
  await pm2;
  const maintErr = new Error('busy');
  maintErr.code = 'gallery_maintenance';
  d4.reject(maintErr);
  await pm1;
  assert.deepEqual(
    tagFinderMenu.querySelectorAll('[data-tag]').map((b) => b.dataset.tag),
    ['fresh_tag'],
  );

  // 10. Closing with focus inside returns focus to prompt; syncTagFinder closes when disabled.
  sandbox.showTagFinder(true);
  const form = tagFinderMenu.children.find((c) => c.tagName === 'FORM');
  let prevented = false;
  apiImpl = async () => ({ available: true, results: [] });
  form.querySelector('.tag-finder-input').value = 'submitted';
  form.onsubmit({ preventDefault: () => { prevented = true; } });
  await new Promise((r) => setImmediate(r));
  assert.equal(prevented, true);
  assert.equal(calls.apiUrls.at(-1), '/api/tags/describe?q=submitted');

  promptEl.focusCalls.length = 0;
  doc.activeElement = form.querySelector('.tag-finder-input');
  sandbox.tagVocabularyEnabled = false;
  sandbox.syncTagFinder();
  assert.equal(tagFinderMenu.hidden, true);
  assert.equal(doc.activeElement, promptEl);
  assert.equal(promptEl.focusCalls.at(-1).preventScroll, true);

  console.log('passed');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""


def test_tag_finder_filtering_and_requests(tmp_path: Path):
    done = _run_node(tmp_path, "tag_finder.cjs", TAG_FINDER_SCRIPT)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.strip() == "passed"


TAG_LISTS_HARNESS = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = process.argv[2];
const read = (name) => fs.readFileSync(path.join(root, 'web', 'scripts', name), 'utf8');

function makeEl(tag, id = '') {
  const el = {
    tagName: tag.toUpperCase(),
    id,
    className: '',
    value: '',
    textContent: '',
    title: '',
    hidden: false,
    disabled: false,
    isConnected: true,
    selectionStart: 0,
    selectionEnd: 0,
    attrs: {},
    children: [],
    parentElement: null,
    scrolled: 0,
    dispatched: [],
    classList: {
      set: new Set(),
      add(n) { this.set.add(n); },
      remove(n) { this.set.delete(n); },
      toggle(n, force) {
        if (force === undefined) {
          if (this.set.has(n)) { this.set.delete(n); return false; }
          this.set.add(n); return true;
        }
        if (force) this.set.add(n); else this.set.delete(n);
        return !!force;
      },
      contains(n) { return this.set.has(n); },
    },
    append(...nodes) { for (const n of nodes) { n.parentElement = this; this.children.push(n); } },
    appendChild(n) { n.parentElement = this; this.children.push(n); return n; },
    replaceChildren(...nodes) { this.children = []; this.append(...nodes); },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return this.attrs[k]; },
    removeAttribute(k) { delete this.attrs[k]; },
    getBoundingClientRect() { return { left: this._left ?? 0, top: 0, width: 200, height: 30 }; },
    scrollIntoView(opts) { this.scrolled += 1; this.lastScroll = opts; },
    focus() { doc.activeElement = this; },
    setSelectionRange(start, end) { this.selectionStart = start; this.selectionEnd = end; },
    setRangeText(replacement, start, end) {
      this.value = this.value.slice(0, start) + replacement + this.value.slice(end);
      this.selectionStart = this.selectionEnd = start + replacement.length;
    },
    dispatchEvent(evt) { this.dispatched.push(evt.type); },
  };
  return el;
}

const execCalls = [];
let execCommandResult = true;
const doc = {
  activeElement: null,
  createElement: (tag) => makeEl(tag),
  execCommand(cmd, showUI, value) {
    execCalls.push({ cmd, showUI, value });
    if (!execCommandResult) return false;
    const el = doc.activeElement;
    el.setRangeText(value, el.selectionStart, el.selectionEnd);
    return true;
  },
};

const negWrap = makeEl('div', 'neg-wrap');
const negative = makeEl('textarea', 'negative');
const negativeTagSuggestions = makeEl('ul', 'negative-tag-suggestions');
negativeTagSuggestions.hidden = true;
negWrap.append(negative, negativeTagSuggestions);

const gridWrap = makeEl('div', 'grid-wrap');
const gridPrompt = makeEl('textarea', 'grid-prompt');
const gridTagSuggestions = makeEl('ul', 'grid-tag-suggestions');
gridTagSuggestions.hidden = true;
gridWrap.append(gridPrompt, gridTagSuggestions);

const editorWrap = makeEl('div', 'editor-wrap');
const editorInput = makeEl('input', 'editor-input');
const editorMenu = makeEl('ul', 'editor-menu');
editorMenu.hidden = true;
editorWrap.append(editorInput, editorMenu);

let timerSeq = 1;
const timers = new Map();
const apiCalls = [];
let apiImpl = async () => ({ suggestions: [] });
const committed = [];

const sandbox = vm.createContext({
  console,
  document: doc,
  window: { innerWidth: 1000 },
  Event: class Event { constructor(type, opts) { this.type = type; this.opts = opts; } },
  encodeURIComponent,
  setTimeout: (fn, ms) => {
    const id = timerSeq++;
    timers.set(id, { fn, ms });
    return id;
  },
  clearTimeout: (id) => { timers.delete(id); },
  tagEditorSuggestionTimer: null,
  tagEditorSuggestionEpoch: 0,
  loadedModel: 'model-a',
  tagVocabularyEnabled: true,
  replacingBox: false,
  NONE_VALUES: new Set(['none', 'null', 'off', '-', '_']),
  els: {
    negative,
    negativeTagSuggestions,
    gridPrompt,
    gridTagSuggestions,
  },
  tagKind: (cat) => (cat === 'model' ? 'guide' : cat),
  humanCount: (v) => (v >= 1000 ? `${(v / 1000).toFixed(1)}k` : String(v)),
  offlineTagIndexLabel: (date) => `Danbooru snapshot dated ${date}`,
  preselects: (query, s) => {
    const typed = query.trim().toLowerCase().replace(/\s+/g, ' ');
    return typed.length >= 3 && s.text.toLowerCase().startsWith(typed);
  },
  commitTagEdit: (text) => committed.push(text),
  currentTagRange: (el) => {
    const text = el.value;
    const caret = el.selectionStart ?? text.length;
    let start = text.lastIndexOf(',', Math.max(0, caret - 1)) + 1;
    let end = text.indexOf(',', caret);
    if (end < 0) end = text.length;
    while (start < end && /\s/.test(text[start])) start += 1;
    while (end > start && /\s/.test(text[end - 1])) end -= 1;
    return { start, end, query: text.slice(start, end).trim() };
  },
  api: (url) => { apiCalls.push(url); return apiImpl(url); },
});

new vm.Script(read('page-helpers.js'), { filename: 'page-helpers.js' }).runInContext(sandbox);
new vm.Script(read('tag-lists.js'), { filename: 'tag-lists.js' }).runInContext(sandbox);

async function runPendingTimers() {
  const entries = [...timers.entries()];
  for (const [id, entry] of entries) {
    if (!timers.has(id)) continue;
    timers.delete(id);
    await entry.fn();
  }
}

function keyEvt(key, extra = {}) {
  let prevented = false;
  return {
    key,
    repeat: false,
    shiftKey: false,
    ctrlKey: false,
    metaKey: false,
    altKey: false,
    defaultPrevented: false,
    isComposing: false,
    keyCode: 0,
    preventDefault() { prevented = true; },
    get prevented() { return prevented; },
    ...extra,
  };
}
"""

TAG_LISTS_SCRIPT = TAG_LISTS_HARNESS + r"""
(async () => {
  const sample = [
    { text: 'low quality', category: 'general', post_count: 50000 },
    { text: 'worst quality', category: 'model', post_count: null },
    { text: 'bad anatomy', category: 'general', post_count: 900 },
  ];

  // 1. renderEditorSuggestions: DOM structure, tooltips, edge alignment, preselect rule.
  editorWrap._left = 800; // 800 + 280 > 1000 - 12 -> .end
  let placed = false;
  sandbox.renderEditorSuggestions(editorInput, editorMenu, sample, {
    query: 'low',
    snapshotDate: '2026-01-01',
    place: () => { placed = true; },
  });
  assert.equal(editorMenu.hidden, false);
  assert.equal(editorInput.getAttribute('aria-expanded'), 'true');
  assert.equal(editorMenu.classList.contains('end'), true);
  assert.equal(placed, true);
  assert.equal(editorMenu._query, 'low');
  assert.equal(editorMenu._index, 0, '3+ char prefix must preselect index 0');
  assert.equal(editorInput.getAttribute('aria-activedescendant'), 'editor-menu-0');
  assert.equal(editorMenu.children[0].children[0].textContent, 'general');
  assert.equal(editorMenu.children[0].children[1].textContent, 'low quality');
  assert.equal(editorMenu.children[0].children[2].textContent, '50.0k');
  assert.equal(editorMenu.children[0].title, 'Danbooru snapshot dated 2026-01-01');
  assert.equal(editorMenu.children[1].children[0].textContent, 'guide');
  assert.equal(editorMenu.children[1].children[2].textContent, '');
  assert.equal(editorMenu.children[1].title, "Checkpoint author's tag");

  // mousedown prevents blur; click invokes pick (default commitTagEdit).
  const md = keyEvt('mouse');
  editorMenu.children[2].onmousedown(md);
  assert.equal(md.prevented, true);
  editorMenu.children[2].onclick();
  assert.deepEqual([...committed], ['bad anatomy']);

  // Short query (<3 chars) does not preselect.
  editorWrap._left = 0;
  sandbox.renderEditorSuggestions(editorInput, editorMenu, sample, { query: 'lo' });
  assert.equal(editorMenu.classList.contains('end'), false);
  assert.equal(editorMenu._index, -1);
  assert.equal(editorInput.getAttribute('aria-activedescendant'), undefined);

  // 2. selectEditorSuggestion wraps forward/backward; deselect clears active state.
  sandbox.selectEditorSuggestion(editorMenu, 3);
  assert.equal(editorMenu._index, 0);
  sandbox.selectEditorSuggestion(editorMenu, -1);
  assert.equal(editorMenu._index, 2);
  assert.equal(editorMenu.children[2].getAttribute('aria-selected'), 'true');
  assert.equal(editorMenu.children[2].lastScroll.block, 'nearest');
  sandbox.deselectEditorSuggestions(editorMenu);
  assert.equal(editorMenu._index, -1);
  assert.equal(editorInput.getAttribute('aria-activedescendant'), undefined);
  assert.equal(editorMenu.children[2].classList.contains('active'), false);

  // Empty list select is a no-op.
  sandbox.renderEditorSuggestions(editorInput, editorMenu, [], { query: '' });
  assert.equal(editorMenu.hidden, true);
  assert.equal(editorInput.getAttribute('aria-expanded'), 'false');
  sandbox.selectEditorSuggestion(editorMenu, 0);
  assert.equal(editorMenu._index, -1);

  // 3. editorListKeydown navigation, picking, Escape, and guards.
  const picked = [];
  let hiddenCalls = 0;
  sandbox.renderEditorSuggestions(editorInput, editorMenu, sample, {
    query: 'q',
    pick: (s) => picked.push(s.text),
  });
  const hide = () => { hiddenCalls += 1; editorMenu.hidden = true; };

  // Enter/Tab with nothing selected do nothing.
  const enterNone = keyEvt('Enter');
  sandbox.editorListKeydown(enterNone, editorMenu, hide);
  assert.equal(enterNone.prevented, false);
  assert.equal(picked.length, 0);

  // ArrowDown walks 0 -> 1 -> 2 -> 0; ArrowUp from 1 -> 0 -> 2.
  const down = keyEvt('ArrowDown');
  sandbox.editorListKeydown(down, editorMenu, hide);
  assert.equal(down.prevented, true);
  assert.equal(editorMenu._index, 0);
  sandbox.editorListKeydown(keyEvt('ArrowDown'), editorMenu, hide);
  assert.equal(editorMenu._index, 1);
  sandbox.editorListKeydown(keyEvt('ArrowUp'), editorMenu, hide);
  assert.equal(editorMenu._index, 0);
  sandbox.editorListKeydown(keyEvt('ArrowUp'), editorMenu, hide);
  assert.equal(editorMenu._index, 2);
  sandbox.editorListKeydown(keyEvt('ArrowDown'), editorMenu, hide);
  assert.equal(editorMenu._index, 0);

  // Repeat Enter is prevented but does NOT pick.
  const repeatEnter = keyEvt('Enter', { repeat: true });
  sandbox.editorListKeydown(repeatEnter, editorMenu, hide);
  assert.equal(repeatEnter.prevented, true);
  assert.equal(picked.length, 0);

  // Tab picks selected item.
  const tab = keyEvt('Tab');
  sandbox.editorListKeydown(tab, editorMenu, hide);
  assert.equal(tab.prevented, true);
  assert.deepEqual(picked, ['low quality']);

  // Guards ignore Shift, Ctrl, Meta, Alt, defaultPrevented, isComposing, keyCode 229.
  for (const extra of [
    { shiftKey: true }, { ctrlKey: true }, { metaKey: true },
    { altKey: true }, { defaultPrevented: true }, { isComposing: true }, { keyCode: 229 },
  ]) {
    const e = keyEvt('Escape', extra);
    sandbox.editorListKeydown(e, editorMenu, hide);
    assert.equal(e.prevented, false);
  }

  // Plain Escape prevents default and hides.
  const esc = keyEvt('Escape');
  sandbox.editorListKeydown(esc, editorMenu, hide);
  assert.equal(esc.prevented, true);
  assert.equal(hiddenCalls, 1);
  assert.equal(editorMenu.hidden, true);

  // Hidden menu ignores keys.
  const hiddenDown = keyEvt('ArrowDown');
  sandbox.editorListKeydown(hiddenDown, editorMenu, hide);
  assert.equal(hiddenDown.prevented, false);

  // 4. scheduleEditorSuggestions: debounce, keep, field param, stale guards, error handling.
  editorInput.value = 'blu';
  apiImpl = async () => ({ suggestions: sample, snapshot_date: '2026-02-01' });
  sandbox.scheduleEditorSuggestions(editorInput, editorMenu, { field: 'negative' });
  assert.equal(editorMenu.hidden, true, 'without keep, list clears immediately');
  assert.equal([...timers.values()][0].ms, 160);
  await runPendingTimers();
  assert.equal(apiCalls.at(-1), '/api/tags/suggest?q=blu&field=negative');
  assert.equal(editorMenu.hidden, false);

  // With keep=true, existing list stays visible but deselected while waiting.
  editorInput.value = 'blue';
  sandbox.scheduleEditorSuggestions(editorInput, editorMenu, { keep: true });
  assert.equal(editorMenu.hidden, false);
  assert.equal(editorMenu._index, -1);
  timers.clear();

  // Empty query cancels pending timer and clears list without fetching.
  const callsBeforeEmpty = apiCalls.length;
  editorInput.value = '   ';
  sandbox.scheduleEditorSuggestions(editorInput, editorMenu, { keep: true });
  assert.equal(timers.size, 0);
  assert.equal(editorMenu.hidden, true);
  assert.equal(apiCalls.length, callsBeforeEmpty);

  // Stale guard: changed input.value drops response.
  editorInput.value = 'red';
  let resolveSlow;
  apiImpl = () => new Promise((r) => { resolveSlow = r; });
  sandbox.scheduleEditorSuggestions(editorInput, editorMenu, {});
  const pending1 = runPendingTimers();
  editorInput.value = 'green';
  resolveSlow({ suggestions: sample });
  await pending1;
  assert.equal(editorMenu.hidden, true);

  // Stale guard: changed loadedModel drops response.
  editorInput.value = 'red';
  apiImpl = () => new Promise((r) => { resolveSlow = r; });
  sandbox.scheduleEditorSuggestions(editorInput, editorMenu, {});
  const pending2 = runPendingTimers();
  sandbox.loadedModel = 'model-b';
  resolveSlow({ suggestions: sample });
  await pending2;
  assert.equal(editorMenu.hidden, true);

  // Stale guard: disconnected input drops response.
  editorInput.isConnected = false;
  apiImpl = () => new Promise((r) => { resolveSlow = r; });
  sandbox.scheduleEditorSuggestions(editorInput, editorMenu, {});
  const pending3 = runPendingTimers();
  resolveSlow({ suggestions: sample });
  await pending3;
  assert.equal(editorMenu.hidden, true);
  editorInput.isConnected = true;

  // Stale guard: options.current() === false drops response.
  let stillCurrent = true;
  apiImpl = () => new Promise((r) => { resolveSlow = r; });
  sandbox.scheduleEditorSuggestions(editorInput, editorMenu, { current: () => stillCurrent });
  const pending4 = runPendingTimers();
  stillCurrent = false;
  resolveSlow({ suggestions: sample });
  await pending4;
  assert.equal(editorMenu.hidden, true);

  // API rejection clears list for matching epoch.
  editorMenu.hidden = false;
  apiImpl = async () => { throw new Error('boom'); };
  sandbox.scheduleEditorSuggestions(editorInput, editorMenu, { keep: true });
  await runPendingTimers();
  assert.equal(editorMenu.hidden, true);

  // 5. gridValueRange parsing edge cases.
  const rangeAt = (text, caret) => {
    gridPrompt.value = text;
    gridPrompt.selectionStart = caret;
    return sandbox.gridValueRange(gridPrompt);
  };
  assert.equal(rangeAt('hair = red', 3), null, 'caret before =');
  assert.equal(rangeAt('hair = red', 5), null, 'caret on =');
  assert.equal(rangeAt('not a var', 5), null, 'no =');
  assert.equal(rangeAt('1bad = red', 8), null, 'invalid var name');
  const r1 = rangeAt('hair =  blue eyes | red , long hair \npose = sitting', 12);
  assert.deepEqual({ ...r1 }, { start: 8, end: 17, query: 'blue eyes' });
  const r2 = rangeAt('hair = blue eyes | red , long hair \npose = sitting', 29);
  assert.deepEqual({ ...r2 }, { start: 25, end: 34, query: 'long hair' });
  const r3 = rangeAt('hair = blue\n_pose =  sitting ', 24);
  assert.deepEqual({ ...r3 }, { start: 21, end: 28, query: 'sitting' });

  // 6. hideNegativeSuggestions / hideGridSuggestions do NOT clobber shared epoch when already hidden.
  const epochBefore = sandbox.tagEditorSuggestionEpoch;
  negativeTagSuggestions.hidden = true;
  gridTagSuggestions.hidden = true;
  sandbox.hideNegativeSuggestions();
  sandbox.hideGridSuggestions();
  assert.equal(sandbox.tagEditorSuggestionEpoch, epochBefore);

  // 7. suggestNegativeTags guards, caret dedup, and applyNegativeSuggestion fallback.
  negative.value = 'blurry, low';
  negative.selectionStart = negative.selectionEnd = negative.value.length;
  doc.activeElement = negative;
  negative.disabled = true;
  sandbox.suggestNegativeTags({ type: 'input' });
  assert.equal(timers.size, 0);
  negative.disabled = false;
  sandbox.replacingBox = true;
  sandbox.suggestNegativeTags({ type: 'input' });
  assert.equal(timers.size, 0);
  sandbox.replacingBox = false;
  apiImpl = async () => ({ suggestions: sample });
  sandbox.suggestNegativeTags({ type: 'input' });
  await runPendingTimers();
  assert.equal(apiCalls.at(-1), '/api/tags/suggest?q=low&field=negative');
  assert.equal(negativeTagSuggestions.hidden, false);

  // Caret key staying on same item does not reschedule.
  const urlsBeforeCaret = apiCalls.length;
  sandbox.negativeCaret({ key: 'ArrowLeft' });
  assert.equal(timers.size, 0);
  assert.equal(apiCalls.length, urlsBeforeCaret);
  // Non-caret key ignored.
  sandbox.negativeCaret({ key: 'a' });
  assert.equal(timers.size, 0);

  // applyNegativeSuggestion uses execCommand first, falls back to setRangeText + input event.
  execCommandResult = true;
  sandbox.applyNegativeSuggestion({ text: 'lowres' });
  assert.equal(negative.value, 'blurry, lowres');
  assert.equal(negativeTagSuggestions.hidden, true);
  assert.equal(execCalls.at(-1).cmd, 'insertText');

  execCommandResult = false;
  negative.value = 'blurry, wor';
  negative.selectionStart = negative.selectionEnd = negative.value.length;
  sandbox.applyNegativeSuggestion({ text: 'worst quality' });
  assert.equal(negative.value, 'blurry, worst quality');
  assert.deepEqual([...negative.dispatched], ['input']);

  // 8. suggestGridValues skips NONE_VALUES and applies replacement cleanly.
  doc.activeElement = gridPrompt;
  for (const noneWord of ['none', 'OFF', '-', '_', 'Null']) {
    gridPrompt.value = `outfit = ${noneWord}`;
    gridPrompt.selectionStart = gridPrompt.value.length;
    gridTagSuggestions.hidden = false;
    sandbox.suggestGridValues({ type: 'input' });
    assert.equal(timers.size, 0, `must skip NONE_VALUE ${noneWord}`);
    assert.equal(gridTagSuggestions.hidden, true);
  }
  gridPrompt.value = 'outfit = dres';
  gridPrompt.selectionStart = gridPrompt.value.length;
  apiImpl = async () => ({ suggestions: [{ text: 'dress', category: 'general', post_count: 100 }] });
  sandbox.suggestGridValues({ type: 'input' });
  await runPendingTimers();
  assert.equal(gridTagSuggestions.hidden, false);
  execCommandResult = true;
  sandbox.applyGridSuggestion({ text: 'dress' });
  assert.equal(gridPrompt.value, 'outfit = dress');
  assert.equal(gridTagSuggestions.hidden, true);

  // Non-caret key ignored; invalid caret line on applyGridSuggestion hides safely.
  sandbox.gridValuesCaret({ key: 'x' });
  assert.equal(timers.size, 0);
  gridPrompt.value = 'no equals';
  gridPrompt.selectionStart = 2;
  gridTagSuggestions.hidden = false;
  sandbox.applyGridSuggestion({ text: 'dress' });
  assert.equal(gridTagSuggestions.hidden, true);

  console.log('passed');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""


def test_tag_lists_suggestions_and_navigation(tmp_path: Path):
    done = _run_node(tmp_path, "tag_lists.cjs", TAG_LISTS_SCRIPT)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.strip() == "passed"


TAG_LISTS_ARROW_UP_BUG_SCRIPT = TAG_LISTS_HARNESS + r"""
const sample = [
  { text: 'alpha', category: 'general', post_count: 10 },
  { text: 'beta', category: 'general', post_count: 20 },
  { text: 'gamma', category: 'general', post_count: 30 },
];
sandbox.renderEditorSuggestions(editorInput, editorMenu, sample, { query: 'a' });
assert.equal(editorMenu._index, -1);
sandbox.editorListKeydown(keyEvt('ArrowUp'), editorMenu, () => {});
assert.equal(
  editorMenu._index,
  sample.length - 1,
  `ArrowUp from unselected (-1) should wrap to last item (${sample.length - 1}), got ${editorMenu._index}`,
);
console.log('passed');
"""


def test_tag_lists_arrow_up_from_unselected_wraps_to_last(tmp_path: Path):
    done = _run_node(tmp_path, "tag_lists_arrow_up.cjs", TAG_LISTS_ARROW_UP_BUG_SCRIPT)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.strip() == "passed"


DETAILER_SCRIPT = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = process.argv[2];
const read = (name) => fs.readFileSync(path.join(root, 'web', 'scripts', name), 'utf8');

function makeButton(id, connected = true) {
  return {
    id,
    isConnected: connected,
    dataset: {},
    focusCalls: [],
    focus(opts) { this.focusCalls.push(opts || {}); doc.activeElement = this; },
  };
}

const doc = { activeElement: null };
const detailerBounds = makeButton('detailer-bounds');
detailerBounds.value = '';
const detailerDraftBox = { hidden: true, style: {} };
const detailerStage = {
  rect: { left: 100, top: 50, width: 512, height: 256 },
  captured: [],
  getBoundingClientRect() { return this.rect; },
  setPointerCapture(id) { this.captured.push(id); },
};
const detailerDrawFace = makeButton('detailer-draw-face');
const detailerDialog = { open: true };
let regionButtons = [];
const detailerRegions = {
  querySelectorAll() { return regionButtons; },
};

const logs = {
  failed: [],
  sync: 0,
  rendered: 0,
  placed: [],
  api: [],
};

let apiImpl = async () => { throw new Error('unexpected api call'); };

const sandbox = vm.createContext({
  console,
  document: doc,
  OFFLINE_MESSAGE: 'Server is offline.',
  detailerNeedsReopen: false,
  detailerWorking: false,
  detailerSending: false,
  submitting: false,
  serverOffline: false,
  detailerStatus: { supported: true, reason: '' },
  detailerPreview: null,
  detailerSource: { id: 7, width: 1024, height: 512 },
  detailerEpoch: 1,
  detailerRevision: 0,
  modelRevision: 3,
  detailerSelected: new Set(),
  busy: false,
  elsewhereBusy: false,
  els: {
    detailerBounds,
    detailerDraftBox,
    detailerStage,
    detailerDrawFace,
    detailerDialog,
    detailerRegions,
  },
  detailerFailed: (msg) => logs.failed.push(msg),
  syncDetailerDialog: () => { logs.sync += 1; },
  placeDetailerBox: (el, box, size) => {
    logs.placed.push({ box: [...box], size: { ...size } });
    el.style.left = `${box[0] / size.width * 100}%`;
    el.style.top = `${box[1] / size.height * 100}%`;
  },
  renderDetailerRegions: () => { logs.rendered += 1; },
  imageGone: (err) => err?.code === 'image_gone',
  detailerReceiptGone: (err) => err?.code === 'detailer_receipt' || err?.code === 'detailer_stale',
  api: (url, opts) => {
    logs.api.push({ url, body: opts ? JSON.parse(opts.body) : null });
    return apiImpl(url, opts);
  },
});

new vm.Script(read('page-helpers.js'), { filename: 'page-helpers.js' }).runInContext(sandbox);
new vm.Script(
  read('detailer-drawing.js')
    + '\nthis.readEdit = () => detailerEdit;'
    + '\nthis.readDrag = () => detailerDrag;',
  { filename: 'detailer-drawing.js' },
).runInContext(sandbox);

function deferred() {
  let resolve, reject;
  const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

(async () => {
  // 1. detailerDrawHold priority and busy bypass when preview is open.
  assert.equal(sandbox.detailerDrawHold(), '');
  sandbox.detailerNeedsReopen = true;
  assert.equal(sandbox.detailerDrawHold(), 'The checkpoint changed. Reopen the dialog to draw a region.');
  sandbox.detailerNeedsReopen = false;
  sandbox.detailerWorking = true;
  assert.equal(sandbox.detailerDrawHold(), 'Wait for the current request to finish.');
  sandbox.detailerWorking = false;
  sandbox.serverOffline = true;
  assert.equal(sandbox.detailerDrawHold(), 'Server is offline.');
  sandbox.serverOffline = false;
  sandbox.detailerStatus = null;
  assert.equal(sandbox.detailerDrawHold(), 'Read the detector status first.');
  sandbox.detailerStatus = { supported: false, reason: 'No detector.' };
  assert.equal(sandbox.detailerDrawHold(), 'No detector.');
  sandbox.detailerStatus = { supported: true };
  sandbox.busy = true;
  assert.equal(sandbox.detailerDrawHold(), 'Wait for image jobs to finish before starting a region review.');
  sandbox.detailerPreview = { receipt: 'r1', width: 512, height: 256, regions: [] };
  assert.equal(sandbox.detailerDrawHold(), '', 'busy does not hold when preview already exists');
  sandbox.busy = false;
  sandbox.detailerPreview = null;

  // 2. detailerPixelBox validation and preview-vs-source dimensions.
  const checkBox = (val) => {
    detailerBounds.value = val;
    const res = sandbox.detailerPixelBox();
    return res ? [...res] : null;
  };
  assert.deepEqual(checkBox('0, 0, 1024, 512'), [0, 0, 1024, 512]);
  assert.deepEqual(checkBox('  10 , 20 , 100 , 200  '), [10, 20, 100, 200]);
  assert.equal(checkBox(''), null);
  assert.equal(checkBox('-1, 0, 10, 10'), null);
  assert.equal(checkBox('1.5, 0, 10, 10'), null);
  assert.equal(checkBox('10, 20, 30'), null);
  assert.equal(checkBox('10, 20, 10, 30'), null, 'left >= right');
  assert.equal(checkBox('10, 30, 20, 30'), null, 'top >= bottom');
  assert.equal(checkBox('10, 20, 1025, 30'), null, 'right > width');
  assert.equal(checkBox('10, 20, 30, 513'), null, 'bottom > height');
  sandbox.detailerPreview = { receipt: 'r1', width: 200, height: 100, regions: [] };
  assert.equal(checkBox('0, 0, 201, 100'), null, 'uses preview dimensions over source');
  assert.deepEqual(checkBox('0, 0, 200, 100'), [0, 0, 200, 100]);
  sandbox.detailerPreview = null;

  // 3. detailerStagePoint clamping (source 1024x512 inside 512x256 rect => 2x scale).
  const pt = (cx, cy) => [...sandbox.detailerStagePoint({ clientX: cx, clientY: cy })];
  assert.deepEqual(pt(100, 50), [0, 0]);
  assert.deepEqual(pt(356, 178), [512, 256]);
  assert.deepEqual(pt(0, -100), [0, 0], 'clamped to 0');
  assert.deepEqual(pt(9999, 9999), [1024, 512], 'clamped to width/height');

  // 4. startDetailerEdit, drawDetailerDraft, and drag math/guards.
  const trigger = makeButton('redraw-btn');
  sandbox.startDetailerEdit('face', { id: 'f1', kind: 'face', box: [10, 20, 50, 60] }, trigger, true);
  assert.equal(detailerBounds.value, '10, 20, 50, 60');
  assert.equal(detailerDraftBox.hidden, false);
  assert.equal(doc.activeElement, detailerBounds);
  assert.equal(detailerBounds.focusCalls.at(-1).preventScroll, true);

  // Starting a second edit refuses.
  sandbox.startDetailerEdit('hand', null, trigger, false);
  assert.equal(logs.failed.at(-1), 'Apply or cancel the current box first.');

  // Right-click drag ignored.
  let prevented = false;
  sandbox.startDetailerDrag({ button: 2, pointerId: 1, clientX: 100, clientY: 50, preventDefault: () => { prevented = true; } });
  assert.equal(prevented, false);
  assert.equal(sandbox.readDrag(), null);

  // Valid left-button drag in reverse direction (BR -> TL) floors min and ceils max.
  sandbox.startDetailerDrag({ button: 0, pointerId: 5, clientX: 250.25, clientY: 150.25, preventDefault: () => { prevented = true; } });
  assert.equal(prevented, true);
  assert.deepEqual([...detailerStage.captured], [5]);
  // Wrong pointer ignored.
  sandbox.moveDetailerDrag({ pointerId: 99, clientX: 100, clientY: 50 });
  assert.equal(detailerBounds.value, '10, 20, 50, 60');
  // Zero-height drag ignored.
  sandbox.moveDetailerDrag({ pointerId: 5, clientX: 150, clientY: 150.25 });
  assert.equal(detailerBounds.value, '10, 20, 50, 60');
  // Actual BR -> TL drag: start=(300.5, 200.5), cur=(100.25, 50.25) -> floor(100.25)=100, ceil(300.5)=301.
  // clientX 150.125 => (50.125/512)*1024 = 100.25; clientY 75.125 => (25.125/256)*512 = 50.25.
  sandbox.moveDetailerDrag({ pointerId: 5, clientX: 150.125, clientY: 75.125 });
  assert.equal(detailerBounds.value, '100, 50, 301, 201');
  assert.equal(detailerDraftBox.hidden, false);

  // cancelDetailerDrag restores previous bounds and clears drag.
  sandbox.cancelDetailerDrag({ pointerId: 99 });
  assert.ok(sandbox.readDrag() !== null);
  sandbox.cancelDetailerDrag({ pointerId: 5 });
  assert.equal(sandbox.readDrag(), null);
  assert.equal(detailerBounds.value, '10, 20, 50, 60');

  // finishDetailerDrag applies final move and clears drag.
  sandbox.startDetailerDrag({ button: 0, pointerId: 7, clientX: 110, clientY: 60, preventDefault: () => {} });
  sandbox.finishDetailerDrag({ pointerId: 7, clientX: 160, clientY: 110 });
  assert.equal(sandbox.readDrag(), null);
  assert.equal(detailerBounds.value, '20, 20, 120, 120');

  // 5. cancelDetailerEdit respects detailerWorking when returnFocus=true, restores focus when connected.
  sandbox.detailerWorking = true;
  sandbox.cancelDetailerEdit(true);
  assert.ok(sandbox.readEdit() !== null);
  assert.equal(logs.failed.at(-1), 'Wait for the region review to finish.');
  sandbox.detailerWorking = false;
  sandbox.cancelDetailerEdit(true);
  assert.equal(sandbox.readEdit(), null);
  assert.equal(detailerDraftBox.hidden, true);
  assert.equal(doc.activeElement, trigger);

  // Disconnected trigger does not steal focus.
  const goneTrigger = makeButton('gone', false);
  sandbox.startDetailerEdit('face', null, goneTrigger, false);
  sandbox.cancelDetailerEdit(true);
  assert.equal(goneTrigger.focusCalls.length, 0);

  // 6. saveDetailerBox validates bounds before calling api.
  sandbox.saveDetailerBox(); // no-op when not editing
  assert.equal(logs.api.length, 0);
  sandbox.startDetailerEdit('face', null, trigger, false);
  detailerBounds.value = 'bad';
  sandbox.saveDetailerBox();
  assert.equal(logs.api.length, 0);
  assert.equal(doc.activeElement, detailerBounds);
  assert.equal(logs.failed.at(-1), 'Drag a box on the image or enter four pixel bounds inside the image.');

  // 7. Full preview + review flow, selection preservation + newly added selection, focus return.
  const editBtn = makeButton('edit-r1');
  editBtn.dataset = { editRegion: 'f1', editAction: 'redraw' };
  regionButtons = [editBtn];
  sandbox.detailerSelected = new Set(['f1', 'deleted']);
  apiImpl = async (url) => {
    if (url === '/api/detailer/preview') {
      return { receipt: 'rcpt-1', width: 1024, height: 512, regions: [{ id: 'f1', kind: 'face', box: [1, 2, 30, 40] }] };
    }
    return {
      receipt: 'rcpt-2',
      width: 1024,
      height: 512,
      regions: [
        { id: 'f1', kind: 'face', box: [1, 2, 30, 40] },
        { id: 'f2', kind: 'face', box: [100, 100, 200, 200] },
      ],
    };
  };
  detailerBounds.value = '100, 100, 200, 200';
  sandbox.saveDetailerBox();
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  assert.equal(logs.api[0].url, '/api/detailer/preview');
  assert.deepEqual(logs.api[0].body, { source: 7, model_revision: 3 });
  assert.equal(logs.api[1].url, '/api/detailer/review');
  assert.deepEqual(logs.api[1].body, { receipt: 'rcpt-1', box: [100, 100, 200, 200], kind: 'face' });
  assert.deepEqual([...sandbox.detailerSelected].sort(), ['f1', 'f2']);
  assert.equal(sandbox.detailerRevision, 3);
  assert.equal(sandbox.readEdit(), null);
  assert.equal(sandbox.detailerWorking, false);
  assert.equal(doc.activeElement, trigger);

  // 8. pressDetailerRegionEdit: redraw (keyboard), reset blocked while editing, reset sends box:null.
  const resetBtn = makeButton('reset-f1');
  resetBtn.dataset = { editRegion: 'f1', editAction: 'reset' };
  const fakeTarget = (btn) => ({ closest: (sel) => (sel === 'button[data-edit-region]' ? btn : null) });
  sandbox.pressDetailerRegionEdit({ target: fakeTarget(editBtn), detail: 0 });
  assert.equal(sandbox.readEdit().region.id, 'f1');
  assert.equal(doc.activeElement, detailerBounds);
  const apiCountWhileEdit = logs.api.length;
  sandbox.pressDetailerRegionEdit({ target: fakeTarget(resetBtn), detail: 1 });
  assert.equal(logs.api.length, apiCountWhileEdit);
  assert.equal(logs.failed.at(-1), 'Apply or cancel the current box first.');
  sandbox.cancelDetailerEdit();

  // Reset reuses existing detailerPreview (skips /preview call).
  regionButtons = [editBtn];
  apiImpl = async () => ({
    receipt: 'rcpt-3',
    width: 1024,
    height: 512,
    regions: [{ id: 'f1', kind: 'face', box: [5, 5, 25, 25] }],
  });
  sandbox.pressDetailerRegionEdit({ target: fakeTarget(resetBtn), detail: 1 });
  await new Promise((r) => setImmediate(r));
  assert.equal(logs.api.at(-1).url, '/api/detailer/review');
  assert.deepEqual(logs.api.at(-1).body, { receipt: 'rcpt-2', region_id: 'f1', box: null });
  assert.equal(doc.activeElement, editBtn);

  // 9. Error handling: detailerReceiptGone clears preview, selection, edit.
  sandbox.startDetailerEdit('face', { id: 'f1', kind: 'face', box: [5, 5, 25, 25] }, trigger, false);
  apiImpl = async () => {
    const err = new Error('Receipt expired');
    err.code = 'detailer_receipt';
    throw err;
  };
  await sandbox.changeDetailerReview({ region_id: 'f1', box: [1, 1, 20, 20] }, trigger);
  assert.equal(sandbox.detailerPreview, null);
  assert.equal(sandbox.detailerSelected.size, 0);
  assert.equal(sandbox.readEdit(), null);
  assert.equal(logs.failed.at(-1), 'Receipt expired');

  // Generic error keeps preview and selection.
  sandbox.detailerPreview = { receipt: 'rcpt-4', width: 1024, height: 512, regions: [{ id: 'f1', kind: 'face', box: [1, 1, 20, 20] }] };
  sandbox.detailerSelected = new Set(['f1']);
  apiImpl = async () => { throw new Error('Server hiccup'); };
  await sandbox.changeDetailerReview({ region_id: 'f1', box: [2, 2, 20, 20] }, trigger);
  assert.ok(sandbox.detailerPreview !== null);
  assert.deepEqual([...sandbox.detailerSelected], ['f1']);
  assert.equal(logs.failed.at(-1), 'Server hiccup');

  // 10. Stale epoch guard after /preview skips /review and leaves new session's detailerWorking alone.
  sandbox.detailerPreview = null;
  const dPrev = deferred();
  const apiBeforeStale = logs.api.length;
  apiImpl = () => dPrev.promise;
  const staleCall = sandbox.changeDetailerReview({ kind: 'face', box: [1, 1, 10, 10] }, trigger);
  sandbox.detailerEpoch += 1;
  dPrev.resolve({ receipt: 'old', width: 1024, height: 512, regions: [] });
  await staleCall;
  assert.equal(logs.api.length, apiBeforeStale + 1, 'must not call /review for stale epoch');
  assert.equal(sandbox.detailerWorking, true, 'stale finally must not clear newer session working flag');
  sandbox.detailerWorking = false;

  // Closed dialog guard ignores error in stale call.
  const dErr = deferred();
  sandbox.detailerPreview = { receipt: 'rcpt-5', width: 1024, height: 512, regions: [] };
  const failedBefore = logs.failed.length;
  apiImpl = () => dErr.promise;
  const closedCall = sandbox.changeDetailerReview({ kind: 'face', box: [1, 1, 10, 10] }, trigger);
  detailerDialog.open = false;
  dErr.reject(new Error('should be ignored'));
  await closedCall;
  assert.equal(logs.failed.length, failedBefore + 1, 'only the initial empty clear should be logged');
  assert.equal(logs.failed.at(-1), '');

  console.log('passed');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""


def test_detailer_drawing_math_and_review(tmp_path: Path):
    done = _run_node(tmp_path, "detailer_drawing.cjs", DETAILER_SCRIPT)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.strip() == "passed"
