"""Node vm tests for gallery-batch.js, gallery-head.js, job-queue.js, and checkpoint-change.js.

Loads the real classic scripts directly from web/scripts/ with minimal DOM,
timer, and fetch shims and no browser or server.
"""
from __future__ import annotations

from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]


def _run_node(tmp_path: Path, name: str, script: str) -> None:
    node = shutil.which("node")
    assert node is not None, "Node is required for the frontend JS checks"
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
    assert done.stdout.strip().splitlines()[-1] == "passed"


GALLERY_BATCH_SCRIPT = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = process.argv[2];
const read = (name) => fs.readFileSync(path.join(root, 'web', 'scripts', name), 'utf8').replace(/\r\n/g, '\n');

function makeClassList(initial = []) {
  const set = new Set(initial);
  return {
    add: (c) => set.add(c),
    remove: (c) => set.delete(c),
    contains: (c) => set.has(c),
    has: (c) => set.has(c),
  };
}

function makeCard(id, classes = ['card']) {
  const el = {
    dataset: { id: String(id) },
    classList: makeClassList(classes),
    isConnected: true,
    closest: (sel) => (sel === '.card' ? el : null),
    contains: (other) => other === el || other?.parent === el,
  };
  return el;
}

function makeEnv() {
  let nextTimer = 1;
  const timers = new Map();
  const cards = [];
  const gallery = {
    querySelectorAll: (sel) => {
      if (sel === '.card') return [...cards];
      if (sel === '.card.batch-mate') return cards.filter((c) => c.classList.contains('batch-mate'));
      return [];
    },
  };
  const ctx = vm.createContext({
    console,
    els: { gallery },
    galleryRecords: [],
    sheetMode: false,
    binMode: false,
    isGone: () => false,
    VARIANT_AXIS: 'var:variant',
    setTimeout: (fn, ms) => {
      const id = nextTimer++;
      timers.set(id, { fn, ms });
      return id;
    },
    clearTimeout: (id) => {
      timers.delete(id);
    },
  });
  new vm.Script(read('sheet.js'), { filename: 'sheet.js' }).runInContext(ctx);
  new vm.Script(
    read('gallery-batch.js') + '\nthis.MATE_DELAY = MATE_DELAY;\nthis.mateRun = mateRun;\n',
    { filename: 'gallery-batch.js' },
  ).runInContext(ctx);
  const flush = () => {
    const entries = [...timers.entries()];
    timers.clear();
    for (const [, t] of entries) t.fn();
  };
  const marked = () => cards.filter((c) => c.classList.contains('batch-mate')).map((c) => +c.dataset.id);
  return { ctx, cards, timers, flush, marked };
}

function baseRec(over) {
  return {
    id: 1,
    run_id: 'r1',
    job_id: 'j1',
    prompt: 'a lantern',
    negative_prompt: '',
    width: 1024,
    height: 1024,
    model_id: 'm1',
    quantization: 'fp8',
    steps: 20,
    guidance_scale: 3.5,
    true_cfg: 3.5,
    mu: null,
    lora: null,
    lora_scale: null,
    reference: null,
    refine: null,
    strength: null,
    crop_anchor: null,
    upscaler: null,
    seed: 100,
    ...over,
  };
}

// 1. mateRun prefers run_id over job_id, then falls back to job_id, else null.
{
  const { ctx } = makeEnv();
  assert.equal(ctx.mateRun({ run_id: 'r1', job_id: 'j1' }), 'run:r1');
  assert.equal(ctx.mateRun({ run_id: null, job_id: 'j2' }), 'job:j2');
  assert.equal(ctx.mateRun({}), null);
  assert.equal(ctx.mateRun(null), null);
}

// 2. Real sameExcept matching: same run & settings except seed outlines batch mates only.
{
  const { ctx, cards, timers, flush, marked } = makeEnv();
  const c1 = makeCard(1);
  const c2 = makeCard(2); // same run, different seed -> mate
  const c3 = makeCard(3); // same run, different steps -> not mate
  const c4 = makeCard(4); // different run, same settings -> not mate
  const c5 = makeCard(5); // same run, different seed, marked gone in records -> not mate
  const c6 = makeCard(6, ['card', 'gone']); // gone DOM card -> not mate
  cards.push(c1, c2, c3, c4, c5, c6);
  ctx.galleryRecords = [
    baseRec({ id: 1, seed: 10 }),
    baseRec({ id: 2, seed: 11 }),
    baseRec({ id: 3, seed: 12, steps: 28 }),
    baseRec({ id: 4, run_id: 'r2', seed: 13 }),
    baseRec({ id: 5, seed: 14 }),
    baseRec({ id: 6, seed: 15 }),
  ];
  ctx.isGone = (id) => id === 5;

  ctx.batchMatesOver({ pointerType: 'mouse', target: c1 });
  assert.equal(timers.size, 1);
  assert.equal([...timers.values()][0].ms, ctx.MATE_DELAY);
  assert.deepEqual(marked(), [], 'marks wait for MATE_DELAY');

  // Pointerover on same card keeps pending timer without rescheduling.
  const timerId = [...timers.keys()][0];
  ctx.batchMatesOver({ pointerType: 'mouse', target: c1 });
  assert.deepEqual([...timers.keys()], [timerId]);

  flush();
  assert.deepEqual(marked(), [2]);

  // Moving to a child inside the same card keeps marks.
  ctx.batchMatesOut({ relatedTarget: { parent: c1 } });
  assert.deepEqual(marked(), [2]);

  // Moving outside clears marks.
  ctx.batchMatesOut({ relatedTarget: {} });
  assert.deepEqual(marked(), []);
}

// 3. Fallback to job_id; run_id vs job_id alone do not match.
{
  const { ctx, cards, flush, marked } = makeEnv();
  const c1 = makeCard(1);
  const c2 = makeCard(2);
  const c3 = makeCard(3);
  cards.push(c1, c2, c3);
  ctx.galleryRecords = [
    baseRec({ id: 1, run_id: null, job_id: 'j9', seed: 1 }),
    baseRec({ id: 2, run_id: null, job_id: 'j9', seed: 2 }),
    baseRec({ id: 3, run_id: 'r9', job_id: 'j9', seed: 3 }),
  ];
  ctx.batchMatesOver({ pointerType: 'mouse', target: c1 });
  flush();
  assert.deepEqual(marked(), [2]);
}

// 4. Touch/pen pointerType ignored; missing pointerType allowed.
{
  const { ctx, cards, timers, flush, marked } = makeEnv();
  const c1 = makeCard(1);
  const c2 = makeCard(2);
  cards.push(c1, c2);
  ctx.galleryRecords = [baseRec({ id: 1, seed: 1 }), baseRec({ id: 2, seed: 2 })];
  ctx.batchMatesOver({ pointerType: 'touch', target: c1 });
  ctx.batchMatesOver({ pointerType: 'pen', target: c1 });
  assert.equal(timers.size, 0);
  ctx.batchMatesOver({ target: c1 });
  flush();
  assert.deepEqual(marked(), [2]);
}

