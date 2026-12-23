"""The cold runner the browser-harness preflight tests share.

Each test file drives the real `tools/browser.mjs` through its own `.mjs`
fixture, which captures the modules and poisons every later effect; the
fixtures stay separate (each guards different reads). What they share is
this Python side: the steps file, the owned temp and output directories,
the synthetic browser name, and the checks that nothing was written, the
steps file was left as it was and no private fixture value leaked.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HARNESS = ROOT / "tools" / "browser.mjs"
SYNTHETIC_BROWSER = "owned-synthetic-browser"


def run_harness_cold(tmp_path: Path, fixture: Path, steps_name: str, text: str, *,
                     request: dict | None = None, environment: dict[str, str | None] | None = None,
                     secrets: tuple[str, ...] = ()) -> subprocess.CompletedProcess:
    """Run `fixture` over the harness with `text` as its steps file.

    `request` adds the fixture's own keys; `environment` sets variables over
    the shared ones, None removing one. Every `secrets` value must stay out
    of both streams.
    """
    script = tmp_path / steps_name
    script.write_text(text, encoding="utf-8")
    output = tmp_path / "must-not-create-output"
    temporary = tmp_path / "owned-temp"
    temporary.mkdir()
    body = dict(harness=str(HARNESS), script=str(script), url=HARNESS.as_uri(), output=str(output),
                temporary=str(temporary), **(request or {}))
    env = {**os.environ, "AURADREAM_BROWSER": SYNTHETIC_BROWSER,
           "AURADREAM_SCREENSHOT_DIR": str(output),
           "TMPDIR": str(temporary), "TEMP": str(temporary), "TMP": str(temporary)}
    for name, value in (environment or {}).items():
        if value is None:
            env.pop(name, None)
        else:
            env[name] = value
    done = subprocess.run(["node", str(fixture), json.dumps(body)],
                          cwd=tmp_path, env=env, capture_output=True, text=True, timeout=15)
    assert script.read_text(encoding="utf-8") == text
    assert not output.exists() and list(temporary.iterdir()) == []
    assert sorted(path.name for path in tmp_path.iterdir()) == sorted(["owned-temp", steps_name])
    for secret in secrets:
        assert secret not in done.stdout + done.stderr
    return done


# browser.mjs's own list, after AURADREAM_BROWSER.
_CANDIDATES = [
    "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    "C:/Program Files/Microsoft/Edge/Application/msedge.exe",
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
    "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/microsoft-edge",
]


def _browser() -> str | None:
    named = os.environ.get("AURADREAM_BROWSER")
    return next((p for p in [named, *_CANDIDATES] if p and Path(p).exists()), None)


def _env(temp: Path) -> dict[str, str]:
    # os.tmpdir() reads TMPDIR on Linux and macOS, TEMP then TMP on Windows.
    return {**os.environ, "TMPDIR": str(temp), "TEMP": str(temp), "TMP": str(temp),
            "AURADREAM_BROWSER_DIAGNOSTICS": "1"}


RUNS_SCOPE_HARNESS = r'''
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const context = vm.createContext({ assert, URLSearchParams });
vm.runInContext(`
class TestNode {
  constructor() { this.children = []; this.parentElement = null; this.dataset = {}; }
  append(...children) {
    for (const child of children) { child.parentElement = this; this.children.push(child); }
    const select = this.selectRoot();
    if (select && !select.chosen) select.chosen = select.options[0] ?? null;
  }
  selectRoot() { let node = this; while (node && !(node instanceof TestSelect)) node = node.parentElement; return node; }
  remove() {
    const select = this.selectRoot();
    if (this.parentElement) this.parentElement.children = this.parentElement.children.filter((child) => child !== this);
    this.parentElement = null;
    if (select?.chosen === this) select.chosen = select.options[0] ?? null;
  }
}
class TestOption extends TestNode {
  constructor(text, value) { super(); this.text = text; this.value = String(value); this.disabled = false; this.hidden = false; }
  get textContent() { return this.text; }
  set textContent(value) { this.text = value; }
}
class TestSelect extends TestNode {
  constructor() { super(); this.chosen = null; this.disabled = true; this.title = ''; }
  get options() {
    const flatten = (node) => node.children.flatMap((child) => child instanceof TestOption ? [child] : flatten(child));
    return flatten(this);
  }
  get selectedOptions() { return this.options.includes(this.chosen) ? [this.chosen] : []; }
  get selectedIndex() { return this.options.indexOf(this.chosen); }
  set selectedIndex(index) { this.chosen = this.options[index] ?? null; }
  get value() { return this.selectedOptions[0]?.value ?? ''; }
  set value(value) { this.chosen = this.options.find((option) => option.value === String(value)) ?? null; }
  set innerHTML(_value) { this.children = []; this.chosen = null; }
  get innerHTML() { return this.options.map((option) => option.text).join('|'); }
}
const Option = TestOption;
function $() { return null; } // The new recovery dialog is closed in Runs-picker tests.
const els = { runList: new TestSelect(), allModels: { checked: false }, search: { value: '' } };
const document = { createElement: () => new TestNode(), querySelectorAll: () => [] };
let loadedModel = 'current/model', modelRevision = 1, serverStartedAt = 11, binMode = false;
const BIN_HELD = 'Not in the recycle bin - leave it with Bin';
const requests = [], opened = [], finishRefreshes = [], keyTimers = [];
function api(path) {
  return new Promise((resolve, reject) => { requests.push({ path, resolve, reject }); });
}
// These unchanged eligibility helpers are inert ports; the real handlers
// below must consult them. Native keyboard behavior is a separate smoke.
function keyboardEventHeld(event) { return !!event.held; }
function keyboardCommandModifier(event) { return !!(event.ctrlKey || event.metaKey || event.altKey); }
function setTimeout(callback) { keyTimers.push(callback); return keyTimers.length; }
function flushKeys() { while (keyTimers.length) keyTimers.shift()(); }
function clip(value) { return String(value); }
function promptGist(value) { return String(value); }
function plural(value, word) { return value + ' ' + word + (value === 1 ? '' : 's'); }
// A phone's runs (phone-runs.js) follow the picker; no phone here.
function syncPhoneRuns() {}
function row(run_id) {
  return { run_id, images: 2, jobs: 1, favorites: 0, prompts: 1, axes: {},
    sizes: [[256, 256]], size_count: 1, width: 256, height: 256,
    started_at: '2026-10-28T12:00:00Z', prompt: 'Run ' + run_id, seed: 7 };
}
function key(value, extra = {}) {
  return { key: value, repeat: false, ...extra, prevented: false,
    preventDefault() { this.prevented = true; } };
}
const realOptions = () => [...els.runList.options].filter((option) => option.value && !option.disabled && option.dataset.runsRetry !== 'true');
const optionFor = (id) => realOptions().find((option) => option.value === id);
const retryOption = () => [...els.runList.options].find((option) => option.dataset.runsRetry === 'true');
function selectOption(option) { els.runList.selectedIndex = [...els.runList.options].indexOf(option); }
function browse(option) {
  runListKey(key('ArrowDown'));
  selectOption(option);
  runListChange();
  flushKeys();
}
async function publish(rows = [row('alpha'), row('beta')]) {
  const pending = loadRuns(); requests.at(-1).resolve(rows); await pending;
}
async function failedNewScope() {
  els.allModels.checked = true;
  await publish([row('foreign')]);
  els.allModels.checked = false;
  const pending = loadRuns(); requests.at(-1).reject(Error('controlled current read refusal')); await pending;
  assert.ok(retryOption(), 'a failed current scope needs a deliberate Retry option');
  return retryOption();
}
async function failedSameScope() {
  await publish();
  const pending = loadRuns(); requests.at(-1).reject(Error('controlled current refresh refusal')); await pending;
  assert.ok(retryOption(), 'a failed refresh needs a deliberate Retry option');
  return retryOption();
}
async function turn() { await Promise.resolve(); await Promise.resolve(); }
`, context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'web/scripts/runs.js' });
// Sheet opening and unrelated retained-run tool refresh are observation ports.
// The actual load/sync/key/change/commit handlers remain unmodified.
vm.runInContext(`showRun = (id) => { opened.push(id); }; refreshFinishRuns = (force) => { finishRefreshes.push(force); };`, context);
(async () => { await vm.runInContext(process.argv[2], context); })().catch((error) => {
  console.error(error.stack || error); process.exitCode = 1;
});
'''
