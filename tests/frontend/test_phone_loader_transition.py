"""Regression test: phone -> desktop transition returns loader options home (FE-UI-01)."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[2] / "web"


def test_phone_loader_controls_return_to_desktop_after_tier_change():
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    script = r"""
const fs = require('node:fs');
const vm = require('node:vm');

function makeNode(id, cls = '') {
  return {
    id,
    className: cls,
    hidden: false,
    open: false,
    parentNode: null,
    children: [],
    dataset: {},
    selectedOptions: [{ textContent: id }],
    style: {},
    listeners: {},
    addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); },
    append(...kids) {
      for (const k of kids) {
        if (k.parentNode) {
          const i = k.parentNode.children.indexOf(k);
          if (i >= 0) k.parentNode.children.splice(i, 1);
        }
        k.parentNode = this;
        this.children.push(k);
      }
    },
    before(node) {
      if (!this.parentNode) return;
      const i = this.parentNode.children.indexOf(this);
      if (node.parentNode) {
        const j = node.parentNode.children.indexOf(node);
        if (j >= 0) node.parentNode.children.splice(j, 1);
      }
      node.parentNode = this.parentNode;
      this.parentNode.children.splice(i, 0, node);
    },
    closest() { return null; },
  };
}

const byId = new Map();
const reg = (id, cls = '') => { const n = makeNode(id, cls); byId.set(id, n); return n; };

const body = reg('body');
const pickerBody = reg('model-picker-body');
const desktopLoader = reg('model-loader');
const loaderOptions = makeNode('', 'model-loader-options');
const quant = reg('model-quantization');
const offload = reg('model-offload');
loaderOptions.append(quant, offload);
desktopLoader.append(loaderOptions);
const perf = reg('model-performance');
const fmt = reg('model-format-field');
pickerBody.append(desktopLoader, perf, fmt);
const foot = reg('models-foot');
const note = reg('model-picker-note');
const actions = makeNode('', 'model-actions');
const browse = reg('model-browse-actions');
const load = reg('load');
const unload = reg('unload');
body.append(pickerBody, foot, note, actions, browse, load, unload);

let phone = false;
const homes = new Map();
const document = {
  createElement(tag) {
    const n = makeNode('', tag);
    Object.defineProperty(n, 'id', {
      get() { return this._id || ''; },
      set(v) { this._id = v; if (v) byId.set(v, this); },
    });
    return n;
  },
  createComment(text) { return makeNode(`<!--${text}-->`); },
  createTextNode(text) { return { textContent: text, parentNode: null }; },
  querySelector(sel) {
    if (sel === '#model-loader > .model-loader-options') {
      return desktopLoader.children.includes(loaderOptions) ? loaderOptions : null;
    }
    if (sel === '#model-picker-body > .model-loader-options') {
      return pickerBody.children.includes(loaderOptions) ? loaderOptions : null;
    }
    if (sel === '.model-actions') return actions;
    return null;
  },
};

const ctx = {
  document,
  MutationObserver: class { observe() {} },
  $: (id) => byId.get(id) || null,
  els: { modelPickerNote: note, modelBrowseActions: browse, load, unload },
  phoneHomes: homes,
  isPhone: () => phone,
  phoneMove(node, target) { target.append(node); },
  phoneHome(node) {
    const mark = homes.get(node);
    if (mark && mark.parentNode) mark.before(node);
  },
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), ctx);
ctx.initPhoneModelLoader();

// Enter phone mode: moves .model-loader-options into #phone-model-loader.
phone = true;
ctx.syncPhoneModels();
const fold = byId.get('phone-model-loader');
if (!fold.children.includes(loaderOptions)) throw new Error('loaderOptions did not move into phone fold');
if (!desktopLoader.hidden) throw new Error('desktopLoader should be hidden on phone');

// Leave phone mode: must return .model-loader-options back to #model-loader.
phone = false;
ctx.syncPhoneModels();
if (!desktopLoader.children.includes(loaderOptions)) throw new Error('loaderOptions trapped after leaving phone');
if (desktopLoader.hidden) throw new Error('desktopLoader should be visible off phone');
if (!fold.hidden) throw new Error('phone fold should be hidden off phone');
"""
    res = subprocess.run(
        [node, "-e", script, str(WEB / "scripts" / "phone-sheets.js")],
        capture_output=True, text=True, check=False,
    )
    assert res.returncode == 0, res.stderr + res.stdout