// 5. Card alone in its run or without run/job ids marks nothing.
{
  const { ctx, cards, flush, marked } = makeEnv();
  const c1 = makeCard(1);
  const c2 = makeCard(2);
  cards.push(c1, c2);
  ctx.galleryRecords = [
    baseRec({ id: 1, run_id: 'solo', seed: 1 }),
    baseRec({ id: 2, run_id: null, job_id: null, seed: 2 }),
  ];
  ctx.batchMatesOver({ pointerType: 'mouse', target: c1 });
  flush();
  assert.deepEqual(marked(), []);
  ctx.batchMatesOver({ pointerType: 'mouse', target: c2 });
  flush();
  assert.deepEqual(marked(), []);
}

// 6. sheetMode, binMode, and gone hovered card clear previous marks and do not schedule.
{
  const { ctx, cards, timers, flush, marked } = makeEnv();
  const c1 = makeCard(1);
  const c2 = makeCard(2);
  const cGone = makeCard(3, ['card', 'gone']);
  cards.push(c1, c2, cGone);
  ctx.galleryRecords = [
    baseRec({ id: 1, seed: 1 }),
    baseRec({ id: 2, seed: 2 }),
    baseRec({ id: 3, seed: 3 }),
  ];
  ctx.batchMatesOver({ pointerType: 'mouse', target: c1 });
  flush();
  assert.deepEqual(marked(), [2]);

  ctx.sheetMode = true;
  ctx.batchMatesOver({ pointerType: 'mouse', target: c2 });
  assert.deepEqual(marked(), []);
  assert.equal(timers.size, 0);

  ctx.sheetMode = false;
  ctx.binMode = true;
  ctx.batchMatesOver({ pointerType: 'mouse', target: c1 });
  assert.equal(timers.size, 0);

  ctx.binMode = false;
  ctx.batchMatesOver({ pointerType: 'mouse', target: cGone });
  assert.equal(timers.size, 0);
}

// 7. Detached card or stale timer guard in markBatchMates.
{
  const { ctx, cards, marked } = makeEnv();
  const c1 = makeCard(1);
  const c2 = makeCard(2);
  cards.push(c1, c2);
  ctx.galleryRecords = [baseRec({ id: 1, seed: 1 }), baseRec({ id: 2, seed: 2 })];
  ctx.batchMatesOver({ pointerType: 'mouse', target: c1 });
  // Direct stale call for a different card does nothing.
  ctx.markBatchMates(c2);
  assert.deepEqual(marked(), []);
  // Detached card does nothing.
  c1.isConnected = false;
  ctx.markBatchMates(c1);
  assert.deepEqual(marked(), []);
}

