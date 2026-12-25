// AuraDream's page script: standalone pure prompt tokenizer, bounded LCS diff
// engine and safe DOM renderer. Declarations only; runs nothing at load time.
'use strict';

const PROMPT_DIFF_MAX_TOKENS = 400;
const PROMPT_DIFF_SUMMARY_CAP = 80;

function _promptDiffLooksStructured(text) {
  if (!/\r?\n/.test(text)) return false;
  return /<\/?[a-zA-Z_][\w:-]*(?:\s[^>]*)?\/?>/.test(text)
    || (/"[^"]+"\s*:/.test(text) && /[{}]/.test(text))
    || (/^\s*[[{]/.test(text) && /[\]}]\s*$/.test(text));
}

function _promptDiffLooksLikeTags(text) {
  const trimmed = text.trim();
  if (!trimmed || _promptDiffLooksStructured(trimmed)) return false;
  if ((trimmed.match(/,/g) || []).length < 2) return false;
  const parts = trimmed.split(',').map((part) => part.trim()).filter(Boolean);
  if (parts.length < 3) return false;
  return parts.reduce((sum, part) => sum + [...part].length, 0) / parts.length <= 40;
}

function promptDiffMode(textA, textB) {
  const a = typeof textA === 'string' ? textA : '';
  const b = typeof textB === 'string' ? textB : '';
  if (_promptDiffLooksStructured(a) || _promptDiffLooksStructured(b)) return 'words';
  return _promptDiffLooksLikeTags(a) || _promptDiffLooksLikeTags(b) ? 'tags' : 'words';
}

function tokenizePromptForDiff(text, mode) {
  const src = typeof text === 'string' ? text : '';
  if (!src) return [];
  if (mode === 'tags') return src.split(',').map((part) => part.trim()).filter(Boolean);
  const trimmed = src.trim();
  return trimmed ? trimmed.split(/\s+/) : [];
}

function promptDiffKey(token, mode) {
  void mode;
  return String(token ?? '').trim();
}

function _promptDiffLcs(listA, listB, keysA, keysB, start, midA, midB, tokens) {
  const cols = midB + 1;
  const dp = new Int32Array((midA + 1) * cols);
  for (let i = midA - 1; i >= 0; i--) {
    for (let j = midB - 1; j >= 0; j--) {
      dp[i * cols + j] = keysA[start + i] === keysB[start + j]
        ? dp[(i + 1) * cols + j + 1] + 1
        : Math.max(dp[(i + 1) * cols + j], dp[i * cols + j + 1]);
    }
  }
  let i = 0, j = 0, added = 0, removed = 0, matched = 0;
  while (i < midA && j < midB) {
    if (keysA[start + i] === keysB[start + j]) {
      tokens.push({ kind: 'same', text: listA[start + i] });
      matched++; i++; j++;
    } else if (dp[(i + 1) * cols + j] >= dp[i * cols + j + 1]) {
      tokens.push({ kind: 'del', text: listA[start + i++] });
      removed++;
    } else {
      tokens.push({ kind: 'add', text: listB[start + j++] });
      added++;
    }
  }
  while (i < midA) { tokens.push({ kind: 'del', text: listA[start + i++] }); removed++; }
  while (j < midB) { tokens.push({ kind: 'add', text: listB[start + j++] }); added++; }
  return { added, removed, matched };
}

function promptDiffTokens(a, b, { mode } = {}) {
  const strA = typeof a === 'string' ? a : '';
  const strB = typeof b === 'string' ? b : '';
  const resolved = mode === 'tags' || mode === 'words' ? mode : promptDiffMode(strA, strB);
  const listA = tokenizePromptForDiff(strA, resolved);
  const listB = tokenizePromptForDiff(strB, resolved);
  const keysA = listA.map((tok) => promptDiffKey(tok, resolved));
  const keysB = listB.map((tok) => promptDiffKey(tok, resolved));

  let start = 0;
  while (start < listA.length && start < listB.length && keysA[start] === keysB[start]) start++;
  if (start === listA.length && start === listB.length) {
    return {
      mode: resolved, truncated: false,
      tokens: listA.map((text) => ({ kind: 'same', text })),
      added: 0, removed: 0, same: listA.length,
    };
  }

  let endA = listA.length, endB = listB.length;
  while (endA > start && endB > start && keysA[endA - 1] === keysB[endB - 1]) { endA--; endB--; }

  const tokens = [];
  for (let i = 0; i < start; i++) tokens.push({ kind: 'same', text: listA[i] });
  const midA = endA - start;
  const midB = endB - start;
  let added = 0, removed = 0, same = start + (listA.length - endA), truncated = false;

  if (midA > PROMPT_DIFF_MAX_TOKENS || midB > PROMPT_DIFF_MAX_TOKENS) {
    truncated = true;
    const unit = resolved === 'tags' ? 'tag' : 'word';
    if (midA > 0) {
      tokens.push({ kind: 'del', text: `… ${midA} ${unit}${midA === 1 ? '' : 's'} removed (truncated)` });
      removed = midA;
    }
    if (midB > 0) {
      tokens.push({ kind: 'add', text: `… ${midB} ${unit}${midB === 1 ? '' : 's'} added (truncated)` });
      added = midB;
    }
  } else {
    const res = _promptDiffLcs(listA, listB, keysA, keysB, start, midA, midB, tokens);
    added = res.added; removed = res.removed; same += res.matched;
  }

  for (let i = endA; i < listA.length; i++) tokens.push({ kind: 'same', text: listA[i] });
  return { mode: resolved, truncated, tokens, added, removed, same };
}

