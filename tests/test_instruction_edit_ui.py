"""Instruction-edit Reuse and lineage in Node VM with inert page stubs.

These are source-level behavior checks only. They do not boot the app,
launch a browser or qualify layout, focus, accessibility or real rendering
(the browser smoke `smoke-instruction-edit` does).
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent

HARNESS = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const context = vm.createContext({ assert });
const load = (name) => vm.runInContext(fs.readFileSync(`web/scripts/${name}`, 'utf8'), context, { filename: name });
const run = (source) => vm.runInContext(source, context);
run(`
  class InertElement {
    constructor(value = '') {
      this.value = value; this.dataset = {}; this.attributes = new Map();
      this.title = ''; this.textContent = ''; this.disabled = false;
      this.classes = new Set();
      this.classList = {
        add: (name) => this.classes.add(name),
        remove: (name) => this.classes.delete(name),
        toggle: (name, on) => on ? this.classes.add(name) : this.classes.delete(name),
      };
    }
    setAttribute(key, value) { this.attributes.set(key, value); }
    getAttribute(key) { return this.attributes.get(key) ?? null; }
    removeAttribute(key) { this.attributes.delete(key); }
  }
  const buttons = [];
  const document = { createElement: () => new InertElement(), querySelectorAll: (selector) => {
    assert.equal(selector, '.reuse-settings'); return buttons;
  } };
  const els = {
    galleryError: new InertElement(), error: new InertElement(),
    prompt: new InertElement('unfinished draft'), negative: new InertElement('own negative'),
    seed: new InertElement('123'), width: new InertElement('1024'), height: new InertElement('768'),
    steps: new InertElement('31'), cfg: new InertElement('4'), mu: new InertElement('1.2'),
    trueCfg: new InertElement('2'), lora: new InertElement('own-adapter'), loraScale: new InertElement('0.7'),
  };
  const errors = [];
  const forbiddenCalls = [];
  function forbidden(name) { forbiddenCalls.push(name); throw new Error('unexpected side effect: ' + name); }
  function api() { return forbidden('source/network lookup'); }
  function writeBox() { return forbidden('prompt write'); }
  function dropPromptUndo() { return forbidden('drop prompt Undo'); }
  function panelState() { return forbidden('composer replacement'); }
  function setReferences() { return forbidden('reference replacement'); }
  function openRefine() { return forbidden('open Refine'); }
  function reuseInpaint() { return forbidden('open Inpaint'); }
  function reuseOutpaint() { return forbidden('open Outpaint'); }
  // Edit by instruction's Reuse (instruction-edit.js), recorded: it opens the
  // dialog and never the panel.
  const reusedEdits = [];
  async function reuseEdit(rec) { reusedEdits.push(rec); }
  function showError(reason, quiet, options) {
    assert.equal(quiet, false); assert.equal(options.slot, els.galleryError);
    errors.push(reason);
  }
  let loadedModel = 'running/checkpoint';
  function modelsDiffer(modelId) { return !!modelId && modelId !== loadedModel; }
  function checkpointName(modelId) { return modelId || ''; }
  function parseOutpaintKey() { return null; }
  let moreSeedsRefreshes = 0;
  function syncMoreSeedsTools() { moreSeedsRefreshes += 1; }
  const owned = { steps: true, cfg: true };
  let referenceIds = [8, 9];
  let pendingLora = 'own-pending-adapter';
  function editRecord(extra = {}) {
    return { id: 21, prompt: 'make it night', negative_prompt: null, seed: 7,
      width: 512, height: 512, model_id: 'editor/checkpoint',
      edit: { source: 17, recipe: 'kontext-v1', edit_source: { hash: 'ab'.repeat(32) } },
      edit_missing: false, edit_binned: false, execution: null, ...extra };
  }
`);
load('reuse.js');
load('gallery.js');
run(`
  const priorUndo = { remove: () => forbidden('remove existing Reuse Undo') };
  const priorNote = { lead: 'existing note', before: { draft: 'keep' }, after: { draft: 'keep' }, button: priorUndo };
  reuseNote = priorNote;
  reuseSaid = 'existing note';
  els.error.textContent = 'existing note with Undo';
  const originalDraft = JSON.stringify({ els, owned, referenceIds, pendingLora });
  function assertDraftIntact() {
    assert.equal(JSON.stringify({ els, owned, referenceIds, pendingLora }), originalDraft);
    assert.equal(reuseNote, priorNote); assert.equal(reuseNote.button, priorUndo);
    assert.equal(reuseSaid, 'existing note');
    assert.equal(forbiddenCalls.length, 0);
  }
`);
"""