console.log('passed');
"""


GALLERY_HEAD_SCRIPT = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = process.argv[2];
const source = fs.readFileSync(path.join(root, 'web', 'scripts', 'gallery-head.js'), 'utf8').replace(/\r\n/g, '\n');

function makeClassList(initial = []) {
  const set = new Set(initial);
  return {
    add: (c) => set.add(c),
    remove: (c) => set.delete(c),
    contains: (c) => set.has(c),
    toggle: (c, force) => {
      const on = force === undefined ? !set.has(c) : !!force;
      if (on) set.add(c);
      else set.delete(c);
      return on;
    },
  };
}

function makeEl(opts = {}) {
  const attrs = {};
  const el = {
    hidden: !!opts.hidden,
    textContent: opts.textContent ?? '',
    title: opts.title ?? '',
    style: { visibility: '' },
    dataset: {},
    classList: makeClassList(opts.classes || []),
    _top: opts.top ?? 10,
    _height: opts.height ?? 30,
    _rects: opts.rects ?? [{}],
    _position: opts.position ?? 'static',
    getClientRects: () => el._rects,
    getBoundingClientRect: () => ({ top: el._top, height: el._height }),
    setAttribute: (k, v) => { attrs[k] = String(v); },
    getAttribute: (k) => attrs[k],
    closest: (sel) => (opts.closest ? opts.closest(sel) : null),
  };
  return el;
}

function makeEnv(children) {
  const head = makeEl();
  head.children = children;
  const search = makeEl({ closest: (sel) => (sel === '.gallery-head' ? head : null) });
  const pickedWrapper = makeEl();
  const els = {
    search,
    otherModels: makeEl({ textContent: '' }),
    deleteUnstarred: makeEl({ hidden: false, title: 'Delete unstarred images' }),
    favOnly: { checked: false },
    pickedBtn: makeEl({ closest: (sel) => (sel === '.picked' ? pickedWrapper : null) }),
    select: makeEl(),
    swap: makeEl(),
    refineBatch: makeEl(),
    moreSeeds: makeEl(),
  };
  const calls = { syncRerender: 0 };
  let broadReason = '';
  const ctx = vm.createContext({
    console,
    els,
    binMode: false,
    total: 5,
    getComputedStyle: (el) => ({ position: el._position }),
    binBroadWriteReason: () => broadReason,
    syncRerender: () => { calls.syncRerender += 1; },
  });
  new vm.Script(source, { filename: 'gallery-head.js' }).runInContext(ctx);
  return {
    ctx,
    head,
    els,
    pickedWrapper,
    calls,
    setBroadReason: (r) => { broadReason = r; },
    isHeadPointer: () => vm.runInContext('headPointer', ctx),
    getHeadOthers: () => vm.runInContext('headOthers', ctx),
  };
}

// 1. syncEmptyGalleryTools hides image-only tools without display:none; ignores non-integers.
{
  const env = makeEnv([]);
  const tools = [env.pickedWrapper, env.els.select, env.els.swap, env.els.refineBatch, env.els.moreSeeds];
  env.ctx.syncEmptyGalleryTools(0);
  for (const t of tools) assert.equal(t.style.visibility, 'hidden');
  env.ctx.syncEmptyGalleryTools(null);
  env.ctx.syncEmptyGalleryTools(1.5);
  env.ctx.syncEmptyGalleryTools('5');
  for (const t of tools) assert.equal(t.style.visibility, 'hidden', 'non-integer must be ignored');
  env.ctx.syncEmptyGalleryTools(12);
  for (const t of tools) assert.equal(t.style.visibility, '');
}

// 2. pointHead marks single-row heads as .held, ignoring footer, empty rects, and absolute children.
{
  const a = makeEl({ top: 10, height: 30 }); // mid 25
  const b = makeEl({ top: 10, height: 30 }); // mid 25
  const footer = makeEl({ classes: ['gallery-footer'], top: 90, height: 30 });
  const hidden = makeEl({ rects: [], top: 200, height: 30 });
  const abs = makeEl({ position: 'absolute', top: 300, height: 30 });
  const env = makeEnv([a, b, footer, hidden, abs]);

  env.ctx.pointHead(false);
  assert.equal(env.isHeadPointer(), false);
  assert.equal(env.calls.syncRerender, 0, 'pointHead(false) while unpointed is a no-op');

  env.ctx.pointHead(true);
  assert.equal(env.isHeadPointer(), true);
  assert.equal(env.head.classList.contains('held'), true);

  // Already pointed -> does not remeasure even if child moves to second row.
  b._top = 60;
  env.ctx.pointHead(true);
  assert.equal(env.head.classList.contains('held'), true);

  env.ctx.pointHead(false);
  assert.equal(env.isHeadPointer(), false);
  assert.equal(env.head.classList.contains('held'), false);
  assert.equal(env.calls.syncRerender, 1);

  // Re-pointing on two-row head does not add .held.
  env.ctx.pointHead(true);
  assert.equal(env.head.classList.contains('held'), false);
}

// 3. showInHead deferral: keeping box (.kept), deferring new shows, immediate `now` override.
{
  const env = makeEnv([makeEl()]);
  const btn = makeEl({ hidden: false });

  // Unpointed: direct toggle and clears .kept.
  btn.classList.add('kept');
  env.ctx.showInHead(btn, false);
  assert.equal(btn.hidden, true);
  assert.equal(btn.classList.contains('kept'), false);

  env.ctx.showInHead(btn, true);
  assert.equal(btn.hidden, false);

  // Pointed: hiding a visible button keeps its box (.kept).
  env.ctx.pointHead(true);
  env.ctx.showInHead(btn, false);
  assert.equal(btn.hidden, true);
  assert.equal(btn.classList.contains('kept'), true);

  // Showing a .kept button brings it right back in its own box.
  env.ctx.showInHead(btn, true);
  assert.equal(btn.hidden, false);
  assert.equal(btn.classList.contains('kept'), false);

  // Showing a truly hidden button (not .kept) while pointed waits.
  const other = makeEl({ hidden: true });
  env.ctx.showInHead(other, true);
  assert.equal(other.hidden, true);
  assert.equal(other.classList.contains('kept'), false);

  // Hiding an already-hidden button while pointed does not add .kept.
  env.ctx.showInHead(other, false);
  assert.equal(other.hidden, true);
  assert.equal(other.classList.contains('kept'), false);

  // `now = true` bypasses deferral and clears .kept.
  env.ctx.showInHead(btn, false);
  assert.equal(btn.classList.contains('kept'), true);
  env.ctx.showInHead(btn, false, true);
  assert.equal(btn.hidden, true);
  assert.equal(btn.classList.contains('kept'), false);
  env.ctx.showInHead(other, true, true);
  assert.equal(other.hidden, false);
}

// 4. showOtherModels defers changes while pointed, drops reverted pending text, flushes on releaseHead.
{
  const env = makeEnv([makeEl()]);
  env.ctx.showOtherModels(3);
  assert.equal(env.els.otherModels.textContent, ' (+3)');
  assert.equal(env.getHeadOthers(), null);

  env.ctx.pointHead(true);
  env.ctx.showOtherModels(7);
  assert.equal(env.els.otherModels.textContent, ' (+3)', 'text stays put while hovered');
  assert.equal(env.getHeadOthers(), ' (+7)');

  // Reverting to current DOM text cancels the deferred write.
  env.ctx.showOtherModels(3);
  assert.equal(env.getHeadOthers(), null);

  // Clearing count defers to empty string and applies on releaseHead.
  env.ctx.showOtherModels(0);
  assert.equal(env.els.otherModels.textContent, ' (+3)');
  assert.equal(env.getHeadOthers(), '');

  env.ctx.releaseHead();
  assert.equal(env.els.otherModels.textContent, '');
  assert.equal(env.getHeadOthers(), null);
  assert.equal(env.isHeadPointer(), false);
}

// 5. syncDeleteUnstarred, releaseHead flushing, and binBroadWriteReason title preservation.
{
  const env = makeEnv([makeEl()]);
  env.els.deleteUnstarred.hidden = true;

  env.ctx.pointHead(true);
  env.ctx.syncDeleteUnstarred();
  assert.equal(env.els.deleteUnstarred.hidden, true, 'showing waits while pointed');

  env.ctx.releaseHead();
  assert.equal(env.els.deleteUnstarred.hidden, false, 'releaseHead shows it');

  // Bin mode / favOnly / total <= 0 hide it (keeping box while pointed).
  env.ctx.pointHead(true);
  env.ctx.binMode = true;
  env.ctx.syncDeleteUnstarred();
  assert.equal(env.els.deleteUnstarred.hidden, true);
  assert.equal(env.els.deleteUnstarred.classList.contains('kept'), true);
  env.ctx.syncDeleteUnstarred(true);
  assert.equal(env.els.deleteUnstarred.classList.contains('kept'), false);

  env.ctx.binMode = false;
  env.els.favOnly.checked = true;
  env.ctx.syncDeleteUnstarred(true);
  assert.equal(env.els.deleteUnstarred.hidden, true);

  env.els.favOnly.checked = false;
  env.ctx.total = 0;
  env.ctx.syncDeleteUnstarred(true);
  assert.equal(env.els.deleteUnstarred.hidden, true);

  // Broad write hold sets aria-disabled & replaces title, then restores original title.
  env.ctx.total = 3;
  env.setBroadReason('Bin update in progress');
  env.ctx.syncDeleteUnstarredHold();
  assert.equal(env.els.deleteUnstarred.getAttribute('aria-disabled'), 'true');
  assert.equal(env.els.deleteUnstarred.title, 'Bin update in progress');
  env.setBroadReason('');
  env.ctx.syncDeleteUnstarredHold();
  assert.equal(env.els.deleteUnstarred.getAttribute('aria-disabled'), 'false');
  assert.equal(env.els.deleteUnstarred.title, 'Delete unstarred images');

  // syncHeadForPicks refreshes both rerender and deleteUnstarred once released.
  env.ctx.releaseHead();
  env.els.deleteUnstarred.hidden = true;
  const before = env.calls.syncRerender;
  env.ctx.syncHeadForPicks();
  assert.equal(env.calls.syncRerender, before + 1);
  assert.equal(env.els.deleteUnstarred.hidden, false);
}

console.log('passed');
"""


JOB_QUEUE_SCRIPT = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = process.argv[2];
const source = fs.readFileSync(path.join(root, 'web', 'scripts', 'job-queue.js'), 'utf8').replace(/\r\n/g, '\n');

class FakeElement {
  constructor(tag = 'DIV') {
    this.tagName = String(tag).toUpperCase();
    this.children = [];
    this.dataset = {};
    this.attrs = {};
    this.className = '';
    this.textContent = '';
    this.title = '';
    this.hidden = false;
    this.open = false;
    this.value = '';
    this.type = '';
    this.parentElement = null;
    this.isConnected = true;
    this.focused = 0;
    this.ontoggle = null;
    this.onchange = null;
    this.onclick = null;
    this._docRef = null;
    this._comparePos = 0;
  }
  get length() { return this.children.length; }
  add(opt) { this.append(opt); }
  append(...nodes) {
    for (const n of nodes) {
      n.parentElement = this;
      this.children.push(n);
    }
  }
  replaceChildren(...nodes) {
    for (const c of this.children) c.parentElement = null;
    this.children = [];
    this.append(...nodes);
  }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  removeAttribute(k) { delete this.attrs[k]; }
  contains(node) {
    if (node === this) return true;
    return this.children.some((c) => c.contains(node));
  }
  focus() {
    this.focused += 1;
    if (this._docRef) this._docRef.activeElement = this;
  }
  compareDocumentPosition(other) { return other?._comparePos ?? 0; }
  closest(sel) {
    if (sel === '#queue-list li') {
      let cur = this;
      while (cur) {
        if (cur.tagName === 'LI' && cur.parentElement?._isQueueList) return cur;
        cur = cur.parentElement;
      }
      return null;
    }
    if (sel === '.panel') return this._panel ?? null;
    return null;
  }
  querySelector(sel) {
    const match = (el) => {
      if (sel === 'details') return el.tagName === 'DETAILS';
      if (sel === 'summary') return el.tagName === 'SUMMARY';
      if (sel === 'summary span') return el.tagName === 'SPAN' && el.parentElement?.tagName === 'SUMMARY';
      if (sel === 'button') return el.tagName === 'BUTTON';
      const actionMatch = sel.match(/^\[data-queue-action="([^"]+)"\]$/);
      if (actionMatch) return el.dataset.queueAction === actionMatch[1];
      const liActionMatch = sel.match(/^li\[data-id="([^"]+)"\] \[data-queue-action="([^"]+)"\]$/);
      if (liActionMatch) return el.dataset.queueAction === liActionMatch[2] && el.closest('#queue-list li')?.dataset.id === liActionMatch[1];
      return false;
    };
    const walk = (node) => {
      for (const c of node.children) {
        if (match(c)) return c;
        const found = walk(c);
        if (found) return found;
      }
      return null;
    };
    return walk(this);
  }
}

