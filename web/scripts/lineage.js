// AuraDream's page script: the image lineage dialog — derivation tree,
// missing/truncated notes, batch-mate siblings strip and lightbox handoffs.
// Classic script: declarations only; state.js has the shared-global contract.
'use strict';

const LINEAGE_EDGE_LABELS = {
  refine: 'Refined',
  inpaint: 'Inpainted',
  outpaint: 'Outpainted',
  tiled_refine: 'Tiled Refine',
  edit: 'Edited',
  detailer: 'Detailed',
  reference: 'Reference',
  controlnet: 'ControlNet guide',
};

const LINEAGE_SECONDARY_LABELS = {
  refine: 'refine',
  inpaint: 'inpaint',
  outpaint: 'outpaint',
  tiled_refine: 'tiled refine',
  edit: 'edit',
  detailer: 'detailer',
  reference: 'ref',
  controlnet: 'guide',
};

const LINEAGE_EDGE_PRIORITY = [
  'refine',
  'inpaint',
  'outpaint',
  'tiled_refine',
  'edit',
  'detailer',
  'controlnet',
  'reference',
];

const LINEAGE_MAX_DEPTH = 16;

let lineageState = { requestId: 0, controller: null, focusId: null, opener: null, data: null };

function lineageEdgeLabel(kind) {
  return LINEAGE_EDGE_LABELS[kind] ?? String(kind || 'Derived');
}

function lineageSecondaryBadgeText(edge) {
  const short = LINEAGE_SECONDARY_LABELS[edge.kind] ?? lineageEdgeLabel(edge.kind).toLowerCase();
  return `+ ${short} #${edge.source}`;
}

function lineageSeedText(node) {
  const seed = node?.seed_decimal ?? node?.seed;
  return seed == null || seed === '' ? '' : String(seed);
}

function lineageEdgeRank(kind) {
  const idx = LINEAGE_EDGE_PRIORITY.indexOf(kind);
  return idx < 0 ? LINEAGE_EDGE_PRIORITY.length : idx;
}

function lineageNodeMeta(node) {
  const parts = [];
  if (node.width && node.height) parts.push(`${node.width}×${node.height}`);
  if (node.model_id) parts.push(checkpointName(node.model_id));
  const seed = lineageSeedText(node);
  if (seed) parts.push(`seed #${seed}`);
  return parts.join(' · ');
}

function lineageShowError(message) {
  const slot = $('lineage-error');
  if (slot) showError(message, false, { slot, mirror: false });
}

function lineageSetStatus(message) {
  const status = $('lineage-status');
  if (status) status.textContent = message;
}

function releaseLineageImages() {
  for (const id of ['lineage-tree', 'lineage-siblings']) {
    const root = $(id);
    if (!root) continue;
    root.querySelectorAll('img').forEach((img) => {
      img.removeAttribute('src');
    });
  }
}

function abortLineageRequest() {
  if (lineageState.controller) {
    lineageState.controller.abort();
    lineageState.controller = null;
  }
}

function lineageFocusNode(data = lineageState.data) {
  if (!data?.nodes?.length) return null;
  return data.nodes.find((n) => n.is_focus || n.id === data.focus_id) ?? null;
}

async function fetchLineageRecord(node) {
  const binned = Boolean(node.binned || node.binned_at);
  const existing = recordsWithId(node.id).find((r) => Boolean(r.binned_at) === binned);
  if (existing) return existing;
  const query = binned ? '?binned=true' : '';
  return api(`/api/images/${encodeURIComponent(node.id)}${query}`);
}

function closeLineageForHandoff() {
  const dialog = $('lineage-dialog');
  lineageState.opener = null;
  if (dialog?.open) dialog.close();
}

async function openLineageRecord(node) {
  const dialog = $('lineage-dialog');
  const reqId = lineageState.requestId;
  lineageShowError('');
  try {
    const rec = await fetchLineageRecord(node);
    if (!dialog?.open || reqId !== lineageState.requestId) return;
    closeLineageForHandoff();
    openLightbox(rec, [rec]);
  } catch (err) {
    if (!dialog?.open || reqId !== lineageState.requestId || err?.name === 'AbortError') return;
    lineageShowError(err?.message || `Could not open #${node.id}.`);
  }
}

