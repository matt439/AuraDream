// Extracted from smoke-runs-favorite-counts.json (async fatal setup harness).
window.__initRunsFavoriteCounts = async () => {
  const until = async (fn, ms = 20000) => {
    const end = Date.now() + ms;
    while (Date.now() < end) {
      if (await fn()) return true;
      await new Promise(resolve => setTimeout(resolve, 40));
    }
    return false;
  };
  const assert = (value, why) => { if (!value) throw Error(why); };
  assert(await until(() => loadedModel === 'black-forest-labs/FLUX.1-Krea-dev'
    && !els.allModels.checked && !galleryPending && !jobListing && !busy && !submitting
    && els.runList.disabled && els.runList.options[0]?.textContent === 'No runs yet'),
    'fresh FLUX current scope did not settle empty');
  const q = window.__runStars = {
    until, assert, posts: [], loads: [], runReads: [], reads: [], errors: [], forbidden: [],
    openRuns: [], changes: [], native: window.fetch.bind(window), dispatchLoad: null,
  };
  q.read = async path => {
    const url = new URL(path, location.href);
    assert(url.origin === location.origin && url.pathname.startsWith('/api/'), 'fixture GET escaped same-origin API');
    q.reads.push(url.pathname + url.search);
    const response = await q.native(url.href, { method: 'GET' });
    assert(response.ok, 'actual fixture GET failed: ' + url.pathname + ' ' + response.status);
    return response.json();
  };
  q.panel = () => JSON.stringify({
    composer: setupComposerState(), search: els.search.value, sheet: sheetMode,
  });
  q.option = () => [...els.runList.options].find(option => option.value === q.run);
  q.countIs = value => {
    const option = q.option();
    if (!option) return false;
    const stars = String.fromCodePoint(0x2605);
    return value ? option.textContent.includes(' ' + value + stars) : !option.textContent.includes(stars);
  };
  q.uiIs = (ids, value) => ids.every(id => {
    const rec = galleryRecords.find(row => row.id === id);
    const card = document.querySelector('#gallery .card[data-id="' + id + '"]');
    return rec?.favorite === value && card?.classList.contains('fav') === value
      && card.querySelector('.star')?.getAttribute('aria-pressed') === String(value);
  });
  q.reveal = target => {
    const element = typeof target === 'string' ? document.querySelector(target) : target;
    assert(!!element, 'native fixture target is missing');
    const top = document.querySelector('.topbar').getBoundingClientRect().bottom + 16;
    const rect = element.getBoundingClientRect();
    if (rect.top < top) scrollBy(0, rect.top - top);
    else if (rect.bottom > innerHeight - 16) scrollBy(0, rect.bottom - innerHeight + 16);
    const box = element.getBoundingClientRect();
    const hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
    assert(box.width > 0 && box.height > 0 && box.top >= top && box.bottom <= innerHeight
      && !!hit && (hit === element || element.contains(hit)), 'native fixture target is clipped or covered');
    return element;
  };
  q.focusRuns = () => {
    q.reveal(els.runList);
    els.runList.focus({ preventScroll: true });
    assert(document.activeElement === els.runList && !els.runList.disabled, 'closed native Runs focus failed');
    q.selectNode = els.runList;
  };
  q.sameCandidate = () => els.runList === q.selectNode && document.activeElement === q.selectNode
    && runPending === q.run && els.runList.value === q.run && !sheetMode && q.openRuns.length === 0;
  q.arm = (name, kind, ids, value, mode) => {
    assert(!q.posts.some(post => post.name === name) && ['held-real', 'held-unforwarded-500'].includes(mode),
      'invalid or duplicate favorite grant');
    const post = { name, kind, ids: [...ids].sort((a,b) => a-b), value, mode,
      seen: 0, forwarded: false, ready: false, released: false, delivered: false };
    post.wait = new Promise(resolve => { post.release = () => { post.released = true; resolve(); }; });
    q.posts.push(post);
    return post;
  };
  q.post = name => {
    const post = q.posts.find(item => item.name === name);
    assert(!!post, 'favorite grant not declared: ' + name);
    return post;
  };
  q.ready = async name => {
    const post = q.post(name);
    assert(await until(() => post.ready || post.error), 'favorite response boundary was not reached: ' + name);
    assert(!post.error && post.seen === 1 && !post.delivered, 'favorite response gate failed: ' + name);
    if (post.mode === 'held-real') {
      assert(post.forwarded && post.actualStatus === 200, 'owned actual favorite POST did not succeed');
      if (post.kind === 'single') assert(post.actual.id === post.ids[0] && post.actual.favorite === post.value,
        'actual single favorite body is wrong');
      else assert(JSON.stringify([...post.actual.changed].sort((a,b)=>a-b)) === JSON.stringify(post.ids)
        && post.actual.already.length === 0 && post.actual.binned.length === 0 && post.actual.missing.length === 0,
        'actual picked favorite body is not exactly the owned two changed rows');
    } else assert(!post.forwarded && post.actual === undefined, 'controlled failure accidentally reached storage');
    return post;
  };
  q.finished = () => q.posts.every(post => post.seen === 1 && post.ready && post.released && post.delivered && !post.error)
    && q.loads.every(load => load.done && !load.error)
    && q.runReads.every(read => read.done && !read.error);
  q.pngs = async rows => Promise.all(rows.map(async row => {
    const url = new URL(row.url, location.href);
    assert(url.origin === location.origin && q.pngURLs.includes(url.href), 'PNG check escaped the exact owned URL list');
    const response = await q.native(url.href, { method: 'GET', cache: 'no-store' });
    assert(response.ok && response.headers.get('Content-Type')?.includes('image/png'), 'owned PNG GET failed');
    const bytes = await response.arrayBuffer();
    const hash = [...new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))]
      .map(value => value.toString(16).padStart(2, '0')).join('');
    return { id: row.id, size: bytes.byteLength, hash };
  }));
  q.rowWithoutFavorite = row => {
    const { favorite, ...rest } = row;
    return rest;
  };
  addEventListener('error', event => q.errors.push(event.message));
  addEventListener('unhandledrejection', event => q.errors.push(String(event.reason)));
  const originalLoad = loadRuns;
  loadRuns = function (...args) {
    const entry = { allModels: els.allModels.checked, done: false };
    q.loads.push(entry);
    const prior = q.dispatchLoad;
    q.dispatchLoad = entry;
    let promise;
    try { promise = originalLoad.apply(this, args); } finally { q.dispatchLoad = prior; }
    Promise.resolve(promise).then(() => { entry.done = true; }, error => {
      entry.error = String(error?.stack ?? error); entry.done = true;
    });
    return promise;
  };
  const originalShow = showRun;
  showRun = function (...args) { q.openRuns.push(args[0]); return originalShow.apply(this, args); };
  const originalChange = els.allModels.onchange;
  els.allModels.onchange = function (...args) {
    q.changes.push({ checked: this.checked, trusted: args[0]?.isTrusted === true });
    return originalChange.apply(this, args);
  };
  const refuse = (method, url, why) => {
    q.forbidden.push({ method, path: url.pathname + url.search, why });
    return new Response(JSON.stringify({ detail: 'Favorite-count fixture refused an ungranted operation' }),
      { status: 409, headers: { 'Content-Type': 'application/json' } });
  };
  window.fetch = async (input, options) => {
    const url = new URL(typeof input === 'string' ? input : input.url, location.href);
    const method = String(options?.method ?? (typeof input === 'string' ? 'GET' : input.method) ?? 'GET').toUpperCase();
    if (url.origin !== location.origin) return refuse(method, url, 'foreign origin');
    if (method === 'GET') {
      if (url.pathname !== '/api/runs') return q.native(input, options);
      const read = { path: url.pathname + url.search, allModels: url.searchParams.get('all_models') === 'true',
        load: q.dispatchLoad, done: false };
      q.runReads.push(read);
      try {
        const response = await q.native(input, options);
        read.status = response.status;
        read.actual = await response.clone().json();
        read.done = true;
        return response;
      } catch (error) { read.error = String(error); read.done = true; throw error; }
    }
    if (method !== 'POST') return refuse(method, url, 'mutating verb outside exact POST grants');
    let spec = null;
    const single = /^\/api\/images\/([1-9][0-9]*)\/favorite$/.exec(url.pathname);
    if (single && (options?.body == null || options.body === '') && url.searchParams.size === 1
        && ['true','false'].includes(url.searchParams.get('value'))) {
      spec = { kind: 'single', ids: [+single[1]], value: url.searchParams.get('value') === 'true' };
    } else if (url.pathname === '/api/images/favorite' && !url.search) {
      try {
        const body = JSON.parse(options?.body ?? '');
        if (body && Object.keys(body).sort().join() === 'ids,value' && Array.isArray(body.ids)
            && body.ids.every(Number.isSafeInteger) && new Set(body.ids).size === body.ids.length
            && typeof body.value === 'boolean') {
          spec = { kind: 'bulk', ids: [...body.ids].sort((a,b) => a-b), value: body.value };
        }
      } catch {}
    }
    const post = spec && q.posts.find(item => item.seen === 0 && item.kind === spec.kind && item.value === spec.value
      && JSON.stringify(item.ids) === JSON.stringify(spec.ids));
    if (!post) return refuse(method, url, 'no unused exact favorite ID/value/body grant');
    post.seen++;
    post.path = url.pathname + url.search;
    post.runsBefore = q.runReads.length;
    try {
      let response;
      if (post.mode === 'held-real') {
        post.forwarded = true;
        response = await q.native(input, options);
        post.actualStatus = response.status;
        post.actual = await response.clone().json();
      }
      post.ready = true;
      await post.wait;
      post.delivered = true;
      return post.mode === 'held-real' ? response
        : new Response(JSON.stringify({ detail: 'Controlled favorite refusal before dispatch' }),
          { status: 500, headers: { 'Content-Type': 'application/json' } });
    } catch (error) { post.error = String(error?.stack ?? error); throw error; }
  };
  const gallery = await q.read('/api/gallery?all_models=true&limit=20');
  const runs = await q.read('/api/runs?all_models=true&limit=200');
  const active = await q.read('/api/jobs');
  const history = await q.read('/api/jobs?include_finished=true');
  const backup = await q.read('/api/gallery/automatic-backup');
  assert(gallery.total === 2 && gallery.items.length === 2
    && gallery.items.every(row => row.job_id === 'planted' && row.run_id === 'planted'
      && row.model_id === 'krea/Krea-2-Turbo'), 'fresh fake is not exactly the two actual planted other-model rows');
  assert(runs.length === 1 && runs[0].run_id === 'planted' && runs[0].images === 2 && runs[0].favorites === 1,
    'actual planted Runs summary does not start with one favorite');
  assert(gallery.items.filter(row => row.favorite).length === 1, 'actual planted stars are not one true/one false');
  assert(active.length === 0 && history.length === 0 && !currentJob && queuedIds.length === 0
    && submissions.size === 0 && !binMode && !sheetMode, 'fixture did not start cold');
  assert(backup.enabled === false && backup.credential_configured === false
    && backup.credential_state === 'not_configured', 'automatic backup metadata is not cold/default-off');
  q.rows = [...gallery.items].sort((a,b)=>a.id-b.id);
  q.ids = q.rows.map(row => row.id);
  q.run = runs[0].run_id;
  q.starred = q.rows.find(row => row.favorite).id;
  q.unstarred = q.rows.find(row => !row.favorite).id;
  q.pngURLs = q.rows.map(row => new URL(row.url, location.href).href);
  q.pngBefore = await q.pngs(q.rows);
  q.recordBefore = JSON.stringify(q.rows.map(q.rowWithoutFavorite));
  q.before = q.panel();
  q.reveal(els.allModels);
  return true;
};
