"""Tests for blind-compare, lightbox-compare, lightbox-gestures, sheet-render,
sheet-zoom, and sheet-export classic scripts (web/scripts/*.js).

Loads each real script directly into a Node vm context with minimal DOM/fetch
shims and the real shared helper scripts (page-helpers.js, sheet.js,
lightbox-cfg.js) where needed. No browser, GPU, or server required.
"""
from __future__ import annotations

from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _run_node(tmp_path: Path, name: str, script: str) -> None:
    node = shutil.which("node")
    assert node is not None, "Node is required for frontend JS checks"
    path = tmp_path / name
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
    assert done.stdout.strip().endswith("passed"), f"stdout:\n{done.stdout}\nstderr:\n{done.stderr}"


_DOM_PREAMBLE = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = process.argv[2];
const readScript = (name) =>
  fs.readFileSync(path.join(root, 'web', 'scripts', name), 'utf8').replace(/\r\n/g, '\n');
const norm = (v) => JSON.parse(JSON.stringify(v));

class MockClassList {
  constructor() { this._set = new Set(); }
  add(...names) { for (const n of names) if (n) this._set.add(n); }
  remove(...names) { for (const n of names) this._set.delete(n); }
  contains(n) { return this._set.has(n); }
  toggle(n, force) {
    if (force === undefined) {
      if (this._set.has(n)) { this._set.delete(n); return false; }
      this._set.add(n); return true;
    }
    if (force) { this._set.add(n); return true; }
    this._set.delete(n); return false;
  }
}

class MockStyle {
  constructor() { this._props = new Map(); }
  setProperty(k, v) { this._props.set(k, String(v)); }
  getPropertyValue(k) { return this._props.get(k) ?? ''; }
  removeProperty(k) { this._props.delete(k); }
}

class MockEl {
  constructor(tag = 'div', id = '') {
    this.tagName = String(tag).toUpperCase();
    this.id = id;
    this.className = '';
    this.classList = new MockClassList();
    this.style = new MockStyle();
    this.dataset = {};
    this.attrs = {};
    this.children = [];
    this.parentElement = null;
    this.hidden = false;
    this.open = false;
    this.disabled = false;
    this.value = '';
    this.title = '';
    this.tabIndex = 0;
    this.type = '';
    this.src = '';
    this.width = 0;
    this.height = 0;
    this.clientWidth = 800;
    this.clientHeight = 600;
    this.clientLeft = 0;
    this.clientTop = 0;
    this.scrollWidth = 800;
    this.scrollHeight = 600;
    this.scrollLeft = 0;
    this.scrollTop = 0;
    this.isConnected = true;
    this.focused = false;
    this._text = '';
    this._listeners = new Map();
    this._rect = { left: 0, top: 0, right: 100, bottom: 100, width: 100, height: 100 };
    this._doc = null;
  }
  get textContent() {
    if (this._text !== '' || !this.children.length) return this._text;
    return this.children.map((c) => c.textContent).join('');
  }
  set textContent(v) {
    this.children = [];
    this._text = String(v ?? '');
  }
  get firstChild() { return this.children[0] ?? null; }
  appendChild(child) {
    if (child && typeof child === 'object') {
      child.parentElement = this;
      this.children.push(child);
    } else if (child !== null && child !== undefined) {
      const node = new MockEl('#text');
      node._text = String(child);
      node.parentElement = this;
      this.children.push(node);
    }
    return child;
  }
  append(...items) { for (const item of items) this.appendChild(item); }
  replaceChildren(...items) {
    for (const c of this.children) c.parentElement = null;
    this.children = [];
    this._text = '';
    for (const item of items) this.appendChild(item);
  }
  setAttribute(k, v) {
    this.attrs[k] = String(v);
    if (k === 'src') this.src = String(v);
    if (k === 'srcset') this.srcset = String(v);
    if (k === 'sizes') this.sizes = String(v);
  }
  getAttribute(k) { return Object.hasOwn(this.attrs, k) ? this.attrs[k] : null; }
  hasAttribute(k) { return Object.hasOwn(this.attrs, k); }
  removeAttribute(k) {
    delete this.attrs[k];
    if (k === 'src') this.src = '';
    if (k === 'srcset') delete this.srcset;
    if (k === 'sizes') delete this.sizes;
  }
  getBoundingClientRect() { return { ...this._rect }; }
  focus() {
    this.focused = true;
    if (this._doc) this._doc.activeElement = this;
  }
  contains(other) {
    if (other === this) return true;
    return this.children.some((c) => c === other || (c.contains && c.contains(other)));
  }
  _matches(sel) {
    if (!sel) return false;
    return sel.split(',').some((raw) => {
      const s = raw.trim();
      if (!s) return false;
      const attrMatch = /^([a-z0-9_.-]*)\[([^\]=]+)(?:="([^"]*)")?\]$/i.exec(s);
      if (attrMatch) {
        const [, base, attr, val] = attrMatch;
        if (base && !this._matches(base)) return false;
        const has = attr.startsWith('data-')
          ? Object.hasOwn(this.dataset, attr.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase()))
          : this.hasAttribute(attr);
        if (!has) return false;
        if (val === undefined) return true;
        const actual = attr.startsWith('data-')
          ? String(this.dataset[attr.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase())])
          : this.getAttribute(attr);
        return actual === val;
      }
      if (s.startsWith('.')) {
        const parts = s.split('.').filter(Boolean);
        return parts.every((cls) => this.classList.contains(cls) || this.className.split(/\s+/).includes(cls));
      }
      if (s.includes('.')) {
        const [tagPart, ...clsParts] = s.split('.');
        return (!tagPart || this.tagName === tagPart.toUpperCase())
          && clsParts.every((cls) => this.classList.contains(cls) || this.className.split(/\s+/).includes(cls));
      }
      return this.tagName === s.toUpperCase();
    });
  }
  matches(sel) { return this._matches(sel); }
  closest(sel) {
    let cur = this;
    while (cur && cur.tagName !== '#DOCUMENT') {
      if (cur._matches && cur._matches(sel)) return cur;
      cur = cur.parentElement;
    }
    return null;
  }
  querySelectorAll(sel) {
    const groups = String(sel).split(',').map((s) => s.trim()).filter(Boolean);
    const matchesOne = (node, parts) => {
      if (!node._matches || !node._matches(parts.at(-1))) return false;
      if (parts.length === 1) return true;
      let cur = node.parentElement;
      let idx = parts.length - 2;
      while (cur && cur.tagName !== '#DOCUMENT') {
        if (cur._matches && cur._matches(parts[idx])) {
          idx -= 1;
          if (idx < 0) return true;
        }
        cur = cur.parentElement;
      }
      return false;
    };
    const out = [];
    const walk = (node) => {
      for (const child of node.children || []) {
        if (groups.some((g) => matchesOne(child, g.split(/\s+/)))) out.push(child);
        walk(child);
      }
    };
    walk(this);
    return out;
  }
  querySelector(sel) { return this.querySelectorAll(sel)[0] ?? null; }
  addEventListener(type, fn) {
    if (!this._listeners.has(type)) this._listeners.set(type, []);
    this._listeners.get(type).push(fn);
  }
  dispatch(type, event = {}) {
    const evt = { type, target: this, currentTarget: this, preventDefault() { this.defaultPrevented = true; }, ...event };
    for (const fn of this._listeners.get(type) ?? []) fn(evt);
    return evt;
  }
  showModal() { this.open = true; }
  close() {
    if (!this.open) return;
    this.open = false;
    this.dispatch('close');
  }
  setPointerCapture() {}
  releasePointerCapture() {}
  decode() { return Promise.resolve(); }
}

class MockOption extends MockEl {
  constructor(text, value = '', defaultSelected = false, selected = false) {
    super('option');
    this.textContent = text;
    this.value = String(value);
    this.defaultSelected = defaultSelected;
    this.selected = selected;
  }
}

function makeDoc() {
  const byId = new Map();
  const body = new MockEl('body');
  const documentElement = new MockEl('html');
  const doc = {
    body,
    documentElement,
    activeElement: body,
    _byId: byId,
    register(el) {
      el._doc = doc;
      if (el.id) byId.set(el.id, el);
      return el;
    },
    getElementById(id) {
      if (byId.has(id)) return byId.get(id);
      const find = (node) => {
        for (const child of node.children || []) {
          if (child.id === id) return child;
          const hit = find(child);
          if (hit) return hit;
        }
        return null;
      };
      for (const root of byId.values()) {
        const hit = find(root);
        if (hit) return hit;
      }
      return find(body);
    },
    createElement(tag) {
      const el = new MockEl(tag);
      el._doc = doc;
      return el;
    },
    createTextNode(text) {
      const el = new MockEl('#text');
      el._text = String(text ?? '');
      el._doc = doc;
      return el;
    },
    querySelector() { return null; },
  };
  body._doc = doc;
  documentElement._doc = doc;
  return doc;
}

function loadScripts(sandbox, names) {
  for (const name of names) {
    new vm.Script(readScript(name), { filename: name }).runInContext(sandbox);
  }
}
"""


def test_blind_compare_js(tmp_path: Path):
    script = _DOM_PREAMBLE + r"""
const doc = makeDoc();
const ids = [
  'blind-compare', 'blind-compare-review', 'blind-compare-choose',
  'blind-compare-results', 'blind-compare-votes', 'blind-compare-pair',
  'blind-compare-prev', 'blind-compare-next', 'blind-compare-unmatched',
  'blind-compare-error', 'blind-compare-status', 'blind-compare-reveal',
  'blind-compare-close', 'blind-compare-start', 'blind-compare-first',
  'blind-compare-second', 'gallery-more-sheet',
];
for (const id of ids) doc.register(new MockEl(id.includes('pair') || id.includes('first') || id.includes('second') ? 'select' : 'div', id));

const dialog = doc.getElementById('blind-compare');
dialog.tagName = 'DIALOG';
const pairSel = doc.getElementById('blind-compare-pair');
const pairWrap = new MockEl('label');
pairWrap.appendChild(pairSel);

