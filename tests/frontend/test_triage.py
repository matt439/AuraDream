"""Triage dialog state machine and key bindings (web/scripts/triage.js).

Runs triage.js directly in Node vm with the real page-helpers.js keyboard
guards and no browser or server.
"""
from __future__ import annotations

from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]

SCRIPT = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = process.argv[2];
const read = (name) => fs.readFileSync(path.join(root, 'web', 'scripts', name), 'utf8').replace(/\r\n/g, '\n');

const helpersSrc = read('page-helpers.js');
const triageSrc = read('triage.js');

const sandbox = vm.createContext({
  console,
  galleryRecords: [],
  viewerRecords: [],
  binMode: false,
  total: 0,
  galleryMore: false,
  els: { galleryError: { hidden: true, textContent: '' } },
  $: () => null,
});

new vm.Script(helpersSrc, { filename: 'page-helpers.js' }).runInContext(sandbox);
new vm.Script(triageSrc, { filename: 'triage.js' }).runInContext(sandbox);

const recs = [
  { id: 101, prompt: 'a cat in snow', favorite: false, width: 1024, height: 1024, seed: 1, model_id: 'm1', steps: 20, guidance_scale: 3.5 },
  { id: 102, prompt: 'a dog in rain', favorite: true, width: 1024, height: 1024, seed: 2, model_id: 'm1', steps: 20, guidance_scale: 3.5 },
  { id: 103, prompt: 'a fox in fog', favorite: false, width: 1024, height: 1024, seed: 3, model_id: 'm1', steps: 20, guidance_scale: 3.5 },
];

// createTriageState, triageCounts, triageCurrent, triageBest
const state = sandbox.createTriageState(recs, { total: 40, hasMore: true });
assert.equal(state.items.length, 3);
assert.notEqual(state.items[0], recs[0], 'snapshot must shallow-copy records');
assert.equal(state.index, 0);
assert.equal(state.decisions.size, 0);
assert.equal(state.undoStack.length, 0);
assert.equal(state.bestId, null);
assert.equal(state.comparing, false);
assert.equal(state.zoom, 'fit');
assert.equal(state.busy, false);
assert.equal(state.total, 40);
assert.equal(state.hasMore, true);
assert.deepEqual(
  { ...sandbox.triageCounts(state) },
  { kept: 0, binned: 0, skipped: 0, remaining: 3, total: 3 },
);
assert.equal(sandbox.triageCurrent(state).id, 101);
assert.equal(sandbox.triageBest(state), null);

// Keep -> Undo restores prevFavorite (false -> true -> false)
const keepEntry1 = sandbox.triageApplyDecision(state, 'keep', sandbox.triageCurrent(state));
assert.equal(keepEntry1.kind, 'keep');
assert.equal(keepEntry1.prevFavorite, false);
assert.equal(state.items[0].favorite, true);
assert.equal(state.decisions.get(101), 'keep');
assert.equal(state.index, 1);
assert.deepEqual(
  { ...sandbox.triageCounts(state) },
  { kept: 1, binned: 0, skipped: 0, remaining: 2, total: 3 },
);

const popped1 = sandbox.triageUndoEntry(state);
assert.equal(popped1.id, 101);
sandbox.triageRevertEntry(state, popped1);
assert.equal(state.items[0].favorite, false, 'Keep -> Undo must restore prevFavorite=false');
assert.equal(state.decisions.has(101), false);
assert.equal(state.index, 0);

// Keep -> Undo restores prevFavorite (true -> true -> true)
sandbox.triageMove(state, 1);
assert.equal(sandbox.triageCurrent(state).id, 102);
const keepEntry2 = sandbox.triageApplyDecision(state, 'keep', sandbox.triageCurrent(state));
assert.equal(keepEntry2.prevFavorite, true);
assert.equal(state.items[1].favorite, true);
assert.equal(state.index, 2);
const popped2 = sandbox.triageUndoEntry(state);
sandbox.triageRevertEntry(state, popped2);
assert.equal(state.items[1].favorite, true, 'Keep -> Undo must restore prevFavorite=true');
assert.equal(state.decisions.has(102), false);
assert.equal(state.index, 1);

// Set Best -> Bin Best clears bestId & comparing -> Undo restores entry & Best
const bestEntry = sandbox.triageApplyDecision(state, 'best', sandbox.triageCurrent(state));
assert.equal(bestEntry.kind, 'best');
assert.equal(state.bestId, 102);
assert.equal(state.index, 1, 'Set Best must not advance index');
assert.equal(sandbox.triageBest(state).id, 102);