# Lineage: facts.js, viewer.js, gallery.js and instruction-edit.js against
# elements that keep what is appended, so the rows read as text.
LINEAGE = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const context = vm.createContext({ assert });
const load = (name) => vm.runInContext(fs.readFileSync(`web/scripts/${name}`, 'utf8'), context, { filename: name });
const run = (source) => vm.runInContext(source, context);
run(`
  class Node {
    constructor(tag) {
      this.tag = tag; this.kids = []; this.own = ''; this.className = ''; this.title = '';
      this.dataset = {}; this.attributes = new Map(); this.style = {}; this.classes = new Set();
      this.classList = {
        add: (name) => this.classes.add(name),
        remove: (name) => this.classes.delete(name),
        toggle: (name, on) => on ? this.classes.add(name) : this.classes.delete(name),
        contains: (name) => this.classes.has(name),
      };
    }
    append(...items) { this.kids.push(...items); }
    get textContent() { return this.own + this.kids.map((k) => (typeof k === 'string' ? k : k.textContent)).join(''); }
    set textContent(text) { this.kids = []; this.own = String(text); }
    setAttribute(key, value) { this.attributes.set(key, value); }
    getAttribute(key) { return this.attributes.get(key) ?? null; }
    buttons() { return this.kids.flatMap((k) => (typeof k === 'string' ? [] : [...(k.tag === 'button' ? [k] : []), ...k.buttons()])); }
  }
  const document = { createElement: (tag) => new Node(tag) };
  const els = {};
  let loadedModel = 'black-forest-labs/FLUX.1-Kontext-dev';
  const lbList = []; const galleryRecords = []; const viewerRecords = [];
  const restored = []; const opened = [];
  function restoreImages(ids) { restored.push(...ids); }
  // Bin-write ownership is covered separately; this lineage fixture has no
  // write in flight and verifies the exact source given to the button port.
  function syncBinWriteButton(button, ids) {
    assert.deepEqual(ids, [17]);
    button.setAttribute('aria-disabled', 'false');
  }
  function openLightbox(rec, list) { opened.push([rec.id, list.map((r) => r.id)]); }
  function checkpointName(id) { return (id ?? '').split('/').pop(); }
  function edited(extra = {}) {
    return { id: 21, prompt: 'make it night', negative_prompt: null, seed: 7, width: 512, height: 512,
      steps: 28, guidance_scale: 2.5, true_cfg: null, mu: null, reference: null, lora: null, refine: null,
      model_id: 'black-forest-labs/FLUX.1-Kontext-dev', quantization: 'fp8', duration_ms: 1200,
      created_at: '2026-10-27T08:00:00+00:00', run_id: 'abc', job_id: 'j1', batch: 1,
      edit: { source: 17, recipe: 'kontext-v1', edit_source: { hash: 'ab'.repeat(32) } },
      edit_missing: false, edit_binned: false, ...extra };
  }
`);
load('gallery.js');
load('facts.js');
load('viewer.js');
load('instruction-edit.js');
"""


def _node(source: str, harness: str = HARNESS) -> None:
    # Run from a script file, never a long inline `node -e`, which Defender
    # has blocked before (ee976f2); the file goes in a fresh temporary folder.
    node = shutil.which("node")
    assert node is not None, "Node is required for classic-script source checks"
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / "instruction_edit_ui.cjs"
        script.write_text(harness + source, encoding="utf-8")
        done = subprocess.run(
            [node, str(script)], cwd=ROOT, capture_output=True,
            text=True, encoding="utf-8", timeout=20,
        )
    assert done.returncode == 0, done.stdout + done.stderr


def test_reuse_of_a_resolved_edit_opens_the_dialog_and_never_writes_the_composer():
    _node(r"""
