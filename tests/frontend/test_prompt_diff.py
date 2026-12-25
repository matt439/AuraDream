"""Standalone prompt-diff.js tokenizer, bounded LCS diff, summary and safe DOM."""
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
const source = fs.readFileSync(path.join(root, 'web', 'scripts', 'prompt-diff.js'), 'utf8');

// Static hygiene: no innerHTML, no Node globals, strict classic script.
assert.match(source, /'use strict';/);
assert.doesNotMatch(source, /\binnerHTML\b|\bouterHTML\b|\binsertAdjacentHTML\b/);
assert.doesNotMatch(source, /\brequire\b|\bmodule\.exports\b|\bprocess\./);
assert.ok(source.split(/\r?\n/).length < 220, 'prompt-diff.js should stay under 220 lines');

function makeMockDocument() {
  class MockNode {
    constructor(nodeType, nodeName, text = '') {
      this.nodeType = nodeType;
      this.nodeName = nodeName;
      this.className = '';
      this.hidden = false;
      this.style = {};
      this.attrs = {};
      this.children = [];
      this._text = text;
    }
    get textContent() {
      if (this.nodeType === 3) return this._text;
      return this.children.map((c) => c.textContent).join('') || this._text;
    }
    set textContent(value) {
      this.children = [];
      this._text = String(value ?? '');
    }
    appendChild(child) {
      this.children.push(child);
      return child;
    }
    setAttribute(name, value) {
      this.attrs[name] = String(value);
    }
    getAttribute(name) {
      return this.attrs[name];
    }
  }
  return {
    createElement: (tag) => new MockNode(1, String(tag).toUpperCase()),
    createTextNode: (text) => new MockNode(3, '#text', String(text ?? '')),
  };
}

function collect(node, pred, out = []) {
  if (pred(node)) out.push(node);
  for (const child of node.children || []) collect(child, pred, out);
  return out;
}

const document = makeMockDocument();
const sandbox = vm.createContext({ document });
new vm.Script(
  source
    + '\nthis.PROMPT_DIFF_MAX_TOKENS = PROMPT_DIFF_MAX_TOKENS;'
    + '\nthis.promptDiffMode = promptDiffMode;'
    + '\nthis.tokenizePromptForDiff = tokenizePromptForDiff;'
    + '\nthis.promptDiffKey = promptDiffKey;'
    + '\nthis.promptDiffTokens = promptDiffTokens;'
    + '\nthis.promptDiffSummary = promptDiffSummary;'
    + '\nthis.renderPromptDiff = renderPromptDiff;',
  { filename: 'prompt-diff.js' },
).runInContext(sandbox);

const {
  PROMPT_DIFF_MAX_TOKENS,
  promptDiffMode,
  tokenizePromptForDiff,
  promptDiffKey,
  promptDiffTokens,
  promptDiffSummary,
  renderPromptDiff,
} = sandbox;

assert.equal(PROMPT_DIFF_MAX_TOKENS, 400);

// 1. Identical prompts -> no changes, container hidden and cleared.
const same = promptDiffTokens('a red fox in snow', 'a red fox in snow');
assert.equal(same.mode, 'words');
assert.equal(same.truncated, false);
assert.equal(same.added, 0);
assert.equal(same.removed, 0);
assert.equal(same.same, 5);
const hiddenBox = document.createElement('div');
hiddenBox.appendChild(document.createTextNode('stale'));
renderPromptDiff(hiddenBox, 'same text', 'same text');
assert.equal(hiddenBox.hidden, true);
assert.equal(hiddenBox.children.length, 0);

// 2. Mode detection: tags vs prose vs multi-line XML/JSON.
assert.equal(promptDiffMode('1girl, solo, blue eyes, smiling', '1girl, solo, red eyes'), 'tags');
assert.equal(promptDiffMode('In the forest, a lantern glows.', 'In the meadow, a candle burns.'), 'words');
assert.equal(promptDiffMode('<character>\n  <tags>a, b, c, d</tags>\n</character>', 'a, b, c'), 'words');
assert.equal(promptDiffMode('{\n  "a": 1,\n  "b": 2,\n  "c": 3\n}', '{\n  "a": 1\n}'), 'words');
const plain = (v) => JSON.parse(JSON.stringify(v));
assert.equal(promptDiffKey(' BlueEyes ', 'tags'), 'BlueEyes');
assert.deepEqual(plain(tokenizePromptForDiff('1girl,  solo, , blue eyes', 'tags')), ['1girl', 'solo', 'blue eyes']);

// 3. Tag-list diff (added, removed, replaced/reordered, case change preserved).
const tagDiff = promptDiffTokens(
  '1girl, solo, Blue eyes, white dress',
  '1girl, blue eyes, red ribbon, solo',
);
assert.equal(tagDiff.mode, 'tags');
assert.equal(tagDiff.truncated, false);
assert.ok(tagDiff.added >= 2 && tagDiff.removed >= 2);
assert.ok(tagDiff.tokens.some((t) => t.kind === 'del' && t.text === 'Blue eyes'));
assert.ok(tagDiff.tokens.some((t) => t.kind === 'add' && t.text === 'blue eyes'));
assert.ok(tagDiff.tokens.some((t) => t.kind === 'del' && t.text === 'white dress'));
assert.ok(tagDiff.tokens.some((t) => t.kind === 'add' && t.text === 'red ribbon'));

