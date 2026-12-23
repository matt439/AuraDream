// AuraDream's page script: shared pass-dialog prompt authoring tools and prompt
// check (Refine, Inpaint, Outpaint and Detailer).
// Declarations only; state.js has the shared-global load-order contract.
'use strict';

let refineTagLayout = null;
let refinePromptTools = null;
let refinePromptCheck = null;

// ------------------------------------------------- the pass's own prompt

// The Prompt box grows with what it holds, to two fifths of the window:
// three rows showed 14 of a tag prompt's 41 tags. Only while the fold is
// open - a closed one has no height to measure.
function sizePassPrompt(el, fold) {
  if (!el || !fold?.open) return;
  el.style.height = 'auto';
  el.style.height = `${Math.min(el.scrollHeight + 2, Math.round(innerHeight * 0.4))}px`;
}

function refineCheckLine(text, warn = false) {
  const line = document.createElement('p');
  line.className = warn ? 'hint warn' : 'hint';
  line.append(text);
  return line;
}

// `field` is the box the button acts on: one on the negative prompt is dead
// while that box is greyed (`syncPassCheck`).
function refineCheckButton(label, title, field, onClick) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'ghost tiny';
  button.textContent = label;
  button.title = title;
  button.dataset.title = title;
  button.dataset.field = field;
  button.onclick = onClick;
  return button;
}

// "CLIP-L/CLIP-G read 75 of 132 tokens (22 of 42 tags); the rest, from
// "outstretched arm", is never read." Offsets count code points, as the
// server's do; a tag counts as read when the cut is past its end.
function refineCutLine(field, text, cut, reports, select) {
  const { tokens, budget } = reports[0];
  let tags = '';
  if (tagVocabularyEnabled && text.includes(',')) {
    let read = 0;
    let total = 0;
    let at = 0;
    for (const part of text.split(',')) {
      const end = at + [...part].length;
      if (part.trim()) { total += 1; if (end <= cut) read += 1; }
      at = end + 1;
    }
    tags = ` (${read} of ${total} tags)`;
  }
  const whose = field === 'negative_prompt' ? 'Negative prompt: ' : '';
  const line = refineCheckLine(
    `${whose}${reports.map((r) => r.name).join('/')} read ${Math.min(tokens, budget)} of ${tokens} tokens`
    + `${tags}; the rest, from "${excerpt(text.slice(units(text, cut)))}", is never read. `,
    true,
  );
  line.append(refineCheckButton('Show', 'Select what the encoders never read', field,
    () => select(field, text, cut)));
  return line;
}

// What the check found that a pass dialog can act on: where each encoder stops
// reading - SDXL's two CLIP towers stop together, one line for both - with
// Show selecting the rest, and each rule finding that rewrites its field
// whole, with Apply. Not a pooled-only cut nor an encoder's advice. Rebuilt
// on every reply; `said` announces only changes.
function renderPassCheck({ box, said: saidEl, checked, select, apply }) {
  box.replaceChildren();
  const said = [];
  if (checked) {
    for (const [field, text] of [['prompt', checked.prompt], ['negative_prompt', checked.negative]]) {
      const cuts = new Map();
      for (const report of checked.body.encoders) {
        if (report.field !== field || report.cut == null || report.pooled_only) continue;
        cuts.set(report.cut, [...(cuts.get(report.cut) ?? []), report]);
      }
      for (const [cut, reports] of cuts) {
        const line = refineCutLine(field, text, cut, reports, select);
        said.push(line.firstChild.textContent.trim());
        box.append(line);
      }
    }
    for (const finding of checked.body.findings) {
      if (finding.source === 'encoder' || !finding.suggestion) continue;
      const negative = finding.field === 'negative_prompt';
      const line = refineCheckLine(`${finding.message} `, finding.severity === 'warn');
      line.append(refineCheckButton('Apply', `Rewrite the ${negative ? 'negative prompt' : 'prompt'} `
        + 'as the check suggests (Ctrl+Z undoes it)', finding.field, () => apply(finding)));
      // Why Apply is dead while the negative box is greyed, where the fold's
      // own note may be out of sight.
      if (negative) line.append(Object.assign(document.createElement('span'), { className: 'rf-off', hidden: true }));
      said.push(finding.message);
      box.append(line);
    }
  }
  box.hidden = !box.children.length;
  const text = said.join(' ');
  if (saidEl.textContent !== text) saidEl.textContent = text;
}

