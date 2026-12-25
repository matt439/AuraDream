"""Direct Node vm tests for assistant conversation, draft tools and phone overlay.

Loads the real classic scripts directly from web/scripts/:
- assistant-conversation.js
- assistant-draft-tools.js
- assistant-phone.js
"""
from __future__ import annotations

from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]


def _run_node(tmp_path: Path, name: str, script: str) -> None:
    node = shutil.which("node")
    assert node is not None, "Node is required for the assistant JS checks"
    path = tmp_path / f"{name}.cjs"
    path.write_text(script, encoding="utf-8")
    done = subprocess.run(
        [node, str(path), str(ROOT)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
        check=False,
    )
    assert done.returncode == 0, f"stdout:\n{done.stdout}\nstderr:\n{done.stderr}"
    assert done.stdout.strip() == "passed"


CONVERSATION_SCRIPT = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = process.argv[2];
const source = fs.readFileSync(
  path.join(root, 'web', 'scripts', 'assistant-conversation.js'),
  'utf8',
).replace(/\r\n/g, '\n');

assert.match(source, /'use strict';/);

function makeClassList() {
  const set = new Set();
  return {
    add: (...names) => names.forEach((n) => set.add(n)),
    remove: (...names) => names.forEach((n) => set.delete(n)),
    contains: (name) => set.has(name),
    toggle: (name, force) => {
      const next = force === undefined ? !set.has(name) : Boolean(force);
      if (next) set.add(name);
      else set.delete(name);
      return next;
    },
  };
}

function makeEl(tag = 'DIV', id = '') {
  const el = {
    tagName: tag.toUpperCase(),
    id,
    className: '',
    classList: makeClassList(),
    dataset: {},
    attrs: {},
    children: [],
    listeners: {},
    parentNode: null,
    isConnected: true,
    hidden: false,
    open: false,
    checked: false,
    value: '',
    textContent: '',
    title: '',
    onclick: null,
    focusedWith: null,
    setAttribute(name, val) { this.attrs[name] = String(val); },
    getAttribute(name) { return Object.prototype.hasOwnProperty.call(this.attrs, name) ? this.attrs[name] : null; },
    removeAttribute(name) { delete this.attrs[name]; },
    append(...nodes) {
      for (const n of nodes) {
        if (n && typeof n === 'object') n.parentNode = this;
        this.children.push(n);
      }
    },
    addEventListener(type, fn) {
      (this.listeners[type] ||= []).push(fn);
    },
    dispatchEvent(event) {
      for (const fn of this.listeners[event.type] || []) fn(event);
    },
    querySelector(sel) {
      if (sel === 'h3') return this._h3 || null;
      if (sel === 'p') return this._p || null;
      if (sel === '.assistant-applied') return this._applied || null;
      if (sel === '.assistant-body') return this._body || null;
      return null;
    },
    querySelectorAll() { return this._articles || []; },
    closest(sel) { return sel === '.assistant-input' ? this._frame || null : null; },
    focus(opts) {
      document.activeElement = this;
      this.focusedWith = opts;
    },
    showModal() { this.open = true; },
    close() {
      this.open = false;
      this.dispatchEvent({ type: 'close' });
    },
  };
  return el;
}

const byId = new Map();
const getEl = (id) => {
  if (!byId.has(id)) byId.set(id, makeEl('DIV', id));
  return byId.get(id);
};

// Wire required DOM nodes.
const intro = getEl('assistant-intro');
intro._h3 = makeEl('H3');
intro._p = makeEl('P');

const inputFrame = makeEl('DIV', 'input-frame');
const instruction = makeEl('TEXTAREA', 'assistant-instruction');
instruction._frame = inputFrame;

const sidebar = makeEl('ASIDE', 'assistant-sidebar');
const sidebarBody = makeEl('DIV', 'assistant-body');
sidebar._body = sidebarBody;

const draftArt1 = makeEl('ARTICLE');
draftArt1.dataset.assistantPrompt = 'alpha prompt';
draftArt1._applied = makeEl('SPAN');
draftArt1._applied.hidden = true;
const draftArt2 = makeEl('ARTICLE');
draftArt2.dataset.assistantPrompt = 'beta prompt';
draftArt2._applied = makeEl('SPAN');
draftArt2._applied.hidden = true;
sidebar._articles = [draftArt1, draftArt2];

const statusEl = makeEl('P', 'assistant-status');
const promptEl = makeEl('TEXTAREA', 'prompt');
const negativeEl = makeEl('TEXTAREA', 'negative');
const modeEl = makeEl('SELECT', 'assistant-mode');

// Ensure all workflow IDs exist.
for (const id of [
  'assistant-context', 'assistant-continue', 'assistant-stale-continue',
  'assistant-requirements', 'assistant-pins-label', 'assistant-requirements-note',
  'assistant-focus', 'assistant-focus-text', 'assistant-focus-clear',
  'assistant-readiness', 'assistant-continuation-dialog', 'assistant-brief',
  'assistant-continuation-source', 'assistant-continuation-negative',
  'assistant-continuation-negative-text', 'assistant-continuation-focus-row',
  'assistant-continuation-focus-keep', 'assistant-continuation-option',
  'assistant-continuation-option-text', 'assistant-continuation-status',
  'assistant-continuation-apply', 'assistant-continuation-cancel',
  'assistant-expand', 'assistant-latest',
]) getEl(id);

const document = {
  activeElement: null,
  createElement: (tag) => makeEl(tag),
};

const saidLog = [];
const timers = [];
let nextTimerId = 1;
let scrolled = 0;
let syncCalls = 0;
let sidebarOpen = true;
let scrollFollow = false;
let currentModel = { id: 'default', label: 'Qwen3-4B Q8_0', ready: true, fetch: [], fetch_bytes: 0 };
let apiImpl = async () => ({ phase: 'writing' });
let loadedModel = 'm1';
let modelRevision = 1;

const sandbox = vm.createContext({
  console,
  document,
  $: (id) => byId.get(id) || null,
  els: {
    prompt: promptEl,
    negative: negativeEl,
    assistantMode: modeEl,
    assistantInstruction: instruction,
    assistantSidebar: sidebar,
    assistantStatus: statusEl,
  },
  ASSISTANT_HISTORY_LIMIT: 8,
  assistantTurns: [],
  assistantRun: null,
  assistantResultData: null,
  assistantSnapshot: null,
  assistantEpoch: 1,
  assistantMode: 'create',
  assistantModelsFailed: false,
  assistantSource: () => ({ prompt: promptEl.value, negative: negativeEl.value, model: loadedModel, revision: modelRevision }),
  assistantSourceChanged: () => {
    if (!sandbox.assistantSnapshot) return false;
    const now = sandbox.assistantSource();
    return Object.keys(now).some((k) => now[k] !== sandbox.assistantSnapshot[k]);
  },
  assistantHistoryReason: () => {
    const turns = sandbox.assistantContextTurns();
    if (turns.length > 8 || turns.some((t) => [...t.content].length > 6000)) return 'limit';
    return sandbox.assistantContextSize() > 12000 ? 'too long' : '';
  },
  assistantHeld: (btn, reason, title) => {
    btn.setAttribute('aria-disabled', String(Boolean(reason)));
    btn.title = reason || title;
  },
  assistantModelStatus: () => currentModel,
  assistantSay: (words, warn = false) => {
    saidLog.push({ words, warn });
    statusEl.textContent = words;
  },
  assistantSidebarOpen: () => sidebarOpen,
  assistantScrollPosition: () => ({ follow: scrollFollow }),
  scrollAssistantConversation: () => { scrolled += 1; },
  syncPromptAssistant: () => {
    syncCalls += 1;
    sandbox.syncAssistantWorkflow();
  },
  syncAssistantDraftTools: () => {},
  humanBytes: (n) => `${n} B`,
  isShown: (el) => el.isConnected && !el.hidden,
  polledRead: () => ({ polled: true }),
  api: (...args) => apiImpl(...args),
  setTimeout: (fn, ms) => {
    const id = nextTimerId++;
    timers.push({ id, fn, ms, cleared: false });
    return id;
  },
  clearTimeout: (id) => {
    const t = timers.find((item) => item.id === id);
    if (t) t.cleared = true;
  },
});

new vm.Script(source, { filename: 'assistant-conversation.js' }).runInContext(sandbox);

// 1. Pinned requirements parsing, code-point length limit, count limit, change detection.
getEl('assistant-requirements').value = '  red scarf  \n\n  blue sky \n';
assert.deepEqual([...sandbox.assistantRequirements()], ['red scarf', 'blue sky']);
assert.equal(sandbox.assistantRequirementsReason(), '');

getEl('assistant-requirements').value = Array.from({ length: 9 }, (_, i) => `pin ${i}`).join('\n');
assert.match(sandbox.assistantRequirementsReason(), /at most eight/i);

getEl('assistant-requirements').value = '🦊'.repeat(200);
assert.equal(sandbox.assistantRequirementsReason(), '', '200 code points (400 UTF-16 units) must pass');
getEl('assistant-requirements').value = '🦊'.repeat(201);
assert.match(sandbox.assistantRequirementsReason(), /200 characters/i);

getEl('assistant-requirements').value = 'keep lantern';
assert.equal(sandbox.assistantRequirementsChanged(), false);
sandbox.assistantResultData = { requestRequirements: ['keep lantern'] };
assert.equal(sandbox.assistantRequirementsChanged(), false);
getEl('assistant-requirements').value = 'keep lantern\nrainy night';
assert.equal(sandbox.assistantRequirementsChanged(), true);
sandbox.assistantResultData = null;

// 2. Context turns slice and code-point context size.
sandbox.assistantTurns = [
  { role: 'user', content: 'old turn ignored' },
  { role: 'assistant', content: 'old reply ignored' },
  { role: 'user', content: '🦊abc' },
];
new vm.Script('assistantContextStart = 2;').runInContext(sandbox);
assert.equal(sandbox.assistantContextTurns().length, 1);
promptEl.value = 'base';
negativeEl.value = 'blur';
instruction.value = 'add fog';
new vm.Script("assistantBrief = 'brief'; assistantFocus = { prompt: 'foc', title: 'Draft 1' };").runInContext(sandbox);
getEl('assistant-requirements').value = 'pin';
// 4 + 4 + 7 + 5 + 3 + 3 + 4 = 30 code points (emoji counted as 1)
assert.equal(sandbox.assistantContextSize(), 30);

// 3. Task words across create / improve / tags.
for (const [mode, expectedH3] of [
  ['create', 'What would you like to create?'],
  ['improve', 'What would you like to change?'],
  ['tags', 'Which detail needs a tag?'],
]) {
  sandbox.assistantMode = mode;
  sandbox.assistantTaskWords();
  assert.equal(intro._h3.textContent, expectedH3);
}

// 4. syncAssistantWorkflow meter, readiness, continue holds, aria-current.
new vm.Script('assistantBrief = ""; assistantContextStart = 0; assistantFocus = null;').runInContext(sandbox);
sandbox.assistantTurns = [];
sandbox.assistantSnapshot = { prompt: '', negative: '', model: 'm1', revision: 1 };
promptEl.value = '';
negativeEl.value = '';
instruction.value = '';
getEl('assistant-requirements').value = '';
sandbox.syncAssistantWorkflow();
assert.equal(getEl('assistant-context').textContent, 'Room for 5 replies');
assert.equal(getEl('assistant-context').classList.contains('warn'), false);
assert.equal(getEl('assistant-continue').hidden, true);
assert.equal(getEl('assistant-pins-label').textContent, 'Requirements');
assert.equal(getEl('assistant-readiness').textContent, 'Ready locally');

sandbox.assistantTurns = Array.from({ length: 6 }, (_, i) => ({ role: i % 2 ? 'assistant' : 'user', content: 'hi' }));
getEl('assistant-requirements').value = 'one\ntwo';
currentModel = { id: 'm', label: 'Alt', ready: false, fetch: ['a.gguf'], fetch_bytes: 512 };
promptEl.value = 'beta prompt';
sandbox.syncAssistantWorkflow();
assert.equal(getEl('assistant-context').textContent, 'Room for 2 replies');
assert.equal(getEl('assistant-continue').hidden, false);
assert.equal(getEl('assistant-pins-label').textContent, 'Requirements (2)');
assert.equal(getEl('assistant-readiness').textContent, 'Download 512 B');
assert.equal(draftArt1.getAttribute('aria-current'), null);
assert.equal(draftArt1._applied.hidden, true);
assert.equal(draftArt2.getAttribute('aria-current'), 'true');
assert.equal(draftArt2._applied.hidden, false);

// Nearly full & full states.
sandbox.assistantTurns = Array.from({ length: 8 }, (_, i) => ({ role: i % 2 ? 'assistant' : 'user', content: 'hi' }));
sandbox.syncAssistantWorkflow();
assert.equal(getEl('assistant-context').textContent, 'Chat nearly full');
assert.equal(getEl('assistant-context').classList.contains('warn'), true);

sandbox.assistantTurns = Array.from({ length: 9 }, (_, i) => ({ role: i % 2 ? 'assistant' : 'user', content: 'hi' }));
sandbox.syncAssistantWorkflow();
assert.match(getEl('assistant-context').textContent, /Chat full/);
assert.equal(getEl('assistant-context').classList.contains('warn'), true);

// Unavailable model details when failed.
currentModel = { id: 'm', label: 'Alt', ready: false, fetch: [], fetch_bytes: 0 };
sandbox.assistantModelsFailed = true;
sandbox.syncAssistantWorkflow();
assert.equal(getEl('assistant-readiness').textContent, 'Download details unavailable');
sandbox.assistantModelsFailed = false;

// Active run holds continue, stale-continue, and focus-clear.
sandbox.assistantRun = { ticket: 't1', epoch: 1, stopped: false };
sandbox.syncAssistantWorkflow();
assert.equal(getEl('assistant-continue').getAttribute('aria-disabled'), 'true');
assert.equal(getEl('assistant-stale-continue').getAttribute('aria-disabled'), 'true');
assert.equal(getEl('assistant-focus-clear').getAttribute('aria-disabled'), 'true');
sandbox.assistantRun = null;

// 5. focusAssistantDraft: blocked during run; marks stale if source changed; focuses instruction.
sandbox.assistantSnapshot = { prompt: 'old', negative: '', model: 'm1', revision: 1 };
promptEl.value = 'changed';
sandbox.assistantRun = { ticket: 't1', epoch: 1, stopped: false };
sandbox.focusAssistantDraft('opt', 'Option A');
assert.equal(vm.runInContext('assistantFocus', sandbox), null);
assert.equal(saidLog.at(-1).warn, true);
sandbox.assistantRun = null;

sandbox.focusAssistantDraft('opt', 'Option A');
assert.deepEqual(
  JSON.parse(JSON.stringify(vm.runInContext('assistantFocus', sandbox))),
  { prompt: 'opt', title: 'Option A' },
);
assert.equal(vm.runInContext('assistantDraftsStale', sandbox), true);
assert.equal(sandbox.assistantMode, 'improve');
assert.equal(modeEl.value, 'improve');
assert.equal(document.activeElement, instruction);
assert.deepEqual(JSON.parse(JSON.stringify(instruction.focusedWith)), { preventScroll: true });
assert.equal(saidLog.at(-1).warn, true);

// 6. Continuation open, stale source/checkpoint guard, brief limit, apply and close cleanup.
sandbox.initAssistantConversation();
const openerBtn = getEl('assistant-continue');
openerBtn.hidden = false;
document.activeElement = openerBtn;
sandbox.assistantTurns = [
  { role: 'user', content: 'first prompt' },
  { role: 'assistant', content: 'first reply' },
  { role: 'user', content: 'make it moodier' },
];
sandbox.assistantSnapshot = { prompt: 'old', negative: 'ugly', model: 'm1', revision: 1 };
promptEl.value = 'current editor';
negativeEl.value = '';
sandbox.assistantResultData = { drafts: [] };
new vm.Script("assistantBrief = 'Existing brief';").runInContext(sandbox);

sandbox.openAssistantContinuation();
const contDialog = getEl('assistant-continuation-dialog');
assert.equal(contDialog.open, true);
assert.equal(getEl('assistant-brief').value, 'Existing brief\nLatest direction: make it moodier');
assert.equal(getEl('assistant-continuation-source').textContent, 'current editor');
assert.equal(getEl('assistant-continuation-negative').open, true);
assert.equal(getEl('assistant-continuation-negative-text').textContent, 'The negative prompt was cleared.');
assert.equal(getEl('assistant-continuation-focus-row').hidden, false);
assert.equal(getEl('assistant-continuation-focus-keep').checked, true);

// Guard: brief > 2000 code points refused.
getEl('assistant-brief').value = 'x'.repeat(2001);
sandbox.applyAssistantContinuation();
assert.equal(contDialog.open, true);
assert.match(getEl('assistant-continuation-status').textContent, /2000 characters/);

// Guard: editor changed while dialog open.
getEl('assistant-brief').value = 'Updated brief';
promptEl.value = 'tampered while open';
sandbox.applyAssistantContinuation();
assert.equal(contDialog.open, true);
assert.match(getEl('assistant-continuation-status').textContent, /editor or checkpoint changed/);

// Restore source, uncheck keep-focus, apply cleanly.
promptEl.value = 'current editor';
getEl('assistant-continuation-focus-keep').checked = false;
sandbox.applyAssistantContinuation();
assert.equal(contDialog.open, false);
assert.equal(vm.runInContext('assistantBrief', sandbox), 'Updated brief');
assert.equal(vm.runInContext('assistantContextStart', sandbox), 3);
assert.equal(vm.runInContext('assistantFocus', sandbox), null);
assert.equal(vm.runInContext('assistantDraftsStale', sandbox), true);
assert.equal(vm.runInContext('assistantContinuationSource', sandbox), null);
assert.equal(vm.runInContext('assistantContinuationFocus', sandbox), null);
assert.equal(document.activeElement, openerBtn, 'close must restore origin focus');
assert.equal(sandbox.assistantSourceChanged(), false, 'snapshot updated to current source');

// Long suggested brief (> 2000) falls back to existing assistantBrief.
sandbox.assistantTurns = [{ role: 'user', content: 'z'.repeat(2000) }];
new vm.Script("assistantBrief = 'short';").runInContext(sandbox);
sandbox.openAssistantContinuation();
assert.equal(getEl('assistant-brief').value, 'short');
getEl('assistant-continuation-cancel').onclick();
assert.equal(contDialog.open, false);

// 7. renderAssistantRequirements (XSS-safe literal textContent).
const reqArt = makeEl('ARTICLE');
sandbox.renderAssistantRequirements(reqArt, []);
assert.equal(reqArt.children.length, 0);
sandbox.renderAssistantRequirements(reqArt, [
  { text: '<img src=x onerror=alert(1)>', matched: true },
  { text: 'sunset sky', matched: false },
]);
assert.equal(reqArt.children.length, 1);
const details = reqArt.children[0];
assert.equal(details.children[0].textContent, 'Review 1 pinned requirement');
assert.equal(details.children[0].className, 'warn');
assert.equal(details.children[1].textContent, 'Exact phrase present: <img src=x onerror=alert(1)>');
assert.equal(details.children[2].textContent, 'Review requirement: sunset sky');

// 8. assistantProgressWords across phases.
assert.equal(sandbox.assistantProgressWords({ phase: 'preparing' }), 'Preparing the local model\u2026');
assert.equal(sandbox.assistantProgressWords({ phase: 'waiting' }), 'Waiting for the GPU to be idle\u2026');
assert.equal(sandbox.assistantProgressWords({ phase: 'starting' }), 'Starting the local model\u2026');
assert.equal(sandbox.assistantProgressWords({ phase: 'writing' }), 'Writing an answer\u2026');
assert.equal(sandbox.assistantProgressWords({ phase: 'verifying' }), 'Verifying proposed tag names\u2026');
assert.equal(
  sandbox.assistantProgressWords({ phase: 'downloading', downloaded_bytes: 100, total_bytes: 400 }),
  'Downloading the local model\u2026 100 B of 400 B',
);
assert.equal(
  sandbox.assistantProgressWords({ phase: 'downloading', downloaded_bytes: 100, total_bytes: 0 }),
  'Downloading the local model\u2026 100 B',
);
assert.equal(sandbox.assistantProgressWords({ phase: 'unknown' }), undefined);

// 9. Controls: expand, focus-clear, unread jump, scroll clear, reset.
getEl('assistant-expand').onclick();
assert.equal(inputFrame.classList.contains('expanded'), true);
assert.equal(getEl('assistant-expand').textContent, 'Collapse');
assert.equal(getEl('assistant-expand').getAttribute('aria-expanded'), 'true');
getEl('assistant-expand').onclick();
assert.equal(inputFrame.classList.contains('expanded'), false);
assert.equal(getEl('assistant-expand').textContent, 'Expand');

sandbox.setAssistantUnread(true);
assert.equal(getEl('assistant-latest').hidden, false);
document.activeElement = getEl('assistant-latest');
sandbox.setAssistantUnread(false);
assert.equal(getEl('assistant-latest').hidden, true);
assert.equal(document.activeElement, statusEl);

sandbox.setAssistantUnread(true);
scrollFollow = false;
sidebarBody.dispatchEvent({ type: 'scroll' });
assert.equal(getEl('assistant-latest').hidden, false);
scrollFollow = true;
sidebarBody.dispatchEvent({ type: 'scroll' });
assert.equal(getEl('assistant-latest').hidden, true);

sandbox.setAssistantUnread(true);
getEl('assistant-latest').onclick();
assert.equal(scrolled, 1);
assert.equal(getEl('assistant-latest').hidden, true);

// Requirements input triggers syncPromptAssistant.
const beforeSync = syncCalls;
getEl('assistant-requirements').dispatchEvent({ type: 'input' });
assert.equal(syncCalls, beforeSync + 1);

// resetAssistantContext clears state and unread.
sandbox.setAssistantUnread(true);
new vm.Script("assistantBrief = 'x'; assistantContextStart = 2; assistantFocus = { prompt: 'p', title: 't' }; assistantDraftsStale = true;").runInContext(sandbox);
sandbox.resetAssistantContext();
assert.equal(vm.runInContext('assistantBrief', sandbox), '');
assert.equal(vm.runInContext('assistantContextStart', sandbox), 0);
assert.equal(vm.runInContext('assistantFocus', sandbox), null);
assert.equal(vm.runInContext('assistantDraftsStale', sandbox), false);
assert.equal(getEl('assistant-latest').hidden, true);

// 10. pollAssistantProgress: encoding, stale-epoch guard, error swallow, reschedule.
(async () => {
  const seenUrls = [];
  apiImpl = async (url, opts) => {
    seenUrls.push({ url, opts });
    return { phase: 'verifying' };
  };
  const run = { ticket: 'a/b c', epoch: 1, stopped: false };
  sandbox.assistantRun = run;
  sandbox.assistantEpoch = 1;
  sidebarOpen = true;
  timers.length = 0;
  await sandbox.pollAssistantProgress(run);
  assert.equal(seenUrls[0].url, '/api/prompt/assist/a%2Fb%20c/status');
  assert.deepEqual(JSON.parse(JSON.stringify(seenUrls[0].opts)), { polled: true });
  assert.equal(statusEl.textContent, 'Verifying proposed tag names\u2026');
  assert.equal(timers.length, 1);
  assert.equal(timers[0].ms, 750);

  // Stale epoch after await: must NOT update status.
  statusEl.textContent = 'current';
  apiImpl = async () => {
    sandbox.assistantEpoch = 2;
    return { phase: 'writing' };
  };
  await sandbox.pollAssistantProgress(run);
  assert.equal(statusEl.textContent, 'current', 'stale epoch response must be ignored');

  // Error swallowed and rescheduled while run remains live.
  sandbox.assistantEpoch = 1;
  timers.length = 0;
  apiImpl = async () => { throw new Error('404 not ready'); };
  await sandbox.pollAssistantProgress(run);
  assert.equal(timers.length, 1, 'error should still reschedule while run is active');

  // Stopped run neither fetches nor reschedules.
  const countBefore = seenUrls.length;
  timers.length = 0;
  run.stopped = true;
  await sandbox.pollAssistantProgress(run);
  assert.equal(seenUrls.length, countBefore);
  assert.equal(timers.length, 0);

  console.log('passed');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""


DRAFT_TOOLS_SCRIPT = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = process.argv[2];
const source = fs.readFileSync(
  path.join(root, 'web', 'scripts', 'assistant-draft-tools.js'),
  'utf8',
).replace(/\r\n/g, '\n');

assert.match(source, /'use strict';/);

function makeClassList() {
  const set = new Set();
  return {
    add: (...names) => names.forEach((n) => set.add(n)),
    remove: (...names) => names.forEach((n) => set.delete(n)),
    contains: (name) => set.has(name),
    toggle: (name, force) => {
      const next = force === undefined ? !set.has(name) : Boolean(force);
      if (next) set.add(name);
      else set.delete(name);
      return next;
    },
  };
}

const byId = new Map();
const allButtons = [];
const openDetails = [];

function makeEl(tag = 'DIV') {
  const el = {
    tagName: tag.toUpperCase(),
    _id: '',
    get id() { return this._id; },
    set id(val) {
      if (this._id && byId.get(this._id) === this) byId.delete(this._id);
      this._id = String(val);
      if (this._id) byId.set(this._id, this);
    },
    className: '',
    classList: makeClassList(),
    dataset: {},
    attrs: {},
    style: {},
    children: [],
    listeners: {},
    parentNode: null,
    isConnected: true,
    hidden: false,
    open: false,
    type: '',
    value: '',
    textContent: '',
    title: '',
    onclick: null,
    _rect: { top: 200, bottom: 240 },
    setAttribute(name, val) { this.attrs[name] = String(val); },
    getAttribute(name) { return Object.prototype.hasOwnProperty.call(this.attrs, name) ? this.attrs[name] : null; },
    removeAttribute(name) { delete this.attrs[name]; },
    append(...nodes) {
      for (const n of nodes) {
        if (n && typeof n === 'object') {
          n.parentNode = this;
          if (n.dataset?.assistantToolModel !== undefined) allButtons.push(n);
          if (n.className === 'assistant-draft-tools') openDetails.push(n);
        }
        this.children.push(n);
      }
    },
    replaceChildren(...nodes) {
      this.children = [];
      this.append(...nodes);
    },
    addEventListener(type, fn) {
      (this.listeners[type] ||= []).push(fn);
    },
    dispatchEvent(event) {
      for (const fn of this.listeners[event.type] || []) fn(event);
    },
    querySelector(sel) {
      if (sel === ':scope > .assistant-tool-feedback') {
        return this.children.find((c) => typeof c === 'object' && c.className?.includes('assistant-tool-feedback')) || null;
      }
      if (sel === '.assistant-draft-head') return this._head || null;
      if (sel === '.assistant-body') return this._body || null;
      return null;
    },
    querySelectorAll(sel) {
      if (sel === '.assistant-draft-tools[open]') return openDetails.filter((d) => d.open);
      return [];
    },
    getBoundingClientRect() { return this._rect; },
    focus(opts) {
      document.activeElement = this;
      this.focusedWith = opts;
    },
    showModal() { this.open = true; },
    close() {
      this.open = false;
      this.dispatchEvent({ type: 'close' });
    },
  };
  return el;
}

const sidebar = makeEl('ASIDE');
sidebar.id = 'assistant-sidebar';
const sidebarBody = makeEl('DIV');
sidebarBody._rect = { top: 0, bottom: 300 };
sidebar._body = sidebarBody;

const prepareBtn = makeEl('BUTTON');
prepareBtn.id = 'assistant-compare';

const snippetsDialog = makeEl('DIALOG');
const snippetsName = makeEl('INPUT');
const snippetsText = makeEl('TEXTAREA');
const snippetsTarget = makeEl('SELECT');

const bodyEl = makeEl('BODY');
const document = {
  activeElement: null,
  body: bodyEl,
  createElement: (tag) => makeEl(tag),
  createTextNode: (text) => ({ nodeType: 3, textContent: String(text) }),
  querySelectorAll(sel) {
    if (sel === '[data-assistant-tool-model]') return allButtons.filter((b) => b.dataset.assistantToolModel !== undefined);
    return [];
  },
};

const focusedDrafts = [];
const snippetMessages = [];
const findingsCalls = [];
const saidLog = [];
const startJobCalls = [];
let apiImpl = async () => ({});
let openSnippetsImpl = async () => { snippetsDialog.open = true; };
let newSnippetCalls = 0;
let syncSnippetsCalls = 0;
let clipboardWrite = async () => {};
let modelHold = '';
let extHold = '';
let submitHoldReason = '';
let badNumber = false;
let unfilledReason = '';
let baseCollect = { width: 1024, height: 1024, seed: 42, steps: 20, guidance_scale: 3.5 };
let goneCheck = () => false;
let loraCheck = () => false;

const sandbox = vm.createContext({
  console,
  document,
  window: { isSecureContext: true },
  navigator: { clipboard: { writeText: (t) => clipboardWrite(t) } },
  $: (id) => byId.get(id) || null,
  els: {
    assistantSidebar: sidebar,
    snippetsDialog,
    snippetsName,
    snippetsText,
    snippetsTarget,
  },
  loadedModel: 'm1',
  modelRevision: 10,
  serverOffline: false,
  assistantRun: null,
  snippetsPending: null,
  snippetsDirty: false,
  snippetsDialogEpoch: 1,
  snippetsEditEpoch: 1,
  snippetsReady: true,
  modelChangeHold: () => modelHold,
  assistantExternalHold: () => extHold,
  submitHold: () => submitHoldReason,
  assistantHeld: (btn, reason, title) => {
    btn.setAttribute('aria-disabled', String(Boolean(reason)));
    btn.title = reason || title;
  },
  assistantSay: (words, warn = false) => { saidLog.push({ words, warn }); },
  focusAssistantDraft: (prompt, title) => { focusedDrafts.push({ prompt, title }); },
  keyboardEventHeld: (e) => Boolean(e.defaultPrevented || e.isComposing || e.keyCode === 229),
  isShown: (el) => el.isConnected && !el.hidden,
  openSnippets: () => openSnippetsImpl(),
  newSnippet: () => { newSnippetCalls += 1; },
  snippetSay: (words, warn = false) => { snippetMessages.push({ words, warn }); },
  snippetWriteRecoveryReason: () => '',
  syncSnippets: () => { syncSnippetsCalls += 1; },
  collect: () => ({ ...baseCollect }),
  checkpointName: (id) => `Name(${id})`,
  renderFindings: (host, findings, opts) => { findingsCalls.push({ host, findings, opts }); },
  api: (...args) => apiImpl(...args),
  refuseBadNumber: () => badNumber,
  panelNumberInputs: () => [],
  compareUnfilled: () => unfilledReason,
  humanTime: (s) => `${s}s`,
  startJob: (...args) => startJobCalls.push(args),
  imageGone: (err) => goneCheck(err),
  loraRefused: (err) => loraCheck(err),
});

new vm.Script(source, { filename: 'assistant-draft-tools.js' }).runInContext(sandbox);
sandbox.initAssistantDraftTools();

// Helper to find action button inside rendered draft article.
const findAction = (article, action) => {
  const details = (article._head || article).children.find((c) => c.className === 'assistant-draft-tools');
  const menu = details.children.find((c) => c.className === 'assistant-draft-tool-menu');
  const btn = menu.children.find((c) => c.dataset?.assistantAction === action);
  return { details, menu, btn, summary: details.children[0] };
};

// 1. Prose diff XSS-safety & coarse vs normal wording.
const diffMenu = makeEl('DIV');
sandbox.renderAssistantProseDiff(diffMenu, {
  coarse: true,
  segments: [
    { kind: 'equal', text: 'a ' },
    { kind: 'removed', text: '<b>old</b>' },
    { kind: 'added', text: '<script>new</script>' },
    { kind: 'ignored', text: 'skip' },
  ],
});
assert.equal(diffMenu.children.length, 1);
const diffDetails = diffMenu.children[0];
assert.match(diffDetails.children[1].textContent, /Broad comparison/);
const diffTextNode = diffDetails.children[2];
assert.equal(diffTextNode.children.length, 3);
assert.equal(diffTextNode.children[1].tagName, 'DEL');
assert.equal(diffTextNode.children[1].textContent, '<b>old</b>');
assert.equal(diffTextNode.children[2].tagName, 'INS');
assert.equal(diffTextNode.children[2].textContent, '<script>new</script>');

// 2. Render tools, copy (including insecure context & stale copy epoch), menu key ownership.
const art1 = makeEl('ARTICLE');
art1._head = makeEl('DIV');
sandbox.renderAssistantDraftTools(art1, {
  model_id: 'm1',
  drafts: [{ title: 'First', prompt: 'prompt one' }],
}, 0, { interactive: true });
assert.equal(art1.dataset.assistantInteractive, 'true');
const tools1 = findAction(art1, 'copy');

// Keyboard: Escape closes & focuses summary; digits 1-3 prevented without closing.
tools1.details.open = true;
let digitEvent = { type: 'keydown', key: '2', defaultPrevented: false, stopPropagation() { this.stopped = true; }, preventDefault() { this.defaultPrevented = true; } };
tools1.details.dispatchEvent(digitEvent);
assert.equal(digitEvent.defaultPrevented, true);
assert.equal(digitEvent.stopped, true);
assert.equal(tools1.details.open, true);

let escEvent = { type: 'keydown', key: 'Escape', defaultPrevented: false, stopPropagation() { this.stopped = true; }, preventDefault() { this.defaultPrevented = true; } };
tools1.details.dispatchEvent(escEvent);
assert.equal(escEvent.defaultPrevented, true);
assert.equal(tools1.details.open, false);
assert.equal(document.activeElement, tools1.summary);

// Toggle opens above when above > below and closes other open details.
const art2 = makeEl('ARTICLE');
art2._head = makeEl('DIV');
sandbox.renderAssistantDraftTools(art2, {
  model_id: 'm1',
  drafts: [{ title: 'Second', prompt: 'prompt two' }],
}, 0);
const tools2 = findAction(art2, 'refine');
tools1.details.open = true;
tools2.details._rect = { top: 240, bottom: 260 };
tools2.details.open = true;
tools2.details.dispatchEvent({ type: 'toggle' });
assert.equal(tools1.details.open, false, 'opening one menu closes others');
assert.equal(tools2.menu.classList.contains('assistant-menu-up'), true);
assert.equal(tools2.menu.style.maxHeight, '232px');

// Refine closes menu and calls focusAssistantDraft.
tools2.btn.onclick();
assert.equal(tools2.details.open, false);
assert.deepEqual(focusedDrafts[0], { prompt: 'prompt two', title: 'Second' });

// Model mismatch refuses refine/check/compare.
const artOther = makeEl('ARTICLE');
artOther._head = makeEl('DIV');
sandbox.renderAssistantDraftTools(artOther, {
  model_id: 'other-model',
  drafts: [{ title: 'Other', prompt: 'other prompt' }],
}, 0);
const otherRefine = findAction(artOther, 'refine');
otherRefine.btn.onclick();
assert.equal(focusedDrafts.length, 1);
assert.match(otherRefine.menu.querySelector(':scope > .assistant-tool-feedback').textContent, /checkpoint/);

// 3. Compare selection cap at 8 and toggle remove.
const artCap = makeEl('ARTICLE');
artCap._head = makeEl('DIV');
sandbox.renderAssistantDraftTools(artCap, {
  model_id: 'm1',
  drafts: Array.from({ length: 9 }, (_, i) => ({ title: `D${i}`, prompt: `p${i}` })),
}, 8);
for (let i = 0; i < 8; i += 1) {
  const a = makeEl('ARTICLE');
  a._head = makeEl('DIV');
  sandbox.renderAssistantDraftTools(a, { model_id: 'm1', drafts: [{ title: `D${i}`, prompt: `p${i}` }] }, 0);
  findAction(a, 'compare').btn.onclick();
}
assert.equal(vm.runInContext('assistantCompareDrafts.size', sandbox), 8);
assert.equal(prepareBtn.textContent, 'Compare options (8)');
const capTools = findAction(artCap, 'compare');
capTools.btn.onclick();
assert.equal(vm.runInContext('assistantCompareDrafts.size', sandbox), 8);
assert.match(capTools.menu.querySelector(':scope > .assistant-tool-feedback').textContent, /at most eight/);

// Async tests for copy, snippets, draft check, comparison prepare & generate.
(async () => {
  // Copy stale-epoch guard & error handling.
  let resolveFirst;
  clipboardWrite = (text) => new Promise((res, rej) => {
    if (text === 'prompt one') resolveFirst = res;
    else rej(new Error('denied'));
  });
  const p1 = tools1.btn.onclick();
  const p2 = findAction(art2, 'copy').btn.onclick();
  await p2;
  resolveFirst();
  await p1;
  assert.equal(tools1.menu.querySelector(':scope > .assistant-tool-feedback'), null, 'superseded copy must not write feedback');
  assert.match(findAction(art2, 'copy').menu.querySelector(':scope > .assistant-tool-feedback').textContent, /denied/);

  // Insecure context refuses clipboard write.
  sandbox.window.isSecureContext = false;
  let calledSecure = false;
  clipboardWrite = async () => { calledSecure = true; };
  await tools1.btn.onclick();
  assert.equal(calledSecure, false);
  assert.match(tools1.menu.querySelector(':scope > .assistant-tool-feedback').textContent, /secure connection/);
  sandbox.window.isSecureContext = true;

  // Save as snippet: pending write refuses.
  sandbox.snippetsPending = 'write';
  await sandbox.saveAssistantDraftSnippet({ title: 'T', prompt: 'P' }, tools1.menu);
  assert.match(tools1.menu.querySelector(':scope > .assistant-tool-feedback').textContent, /Wait for the current snippet/);
  sandbox.snippetsPending = null;

  // Save as snippet: dirty snippet keeps unsaved text.
  let resolveOpen;
  openSnippetsImpl = () => new Promise((res) => { snippetsDialog.open = true; resolveOpen = res; });
  sandbox.snippetsDirty = true;
  snippetsName.value = 'My unsaved';
  const dirtyPromise = sandbox.saveAssistantDraftSnippet({ title: 'New', prompt: 'NewP' }, tools1.menu);
  resolveOpen();
  await dirtyPromise;
  assert.equal(snippetsName.value, 'My unsaved');
  assert.equal(newSnippetCalls, 0);
  assert.match(snippetMessages.at(-1).words, /unsaved snippet text is kept/);

  // Save as snippet: clean prefill truncates name to 80 code points before awaiting read.
  snippetsDialog.open = false;
  sandbox.snippetsDirty = false;
  const cleanPromise = sandbox.saveAssistantDraftSnippet({ title: '🦊'.repeat(85), prompt: 'saved body' }, tools1.menu);
  assert.equal([...snippetsName.value].length, 80);
  assert.equal(snippetsText.value, 'saved body');
  assert.equal(snippetsTarget.value, 'prompt');
  assert.equal(sandbox.snippetsDirty, true);
  assert.equal(newSnippetCalls, 1);
  assert.equal(syncSnippetsCalls, 1);
  resolveOpen();
  await cleanPromise;
  assert.match(snippetMessages.at(-1).words, /Assistant draft ready/);

  // checkAssistantDraft: success renders findings & encoder reports.
  const checkOpener = makeEl('BUTTON');
  document.activeElement = checkOpener;
  apiImpl = async (url) => {
    assert.equal(url, '/api/prompt/analyze');
    return {
      model_id: 'm1',
      findings: [{ message: 'ok' }],
      encoders: [
        { name: 'CLIP-L', field: 'prompt', tokens: 80, budget: 77, cut: 3, pooled_only: false },
        { name: 'CLIP-G', field: 'negative_prompt', tokens: 90, budget: 77, cut: 13, pooled_only: true },
      ],
    };
  };
  await sandbox.checkAssistantDraft({ prompt: 'test check' }, 'm1', checkOpener);
  assert.equal(byId.get('assistant-draft-check-dialog').open, true);
  assert.equal(findingsCalls.length, 1);
  const encDiv = byId.get('assistant-draft-check-results').children[0];
  assert.equal(encDiv.children[0].className, 'warn');
  assert.match(encDiv.children[0].textContent, /text is truncated/);
  assert.equal(encDiv.children[1].className, 'hint');
  assert.match(encDiv.children[1].textContent, /pooled encoder truncates/);
  byId.get('assistant-draft-check-close').onclick();
  assert.equal(byId.get('assistant-draft-check-dialog').open, false);
  assert.equal(document.activeElement, checkOpener);

  // checkAssistantDraft: checkpoint changed while request in flight.
  apiImpl = async () => {
    sandbox.modelRevision = 11;
    return { model_id: 'm1', findings: [], encoders: [] };
  };
  await sandbox.checkAssistantDraft({ prompt: 'stale check' }, 'm1', checkOpener);
  assert.match(byId.get('assistant-draft-check-status').textContent, /image checkpoint changed/);
  assert.equal(findingsCalls.length, 1, 'stale check must not render findings');
  byId.get('assistant-draft-check-close').onclick();
  sandbox.modelRevision = 10;

  // checkAssistantDraft: API error shown cleanly.
  apiImpl = async () => { throw new Error('boom'); };
  await sandbox.checkAssistantDraft({ prompt: 'err check' }, 'm1', checkOpener);
  assert.match(byId.get('assistant-draft-check-status').textContent, /boom/);
  byId.get('assistant-draft-check-close').onclick();

  // prepareAssistantComparison: seed overflow guard.
  baseCollect.seed = Number.MAX_SAFE_INTEGER - 2;
  await sandbox.prepareAssistantComparison();
  assert.match(saidLog.at(-1).words, /base seed/);
  baseCollect.seed = 42;

  // prepareAssistantComparison: success, payload shape, generate & refused handling.
  let capturedPayload = null;
  apiImpl = async (url, opts) => {
    assert.equal(url, '/api/grid/preview');
    capturedPayload = JSON.parse(opts.body);
    return { images: 32, seconds: 64, duplicates: 2 };
  };
  await sandbox.prepareAssistantComparison();
  assert.equal(byId.get('assistant-comparison-dialog').open, true);
  assert.equal(capturedPayload.seeds, 4);
  assert.equal(capturedPayload.num_images, 1);
  assert.equal(capturedPayload.runs, 1);
  assert.equal(capturedPayload.prompt_variants.length, 8);
  assert.equal(capturedPayload.prompt_variants[0].label, 'option-1');
  assert.match(byId.get('assistant-comparison-status').textContent, /32 images/);
  assert.match(byId.get('assistant-comparison-status').textContent, /2 identical cells/);
  assert.equal(byId.get('assistant-comparison-generate').getAttribute('aria-disabled'), 'false');

  // generateAssistantComparison forwards options and handles onRefused(imageGone) & onAccepted.
  sandbox.generateAssistantComparison();
  assert.equal(startJobCalls.length, 1);
  const [jobUrl, jobPayload, jobOpts] = startJobCalls[0];
  assert.equal(jobUrl, '/api/grid');
  assert.equal(jobPayload.seeds, 4);
  goneCheck = () => true;
  jobOpts.onRefused(new Error('gone'));
  assert.match(byId.get('assistant-comparison-status').textContent, /reference is unavailable/);
  goneCheck = () => false;
  await Promise.resolve();
  jobOpts.onAccepted();
  assert.equal(byId.get('assistant-comparison-dialog').open, false);

  // resetAssistantDraftTools clears selections and invalidates prepared comparison.
  await sandbox.prepareAssistantComparison();
  sandbox.resetAssistantDraftTools('Checkpoint switched.');
  assert.equal(vm.runInContext('assistantCompareDrafts.size', sandbox), 0);
  assert.match(byId.get('assistant-comparison-status').textContent, /Checkpoint switched\./);
  assert.match(sandbox.assistantPreparedComparisonReason(), /checkpoint changed/i);

  console.log('passed');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""


PHONE_SCRIPT = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = process.argv[2];
const source = fs.readFileSync(
  path.join(root, 'web', 'scripts', 'assistant-phone.js'),
  'utf8',
).replace(/\r\n/g, '\n');

assert.match(source, /'use strict';/);

function makeEl(tag, id = '') {
  const el = {
    tagName: tag.toUpperCase(),
    id,
    className: '',
    attrs: {},
    children: [],
    listeners: {},
    parentNode: null,
    isConnected: true,
    hidden: false,
    inert: false,
    tabIndex: 0,
    focusCalls: [],
    setAttribute(name, val) { this.attrs[name] = String(val); },
    getAttribute(name) { return Object.prototype.hasOwnProperty.call(this.attrs, name) ? this.attrs[name] : null; },
    removeAttribute(name) { delete this.attrs[name]; },
    addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); },
    dispatchEvent(event) {
      for (const fn of this.listeners[event.type] || []) fn(event);
    },
    before(node) {
      const idx = document.body.children.indexOf(this);
      if (idx >= 0) document.body.children.splice(idx, 0, node);
      node.parentNode = document.body;
      node.isConnected = true;
      byId.set(node.id, node);
    },
    contains(target) {
      if (target === this) return true;
      return this.children.some((c) => c === target || c.contains?.(target));
    },
    querySelectorAll() { return this._focusable || []; },
    focus(opts) {
      document.activeElement = this;
      this.focusCalls.push(opts);
    },
  };
  return el;
}

const byId = new Map();
const sidebar = makeEl('ASIDE', 'assistant-sidebar');
sidebar.setAttribute('role', 'complementary');
const closeBtn = makeEl('BUTTON', 'assistant-close');
const instruction = makeEl('TEXTAREA', 'assistant-instruction');
const sendBtn = makeEl('BUTTON', 'assistant-send');
sidebar.children = [closeBtn, instruction, sendBtn];
sidebar._focusable = [closeBtn, instruction, sendBtn];
byId.set('assistant-sidebar', sidebar);

const workspace = makeEl('MAIN', 'workspace');
const preInert = makeEl('DIV', 'pre-inert');
preInert.inert = true;
const nativeDialog = makeEl('DIALOG', 'some-dialog');
const scriptEl = makeEl('SCRIPT');
const linkEl = makeEl('LINK');
const styleEl = makeEl('STYLE');
const outsideBtn = makeEl('BUTTON', 'outside');

const docListeners = {};
const mediaListeners = [];
let mutationCb = null;
let mutationOpts = null;
let sidebarOpen = false;
let phoneMode = false;
let sideBySideMatches = false;
let touchMatches = false;
let dialogOpen = false;
let closeCalls = 0;

const document = {
  activeElement: outsideBtn,
  body: {
    children: [workspace, preInert, nativeDialog, scriptEl, linkEl, styleEl, sidebar],
  },
  createElement: (tag) => makeEl(tag),
  querySelector: (sel) => (sel === 'dialog[open]' && dialogOpen ? nativeDialog : null),
  addEventListener: (type, fn, opts) => {
    (docListeners[type] ||= []).push({ fn, capture: Boolean(opts) });
  },
};

class MockMutationObserver {
  constructor(cb) { mutationCb = cb; }
  observe(target, opts) { mutationOpts = { target, opts }; }
}

const sandbox = vm.createContext({
  console,
  document,
  queueMicrotask,
  MutationObserver: MockMutationObserver,
  matchMedia: () => ({
    get matches() { return sideBySideMatches; },
    addEventListener: (type, fn) => mediaListeners.push({ type, fn }),
  }),
  $: (id) => byId.get(id) || null,
  els: {
    assistantSidebar: sidebar,
    assistantClose: closeBtn,
    assistantInstruction: instruction,
  },
  touchQuery: { get matches() { return touchMatches; } },
  assistantSidebarOpen: () => sidebarOpen,
  closePromptAssistant: () => { closeCalls += 1; },
  isPhone: () => phoneMode,
  shortcutFocusReady: (el) => !el.hidden && !el.inert,
  isShown: (el) => el.isConnected && !el.hidden,
  keyboardEventHeld: (e) => Boolean(e.defaultPrevented || e.isComposing || e.keyCode === 229),
});

new vm.Script(source, { filename: 'assistant-phone.js' }).runInContext(sandbox);
sandbox.initAssistantPhone();

// Observer watches childList only (never attributes, so inert writes cannot loop).
assert.equal(mutationOpts.target, document.body);
assert.deepEqual(JSON.parse(JSON.stringify(mutationOpts.opts)), { childList: true });
assert.equal(docListeners.keydown[0].capture, true, 'keydown trap must use capture phase');

// 1. Inactive when sidebar closed.
assert.equal(sandbox.assistantPhoneActive(), false);
assert.equal(workspace.inert, false);
assert.equal(sidebar.getAttribute('role'), 'complementary');

// 2. Opening in narrow non-phone mode shows scrim, sets modal attrs, marks workspace inert, spares dialogs/scripts/links/styles.
sidebarOpen = true;
sandbox.syncAssistantPhoneFocus();
const scrim = byId.get('assistant-scrim');
assert.ok(scrim, 'scrim must be created');
assert.equal(scrim.hidden, false);
assert.equal(scrim.getAttribute('aria-hidden'), 'true');
assert.equal(sidebar.getAttribute('role'), 'dialog');
assert.equal(sidebar.getAttribute('aria-modal'), 'true');
assert.equal(workspace.inert, true);
assert.equal(preInert.inert, true);
assert.equal(nativeDialog.inert, false);
assert.equal(scriptEl.inert, false);
assert.equal(linkEl.inert, false);
assert.equal(styleEl.inert, false);
assert.equal(document.activeElement, closeBtn, 'focus moved inside on open');

// Late-created surface becomes inert when observer fires.
const lateDiv = makeEl('DIV', 'late');
document.body.children.push(lateDiv);
mutationCb();
assert.equal(lateDiv.inert, true);

// Scrim click closes assistant when open.
scrim.dispatchEvent({ type: 'click' });
assert.equal(closeCalls, 1);

// Phone mode hides scrim while keeping modal hold.
phoneMode = true;
sandbox.syncAssistantPhoneFocus();
assert.equal(scrim.hidden, true);
phoneMode = false;

// 3. assistantPhoneWrite temporarily un-inerts surfaces, returns value, and restores even on throw.
const result = sandbox.assistantPhoneWrite(() => {
  assert.equal(workspace.inert, false);
  return 'written';
});
assert.equal(result, 'written');
assert.equal(workspace.inert, true, 'inert reapplied after write');

assert.throws(() => {
  sandbox.assistantPhoneWrite(() => {
    assert.equal(workspace.inert, false);
    throw new Error('write failed');
  });
}, /write failed/);
assert.equal(workspace.inert, true, 'inert reapplied even when write throws');

// 4. Focus trap Tab / Shift+Tab cycling and guards.
const tabEvent = (shiftKey = false, extra = {}) => ({
  key: 'Tab',
  shiftKey,
  ctrlKey: false,
  metaKey: false,
  altKey: false,
  defaultPrevented: false,
  isComposing: false,
  keyCode: 0,
  preventDefault() { this.defaultPrevented = true; },
  ...extra,
});

// Forward wrap from last to first.
document.activeElement = sendBtn;
let evt = tabEvent(false);
sandbox.assistantPhoneKey(evt);
assert.equal(evt.defaultPrevented, true);
assert.equal(document.activeElement, closeBtn);

// Reverse wrap from first to last.
document.activeElement = closeBtn;
evt = tabEvent(true);
sandbox.assistantPhoneKey(evt);
assert.equal(evt.defaultPrevented, true);
assert.equal(document.activeElement, sendBtn);

// Middle element does not trap Tab.
document.activeElement = instruction;
evt = tabEvent(false);
sandbox.assistantPhoneKey(evt);
assert.equal(evt.defaultPrevented, false);

// Active element outside sidebar wraps to first (Tab) or last (Shift+Tab).
document.activeElement = outsideBtn;
evt = tabEvent(false);
sandbox.assistantPhoneKey(evt);
assert.equal(evt.defaultPrevented, true);
assert.equal(document.activeElement, closeBtn);

document.activeElement = outsideBtn;
evt = tabEvent(true);
sandbox.assistantPhoneKey(evt);
assert.equal(evt.defaultPrevented, true);
assert.equal(document.activeElement, sendBtn);

// Held modifier or open dialog bypasses trap.
evt = tabEvent(false, { ctrlKey: true });
sandbox.assistantPhoneKey(evt);
assert.equal(evt.defaultPrevented, false);

dialogOpen = true;
document.activeElement = sendBtn;
evt = tabEvent(false);
sandbox.assistantPhoneKey(evt);
assert.equal(evt.defaultPrevented, false);
dialogOpen = false;

// Empty focusable list falls back to closeBtn.
sidebar._focusable = [];
evt = tabEvent(false);
sandbox.assistantPhoneKey(evt);
assert.equal(evt.defaultPrevented, true);
assert.equal(document.activeElement, closeBtn);
sidebar._focusable = [closeBtn, instruction, sendBtn];

// 5. focusin inside records last focus; focusin outside restores it.
docListeners.focusin[0].fn({ target: instruction });
docListeners.focusin[0].fn({ target: outsideBtn });
assert.equal(document.activeElement, instruction);

// 6. Side-by-side transition releases hold and restores original attrs & pre-existing inert=true.
sideBySideMatches = true;
mediaListeners[0].fn();
assert.equal(scrim.hidden, true);
assert.equal(workspace.inert, false);
assert.equal(lateDiv.inert, false);
assert.equal(preInert.inert, true, 'pre-existing inert=true must be preserved');
assert.equal(sidebar.getAttribute('role'), 'complementary');
assert.equal(sidebar.getAttribute('aria-modal'), null);

// 7. Touch opening settles focus from composer back to Close via microtask.
(async () => {
  sideBySideMatches = false;
  touchMatches = true;
  document.activeElement = outsideBtn;
  sandbox.syncAssistantPhoneFocus();
  // Simulate openPromptAssistant focusing the composer synchronously right after.
  document.activeElement = instruction;
  await Promise.resolve();
  assert.equal(document.activeElement, closeBtn, 'touch opening should move focus from composer to Close');
  console.log('passed');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""


def test_assistant_conversation(tmp_path: Path) -> None:
    _run_node(tmp_path, "assistant_conversation", CONVERSATION_SCRIPT)


def test_assistant_draft_tools(tmp_path: Path) -> None:
    _run_node(tmp_path, "assistant_draft_tools", DRAFT_TOOLS_SCRIPT)


def test_assistant_phone(tmp_path: Path) -> None:
    _run_node(tmp_path, "assistant_phone", PHONE_SCRIPT)