// 4. Prose diff (word insertions and deletions).
const prose = promptDiffTokens(
  'a quiet cat sits on a warm windowsill',
  'a tiny cat sleeps on a warm wooden windowsill',
);
assert.equal(prose.mode, 'words');
assert.equal(prose.truncated, false);
assert.equal(prose.removed, 2);
assert.equal(prose.added, 3);
assert.deepEqual(plain(prose.tokens.filter((t) => t.kind === 'del').map((t) => t.text)), ['quiet', 'sits']);
assert.deepEqual(plain(prose.tokens.filter((t) => t.kind === 'add').map((t) => t.text)), ['tiny', 'sleeps', 'wooden']);

// 5. Empty <-> non-empty prompts.
const toFull = promptDiffTokens('', 'hello world');
assert.equal(toFull.added, 2);
assert.equal(toFull.removed, 0);
const toEmpty = promptDiffTokens('1girl, solo, masterpiece', '');
assert.equal(toEmpty.mode, 'tags');
assert.equal(toEmpty.added, 0);
assert.equal(toEmpty.removed, 3);
const bothEmpty = promptDiffTokens('', '');
assert.equal(bothEmpty.added, 0);
assert.equal(bothEmpty.removed, 0);

// 6. Unicode / CJK / emoji prompts.
const uni = promptDiffTokens('夜の街 🦊 ネオン光る雨', '夜の街 🐈 ネオン光る雪');
assert.equal(uni.mode, 'words');
assert.equal(uni.same, 1);
assert.equal(uni.removed, 2);
assert.equal(uni.added, 2);
assert.deepEqual(plain(uni.tokens.filter((t) => t.kind === 'del').map((t) => t.text)), ['🦊', 'ネオン光る雨']);
assert.deepEqual(plain(uni.tokens.filter((t) => t.kind === 'add').map((t) => t.text)), ['🐈', 'ネオン光る雪']);

// 7. XSS-safe DOM rendering: HTML/script-like text stays literal textContent.
const xssBox = document.createElement('div');
const payloadA = 'portrait <img src=x onerror=alert(1)> soft';
const payloadB = 'portrait <script>alert(2)</script> soft';
renderPromptDiff(xssBox, payloadA, payloadB, {
  heading: 'Prompt changes',
  labelA: 'Before',
  labelB: 'After',
  maxLines: 8,
});
assert.equal(xssBox.hidden, false);
const dels = collect(xssBox, (n) => n.nodeName === 'DEL');
const inss = collect(xssBox, (n) => n.nodeName === 'INS');
assert.equal(dels.length, 3);
assert.equal(inss.length, 1);
assert.equal(collect(xssBox, (n) => n.nodeName === 'IMG' || n.nodeName === 'SCRIPT').length, 0);
assert.ok(dels[0].textContent.startsWith('− '));
assert.ok(inss[0].textContent.startsWith('+ '));
assert.equal(dels[0].style.background, 'var(--diff-del-bg)');
assert.equal(dels[0].style.color, 'var(--diff-del-text)');
assert.equal(inss[0].style.background, 'var(--diff-ins-bg)');
assert.equal(inss[0].style.color, 'var(--diff-ins-text)');
assert.ok(xssBox.textContent.includes('<img'));
assert.ok(xssBox.textContent.includes('onerror=alert(1)>'));
assert.ok(xssBox.textContent.includes('<script>alert(2)</script>'));
const body = collect(xssBox, (n) => n.className === 'pdiff-body')[0];
assert.equal(body.getAttribute('role'), 'group');
assert.equal(body.style.maxHeight, '8lh');

// 8. Long prompts (> 400 tokens) trigger bounded truncated fallback quickly.
const longA = ['sharedStart', ...Array.from({ length: 500 }, (_, i) => `old${i}`), 'sharedEnd'].join(' ');
const longB = ['sharedStart', ...Array.from({ length: 500 }, (_, i) => `new${i}`), 'sharedEnd'].join(' ');
const t0 = Date.now();
const longDiff = promptDiffTokens(longA, longB);
const elapsedMs = Date.now() - t0;
assert.equal(longDiff.truncated, true);
assert.equal(longDiff.same, 2);
assert.equal(longDiff.removed, 500);
assert.equal(longDiff.added, 500);
assert.equal(longDiff.tokens.length, 4);
assert.ok(elapsedMs < 1000, `long diff took too long: ${elapsedMs}ms`);

// 9. promptDiffSummary counts, caps and full list.
const summary = promptDiffSummary(
  'tag0, ' + Array.from({ length: 20 }, (_, i) => `removed_long_tag_${i}`).join(', '),
  'tag0, ' + Array.from({ length: 20 }, (_, i) => `added_long_tag_${i}`).join(', '),
);
assert.equal(summary.mode, 'tags');
assert.equal(summary.changed, true);
assert.equal(summary.truncated, false);
assert.equal(summary.added, 20);
assert.equal(summary.removed, 20);
assert.ok([...summary.addedText].length <= 80 && summary.addedText.endsWith('…'));
assert.ok([...summary.removedText].length <= 80 && summary.removedText.endsWith('…'));
assert.equal(summary.addedItems.length, 20);
assert.equal(summary.removedItems.length, 20);

const unchanged = promptDiffSummary('alpha beta', 'alpha beta');
assert.deepEqual(plain(unchanged), {
  added: 0,
  removed: 0,
  mode: 'words',
  truncated: false,
  changed: false,
  addedText: '',
  removedText: '',
  addedItems: [],
  removedItems: [],
});

console.log('passed');
"""


def test_prompt_diff_module(tmp_path: Path):
    node = shutil.which("node")
    assert node is not None, "Node is required for the prompt-diff checks"
    script = tmp_path / "prompt_diff.cjs"
    script.write_text(SCRIPT, encoding="utf-8")
    done = subprocess.run(
        [node, str(script), str(ROOT)], cwd=tmp_path,
        capture_output=True, text=True, encoding="utf-8", timeout=20,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.strip() == "passed"