// Show and Apply act on the text the check read: dead, and the line dimmed,
// while either box holds other text or the negative's activation moved. One
// on the negative prompt is dead too while that box is greyed.
function syncPassCheck(box, checked, asked, greyed, { hasTrueCfg = true } = {}) {
  const stale = !checked || ['prompt', 'negative', 'negativeOff'].some((key) => asked[key] !== checked[key]);
  box.classList.toggle('stale', stale);
  const useTrueCfg = trueCfgSupported && hasTrueCfg !== false;
  const off = `The negative prompt is greyed at these settings, so nothing written there would run: it needs ${
    useTrueCfg ? 'True CFG' : 'CFG'} above ${cfgThreshold}.`;
  for (const button of box.querySelectorAll('button')) {
    const dead = greyed && button.dataset.field === 'negative_prompt';
    button.disabled = stale || dead;
    button.title = dead ? off : stale ? STALE_REASON : button.dataset.title;
  }
  for (const note of box.querySelectorAll('.rf-off')) {
    note.hidden = !greyed;
    note.textContent = greyed ? ` ${off}` : '';
  }
}

// Show: the rest of the box past where an encoder stops, the fold opened.
function selectPassFrom(promptEl, negativeEl, more, field, text, cut, onAfterSelect = null) {
  const el = field === 'negative_prompt' ? negativeEl : promptEl;
  const raw = el.value;
  const lead = raw.length - raw.trimStart().length;
  if (el.disabled || raw.slice(lead, lead + text.length) !== text) return;
  more.open = true;
  onAfterSelect?.();
  el.focus({ preventScroll: true });
  el.setSelectionRange(lead + units(text, cut), lead + text.length);
}