async function compareLineageWithFocus(otherNode) {
  const dialog = $('lineage-dialog');
  const focusNode = lineageFocusNode();
  const reqId = lineageState.requestId;
  if (!focusNode) {
    lineageShowError('The current focus image is unavailable to compare.');
    return;
  }
  if (isGone(focusNode.id)) {
    lineageShowError(`Restore #${focusNode.id} before comparing it.`);
    return;
  }
  if (isGone(otherNode.id)) {
    lineageShowError(`Restore #${otherNode.id} before comparing it.`);
    return;
  }
  lineageShowError('');
  try {
    const [focusRec, otherRec] = await Promise.all([
      fetchLineageRecord(focusNode),
      fetchLineageRecord(otherNode),
    ]);
    if (!dialog?.open || reqId !== lineageState.requestId) return;
    if (isGone(focusRec.id) || isGone(otherRec.id)) {
      const goneId = isGone(focusRec.id) ? focusRec.id : otherRec.id;
      lineageShowError(`#${goneId} is no longer available to compare.`);
      return;
    }
    const pair = [focusRec, otherRec];
    closeLineageForHandoff();
    openLightbox(focusRec, pair);
    lbPickedPair = pair;
    comparePickedPair(focusRec);
  } catch (err) {
    if (!dialog?.open || reqId !== lineageState.requestId || err?.name === 'AbortError') return;
    lineageShowError(err?.message || `Could not compare #${focusNode.id} and #${otherNode.id}.`);
  }
}

function makeLineageButton(text, className, title, onClick) {
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = className;
  btn.textContent = text;
  if (title) btn.title = title;
  btn.addEventListener('click', onClick);
  return btn;
}

function makeLineageBadge(text, className) {
  const badge = document.createElement('span');
  badge.className = className ? `lineage-badge ${className}` : 'lineage-badge';
  badge.textContent = text;
  return badge;
}

function makeLineageThumb(node, className) {
  const src = node.thumb_url || node.url;
  if (!src) {
    const empty = document.createElement('span');
    empty.className = `${className} lineage-thumb-empty`;
    empty.setAttribute('aria-hidden', 'true');
    empty.textContent = `#${node.id}`;
    return empty;
  }
  const img = document.createElement('img');
  img.className = className;
  img.src = src;
  img.loading = 'lazy';
  img.alt = '';
  img.decoding = 'async';
  img.addEventListener('error', () => {
    if (!img.isConnected) return;
    const fallback = document.createElement('span');
    fallback.className = `${className} lineage-thumb-empty`;
    fallback.setAttribute('aria-hidden', 'true');
    fallback.textContent = `#${node.id}`;
    img.replaceWith(fallback);
  }, { once: true });
  return img;
}

function buildLineageGraph(data) {
  const nodes = Array.isArray(data?.nodes) ? data.nodes : [];
  const edges = Array.isArray(data?.edges) ? data.edges : [];
  const nodeById = new Map();
  for (const node of nodes) nodeById.set(node.id, node);

  const seenEdges = new Set();
  const incomingByTarget = new Map();
  for (const edge of edges) {
    if (!edge || !nodeById.has(edge.source) || !nodeById.has(edge.target) || edge.source === edge.target) continue;
    const key = `${edge.source}|${edge.target}|${edge.kind}`;
    if (seenEdges.has(key)) continue;
    seenEdges.add(key);
    let list = incomingByTarget.get(edge.target);
    if (!list) {
      list = [];
      incomingByTarget.set(edge.target, list);
    }
    list.push(edge);
  }

  const primaryEdgeByTarget = new Map();
  const secondaryEdgesByTarget = new Map();
  const childrenByParent = new Map();

  for (const [targetId, incoming] of incomingByTarget) {
    incoming.sort((a, b) => (lineageEdgeRank(a.kind) - lineageEdgeRank(b.kind)) || (a.source - b.source));
    const [primary, ...rest] = incoming;
    primaryEdgeByTarget.set(targetId, primary);
    if (rest.length) secondaryEdgesByTarget.set(targetId, rest);
    let children = childrenByParent.get(primary.source);
    if (!children) {
      children = [];
      childrenByParent.set(primary.source, children);
    }
    children.push({ id: targetId, edge: primary });
  }

  for (const children of childrenByParent.values()) {
    children.sort((a, b) => {
      const nodeA = nodeById.get(a.id);
      const nodeB = nodeById.get(b.id);
      const timeA = String(nodeA?.created_at ?? '');
      const timeB = String(nodeB?.created_at ?? '');
      return timeA.localeCompare(timeB) || (a.id - b.id);
    });
  }

  const roots = nodes
    .filter((node) => !primaryEdgeByTarget.has(node.id))
    .map((node) => node.id)
    .sort((a, b) => a - b);

  if (!roots.length && nodes.length) {
    const focus = lineageFocusNode(data);
    roots.push(focus ? focus.id : nodes[0].id);
  }

  return {
    nodes,
    nodeById,
    primaryEdgeByTarget,
    secondaryEdgesByTarget,
    childrenByParent,
    roots,
  };
}