run(`
  const rec = editRecord();
  assert.equal(executionReuseReason(rec), '');
  assert.equal(refuseExecutionReuse(rec), false);
  reuse(rec);
  assert.deepEqual(reusedEdits, [rec]);
  // The panel never takes an edit, by any road: its instruction is about its source.
  reuseIntoPanel(rec, true);
  reuseIntoPanel(rec, false, 'imported PNG', { name: 'saved.png', sampling: false });
  assert.equal(errors.length, 2);
  assert.ok(errors.every((reason) => /never goes into the generation panel/.test(reason)));
  assert.equal(reusedEdits.length, 1);
  assertDraftIntact();
`);
""")


def test_unresolved_missing_and_binned_edits_are_held_with_words_before_any_lookup():
    _node(r"""
run(`
  const held = [
    [editRecord({ edit: { source: null, recipe: 'kontext-v1' } }), /never resolved to a gallery image/],
    [editRecord({ edit_missing: true }), /#17, the source this was edited from, has been deleted/],
    [editRecord({ edit_missing: true, edit_binned: true }), /#17, the source this was edited from, is in the recycle bin; restore it/],
    [editRecord({ edit: { source: 17, recipe: 'kontext-1024-v1' } }), /1024-square FLUX[.]1 Kontext/],
  ];
  for (const [rec, words] of held) {
    assert.match(executionReuseReason(rec), words);
    assert.equal(refuseExecutionReuse(rec), true);
    reuse(rec);
    reuseIntoPanel(rec, true);
    assertDraftIntact();
  }
  assert.equal(reusedEdits.length, 0);
  assert.equal(errors.length, 12);
  assert.match(errors[0], /never resolved/);
`);
""")


def test_edit_reuse_buttons_follow_their_source_across_refreshes():
    _node(r"""
run(`
  for (const compact of [false, true]) {
    const button = reuseButton(editRecord(), compact);
    buttons.push(button);
    assert.equal(button.dataset.reuseEdit, 'true');
    assert.equal(button.dataset.reuseEditSource, 17);
    assert.equal(button.getAttribute('aria-disabled'), null);
    assert.equal(button.getAttribute('aria-label'), 'Reuse instruction edit');
    assert.match(button.title, /Open Edit by instruction… on #17/);
    button.onclick();
  }
  assert.equal(reusedEdits.length, 2);
  // Another checkpoint loaded changes nothing: the dialog says what runs it.
  for (const model of ['running/checkpoint', 'editor/checkpoint', null]) {
    loadedModel = model;
    syncReuseButtons();
    for (const button of buttons) {
      assert.equal(button.getAttribute('aria-disabled'), null);
      assert.equal(button.getAttribute('aria-label'), 'Reuse instruction edit');
      assert.equal(button.classes.has('model-mismatch'), false);
    }
  }
  // Its source binned (forgetImages writes the data attributes): held, saying
  // why; restored: live again.
  for (const button of buttons) { button.dataset.reuseEditGone = 'true'; button.dataset.reuseEditBinned = 'true'; }
  syncReuseButtons();
  for (const button of buttons) {
    assert.equal(button.getAttribute('aria-disabled'), 'true');
    assert.equal(button.getAttribute('aria-label'), 'Reuse instruction edit (unavailable)');
    assert.equal(button.disabled, false);
    assert.match(button.title, /recycle bin; restore it to reopen the edit/);
  }
  for (const button of buttons) { button.dataset.reuseEditGone = 'false'; button.dataset.reuseEditBinned = 'false'; }
  syncReuseButtons();
  for (const button of buttons) assert.equal(button.getAttribute('aria-disabled'), null);
  assert.equal(moreSeedsRefreshes, 5);
  assert.equal(errors.length, 0);
  assertDraftIntact();
`);
""")


def test_an_unresolved_edit_stays_held_through_a_refresh_and_absent_edit_keeps_legacy_reasons():
    _node(r"""
