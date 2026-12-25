"""Node vm tests for web/scripts/phone-compose.js and web/scripts/phone-select.js."""
from __future__ import annotations

from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]

DOM_SHIM = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = process.argv[2];
const read = (name) => fs.readFileSync(path.join(root, 'web', 'scripts', name), 'utf8').replace(/\r\n/g, '\n');

function matchesSelector(el, sel) {
  if (!el || el.nodeType !== 1) return false;
  let s = sel.trim();
  if (s.startsWith(':scope > ')) s = s.slice(':scope > '.length).trim();
  // Support simple compound selectors: tag, #id, .class, [attr], [attr="val"]
  const parts = s.match(/(#[a-zA-Z0-9_-]+|\.[a-zA-Z0-9_-]+|\[[^\]]+\]|[a-zA-Z][a-zA-Z0-9_-]*)/g);
  if (!parts) return false;
  for (const p of parts) {
    if (p.startsWith('#')) {
      if (el.id !== p.slice(1)) return false;
    } else if (p.startsWith('.')) {
      if (!el.classList.contains(p.slice(1))) return false;
    } else if (p.startsWith('[')) {
      const m = p.slice(1, -1).match(/^([^=]+)(?:="([^"]*)")?$/);
      if (!m) return false;
      const val = el.getAttribute(m[1]);
      if (m[2] !== undefined) {
        if (val !== m[2]) return false;
      } else if (val === null) {
        return false;
      }
    } else if (el.tagName !== p.toUpperCase()) {
      return false;
    }
  }
  return true;
}

class MockClassList {
  constructor(el) {
    this._el = el;
    this._set = new Set();
  }
  _syncFrom(str) {
    this._set = new Set(String(str || '').split(/\s+/).filter(Boolean));
  }
  toString() { return [...this._set].join(' '); }
  add(...names) { for (const n of names) if (n) this._set.add(n); }
  remove(...names) { for (const n of names) this._set.delete(n); }
  contains(name) { return this._set.has(name); }
  toggle(name, force) {
    const on = force === undefined ? !this._set.has(name) : !!force;
    if (on) this._set.add(name);
    else this._set.delete(name);
    return on;
  }
}

class MockNode {
  constructor(nodeType, nodeName, doc) {
    this.nodeType = nodeType;
    this.nodeName = nodeName;
    this._doc = doc;
    this.parentNode = null;
    this.childNodes = [];
    this._listeners = new Map();
  }
  get children() { return this.childNodes.filter((n) => n.nodeType === 1); }
  get firstChild() { return this.childNodes[0] ?? null; }
  get firstElementChild() { return this.children[0] ?? null; }
  get nextSibling() {
    if (!this.parentNode) return null;
    const i = this.parentNode.childNodes.indexOf(this);
    return i >= 0 ? (this.parentNode.childNodes[i + 1] ?? null) : null;
  }
  get previousSibling() {
    if (!this.parentNode) return null;
    const i = this.parentNode.childNodes.indexOf(this);
    return i > 0 ? this.parentNode.childNodes[i - 1] : null;
  }
  get isConnected() {
    let cur = this;
    while (cur) {
      if (this._doc && cur === this._doc.body) return true;
      cur = cur.parentNode;
    }
    return false;
  }
  contains(node) {
    let cur = node;
    while (cur) {
      if (cur === this) return true;
      cur = cur.parentNode;
    }
    return false;
  }
  insertBefore(node, before) {
    if (node.parentNode) {
      const old = node.parentNode.childNodes;
      const idx = old.indexOf(node);
      if (idx >= 0) old.splice(idx, 1);
    }
    node.parentNode = this;
    if (!before) {
      this.childNodes.push(node);
      return node;
    }
    const idx = this.childNodes.indexOf(before);
    if (idx < 0) this.childNodes.push(node);
    else this.childNodes.splice(idx, 0, node);
    return node;
  }
  append(...nodes) {
    for (const n of nodes) this.insertBefore(typeof n === 'string' ? this._doc.createTextNode(n) : n, null);
  }
  prepend(...nodes) {
    for (let i = nodes.length - 1; i >= 0; i -= 1) {
      const n = nodes[i];
      this.insertBefore(typeof n === 'string' ? this._doc.createTextNode(n) : n, this.firstChild);
    }
  }
  before(...nodes) {
    if (!this.parentNode) return;
    for (const n of nodes) this.parentNode.insertBefore(n, this);
  }
  after(...nodes) {
    if (!this.parentNode) return;
    let ref = this.nextSibling;
    for (const n of nodes) this.parentNode.insertBefore(n, ref);
  }
  remove() {
    if (!this.parentNode) return;
    const arr = this.parentNode.childNodes;
    const idx = arr.indexOf(this);
    if (idx >= 0) arr.splice(idx, 1);
    this.parentNode = null;
  }
  addEventListener(type, fn) {
    if (!this._listeners.has(type)) this._listeners.set(type, []);
    this._listeners.get(type).push(fn);
  }
  dispatchEvent(evt) {
    const e = {
      type: evt.type,
      target: evt.target ?? this,
      currentTarget: this,
      detail: evt.detail ?? 1,
      preventDefault() {},
      stopPropagation() {},
      ...evt,
    };
    let cur = this;
    while (cur) {
      e.currentTarget = cur;
      const list = cur._listeners?.get(e.type) || [];
      for (const fn of [...list]) fn(e);
      cur = cur.parentNode;
    }
    if (this._doc && this._doc.defaultView) {
      const wList = this._doc.defaultView._listeners.get(e.type) || [];
      e.currentTarget = this._doc.defaultView;
      for (const fn of [...wList]) fn(e);
    }
  }
}

class MockElement extends MockNode {
  constructor(tagName, doc, id = '') {
    super(1, tagName.toUpperCase(), doc);
    this.tagName = tagName.toUpperCase();
    this.id = id;
    this.hidden = false;
    this.open = false;
    this.title = '';
    this.type = '';
    this.value = '';
    this._text = '';
    this._textWrites = 0;
    this._attrs = new Map();
    this.dataset = {};
    this.classList = new MockClassList(this);
    this.focusCalls = [];
    this.clickCount = 0;
    this.showModalCount = 0;
    this.closeCount = 0;
    this._rect = { left: 12, top: 24, right: 80, bottom: 56, width: 68, height: 32 };
  }
  get className() { return this.classList.toString(); }
  set className(val) { this.classList._syncFrom(val); }
  get textContent() {
    if (this.childNodes.length) return this.childNodes.map((c) => c.textContent ?? c.data ?? '').join('');
    return this._text;
  }
  set textContent(val) {
    this._textWrites += 1;
    this.childNodes = [];
    this._text = String(val ?? '');
  }
  getAttribute(name) {
    if (name === 'id') return this.id || null;
    if (name === 'class') return this.className || null;
    if (name === 'hidden') return this.hidden ? '' : null;
    if (name.startsWith('data-')) {
      const key = name.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
      return key in this.dataset ? String(this.dataset[key]) : null;
    }
    return this._attrs.has(name) ? this._attrs.get(name) : null;
  }
  setAttribute(name, value) {
    const v = String(value);
    if (name === 'id') this.id = v;
    else if (name === 'class') this.className = v;
    else if (name.startsWith('data-')) {
      const key = name.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
      this.dataset[key] = v;
    } else {
      this._attrs.set(name, v);
    }
  }
  removeAttribute(name) {
    if (name.startsWith('data-')) {
      const key = name.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
      delete this.dataset[key];
    } else {
      this._attrs.delete(name);
    }
  }
  toggleAttribute(name, force) {
    const has = this.getAttribute(name) !== null;
    const on = force === undefined ? !has : !!force;
    if (on) this.setAttribute(name, '');
    else this.removeAttribute(name);
    return on;
  }
  matches(sel) {
    return sel.split(',').some((part) => matchesSelector(this, part));
  }
  closest(sel) {
    let cur = this;
    while (cur && cur.nodeType === 1) {
      if (cur.matches(sel)) return cur;
      cur = cur.parentNode;
    }
    return null;
  }
  querySelectorAll(sel) {
    const trimmed = sel.trim();
    const scopeOnly = trimmed.startsWith(':scope > ');
    if (scopeOnly) {
      const rest = trimmed.slice(':scope > '.length).trim();
      return this.children.filter((c) => c.matches(rest));
    }
    const chain = trimmed.match(/(?:[^\s\[]+|\[[^\]]*\])+/g) || [];
    if (chain.length > 1) {
      let current = [this];
      for (const part of chain) {
        const next = [];
        const walk = (node) => {
          for (const c of node.children) {
            if (c.matches(part)) next.push(c);
            walk(c);
          }
        };
        for (const n of current) walk(n);
        current = [...new Set(next)];
      }
      return current;
    }
    const out = [];
    const walk = (node) => {
      for (const c of node.children) {
        if (c.matches(trimmed)) out.push(c);
        walk(c);
      }
    };
    walk(this);
    return out;
  }
  querySelector(sel) { return this.querySelectorAll(sel)[0] ?? null; }
  getBoundingClientRect() { return { ...this._rect }; }
  focus(opts) {
    this.focusCalls.push(opts ?? null);
    if (this._doc) this._doc.activeElement = this;
  }
  click() {
    this.clickCount += 1;
    this.dispatchEvent({ type: 'click', target: this, detail: 1 });
  }
  showModal() { this.open = true; this.showModalCount += 1; }
  close() {
    if (!this.open) return;
    this.open = false;
    this.closeCount += 1;
    this.dispatchEvent({ type: 'close', target: this });
  }
}

class MockComment extends MockNode {
  constructor(data, doc) {
    super(8, '#comment', doc);
    this.data = data;
  }
}

class MockText extends MockNode {
  constructor(data, doc) {
    super(3, '#text', doc);
    this.data = String(data ?? '');
  }
  get textContent() { return this.data; }
  set textContent(v) { this.data = String(v ?? ''); }
}

function makeDocument() {
  const byId = new Map();
  const doc = {
    body: null,
    activeElement: null,
    defaultView: {
      _listeners: new Map(),
      addEventListener(type, fn) {
        if (!this._listeners.has(type)) this._listeners.set(type, []);
        this._listeners.get(type).push(fn);
      },
    },
    createElement(tag, id = '') {
      const el = new MockElement(tag, doc, id);
      if (id) byId.set(id, el);
      return el;
    },
    createComment(text) { return new MockComment(text, doc); },
    createTextNode(text) { return new MockText(text, doc); },
    getElementById(id) { return byId.get(id) ?? null; },
    register(el) { if (el.id) byId.set(el.id, el); return el; },
  };
  doc.body = doc.createElement('body');
  doc.activeElement = doc.body;
  return doc;
}

function makeMutationObserverClass() {
  const instances = [];
  class MockMutationObserver {
    constructor(cb) {
      this.cb = cb;
      this.observed = [];
      instances.push(this);
    }
    observe(target, opts) {
      this.observed.push({ target, opts });
    }
    disconnect() {}
  }
  MockMutationObserver.instances = instances;
  return MockMutationObserver;
}
"""

COMPOSE_TEST = DOM_SHIM + r"""
const source = read('phone-compose.js');

// Static hygiene
assert.match(source, /'use strict';/);
assert.doesNotMatch(source, /\binnerHTML\b|\bouterHTML\b|\binsertAdjacentHTML\b/);
assert.doesNotMatch(source, /\brequire\b|\bmodule\.exports\b|\bprocess\./);

const document = makeDocument();
const el = (tag, id = '', className = '') => {
  const node = document.createElement(tag, id);
  if (className) node.className = className;
  return node;
};

// Build page markup matching the nodes phone-compose.js moves and reads
const models = el('button', 'models');
const modelsWord = el('span', '', 'models-word');
modelsWord.textContent = 'Models';
models.append(modelsWord);
const status = el('span', 'status');
const topbar = el('div', 'topbar');
const examples = el('button', 'examples');
const assistantToggle = el('button', 'assistant-toggle');
const analyze = el('button', 'analyze');
const tagHelper = el('button', 'tag-helper');
const expandPrompt = el('button', 'expand-prompt');
const promptToolbar = el('div', 'prompt-toolbar');
const btnTopbarMore = el('button', 'btn-topbar-more');
const checkChip = el('button', 'check-chip');
checkChip.hidden = true;
const checkSheet = el('dialog', 'check-sheet');
const modelSignOut = el('div', 'model-sign-out');
modelSignOut.hidden = true;
const signOut = el('button', 'sign-out');
const loadBtn = el('button', 'load');
loadBtn.textContent = 'Load model';
const unloadBtn = el('button', 'unload');
const pngBtn = el('button', 'png-btn');
const resetBtn = el('button', 'reset');
const promptAnalysis = el('div', 'prompt-analysis');
promptAnalysis.hidden = true;
const analysisSummary = el('div', 'analysis-summary');
const analysisStaleEl = el('span', 'analysis-stale');
analysisStaleEl.textContent = 'prompt changed';

const secFindings = el('section', '', 'analysis-section');
const hFindings = el('h3');
hFindings.append(document.createTextNode('Findings'));
const analysisFindings = el('div', 'analysis-findings');
secFindings.append(hFindings, analysisFindings);

const secNotes = el('section', '', 'analysis-section');
const hNotes = el('h3');
hNotes.append(document.createTextNode('Notes'));
const notesBody = el('div'); // no id initially -> should get auto id
secNotes.append(hNotes, notesBody);
promptAnalysis.append(secFindings, secNotes);

const sizeField = el('div', '', 'field');
const sizeCaption = el('div', '', 'caption');
const presets = el('div', 'presets');
const ASPECTS = ['1:1', '3:4', '4:3', '2:3', '3:2', '9:16', '16:9'];
const TIERS = ['0.5', '1', '1.5', '2'];
const SIZES = {
  '1:1': { '0.5': [704, 704], '1': [1024, 1024], '1.5': [1216, 1216], '2': [1408, 1408] },
  '3:4': { '0.5': [608, 832], '1': [896, 1152], '1.5': [1056, 1408], '2': [1216, 1600] },
  '4:3': { '0.5': [832, 608], '1': [1152, 896], '1.5': [1408, 1056], '2': [1600, 1216] },
  '2:3': { '0.5': [576, 864], '1': [832, 1216], '1.5': [1024, 1536], '2': [1152, 1728] },
  '3:2': { '0.5': [864, 576], '1': [1216, 832], '1.5': [1536, 1024], '2': [1728, 1152] },
  '9:16': { '0.5': [512, 960], '1': [768, 1344], '1.5': [896, 1600], '2': [1024, 1856] },
  '16:9': { '0.5': [960, 512], '1': [1344, 768], '1.5': [1600, 896], '2': [1856, 1024] },
};
for (const a of ASPECTS) {
  const b = el('button');
  b.title = `Preset ${a}`;
  presets.append(b);
}
const tiers = el('div', 'tiers');
for (const t of TIERS) {
  const b = el('button');
  b.title = `Tier ${t} MP`;
  tiers.append(b);
}
sizeField.append(sizeCaption, presets, tiers);

const widthInput = el('input', 'width');
widthInput.value = '1024';
const heightInput = el('input', 'height');
heightInput.value = '1024';
const sizeHint = el('div', 'size-hint');
const customSize = el('details', 'custom-size');

// Attach to document.body
topbar.append(models, status, examples, assistantToggle, analyze, tagHelper, expandPrompt, btnTopbarMore);
document.body.append(
  topbar,
  promptToolbar,
  checkChip,
  checkSheet,
  modelSignOut,
  signOut,
  loadBtn,
  unloadBtn,
  pngBtn,
  resetBtn,
  promptAnalysis,
  sizeField,
  widthInput,
  heightInput,
  sizeHint,
  customSize,
);
modelSignOut.append(signOut);

const phoneHomes = new Map();
const calls = [];
let phone = true;
let guidedFn = () => true;
let lastMenu = null;
let analysisResult = null;
let analysisStale = false;
let activeAspects = [...ASPECTS];

const MockMO = makeMutationObserverClass();

const sandbox = vm.createContext({
  console,
  document,
  window: document.defaultView,
  Element: MockElement,
  MutationObserver: MockMO,
  $: (id) => document.getElementById(id),
  els: {
    models,
    assistantToggle,
    analyze,
    tagHelper,
    expandPrompt,
    promptAnalysis,
    analysisSummary,
    analysisFindings,
    analysisStale: analysisStaleEl,
    load: loadBtn,
    unload: unloadBtn,
    pngButton: pngBtn,
    reset: resetBtn,
    signOut,
    presets,
    tiers,
    width: widthInput,
    height: heightInput,
    sizeHint,
    customSize,
  },
  phoneHomes,
  isPhone: () => phone,
  phoneMove(node, host, before = null) {
    const focused = document.activeElement;
    const inside = node.contains(focused);
    host.insertBefore(node, before);
    if (inside && focused.isConnected && focused !== document.activeElement) focused.focus({ preventScroll: true });
  },
  phoneHome(node) {
    const mark = phoneHomes.get(node);
    if (mark && mark.nextSibling !== node) mark.parentNode.insertBefore(node, mark.nextSibling);
  },
  placeTagValidation() { calls.push('placeTagValidation'); },
  dismissAnalysis() { calls.push('dismissAnalysis'); promptAnalysis.hidden = true; },
  closeAnalysis() { calls.push('closeAnalysis'); promptAnalysis.hidden = true; },
  renderAnalysis(force) { calls.push(['renderAnalysis', force]); },
  sayAtGenerate() { calls.push('sayAtGenerate'); },
  openSetups() { calls.push('openSetups'); },
  openSnippets() { calls.push('openSnippets'); },
  openMoreSheet() { calls.push('openMoreSheet'); },
  revealInMoreSheet(target) { calls.push(['revealInMoreSheet', target.id]); },
  buttonItem(label, own) {
    if (!own || own.hidden) return null;
    return { label, held: own.getAttribute('aria-disabled') === 'true', title: own.title, run: () => own.click() };
  },
  dangerItem(item) { return item ? { ...item, danger: true } : item; },
  showContextMenu(items, title, anchor, left, bottom, byKey) {
    lastMenu = { items, title, anchor, left, bottom, byKey };
  },
  plural: (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`,
  get analysisResult() { return analysisResult; },
  get analysisStale() { return analysisStale; },
  get ASPECTS() { return activeAspects; },
  TIERS,
  SIZES,
  pickedTier: '1',
  pickedAspect: '1:1',
  oppositeAspect(a) {
    const [w, h] = a.split(':');
    const opp = `${h}:${w}`;
    return opp !== a && activeAspects.includes(opp) ? opp : null;
  },
  presetIsInGuide: (a, t) => guidedFn(a, t),
  sizePresetMatch(w = +widthInput.value, h = +heightInput.value) {
    for (const a of activeAspects) {
      for (const t of TIERS) {
        if (SIZES[a][t][0] === w && SIZES[a][t][1] === h) return [a, t];
      }
    }
    return undefined;
  },
});

// Before initPhoneCompose: placePhoneSize must be a safe no-op.
new vm.Script(source, { filename: 'phone-compose.js' }).runInContext(sandbox);
sandbox.placePhoneSize(true);
sandbox.syncPhoneSize();

// 1. initPhoneCompose registers home markers, chip, folds, listeners, observer.
sandbox.initPhoneCompose();
assert.equal(phoneHomes.size, 6);
assert.equal(checkChip.querySelector('.check-chip-name').textContent, 'Check:');
assert.ok(checkChip.querySelector('.check-chip-words'));
assert.equal(MockMO.instances.length, 1);
assert.equal(MockMO.instances[0].observed.length, 2);
assert.deepEqual([...MockMO.instances[0].observed[0].opts.attributeFilter], ['hidden', 'class']);

// Check folds initialized: Findings open, Notes closed with auto-assigned id.
const folds = new vm.Script('phoneCheckFolds').runInContext(sandbox);
assert.equal(folds.length, 2);
assert.equal(folds[0].open, true);
assert.equal(folds[1].open, false);
assert.equal(folds[0].button.getAttribute('aria-controls'), 'analysis-findings');
assert.equal(notesBody.id, 'phone-check-content-2-1');
assert.equal(folds[1].button.getAttribute('aria-controls'), 'phone-check-content-2-1');

// 2. syncPhoneCompose: phone -> moves nodes, dismisses open analysis, folds check headings, places size UI.
promptAnalysis.hidden = false;
calls.length = 0;
sandbox.syncPhoneCompose();
assert.equal(status.parentNode, models);
assert.equal(status.nextSibling, modelsWord);
for (const n of [examples, assistantToggle, analyze, tagHelper, expandPrompt]) {
  assert.equal(n.parentNode, promptToolbar);
}
assert.ok(calls.includes('dismissAnalysis'));
assert.ok(calls.includes('placeTagValidation'));
assert.equal(folds[0].button.parentNode, hFindings);
assert.equal(folds[0].button.getAttribute('aria-expanded'), 'true');
assert.equal(secFindings.getAttribute('data-check-collapsed'), null);
assert.equal(folds[1].button.getAttribute('aria-expanded'), 'false');
assert.equal(secNotes.getAttribute('data-check-collapsed'), '');
assert.equal(sizeField.children[1].id, 'phone-size-chip');
assert.equal(sizeField.children[2].className, 'phone-shape');

// Clicking second fold toggles open; leaving and re-entering phone preserves user's fold choice.
folds[1].button.click();
assert.equal(folds[1].open, true);
assert.equal(folds[1].button.getAttribute('aria-expanded'), 'true');
assert.equal(secNotes.getAttribute('data-check-collapsed'), null);

// Already hidden analysis does not trigger dismissAnalysis again.
calls.length = 0;
sandbox.syncPhoneCompose();
assert.ok(!calls.includes('dismissAnalysis'));

// 3. syncPhoneCompose: desktop -> closes open sheet, restores nodes home, removes folds & size UI.
checkSheet.showModal();
phone = false;
sandbox.syncPhoneCompose();
assert.equal(checkSheet.open, false);
assert.equal(checkSheet.closeCount, 1);
assert.equal(status.parentNode, topbar);
assert.equal(examples.parentNode, topbar);
assert.equal(expandPrompt.parentNode, topbar);
assert.equal(secNotes.getAttribute('data-check-collapsed'), null);
assert.equal(folds[1].button.parentNode, null);
assert.equal(hNotes.textContent, 'Notes');
assert.equal(sizeField.querySelector('#phone-size-chip'), null);
assert.equal(sizeField.querySelector('.phone-shape'), null);

// Re-entering phone preserves toggled fold state.
phone = true;
sandbox.syncPhoneCompose();
assert.equal(folds[1].button.getAttribute('aria-expanded'), 'true');
assert.equal(secNotes.getAttribute('data-check-collapsed'), null);

// 4. openTopbarMenu: Sign out omitted when hidden, included when shown; byKey & dangerItem & click actions.
btnTopbarMore._rect = { left: 100, bottom: 48 };
sandbox.openTopbarMenu({ detail: 0 });
assert.equal(lastMenu.title, 'More');
assert.equal(lastMenu.byKey, true);
assert.equal(lastMenu.left, 100);
assert.equal(lastMenu.bottom, 48);
assert.ok(!lastMenu.items.some((i) => i && i.label === 'Sign out'));
assert.equal(lastMenu.items.at(-1).label, 'Reset');
assert.equal(lastMenu.items.at(-1).danger, true);

// Pressing Load clicks own button and calls sayAtGenerate.
calls.length = 0;
lastMenu.items[0].run();
assert.equal(loadBtn.clickCount, 1);
assert.ok(calls.includes('sayAtGenerate'));
lastMenu.items.find((i) => i && i.label === 'Saved setups…').run();
lastMenu.items.find((i) => i && i.label === 'Personal snippets…').run();
assert.ok(calls.includes('openSetups'));
assert.ok(calls.includes('openSnippets'));

// With Sign out visible and pointer click (detail === 1).
modelSignOut.hidden = false;
sandbox.openTopbarMenu({ detail: 1 });
assert.equal(lastMenu.byKey, false);
assert.ok(lastMenu.items.some((i) => i && i.label === 'Sign out'));
// Hidden Unload is filtered out cleanly (null allowed as separator; no false).
assert.ok(!lastMenu.items.includes(false));

// 5. syncPhoneCheck, checkSheetClosed, leavePhoneCheck.
checkSheet.showModalCount = 0;
checkSheet.append(promptAnalysis);
promptAnalysis.hidden = false;
checkSheet.open = false;
sandbox.syncPhoneCheck();
assert.equal(checkSheet.open, true);
assert.equal(checkSheet.showModalCount, 1);
// Calling again with same state is a no-op.
sandbox.syncPhoneCheck();
assert.equal(checkSheet.showModalCount, 1);
// Hiding promptAnalysis closes open sheet.
promptAnalysis.hidden = true;
sandbox.syncPhoneCheck();
assert.equal(checkSheet.open, false);

// checkSheetClosed off phone does nothing.
phone = false;
promptAnalysis.hidden = false;
calls.length = 0;
sandbox.checkSheetClosed();
assert.equal(calls.length, 0);

// checkSheetClosed on phone while analysis still shown calls closeAnalysis.
phone = true;
sandbox.checkSheetClosed();
assert.ok(calls.includes('closeAnalysis'));
assert.equal(promptAnalysis.hidden, true);

// checkSheetClosed restores focus to analyze when focus dropped to body
// (already happened once when syncPhoneCheck() closed the sheet above).
assert.equal(analyze.focusCalls.length, 1);
analyze.focusCalls.length = 0;
document.activeElement = document.body;
sandbox.checkSheetClosed();
assert.equal(analyze.focusCalls.length, 1);
assert.deepEqual({ ...analyze.focusCalls[0] }, { preventScroll: true });

// Does not steal focus from another element.
const otherEl = el('button', 'other');
document.activeElement = otherEl;
sandbox.checkSheetClosed();
assert.equal(analyze.focusCalls.length, 1);

// MutationObserver callback wired to syncPhoneCheck.
promptAnalysis.hidden = false;
MockMO.instances[0].cb();
assert.equal(checkSheet.open, true);

// leavePhoneCheck dismisses and closes only while phone & sheet open.
calls.length = 0;
sandbox.leavePhoneCheck();
assert.ok(calls.includes('dismissAnalysis'));
assert.equal(checkSheet.open, false);
calls.length = 0;
sandbox.leavePhoneCheck();
assert.equal(calls.length, 0);

// 6. syncCheckChip & pressCheckChip.
sandbox.pressCheckChip();
assert.ok(!calls.some((c) => Array.isArray(c) && c[0] === 'renderAnalysis'));

analysisResult = { body: { findings: [] } };
promptAnalysis.hidden = true;
sandbox.syncCheckChip();
assert.equal(checkChip.hidden, false);
const chipWords = checkChip.querySelector('.check-chip-words');
assert.equal(chipWords.textContent, 'nothing flagged');
assert.equal(checkChip.classList.contains('warn'), false);
assert.equal(checkChip.getAttribute('aria-label'), 'Prompt check: nothing flagged. Show it again');

// Idempotent: re-sync does not rewrite unchanged textContent.
const writesBefore = chipWords._textWrites;
sandbox.syncCheckChip();
assert.equal(chipWords._textWrites, writesBefore);

// 1 info finding -> singular, no warn.
analysisResult = { body: { findings: [{ severity: 'info' }] } };
sandbox.syncCheckChip();
assert.equal(chipWords.textContent, '1 finding');
assert.equal(checkChip.classList.contains('warn'), false);

// 3 findings with warning + stale flag.
analysisResult = { body: { findings: [{ severity: 'info' }, { severity: 'warn' }, { severity: 'info' }] } };
analysisStale = true;
sandbox.syncCheckChip();
assert.equal(chipWords.textContent, '3 findings · prompt changed');
assert.equal(checkChip.classList.contains('warn'), true);
assert.equal(checkChip.getAttribute('aria-label'), 'Prompt check: 3 findings · prompt changed. Show it again');

// Hidden when promptAnalysis is visible.
promptAnalysis.hidden = false;
sandbox.syncCheckChip();
assert.equal(checkChip.hidden, true);
promptAnalysis.hidden = true;

// Clicking chip calls renderAnalysis(true).
checkChip.click();
assert.deepEqual(calls.find((c) => Array.isArray(c) && c[0] === 'renderAnalysis'), ['renderAnalysis', true]);

// 7. Shape & Size pure helpers and DOM syncing.
assert.equal(sandbox.aspectShape('1:1'), 'square');
assert.equal(sandbox.aspectShape('3:4'), 'portrait');
assert.equal(sandbox.aspectShape('16:9'), 'landscape');
assert.equal(sandbox.shapeAspect('square'), '1:1');

// Prefer first guided ratio in PORTRAIT_FIRST / inverse order.
guidedFn = (a) => a === '9:16' || a === '16:9';
assert.equal(sandbox.shapeAspect('portrait'), '9:16');
assert.equal(sandbox.shapeAspect('landscape'), '16:9');
guidedFn = () => true;

// Preset square size: pressed, no opens / aria-haspopup.
widthInput.value = '1024';
heightInput.value = '1024';
sandbox.syncPhoneSize();
const shapeEl = sizeField.querySelector('.phone-shape');
const chipEl = sizeField.querySelector('#phone-size-chip');
const sqBtn = shapeEl.querySelector('[data-shape="square"]');
const poBtn = shapeEl.querySelector('[data-shape="portrait"]');
const laBtn = shapeEl.querySelector('[data-shape="landscape"]');
assert.equal(sqBtn.getAttribute('aria-pressed'), 'true');
assert.equal(sqBtn.classList.contains('opens'), false);
assert.equal(sqBtn.getAttribute('aria-haspopup'), null);
assert.equal(chipEl.querySelector('.size-chip-mp').textContent, '1 MP');
assert.equal(chipEl.querySelector('.size-chip-px').textContent, '1024 × 1024');
assert.equal(chipEl.classList.contains('warn'), false);

// Pressing already-pressed square does not open a menu.
lastMenu = null;
sqBtn.dispatchEvent({ type: 'click', target: sqBtn, detail: 1 });
assert.equal(lastMenu, null);

// Pressing unpressed portrait clicks 3:4 preset (index 1).
const p34Btn = presets.querySelectorAll('button')[1];
poBtn.dispatchEvent({ type: 'click', target: poBtn, detail: 1 });
assert.equal(p34Btn.clickCount, 1);

// Sync to portrait preset 2:3 (832 x 1216) with partial guide marks.
guidedFn = (a, t) => (a === '2:3' && t === '1') || a === '1:1';
widthInput.value = '832';
heightInput.value = '1216';
sandbox.syncPhoneSize();
assert.equal(poBtn.getAttribute('aria-pressed'), 'true');
assert.equal(poBtn.classList.contains('opens'), true);
assert.equal(poBtn.getAttribute('aria-haspopup'), 'menu');
assert.equal(poBtn.classList.contains('recommended'), true);
assert.equal(poBtn.querySelector('.shape-ratio').textContent, '2:3');
assert.equal(sandbox.shapeAspect('portrait'), '2:3'); // remembered!

// Removing kept aspect from ASPECTS falls back cleanly to order.
activeAspects = ['1:1', '3:4', '4:3'];
assert.equal(sandbox.shapeAspect('portrait'), '3:4');
activeAspects = [...ASPECTS];

// Pressing already-pressed portrait opens menu with portrait ratios.
poBtn.dispatchEvent({ type: 'click', target: poBtn, detail: 0 });
assert.equal(lastMenu.title, 'Portrait ratios');
assert.equal(lastMenu.byKey, true);
assert.equal(lastMenu.items[0].heading, 'Portrait at 1 MP');
const item23 = lastMenu.items.find((i) => i.label && i.label.startsWith('2:3'));
assert.equal(item23.checked, true);
assert.ok(item23.label.includes('· recommended'));
item23.run();
assert.equal(presets.querySelectorAll('button')[3].clickCount, 1);

// Pressing size chip opens tiers menu + Custom dimensions….
guidedFn = (a, t) => t === '1';
chipEl.dispatchEvent({ type: 'click', target: chipEl, detail: 1 });
assert.equal(lastMenu.title, 'Size');
assert.equal(lastMenu.items[0].heading, 'Size at 2:3');
const t1 = lastMenu.items.find((i) => i.label && i.label.startsWith('1 MP'));
assert.equal(t1.checked, true);
assert.ok(t1.label.includes('· recommended'));
t1.run();
assert.equal(tiers.children[1].clickCount, 1);
calls.length = 0;
lastMenu.items.find((i) => i && i.label === 'Custom dimensions…').run();
assert.equal(customSize.open, true);
assert.ok(calls.includes('openMoreSheet'));
assert.deepEqual(calls.find((c) => Array.isArray(c) && c[0] === 'revealInMoreSheet'), ['revealInMoreSheet', 'custom-size']);

// Custom non-preset size (900 x 1200 -> 1.1 MP, portrait custom) & warn class.
sizeHint.classList.add('warn');
widthInput.value = '900';
heightInput.value = '1200';
sandbox.syncPhoneSize();
assert.equal(poBtn.querySelector('.shape-ratio').textContent, 'custom');
assert.equal(chipEl.querySelector('.size-chip-mp').textContent, '1.1 MP');
assert.equal(chipEl.querySelector('.size-chip-px').textContent, '900 × 1200');
assert.equal(chipEl.classList.contains('warn'), true);

// Invalid size (0 x 0) -> no shape pressed, px asks to check width and height.
widthInput.value = '0';
heightInput.value = '0';
sandbox.syncPhoneSize();
assert.equal(sqBtn.getAttribute('aria-pressed'), 'false');
assert.equal(poBtn.getAttribute('aria-pressed'), 'false');
assert.equal(laBtn.getAttribute('aria-pressed'), 'false');
assert.equal(poBtn.getAttribute('aria-haspopup'), null);
assert.equal(chipEl.querySelector('.size-chip-px').textContent, 'check width and height');

console.log('passed');
"""

SELECT_TEST = DOM_SHIM + r"""
const source = read('phone-select.js');

// Static hygiene
assert.match(source, /'use strict';/);
assert.doesNotMatch(source, /\binnerHTML\b|\bouterHTML\b|\binsertAdjacentHTML\b/);
assert.doesNotMatch(source, /\brequire\b|\bmodule\.exports\b|\bprocess\./);

const document = makeDocument();
const el = (tag, id = '', className = '') => {
  const node = document.createElement(tag, id);
  if (className) node.className = className;
  return node;
};

const bar = el('div', 'phone-select-bar');
bar.hidden = true;
const barHead = el('div', 'select-bar-head');
const selectDone = el('button', 'select-done');
const selectAll = el('button', 'select-all');
barHead.append(selectDone, selectAll);
const barActs = el('div', 'select-bar-acts');
const selectStar = el('button', 'select-star');
const starSvg = el('svg');
const starUse = el('use');
starSvg.append(starUse);
const starWord = el('span', '', 'select-act-word');
selectStar.append(starSvg, starWord);
const selectBin = el('button', 'select-bin');
const binWord = el('span', '', 'select-act-word');
selectBin.append(binWord);
const selectMore = el('button', 'select-more');
barActs.append(selectStar, selectBin, selectMore);
bar.append(barHead, barActs);

// Picked menu items
const pickedMenu = el('div', 'picked-menu');
const itemStar = el('button');
itemStar.dataset.picked = 'star';
itemStar.setAttribute('aria-disabled', 'true');
itemStar.title = 'Pick images first';
const itemUnstar = el('button');
itemUnstar.dataset.picked = 'unstar';
itemUnstar.setAttribute('aria-disabled', 'false');
itemUnstar.title = 'Remove stars';
const itemBin = el('button');
itemBin.dataset.picked = 'bin';
itemBin.setAttribute('aria-disabled', 'false');
itemBin.title = 'Move to recycle bin';
pickedMenu.append(itemStar, itemUnstar, itemBin);

// Gallery ⋯ sheet groups and moved nodes
const filterSheet = el('dialog', 'gallery-filter-sheet');
const moreSheet = el('dialog', 'gallery-more-sheet');
const morePicks = el('div', 'gallery-more-picks');
const moreAct = el('div', 'gallery-more-act');
const moreBin = el('div', 'gallery-more-bin');
const selectCount = el('span', 'select-count');
const selectClear = el('button', 'select-clear');
const picked = el('div', 'picked');
const rerender = el('button', 'rerender');
const swap = el('button', 'swap');
const refineBatch = el('button', 'refine-batch');
const moreSeeds = el('button', 'more-seeds');
const restorePicked = el('button', 'restore-picked');
const purgePicked = el('button', 'purge-picked');
const binAge = el('select', 'bin-age');
const emptyBin = el('button', 'empty-bin');

morePicks.append(selectCount, selectClear, picked);
moreAct.append(rerender, swap, refineBatch, moreSeeds);
moreBin.append(restorePicked, purgePicked, binAge, emptyBin);
moreSheet.append(morePicks, moreAct, moreBin);

const selectBtn = el('button', 'select-btn');
const galleryError = el('div', 'gallery-error');
galleryError.hidden = true;
const galleryHead = el('div', 'gallery-head');
galleryHead.append(galleryError, selectBtn);

document.body.append(bar, pickedMenu, filterSheet, moreSheet, galleryHead);

const calls = [];
let phone = true;
let selectMode = false;
let sheetMode = false;
let binMode = false;
let phoneView = 'gallery';
let selectShown = true;
let records = [];
let microtasks = [];

const MockMO = makeMutationObserverClass();

const sandbox = vm.createContext({
  console,
  document,
  window: document.defaultView,
  Element: MockElement,
  MutationObserver: MockMO,
  queueMicrotask: (fn) => microtasks.push(fn),
  $: (id) => document.getElementById(id),
  els: {
    select: selectBtn,
    selectCount,
    selectClear,
    refineBatch,
    moreSeeds,
    swap,
    restorePicked,
    purgePicked,
    pickedMenu,
    galleryError,
  },
  isPhone: () => phone,
  get selectMode() { return selectMode; },
  get sheetMode() { return sheetMode; },
  get binMode() { return binMode; },
  get phoneView() { return phoneView; },
  isShown: () => selectShown,
  phoneMove(node, host, before = null) {
    if (node.parentNode === host && (before ? node.nextSibling === before : true)) return;
    host.insertBefore(node, before);
  },
  galleryMorePlaces: () => [
    ['gallery-more-picks', [selectCount, selectClear, picked]],
    ['gallery-more-act', [rerender, swap, refineBatch, moreSeeds]],
    ['gallery-more-bin', [restorePicked, purgePicked, binAge, emptyBin]],
  ],
  selectedRecords: () => records,
  placeGalleryLine() {
    calls.push('placeGalleryLine');
    if (phone && !bar.hidden) bar.insertBefore(galleryError, barHead);
    else galleryHead.insertBefore(galleryError, selectBtn);
  },
  showError(msg, _warn, opts) {
    calls.push(['showError', msg, opts]);
    galleryError.textContent = msg;
    galleryError.hidden = !msg;
  },
  setSelectMode(on) { calls.push(['setSelectMode', on]); selectMode = on; },
  pickLoadedCards() { calls.push('pickLoadedCards'); },
  pickedChoose(node) { calls.push(['pickedChoose', node?.dataset?.picked ?? null]); },
  openGallerySheet(sheet) { calls.push(['openGallerySheet', sheet.id]); },
});

new vm.Script(
  source + '\nthis.phoneSelecting = phoneSelecting;\nthis.selectBarHolds = selectBarHolds;',
  { filename: 'phone-select.js' },
).runInContext(sandbox);

// 1. Before initPhoneSelect: syncPhoneSelectBar is a no-op.
selectMode = true;
sandbox.syncPhoneSelectBar();
assert.equal(bar.hidden, true);
assert.equal('selecting' in document.body.dataset, false);

// 2. phoneSelecting & selectBarHolds truth table.
assert.equal(sandbox.phoneSelecting(), true);
assert.equal(sandbox.selectBarHolds().size, 5);
binMode = true;
assert.equal(sandbox.selectBarHolds().size, 4);
assert.ok(sandbox.selectBarHolds().has(restorePicked));
assert.ok(sandbox.selectBarHolds().has(purgePicked));
assert.ok(!sandbox.selectBarHolds().has(refineBatch));
binMode = false;

sheetMode = true;
assert.equal(sandbox.phoneSelecting(), false);
assert.equal(sandbox.selectBarHolds().size, 0);
sheetMode = false;
phoneView = 'create';
assert.equal(sandbox.phoneSelecting(), false);
phoneView = 'gallery';
phone = false;
assert.equal(sandbox.phoneSelecting(), false);
phone = true;
selectMode = false;

// 3. initPhoneSelect wires events, window click, and MutationObserver.
sandbox.initPhoneSelect();
assert.equal(MockMO.instances.length, 1);
assert.equal(MockMO.instances[0].observed[0].target, pickedMenu);
assert.deepEqual([...MockMO.instances[0].observed[0].opts.attributeFilter], ['aria-disabled', 'title']);

// 4. Enter select mode (gallery): moves head & gallery acts, mirrors Picked items.
selectMode = true;
records = [];
sandbox.syncPhoneSelectBar();
assert.equal(bar.hidden, false);
assert.equal(document.body.dataset.selecting, '');
assert.equal(bar.getAttribute('data-bin'), null);
assert.deepEqual(barHead.children.map((n) => n.id), ['select-done', 'select-count', 'select-clear', 'select-all']);
assert.deepEqual(barActs.children.map((n) => n.id), ['select-star', 'refine-batch', 'more-seeds', 'swap', 'select-bin', 'select-more']);
assert.equal(galleryError.parentNode, bar);
assert.equal(selectStar.hidden, false);
assert.equal(selectBin.hidden, false);
assert.equal(selectMore.hidden, false);
// Empty selection -> Star held matching itemStar.
assert.equal(selectStar.dataset.pickedAct, 'star');
assert.equal(starWord.textContent, 'Star');
assert.equal(starUse.getAttribute('href'), '#ico-star');
assert.equal(selectStar.getAttribute('aria-disabled'), 'true');
assert.equal(selectStar.title, 'Pick images first');
assert.equal(selectBin.dataset.pickedAct, 'bin');
assert.equal(selectBin.getAttribute('aria-disabled'), 'false');

// Mixed favorites -> still Star.
records = [{ id: 1, favorite: true }, { id: 2, favorite: false }];
sandbox.syncSelectBarButtons();
assert.equal(selectStar.dataset.pickedAct, 'star');
assert.equal(starUse.getAttribute('href'), '#ico-star');

// All favorites -> Unstar with filled icon and unstar menu item state.
records = [{ id: 1, favorite: true }, { id: 2, favorite: true }];
sandbox.syncSelectBarButtons();
assert.equal(selectStar.dataset.pickedAct, 'unstar');
assert.equal(starWord.textContent, 'Unstar');
assert.equal(starUse.getAttribute('href'), '#ico-star-fill');
assert.equal(selectStar.getAttribute('aria-disabled'), 'false');
assert.equal(selectStar.title, 'Remove stars');

// Button clicks route through pickedChoose with current pickedAct.
calls.length = 0;
selectStar.click();
selectBin.click();
selectAll.click();
selectMore.click();
assert.deepEqual(calls, [
  ['pickedChoose', 'unstar'],
  ['pickedChoose', 'bin'],
  'pickLoadedCards',
  ['openGallerySheet', 'gallery-more-sheet'],
]);

// 5. Switch to bin mode while selecting: swaps act nodes and hides gallery-only buttons.
binMode = true;
sandbox.syncPhoneSelectBar();
assert.equal(bar.getAttribute('data-bin'), '');
assert.deepEqual(barActs.children.map((n) => n.id), ['restore-picked', 'purge-picked', 'select-star', 'select-bin', 'select-more']);
assert.deepEqual(moreAct.children.map((n) => n.id), ['rerender', 'swap', 'refine-batch', 'more-seeds']);
assert.equal(selectStar.hidden, true);
assert.equal(selectBin.hidden, true);
assert.equal(selectMore.hidden, true);

// 6. Sheet open guard: does not move nodes while gallery sheet is open.
moreSheet.open = true;
binMode = false;
sandbox.syncPhoneSelectBar();
// Act nodes stay in their pre-guard bin order while sheet is open.
assert.deepEqual(barActs.children.map((n) => n.id), ['restore-picked', 'purge-picked', 'select-star', 'select-bin', 'select-more']);
moreSheet.open = false;

// Re-sync after closing sheet restores gallery acts in bar and bin acts in sheet order.
sandbox.syncPhoneSelectBar();
assert.deepEqual(barActs.children.map((n) => n.id), ['select-star', 'refine-batch', 'more-seeds', 'swap', 'select-bin', 'select-more']);
assert.deepEqual(moreBin.children.map((n) => n.id), ['restore-picked', 'purge-picked', 'bin-age', 'empty-bin']);

// 7. Held-press error line lifecycle: clears ONLY the held-press reason when bar closes.
itemStar.setAttribute('aria-disabled', 'true');
records = [];
sandbox.syncSelectBarButtons();
galleryError.textContent = 'Pick images first.';
galleryError.hidden = false;
// Clicking disabled button in bar triggers window click -> noteSelectBarHeld records text.
selectStar.click();
// Non-element target ignored safely.
sandbox.noteSelectBarHeld({ target: {} });
// Focus inside bar restores to els.select when exiting.
document.activeElement = selectDone;
calls.length = 0;
selectDone.click(); // calls setSelectMode(false)
sandbox.syncPhoneSelectBar();
assert.equal(bar.hidden, true);
assert.equal('selecting' in document.body.dataset, false);
assert.equal(selectBtn.focusCalls.length, 1);
assert.deepEqual({ ...selectBtn.focusCalls[0] }, { preventScroll: true });
assert.equal(galleryError.parentNode, galleryHead);
assert.equal(galleryError.hidden, true);
assert.equal(galleryError.textContent, '');
// All sheet nodes restored in their exact declared order.
assert.deepEqual(morePicks.children.map((n) => n.id), ['select-count', 'select-clear', 'picked']);
assert.deepEqual(moreAct.children.map((n) => n.id), ['rerender', 'swap', 'refine-batch', 'more-seeds']);
assert.deepEqual(moreBin.children.map((n) => n.id), ['restore-picked', 'purge-picked', 'bin-age', 'empty-bin']);

// Different message (e.g. outcome) survives bar close.
selectMode = true;
sandbox.syncPhoneSelectBar();
galleryError.textContent = 'Pick images first.';
galleryError.hidden = false;
selectStar.click();
// Outcome replaces held message before leaving select mode.
galleryError.textContent = 'Restored 2 images.';
document.activeElement = document.body;
selectShown = false;
selectMode = false;
sandbox.syncPhoneSelectBar();
assert.equal(selectBtn.focusCalls.length, 1, 'must not steal focus from body');
assert.equal(galleryError.hidden, false);
assert.equal(galleryError.textContent, 'Restored 2 images.');

// 8. Off-phone sync hides bar and clears data-selecting without touching sheet nodes.
selectMode = true;
phone = false;
sandbox.syncPhoneSelectBar();
assert.equal(bar.hidden, true);
assert.equal('selecting' in document.body.dataset, false);
assert.deepEqual(morePicks.children.map((n) => n.id), ['select-count', 'select-clear', 'picked']);
phone = true;

// 9. queueSelectBarSync coalesces microtasks and skips stale sync when bar is down.
selectMode = true;
sandbox.syncPhoneSelectBar();
microtasks = [];
itemBin.setAttribute('aria-disabled', 'true');
itemBin.title = 'Bin busy';
sandbox.queueSelectBarSync();
sandbox.queueSelectBarSync();
assert.equal(microtasks.length, 1);
microtasks.shift()();
assert.equal(selectBin.getAttribute('aria-disabled'), 'true');
assert.equal(selectBin.title, 'Bin busy');

// Stale guard: if phoneSelecting becomes false before flush, buttons are untouched.
itemBin.setAttribute('aria-disabled', 'false');
itemBin.title = 'Move to recycle bin';
MockMO.instances[0].cb();
assert.equal(microtasks.length, 1);
selectMode = false;
microtasks.shift()();
assert.equal(selectBin.getAttribute('aria-disabled'), 'true', 'stale queued sync must not run');

// 10. placeInGallerySheet preserves order even when returning nodes out of order, ignores unknown nodes.
moreAct.insertBefore(rerender, null);
swap.remove();
refineBatch.remove();
moreSeeds.remove();
sandbox.placeInGallerySheet(moreSeeds);
sandbox.placeInGallerySheet(rerender); // already in host -> no-op
sandbox.placeInGallerySheet(swap);
sandbox.placeInGallerySheet(refineBatch);
sandbox.placeInGallerySheet(el('div', 'unknown'));
assert.deepEqual(moreAct.children.map((n) => n.id), ['rerender', 'swap', 'refine-batch', 'more-seeds']);

console.log('passed');
"""


def _run_node(tmp_path: Path, name: str, script_source: str) -> None:
    node = shutil.which("node")
    assert node is not None, "Node is required for the phone UI frontend checks"
    script = tmp_path / name
    script.write_text(script_source, encoding="utf-8")
    done = subprocess.run(
        [node, str(script), str(ROOT)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
    )
    assert done.returncode == 0, f"stdout:\n{done.stdout}\nstderr:\n{done.stderr}"
    assert done.stdout.strip() == "passed"


def test_phone_compose_ui(tmp_path: Path) -> None:
    _run_node(tmp_path, "phone_compose.cjs", COMPOSE_TEST)


def test_phone_select_ui(tmp_path: Path) -> None:
    _run_node(tmp_path, "phone_select.cjs", SELECT_TEST)