function buildLineageNodeCard(node, { focusId, edge, secondaryEdges, depthLimited, parentRendered }) {
  const isFocus = Boolean(node.is_focus || node.id === focusId);
  const isBinned = Boolean(node.binned || node.binned_at);

  const card = document.createElement('div');
  card.className = 'lineage-node';
  if (isFocus) card.classList.add('is-focus');
  if (isBinned) card.classList.add('is-binned');
  card.dataset.id = String(node.id);

  card.append(makeLineageThumb(node, 'lineage-thumb'));

  const info = document.createElement('div');
  info.className = 'lineage-node-info';

  const head = document.createElement('div');
  head.className = 'lineage-node-head';
  head.append(makeLineageBadge(`#${node.id}`, 'is-id'));
  if (isFocus) head.append(makeLineageBadge('Current', 'is-current'));
  if (isBinned) head.append(makeLineageBadge('Binned', 'is-binned'));
  if (node.favorite) {
    const star = makeLineageBadge('★', 'is-star');
    star.setAttribute('aria-label', 'Starred');
    star.title = 'Starred';
    head.append(star);
  }
  if (edge) {
    head.append(makeLineageBadge(lineageEdgeLabel(edge.kind), 'is-edge'));
  }
  if (!parentRendered && edge) {
    head.append(makeLineageBadge(lineageSecondaryBadgeText(edge), 'is-secondary'));
  }
  if (secondaryEdges?.length) {
    for (const sec of secondaryEdges) {
      head.append(makeLineageBadge(lineageSecondaryBadgeText(sec), 'is-secondary'));
    }
  }
  if (depthLimited) {
    head.append(makeLineageBadge('Depth limit', 'is-warn'));
  }
  info.append(head);

  const meta = document.createElement('p');
  meta.className = 'lineage-node-meta';
  meta.textContent = lineageNodeMeta(node);
  info.append(meta);

  if (node.prompt) {
    const prompt = document.createElement('p');
    prompt.className = 'lineage-node-prompt';
    prompt.textContent = node.prompt;
    info.append(prompt);
  }

  card.append(info);

  const actions = document.createElement('div');
  actions.className = 'lineage-node-actions';
  if (!isFocus) {
    actions.append(makeLineageButton(
      'Focus lineage',
      'ghost small',
      `Show lineage centered on #${node.id}`,
      () => { void openLineage(node.id, lineageState.opener); },
    ));
  }
  actions.append(makeLineageButton(
    'Open',
    isFocus ? 'primary small' : 'ghost small',
    `Open #${node.id} in the lightbox`,
    () => { void openLineageRecord(node); },
  ));
  if (!isFocus) {
    const compareBtn = makeLineageButton(
      'Compare',
      'ghost small',
      isGone(node.id)
        ? `Restore #${node.id} before comparing it`
        : `Compare #${focusId} and #${node.id} in the lightbox`,
      () => { void compareLineageWithFocus(node); },
    );
    if (isGone(node.id)) compareBtn.setAttribute('aria-disabled', 'true');
    actions.append(compareBtn);
  }
  card.append(actions);
  return card;
}