const frame = new MockEl('div');
frame.className = 'blind-compare-images';
const stages = [0, 1].map(() => {
  const stage = new MockEl('div');
  stage.className = 'blind-compare-stage';
  stage.clientWidth = 400;
  stage.clientHeight = 400;
  const img = new MockEl('img');
  img.width = 800;
  img.height = 800;
  stage.appendChild(img);
  frame.appendChild(stage);
  return stage;
});
dialog.appendChild(frame);

const voteA = new MockEl('button'); voteA.dataset.blindVote = 'a';
const voteB = new MockEl('button'); voteB.dataset.blindVote = 'b';
const voteTie = new MockEl('button'); voteTie.dataset.blindVote = 'tie';
const votesBox = doc.getElementById('blind-compare-votes');
votesBox.append(voteA, voteB, voteTie);
dialog.appendChild(votesBox);

const zoomFit = new MockEl('button'); zoomFit.dataset.blindZoom = 'fit';
const zoom1 = new MockEl('button'); zoom1.dataset.blindZoom = 'one';
dialog.append(zoomFit, zoom1);

const pickedBtn = doc.register(new MockEl('button', 'picked-btn'));
const deferredDecodes = [];
const decodeControl = { mode: 'manual' };
for (const stage of stages) {
  const img = stage.querySelector('img');
  img.decode = () => {
    if (decodeControl.mode === 'resolve') return Promise.resolve();
    if (decodeControl.mode === 'reject') return Promise.reject(new Error('decode failed'));
    return new Promise((resolve, reject) => deferredDecodes.push({ resolve, reject }));
  };
}

let randomVal = 0.9;
let confirmAnswer = false;
let confirmPrompts = [];
let reused = [];
let opened = [];
let galleryRecords = [];
let selected = [];