function _promptDiffCapText(items, mode, cap = PROMPT_DIFF_SUMMARY_CAP) {
  if (!items.length) return '';
  const joined = items.join(mode === 'tags' ? ', ' : ' ');
  const points = [...joined];
  return points.length <= cap ? joined : `${points.slice(0, Math.max(1, cap - 1)).join('')}…`;
}

function _promptDiffEl(tag, className, text, colorKind) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text != null) el.textContent = text;
  if (colorKind && el.style) {
    const isDel = colorKind === 'del';
    el.style.color = isDel ? 'var(--diff-del-text)' : 'var(--diff-ins-text)';
    el.style.background = isDel ? 'var(--diff-del-bg)' : 'var(--diff-ins-bg)';
  }
  return el;
}

const _promptDiffSummaryCache = new Map();

function promptDiffSummary(a, b) {
  const strA = typeof a === 'string' ? a : '';
  const strB = typeof b === 'string' ? b : '';
  const cacheKey = `${strA.length}:${strA}\0${strB.length}:${strB}`;
  const cached = _promptDiffSummaryCache.get(cacheKey);
  if (cached) return { ...cached, addedItems: [...cached.addedItems], removedItems: [...cached.removedItems] };
  const diff = promptDiffTokens(strA, strB);
  const addedItems = [];
  const removedItems = [];
  for (const tok of diff.tokens) {
    if (tok.kind === 'add') addedItems.push(tok.text);
    else if (tok.kind === 'del') removedItems.push(tok.text);
  }
  const summary = {
    added: diff.added, removed: diff.removed, mode: diff.mode, truncated: diff.truncated,
    changed: diff.added > 0 || diff.removed > 0,
    addedText: _promptDiffCapText(addedItems, diff.mode),
    removedText: _promptDiffCapText(removedItems, diff.mode),
    addedItems, removedItems,
  };
  if (_promptDiffSummaryCache.size > 200) _promptDiffSummaryCache.clear();
  _promptDiffSummaryCache.set(cacheKey, summary);
  return { ...summary, addedItems: [...addedItems], removedItems: [...removedItems] };
}

function renderPromptDiff(container, a, b, { heading, labelA, labelB, maxLines } = {}) {
  if (!container) return null;
  const strA = typeof a === 'string' ? a : '';
  const strB = typeof b === 'string' ? b : '';
  container.textContent = '';
  if (strA === strB) {
    container.hidden = true;
    return promptDiffTokens(strA, strB);
  }
  const diff = promptDiffTokens(strA, strB);
  container.hidden = false;
  if (heading) container.appendChild(_promptDiffEl('p', 'pdiff-heading', heading));
  if (labelA || labelB) {
    const legend = _promptDiffEl('p', 'pdiff-legend');
    if (labelA) legend.appendChild(_promptDiffEl('span', 'pdiff-legend-del', `− ${labelA}`, 'del'));
    if (labelA && labelB) legend.appendChild(document.createTextNode(' '));
    if (labelB) legend.appendChild(_promptDiffEl('span', 'pdiff-legend-add', `+ ${labelB}`, 'add'));
    container.appendChild(legend);
  }
  if (diff.added === 0 && diff.removed === 0) {
    container.appendChild(_promptDiffEl('p', 'pdiff-note', 'Formatting changed only — no token differences.'));
    return diff;
  }
  const body = _promptDiffEl('div', 'pdiff-body');
  body.setAttribute('role', 'group');
  body.setAttribute('aria-label', heading || 'Prompt differences');
  if (typeof maxLines === 'number' && maxLines > 0 && body.style) {
    body.style.maxHeight = `${maxLines}lh`;
    body.style.overflowY = 'auto';
  }
  const sep = diff.mode === 'tags' ? ', ' : ' ';
  for (let i = 0; i < diff.tokens.length; i++) {
    if (i > 0) body.appendChild(document.createTextNode(sep));
    const tok = diff.tokens[i];
    if (tok.kind === 'del' || tok.kind === 'add') {
      const isDel = tok.kind === 'del';
      const el = _promptDiffEl(isDel ? 'del' : 'ins', isDel ? 'pdiff-del' : 'pdiff-add', null, tok.kind);
      el.appendChild(_promptDiffEl('span', 'pdiff-mark', isDel ? '− ' : '+ '));
      el.appendChild(_promptDiffEl('span', 'pdiff-text', tok.text));
      body.appendChild(el);
    } else {
      body.appendChild(_promptDiffEl('span', 'pdiff-same', tok.text));
    }
  }
  container.appendChild(body);
  return diff;
}