// Shared prompt authoring tools (auto-grow, From panel, Danbooru tag
// autocomplete, unknown-tag feedback) for Refine, Inpaint, Outpaint and Detailer.
function createPassPromptTools(cfg) {
  let tagLayout = null;
  let tagTimer;
  let tagEpoch = 0;
  let wired = false;

  const setTagLayout = (next) => {
    tagLayout = next;
    cfg.onTagLayout?.(next);
  };

  const proseAtCaret = () => {
    if (!tagHelper?.hybrid_prompt || tagLayout?.model !== loadedModel
      || tagLayout.prompt !== cfg.prompt.value) return false;
    const caret = cfg.prompt.selectionStart ?? cfg.prompt.value.length;
    return tagLayout.parts?.some((part) => part.kind === 'prose' && caret >= part.start && caret <= part.end) ?? false;
  };

  const size = () => sizePassPrompt(cfg.prompt, cfg.fold);

  const sayFromPanel = (message) => {
    if (!cfg.fromNote) return;
    cfg.fromNote.textContent = message;
    if (message) cfg.fromNote.scrollIntoView({ block: 'nearest' });
  };

  const fromPanelPlan = () => {
    const prompt = els.prompt.value;
    const negative = els.negative.value;
    const promptDiffers = prompt.trim() !== cfg.prompt.value.trim();
    const negativeDiffers = negativeSupported && negative.trim() !== cfg.negative.value.trim();
    const greyed = cfg.negative.disabled;
    const useTrueCfg = trueCfgSupported && cfg.hasTrueCfg !== false;
    const knob = `set ${useTrueCfg ? 'True CFG' : 'CFG'} above ${cfgThreshold}`;
    const problem = !prompt.trim() ? "The panel's prompt is empty: there is nothing to copy"
      : !promptDiffers && !negativeDiffers
        ? (negativeSupported ? "This pass's prompt and negative prompt are the panel's already"
          : "This pass's prompt is the panel's already")
        : !promptDiffers && greyed
          ? `This pass's prompt is the panel's already, and its negative prompt is greyed: ${knob} to copy the panel's`
          : null;
    return {
      problem,
      prompt: promptDiffers ? prompt : null,
      negative: negativeDiffers && !greyed ? negative : null,
      knob: negativeDiffers && greyed ? knob : null,
    };
  };

  const syncFromPanel = () => {
    if (!cfg.fromButton) return;
    const plan = fromPanelPlan();
    cfg.fromButton.setAttribute('aria-disabled', String(!!plan.problem));
    cfg.fromButton.title = plan.problem
      ?? (plan.knob
        ? `Put the panel's prompt in this pass's box (Ctrl+Z in the box undoes it) - not its negative prompt, greyed here: ${plan.knob} to copy that too`
        : negativeSupported
          ? "Put the panel's prompt and negative prompt in this pass's boxes (Ctrl+Z in the box undoes it)"
          : "Put the panel's prompt in this pass's box (Ctrl+Z in the box undoes it)");
  };

  const hideSuggestions = () => {
    if (!cfg.suggestions) return;
    clearTimeout(tagEditorSuggestionTimer);
    tagEditorSuggestionEpoch += 1;
    renderEditorSuggestions(cfg.prompt, cfg.suggestions, [], { pick: applySuggestion });
  };

  const placeSuggestions = (menu) => {
    menu.classList.remove('up');
    if (menu.hidden) return;
    const box = cfg.prompt.getBoundingClientRect();
    const frame = cfg.dialog.getBoundingClientRect();
    const below = frame.bottom - box.bottom;
    const above = box.top - frame.top;
    menu.classList.toggle('up', menu.offsetHeight + 20 > below && above > below);
  };

  const applySuggestion = (suggestion) => {
    const el = cfg.prompt;
    const { start, end } = currentTagRange(el);
    el.focus();
    el.setSelectionRange(start, end);
    if (!document.execCommand('insertText', false, suggestion.text)) {
      el.setRangeText(suggestion.text, start, end, 'end');
      el.dispatchEvent(new Event('input'));
    }
    hideSuggestions();
    scheduleTags(0);
  };

  const suggestTags = (event) => {
    if (!cfg.suggestions) return;
    if (!cfg.isOpen() || !tagVocabularyEnabled || document.activeElement !== cfg.prompt || proseAtCaret()) {
      hideSuggestions();
      return;
    }
    const menu = cfg.suggestions;
    const range = currentTagRange(cfg.prompt);
    const { query } = range;
    const prompt = cfg.prompt.value;
    const model = loadedModel;
    const source = cfg.source?.();
    if (event?.type !== 'input' && !menu.hidden && menu._query === query) return;
    scheduleEditorSuggestions(cfg.prompt, menu, {
      query,
      pick: applySuggestion,
      place: placeSuggestions,
      keep: true,
      current: () => (!cfg.source || cfg.source() === source) && cfg.isOpen() && loadedModel === model
        && document.activeElement === cfg.prompt && cfg.prompt.value === prompt
        && currentTagRange(cfg.prompt).start === range.start
        && currentTagRange(cfg.prompt).end === range.end && !proseAtCaret(),
    });
  };

  const scheduleTags = (delay = 400) => {
    if (!cfg.tags) return;
    clearTimeout(tagTimer);
    const epoch = ++tagEpoch;
    const text = cfg.prompt.value;
    const model = loadedModel;
    const tags = promptTagParts(text).slice(0, TAG_LOOKUP_CAP);
    if (!cfg.isOpen() || !tagVocabularyEnabled || !tags.length) {
      setTagLayout(null);
      cfg.tags.hidden = true;
      return;
    }
    tagTimer = setTimeout(async () => {
      let unknown = [];
      try {
        const body = await api('/api/tags/validate', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ tags, prompt: text }),
        });
        if (epoch !== tagEpoch || loadedModel !== model || cfg.prompt.value !== text) return;
        setTagLayout({ model, prompt: text, parts: body.parts });
        if (proseAtCaret()) hideSuggestions();
        if (body.available) {
          unknown = body.results.filter((r, index) => r.valid === false
            && !body.parts?.some((part) => part.kind === 'prose' && index >= part.first && index <= part.last));
        }
      } catch { /* unchecked is not unknown */ }
      if (epoch !== tagEpoch) return;
      const names = [...new Set(unknown.map((r) => r.tag))];
      const listed = names.length > 12 ? [...names.slice(0, 12), `${names.length - 12} more`] : names;
      cfg.tags.textContent = names.length
        ? `Not a known tag: ${listed.join(', ')} - the pass still runs with ${names.length === 1 ? 'it' : 'them'}.`
        : '';
      cfg.tags.title = names.map((tag) => `${tag}: ${unknown.find((r) => r.tag === tag).reason}`).join('\n');
      cfg.tags.hidden = !names.length;
    }, delay);
  };

  const writeBoxClean = (el, text) => {
    if (el.disabled) return;
    replaceBoxText(el, text);
    hideSuggestions();
  };

  const copyFromPanel = () => {
    const plan = fromPanelPlan();
    if (plan.problem) {
      sayFromPanel(`${plan.problem}.`);
      return;
    }
    cfg.fold.open = true;
    if (plan.negative !== null) writeBoxClean(cfg.negative, plan.negative);
    if (plan.prompt !== null) writeBoxClean(cfg.prompt, plan.prompt);
    if (!cfg.dialog.contains(document.activeElement)) cfg.fromButton?.focus();
    size();
    cfg.onChanged();
    cfg.onCheck?.(0);
    scheduleTags(0);
    if (plan.knob) {
      sayFromPanel(`Copied the prompt. The negative prompt is greyed, so the panel's was not copied: ${plan.knob} and press From panel again.`);
    }
  };

  const bind = () => {
    if (wired) return;
    wired = true;
    cfg.fold?.addEventListener('toggle', size);
    cfg.prompt?.addEventListener('input', () => { size(); scheduleTags(); });
    cfg.prompt?.addEventListener('input', suggestTags);
    cfg.prompt?.addEventListener('click', suggestTags);
    cfg.prompt?.addEventListener('keyup', (e) => {
      if (['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) suggestTags(e);
    });
    cfg.prompt?.addEventListener('keydown', (e) => {
      if (cfg.suggestions) editorListKeydown(e, cfg.suggestions, hideSuggestions);
    });
    cfg.prompt?.addEventListener('blur', hideSuggestions);
    if (cfg.fromButton) cfg.fromButton.onclick = copyFromPanel;
  };

  const invalidate = () => {
    clearTimeout(tagTimer);
    tagEpoch++;
    setTagLayout(null);
  };

  const reset = () => {
    invalidate();
    if (cfg.tags) cfg.tags.hidden = true;
    hideSuggestions();
    sayFromPanel('');
  };

  return {
    bind, size, syncFromPanel, sayFromPanel, hideSuggestions, scheduleTags,
    writeBox: writeBoxClean, invalidate, reset,
  };
}

// Shared prompt-check controller (debounce, epoch guard, optional slow-load
// notice, render/sync, Show/Apply) for Refine, Inpaint, Outpaint and Detailer.
function createPassPromptCheck(cfg) {
  let timer;
  let epoch = 0;
  let checked = null;

  const setChecked = (next) => {
    checked = next;
    cfg.onChecked?.(next);
  };

  const askedOf = (body) => ({
    prompt: body.prompt,
    negative: body.negative_prompt ?? '',
    negativeOff: cfg.negative.disabled,
  });

  const sync = () => {
    if (!cfg.box || !cfg.hasSource()) return;
    syncPassCheck(cfg.box, checked, askedOf(cfg.buildBody()), cfg.negative.disabled, { hasTrueCfg: cfg.hasTrueCfg });
  };

  const selectFrom = (field, text, cut) => {
    selectPassFrom(cfg.prompt, cfg.negative, cfg.fold, field, text, cut, () => cfg.tools?.()?.size());
  };

  const schedule = (delay = 400) => {
    clearTimeout(timer);
    timer = setTimeout(run, delay);
  };

  const applyFinding = (finding) => {
    const el = finding.field === 'negative_prompt' ? cfg.negative : cfg.prompt;
    if (el.disabled) return;
    const tools = cfg.tools?.();
    cfg.fold.open = true;
    if (tools) tools.writeBox(el, finding.suggestion);
    else replaceBoxText(el, finding.suggestion);
    tools?.size();
    cfg.onChanged();
    schedule(0);
    tools?.scheduleTags(0);
  };

  const render = () => {
    if (!cfg.box || !cfg.said) return;
    renderPassCheck({ box: cfg.box, said: cfg.said, checked, select: selectFrom, apply: applyFinding });
    sync();
  };

  async function run() {
    if (!cfg.isOpen()) return;
    const myEpoch = ++epoch;
    const body = cfg.buildBody();
    if (!body.prompt) { setChecked(null); render(); return; }
    const asked = askedOf(body);
    const slow = cfg.slowNotice && cfg.box ? setTimeout(() => {
      if (myEpoch !== epoch) return;
      cfg.box.replaceChildren(refineCheckLine('Checking how much of the prompt the encoders read…'));
      cfg.box.hidden = false;
    }, 300) : null;
    let result = null;
    try {
      result = await api('/api/prompt/analyze', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(cfg.payload ? cfg.payload(body) : body),
      });
    } catch { /* advice only */ }
    if (slow !== null) clearTimeout(slow);
    if (myEpoch !== epoch) return;
    setChecked(result ? { ...asked, body: result } : null);
    render();
  }

  const changed = () => { sync(); schedule(); };
  const clear = () => { setChecked(null); render(); };
  const invalidate = () => { clearTimeout(timer); epoch++; };

  return { askedOf, schedule, sync, render, changed, clear, invalidate, checked: () => checked };
}