const sandbox = vm.createContext({
  console,
  document: doc,
  Option: MockOption,
  ResizeObserver: class { observe() {} },
  window: { devicePixelRatio: 2 },
  Math: Object.assign(Object.create(Math), { random: () => randomVal }),
  $: (id) => doc.getElementById(id),
  els: { pickedBtn },
  galleryRecords,
  selectedRecords: () => selected,
  recordsWithId: (id) => galleryRecords.filter((r) => r.id === id),
  isPhone: () => false,
  phoneSelecting: () => false,
  closeGallerySheetFor: () => {},
  checkpointName: (id) => (id ? id.split('/').pop() : ''),
  settingsLine: (r) => `seed ${r.seed} · ${r.steps} steps · CFG ${r.guidance_scale}`,
  negativeShown: (s) => s,
  plural: (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`,
  askConfirm: async (msg) => { confirmPrompts.push(msg); return confirmAnswer; },
  openLightbox: (rec, list) => opened.push({ id: rec.id, count: list.length }),
  setFavorite: async (rec, val) => { rec.favorite = val; },
  reuse: (rec) => reused.push(rec.id),
  capturePointer: () => {},
});

loadScripts(sandbox, ['page-helpers.js', 'sheet.js', 'blind-compare.js']);

const makeRec = (over = {}) => ({
  id: 1,
  url: '/img/1.png',
  prompt: 'a red fox',
  negative_prompt: '',
  width: 512,
  height: 512,
  steps: 20,
  guidance_scale: 4,
  true_cfg: null,
  mu: null,
  lora: null,
  lora_scale: null,
  reference: null,
  strength: null,
  upscaler: null,
  crop_anchor: null,
  refine: null,
  model_id: 'org/ModelA',
  quantization: 'fp8',
  execution: 'eager',
  spatial_conditioning: null,
  seed: 42,
  favorite: false,
  ...over,
});

const bind = (s, name) => vm.runInContext(name, s);
// 1. blindSeed
assert.equal(sandbox.blindSeed({ seed_decimal: '9007199254740993', seed: 9007199254740992 }), '9007199254740993');
assert.equal(sandbox.blindSeed({ seed: 12345 }), '12345');
assert.equal(sandbox.blindSeed({ seed: 0 }), '0');
assert.equal(sandbox.blindSeed({ seed: 2 ** 53 }), null);
assert.equal(sandbox.blindSeed({ seed: null }), null);

// 2. blindSeedOrder
const sortedSeeds = ['100', '2', '10', '9', '9007199254740993', '9007199254740992'].sort(bind(sandbox, 'blindSeedOrder'));
assert.deepEqual(sortedSeeds, ['2', '9', '10', '100', '9007199254740992', '9007199254740993']);

// 3. blindVariants: exclusions, distinctness, grouping, deduplication by highest id
const v1s1Old = makeRec({ id: 1, prompt: 'prompt A', seed: 1 });
const v1s1New = makeRec({ id: 5, prompt: 'prompt A', seed: 1 });
const v1s2 = makeRec({ id: 2, prompt: 'prompt A', seed: 2 });
const v2s1 = makeRec({ id: 3, prompt: 'prompt B', seed: 1 });
const v2s2 = makeRec({ id: 4, prompt: 'prompt B', seed: 2 });

// Rejected when identical prompts and no refine/regional
assert.equal(sandbox.blindVariants([makeRec({ id: 1, seed: 1 }), makeRec({ id: 2, seed: 2 })]).length, 0);
// Rejected when any record is excluded kind
for (const flag of ['imported_name', 'edit', 'detailer', 'mask', 'outpaint', 'tiled_refine']) {
  const recs = [makeRec({ id: 1, prompt: 'A', seed: 1, [flag]: 'x' }), makeRec({ id: 2, prompt: 'B', seed: 1 })];
  assert.equal(sandbox.blindVariants(recs).length, 0, `must reject ${flag}`);
}
// Rejected when any record lacks safe seed
assert.equal(sandbox.blindVariants([
  makeRec({ id: 1, prompt: 'A', seed: 2 ** 53 }),
  makeRec({ id: 2, prompt: 'B', seed: 1 }),
]).length, 0);

// Grouped properly and keeps highest id per seed
const variants = sandbox.blindVariants([v1s1Old, v1s2, v1s1New, v2s1, v2s2]);
assert.equal(variants.length, 2);
assert.equal(variants[0].seeds.get('1').id, 5);
assert.equal(variants[0].seeds.get('2').id, 2);
assert.equal(variants[1].seeds.get('1').id, 3);

// 4. blindVariantLabel
const lbl0 = sandbox.blindVariantLabel(v1s1New, variants);
const lbl1 = sandbox.blindVariantLabel(v2s1, variants);
assert.ok(lbl0.includes('prompt A'));
assert.ok(lbl1.includes('prompt B'));
const refA = makeRec({ id: 10, refine: 1, strength: 0.2, seed: 1 });
const refB = makeRec({ id: 11, refine: 1, strength: 0.5, seed: 1 });
const refVars = sandbox.blindVariants([refA, refB]);
assert.equal(refVars.length, 2);
assert.ok(sandbox.blindVariantLabel(refA, refVars).includes('Strength 0.2 · #10'));
assert.ok(sandbox.blindVariantLabel(refB, refVars).includes('Strength 0.5 · #11'));
const verRec = makeRec({ id: 20, variables: { variant: 'original' } });
assert.ok(sandbox.blindVariantLabel(verRec, []).includes('Original'));

// 5. pickedBlindComparison
selected = [v1s1New];
assert.ok(sandbox.pickedBlindComparison().why);
selected = [v1s1New, v2s1];
assert.equal(sandbox.pickedBlindComparison().records.length, 2);
selected = [v1s1New, v1s2, makeRec({ id: 9, prompt: 'prompt A', seed: 3 })];
assert.ok(sandbox.pickedBlindComparison().why);
selected = [v1s1New, v1s2, v2s1];
assert.equal(sandbox.pickedBlindComparison().variants.length, 2);

// 6. blindPair randomization
randomVal = 0.8;
const pNormal = sandbox.blindPair(v1s1New, v2s1, '1');
assert.equal(pNormal.sides[0].variant, 0);
assert.equal(pNormal.sides[1].variant, 1);
assert.equal(pNormal.vote, null);
randomVal = 0.1;
const pFlipped = sandbox.blindPair(v1s1New, v2s1, '1');
assert.equal(pFlipped.sides[0].variant, 1);
assert.equal(pFlipped.sides[1].variant, 0);

// 7. No-leak before reveal, stale decode guard, vote/reveal flow, close cleanup
(async () => {
  sandbox.initBlindComparison();
  galleryRecords.push(v1s1New, v1s2, v2s1, v2s2);
  randomVal = 0.1; // flip sides so side A = variant 1, side B = variant 0
  const opener = doc.register(new MockEl('button', 'opener'));
  opener.focus();

  const unmatchedSeed = makeRec({ id: 99, prompt: 'prompt A', seed: 999 });
  const reviewVariants = sandbox.blindVariants([v1s1New, v1s2, unmatchedSeed, v2s1, v2s2]);
  sandbox.openBlindComparison({ variants: reviewVariants });
  assert.equal(dialog.open, true);
  assert.equal(doc.getElementById('blind-compare-results').hidden, true);
  assert.equal(doc.getElementById('blind-compare-results').children.length, 0);
  assert.equal(doc.getElementById('blind-compare-reveal').getAttribute('aria-disabled'), 'true');
  assert.equal(doc.getElementById('blind-compare-unmatched').hidden, false);
  assert.ok(doc.getElementById('blind-compare-unmatched').textContent.includes('999'));
  // Images hidden and votes disabled while decoding
  assert.equal(voteA.getAttribute('aria-disabled'), 'true');
  assert.equal(stages[0].querySelector('img').hidden, true);
  assert.ok(!doc.getElementById('blind-compare-status').textContent.includes('prompt A'));
  assert.ok(!doc.getElementById('blind-compare-status').textContent.includes('prompt B'));

  // Stale decode guard: move to pair 1 before pair 0 resolves
  const pair0Decodes = deferredDecodes.splice(0, 2);
  pairSel.value = '1';
  pairSel.onchange({ target: pairSel });
  const pair1Decodes = deferredDecodes.splice(0, 2);
  pair0Decodes[0].reject(new Error('stale error'));
  pair0Decodes[1].resolve();
  await Promise.resolve();
  await Promise.resolve();
  assert.equal(doc.getElementById('blind-compare-error').hidden, true, 'stale pair rejection must be ignored');

  // Resolve pair 1
  pair1Decodes[0].resolve();
  pair1Decodes[1].resolve();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(voteA.getAttribute('aria-disabled'), 'false');
  assert.equal(stages[0].querySelector('img').hidden, false);
  assert.equal(stages[1].querySelector('img').hidden, false);

  // Vote A on pair 1 (since flipped, variant 1 gets the win)
  voteA.onclick();
  assert.equal(voteA.getAttribute('aria-pressed'), 'true');
  assert.equal(doc.getElementById('blind-compare-reveal').getAttribute('aria-disabled'), 'false');

  // Reveal with 1 unreviewed pair asks confirm; cancel keeps hidden
  confirmAnswer = false;
  await doc.getElementById('blind-compare-reveal').onclick();
  assert.equal(confirmPrompts.length, 1);
  assert.equal(doc.getElementById('blind-compare-results').hidden, true);

  // Confirm reveal -> accurate counts accounting for reversed sides
  confirmAnswer = true;
  await doc.getElementById('blind-compare-reveal').onclick();
  assert.equal(doc.getElementById('blind-compare-votes').hidden, true);
  assert.equal(doc.getElementById('blind-compare-results').hidden, false);
  const resultText = doc.getElementById('blind-compare-results').textContent;
  assert.ok(resultText.includes('Variant 1 preferred 0'), resultText);
  assert.ok(resultText.includes('Variant 2 preferred 1'), resultText);
  assert.ok(resultText.includes('1 unreviewed'), resultText);
  assert.ok(resultText.includes('Preferred A'), resultText);

  // Close clears blindReview and strips img src, restores opener focus
  dialog.close();
  assert.equal(vm.runInContext('blindReview', sandbox), null);
  assert.equal(stages[0].querySelector('img').getAttribute('src'), null);
  assert.equal(stages[1].querySelector('img').getAttribute('src'), null);
  console.log('passed');
})().catch((err) => { console.error(err); process.exit(1); });
"""
    _run_node(tmp_path, "blind_compare.cjs", script)


def test_lightbox_compare_js(tmp_path: Path):
    script = _DOM_PREAMBLE + r"""
const doc = makeDoc();
const lbEls = {
  lightbox: doc.register(new MockEl('dialog', 'lightbox')),
  lbCompare: doc.register(new MockEl('div', 'lb-compare')),
  lbCompareOn: doc.register(new MockEl('button', 'lb-compare-on')),
  lbCompareCfg: doc.register(new MockEl('button', 'lb-compare-cfg')),
  lbCompareSteps: doc.register(new MockEl('button', 'lb-compare-steps')),
  lbCfgSteps: doc.register(new MockEl('div', 'lb-cfg-steps')),
  lbCfgLower: doc.register(new MockEl('button', 'lb-cfg-lower')),
  lbCfgHigher: doc.register(new MockEl('button', 'lb-cfg-higher')),
  lbStepsSteps: doc.register(new MockEl('div', 'lb-steps-steps')),
  lbStepsLower: doc.register(new MockEl('button', 'lb-steps-lower')),
  lbStepsHigher: doc.register(new MockEl('button', 'lb-steps-higher')),
  lbAgainst: doc.register(new MockEl('div', 'lb-against')),
  lbCompareAgainst: doc.register(new MockEl('select', 'lb-compare-against')),
  lbSwipe: doc.register(new MockEl('button', 'lb-swipe')),
  lbSideBySide: doc.register(new MockEl('button', 'lb-side')),
  lbKeys: doc.register(new MockEl('p', 'lb-keys')),
  lbSplit: doc.register(new MockEl('div', 'lb-split')),
  lbStage: doc.register(new MockEl('div', 'lb-stage')),
  lbSrcImg: doc.register(new MockEl('img', 'lb-src-img')),
  lbTagSrc: doc.register(new MockEl('span', 'lb-tag-src')),
  lbTagPass: doc.register(new MockEl('span', 'lb-tag-pass')),
  lbCompareNote: doc.register(new MockEl('p', 'lb-compare-note')),
  lbError: doc.register(new MockEl('p', 'lb-error')),
};
lbEls.lightbox.open = true;
lbEls.lbStage._rect = { left: 100, top: 0, right: 500, bottom: 400, width: 400, height: 400 };
const openBtn = doc.register(new MockEl('button', 'lb-compare-open'));
const gone = new Set();
const errors = [];
const forgotten = [];
const ladderForgotten = [];
let apiImpl = async () => { throw new Error('unexpected api call'); };
let layouts = 0;
let renders = 0;

const sandbox = vm.createContext({
  console,
  document: doc,
  $: (id) => doc.getElementById(id),
  els: lbEls,
  galleryRecords: [],
  viewerRecords: [],
  sessionRecords: [],
  lbList: [],
  lbIndex: 0,
  lbDrawn: true,
  lbSources: new Map(),
  lbCompare: { id: null, mode: 'swipe', kind: 'source', source: null, ladder: [], split: 0.5, range: [0, 400] },
  lbCompareSaid: null,
  lbSidesTitle: 'Side by side',
  lbView: { scale: 1, x: 0, y: 0 },
  lbNarrow: () => false,
  isPhone: () => false,
  isGone: (id) => gone.has(id),
  imageGone: (err) => err?.status === 404,
  imageBinned: (err) => err?.code === 'binned',
  forgetImages: (ids, opts) => forgotten.push({ ids, opts }),
  forgetLadderImages: (set) => ladderForgotten.push([...set]),
  api: (url) => apiImpl(url),
  showError: (msg) => errors.push(msg),
  checkpointName: (id) => (id ? id.split('/').pop() : ''),
  tiledSourceName: (r) => `#${r.tiled_refine.source}`,
  refineKept: () => ({ x: 0, y: 0, w: 1, h: 1 }),
  goneWord: (r) => (r.refine_binned ? 'is in the recycle bin' : 'was deleted'),
  fitSize: () => (lbEls.lbCompareMode === 'side' ? [200, 200] : [400, 400]),
  clampScale: (_r, s) => Math.max(1, Math.min(8, s)),
  layoutLightbox: () => { layouts += 1; },
  renderLightbox: () => { renders += 1; },
  syncAgainst: () => {},
  syncLadderCompare: () => ({ held: 'No neighbour', steps: false, shown: true, note: '', full: '' }),
  compareLadder: () => {},
  ladderArrows: () => false,
  confirmTiledSource: async () => true,
  keyboardEventHeld: (e) => !!e.isComposing,
  keyboardCommandModifier: (e) => !!(e.ctrlKey || e.metaKey || e.altKey),
  renderPromptDiff: () => {},
});

loadScripts(sandbox, ['page-helpers.js', 'analysis-critic.js', 'sheet.js', 'lightbox-cfg.js', 'lightbox-compare.js']);

const rec = (over = {}) => ({
  id: 1,
  url: '/img/1.png',
  prompt: 'a cat',
  negative_prompt: '',
  width: 512,
  height: 512,
  steps: 20,
  guidance_scale: 3.5,
  true_cfg: null,
  mu: null,
  lora: null,
  lora_scale: null,
  reference: null,
  strength: null,
  upscaler: null,
  crop_anchor: null,
  refine: null,
  edit: null,
  tiled_refine: null,
  model_id: 'org/ModelA',
  quantization: 'fp8',
  seed: 1,
  ...over,
});

// 1. hasSourcePass
assert.equal(sandbox.hasSourcePass(null), false);
assert.equal(sandbox.hasSourcePass(rec()), false);
assert.equal(sandbox.hasSourcePass(rec({ refine: 9 })), true);
assert.equal(sandbox.hasSourcePass(rec({ edit: { source: 7, recipe: 'kontext' } })), true);
assert.equal(sandbox.hasSourcePass(rec({ tiled_refine: { source: 8, recipe: 't1' } })), true);

// 2. comparisonSourceId (precedence: edit > tiled_refine > refine)
assert.equal(sandbox.comparisonSourceId(rec({ refine: 1 })), 1);
assert.equal(sandbox.comparisonSourceId(rec({ refine: 1, tiled_refine: { source: 2 } })), 2);
assert.equal(sandbox.comparisonSourceId(rec({ refine: 1, tiled_refine: { source: 2 }, edit: { source: 3 } })), 3);
assert.equal(sandbox.comparisonSourceId(rec({ edit: { source: null } })), null);

// 3. comparisonSourceHold
assert.equal(sandbox.comparisonSourceHold(rec({ refine: 5 })), '');
assert.equal(sandbox.comparisonSourceHold(rec({ edit: { source: null } })), 'The original edit source is unresolved');
assert.ok(sandbox.comparisonSourceHold(rec({ edit: { source: 4 }, edit_missing: true, edit_binned: true })).includes('recycle bin'));
assert.ok(sandbox.comparisonSourceHold(rec({ edit: { source: 4 }, edit_missing: true, edit_binned: false })).includes('no longer matches'));
assert.equal(sandbox.comparisonSourceHold(rec({ tiled_refine: { source: null } })), 'The original Tiled Refine source is unresolved');
assert.ok(sandbox.comparisonSourceHold(rec({ tiled_refine: { source: 6 }, tiled_refine_missing: true, tiled_refine_binned: true })).includes('recycle bin'));
assert.ok(sandbox.comparisonSourceHold(rec({ refine: 7, refine_missing: true, refine_binned: false })).includes('has been deleted'));
assert.ok(sandbox.comparisonSourceHold(rec({ refine: 7, refine_missing: true, refine_binned: true })).includes('recycle bin'));

// 4. pickedPair, pickedDifferences, pickedTag
const a = rec({ id: 10, steps: 10, prompt: 'a red cat', model_id: 'org/M1' });
const b = rec({ id: 20, steps: 20, prompt: 'a blue cat', model_id: 'org/M2' });
assert.equal(sandbox.pickedPair(a), null);
vm.runInContext('lbPickedPair = [a, b];', Object.assign(sandbox, { a, b }));
assert.equal(sandbox.pickedPair(a).length, 2);
assert.equal(sandbox.pickedPair(rec({ id: 99 })), null);
gone.add(20);
assert.equal(sandbox.pickedPair(a), null, 'pickedPair must be null when partner is gone');
gone.delete(20);
const pairAB = [a, b];
const diff = sandbox.pickedDifferences(pairAB);
assert.equal(sandbox.pickedDifferences(pairAB), diff, 'pickedDifferences must cache by pair identity');
assert.ok(diff.summary.includes('#10 left, #20 right'));
assert.ok(diff.summary.includes('Steps'));
assert.ok(diff.summary.includes('Model'));
assert.ok(diff.summary.includes('Prompt:'));
const tagA = sandbox.pickedTag(a);
assert.ok(tagA.startsWith('#10 · '));
assert.ok(tagA.includes('10 steps') || tagA.includes('10'));
assert.ok(tagA.includes('Model M1'));

// 5. compareDisclosureAvailable
assert.equal(sandbox.compareDisclosureAvailable(a), true);
vm.runInContext('lbPickedPair = [];', sandbox);
assert.equal(sandbox.compareDisclosureAvailable(rec({ id: 30 })), false);
assert.equal(sandbox.compareDisclosureAvailable(rec({ id: 31, refine: 1 })), true);
assert.ok(openBtn.title !== undefined);

// 6. lbKeysLine
const lineDefault = sandbox.lbKeysLine();
assert.ok(lineDefault.includes('walk'));
assert.ok(lineDefault.includes('bin'));
assert.ok(lineDefault.includes('+\u2060/−') || lineDefault.includes('/\u2060−'));
assert.ok(!lineDefault.includes('Shift+←\u00a0→'));
const lineSwipe = sandbox.lbKeysLine({ passes: true, divider: true, binned: true });
assert.ok(lineSwipe.includes('passes'));
assert.ok(lineSwipe.includes('Shift+←\u00a0→'));
assert.ok(lineSwipe.includes('Del\u00a0delete permanently'));
assert.ok(sandbox.lbKeysLine({ along: 'CFG' }).includes('CFG'));
assert.ok(sandbox.lbKeysLine({ picked: true }).includes('picked'));

// 7. moveSplit, nudgeSplit, lbSplitKey
const pass1 = rec({ id: 101, refine: 50 });
const pass2 = rec({ id: 102, refine: 50 });
const src50 = rec({ id: 50 });
sandbox.lbList.push(src50, pass1, pass2);
sandbox.lbIndex = 1;
sandbox.lbCompare.id = 101;
sandbox.lbCompare.kind = 'source';
sandbox.lbCompare.mode = 'swipe';
sandbox.lbCompare.source = src50;
sandbox.lbCompare.split = 0.5;
sandbox.lbCompare.range = [100, 300];
lbEls.lbSplit.hidden = false;

sandbox.moveSplit(100); // clientX 100 -> stage x 0 -> clamped 0
assert.equal(sandbox.lbCompare.split, 0);
sandbox.moveSplit(300); // stage x 200 -> 0.5
assert.equal(sandbox.lbCompare.split, 0.5);
sandbox.moveSplit(999);
assert.equal(sandbox.lbCompare.split, 1);

assert.equal(sandbox.nudgeSplit(-1), true);
assert.ok(Math.abs(sandbox.lbCompare.split - 0.98) < 1e-9);
// Plain ArrowLeft yields to sibling pass stepping
let prevented = false;
sandbox.lbSplitKey({ key: 'ArrowLeft', shiftKey: false, preventDefault() { prevented = true; } });
assert.equal(prevented, false);
// Shift+ArrowLeft moves divider
sandbox.lbSplitKey({ key: 'ArrowLeft', shiftKey: true, preventDefault() { prevented = true; } });
assert.equal(prevented, true);
assert.ok(Math.abs(sandbox.lbCompare.split - 0.96) < 1e-9);
sandbox.lbSplitKey({ key: 'Home', shiftKey: false, preventDefault() {} });
assert.equal(sandbox.lbCompare.split, 0);
sandbox.lbSplitKey({ key: 'End', shiftKey: false, preventDefault() {} });
assert.equal(sandbox.lbCompare.split, 1);
sandbox.lbSplitKey({ key: 'PageDown', shiftKey: false, preventDefault() {} });
assert.ok(Math.abs(sandbox.lbCompare.split - 0.9) < 1e-9);

// 8. lbSiblingPass and stepPass
assert.equal(sandbox.lbSiblingPass(1), 2);
assert.equal(sandbox.stepPass(1), true);
assert.equal(sandbox.lbIndex, 2);
assert.equal(sandbox.lbCompare.id, 102);

// 9. stepPicked does not wrap and announces boundaries
sandbox.lbList.splice(0, sandbox.lbList.length, a, b);
vm.runInContext('lbPickedPair = [a, b]; lbIndex = 0; lbCompare.id = 10; lbCompare.kind = "picked"; lbCompare.source = b;', sandbox);
assert.equal(sandbox.stepPicked(-1), true);
assert.equal(sandbox.lbIndex, 0);
assert.ok(sandbox.lbCompareSaid.text.includes('first'));
assert.equal(sandbox.stepPicked(1), true);
assert.equal(sandbox.lbIndex, 1);
assert.equal(sandbox.lbCompare.id, 20);
assert.equal(sandbox.stepPicked(1), true);
assert.ok(sandbox.lbCompareSaid.text.includes('last'));

// 10. compareSource stale-request guard on edit re-proof & lbSourceFailed cleanup
(async () => {
  const editRec = rec({ id: 201, edit: { source: 200, recipe: 'k1', edit_source: { hash: 'abc', width: 512, height: 512, filename: 's.png' } } });
  const other = rec({ id: 202 });
  sandbox.lbList.splice(0, sandbox.lbList.length, editRec, other);
  sandbox.lbIndex = 0;
  let resolveEdit;
  apiImpl = () => new Promise((resolve) => { resolveEdit = resolve; });
  const pending = sandbox.compareSource(editRec);
  // Navigate away before re-proof responds
  sandbox.lbIndex = 1;
  resolveEdit({ ...editRec, edit_missing: true, edit_binned: true });
  assert.equal(await pending, null);
  assert.equal(editRec.edit_missing, undefined, 'stale edit proof must not mutate old record');

  // lbSourceFailed ends compare and distinguishes binned partner
  sandbox.lbIndex = 1;
  sandbox.lbCompare.id = 202;
  sandbox.lbCompare.kind = 'picked';
  sandbox.lbCompare.source = a;
  lbEls.lbSrcImg.setAttribute('src', '/img/10.png');
  apiImpl = async () => { const e = new Error('gone'); e.status = 404; e.code = 'binned'; throw e; };
  await sandbox.lbSourceFailed();
  assert.equal(sandbox.lbCompare.id, null);
  assert.equal(forgotten.length, 1);
  assert.deepEqual(norm(forgotten[0].ids), [10]);
  assert.equal(forgotten[0].opts.binned, true);
  assert.ok(sandbox.lbCompareSaid.text.includes('recycle bin'));

  // setCompare restores focus when hiding divider while focused
  sandbox.lbCompare.id = 202;
  sandbox.lbCompare.kind = 'picked';
  lbEls.lbSplit.focus();
  lbEls.lbSplit.hidden = true;
  sandbox.setCompare(null);
  assert.equal(doc.activeElement, lbEls.lbCompareCfg);
  console.log('passed');
})().catch((err) => { console.error(err); process.exit(1); });
"""
    _run_node(tmp_path, "lightbox_compare.cjs", script)


def test_lightbox_gestures_js(tmp_path: Path):
    script = _DOM_PREAMBLE + r"""
const doc = makeDoc();
const stage = doc.register(new MockEl('div', 'lb-stage'));
const split = doc.register(new MockEl('div', 'lb-split'));
const img = doc.register(new MockEl('img', 'lb-img'));
stage.appendChild(img);

const zooms = [];
const ones = [];
const steps = [];
const splits = [];
const translations = [];
const timers = new Map();
let nextTimer = 1;
let fits = 0, dismisses = 0, layouts = 0, phoneFacts = 0, phoneTaps = 0, saidZoom = 0;
let isPhoneVal = false;
let onPicVal = true;

const sandbox = vm.createContext({
  console,
  els: { lbStage: stage, lbSplit: split },
  lbView: { scale: 1, x: 0, y: 0 },
  lbCloseTimer: null,
  capturePointer: () => {},
  stagePoint: (e) => [e.clientX, e.clientY],
  zoomLightbox: (factor, x, y, say) => zooms.push({ factor, x, y, say }),
  zoomFit: () => { fits += 1; sandbox.lbView.scale = 1; },
  zoomOneToOne: (x, y) => { ones.push({ x, y }); sandbox.lbView.scale = 2; },
  onPicture: () => onPicVal,
  stepLightbox: (d) => steps.push(d),
  dismissLightbox: () => { dismisses += 1; },
  translateLightboxImage: (v) => translations.push(v),
  moveSplit: (x) => splits.push(x),
  layoutLightbox: () => { layouts += 1; },
  isPhone: () => isPhoneVal,
  setPhoneFacts: (v) => { if (v) phoneFacts += 1; },
  phoneViewerTap: () => { phoneTaps += 1; },
  sayZoom: () => { saidZoom += 1; },
  setTimeout: (fn, ms) => { const id = nextTimer++; timers.set(id, { fn, ms }); return id; },
  clearTimeout: (id) => timers.delete(id),
});

loadScripts(sandbox, ['lightbox-gestures.js']);

// 1. Wheel zoom
let prevented = false;
sandbox.lbWheel({ deltaY: -100, clientX: 50, clientY: 60, preventDefault() { prevented = true; } });
assert.equal(prevented, true);
assert.equal(zooms.length, 1);
assert.ok(zooms[0].factor > 1);
assert.equal(zooms[0].say, false);

// 2. Non-primary button ignored
sandbox.lbPointerDown({ pointerType: 'mouse', button: 2, clientX: 10, clientY: 10, timeStamp: 100, target: stage });
assert.equal(vm.runInContext('lbDrag', sandbox), null);

// 3. Stage click at fit dismisses; jitter < 4px is still a click
sandbox.lbPointerDown({ pointerType: 'mouse', button: 0, pointerId: 1, clientX: 10, clientY: 10, timeStamp: 1000, target: stage });
sandbox.lbPointerMove({ pointerType: 'mouse', pointerId: 1, clientX: 12, clientY: 11 });
assert.equal(stage.classList.contains('dragging'), false);
sandbox.lbPointerUp({ pointerType: 'mouse', pointerId: 1 });
assert.equal(dismisses, 1);

// 4. Drag >= 4px pans instead of dismissing
sandbox.lbPointerDown({ pointerType: 'mouse', button: 0, pointerId: 2, clientX: 10, clientY: 10, timeStamp: 2000, target: img });
sandbox.lbPointerMove({ pointerType: 'mouse', pointerId: 2, clientX: 25, clientY: 30 });
assert.equal(stage.classList.contains('dragging'), true);
assert.equal(sandbox.lbView.x, 15);
assert.equal(sandbox.lbView.y, 20);
assert.equal(layouts, 1);
sandbox.lbPointerUp({ pointerType: 'mouse', pointerId: 2 });
assert.equal(stage.classList.contains('dragging'), false);
assert.equal(dismisses, 1);

// 5. Stage click while zoomed in does NOT dismiss
sandbox.lbView.scale = 2;
sandbox.lbPointerDown({ pointerType: 'mouse', button: 0, pointerId: 3, clientX: 10, clientY: 10, timeStamp: 3000, target: stage });
sandbox.lbPointerUp({ pointerType: 'mouse', pointerId: 3 });
assert.equal(dismisses, 1);
sandbox.lbView.scale = 1;

// 6. Stage click shortly after arrow press does NOT dismiss or double-click 1:1
sandbox.lbArrowDown({ timeStamp: 4000 });
sandbox.lbPointerDown({ pointerType: 'mouse', button: 0, pointerId: 4, clientX: 10, clientY: 10, timeStamp: 4200, target: stage });
sandbox.lbPointerUp({ pointerType: 'mouse', pointerId: 4 });
assert.equal(dismisses, 1);
sandbox.lbDoubleClick({ timeStamp: 4250, clientX: 10, clientY: 10 });
assert.equal(ones.length, 0);

// 7. Divider drag moves split instead of panning
sandbox.lbPointerDown({ pointerType: 'mouse', button: 0, pointerId: 5, clientX: 50, clientY: 50, timeStamp: 5000, target: split });
sandbox.lbPointerMove({ pointerType: 'mouse', pointerId: 5, clientX: 120, clientY: 50 });
assert.deepEqual(norm(splits), [120]);
sandbox.lbPointerUp({ pointerType: 'mouse', pointerId: 5 });
assert.equal(dismisses, 1);

// 8. Touch horizontal swipe steps; downward closes; upward opens facts on phone only
const touchSwipe = (dx, dy, phone = false) => {
  isPhoneVal = phone;
  sandbox.lbPointerDown({ pointerType: 'touch', pointerId: 10, clientX: 100, clientY: 100, timeStamp: 6000, target: img });
  sandbox.lbPointerMove({ pointerType: 'touch', pointerId: 10, clientX: 100 + dx, clientY: 100 + dy });
  sandbox.lbPointerUp({ pointerType: 'touch', pointerId: 10, clientX: 100 + dx, clientY: 100 + dy, timeStamp: 6100 });
};
touchSwipe(-70, 5);
assert.deepEqual(norm(steps), [1]);
touchSwipe(70, 5);
assert.deepEqual(norm(steps), [1, -1]);
touchSwipe(5, 110);
assert.equal(dismisses, 2);
touchSwipe(5, -110, false);
assert.equal(phoneFacts, 0);
touchSwipe(5, -110, true);
assert.equal(phoneFacts, 1);
isPhoneVal = false;
// Short move < 8px does not swipe; diagonal fails 1.3 ratio
touchSwipe(40, 40);
assert.deepEqual(norm(steps), [1, -1]);

// 9. Pinch zoom + zero-distance guard + one-finger handoff
zooms.length = 0;
sandbox.lbPointerDown({ pointerType: 'touch', pointerId: 20, clientX: 100, clientY: 100, timeStamp: 7000, target: img });
sandbox.lbPointerDown({ pointerType: 'touch', pointerId: 21, clientX: 100, clientY: 100, timeStamp: 7010, target: img });
sandbox.lbPointerMove({ pointerType: 'touch', pointerId: 21, clientX: 200, clientY: 100 });
assert.equal(zooms.at(-1).factor, 1, 'zero initial pinch distance must pass factor 1');
sandbox.lbPointerMove({ pointerType: 'touch', pointerId: 21, clientX: 300, clientY: 100 });
assert.equal(zooms.at(-1).factor, 2);
sandbox.lbPointerUp({ pointerType: 'touch', pointerId: 21, clientX: 300, clientY: 100, timeStamp: 7050 });
assert.equal(vm.runInContext('lbPinch', sandbox), null);
assert.equal(vm.runInContext('lbDrag.moved', sandbox), true, 'remaining finger continues as moved pan');
sandbox.lbPointerUp({ pointerType: 'touch', pointerId: 20, clientX: 100, clientY: 100, timeStamp: 7100 });
// Note: sayZoom() is not called when fingers lift sequentially because lbPinch
// was already cleared when the first finger lifted (see xfail test below).

// 10. Touch double-tap toggles 1:1 and suppresses browser dblclick within 500ms
sandbox.lbPointerDown({ pointerType: 'touch', pointerId: 30, clientX: 50, clientY: 50, timeStamp: 8000, target: img });
sandbox.lbPointerUp({ pointerType: 'touch', pointerId: 30, clientX: 50, clientY: 50, timeStamp: 8010 });
sandbox.lbPointerDown({ pointerType: 'touch', pointerId: 31, clientX: 55, clientY: 52, timeStamp: 8150, target: img });
sandbox.lbPointerUp({ pointerType: 'touch', pointerId: 31, clientX: 55, clientY: 52, timeStamp: 8160 });
assert.equal(ones.length, 1);
assert.equal(sandbox.lbView.scale, 2);
sandbox.lbDoubleClick({ timeStamp: 8250, clientX: 55, clientY: 52 });
assert.equal(fits, 0, 'dblclick immediately after touch double-tap must be suppressed');
sandbox.lbDoubleClick({ timeStamp: 9000, clientX: 55, clientY: 52 });
assert.equal(fits, 1);

// 11. Phone single tap schedules phoneViewerTap instead of closing
isPhoneVal = true;
timers.clear();
sandbox.lbPointerDown({ pointerType: 'touch', pointerId: 40, clientX: 10, clientY: 10, timeStamp: 10000, target: stage });
sandbox.lbPointerUp({ pointerType: 'touch', pointerId: 40, clientX: 10, clientY: 10, timeStamp: 10010 });
assert.equal(dismisses, 2);
assert.equal(timers.size, 1);
const [t] = timers.values();
assert.equal(t.ms, 300);
t.fn();
assert.equal(phoneTaps, 1);

// 12. lbForgetPress & lbTouchCancel reset state cleanly
sandbox.lbPointerDown({ pointerType: 'touch', pointerId: 50, clientX: 10, clientY: 10, timeStamp: 11000, target: img });
sandbox.lbForgetPress();
assert.equal(vm.runInContext('lbDrag', sandbox), null);
assert.equal(vm.runInContext('lbSwipe', sandbox), null);
sandbox.lbPointerCancel({ pointerType: 'touch', pointerId: 50 });
assert.equal(vm.runInContext('lbTouches.size', sandbox), 0);
console.log('passed');
"""
    _run_node(tmp_path, "lightbox_gestures.cjs", script)


def test_lightbox_gestures_pinch_announces_zoom_on_release(tmp_path: Path):
    script = _DOM_PREAMBLE + r"""
const doc = makeDoc();
const stage = doc.register(new MockEl('div', 'lb-stage'));
const split = doc.register(new MockEl('div', 'lb-split'));
const img = doc.register(new MockEl('img', 'lb-img'));
stage.appendChild(img);
let saidZoom = 0;

const sandbox = vm.createContext({
  console,
  els: { lbStage: stage, lbSplit: split },
  lbView: { scale: 1, x: 0, y: 0 },
  lbCloseTimer: null,
  capturePointer: () => {},
  stagePoint: (e) => [e.clientX, e.clientY],
  zoomLightbox: () => {},
  zoomFit: () => {},
  zoomOneToOne: () => {},
  onPicture: () => true,
  stepLightbox: () => {},
  dismissLightbox: () => {},
  translateLightboxImage: () => {},
  moveSplit: () => {},
  layoutLightbox: () => {},
  isPhone: () => false,
  setPhoneFacts: () => {},
  phoneViewerTap: () => {},
  sayZoom: () => { saidZoom += 1; },
  setTimeout: () => 1,
  clearTimeout: () => {},
});

loadScripts(sandbox, ['lightbox-gestures.js']);
sandbox.lbPointerDown({ pointerType: 'touch', pointerId: 1, clientX: 100, clientY: 100, timeStamp: 100, target: img });
sandbox.lbPointerDown({ pointerType: 'touch', pointerId: 2, clientX: 200, clientY: 100, timeStamp: 110, target: img });
sandbox.lbPointerMove({ pointerType: 'touch', pointerId: 2, clientX: 300, clientY: 100 });
sandbox.lbPointerUp({ pointerType: 'touch', pointerId: 2, clientX: 300, clientY: 100, timeStamp: 150 });
sandbox.lbPointerUp({ pointerType: 'touch', pointerId: 1, clientX: 100, clientY: 100, timeStamp: 180 });
assert.equal(saidZoom, 1, 'sayZoom() must fire when the final finger of a pinch lifts');
console.log('passed');
"""
    _run_node(tmp_path, "lightbox_gestures_pinch_sayzoom.cjs", script)


def test_sheet_render_js(tmp_path: Path):
    script = _DOM_PREAMBLE + r"""
const doc = makeDoc();
const sheet = doc.register(new MockEl('div', 'sheet'));
const scroller = new MockEl('div');
const grid = doc.register(new MockEl('div', 'sheet-grid'));
const controls = doc.register(new MockEl('div', 'sheet-controls'));
const search = doc.register(new MockEl('input', 'search'));
const galleryError = doc.register(new MockEl('p', 'gallery-error'));
scroller.appendChild(grid);
sheet.append(controls, scroller);
doc.body.append(sheet, search);

const stars = [];
const deletes = [];
const zoomKeys = [];
const styles = new Map();

const sandbox = vm.createContext({
  console,
  document: doc,
  innerWidth: 1000,
  scrollY: 0,
  scrollTo: () => {},
  getComputedStyle: (el) => styles.get(el) ?? { display: 'block', overflowX: 'visible', overflowY: 'visible', scrollPaddingTop: '0', scrollPaddingLeft: '0' },
  viewBand: () => ({ top: 50, bottom: 750 }),
  $: (id) => doc.getElementById(id),
  els: { sheet, sheetGrid: grid, sheetControls: controls, search, galleryError, lightbox: { open: false } },
  galleryRecords: [],
  viewerRecords: [],
  sessionRecords: [],
  lbList: [],
  lbCompare: { ladder: [] },
  sheetRecords: [],
  total: 0,
  isGone: () => false,
  refineKept: (sw, sh, w, h) => ({ x: 0, y: 0, w: Math.min(1, w / h), h: Math.min(1, h / w) }),
  setFavorite: async (rec, val, opts) => { stars.push({ id: rec.id, val, opts }); },
  deleteImage: async (rec) => { deletes.push(rec.id); },
  sheetZoomKey: (key, cell) => { zoomKeys.push({ key, id: cell.dataset.id }); },
  keyboardEventHeld: (e) => !!e.isComposing,
  keyboardEditingTarget: (t) => t?.tagName === 'INPUT',
  rowNeighbour: (cells, at, down) => cells[at + (down ? 1 : -1)] ?? null,
});

loadScripts(sandbox, ['page-helpers.js', 'sheet.js', 'lightbox-cfg.js', 'sheet-render.js']);

const rec = (over = {}) => ({
  id: 1,
  prompt: 'a cat',
  negative_prompt: '',
  width: 512,
  height: 512,
  steps: 20,
  guidance_scale: 3.5,
  true_cfg: null,
  mu: null,
  lora: null,
  lora_scale: null,
  reference: null,
  strength: null,
  upscaler: null,
  crop_anchor: null,
  refine: null,
  edit: null,
  tiled_refine: null,
  model_id: 'org/M1',
  quantization: 'fp8',
  seed: 1,
  favorite: false,
  ...over,
});

const ladderGroupKey = vm.runInContext('ladderGroupKey', sandbox);
const axisByKey = vm.runInContext('axisByKey', sandbox);
const LADDER_AXES = vm.runInContext('LADDER_AXES', sandbox);
const ownSeeds = vm.runInContext('ownSeeds', sandbox);
// 1. ladderGroupKey
const c1 = rec({ id: 1, guidance_scale: 2, steps: 20 });
const c2 = rec({ id: 2, guidance_scale: 5, steps: 20 });
const c3 = rec({ id: 3, guidance_scale: 5, steps: 30 });
const c4 = rec({ id: 4, guidance_scale: 5, steps: 20, model_id: 'org/M2' });
const c5 = rec({ id: 5, guidance_scale: 5, steps: 20, edit: { recipe: 'k', source: 9, edit_source: { hash: 'h1', width: 512, height: 512, filename: 'a.png' } } });
const c6 = rec({ id: 6, guidance_scale: 5, steps: 20, edit: { recipe: 'k', source: 9, edit_source: { hash: 'h2', width: 512, height: 512, filename: 'b.png' } } });
assert.equal(ladderGroupKey(c1), ladderGroupKey(c2));
assert.notEqual(ladderGroupKey(c1), ladderGroupKey(c3));
assert.notEqual(ladderGroupKey(c1), ladderGroupKey(c4));
assert.notEqual(ladderGroupKey(c5), ladderGroupKey(c6));
assert.equal(ladderGroupKey(c2, ['steps']), ladderGroupKey(c3, ['steps']));

// 2. sheetControlName
const lbl = doc.createElement('label');
lbl.appendChild(doc.createTextNode('Columns'));
const sel = doc.createElement('select');
lbl.appendChild(sel);
assert.equal(sandbox.sheetControlName(sel), 'select:Columns');
const btn = doc.createElement('button');
btn.textContent = 'Fill width';
assert.equal(sandbox.sheetControlName(btn), 'button:Fill width');

// 3. sheetSwipeStart
const cells = [c1, c2, rec({ id: 7, guidance_scale: 8, steps: 20 })];
assert.equal(sandbox.sheetSwipeStart(LADDER_AXES.cfg, cells).id, 2, 'default picks first cell above lowest');
vm.runInContext('sheetSwipeFrom = 7;', sandbox);
assert.equal(sandbox.sheetSwipeStart(LADDER_AXES.cfg, cells).id, 7, 'prefers focused cell when in ladder');
vm.runInContext('sheetSwipeFrom = 999;', sandbox);
assert.equal(sandbox.sheetSwipeStart(LADDER_AXES.cfg, cells).id, 2);
assert.equal(sandbox.sheetSwipeStart(LADDER_AXES.cfg, [c1]), null);

// 4. sliceCells: first record wins, counts repeats vs crowded
const cfgAxis = axisByKey('cfg');
const seedAxis = axisByKey('seed');
const sliced = sandbox.sliceCells(
  { colAxis: cfgAxis, rowAxis: seedAxis, colValues: [2, 5], rowValues: [1] },
  [],
  [
    rec({ id: 10, guidance_scale: 2, seed: 1 }),
    rec({ id: 9, guidance_scale: 2, seed: 1 }), // exact repeat
    rec({ id: 8, guidance_scale: 2, seed: 1, model_id: 'org/M2' }), // crowded
    rec({ id: 7, guidance_scale: 5, seed: 1 }),
  ],
);
assert.equal(sliced.cellOf.get(0).id, 10);
assert.equal(sliced.cellOf.get(1).id, 7);
assert.equal(sliced.repeats, 1);
assert.equal(sliced.crowded, 1);

// 5. ownSeeds
assert.equal(ownSeeds({ prompt: ['a', 'b'], seed: [1, 2] }, [c1, c2]), true);
assert.equal(ownSeeds({ prompt: ['a'], seed: [1, 2] }, [c1, c2]), false);
assert.equal(ownSeeds({ prompt: ['a', 'b'], seed: [1] }, [c1, c2]), false);

// 6. wholeInSight clips against viewBand and overflow ancestors (skipping display:contents)
const outer = new MockEl('div');
outer._rect = { left: 100, top: 100, right: 500, bottom: 400, width: 400, height: 300 };
styles.set(outer, { display: 'block', overflowX: 'hidden', overflowY: 'auto' });
const through = new MockEl('div');
through._rect = { left: 0, top: 0, right: 10, bottom: 10, width: 10, height: 10 };
styles.set(through, { display: 'contents', overflowX: 'hidden', overflowY: 'hidden' });
const target = new MockEl('button');
target._rect = { left: 120, top: 120, right: 200, bottom: 160, width: 80, height: 40 };
outer.appendChild(through);
through.appendChild(target);
doc.body.appendChild(outer);
assert.equal(sandbox.wholeInSight(target), true);
target._rect.bottom = 401;
assert.equal(sandbox.wholeInSight(target), false);
target._rect.bottom = 160;
target._rect.left = 99;
assert.equal(sandbox.wholeInSight(target), false);

// 7. moveSheetCell skips holes and returns to previous row from spanning source
const mkCell = (id, r, c, isSource = false) => {
  const cell = doc.createElement('div');
  cell.className = isSource ? 'sheet-cell source' : 'sheet-cell';
  cell.classList.add('sheet-cell');
  if (isSource) cell.classList.add('source');
  cell.dataset.id = String(id);
  cell.dataset.sheetRow = String(r);
  cell.dataset.sheetCol = String(c);
  const img = doc.createElement('img');
  img.dataset.id = String(id);
  cell.appendChild(img);
  grid.appendChild(cell);
  return cell;
};
const srcCell = mkCell(100, 0, 0, true);
const r0c1 = mkCell(101, 0, 1);
const r0c3 = mkCell(103, 0, 3);
const r1c2 = mkCell(104, 1, 2);
vm.runInContext('sheetLayout = { wrap: false, rowValues: [0, 1] };', sandbox);
sandbox.makeSheetCurrent(r1c2, 1);
sandbox.moveSheetCell(r1c2, 'ArrowLeft');
assert.equal(doc.activeElement.dataset.id, '100');
sandbox.moveSheetCell(srcCell, 'ArrowRight');
assert.equal(doc.activeElement.dataset.id, '104', 'Right from source returns to previous row');
sandbox.moveSheetCell(r0c1, 'ArrowRight');
assert.equal(doc.activeElement.dataset.id, '103', 'skips hole at col 2');
sandbox.moveSheetCell(r0c1, 'End');
assert.equal(doc.activeElement.dataset.id, '103');
sandbox.moveSheetCell(r0c3, 'Home', true);
assert.equal(doc.activeElement.dataset.id, '100');

// 8. restoreSheetFocus falls back cleanly when original cell disappears
doc.activeElement = doc.body;
sandbox.restoreSheetFocus({ id: '999', index: 1, star: false });
assert.equal(doc.activeElement.dataset.id, '101');
doc.activeElement = doc.body;
sandbox.restoreSheetFocus({ id: '888', index: 99, star: false });
assert.equal(doc.activeElement.dataset.id, '104');

// 9. sheetKey handles F, Delete, zoom keys, ignores repeats & editing targets
(async () => {
  sandbox.sheetRecords.push(rec({ id: 101 }), rec({ id: 103, binned_at: '2026-01-01T00:00:00Z' }));
  await sandbox.sheetKey({ key: 'f', target: r0c1.querySelector('img'), repeat: true, preventDefault() {} });
  assert.equal(stars.length, 0);
  await sandbox.sheetKey({ key: 'f', target: r0c1.querySelector('img'), repeat: false, preventDefault() {} });
  assert.equal(stars.length, 1);
  assert.equal(stars[0].id, 101);
  await sandbox.sheetKey({ key: 'Delete', target: r0c3.querySelector('img'), repeat: false, preventDefault() {} });
  assert.equal(deletes.length, 0, 'already binned record must not be deleted again');
  await sandbox.sheetKey({ key: 'Delete', target: r0c1.querySelector('img'), repeat: false, preventDefault() {} });
  assert.deepEqual(norm(deletes), [101]);
  await sandbox.sheetKey({ key: '+', target: r0c1.querySelector('img'), preventDefault() {} });
  assert.deepEqual(norm(zoomKeys), [{ key: '+', id: '101' }]);
  console.log('passed');
})().catch((err) => { console.error(err); process.exit(1); });
"""
    _run_node(tmp_path, "sheet_render.cjs", script)


def test_sheet_zoom_js(tmp_path: Path):
    script = _DOM_PREAMBLE + r"""
const doc = makeDoc();
const sheet = doc.register(new MockEl('div', 'sheet'));
const scroller = new MockEl('div');
scroller.clientWidth = 400;
scroller.clientHeight = 300;
scroller.scrollWidth = 400;
scroller.scrollHeight = 300;
const grid = doc.register(new MockEl('div', 'sheet-grid'));
const controls = doc.register(new MockEl('div', 'sheet-controls'));
const said = doc.register(new MockEl('span', 'sheet-zoom-said'));
const galleryError = doc.register(new MockEl('p', 'gallery-error'));
scroller.appendChild(grid);
sheet.append(controls, scroller);

const cell = new MockEl('div');
cell.className = 'sheet-cell';
cell._rect = { left: 100, top: 50, right: 300, bottom: 250, width: 200, height: 200 };
const img = new MockEl('img');
img.dataset.full = '/img/full.png';
img.src = '/img/thumb.webp';
img.setAttribute('srcset', '/img/thumb.webp 384w, /img/full.png 1024w');
cell.appendChild(img);
grid.appendChild(cell);

const errors = [];
const timers = [];
let fillOn = false;

const sandbox = vm.createContext({
  console,
  document: doc,
  devicePixelRatio: 1,
  ZOOM_STEP: 1.25,
  els: { sheet, sheetGrid: grid, sheetControls: controls, sheetZoomSaid: said, galleryError },
  sheetLayout: { wrap: false, shown: 2, cells: [{ width: 1024 }, { width: 1024 }, { width: 512 }] },
  sheetFill: () => fillOn,
  sheetCellWidth: () => 200,
  getComputedStyle: () => ({ scrollPaddingLeft: '0', scrollPaddingTop: '0' }),
  getSelection: () => ({ removeAllRanges() {} }),
  capturePointer: () => {},
  showError: (msg) => errors.push(msg),
  setTimeout: (fn, ms) => { const t = { fn, ms }; timers.push(t); return timers.length; },
  clearTimeout: () => {},
  queueMicrotask,
});

loadScripts(sandbox, ['sheet-zoom.js']);
const sheetPannable = vm.runInContext('sheetPannable', sandbox);

// Build zoom controls and attach
const group = sandbox.zoomControls();
controls.appendChild(group);

// 1. Not zoomable until sheetZoomBase > 0
assert.equal(sandbox.sheetImageWidth(), 1024);
assert.equal(sandbox.sheetZoomable(), false);
assert.equal(sandbox.sheetOneToOne(), 0);
assert.equal(sandbox.sheetZoomMax(), 1);
assert.equal(sandbox.sheetZoomText(), '');

// 2. Base = 200 -> 1:1 and max math
vm.runInContext('sheetZoomBase = 200;', sandbox);
assert.equal(sandbox.sheetZoomable(), true);
assert.ok(Math.abs(sandbox.sheetOneToOne() - (1024 + 2) / 200) < 1e-9);
assert.ok(Math.abs(sandbox.sheetZoomMax() - (4096 + 2) / 200) < 1e-9);
assert.equal(sandbox.sheetZoomText(), 'fit · 19%');
fillOn = true;
assert.equal(sandbox.sheetZoomText(), 'fill · 19%');
fillOn = false;

sandbox.syncZoomControls();
assert.equal(group.querySelector('[data-zoom="out"]').getAttribute('aria-disabled'), 'true');
assert.equal(group.querySelector('[data-zoom="in"]').getAttribute('aria-disabled'), 'false');

// 3. setSheetZoom clamps to [1, max], snaps near 1, swaps srcset to full PNG
sandbox.setSheetZoom(1.0005); // snaps/ignored (< 1e-3 or delta)
assert.equal(vm.runInContext('sheetZoom', sandbox), 1);

sandbox.setSheetZoom(999, { x: 200, y: 150 }, true);
assert.equal(vm.runInContext('sheetZoom', sandbox), sandbox.sheetZoomMax());
assert.equal(sheet.classList.contains('zoomed'), true);
assert.equal(grid.style.getPropertyValue('--cell-w'), `${(200 * sandbox.sheetZoomMax()).toFixed(2)}px`);
assert.equal(img.src, '/img/full.png');
assert.equal(img.hasAttribute('srcset'), false);
assert.equal(said.textContent, '400%');

// Zoom to exact 1:1 -> readout says '1:1'
sandbox.setSheetZoom(sandbox.sheetOneToOne(), null, true);
assert.equal(sandbox.sheetZoomText(), '1:1');
sandbox.syncZoomControls();
assert.equal(group.querySelector('[data-zoom="one"]').getAttribute('aria-disabled'), 'true');

// Pressing a held key reports error
sandbox.sheetZoomKey('1', cell);
assert.equal(errors.length, 1);

// 4. Wheel requires ctrlKey; debounces spoken readout (say=false)
said.textContent = 'initial';
timers.length = 0;
let prevented = false;
sandbox.sheetWheel({ ctrlKey: false, deltaY: -100, clientX: 200, clientY: 150, preventDefault() { prevented = true; } });
assert.equal(prevented, false);
sandbox.sheetWheel({ ctrlKey: true, deltaY: -100, clientX: 200, clientY: 150, preventDefault() { prevented = true; } });
assert.equal(prevented, true);
assert.equal(said.textContent, 'initial', 'wheel readout must wait for debounce');
assert.equal(timers.at(-1).ms, 400);
timers.at(-1).fn();
assert.notEqual(said.textContent, 'initial');

// Zoom back to 1 clears zoomed class & CSS vars
sandbox.setSheetZoom(1, null, true);
assert.equal(sheet.classList.contains('zoomed'), false);
assert.equal(grid.style.getPropertyValue('--cell-w'), '');
assert.equal(grid.style.getPropertyValue('--cell-min'), '');

// 5. Wrapped sheet disables zoom
sandbox.sheetLayout.wrap = true;
assert.equal(sandbox.sheetZoomable(), false);
sandbox.syncZoomControls();
assert.ok(group.querySelector('[data-zoom="in"]').title.includes('wrapped'));
sandbox.sheetLayout.wrap = false;

// 6. Pan handlers: non-pannable ignored, jitter < 4px ignored, drag pans, click suppressed once
assert.equal(sheetPannable(scroller), false);
scroller.scrollWidth = 800;
scroller.scrollHeight = 600;
assert.equal(sheetPannable(scroller), true);

const makeEvt = (over = {}) => ({
  button: 0, pointerType: 'mouse', pointerId: 1, buttons: 1,
  clientX: 100, clientY: 100, currentTarget: scroller,
  target: { closest: () => null },
  preventDefault() { this.defaultPrevented = true; },
  stopPropagation() { this.stopped = true; },
  ...over,
});
sandbox.sheetPointerDown(makeEvt({ button: 2 }));
assert.equal(vm.runInContext('sheetPan', sandbox), null);
sandbox.sheetPointerDown(makeEvt({ pointerType: 'touch' }));
assert.equal(vm.runInContext('sheetPan', sandbox), null);
sandbox.sheetPointerDown(makeEvt({ target: { closest: (s) => (s.includes('button') ? {} : null) } }));
assert.equal(vm.runInContext('sheetPan', sandbox), null);

sandbox.sheetPointerDown(makeEvt());
sandbox.sheetPointerMove(makeEvt({ clientX: 102, clientY: 101 })); // < 4px
assert.equal(scroller.classList.contains('panning'), false);
sandbox.sheetPointerMove(makeEvt({ clientX: 130, clientY: 120 }));
assert.equal(scroller.classList.contains('panning'), true);
assert.equal(scroller.scrollLeft, -30);
assert.equal(scroller.scrollTop, -20);
sandbox.sheetPointerUp(makeEvt({ clientX: 130, clientY: 120 }));
assert.equal(scroller.classList.contains('panning'), false);

const click1 = makeEvt();
sandbox.sheetClickAfterPan(click1);
assert.equal(click1.defaultPrevented, true);
assert.equal(click1.stopped, true);
const click2 = makeEvt();
sandbox.sheetClickAfterPan(click2);
assert.equal(click2.defaultPrevented, undefined, 'click suppression must be one-shot');

// Losing mouse button cancels pan
sandbox.sheetPointerDown(makeEvt());
sandbox.sheetPointerMove(makeEvt({ buttons: 0, clientX: 150, clientY: 150 }));
assert.equal(vm.runInContext('sheetPan', sandbox), null);

// sheetDragStart prevents default only when pannable
const dragEvt = makeEvt();
sandbox.sheetDragStart(dragEvt);
assert.equal(dragEvt.defaultPrevented, true);
console.log('passed');
"""
    _run_node(tmp_path, "sheet_zoom.cjs", script)


def test_sheet_export_js(tmp_path: Path):
    script = _DOM_PREAMBLE + r"""
const doc = makeDoc();
const controls = doc.register(new MockEl('div', 'sheet-controls'));
const search = doc.register(new MockEl('input', 'search'));
search.value = '  run:r1  ';
const galleryError = doc.register(new MockEl('p', 'gallery-error'));

const saved = [];
const errors = [];
const drawn = [];
let fillOn = false;
let blobResult = { size: 123 };

function makeCanvas() {
  return {
    width: 0,
    height: 0,
    getContext() {
      return {
        font: '',
        fillStyle: '',
        textBaseline: '',
        textAlign: '',
        measureText: (t) => ({ width: String(t).length * 7 }),
        fillRect() {},
        fillText(t, x, y) { drawn.push({ kind: 'text', t, x, y }); },
        drawImage(...args) { drawn.push({ kind: 'img', args }); },
      };
    },
    toBlob(cb) { cb(blobResult); },
  };
}

class MockImage {
  constructor() { this.naturalWidth = 384; this.naturalHeight = 384; }
  set src(val) {
    if (String(val).includes('missing')) queueMicrotask(() => this.onerror?.());
    else queueMicrotask(() => this.onload?.());
  }
}

const realCreate = doc.createElement.bind(doc);
doc.createElement = (tag) => (String(tag).toLowerCase() === 'canvas' ? makeCanvas() : realCreate(tag));

const sandbox = vm.createContext({
  console,
  document: doc,
  Image: MockImage,
  window: { devicePixelRatio: 1.5 },
  getComputedStyle: () => ({ getPropertyValue: () => '' }),
  els: { search, sheetControls: controls, galleryError },
  sheetLayout: null,
  sheetRecords: [],
  sheetZoom: 1,
  sheetFill: () => fillOn,
  sheetCellWidth: () => 300,
  when: () => '2026-01-01',
  saveBlobAs: (blob, name) => saved.push({ blob, name }),
  showError: (msg, soft) => errors.push({ msg, soft }),
  refineKept: () => ({ x: 0, y: 0, w: 1, h: 1 }),
  muStatic: () => null,
  isGone: () => false,
});

loadScripts(sandbox, ['page-helpers.js', 'sheet.js', 'sheet-render.js', 'sheet-export.js']);
const axisByKey = vm.runInContext('axisByKey', sandbox);
const SHEET_AXES = vm.runInContext('SHEET_AXES', sandbox);
const sheetWords = vm.runInContext('sheetWords', sandbox);

const mkRec = (over = {}) => ({
  id: 1,
  run_id: 'r1',
  prompt: 'a lantern',
  negative_prompt: '',
  width: 1024,
  height: 1024,
  steps: 20,
  guidance_scale: 4,
  true_cfg: null,
  mu: null,
  lora: null,
  lora_scale: null,
  reference: null,
  strength: null,
  upscaler: null,
  crop_anchor: null,
  refine: null,
  model_id: 'org/M1',
  seed: 1,
  favorite: false,
  url: '/img/1.png',
  thumb_url: '/img/1.webp',
  created_at: '2026-01-01T00:00:00Z',
  ...over,
});

// 1. exportLayout null when no sheetLayout
assert.equal(sandbox.exportLayout(), null);

// 2. exportMetrics
assert.deepEqual(
  norm(sandbox.exportMetrics({ colAxis: {}, rowAxis: {}, wrap: false, source: null }, false)),
  { gap: 6, font: 14, labelH: 0, headH: 34, headW: 150, titleH: 0 },
);
assert.deepEqual(
  norm(sandbox.exportMetrics({ colAxis: {}, rowAxis: null, wrap: true, source: null }, true)),
  { gap: 6, font: 14, labelH: 22, headH: 8, headW: 8, titleH: 30 },
);

// 3. exportGrid (wrapped & matrix with source)
const cfgAxis = axisByKey('cfg');
const wrappedGrid = sandbox.exportGrid({
  colAxis: cfgAxis, colValues: [1, 2, 3, 4], rowValues: [null], wrap: true, source: null, words: sheetWords(),
});
assert.equal(wrappedGrid.cols, 2);
assert.equal(wrappedGrid.rows, 2);
const matrixGrid = sandbox.exportGrid({
  colAxis: cfgAxis, colValues: [1, 2, 3], rowValues: [10, 20], wrap: false, source: { id: 99 }, words: sheetWords(),
});
assert.equal(matrixGrid.cols, 4);
assert.equal(matrixGrid.rows, 2);
assert.equal(matrixGrid.lead, 1);

// 4. exportCellWidth & stackedCellWidth
assert.equal(sandbox.exportCellWidth({
  colAxis: cfgAxis, colValues: [1, 2], rowValues: [1, 2], wrap: false, source: null, words: sheetWords(), shown: 0, dpr: 1,
}), 384);
assert.equal(sandbox.exportCellWidth({
  colAxis: cfgAxis, colValues: [1, 2], rowValues: [1, 2], wrap: false, source: null, words: sheetWords(), shown: 400, dpr: 1.5,
}), 600);
assert.equal(sandbox.exportCellWidth({
  colAxis: cfgAxis, colValues: Array.from({ length: 120 }, (_, i) => i), rowValues: [1], wrap: false, source: null, words: sheetWords(), shown: 0, dpr: 1,
}), 96, 'must honor 96px floor');

const stackLayout = {
  colAxis: cfgAxis, colValues: [1, 2], rowValues: [1, 2], wrap: false, source: null,
  words: sheetWords(), shown: 0, dpr: 1, aspect: 1,
};
assert.equal(sandbox.stackedCellWidth(stackLayout, 2), 384);
assert.equal(sandbox.stackedCellWidth(stackLayout, 100), null, 'returns null when even 96px floor exceeds 8000px');

// 5. sheetFileName sanitizes marks & strips var: prefix
const varAxis = { key: 'var:subject', label: 'subject', of: (r) => r.variables?.subject };
const rec1 = mkRec({ id: 1, run_id: 'run99' });
sandbox.sheetRecords.push(rec1);
assert.equal(sandbox.sheetFileName([[varAxis, 'none (1.79)']], false), 'sheet-run99-subject-none-1.79.png');
assert.equal(sandbox.sheetFileName([[varAxis, 'cat'], [cfgAxis, 4]], true), 'sheet-run99-every-subject_cfg.png');

// 6. saveCanvas handles null blob cleanly
(async () => {
  blobResult = null;
  assert.equal(await sandbox.saveCanvas(makeCanvas(), 'fail.png'), false);
  assert.equal(saved.length, 0);
  assert.ok(errors.at(-1).msg.includes('could not encode'));
  blobResult = { size: 55 };
  assert.equal(await sandbox.saveCanvas(makeCanvas(), 'ok.png'), true);
  assert.equal(saved.length, 1);
  assert.equal(saved[0].name, 'ok.png');

  // 7. exportButtonFor blocks concurrent exports & always unlocks on error
  let finishFirst;
  const b1 = sandbox.exportButtonFor('Export PNG', 't1', () => new Promise((resolve) => { finishFirst = resolve; }));
  const b2 = sandbox.exportButtonFor('Export all', 't2', async () => { throw new Error('boom'); });
  controls.append(b1, b2);
  const p1 = b1.onclick();
  assert.equal(b1.getAttribute('aria-disabled'), 'true');
  assert.equal(b2.getAttribute('aria-disabled'), 'true');
  await b2.onclick();
  assert.ok(errors.at(-1).msg.includes('still being exported'));
  finishFirst();
  await p1;
  assert.equal(b1.getAttribute('aria-disabled'), 'false');
  await b2.onclick();
  assert.ok(errors.at(-1).msg.includes('boom'));
  assert.equal(b2.getAttribute('aria-disabled'), 'false', 'must unlock after thrown error');

  // 8. buildSheetCanvas skips missing image gracefully & draws star on favorites
  const rOk = mkRec({ id: 10, favorite: true });
  const rMissing = mkRec({ id: 11, thumb_url: '/img/missing.webp', url: '/img/missing.png' });
  const layout = {
    colAxis: cfgAxis,
    rowAxis: null,
    colValues: [3, 5],
    rowValues: [null],
    cellOf: new Map([[0, rOk], [1, rMissing]]),
    pins: [],
    values: sandbox.sheetValues([rOk, rMissing]),
    wrap: false,
    source: null,
    records: [rOk, rMissing],
    aspect: 1,
    axes: SHEET_AXES,
    words: sheetWords(),
    search: '',
    sources: new Map(),
    shown: 0,
    dpr: 1,
  };
  assert.equal(await sandbox.buildSheetCanvas(null, { layout: null }), null);
  drawn.length = 0;
  const canvas = await sandbox.buildSheetCanvas(null, { layout });
  assert.ok(canvas.width > 0 && canvas.height > 0);
  assert.equal(drawn.filter((d) => d.kind === 'img').length, 1);
  assert.ok(drawn.some((d) => d.kind === 'text' && d.t === '★'));

  // 9. exportAllSheet refuses > MAX_SHEET_CELLS and > EXPORT_FILES_MAX
  errors.length = 0;
  sandbox._nextLayout = {
    ...layout,
    pins: [[axisByKey('steps'), 1], [axisByKey('seed'), 1]],
    values: {
      prompt: ['a'],
      steps: Array.from({ length: 100 }, (_, i) => i),
      seed: Array.from({ length: 50 }, (_, i) => i),
    },
  };
  vm.runInContext('sheetLayout = _nextLayout;', sandbox);
  await sandbox.exportAllSheet();
  assert.ok(errors.at(-1).msg.includes('too many to export'));

  // 25 non-empty slices too tall to stack -> EXPORT_FILES_MAX refusal
  errors.length = 0;
  const manyRecs = Array.from({ length: 25 }, (_, i) => mkRec({ id: 200 + i, seed: i, guidance_scale: 3 }));
  sandbox._nextLayout = {
    ...layout,
    rowAxis: axisByKey('steps'),
    rowValues: Array.from({ length: 10 }, (_, i) => i + 1),
    pins: [[axisByKey('seed'), 0]],
    values: { prompt: ['a'], seed: manyRecs.map((r) => r.seed) },
    records: manyRecs,
  };
  vm.runInContext('sheetLayout = _nextLayout;', sandbox);
  await sandbox.exportAllSheet();
  assert.ok(errors.at(-1).msg.includes('24 downloads'));
  console.log('passed');
})().catch((err) => { console.error(err); process.exit(1); });
"""
    _run_node(tmp_path, "sheet_export.cjs", script)
