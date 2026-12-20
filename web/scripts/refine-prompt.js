// AuraDream's page script: the Refine dialog prompt check and tag suggestions,
// and the check lines the Inpaint and Outpaint dialogs share.
// Declarations only; state.js has the shared-global load-order contract.
'use strict';

let refineTagLayout = null;

function refineProseAtCaret() {
  if (!tagHelper?.hybrid_prompt || refineTagLayout?.model !== loadedModel
    || refineTagLayout.prompt !== els.refinePrompt.value) return false;
  const caret = els.refinePrompt.selectionStart ?? els.refinePrompt.value.length;
  return refineTagLayout.parts?.some((part) => part.kind === 'prose' && caret >= part.start && caret <= part.end) ?? false;
}

// ------------------------------------------------- the pass's own prompt

// The Prompt box grows with what it holds, to two fifths of the window:
// three rows showed 14 of a tag prompt's 41 tags. Only while the fold is
// open - a closed one has no height to measure.
function sizePassPrompt(el, fold) {
  if (!el || !fold?.open) return;
  el.style.height = 'auto';
  el.style.height = `${Math.min(el.scrollHeight + 2, Math.round(innerHeight * 0.4))}px`;
}

function sizeRefinePrompt() {
  sizePassPrompt(els.refinePrompt, els.refineMore);
}

function scheduleRefineCheck(delay = 400) {
  clearTimeout(refineCheckTimer);
  refineCheckTimer = setTimeout(checkRefinePrompt, delay);
}

// The prompt check on the pass's own prompt - the panel's Check reads the
// panel's (`collect()`), which a pass never sends. The same route, cold and
// off the image queue, given the dialog's request; the strength left to the
// server, since what the encoders read does not depend on it and a refused
// one would cost the check. Its failures are silent: it is advice, and the
// preview says what refuses the pass. A first use fetches the tokenizers,
// which takes a while, and the line says it is checking; an instant answer
// does not flash that first.
async function checkRefinePrompt() {
  if (!refineSource || !els.refineDialog.open) return;
  const epoch = ++refineCheckEpoch;
  const { body } = refineRequest();
  if (!body.prompt) { refineChecked = null; renderRefineCheck(); return; }
  const asked = refineCheckAsked(body);
  const slow = setTimeout(() => {
    if (epoch !== refineCheckEpoch) return;
    els.refineCheck.replaceChildren(refineCheckLine('Checking how much of the prompt the encoders read…'));
    els.refineCheck.hidden = false;
  }, 300);
  let result = null;
  try {
    result = await api('/api/prompt/analyze', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...body, strength: undefined, strength_axis: undefined, seeds: undefined }),
    });
  } catch { /* advice only */ }
  clearTimeout(slow);
  if (epoch !== refineCheckEpoch) return;
  refineChecked = result ? { ...asked, body: result } : null;
  renderRefineCheck();
}

// What a check was asked about: the two boxes' text as the request sends it,
// and whether the negative runs - greying it changes what the rules read, as
// the panel's check counts it.
function refineCheckAsked(body) {
  return {
    prompt: body.prompt,
    negative: body.negative_prompt ?? '',
    negativeOff: els.refineNegative.disabled,
  };
}

function refineCheckLine(text, warn = false) {
  const line = document.createElement('p');
  line.className = warn ? 'hint warn' : 'hint';
  line.append(text);
  return line;
}

// `field` is the box the button acts on: one on the negative prompt is dead
// while that box is greyed (`syncRefineCheck`).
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