state.comparing = true;
const binEntry = sandbox.triageApplyDecision(state, 'bin', sandbox.triageCurrent(state));
assert.equal(binEntry.kind, 'bin');
assert.equal(binEntry.prevBestId, 102);
assert.equal(state.decisions.get(102), 'bin');
assert.equal(state.bestId, null, 'Binning Best must clear bestId');
assert.equal(state.comparing, false, 'Binning Best must clear comparing');
assert.equal(sandbox.triageBest(state), null);
assert.equal(state.index, 2);

const undoneBin = sandbox.triageUndoEntry(state);
assert.equal(undoneBin.kind, 'bin');
sandbox.triageRevertEntry(state, undoneBin);
assert.equal(state.decisions.has(102), false);
assert.equal(state.bestId, 102, 'Undoing bin of Best restores bestId');
assert.equal(state.index, 1);

// Best marked binned externally also clears in triageBest
state.items[1].binned_at = '2026-12-25T00:00:00Z';
state.comparing = true;
assert.equal(sandbox.triageBest(state), null);
assert.equal(state.bestId, null);
assert.equal(state.comparing, false);
delete state.items[1].binned_at;

// Undoing Set Best restores prevBestId (null)
const undoneBest = sandbox.triageUndoEntry(state);
assert.equal(undoneBest.kind, 'best');
sandbox.triageRevertEntry(state, undoneBest);
assert.equal(state.bestId, null);

// Skip -> Prev -> Resume
sandbox.triageMove(state, -10);
assert.equal(state.index, 0);
sandbox.triageApplyDecision(state, 'skip', sandbox.triageCurrent(state));
assert.equal(state.decisions.get(101), 'skip');
assert.equal(state.index, 1);
sandbox.triageMove(state, -1);
assert.equal(state.index, 0);
assert.equal(sandbox.triageCurrent(state).id, 101);
sandbox.triageMove(state, 1);
assert.equal(sandbox.triageCurrent(state).id, 102);
sandbox.triageMove(state, 10);
assert.equal(state.index, 3, 'move clamps at items.length for done state');
assert.equal(sandbox.triageCurrent(state), null);
assert.deepEqual(
  { ...sandbox.triageCounts(state) },
  { kept: 0, binned: 0, skipped: 1, remaining: 2, total: 3 },
);

// triageAppendItems preserves decisions and skips duplicates / binned rows
const added = sandbox.triageAppendItems(state, [
  { id: 101, prompt: 'dup' },
  { id: 104, prompt: 'binned', binned_at: '2026-12-25T00:00:00Z' },
  { id: 105, prompt: 'new item', favorite: false },
], { total: 42, hasMore: false });
assert.equal(added, 1);
assert.equal(state.items.length, 4);
assert.equal(state.decisions.get(101), 'skip');
assert.equal(state.total, 42);
assert.equal(state.hasMore, false);

// triageKeyAction mappings and guards
const keyEvt = (key, extra = {}) => ({
  key,
  repeat: false,
  ctrlKey: false,
  metaKey: false,
  altKey: false,
  defaultPrevented: false,
  isComposing: false,
  keyCode: 0,
  target: { closest: () => null, isContentEditable: false },
  ...extra,
});

const expected = [
  ['f', 'keep'],
  ['F', 'keep'],
  ['k', 'keep'],
  ['K', 'keep'],
  [' ', 'skip'],
  ['ArrowRight', 'skip'],
  ['x', 'bin'],
  ['X', 'bin'],
  ['Delete', 'bin'],
  ['b', 'best'],
  ['B', 'best'],
  ['c', 'compare'],
  ['C', 'compare'],
  ['z', 'undo'],
  ['Z', 'undo'],
  ['ArrowLeft', 'prev'],
  ['0', 'fit'],
  ['1', 'one'],
  ['q', null],
  ['Enter', null],
];
for (const [k, act] of expected) {
  assert.equal(sandbox.triageKeyAction(keyEvt(k)), act, `key ${JSON.stringify(k)}`);
}