function renderLineageMissingNotes(data) {
  const notes = [];
  const missing = Array.isArray(data?.missing_parents) ? data.missing_parents : [];
  for (const entry of missing) {
    const id = typeof entry === 'object' && entry !== null ? (entry.id ?? entry.source) : entry;
    if (id != null) notes.push(`Source #${id} is no longer in the gallery`);
  }
  if (data?.truncated) {
    const count = Array.isArray(data.nodes) && data.nodes.length ? data.nodes.length : 120;
    notes.push(`Showing first ${count} connected images`);
  }
  if (!notes.length) return null;
  const wrap = document.createElement('div');
  wrap.className = 'lineage-notes';
  for (const text of notes) {
    const p = document.createElement('p');
    p.className = 'lineage-note';
    p.textContent = text;
    wrap.append(p);
  }
  return wrap;
}

function renderLineageTree(data) {
  const tree = $('lineage-tree');
  if (!tree) return;
  tree.replaceChildren();

  const noteBlock = renderLineageMissingNotes(data);
  if (noteBlock) tree.append(noteBlock);

  const graph = buildLineageGraph(data);
  if (!graph.nodes.length) {
    const empty = document.createElement('p');
    empty.className = 'lineage-empty';
    empty.textContent = 'No lineage records were returned for this image.';
    tree.append(empty);
    return;
  }

  const focusId = data.focus_id ?? lineageState.focusId;
  const visited = new Set();

  function renderSubtree(nodeId, edge, depth, parentRendered) {
    if (visited.has(nodeId)) return null;
    const node = graph.nodeById.get(nodeId);
    if (!node) return null;
    visited.add(nodeId);

    const children = (graph.childrenByParent.get(nodeId) ?? []).filter((c) => !visited.has(c.id));
    const depthLimited = depth >= LINEAGE_MAX_DEPTH && children.length > 0;
    const li = document.createElement('li');
    li.className = 'lineage-item';
    li.append(buildLineageNodeCard(node, {
      focusId,
      edge: edge ?? graph.primaryEdgeByTarget.get(nodeId) ?? null,
      secondaryEdges: graph.secondaryEdgesByTarget.get(nodeId) ?? [],
      depthLimited,
      parentRendered,
    }));

    if (children.length && !depthLimited) {
      const childList = document.createElement('ul');
      childList.className = 'lineage-children';
      for (const child of children) {
        const sub = renderSubtree(child.id, child.edge, depth + 1, true);
        if (sub) childList.append(sub);
      }
      if (childList.childNodes.length) li.append(childList);
    }
    return li;
  }

  const rootList = document.createElement('ul');
  rootList.className = 'lineage-list';
  for (const rootId of graph.roots) {
    const item = renderSubtree(rootId, null, 0, false);
    if (item) rootList.append(item);
  }

  // Render any disconnected cycle members left unvisited.
  const remaining = graph.nodes
    .filter((node) => !visited.has(node.id))
    .sort((a, b) => ((a.id === focusId ? 0 : 1) - (b.id === focusId ? 0 : 1)) || (a.id - b.id));
  for (const node of remaining) {
    const item = renderSubtree(node.id, null, 0, false);
    if (item) rootList.append(item);
  }

  tree.append(rootList);
}

