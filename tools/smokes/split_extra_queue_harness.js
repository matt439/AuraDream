// Extracted from smoke-split-extra-queue.json (async fatal setup harness).
window.__initSplitExtraQueue = async () => {
  const until = async (fn, ms = 120000) => {
    const end = Date.now() + ms;
    while (Date.now() < end) {
      if (await fn()) return true;
      await new Promise(resolve => setTimeout(resolve, 150));
    }
    return false;
  };
  const assert = (value, why) => { if (!value) throw Error(why); };
  assert(await until(() => loadedModel === 'black-forest-labs/FLUX.1-Krea-dev' && Number.isInteger(modelRevision)
    && !busy && !submitting && !jobListing && !galleryPending && !els.allModels.checked
    && !binMode && !sheetMode && galleryRecords.length === 0), 'fresh FLUX browser did not settle cold/empty');
  const q = window.__splitExtra = {
    until, assert, native: window.fetch.bind(window), grants: [], previews: [], lists: [],
    streams: [], queueWrites: [], errors: [], forbidden: [], phase: 'preparation',
    expectedJobs: new Set(), preparationDone: false, swapAllowed: false,
  };
  q.payloads = {
    sourceA: { prompt: '1girl, red hair, owned split source A', width: 256, height: 256,
      steps: 1, guidance_scale: 3.5, seed: 9101, num_images: 1, runs: 1 },
    sourceB: { prompt: '1girl, red hair, owned split source B', width: 384, height: 256,
      steps: 100, guidance_scale: 3.5, seed: 9102, num_images: 1, runs: 1 },
    predecessor: { prompt: 'owned split receipt predecessor', width: 256, height: 256,
      steps: 20, guidance_scale: 3.5, seed: 9103, num_images: 1, runs: 2 },
  };
  q.sameBody = (body, expected) => body && Object.keys(body).sort().join() === Object.keys(expected).sort().join()
    && Object.keys(expected).every(key => JSON.stringify(body[key]) === JSON.stringify(expected[key]));
  q.idsAre = (ids, expected) => Array.isArray(ids) && ids.length === expected.length && new Set(ids).size === ids.length
    && JSON.stringify([...ids].sort((a,b)=>a-b)) === JSON.stringify([...expected].sort((a,b)=>a-b));
  q.read = async path => {
    const url = new URL(path, location.href);
    assert(url.origin === location.origin && url.pathname.startsWith('/api/'), 'passive read escaped same-origin API');
    const response = await q.native(url.href, { method: 'GET' });
    assert(response.ok, 'passive actual GET failed: ' + url.pathname + ' ' + response.status);
    return response.json();
  };
  q.post = (path, body) => api(path, { method: 'POST',
    ...(body === undefined ? {} : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) });
  q.grant = (name, path, body) => {
    assert(!q.grants.some(grant => grant.name === name), 'duplicate exact POST grant');
    const grant = { name, path, body, seen: 0, forwarded: false, done: false };
    q.grants.push(grant);
    return grant;
  };
  q.grantFor = name => {
    const grant = q.grants.find(item => item.name === name);
    assert(!!grant, 'missing exact grant: ' + name);
    return grant;
  };
  for (const name of Object.keys(q.payloads)) q.grant(name, '/api/generate', q.payloads[name]);
  q.panel = () => JSON.stringify({ composer: setupComposerState(), search: els.search.value, sheet: sheetMode });
  q.rowIds = () => [...els.queueList.querySelectorAll(':scope > li[data-id]')].map(row=>row.dataset.id);
  q.opens = id => q.streams.filter(stream=>stream.id === id).length;
  q.reveal = target => {
    const element = typeof target === 'string' ? document.querySelector(target) : target;
    assert(!!element, 'native target is missing');
    const top = document.querySelector('.topbar').getBoundingClientRect().bottom + 16;
    const rect = element.getBoundingClientRect();
    if (rect.top < top) scrollBy(0, rect.top - top);
    else if (rect.bottom > innerHeight - 16) scrollBy(0, rect.bottom - innerHeight + 16);
    const box = element.getBoundingClientRect();
    const hit = document.elementFromPoint(box.left + box.width/2, box.top + box.height/2);
    assert(box.width > 0 && box.height > 0 && box.top >= top && box.bottom <= innerHeight
      && !!hit && (hit === element || element.contains(hit)), 'native target is clipped or covered');
    return element;
  };
  q.waitDone = async id => {
    let state;
    assert(await until(async () => {
      state = await q.read('/api/jobs/' + id);
      return ['done','error','cancelled'].includes(state.status);
    }), 'owned job did not settle: ' + id);
    assert(state.status === 'done', 'owned job failed: ' + id + ' ' + state.status);
    return state;
  };
  q.source = async name => {
    const answer = await q.post('/api/generate', q.payloads[name]);
    assert(answer.job_id === q.grantFor(name).actual.job_id, 'source answer differs from actual accepted body');
    const state = await q.waitDone(answer.job_id);
    assert(state.images?.length === 1, 'owned source did not make exactly one actual image');
    const image = state.images[0];
    const payload = q.payloads[name];
    assert(image.model_id === loadedModel && image.prompt === payload.prompt && image.width === payload.width
      && image.height === payload.height && image.steps === payload.steps && image.seed === payload.seed,
      'actual source did not retain its requested model/prompt/size/steps/seed');
    return { answer, state, image };
  };
  q.swap = { seen: 0, forwarded: false, ready: false, released: false, delivered: false };
  q.swap.wait = new Promise(resolve => { q.swap.release = () => {
    assert(q.adoptedBeforeReceipt === true, 'Swap receipt release lacks actual B-adoption witness');
    q.swap.released = true; resolve();
  }; });
  q.armListing = () => {
    assert(!q.listGate, 'adopter list gate armed twice');
    const gate = q.listGate = { released: false, armed: true, wait: null };
    gate.wait = new Promise(resolve => { gate.release = () => {
      assert(q.actualWitness?.verified === true, 'ordinary listing release lacks actual A-terminal/B-active witness');
      gate.released = true; resolve();
    }; });
  };
  addEventListener('error', event=>q.errors.push(event.message));
  addEventListener('unhandledrejection', event=>q.errors.push(String(event.reason)));
  const originalSetQueue = setQueue;
  setQueue = function (...args) {
    const answer = originalSetQueue.apply(this,args);
    q.queueWrites.push({ phase: q.phase, receiptDelivered: q.swap.delivered,
      current: currentJob, watched: currentJob !== null && watchedJobs.has(currentJob),
      queued: [...queuedIds], rows: q.rowIds() });
    return answer;
  };
  const OriginalES = window.EventSource;
  window.EventSource = class OwnedObservedEventSource extends OriginalES {
    constructor(url, init) {
      const parsed = new URL(String(url), location.href);
      const match = /^\/api\/jobs\/([^/]+)\/stream$/.exec(parsed.pathname);
      if (parsed.origin !== location.origin || !match || !q.expectedJobs.has(match[1])) {
        q.forbidden.push({ method: 'EventSource', path: parsed.pathname });
        throw Error('fixture refused an unowned EventSource');
      }
      super(url, init);
      q.streams.push({ id: match[1], source: this });
    }
  };
  const refuse = (method,url,reason) => {
    q.forbidden.push({ method, path: url.pathname + url.search, reason });
    return new Response(JSON.stringify({ detail: 'Split-receipt fixture refused an ungranted operation' }),
      { status: 409, headers: { 'Content-Type': 'application/json' } });
  };
  window.fetch = async (input, options) => {
    const url = new URL(typeof input === 'string' ? input : input.url, location.href);
    const method = String(options?.method ?? (typeof input === 'string' ? 'GET' : input.method) ?? 'GET').toUpperCase();
    if (url.origin !== location.origin) return refuse(method,url,'foreign origin');
    if (method === 'GET') {
      if (url.pathname !== '/api/jobs' || url.search) return q.native(input,options);
      const gate = q.listGate;
      const entry = { gated: !!gate && !gate.released, forwarded: false, done: false, phase: q.phase };
      q.lists.push(entry);
      try {
        if (entry.gated) await gate.wait;
        entry.forwarded = true;
        entry.forwardedAfterWitness = q.actualWitness?.verified === true;
        const response = await q.native(input,options);
        entry.status = response.status;
        entry.actual = await response.clone().json();
        entry.done = true;
        return response;
      } catch(error) { entry.error=String(error?.stack ?? error); entry.done=true; throw error; }
    }
    if (method !== 'POST') return refuse(method,url,'mutating verb outside exact owned POSTs');
    let body;
    try { body = options?.body == null || options.body === '' ? undefined : JSON.parse(options.body); }
    catch { return refuse(method,url,'unrecognized POST body'); }
    const path = url.pathname + url.search;
    const grant = q.grants.find(item=>item.seen === 0 && item.path === path
      && (body === undefined ? item.body === undefined : q.sameBody(body,item.body)));
    if (grant) {
      grant.seen++;
      grant.forwarded=true;
      try {
        const response=await q.native(input,options);
        grant.status=response.status;
        grant.actual=await response.clone().json();
        grant.done=true;
        if (grant.path === '/api/generate' && response.ok) q.expectedJobs.add(grant.actual.job_id);
        return response;
      } catch(error) { grant.error=String(error?.stack ?? error); grant.done=true; throw error; }
    }
    const swapShape = body && q.sourceIds && q.idsAre(body.ids,q.sourceIds) && body.field === 'prompt'
      && Array.isArray(body.swaps) && body.swaps.length === 1
      && Object.keys(body.swaps[0]).sort().join() === 'find,replace' && body.swaps[0].find === 'red hair'
      && ['', 'silver hair'].includes(body.swaps[0].replace);
    if (url.pathname === '/api/swap-tags/preview' && !url.search && swapShape
      && Object.keys(body).sort().join() === 'field,ids,swaps' && q.previews.length < 6) {
      const preview={ body, done:false };
      q.previews.push(preview);
      try {
        const response=await q.native(input,options);
        preview.status=response.status;
        preview.actual=await response.clone().json();
        preview.done=true;
        return response;
      } catch(error) {
        preview.done=true; preview.aborted=error?.name === 'AbortError';
        if (!preview.aborted) preview.error=String(error?.stack ?? error);
        throw error;
      }
    }
    if (url.pathname === '/api/swap-tags' && !url.search && q.swapAllowed && q.swap.seen === 0
      && swapShape && body.swaps[0].replace === 'silver hair'
      && Object.keys(body).sort().join() === 'expected,field,ids,swaps' && q.idsAre(body.expected,q.sourceIds)) {
      const post=q.swap;
      post.seen++; post.forwarded=true; post.request=body;
      try {
        const response=await q.native(input,options);
        post.status=response.status;
        post.actual=await response.clone().json();
        assert(response.ok && typeof post.actual.job_id === 'string' && post.actual.more?.length === 1
          && typeof post.actual.more[0].job_id === 'string' && post.actual.job_id !== post.actual.more[0].job_id
          && post.actual.queued === 2 && post.actual.pruned === 0 && post.actual.planned === 0,
          'actual native Swap did not return two committed split receipts');
        q.A=post.actual.job_id; q.B=post.actual.more[0].job_id;
        q.expectedJobs.add(q.A); q.expectedJobs.add(q.B);
        post.ready=true;
        await post.wait;
        post.delivered=true;
        return response;
      } catch(error) { post.error=String(error?.stack ?? error); throw error; }
    }
    return refuse(method,url,'no unused exact route/payload grant');
  };
  const current=await q.read('/api/gallery?limit=20');
  const all=await q.read('/api/gallery?all_models=true&limit=20');
  const active=await q.read('/api/jobs');
  const history=await q.read('/api/jobs?include_finished=true');
  const backup=await q.read('/api/gallery/automatic-backup');
  assert(current.total === 0 && current.items.length === 0 && all.total === 2 && all.items.length === 2
    && all.items.every(row=>row.run_id === 'planted' && row.job_id === 'planted' && row.model_id !== loadedModel)
    && all.items.filter(row=>row.favorite).length === 1, 'fresh scratch fake does not have only its untouched planted pair');
  assert(active.length === 0 && history.length === 0 && queuedIds.length === 0 && submissions.size === 0
    && !currentJob && selectedIds().length === 0 && !selectMode, 'fresh scratch fake/page has prior jobs or picks');
  assert(backup.enabled === false && backup.credential_configured === false
    && backup.credential_state === 'not_configured', 'default-off automatic backup metadata is not cold');
  q.planted=JSON.stringify([...all.items].sort((a,b)=>a.id-b.id));
  q.before=q.panel();
  return true;
};