// What the check found that the dialog can act on: where each encoder stops
// reading - SDXL's two CLIP towers stop together, one line for both - with
// Show selecting the rest, and each rule finding that rewrites its field
// whole, with Apply. Not a pooled-only cut (FLUX.1's CLIP-L, while T5 reads
// on), nor an encoder's advice, which is text and no rewrite. The lines are
// rebuilt on every reply; what a screen reader hears is their text, said
// again only when it changed (`#refine-check-said`), since a reply comes a
// moment after every pause in typing and is mostly the same as the last.
function renderRefineCheck() {
  const box = els.refineCheck;
  box.replaceChildren();
  const said = [];
  const checked = refineChecked;
  if (checked) {
    for (const [field, text] of [['prompt', checked.prompt], ['negative_prompt', checked.negative]]) {
      const cuts = new Map();
      for (const report of checked.body.encoders) {
        if (report.field !== field || report.cut == null || report.pooled_only) continue;
        cuts.set(report.cut, [...(cuts.get(report.cut) ?? []), report]);
      }
      for (const [cut, reports] of cuts) {
        const line = refineCutLine(field, text, cut, reports);
        said.push(line.firstChild.textContent.trim());
        box.append(line);
      }
    }
    for (const finding of checked.body.findings) {
      if (finding.source === 'encoder' || !finding.suggestion) continue;
      const negative = finding.field === 'negative_prompt';
      const line = refineCheckLine(`${finding.message} `, finding.severity === 'warn');
      line.append(refineCheckButton('Apply', `Rewrite the ${negative ? 'negative prompt' : 'prompt'} `
        + 'as the check suggests (Ctrl+Z undoes it)', finding.field, () => applyRefineFinding(finding)));
      // Why its Apply is dead while the negative box is greyed, where the
      // fold's own note may be out of sight.
      if (negative) line.append(Object.assign(document.createElement('span'), { className: 'rf-off', hidden: true }));
      said.push(finding.message);
      box.append(line);
    }
  }
  box.hidden = !box.children.length;
  const text = said.join(' ');
  if (els.refineCheckSaid.textContent !== text) els.refineCheckSaid.textContent = text;
  syncRefineCheck();
}

// "CLIP-L/CLIP-G read 75 of 132 tokens (22 of 42 tags); the rest, from
// "outstretched arm", is never read." Offsets count code points, as the
// server's do; a tag counts as read when the cut is past its end. `select`
// is what Show does: this dialog's box, or the Inpaint dialog's (inpaint.js).
function refineCutLine(field, text, cut, reports, select = selectRefineFrom) {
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

// The lines themselves, in an inpaint class's dialog (the Inpaint dialog's
// and the Outpaint dialog's): `checked` is {prompt, negative, body} or null.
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
      said.push(finding.message);
      box.append(line);
    }
  }
  box.hidden = !box.children.length;
  const text = said.join(' ');
  if (saidEl.textContent !== text) saidEl.textContent = text;
}

function syncPassCheck(box, checked, asked, greyed) {
  const stale = !checked || ['prompt', 'negative', 'negativeOff'].some((key) => asked[key] !== checked[key]);
  box.classList.toggle('stale', stale);
  for (const button of box.querySelectorAll('button')) {
    const dead = greyed && button.dataset.field === 'negative_prompt';
    button.disabled = stale || dead;
    button.title = dead ? 'The negative prompt is greyed at these settings, so nothing written there would run'
      : button.dataset.title;
  }
}

// Show: the rest of the box past where an encoder stops, the fold opened.
function selectPassFrom(promptEl, negativeEl, more, field, text, cut) {
  const el = field === 'negative_prompt' ? negativeEl : promptEl;
  const raw = el.value;
  const lead = raw.length - raw.trimStart().length;
  if (el.disabled || raw.slice(lead, lead + text.length) !== text) return;
  more.open = true;
  el.focus({ preventScroll: true });
  el.setSelectionRange(lead + units(text, cut), lead + text.length);
}

// Show and Apply act on the text the check read: dead, and the line dimmed,
// while either box holds other text or the negative's activation moved - the
// next check is on its way. One on the negative prompt is dead too while that
// box is greyed, as the panel's is: written there, nothing would run.
function syncRefineCheck() {
  if (!refineSource) return;
  const { body } = refineRequest();
  const asked = refineCheckAsked(body);
  const stale = !refineChecked || ['prompt', 'negative', 'negativeOff'].some((key) => asked[key] !== refineChecked[key]);
  els.refineCheck.classList.toggle('stale', stale);
  const greyed = els.refineNegative.disabled;
  const off = `The negative prompt is greyed at these settings, so nothing written there would run: it needs ${
    trueCfgSupported ? 'True CFG' : 'CFG'} above ${cfgThreshold}.`;
  for (const button of els.refineCheck.querySelectorAll('button')) {
    const dead = greyed && button.dataset.field === 'negative_prompt';
    button.disabled = stale || dead;
    button.title = dead ? off : button.dataset.title;
  }
  for (const note of els.refineCheck.querySelectorAll('.rf-off')) {
    note.hidden = !greyed;
    note.textContent = greyed ? ` ${off}` : '';
  }
}