run(`
  for (const execution of [null, undefined, {}, { compilation: null, attention_backend: null, step_cache: null }]) {
    const rec = editRecord({ edit: null, execution });
    assert.equal(executionReuseReason(rec), '');
    assert.equal(refuseExecutionReuse(rec), false);
  }
  assert.match(executionReuseReason(editRecord({ edit: null, execution: { step_cache: 'fbc-005-v1' } })),
    /execution recipe that is unavailable/);
  const unresolved = reuseButton(editRecord({ edit: { source: null, recipe: 'kontext-v1' } }));
  buttons.push(unresolved);
  syncReuseButtons();
  assert.equal(unresolved.dataset.reuseEditSource, '');
  assert.equal(unresolved.getAttribute('aria-disabled'), 'true');
  assert.match(unresolved.title, /never resolved/);
  const larger = reuseButton(editRecord({ edit: { source: 17, recipe: 'kontext-1024-v1' } }));
  buttons.push(larger);
  syncReuseButtons();
  assert.equal(larger.dataset.reuseEditRecipe, 'kontext-1024-v1');
  assert.equal(larger.getAttribute('aria-disabled'), 'true');
  assert.match(larger.title, /1024-square FLUX[.]1 Kontext/);
  const button = new InertElement();
  syncReuseButton(button, editRecord({ edit_missing: true }));
  assert.equal(button.getAttribute('aria-disabled'), 'true');
  syncReuseButton(button, editRecord({ edit: null, model_id: loadedModel }));
  buttons.push(button);
  assert.equal(button.dataset.reuseEdit, 'false');
  syncReuseButtons();
  assert.equal(button.getAttribute('aria-disabled'), null);
  assert.equal(button.getAttribute('aria-label'), 'Reuse settings');
  assert.equal(errors.length, 0);
  assertDraftIntact();
`);
""")


def test_facts_viewer_and_titles_name_the_edit_source_gone_or_not():
    _node(r"""
run(`
  // Plain substrings: a backslash in this template literal would be eaten.
  const has = (text, part) => assert.ok(text.includes(part), JSON.stringify(text) + ' lacks ' + JSON.stringify(part));
  const rec = edited();
  const facts = factsList(rec);
  has(facts.textContent, 'Edited from#17Recipe');
  has(facts.textContent, 'Sampling28 steps · guidance 2.5Edited');
  has(facts.textContent, 'Recipekontext-v1 · FLUX.1 Kontext [dev]');
  assert.ok(!facts.textContent.includes('no Mu') && !facts.textContent.includes('CFG'));
  const link = facts.buttons().find((b) => b.textContent === '#17');
  assert.ok(link, 'the source is a button');
  galleryRecords.push({ id: 17 });
  link.onclick();
  assert.deepEqual(opened, [[17, [17, 21]]]);
  has(settingsLine(rec), 'edit of #17, seed 7');
  assert.equal(passLineage(rec).textContent, '✐ Instruction edit of #17');
  assert.equal(cardTitle(rec), '#21 · 512×512 · seed 7 · edit of #17' + String.fromCharCode(10) + 'make it night');

  const binned = edited({ edit_missing: true, edit_binned: true });
  const binnedFacts = factsList(binned);
  has(binnedFacts.textContent, 'Edited from#17 (in the recycle bin) · Restore');
  binnedFacts.buttons().find((b) => b.textContent === 'Restore').onclick();
  assert.deepEqual(restored, [17]);
  has(settingsLine(binned), 'edit of #17 (in the recycle bin), ');
  assert.equal(passLineage(binned).textContent, '✐ Instruction edit of #17 (in the recycle bin)');

  const deleted = edited({ edit_missing: true });
  const deletedFacts = factsList(deleted);
  has(deletedFacts.textContent, 'Edited from#17 (deleted)Recipe');
  assert.equal(deletedFacts.buttons().some((b) => b.textContent === 'Restore' || b.textContent === '#17'), false);
  has(cardTitle(deleted), ' · edit of #17 (deleted)');
  has(factsList(edited({ edit: { source: null, recipe: 'kontext-v1' } })).textContent, 'Edited froman unresolved source');
`);
""", harness=LINEAGE)


# The dialog's draft across a checkpoint switch: instruction-edit.js alone
# against elements that keep what is written, the page's other parts inert.
SWITCH = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const context = vm.createContext({ assert });
const load = (name) => vm.runInContext(fs.readFileSync(`web/scripts/${name}`, 'utf8'), context, { filename: name });
const run = (source) => vm.runInContext(source, context);
run(`
  class InertElement {
    constructor() {
      this.value = ''; this.hidden = false; this.textContent = ''; this.title = ''; this.alt = '';
      this.placeholder = ''; this.attributes = new Map(); this.open = false; this.scrollTop = 0;
      this.style = { setProperty: () => {} };
      this.classList = { add: () => {}, remove: () => {} };
    }
    setAttribute(key, value) { this.attributes.set(key, String(value)); }
    getAttribute(key) { return this.attributes.get(key) ?? null; }
    removeAttribute(key) { this.attributes.delete(key); }
    focus() {}
    showModal() { this.open = true; }
    close() { this.open = false; editClosed(); }
  }
  const els = new Proxy({}, { get: (made, key) => (made[key] ??= new InertElement()) });
  els.lightbox.open = false;
  const document = { querySelectorAll: () => [], activeElement: null, body: null };
  let loadedModel = 'black-forest-labs/FLUX.1-Krea-dev';
  let submitting = false; let busy = false; let serverOffline = false;
  const binnedIds = new Set();
  const pointedAt = [];
  function refuseBinned() { return false; }
  function lightboxPlace() { return null; }
  function closeLightbox() {}
  function showError() {}
  function submitHold() { return ''; }
  function syncSubmitButtons() {}
  function checkpointName(id) { return (id ?? '').split('/').pop(); }
  function replaceBoxText(box, text) { box.value = text; }
  function showModelPickerAt(id) { pointedAt.push(id); }
  function showModelPicker() { throw new Error('Open Models… must point the picker at the editor'); }
  function setTimeout() { return 0; }
  function clearTimeout() {}
  const source = { id: 2, width: 256, height: 256, seed: 5, model_id: 'black-forest-labs/FLUX.1-Krea-dev', url: '/i/2.png' };
`);
load('instruction-edit.js');
"""