class FakeOption extends FakeElement {
  constructor(text, value) {
    super('OPTION');
    this.textContent = text;
    this.value = value;
  }
}

function makeEnv(apiImpl = async () => ({})) {
  const doc = {
    activeElement: null,
    createElement: (tag) => {
      const el = new FakeElement(tag);
      el._docRef = doc;
      return el;
    },
  };
  const queueList = doc.createElement('ul');
  queueList._isQueueList = true;
  const els = {
    queueList,
    queueNote: doc.createElement('div'),
    queueText: doc.createElement('span'),
    cancelQueued: doc.createElement('button'),
    front: doc.createElement('button'),
    cancel: doc.createElement('button'),
    generate: doc.createElement('button'),
    statusAside: doc.createElement('span'),
    error: doc.createElement('p'),
  };
  const calls = {
    api: [],
    errors: [],
    jobNotes: [],
    forgot: [],
    showCell: [],
    progress: [],
    streamed: [],
    refreshStatus: 0,
    unseen: [],
    prepended: [],
    loadRuns: 0,
    promptExp: 0,
    schedulePreview: 0,
    menu: [],
  };
  let now = 1000;
  const ctx = vm.createContext({
    console,
    Element: FakeElement,
    Option: FakeOption,
    Node: { DOCUMENT_POSITION_FOLLOWING: 4, DOCUMENT_POSITION_CONTAINED_BY: 16 },
    document: doc,
    Date: { now: () => now },
    getComputedStyle: (el) => ({ position: el._position ?? 'static' }),
    els,
    ANOTHER_TABS_JOB: "Another tab's job",
    queuedIds: [],
    submissions: new Map(),
    jobLabels: new Map(),
    jobEstimates: new Map(),
    ownJobs: new Set(),
    watchedJobs: new Set(),
    cancelledHere: new Set(),
    jobStreams: new Map(),
    ownImageIds: new Set(),
    currentJob: null,
    busy: true,
    submitting: false,
    jobListing: null,
    serverStartedAt: 1,
    jobEtaSeconds: null,
    cellArgs: null,
    elsewhereBusy: false,
    newestImageSeen: null,
    sheetMode: false,
    api: async (url, opts) => {
      calls.api.push({ url, opts });
      return apiImpl(url, opts);
    },
    describeJob: (job) => job.label || `job ${job.job_id}`,
    humanTime: (s) => `${Math.round(s)}s`,
    negativeShown: (s) => s,
    showJobNote: (m) => calls.jobNotes.push(m),
    showError: (m) => { calls.errors.push(m); els.error.textContent = m; },
    showCell: (...args) => calls.showCell.push(args),
    forgetJob: (id) => { calls.forgot.push(id); ctx.submissions.delete(id); },
    setBusy: (b) => { ctx.busy = b; },
    setProgressText: (t) => calls.progress.push(t),
    streamJob: (id) => {
      calls.streamed.push(id);
      ctx.watchedJobs.add(id);
      const p = Promise.resolve();
      ctx.jobStreams.set(id, p);
      return p;
    },
    refreshStatus: () => { calls.refreshStatus += 1; },
    syncPromptExpansion: () => { calls.promptExp += 1; },
    schedulePreview: () => { calls.schedulePreview += 1; },
    noteUnseenImages: (n) => calls.unseen.push(n),
    prependFinished: (made, opts) => calls.prepended.push({ made, opts }),
    loadRuns: () => { calls.loadRuns += 1; },
    openQueueRowMenu: (btn, kb) => calls.menu.push({ btn, kb }),
  });
  new vm.Script(
    source + '\nthis.NO_ESTIMATE_TITLE = NO_ESTIMATE_TITLE;\nthis.QUEUE_CANCEL_WAIT = QUEUE_CANCEL_WAIT;\n',
    { filename: 'job-queue.js' },
  ).runInContext(ctx);
  return {
    ctx,
    doc,
    els,
    calls,
    setNow: (t) => { now = t; },
    getQueueWaiting: () => vm.runInContext('queueWaiting', ctx),
    getQueuePointer: () => vm.runInContext('queuePointer', ctx),
    getQueueFirstId: () => vm.runInContext('queueFirstId', ctx),
    getElsewhereEnded: () => vm.runInContext('elsewhereEnded', ctx),
    getElsewhereCatchUp: () => vm.runInContext('elsewhereCatchUp', ctx),
    setElsewhereNote: (v) => vm.runInContext(`elsewhereNote = ${JSON.stringify(v)}`, ctx),
    setQueueFirstId: (v) => vm.runInContext(`queueFirstId = ${JSON.stringify(v)}`, ctx),
    setQueueOrderChangedAt: (v) => vm.runInContext(`queueOrderChangedAt = ${v}`, ctx),
    bumpCancelRev: () => vm.runInContext('noteQueueCancellationChange()', ctx),
    getQueuedAt: () => vm.runInContext('queuedAt', ctx),
    getQueueStates: () => vm.runInContext('queueStates', ctx),
  };
}

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