function refineCheckChanged() {
  syncRefineCheck();
  scheduleRefineCheck();
}

// The fold opened on the box, and everything from the cut to the end
// selected, as the panel's "stops reading at" does.
function selectRefineFrom(field, text, cut) {
  const el = field === 'negative_prompt' ? els.refineNegative : els.refinePrompt;
  const raw = el.value;
  const lead = raw.length - raw.trimStart().length;
  if (el.disabled || raw.slice(lead, lead + text.length) !== text) return;
  els.refineMore.open = true;
  sizeRefinePrompt();
  el.focus();
  el.setSelectionRange(lead + units(text, cut), lead + text.length);
}

// A rule's whole-field suggestion, written the way typing writes (Ctrl+Z
// brings back what the box held), into the dialog's box and never the
// panel's. The fold opens first: a box in a closed one takes no focus, and
// without it the write could not be undone.
function applyRefineFinding(finding) {
  const el = finding.field === 'negative_prompt' ? els.refineNegative : els.refinePrompt;
  if (el.disabled) return;
  els.refineMore.open = true;
  writeRefineBox(el, finding.suggestion);
  sizeRefinePrompt();
  refineChanged();
  scheduleRefineCheck(0);
  scheduleRefineTags(0);
}

// Every whole-box write into the dialog's Prompt or Negative prompt, as
// tags.js's writeBox is the panel's: replaceBoxText, so Ctrl+Z gives back
// what the box held, then no suggestion list over the new text - the
// insert's `input` asked for one, as typing does. Never a greyed box: woken
// for the write and greyed again straight after it, Chromium kept no undo
// step for it, and the text it held was gone for good (Apply and From panel
// leave it alone, and say so).
function writeRefineBox(el, text) {
  if (el.disabled) return;
  replaceBoxText(el, text);
  hideRefineSuggestions();
}

// From panel: the panel's prompt and negative prompt into the pass's boxes.
// A critic's rewrite, Check's reorder or a comparison's winner is put to use
// in the panel; a pass opens on its source's prompt, and this is the way from
// one to the other. Never the other way: the panel is not the dialog's to
// write. What a press would write: the prompt where it differs, and the
// negative where it differs and its box is live. A greyed negative is left
// as it is (writeRefineBox) - the pass does not send it - and `knob`
// says what would have it copied. A checkpoint with no negative prompt has
// nothing there to compare.
function refineFromPanelPlan() {
  const prompt = els.prompt.value;
  const negative = els.negative.value;
  const promptDiffers = prompt.trim() !== els.refinePrompt.value.trim();
  const negativeDiffers = negativeSupported && negative.trim() !== els.refineNegative.value.trim();
  const greyed = els.refineNegative.disabled;
  const knob = `set ${trueCfgSupported ? 'True CFG' : 'CFG'} above ${cfgThreshold}`;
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
}

// Held, with the reason as its title, while there is nothing it would write -
// as Compare 3 is - so it keeps focus and a press can say why.
function syncRefineFromPanel() {
  const plan = refineFromPanelPlan();
  els.refineFromPanel.setAttribute('aria-disabled', String(!!plan.problem));
  els.refineFromPanel.title = plan.problem
    ?? (plan.knob
      ? `Put the panel's prompt in this pass's box (Ctrl+Z in the box undoes it) - not its negative prompt, greyed here: ${plan.knob} to copy that too`
      : negativeSupported
        ? "Put the panel's prompt and negative prompt in this pass's boxes (Ctrl+Z in the box undoes it)"
        : "Put the panel's prompt in this pass's box (Ctrl+Z in the box undoes it)");
}