// Guards: repeat, Ctrl/Meta/Alt, defaultPrevented, isComposing, input/textarea/select/contentEditable
assert.equal(sandbox.triageKeyAction(keyEvt('f', { repeat: true })), null);
assert.equal(sandbox.triageKeyAction(keyEvt('f', { ctrlKey: true })), null);
assert.equal(sandbox.triageKeyAction(keyEvt('z', { metaKey: true })), null);
assert.equal(sandbox.triageKeyAction(keyEvt('x', { altKey: true })), null);
assert.equal(sandbox.triageKeyAction(keyEvt('c', { defaultPrevented: true })), null);
assert.equal(sandbox.triageKeyAction(keyEvt('b', { isComposing: true })), null);
assert.equal(sandbox.triageKeyAction(keyEvt('k', { keyCode: 229 })), null);
for (const tag of ['input', 'textarea', 'select']) {
  const target = { closest: (sel) => sel.includes(tag) ? {} : null, isContentEditable: false };
  assert.equal(sandbox.triageKeyAction(keyEvt('x', { target })), null, `editing ${tag}`);
}
assert.equal(sandbox.triageKeyAction(keyEvt('f', {
  target: { closest: () => null, isContentEditable: true },
})), null, 'contentEditable');

// Async keep -> undo against real backend endpoint shape
(async () => {
  const calls = [];
  const favBox = { setAttribute() {}, title: '' };
  const s = vm.createContext({
    console,
    URLSearchParams,
    favoriteWriteIds: new Set(),
    binWriteIds: new Set(),
    galleryRecords: [{ id: 10, prompt: 'one', favorite: false, width: 512, height: 512, seed: 7, model_id: 'm1', steps: 10, guidance_scale: 1 }],
    viewerRecords: [],
    binMode: false,
    total: 1,
    galleryMore: false,
    els: { galleryError: { hidden: true, textContent: '' } },
    $: (id) => (id === 'btn-triage' ? favBox : null),
    api: async (url, opts) => {
      calls.push({ url, opts });
      if (url === '/api/images/bin') return { binned: [10], already: [], missing: [] };
      if (url === '/api/images/restore') return { restored: [10], not_binned: [], missing: [] };
      return { id: 10 };
    },
    markFavorite: (id, value) => calls.push({ markFavorite: [id, value] }),
    forgetImages: (ids, opts) => calls.push({ forgetImages: [ids, opts] }),
    unforgetImages: (ids) => calls.push({ unforgetImages: ids }),
    keepBinned: (rec) => calls.push({ keepBinned: rec.id }),
    loadRuns: () => {},
    syncBin: () => {},
    syncFavoriteWriteHolds: () => {},
    syncBinWriteHolds: () => {},
    favoriteWriteReason: () => '',
    binWriteReason: () => '',
    imageGone: () => false,
    imageBinned: () => false,
    checkpointName: (id) => id,
    plural: (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`,
  });
  new vm.Script(helpersSrc, { filename: 'page-helpers.js' }).runInContext(s);
  new vm.Script(triageSrc, { filename: 'triage.js' }).runInContext(s);
  new vm.Script('triageState = createTriageState(galleryRecords, { total: 1, hasMore: false });').runInContext(s);

  const norm = (v) => JSON.parse(JSON.stringify(v));
  await s.triageKeep();
  assert.equal(calls[0].url, '/api/images/10/favorite?value=true');
  assert.deepEqual(norm(calls[1]), { markFavorite: [10, true] });

  await s.triageUndo();
  assert.equal(calls[2].url, '/api/images/10/favorite?value=false');
  assert.deepEqual(norm(calls[3]), { markFavorite: [10, false] });

  await s.triageBin();
  assert.equal(calls[4].url, '/api/images/bin');
  assert.deepEqual(JSON.parse(calls[4].opts.body), { ids: [10] });
  assert.deepEqual(norm(calls[5]), { keepBinned: 10 });
  assert.deepEqual(norm(calls[6]), { forgetImages: [[10], { binned: true }] });

  await s.triageUndo();
  assert.equal(calls[7].url, '/api/images/restore');
  assert.deepEqual(JSON.parse(calls[7].opts.body), { ids: [10] });
  assert.deepEqual(norm(calls[8]), { unforgetImages: [10] });

  console.log('passed');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""


def test_triage_state_and_keys(tmp_path: Path):
    node = shutil.which("node")
    assert node is not None, "Node is required for the triage frontend checks"
    script = tmp_path / "triage.cjs"
    script.write_text(SCRIPT, encoding="utf-8")
    result = subprocess.run(
        [node, str(script), str(ROOT)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    assert "passed" in result.stdout