def test_instruction_survives_switch_to_the_editor():
    _node(r"""
run(`
  // Written on another checkpoint, with every box typed in, then Open Models….
  openEdit(source);
  assert.equal(els.editDialog.open, true);
  assert.equal(els.editDraft.hidden, true);
  els.editInstruction.value = 'make it autumn';
  els.editSeed.value = '11'; els.editSteps.value = '30'; els.editGuidance.value = '3';
  editOpenModels();
  assert.equal(els.editDialog.open, false);
  assert.deepEqual(pointedAt, [EDIT_MODEL_ID]);
  assert.equal(editKept.get(2).model, 'black-forest-labs/FLUX.1-Krea-dev');

  // A switch to the editor carries the instruction and seed, not the numbers.
  editCheckpointChanged(EDIT_MODEL_ID);
  loadedModel = EDIT_MODEL_ID;
  assert.deepEqual(JSON.parse(JSON.stringify(editKept.get(2))), { model: EDIT_MODEL_ID, carried: true,
    values: { instruction: 'make it autumn', seed: '11', steps: '', guidance: '' } });
  openEdit(source);
  assert.equal(els.editInstruction.value, 'make it autumn');
  assert.equal(els.editSeed.value, '11');
  assert.equal(els.editSteps.value, '');
  assert.equal(els.editGuidance.value, '');
  assert.equal(els.editDraft.hidden, false);
  assert.equal(els.editDraft.textContent, 'Your unsent instruction and seed for #2, carried to FLUX.1 Kontext [dev].');
  assert.equal(editKept.has(2), false);

  // Closed again on the editor, then a switch away: nothing is offered there.
  els.editDialog.close();
  assert.equal(editKept.get(2).model, EDIT_MODEL_ID);
  editCheckpointChanged('black-forest-labs/FLUX.1-Krea-dev');
  assert.equal(editKept.size, 0);

  // Only numbers typed: no instruction or seed to carry, so nothing comes back.
  loadedModel = 'black-forest-labs/FLUX.1-Krea-dev';
  openEdit(source);
  els.editSteps.value = '30';
  els.editDialog.close();
  assert.equal(editKept.has(2), true);
  editCheckpointChanged(EDIT_MODEL_ID);
  assert.equal(editKept.size, 0);
`);
""", harness=SWITCH)