// What a press did not do, beside the button: the dialog's error line is at
// its foot, out of the window with the fold open on a 900 px screen, so a
// press there seemed to do nothing. A status, written into a line that is in
// the page already (empty, it has no height), and scrolled into the dialog's
// view where the button was its last line; the next change clears it
// (refineChanged), as do an open and a close.
function sayRefineFromPanel(message) {
  els.refineFromNote.textContent = message;
  if (message) els.refineFromNote.scrollIntoView({ block: 'nearest' });
}

// The negative first and the prompt last, so the prompt's Ctrl+Z is the top
// of the undo history and gives the source's back; focus ends in the box
// written last.
function copyRefineFromPanel() {
  const plan = refineFromPanelPlan();
  if (plan.problem) {
    sayRefineFromPanel(`${plan.problem}.`);
    return;
  }
  els.refineMore.open = true;
  if (plan.negative !== null) writeRefineBox(els.refineNegative, plan.negative);
  if (plan.prompt !== null) writeRefineBox(els.refinePrompt, plan.prompt);
  if (!els.refineDialog.contains(document.activeElement)) els.refineFromPanel.focus();
  sizeRefinePrompt();
  refineChanged();
  scheduleRefineCheck(0);
  scheduleRefineTags(0);
  // After refineChanged, which clears the line.
  if (plan.knob) {
    sayRefineFromPanel(`Copied the prompt. The negative prompt is greyed, so the panel's was not copied: ${plan.knob} and press From panel again.`);
  }
}

// ------------------------------------------------- the pass's tag suggestions

// On a tag checkpoint the Prompt box suggests tags as the panel's does, for
// the comma item at the caret: tag-lists.js's editor list (`scheduleEditorSuggestions`)
// under the box, picked by a click, or Enter or Tab on the selected one - the
// first selected only from three typed characters it starts with (`preselects`).
// None of the panel's state: not its list, the chips' typing state or the
// panel's box. Asked on typing, a click and the caret keys, as the panel's;
// a list already up stays while it asks (`keep`), and a click or a caret key
// that stays in the item it lists asks nothing: before, the list blinked
// shut on every key and on a click in the box.
function suggestRefineTags(event) {
  if (!refineSource || !tagVocabularyEnabled || document.activeElement !== els.refinePrompt || refineProseAtCaret()) {
    hideRefineSuggestions();
    return;
  }
  const menu = els.refineTagSuggestions;
  const range = currentTagRange(els.refinePrompt);
  const { query } = range;
  const prompt = els.refinePrompt.value;
  const model = loadedModel;
  const source = refineSource;
  if (event?.type !== 'input' && !menu.hidden && menu._query === query) return;
  scheduleEditorSuggestions(els.refinePrompt, menu, {
    query,
    pick: applyRefineSuggestion,
    place: placeRefineSuggestions,
    keep: true,
    current: () => refineSource === source && els.refineDialog.open && loadedModel === model
      && document.activeElement === els.refinePrompt && els.refinePrompt.value === prompt
      && currentTagRange(els.refinePrompt).start === range.start
      && currentTagRange(els.refinePrompt).end === range.end && !refineProseAtCaret(),
  });
}

function hideRefineSuggestions() {
  clearTimeout(tagEditorSuggestionTimer);
  tagEditorSuggestionEpoch += 1;
  renderEditorSuggestions(els.refinePrompt, els.refineTagSuggestions, [], { pick: applyRefineSuggestion });
}

// Under the box, or over it where the part of the dialog in view has no room
// below for the list as drawn and more above: the dialog scrolls, and a list
// past its bottom edge was cut off there.
function placeRefineSuggestions(menu) {
  menu.classList.remove('up');
  if (menu.hidden) return;
  const box = els.refinePrompt.getBoundingClientRect();
  const frame = els.refineDialog.getBoundingClientRect();
  const below = frame.bottom - box.bottom;
  const above = box.top - frame.top;
  // The list's 4 px gap, the dialog's border and a scrollbar along its foot.
  menu.classList.toggle('up', menu.offsetHeight + 20 > below && above > below);
}

