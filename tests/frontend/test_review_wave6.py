"""Regression tests for Wave 6 frontend review fixes (FE-CORE-01..04, FE-UI-04, FE-UI-06)."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[2] / "web"


def _run_node(script: str, *args: str) -> str:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    done = subprocess.run([node, "-e", script, *args], capture_output=True, text=True, check=False)
    assert done.returncode == 0, f"stderr:\n{done.stderr}\nstdout:\n{done.stdout}"
    return done.stdout


def test_comparison_payload_clears_cross_axes_and_then_refine():
    script = r"""
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const ctx = {
  els: { compareBatch: { value: '2' }, compareSeeds: { value: '4' } },
  gridPayload: () => ({
    prompt_mode: 'paired',
    size_axis: '1024x1024',
    then_refine: { strength: 0.3 },
    prompt_axis: 'a | b',
    steps_axis: '20, 30',
    cfg_axis: '3, 5',
    mu_axis: '1',
    lora_scale_axis: '0.5',
    seed_axis: '1, 2',
    negative_prompt: 'neg',
  }),
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), ctx);
vm.runInContext("analysisResult = { source: 'base prompt' };", ctx);
const payload = ctx.comparePayload([{ label: 'v1', prompt: 'p1' }, { label: 'v2', prompt: 'p2' }]);
assert.equal(payload.prompt_mode, 'cross');
assert.equal(payload.size_axis, '');
assert.equal(payload.then_refine, null);
assert.equal(payload.prompt_axis, '');
assert.equal(payload.steps_axis, '');
assert.equal(payload.cfg_axis, '');
assert.equal(payload.num_images, 2);
assert.equal(payload.seeds, 2);
"""
    _run_node(script, str(WEB / "scripts" / "comparison.js"))


def test_controlnet_submit_hold_ignores_disabled_lora_and_unsupported_references():
    script = r"""
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const ctx = {
  els: {
    width: { value: '1024' },
    height: { value: '1024' },
    steps: { value: '28' },
    cfg: { value: '5' },
    batch: { value: '1' },
    lora: { disabled: true, value: 'stale.safetensors' },
  },
  document: { getElementById: (id) => id === 'controlnet-mode' ? { value: 'canny' } : id === 'controlnet-enable' ? { checked: true } : { value: 'canny', checked: true } },
  lastDefaults: {},
  referenceSupported: false,
  referenceIds: [42],
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), ctx);
vm.runInContext(`
  controlNetOptions = { canny: { revision: 'rev1', reason: '' } };
  controlNetError = '';
  controlNetSpec = { mode: 'canny', source: 1, weight_revision: 'rev1' };
`, ctx);
assert.equal(ctx.controlNetSubmitHold(), '');
ctx.els.lora.disabled = false;
assert.match(ctx.controlNetSubmitHold(), /Clear the LoRA and references/);
ctx.els.lora.disabled = true;
ctx.referenceSupported = true;
assert.match(ctx.controlNetSubmitHold(), /Clear the LoRA and references/);
"""
    _run_node(script, str(WEB / "scripts" / "controlnet.js"))


def test_api_exempts_prompt_ticket_control_urls_from_advisory_revision_check():
    script = r"""
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const noop = () => {};
const fakeEl = () => ({ value: '', hidden: false, disabled: false, textContent: '', childNodes: [], dataset: {}, style: {}, classList: { add: noop, remove: noop, toggle: noop }, addEventListener: noop });
const ctx = {
  document: { getElementById: fakeEl, querySelector: () => null, querySelectorAll: () => [], addEventListener: noop },
  window: { addEventListener: noop, matchMedia: () => ({ matches: false, addEventListener: noop }) },
  localStorage: { getItem: () => null, setItem: noop, removeItem: noop },
  Headers,
  OFFLINE_MESSAGE: 'offline',
  readableDetail: (d) => String(d),
  goSignedOut: noop,
  fetch: async () => { vm.runInContext('modelRevision += 1;', ctx); return { ok: true, status: 200, json: async () => ({ ok: true }) }; },
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), ctx);
vm.runInContext('modelRevision = 2;', ctx);