// ------------------------------------------------- Refine dialog wrappers

function ensureRefinePromptTools() {
  if (!refinePromptTools) {
    refinePromptTools = createPassPromptTools({
      dialog: els.refineDialog,
      fold: els.refineMore,
      prompt: els.refinePrompt,
      negative: els.refineNegative,
      fromButton: els.refineFromPanel,
      fromNote: els.refineFromNote,
      suggestions: els.refineTagSuggestions,
      tags: els.refineTags,
      source: () => refineSource,
      isOpen: () => !!refineSource && els.refineDialog.open,
      onChanged: refineChanged,
      onCheck: scheduleRefineCheck,
      onTagLayout: (layout) => { refineTagLayout = layout; },
    });
  }
  return refinePromptTools;
}

function ensureRefinePromptCheck() {
  if (!refinePromptCheck) {
    refinePromptCheck = createPassPromptCheck({
      box: els.refineCheck,
      said: els.refineCheckSaid,
      fold: els.refineMore,
      prompt: els.refinePrompt,
      negative: els.refineNegative,
      hasSource: () => !!refineSource,
      isOpen: () => !!refineSource && els.refineDialog.open,
      buildBody: () => refineRequest().body,
      payload: (body) => ({ ...body, strength: undefined, strength_axis: undefined, seeds: undefined }),
      slowNotice: true,
      tools: ensureRefinePromptTools,
      onChanged: refineChanged,
      onChecked: (next) => { refineChecked = next; },
    });
  }
  return refinePromptCheck;
}

function bindRefinePrompt() { ensureRefinePromptTools().bind(); }
function sizeRefinePrompt() { ensureRefinePromptTools().size(); }
function scheduleRefineCheck(delay = 400) { ensureRefinePromptCheck().schedule(delay); }
function refineCheckAsked(body) { return ensureRefinePromptCheck().askedOf(body); }
function renderRefineCheck() {
  const check = ensureRefinePromptCheck();
  if (refineChecked === null && check.checked() !== null) check.clear();
  else check.render();
}
function syncRefineCheck() { ensureRefinePromptCheck().sync(); }
function refineCheckChanged() { ensureRefinePromptCheck().changed(); }
function writeRefineBox(el, text) { ensureRefinePromptTools().writeBox(el, text); }
function syncRefineFromPanel() { ensureRefinePromptTools().syncFromPanel(); }
function sayRefineFromPanel(message) { ensureRefinePromptTools().sayFromPanel(message); }
function hideRefineSuggestions() { ensureRefinePromptTools().hideSuggestions(); }
function scheduleRefineTags(delay = 400) { ensureRefinePromptTools().scheduleTags(delay); }
function invalidateRefinePrompt() {
  refinePromptCheck?.invalidate();
  refinePromptTools?.invalidate();
}