// The comma item at the caret replaced by an insert, as typing replaces a
// selection: one Ctrl+Z takes the suggestion back and leaves what was typed.
// An accepted suggestion is a finished tag: nothing opens over it, and the
// tag line checks it at once.
function applyRefineSuggestion(suggestion) {
  const el = els.refinePrompt;
  const { start, end } = currentTagRange(el);
  el.focus();
  el.setSelectionRange(start, end);
  if (!document.execCommand('insertText', false, suggestion.text)) {
    el.setRangeText(suggestion.text, start, end, 'end');
    el.dispatchEvent(new Event('input'));
  }
  hideRefineSuggestions();
  scheduleRefineTags(0);
}

// The list's keys (tag-lists.js, editorListKeydown): an Escape the list takes
// closes the list alone, and the next one closes the dialog.
function refinePromptKeydown(event) {
  editorListKeydown(event, els.refineTagSuggestions, hideRefineSuggestions);
}

function refinePromptCaret(event) {
  if (['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) suggestRefineTags(event);
}

// A tag checkpoint's unknown comma items, as the panel's chips mark them but
// as one line: "Not a known tag: smlie". Advisory - the pass still runs - and
// silent when the lookup is unavailable or fails, as the chips never call an
// unchecked tag unknown. Contextual prose is never a tag warning.
function scheduleRefineTags(delay = 400) {
  clearTimeout(refineTagTimer);
  const epoch = ++refineTagEpoch;
  const text = els.refinePrompt.value;
  const model = loadedModel;
  const tags = promptTagParts(text).slice(0, TAG_LOOKUP_CAP);
  if (!refineSource || !tagVocabularyEnabled || !tags.length) {
    refineTagLayout = null;
    els.refineTags.hidden = true;
    return;
  }
  refineTagTimer = setTimeout(async () => {
    let unknown = [];
    try {
      const body = await api('/api/tags/validate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ tags, prompt: text }),
      });
      if (epoch !== refineTagEpoch || loadedModel !== model || els.refinePrompt.value !== text) return;
      refineTagLayout = { model, prompt: text, parts: body.parts };
      if (refineProseAtCaret()) hideRefineSuggestions();
      if (body.available) unknown = body.results.filter((r, index) => r.valid === false
        && !body.parts?.some((part) => part.kind === 'prose' && index >= part.first && index <= part.last));
    } catch { /* unchecked is not unknown */ }
    if (epoch !== refineTagEpoch) return;
    // A dozen by name; a prompt the index knows little of is a count after that.
    const names = [...new Set(unknown.map((r) => r.tag))];
    const listed = names.length > 12 ? [...names.slice(0, 12), `${names.length - 12} more`] : names;
    els.refineTags.textContent = names.length
      ? `Not a known tag: ${listed.join(', ')} - the pass still runs with ${names.length === 1 ? 'it' : 'them'}.`
      : '';
    els.refineTags.title = names.map((tag) => `${tag}: ${unknown.find((r) => r.tag === tag).reason}`).join('\n');
    els.refineTags.hidden = !names.length;
  }, delay);
}

// Shared prompt authoring tools (auto-grow, From panel, Danbooru tag
// autocomplete, unknown-tag feedback) for Inpaint, Outpaint and Detailer.
function createPassPromptTools(cfg) {
  let tagLayout = null;
  let tagTimer;
  let tagEpoch = 0;
  let wired = false;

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
    if (event?.type !== 'input' && !menu.hidden && menu._query === query) return;
    scheduleEditorSuggestions(cfg.prompt, menu, {
      query,
      pick: applySuggestion,
      place: placeSuggestions,
      keep: true,
      current: () => cfg.isOpen() && loadedModel === model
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
      tagLayout = null;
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
        tagLayout = { model, prompt: text, parts: body.parts };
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

  const reset = () => {
    clearTimeout(tagTimer);
    tagEpoch++;
    tagLayout = null;
    if (cfg.tags) cfg.tags.hidden = true;
    hideSuggestions();
    sayFromPanel('');
  };

  return { bind, size, syncFromPanel, sayFromPanel, hideSuggestions, scheduleTags, reset };
}