(async () => {
  await ctx.api('/api/prompt/assist/abc/status');
  await ctx.api('/api/prompt/assist/abc/stop', { method: 'POST' });
  await ctx.api('/api/prompt/expand/abc/stop', { method: 'POST' });
  await assert.rejects(
    () => ctx.api('/api/prompt/check', { method: 'POST' }),
    (err) => err.status === 409,
  );
})().catch((err) => { console.error(err); process.exit(1); });
"""
    _run_node(script, str(WEB / "scripts" / "state.js"))


def test_png_text_chunks_skips_unknown_compressed_key_and_caps_inflate():
    script = r"""
const fs = require('node:fs');
const vm = require('node:vm');
const zlib = require('node:zlib');
const assert = require('node:assert/strict');

const ctx = {
  Blob,
  DecompressionStream,
  DataView,
  Uint8Array,
  TextDecoder,
  Set,
  console,
  els: {},
  showError: () => {},
  sayAtGenerate: () => {},
  usePngSettings: () => {},
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), ctx);

function buildChunk(type, payload) {
  const buf = Buffer.alloc(12 + payload.length);
  buf.writeUInt32BE(payload.length, 0);
  buf.write(type, 4, 'latin1');
  payload.copy(buf, 8);
  return buf;
}

(async () => {
  const bomb = zlib.deflateSync(Buffer.alloc(1024 * 1024 + 64, 0x41));
  const unknownPayload = Buffer.concat([Buffer.from('ignored\0\0', 'latin1'), bomb]);
  const knownPayload = Buffer.concat([Buffer.from('parameters\0\0', 'latin1'), bomb]);
  const sig = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
  const iend = buildChunk('IEND', Buffer.alloc(0));

  const unknownPng = Buffer.concat([sig, buildChunk('zTXt', unknownPayload), iend]);
  const parsedUnknown = await ctx.pngTextChunks(
    unknownPng.buffer.slice(unknownPng.byteOffset, unknownPng.byteOffset + unknownPng.byteLength),
    new Set(['parameters']),
  );
  assert.equal(parsedUnknown.ignored, '');

  const knownPng = Buffer.concat([sig, buildChunk('zTXt', knownPayload), iend]);
  await assert.rejects(
    () => ctx.pngTextChunks(
      knownPng.buffer.slice(knownPng.byteOffset, knownPng.byteOffset + knownPng.byteLength),
      new Set(['parameters']),
    ),
    /PNG_TEXT_TOO_LARGE/,
  );
})().catch((err) => { console.error(err); process.exit(1); });
"""
    _run_node(script, str(WEB / "scripts" / "png-settings.js"))


def test_outpaint_moved_on_guards_restart_and_closed_guard():
    script = r"""
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const ctx = {
  els: { lightbox: { open: false }, outpaintDialog: { open: true } },
  lbList: [],
  lbIndex: 0,
  document: { querySelectorAll: () => [] },
  saveOutpaintDraft: () => { throw new Error('should not save while open'); },
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), ctx);
const res = vm.runInContext(`
  const recA = { id: 1 };
  const recB = { id: 2 };
  outpaintSource = recA;
  outpaintSending = false;
  outpaintRan = false;
  const r1 = outpaintMovedOn(recA, false, true);
  const r2 = outpaintMovedOn(recB, false, true);
  els.outpaintDialog.open = false;
  const r3 = outpaintMovedOn(recA, false, true);
  els.outpaintDialog.open = true;
  outpaintClosed();
  [r1, r2, r3];
`, ctx);
assert.deepEqual([...res], [false, true, true]);
"""
    _run_node(script, str(WEB / "scripts" / "outpaint.js"))


def test_lightbox_cfg_filters_binned_and_deleted_images():
    script = r"""
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const gone = new Set([2, 3]);
const ctx = {
  isGone: (id) => gone.has(id),
  sameExcept: () => true,
  lbList: [],
  lbLadders: new Map(),
  lbCompareFor: () => null,
  asksFor: () => false,
  ladderAnswered: () => {},
  api: async () => ({ records: [{ id: 1 }, { id: 2 }, { id: 3 }, { id: 4 }] }),
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), ctx);
const res = ctx.ladderOf({ skip: [], of: (r) => r.id }, { id: 1 }, [{ id: 1 }, { id: 2 }, { id: 3 }, { id: 4 }]);
assert.deepEqual([...res.map((r) => r.id)], [1, 4]);
"""
    _run_node(script, str(WEB / "scripts" / "lightbox-cfg.js"))