def test_the_held_aspect_is_the_sources_and_never_the_models_note():
    _node(r"""
run(`
  loadedModel = EDIT_MODEL_ID;
  openEdit({ ...source, id: 3, width: 768, height: 512 });
  const words = 'Only square sources are qualified for instruction editing (512x512); this 3:2 source would render at 576x384, which is not measured.';
  editPreview = { available: false, reason: words, source_reason: words, width: 576, height: 384, steps: 28, guidance_scale: 2.5 };
  syncEditDialog();
  assert.equal(editCapabilityReason(), '');
  assert.equal(els.editUnavailable.hidden, true);
  assert.equal(els.editPreview.textContent, words);
  assert.equal(els.editRun.getAttribute('aria-disabled'), 'true');
  assert.equal(els.editRun.title, words);
  // The server's own reason first, in the Models note; the source's still said.
  editPreview = { ...editPreview, reason: 'Instruction editing is not available on this backend.' };
  syncEditDialog();
  assert.equal(els.editUnavailable.hidden, false);
  assert.equal(els.editUnavailableText.textContent, 'Instruction editing is not available on this backend.');
  assert.equal(els.editOpenModels.hidden, true);
  assert.equal(els.editPreview.textContent, words);
  assert.equal(els.editRun.title, 'Instruction editing is not available on this backend.');
  // On another checkpoint, Open Models… is shown so the user can switch to Kontext.
  loadedModel = 'black-forest-labs/FLUX.1-Krea-dev';
  syncEditDialog();
  assert.equal(els.editUnavailable.hidden, false);
  assert.equal(els.editOpenModels.hidden, false);
`);
""", harness=SWITCH)


def test_reuse_label_names_every_pass_kind():
    _node(r"""
run(`
  const binnedIds = new Set();
  const deletedIds = new Set();
  const sourceGoneWords = ({ id }, state) => '#' + id + ' is ' + state;
  const tiledRefineCapabilityReason = () => '';
  assert.equal(reuseLabel(null), 'Reuse settings');
  assert.equal(reuseLabel({ id: 1, prompt: 'plain' }), 'Reuse settings');
  assert.equal(reuseLabel({ id: 2, refine: 1 }), 'Reuse pass…');
  assert.equal(reuseLabel({ id: 2, refine: 1, refine_missing: true }), 'Reuse settings');
  assert.equal(reuseLabel({ id: 3, refine: 1, mask: 'aa'.repeat(32) }), 'Reuse inpaint…');
  assert.equal(reuseLabel({ id: 4, refine: 1, mask: 'aa'.repeat(32), outpaint: { left: 64 } }), 'Reuse outpaint…');
  assert.equal(reuseLabel({ id: 5, tiled_refine: { source: 1 } }), 'Reuse Tiled Refine…');
  assert.equal(reuseLabel({ id: 5, tiled_refine: { source: 1 }, tiled_refine_missing: true }), 'Reuse Tiled Refine');
  assert.equal(reuseLabel(editRecord()), 'Reuse instruction edit…');
  assert.equal(reuseLabel(editRecord({ edit_missing: true })), 'Reuse instruction edit');
`);
""")


def test_the_drift_line_is_the_guides_measured_sentence():
    from html.parser import HTMLParser

    from backend.guides import _KONTEXT_DRIFT

    class Drift(HTMLParser):
        def __init__(self):
            super().__init__()
            self.inside = False
            self.text = []

        def handle_starttag(self, tag, attrs):
            self.inside = self.inside or dict(attrs).get("id") == "edit-drift"

        def handle_endtag(self, tag):
            if tag == "p":
                self.inside = False

        def handle_data(self, data):
            if self.inside:
                self.text.append(data)

    parser = Drift()
    from backend import page_html

    parser.feed(page_html.render_index(ROOT / "web"))
    assert "".join(parser.text) == _KONTEXT_DRIFT