function renderLineageSiblings(data) {
  const section = $('lineage-siblings-section');
  const heading = $('lineage-siblings-heading');
  const list = $('lineage-siblings');
  if (!section || !heading || !list) return;

  const siblings = Array.isArray(data?.siblings) ? data.siblings : [];
  const total = typeof data?.siblings_total === 'number' ? data.siblings_total : siblings.length;
  if (!siblings.length) {
    section.hidden = true;
    list.replaceChildren();
    return;
  }

  section.hidden = false;
  heading.textContent = total > siblings.length
    ? `${siblings.length} of ${total} batch-mates`
    : `Same-run ${plural(siblings.length, 'batch-mate')}`;

  list.replaceChildren();
  const focusId = data.focus_id ?? lineageState.focusId;
  const fragment = document.createDocumentFragment();
  for (const sib of siblings) {
    const card = document.createElement('div');
    card.className = 'lineage-sibling';
    if (sib.binned || sib.binned_at) card.classList.add('is-binned');
    card.dataset.id = String(sib.id);

    card.append(makeLineageThumb(sib, 'lineage-sibling-thumb'));

    const meta = document.createElement('div');
    meta.className = 'lineage-sibling-meta';
    const idLine = document.createElement('div');
    idLine.className = 'lineage-sibling-id';
    idLine.append(makeLineageBadge(`#${sib.id}`, 'is-id'));
    if (sib.favorite) {
      const star = makeLineageBadge('★', 'is-star');
      star.setAttribute('aria-label', 'Starred');
      idLine.append(star);
    }
    if (sib.binned || sib.binned_at) idLine.append(makeLineageBadge('Binned', 'is-binned'));
    meta.append(idLine);

    const seed = lineageSeedText(sib);
    if (seed) {
      const seedLine = document.createElement('p');
      seedLine.className = 'lineage-sibling-seed';
      seedLine.textContent = `seed #${seed}`;
      meta.append(seedLine);
    }
    card.append(meta);

    const actions = document.createElement('div');
    actions.className = 'lineage-sibling-actions';
    actions.append(makeLineageButton(
      'Lineage',
      'ghost small',
      `Show lineage centered on #${sib.id}`,
      () => { void openLineage(sib.id, lineageState.opener); },
    ));
    const compareBtn = makeLineageButton(
      'Compare',
      'ghost small',
      isGone(sib.id)
        ? `Restore #${sib.id} before comparing it`
        : `Compare #${focusId} and #${sib.id} in the lightbox`,
      () => { void compareLineageWithFocus(sib); },
    );
    if (isGone(sib.id)) compareBtn.setAttribute('aria-disabled', 'true');
    actions.append(compareBtn);
    card.append(actions);

    fragment.append(card);
  }
  list.append(fragment);
}

async function openLineage(imageId, opener = document.activeElement) {
  const dialog = $('lineage-dialog');
  if (!dialog) return;

  abortLineageRequest();
  const controller = new AbortController();
  const requestId = lineageState.requestId + 1;
  lineageState = {
    requestId,
    controller,
    focusId: imageId,
    opener: opener ?? null,
    data: null,
  };

  const title = $('lineage-title');
  if (title) title.textContent = `Lineage for #${imageId}`;
  lineageSetStatus(`Loading lineage for #${imageId}…`);
  lineageShowError('');
  releaseLineageImages();
  $('lineage-tree')?.replaceChildren();
  const sibSection = $('lineage-siblings-section');
  if (sibSection) sibSection.hidden = true;
  $('lineage-siblings')?.replaceChildren();

  if (!dialog.open) dialog.showModal();

  try {
    const data = await api(`/api/images/${encodeURIComponent(imageId)}/lineage`, { signal: controller.signal });
    if (requestId !== lineageState.requestId || !dialog.open) return;
    lineageState.controller = null;
    lineageState.data = data;
    lineageState.focusId = data.focus_id ?? imageId;
    if (title) title.textContent = `Lineage for #${lineageState.focusId}`;
    const nodeCount = Array.isArray(data.nodes) ? data.nodes.length : 0;
    const edgeCount = Array.isArray(data.edges) ? data.edges.length : 0;
    const summary = [
      plural(nodeCount, 'image'),
      edgeCount ? plural(edgeCount, 'link') : '',
      data.truncated ? 'truncated' : '',
    ].filter(Boolean).join(' · ');
    lineageSetStatus(summary || `Focused on #${lineageState.focusId}`);
    renderLineageTree(data);
    renderLineageSiblings(data);
  } catch (err) {
    if (requestId !== lineageState.requestId || err?.name === 'AbortError' || !dialog.open) return;
    lineageState.controller = null;
    lineageSetStatus(`Could not load lineage for #${imageId}.`);
    lineageShowError(err?.message || `Could not load lineage for #${imageId}.`);
  }
}

function initLineage() {
  const dialog = $('lineage-dialog');
  if (!dialog) return;

  const closeBtn = $('lineage-close');
  closeBtn?.addEventListener('click', () => {
    if (dialog.open) dialog.close();
  });

  dialog.addEventListener('close', () => {
    lineageState.requestId += 1;
    abortLineageRequest();
    const opener = lineageState.opener;
    lineageState.opener = null;
    lineageState.data = null;
    releaseLineageImages();
    if (opener?.isConnected && (document.activeElement === document.body || !document.activeElement)) {
      opener.focus?.({ preventScroll: true });
    }
  });

  bindDialogBackdropClose(dialog, () => {
    if (dialog.open) dialog.close();
  });
}