(async () => {
  // 1. noteEstimate, queueFigure, queueWork, watchedEtaSeconds, syncQueueTotal.
  {
    const env = makeEnv();
    const { ctx, els } = env;
    ctx.noteEstimate({ job_id: 'no-key' });
    assert.equal(ctx.jobEstimates.has('no-key'), false);

    ctx.noteEstimate({ job_id: 'a', estimate_seconds: 120, deadline: 1060, created_at: 1000 });
    assert.deepEqual({ ...ctx.queueFigure('a') }, { seconds: 60, text: '~60s (budget)' });

    ctx.noteEstimate({ job_id: 'b', estimate_seconds: 40 }, -5);
    assert.deepEqual({ ...ctx.queueFigure('b') }, { seconds: 0, text: '~0s (budget)' });

    ctx.noteEstimate({ job_id: 'c', estimate_seconds: null });
    assert.equal(ctx.queueFigure('c'), null);
    assert.equal(ctx.jobEstimates.has('c'), true);

    assert.deepEqual({ ...ctx.queueWork(['a', 'b', 'c']) }, { seconds: 60, missing: 1 });

    // Single queued job keeps total hidden.
    ctx.currentJob = 'run';
    env.getQueueStates().set('run', 'running');
    ctx.jobEtaSeconds = 30;
    ctx.setQueue(['a']);
    assert.equal(els.queueText.hidden, true);

    // Two priced jobs with live ETA -> "all done in".
    ctx.noteEstimate({ job_id: 'b2', estimate_seconds: 20 });
    ctx.setQueue(['a', 'b2']);
    assert.equal(els.queueText.hidden, false);
    assert.equal(els.queueText.textContent, '2 jobs queued behind this one · all done in ~110s:');

    // Paused job drops live ETA -> "of queued work".
    ctx.cellArgs = [{}, { job: { paused: true } }];
    ctx.syncQueueTotal();
    assert.equal(els.queueText.textContent, '2 jobs queued behind this one · ~80s of queued work:');

    // Watched job itself queued -> omits "behind this one".
    env.getQueueStates().set('run', 'queued');
    ctx.syncQueueTotal();
    assert.equal(els.queueText.textContent, '2 jobs queued · ~80s of queued work:');

    // Missing estimate shows singular/plural title.
    ctx.setQueue(['a', 'c']);
    assert.equal(els.queueText.textContent, '2 jobs queued · no estimate:');
    assert.match(els.queueText.title, /^1 queued job has no time estimate/);
    ctx.noteEstimate({ job_id: 'd', estimate_seconds: null });
    ctx.setQueue(['c', 'd']);
    assert.match(els.queueText.title, /^2 queued jobs have no time estimate/);
  }

  // 2. setQueue, row labels, foreign/own prefixes, focus preservation, disclosure preservation.
  {
    const env = makeEnv();
    const { ctx, doc, els, calls } = env;
    ctx.currentJob = 'cur';
    ctx.ownJobs.add('j1');
    ctx.ownJobs.add('j2');
    ctx.jobLabels.set('j1', 'cat');
    ctx.jobLabels.set('j2', 'cat');
    ctx.jobLabels.set('j3', 'cat');
    ctx.jobLabels.set('j4', 'fox');
    ctx.submissions.set('j1', { seed: 7 });
    ctx.submissions.set('j2', { seed: 7 });
    ctx.submissions.set('j3', { seed: 9 });
    ctx.noteEstimate({ job_id: 'j4', estimate_seconds: null });
    env.setQueueFirstId('j1');
    ctx.cellArgs = ['a', { job: {} }];

    ctx.setQueue(['j1', 'j2', 'j3', 'j4']);
    assert.equal(calls.showCell.length, 1);
    assert.equal(els.queueNote.hidden, false);
    assert.equal(els.cancelQueued.hidden, false);
    assert.equal(els.cancelQueued.textContent, 'Cancel 4 queued jobs (including 2 from other tabs)');

    const texts = els.queueList.children.map((li) => li.querySelector('summary span').textContent);
    assert.equal(texts[0], 'job j1 · seed 7 · cat');
    assert.equal(texts[1], 'job j2 · seed 7 · cat');
    assert.equal(texts[2], "Another tab's job: seed 9 · cat");
    assert.equal(texts[3], "Another tab's job: fox");
    assert.equal(els.queueList.children[3].querySelector('summary span').title, ctx.NO_ESTIMATE_TITLE);

    // Disclosure element is reused across redraws.
    const j2Details = els.queueList.children[1].querySelector('details');
    j2Details.open = true;

    // Removing the focused middle row moves focus to the replacement row (preserving action).
    const j2CellBtn = els.queueList.children[1].querySelector('button');
    j2CellBtn.dataset.queueAction = 'cell';
    doc.activeElement = j2CellBtn;
    ctx.setQueue(['j1', 'j3', 'j4']);
    assert.equal(doc.activeElement.dataset.queueAction, 'settings', 'cell maps to settings on replacement');
    assert.equal(doc.activeElement.closest('#queue-list li').dataset.id, 'j3');

    // Removing last focused row moves focus to previous row.
    const j4Cancel = els.queueList.children[2].querySelector('[data-queue-action="cancel"]');
    doc.activeElement = j4Cancel;
    ctx.setQueue(['j1', 'j3']);
    assert.equal(doc.activeElement.closest('#queue-list li').dataset.id, 'j3');

    // Removing the only focused row falls back to els.cancel while busy, els.generate when idle.
    ctx.setQueue(['j3']);
    doc.activeElement = els.queueList.children[0].querySelector('[data-queue-action="cancel"]');
    ctx.setQueue([]);
    assert.equal(doc.activeElement, els.cancel);
    assert.equal(els.queueNote.hidden, true);

    ctx.setQueue(['j3']);
    ctx.busy = false;
    doc.activeElement = els.queueList.children[0].querySelector('[data-queue-action="cancel"]');
    ctx.setQueue([]);
    assert.equal(doc.activeElement, els.generate);

    // Single foreign job uses "Next, another tab's job:" when first.
    ctx.busy = true;
    env.setQueueFirstId('j3');
    ctx.setQueue(['j3']);
    assert.equal(els.cancelQueued.hidden, true);
    assert.equal(els.queueList.children[0].querySelector('summary span').textContent, "Next, another tab's job: cat");
  }

  // 3. nameJob updates label/seed/estimate only if still queued or submitted; swallows errors.
  {
    let shouldFail = false;
    const env = makeEnv(async (url) => {
      if (shouldFail) throw new Error('offline');
      if (url === '/api/jobs/q1') return { job_id: 'q1', label: 'owl', seed: 42, estimate_seconds: 15 };
      if (url === '/api/jobs/gone') return { job_id: 'gone', label: 'ghost', seed: 1, estimate_seconds: 1 };
      return {};
    });
    env.ctx.currentJob = 'cur';
    env.ctx.setQueue(['q1']);
    await env.ctx.nameJob('q1');
    assert.equal(env.ctx.jobLabels.get('q1'), 'owl');
    assert.equal(env.ctx.queueFigure('q1').text, '~15s');

    await env.ctx.nameJob('gone');
    assert.equal(env.ctx.jobLabels.has('gone'), false);

    shouldFail = true;
    await env.ctx.nameJob('q1'); // must not throw
  }

  // 4. queuedSettings renders full settings lines and guards against stale/closed replies.
  {
    const first = deferred();
    const second = deferred();
    let count = 0;
    const env = makeEnv(async () => {
      count += 1;
      return count === 1 ? first.promise : second.promise;
    });
    const details = env.ctx.queuedSettings('q1');
    const picker = details.querySelector('[data-queue-action="cell"]');
    const facts = details.children[2];
    details.open = true;
    details.ontoggle();
    assert.equal(facts.textContent, 'Reading submitted settings…');
    // Second request supersedes first.
    picker.value = '2';
    picker.onchange();

    second.resolve({
      cells: 2,
      label: 'Cell 2',
      seed: 99,
      request: {
        width: 512,
        height: 768,
        num_images: 1,
        steps: 10,
        guidance_scale: 4,
        true_cfg: 2,
        mu: 1.1,
        prompt: 'a pine',
        negative_prompt: 'blur',
        reference: [3, 4],
        refine: 1,
        strength: 0.4,
        crop_anchor: 'center',
        lora: 'style.safetensors',
        lora_scale: 0.8,
        upscaler: 'lanczos',
      },
      then_refine: { scale: 2, strength: 0.2 },
    });
    await new Promise((r) => setImmediate(r));
    assert.equal(picker.hidden, false);
    assert.equal(picker.length, 2);
    assert.match(facts.textContent, /Seed 99 · 512×768 · Batch 1/);
    assert.match(facts.textContent, /True CFG 2 · Mu 1\.1/);
    assert.match(facts.textContent, /References: #3, #4/);
    assert.match(facts.textContent, /Then refine 2× at 0\.2/);
    assert.match(facts.textContent, /upscaler: lanczos/);

    // Late first response is ignored.
    first.resolve({ cells: 1, label: 'STALE', seed: 1, request: { width: 1, height: 1, num_images: 1, steps: 1, guidance_scale: 1, prompt: 'stale' } });
    await new Promise((r) => setImmediate(r));
    assert.doesNotMatch(facts.textContent, /STALE/);
  }

  // 5. moveQueuedFront preserves newer submissions, respects cancel/restart stale guards, and clears queueMoving.
  {
    const d = deferred();
    const env = makeEnv(async (url) => {
      if (url === '/api/jobs/j2/front') return d.promise;
      return {};
    });
    const { ctx, calls } = env;
    ctx.currentJob = 'cur';
    env.setNow(100);
    ctx.setQueue(['j1', 'j2']);
    env.setNow(150);
    const p = ctx.moveQueuedFront('j2');
    // Second call while moving is ignored.
    await ctx.moveQueuedFront('j1');
    assert.equal(calls.api.length, 1);

    // Simulate a new job accepted while POST is in flight.
    env.setNow(200);
    ctx.setQueue(['j1', 'j2', 'j3']);
    d.resolve({ active_jobs: ['cur', 'j2', 'j1'] });
    await p;
    assert.deepEqual([...ctx.queuedIds], ['j2', 'j1', 'j3']);
    assert.equal(env.getQueueFirstId(), 'j2');
    assert.match(calls.jobNotes.at(-1), /Moved to the front/);
    assert.equal(calls.refreshStatus, 1);

    // Stale move after server restart does not overwrite queue.
    const d2 = deferred();
    const env2 = makeEnv(async () => d2.promise);
    env2.ctx.currentJob = 'cur';
    env2.ctx.setQueue(['a', 'b']);
    const p2 = env2.ctx.moveQueuedFront('b');
    env2.ctx.serverStartedAt = 2;
    d2.resolve({ active_jobs: ['cur', 'b', 'a'] });
    await p2;
    assert.deepEqual([...env2.ctx.queuedIds], ['a', 'b']);
    assert.equal(env2.calls.jobNotes.length, 0);
  }

  // 6. cancelQueuedJob & cancelQueued: 200 settles, 404 settles, 500 retains, restart drops ownership.
  {
    const env = makeEnv(async (url) => {
      if (url === '/api/jobs/ok/cancel') return {};
      if (url === '/api/jobs/gone/cancel') { const e = new Error('not found'); e.status = 404; throw e; }
      if (url === '/api/jobs/fail/cancel') { const e = new Error('boom'); e.status = 500; throw e; }
      return {};
    });
    const { ctx, calls } = env;
    ctx.currentJob = 'cur';
    ctx.submissions.set('ok', { seed: 1 });
    ctx.submissions.set('gone', { seed: 2 });
    ctx.submissions.set('fail', { seed: 3 });
    ctx.setQueue(['ok', 'gone', 'fail']);

    await ctx.cancelQueuedJob('ok');
    assert.deepEqual([...ctx.queuedIds], ['gone', 'fail']);
    assert.ok(calls.forgot.includes('ok'));

    await ctx.cancelQueuedJob('gone');
    assert.deepEqual([...ctx.queuedIds], ['fail']);
    assert.ok(calls.forgot.includes('gone'));

    await ctx.cancelQueuedJob('fail');
    assert.deepEqual([...ctx.queuedIds], ['fail'], '500 must keep job tracked');
    assert.equal(ctx.cancelledHere.has('fail'), false);
    assert.equal(calls.errors.at(-1), 'boom');

    // cancelQueued claims all ids upfront and stops sending after server restart.
    const gate = deferred();
    const sent = [];
    const env2 = makeEnv(async (url) => {
      sent.push(url);
      if (url === '/api/jobs/c1/cancel') return gate.promise;
      return {};
    });
    env2.ctx.currentJob = 'cur';
    env2.ctx.setQueue(['c1', 'c2']);
    const batch = env2.ctx.cancelQueued();
    assert.equal(env2.ctx.queueCancelReason(), env2.ctx.QUEUE_CANCEL_WAIT);
    assert.equal(env2.ctx.queueCancelReason('c2'), 'Wait for this cancellation to finish');
    // Server restarts before c1 finishes.
    env2.ctx.serverStartedAt = 99;
    gate.resolve({});
    await batch;
    assert.deepEqual(sent, ['/api/jobs/c1/cancel'], 'must not cancel c2 on a restarted server');
    assert.deepEqual([...env2.ctx.queuedIds], ['c1', 'c2']);
    assert.equal(env2.ctx.cancelledHere.size, 0);
  }

  // 7. resyncQueue hover hold (pointQueue / movedByQueue / releaseQueue) & stale guards.
  {
    const env = makeEnv(async () => [
      { job_id: 'cur', status: 'running', label: 'cur' },
      { job_id: 'q1', status: 'queued', label: 'one' },
      { job_id: 'q2', status: 'queued', label: 'two' },
    ]);
    const { ctx, els } = env;
    ctx.currentJob = 'cur';
    env.getQueueStates().set('cur', 'running');
    ctx.jobLabels.set('cur', 'cur');
    ctx.jobLabels.set('q1', 'one');
    ctx.setQueue(['q1']);

    // Hover over an element moved by the queue.
    const panel = new FakeElement('ASIDE');
    panel._position = 'static';
    panel.contains = () => true;
    els.queueNote._panel = panel;
    const below = new FakeElement('SECTION');
    below._comparePos = 4; // DOCUMENT_POSITION_FOLLOWING
    ctx.pointQueue(below);
    assert.equal(env.getQueuePointer(), true);

    // Poll adds q2 -> deferred while hovered!
    await ctx.resyncQueue(['cur', 'q1', 'q2'], 5000);
    assert.deepEqual([...ctx.queuedIds], ['q1'], 'hover must defer queue change');
    assert.deepEqual({ ...env.getQueueWaiting() }, { ids: ['cur', 'q1', 'q2'], asked: 5000 });

    // Sticky panel ignores targets outside the panel even if after queueNote.
    panel._position = 'sticky';
    panel.contains = () => false;
    assert.equal(ctx.movedByQueue(below), false);
    panel._position = 'static';
    panel.contains = () => true;

    // Leaving hover replays the waiting resync.
    const outside = new FakeElement('DIV');
    outside._comparePos = 2; // PRECEDING
    ctx.pointQueue(outside);
    assert.equal(env.getQueuePointer(), false);
    assert.equal(env.getQueueWaiting(), null);
    await new Promise((r) => setImmediate(r));
    assert.deepEqual([...ctx.queuedIds], ['q1', 'q2']);

    // Identical server queue clears any stale waiting state without forgetting.
    await ctx.resyncQueue(['cur', 'q1', 'q2'], 6000);
    assert.deepEqual([...ctx.queuedIds], ['q1', 'q2']);

    // Guard: stale `asked` before queueOrderChangedAt is ignored.
    env.setQueueOrderChangedAt(9000);
    await ctx.resyncQueue(['cur', 'q2'], 8000);
    assert.deepEqual([...ctx.queuedIds], ['q1', 'q2']);
  }

  // 8. adoptListedJob picks running over queued, replays finished submission, forgets lost receipt.
  {
    const env = makeEnv(async (url) => {
      if (url === '/api/jobs') {
        return [
          { job_id: 'q1', status: 'queued', label: 'queued' },
          { job_id: 'r1', status: 'running', label: 'running' },
        ];
      }
      if (url === '/api/jobs?include_finished=true') {
        return [
          { job_id: 'q1', status: 'queued', label: 'queued' },
          { job_id: 'r1', status: 'running', label: 'running' },
          { job_id: 'done1', status: 'done', label: 'finished' },
        ];
      }
      return [];
    });
    env.ctx.busy = false;
    env.ctx.submissions.set('done1', { seed: 1 });
    env.ctx.submissions.set('lost1', { seed: 2 });
    const picked = await env.ctx.adoptListedJob('resuming…');
    assert.equal(picked, 'done1');
    assert.equal(env.ctx.currentJob, 'done1');
    assert.equal(env.ctx.busy, true);
    assert.ok(env.calls.forgot.includes('lost1'));
    assert.deepEqual([...env.ctx.queuedIds], ['q1', 'r1']);
    assert.equal(env.ctx.jobListing, null);

    // Without pending finished submission, prefers running over queued.
    const env2 = makeEnv(async () => [
      { job_id: 'q1', status: 'queued', label: 'queued' },
      { job_id: 'r1', status: 'running', label: 'running' },
    ]);
    env2.ctx.busy = false;
    const picked2 = await env2.ctx.adoptListedJob('next…');
    assert.equal(picked2, 'r1');
    assert.deepEqual([...env2.ctx.queuedIds], ['q1']);

    // Network error returns undefined and clears jobListing.
    const env3 = makeEnv(async () => { throw new Error('down'); });
    env3.ctx.busy = false;
    assert.equal(await env3.ctx.adoptListedJob('next…'), undefined);
    assert.equal(env3.ctx.jobListing, null);
  }

  // 9. setElsewhereBusy, followServerJobs, and followGalleryHead.
  {
    const env = makeEnv();
    const { ctx, els, calls } = env;
    ctx.busy = false;
    ctx.followServerJobs(['other'], 100);
    assert.equal(ctx.elsewhereBusy, true);
    assert.equal(calls.promptExp, 1);

    env.setElsewhereNote('Busy in another tab');
    els.error.textContent = 'Busy in another tab';
    ctx.setElsewhereBusy(false);
    assert.equal(ctx.elsewhereBusy, false);
    assert.equal(els.statusAside.hidden, true);
    assert.equal(els.error.textContent, '');
    assert.equal(env.getElsewhereEnded(), true);

    // followGalleryHead consumes elsewhereEnded and calls catchUpGallery.
    ctx.newestImageSeen = 10;
    ctx.followGalleryHead(14, false);
    assert.equal(env.getElsewhereEnded(), false);
    assert.deepEqual(JSON.parse(JSON.stringify(calls.prepended)), [{ made: 4, opts: { upTo: 14 } }]);
    assert.equal(calls.unseen.at(-1), 14);
    assert.equal(ctx.newestImageSeen, 14);

    // Explained move via ownImageIds does not trigger catchUpGallery.
    ctx.ownImageIds.add(15);
    ctx.ownImageIds.add(16);
    ctx.followGalleryHead(16, false);
    assert.equal(calls.prepended.length, 1);
    assert.equal(ctx.ownImageIds.size, 0, 'pruned up to newest');

    // Unexplained move while busy sets elsewhereCatchUp and refreshes ladders.
    ctx.busy = true;
    ctx.followGalleryHead(18, false);
    assert.equal(env.getElsewhereCatchUp(), true);
    assert.equal(calls.unseen.at(-1), 18);
    assert.equal(calls.prepended.length, 1);
  }

  // 10. rememberQueueState and moveCurrentJobFront / syncQueueFront states.
  {
    const env = makeEnv(async () => ({ active_jobs: ['cur', 'q1'] }));
    const { ctx, els, calls } = env;
    ctx.busy = true;
    ctx.currentJob = 'cur';
    env.getQueueStates().set('cur', 'queued');
    env.setQueueFirstId('q1');
    ctx.setQueue(['q1']);
    assert.equal(els.front.hidden, false);
    assert.equal(els.front.getAttribute('aria-disabled'), 'false');

    // Already first disables Move to front and reports note on press.
    env.setQueueFirstId('cur');
    ctx.syncQueueFront();
    assert.equal(els.front.getAttribute('aria-disabled'), 'true');
    assert.equal(els.front.title, 'This job is already first in the queue');
    ctx.moveCurrentJobFront();
    assert.match(calls.jobNotes.at(-1), /already first/);

    // Transitioning watched job to running advances queueFirstId to next queued row.
    ctx.rememberQueueState({ job_id: 'cur', status: 'running' });
    assert.equal(env.getQueueFirstId(), 'q1');
    assert.equal(els.front.getAttribute('aria-disabled'), 'true');
    assert.equal(els.front.title, 'Only a queued job can move to front');
  }

  console.log('passed');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""


CHECKPOINT_CHANGE_SCRIPT = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = process.argv[2];
const source = fs.readFileSync(path.join(root, 'web', 'scripts', 'checkpoint-change.js'), 'utf8').replace(/\r\n/g, '\n');

class FakeOption {
  constructor(text, value) {
    this.text = text;
    this.value = value;
  }
}

function makeEnv() {
  const log = [];
  const confirmDialog = { open: true, close(arg) { log.push(`confirm.close(${JSON.stringify(arg)})`); this.open = false; } };
  const refineDialog = { open: true, close() { log.push('refine.close'); this.open = false; } };
  const lora = {
    children: [new FakeOption('old.safetensors', 'old.safetensors')],
    replaceChildren(...nodes) { this.children = nodes; log.push('lora.replaceChildren'); },
  };
  const els = {
    confirmDialog,
    refineDialog,
    trueCfg: { value: '2.5' },
    steps: { value: '30' },
    cfg: { value: '4.5' },
    gridResume: { checked: true },
    lora,
  };
  const ctx = vm.createContext({
    console,
    Option: FakeOption,
    els,
    SAMPLING_AXES: ['steps', 'cfg'],
    owned: { steps: true, cfg: true },
    loadedModel: 'model-b',
    modelRevision: 5,
    modelSwitchError: 'old error',
    samplingRestored: 'model-a',
    resetNote: { id: 1 },
    unsentRefine: { prompt: 'x' },
    refineSource: { id: 7 },
    refineReturn: { el: 'btn' },
    pendingLora: 'my-lora.safetensors',
    comparePreviewEpoch: 1,
    tagMeasured: 'data',
    tagSlots: ['slot'],
    tagVerdicts: { model: 'model-a', results: new Map([['a', 1]]) },
    tagMeasureEpoch: 2,
    tagValidationEpoch: 3,
    tagSuggestionEpoch: 4,
    tagEditorSuggestionEpoch: 5,
    refineEpoch: 6,
    previewEpoch: 7,
    loraEpoch: 8,
    lorasLoaded: true,
    lorasLive: true,
    loraRefusal: 'refused',
    assistantCheckpointChanged: () => log.push('assistant'),
    keepSampling: (m) => log.push(`keepSampling:${m}`),
    clearReuseNote: () => log.push('clearReuseNote'),
    retireResetUndo: (n) => log.push(`retireResetUndo:${n.id}`),
    showError: (msg, sticky) => log.push(`showError:${sticky}:${msg}`),
    inpaintCheckpointChanged: () => log.push('inpaint'),
    outpaintCheckpointChanged: () => log.push('outpaint'),
    editCheckpointChanged: (next) => log.push(`edit:${next}`),
    detailerCheckpointChanged: () => log.push('detailer'),
    clearAnalysis: () => log.push('clearAnalysis'),
    hideTagSuggestions: () => log.push('hideTagSuggestions'),
    hideNegativeSuggestions: () => log.push('hideNegativeSuggestions'),
    hideGridSuggestions: () => log.push('hideGridSuggestions'),
    hideSwapSuggestions: () => log.push('hideSwapSuggestions'),
    invalidateRefinePrompt: () => log.push('invalidateRefinePrompt'),
    showExamples: (v) => log.push(`showExamples:${v}`),
    showTagHelper: (v) => log.push(`showTagHelper:${v}`),
    showTagFinder: (v) => log.push(`showTagFinder:${v}`),
    checkpointName: (id) => `Name(${id})`,
  });
  new vm.Script(source, { filename: 'checkpoint-change.js' }).runInContext(ctx);
  return { ctx, els, log };
}

// 1. Full transition from previousModel -> nextModel retires panel/dialog/refine/adapter/epoch state.
{
  const { ctx, els, log } = makeEnv();
  ctx.checkpointChanged('model-a', 'model-c');

  assert.equal(ctx.modelSwitchError, null);
  assert.equal(els.confirmDialog.open, false);
  assert.equal(els.refineDialog.open, false);
  assert.equal(ctx.owned.steps, false);
  assert.equal(ctx.owned.cfg, false);
  assert.equal(ctx.samplingRestored, null);
  assert.equal(els.trueCfg.value, '');
  assert.equal(els.steps.value, '');
  assert.equal(els.cfg.value, '');
  assert.equal(ctx.unsentRefine, null);
  assert.equal(ctx.refineSource, null);
  assert.equal(ctx.refineReturn, null);
  assert.equal(els.gridResume.checked, false);
  assert.equal(ctx.pendingLora, '');
  assert.equal(els.lora.children.length, 1);
  assert.equal(els.lora.children[0].text, 'none');
  assert.equal(els.lora.children[0].value, '');

  assert.equal(ctx.comparePreviewEpoch, 2);
  assert.equal(ctx.tagMeasured, null);
  assert.equal(ctx.tagSlots, null);
  assert.equal(ctx.tagVerdicts.model, null);
  assert.equal(ctx.tagVerdicts.results.size, 0);
  assert.equal(ctx.tagMeasureEpoch, 3);
  assert.equal(ctx.tagValidationEpoch, 4);
  assert.equal(ctx.tagSuggestionEpoch, 5);
  assert.equal(ctx.tagEditorSuggestionEpoch, 6);
  assert.equal(ctx.refineEpoch, 7);
  assert.equal(ctx.previewEpoch, 8);
  assert.equal(ctx.loraEpoch, 9);
  assert.equal(ctx.lorasLoaded, false);
  assert.equal(ctx.lorasLive, false);
  assert.equal(ctx.loraRefusal, null);

  assert.ok(log.includes('assistant'));
  assert.ok(log.includes('keepSampling:model-a'));
  assert.ok(log.includes('retireResetUndo:1'));
  assert.ok(log.includes('edit:model-c'));
  assert.ok(log.includes('inpaint'));
  assert.ok(log.includes('outpaint'));
  assert.ok(log.includes('detailer'));
  assert.ok(log.includes('clearAnalysis'));
  assert.ok(log.includes('invalidateRefinePrompt'));
  assert.ok(log.includes('showExamples:false'));
  assert.ok(log.includes('showTagHelper:false'));
  assert.ok(log.includes('showTagFinder:false'));
  assert.ok(log.some((entry) => entry.startsWith('showError:true:The checkpoint changed. Reopen Refine')));
}

// 2. First load (previousModel falsy) bumps epochs & clears analysis/adapters but keeps panel/dialog state.
{
  const { ctx, els, log } = makeEnv();
  ctx.checkpointChanged(null);
  assert.equal(ctx.modelSwitchError, null);
  assert.equal(els.confirmDialog.open, true);
  assert.equal(els.refineDialog.open, true);
  assert.equal(els.steps.value, '30');
  assert.equal(ctx.refineSource.id, 7);
  assert.equal(ctx.pendingLora, 'my-lora.safetensors');
  assert.equal(ctx.loraEpoch, 9);
  assert.equal(ctx.lorasLoaded, false);
  assert.ok(log.includes('assistant'));
  assert.ok(log.includes('clearAnalysis'));
  assert.ok(!log.some((e) => e.startsWith('keepSampling:')));
  assert.ok(!log.includes('showExamples:false'));
}

// 3. submissionModelHold: exact model mismatch, matching model, revision mismatch, missing revision.
{
  const { ctx } = makeEnv();
  assert.match(
    ctx.submissionModelHold({ model: 'model-a', revision: 5 }),
    /Name\(model-a\)/,
  );
  assert.equal(ctx.submissionModelHold({ model: 'model-b', revision: 1 }), '');
  assert.match(
    ctx.submissionModelHold({ revision: 4 }),
    /checkpoint selection changed/,
  );
  assert.equal(ctx.submissionModelHold({ revision: 5 }), '');
  assert.equal(ctx.submissionModelHold({}), '');
}

console.log('passed');
"""


def test_gallery_batch_outline_matching(tmp_path: Path):
    _run_node(tmp_path, "gallery_batch", GALLERY_BATCH_SCRIPT)


def test_gallery_head_pointer_deferral(tmp_path: Path):
    _run_node(tmp_path, "gallery_head", GALLERY_HEAD_SCRIPT)


def test_job_queue_state_and_guards(tmp_path: Path):
    _run_node(tmp_path, "job_queue", JOB_QUEUE_SCRIPT)


def test_checkpoint_change_and_holds(tmp_path: Path):
    _run_node(tmp_path, "checkpoint_change", CHECKPOINT_CHANGE_SCRIPT)
