// AuraDream's page script: the last-run banner, run picker and opening a sheet.
// Declarations only; state.js has the shared-global load-order contract.
'use strict';

// ------------------------------------------------------------ the morning after

// localStorage is a per-browser convenience here and nothing more: it can be
// absent (a private window), blocked, or throw on access, and the page has to
// work the same without it.
function remembered(key) { try { return localStorage.getItem(key); } catch { return null; } }
function remember(key, value) { try { localStorage.setItem(key, value); } catch { /* unavailable */ } }
function forget(key) { try { localStorage.removeItem(key); } catch { /* unavailable */ } }

// Retained runs are the server's definition, independent of the composer or
// this tab's submission history. Every surface shares these availability
// answers and one submission path. A response belongs to its server/model
// context and request entry; a late answer never revives an old control.
const finishRuns = new Map();
const finishPresses = new Set();
let finishServerStamp = '';
const finishIdentity = () => JSON.stringify([serverStartedAt, modelRevision, loadedModel]);
const finishContext = () => JSON.stringify([finishIdentity(), finishServerStamp]);
const finishTools = () => [...document.querySelectorAll('button.finish-run-tool[data-run]')];

// A Then refine run's bases saved without their pass (a stop between the
// stages) are missing passes the server adds before its cells.
const missingPasses = (n) => `${n} missing pass${n === 1 ? '' : 'es'}`;

function finishRunWords(run, preview) {
  if (!preview?.available) return preview?.reason || 'Checking Finish run.';
  const count = [
    preview.cells ? `${plural(preview.images, 'image')} in ${plural(preview.cells, 'missing cell')}` : '',
    preview.passes ? missingPasses(preview.passes) : '',
  ].filter(Boolean).join(' and ');
  // A cell or a pass this run made, permanently deleted since: Finish draws
  // it again, and says so.
  const deleted = [
    preview.redrawn ? plural(preview.redrawn, 'permanently deleted cell') : '',
    preview.redrawn_passes ? `${preview.redrawn_passes} permanently deleted pass${preview.redrawn_passes === 1 ? '' : 'es'}` : '',
  ].filter(Boolean).join(' and ');
  const redraw = deleted ? `; ${deleted} will be redrawn` : '';
  const budget = preview.budget_minutes ? `; original ${preview.budget_minutes}-minute budget` : '';
  return `Finish ${count} of run ${run}${redraw}${budget}`;
}

function finishRunHold(button, state = finishRuns.get(button.dataset.run)) {
  return button.dataset.finishSent ? 'Sent: it runs as a job of its own'
    : button.closest('#review-runs') && !reviewRunsCurrent() ? 'Context changed. Refresh recent runs.'
    : binMode ? BIN_HELD
    : submitHold() || (submitting ? 'A job is being submitted' : '')
    || (finishPresses.has(button.dataset.run) ? 'Checking Finish run.' : '')
    || (state?.pending || !state ? 'Checking Finish run.' : '')
    || state.error || (!state.preview?.available ? state.preview?.reason || 'Finish run is unavailable' : '');
}

function syncFinishRunButton(button) {
  const state = finishRuns.get(button.dataset.run);
  if (button.dataset.finishSent && !els.finishNote.contains(button) && state?.details && !state.pending
    && !state.preview?.reason?.startsWith('the rest is queued in job ')) {
    // A sheet control survives its job's finish line. Once that job ends,
    // allow the server's next answer (including another stop) to decide it.
    delete button.dataset.finishSent;
  }
  const why = finishRunHold(button, state);
  button.setAttribute('aria-disabled', String(!!why));
  button.title = why || finishRunWords(button.dataset.run, state.preview);
  button.setAttribute('aria-description', button.title);
  if (!button.dataset.finishSent) button.textContent = 'Finish run';
}

function syncFinishRunButtons() {
  finishTools().forEach(syncFinishRunButton);
  syncMoreSeedsTools();
  // Counts follow the buttons, on the sheet's existing last row, so a
  // changing answer never moves a control under the pointer.
  for (const line of els.sheetControls.querySelectorAll('.sheet-run-status[data-run]')) {
    const state = finishRuns.get(line.dataset.run);
    const extra = finishRunCounts(state) ?? (state?.pending ? 'checking Finish run' : '');
    line.dataset.base = sheetRunStatus(line.dataset.run);
    line.textContent = `${line.dataset.base}${extra ? ` · ${extra}` : ''}`;
    line.title = line.textContent;
  }
  syncLastRunFinish();
  syncReviewRuns();
}

// What Finish run would do, in the sheet line's words: the missing cells and
// passes, those deleted to redraw, or the server's reason. Null while the
// answer is out (or not yet asked for).
function finishRunCounts(state) {
  const preview = state?.preview;
  if (preview?.available) {
    const redrawn = (preview.redrawn || 0) + (preview.redrawn_passes || 0);
    return [preview.cells ? plural(preview.cells, 'missing cell') : '', preview.passes ? missingPasses(preview.passes) : '']
      .filter(Boolean).join(' and ') + (redrawn ? `; ${redrawn} deleted to redraw` : '');
  }
  if (!state || state.pending) return null;
  return preview?.reason || state.error || '';
}

// The banner's own line for the same counts, between its text and its
// buttons. It is there, one line high, from the banner's first display
// whenever Finish run is (Checking while the answer is out), so the answer
// landing never moves a button. Written only when it changes: the banner is
// a polite live region, and the status poll syncs every few seconds.
function syncLastRunFinish() {
  const line = els.lastRunFinish;
  const run = els.lastRun.dataset.run;
  line.hidden = !run || els.lastRunResume.hidden;
  if (line.hidden) return;
  const state = finishRuns.get(run);
  const counts = finishRunCounts(state);
  // A read that settled with neither answer nor error (its context moved on)
  // says what the button's hold says, never "nothing missing".
  const text = counts === null ? 'Checking Finish run…'
    : counts ? `Finish run: ${counts}`
    : state.preview?.available ? 'Finish run: nothing missing' : 'Finish run is unavailable';
  if (line.textContent !== text) line.textContent = text;
  if (line.title !== text) line.title = text;
}

function configureFinishRun(button, run, { slot = els.galleryError } = {}) {
  button.type = 'button';
  button.classList.add('finish-run-tool');
  button.dataset.run = run;
  delete button.dataset.finishSent;
  button.onclick = () => { void pressFinishRun(button, { slot }); };
  syncFinishRunButton(button);
  void readFinishRun(run);
  return button;
}

function finishRunButton(run, { className = 'ghost small', slot = els.galleryError } = {}) {
  const button = document.createElement('button');
  button.className = className;
  return configureFinishRun(button, run, { slot });
}

async function readFinishRun(run, { force = false } = {}) {
  const context = finishContext();
  const previous = finishRuns.get(run);
  if (previous?.context === context && previous.pending) return previous.pending;
  if (!force && previous?.context === context) return previous.pending ?? previous;
  const state = { context, pending: null, details: null, preview: null, error: '' };
  finishRuns.set(run, state);
  state.pending = (async () => {
    try {
      const details = await api(`/api/runs/${encodeURIComponent(run)}`);
      const action = details.actions.finish;
      const preview = action.available
        ? await api(`/api/runs/${encodeURIComponent(run)}/finish/preview`, { method: 'POST' })
        : { available: false, reason: action.reason, cells: action.count, images: 0 };
      if (finishRuns.get(run) !== state || finishContext() !== context) return null;
      state.details = details;
      state.preview = preview;
      return state;
    } catch (err) {
      if (finishRuns.get(run) !== state || finishContext() !== context) return null;
      state.error = err.message;
      return state;
    } finally {
      state.pending = null;
      if (finishRuns.get(run) === state && finishContext() === context) syncFinishRunButtons();
    }
  })();
  syncFinishRunButtons();
  return state.pending;
}

// The Finish run reads still in flight; each settles without rejecting.
function finishRunReads() {
  return Promise.all([...finishRuns.values()].map((state) => state.pending).filter(Boolean));
}

function refreshFinishRuns(force = false) {
  const runs = new Set(finishTools().filter((button) => !button.closest('[hidden]')).map((button) => button.dataset.run));
  for (const run of runs) void readFinishRun(run, { force });
  syncFinishRunButtons();
}

function invalidateFinishRuns() {
  finishRuns.clear();
  refreshFinishRuns(true);
}

function receiveFinishStatus(status) {
  const stamp = JSON.stringify([status.started_at, status.model_revision, status.quantization,
    status.active_jobs, status.newest_image_id]);
  if (stamp !== finishServerStamp) {
    finishServerStamp = stamp;
    invalidateFinishRuns();
  } else syncFinishRunButtons();
}

async function pressFinishRun(button, { slot = els.galleryError } = {}) {
  const run = button.dataset.run;
  if (!run || button.dataset.finishSent || finishPresses.has(run)) return;
  const local = button.closest('#review-runs') && !reviewRunsCurrent() ? 'Context changed. Refresh recent runs.' : binMode ? BIN_HELD : submitHold() || (submitting ? 'A job is being submitted' : '');
  if (local) { showError(local, false, { slot }); return; }
  const identity = finishIdentity();
  let context = finishContext();
  const banner = !els.lastRun.hidden && els.lastRun.contains(button);
  finishPresses.add(run);
  button.setAttribute('aria-busy', 'true');
  syncFinishRunButtons();
  try {
    let state = await readFinishRun(run, { force: true });
    // A finishing job's next status poll can invalidate its newly drawn
    // control while this check is out. Read the current answer once more;
    // a changed server or checkpoint still needs a new deliberate press.
    if (!state && finishIdentity() === identity && button.isConnected && button.dataset.run === run) {
      context = finishContext();
      state = await readFinishRun(run, { force: true });
    }
    if (!button.isConnected || button.dataset.run !== run) return;
    if (!state || finishContext() !== context) {
      showError('The run or checkpoint changed while checking. Press Finish run again.', false, { slot });
      return;
    }
    if (state.error || !state.preview?.available) {
      showError(state.error || state.preview?.reason || 'Finish run is unavailable', false, { slot });
      return;
    }
    const preview = state.preview;
    const why = button.closest('#review-runs') && !reviewRunsCurrent() ? 'Context changed. Refresh recent runs.' : binMode ? BIN_HELD : submitHold() || (submitting ? 'A job is being submitted' : '');
    if (why) { showError(why, false, { slot }); return; }
    await startJob(`/api/runs/${encodeURIComponent(run)}/finish`, { expected: preview.pin }, {
      panel: false, slot,
      onAccepted: () => {
        finishPresses.delete(run);
        button.dataset.finishSent = 'true';
        button.textContent = 'Finish sent';
        button.removeAttribute('aria-busy');
        invalidateFinishRuns();
      },
      onRefused: () => {
        // setBusy hides the banner before sending; a refusal keeps its
        // recovery control and the server's reason available for another press.
        if (banner && els.lastRun.dataset.run === run) els.lastRun.hidden = false;
        invalidateFinishRuns();
      },
    });
  } finally {
    finishPresses.delete(run);
    button.removeAttribute('aria-busy');
    syncFinishRunButtons();
  }
}

const ANNOUNCED_KEY = 'auradream.announced-job';
const LEGACY_ANNOUNCED_KEYS = ['krea.announced-job'];
const ANNOUNCE_WINDOW_MS = 24 * 3600 * 1000;
const when = (ms) => new Date(ms).toLocaleString([], {
  month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
});

function announcedJob() {
  let value = remembered(ANNOUNCED_KEY);
  if (value) return value;
  for (const key of LEGACY_ANNOUNCED_KEYS) {
    value = remembered(key);
    if (!value) continue;
    remember(ANNOUNCED_KEY, value);
    forget(key);
    return value;
  }
  return null;
}

// The newest finished job, while the server still holds it. A 480-cell grid
// that stopped at cell 300 used to leave an idle Generate button and a gallery
// with 299 more images in it, and nothing anywhere saying when or why. Once per
// job per browser, and only within a day of its end.
async function announceLastRun() {
  let jobs;
  try { jobs = await api('/api/jobs?include_finished=true'); } catch { return; }
  const last = jobs
    .filter((j) => j.finished_at && ['done', 'error', 'cancelled'].includes(j.status))
    .sort((a, b) => b.finished_at - a.finished_at)[0];
  if (!last) return;
  if (Date.now() - last.finished_at * 1000 > ANNOUNCE_WINDOW_MS) return;
  if (announcedJob() === last.job_id) return;
  // A job that ended at the load is the status's to say while the load still
  // fails - the viewer's card, with the steps - and the banner said it again.
  if (last.status === 'error' && !last.started_at) {
    let status = null;
    try { status = await api('/api/status'); } catch { /* announced below */ }
    if (status?.state === 'error' && status.detail === last.error) return;
    if (last.run_id) {
      try { last.model_id = (await api(`/api/runs/${last.run_id}`)).model_id; }
      catch { /* A missing retained definition cannot offer Finish either. */ }
    }
    if (status?.state === 'ready' && last.model_id && last.model_id !== status.model_id) return;
  }
  // A job of this page's own started while the listings were out: it hides
  // the banner (setBusy), which must not come up over it afterwards.
  if (busy) return;

  const images = `${last.image_count} image${last.image_count === 1 ? '' : 's'}` +
    (typeof last.distinct_count === 'number' && last.image_count > 1 && last.distinct_count < last.image_count
      ? `, only ${last.distinct_count} distinct` : '');
  // Where a stopped job got to, as that: "(6/12 cells)" read as six done for
  // a job that stopped at the sixth with three images. A budget stop's count
  // is its finished cells, and a failure stop's error says where already.
  // In the job's own units (unitWord): a grid's cells, a plain job's images
  // or batches - "cell" is a grid's word.
  const stopped = last.status !== 'done' && last.stopped_by !== 'budget';
  const unit = unitWord(last);
  const units = unit === 'batch' ? 'batches' : `${unit}s`;
  const cells = stopped && !last.run ? ', never started'
    : last.stopped_by === 'failures' || last.total_runs <= 1 ? ''
    : stopped ? `, stopped at ${unit} ${last.run} of ${last.total_runs}`
    : ` (${last.run}/${last.total_runs} ${units})`;
  const outcome = last.stopped_by === 'budget' ? 'stopped at its time budget'
    : last.status === 'cancelled' ? 'was cancelled'
    : last.status === 'error' ? 'failed'
    : last.error ? 'finished with failures'
    : 'finished';
  // What is left of it: the count is what the job made, and the images
  // deleted since used to be counted and offered as though still there -
  // Show run opened a sheet of one for "6 images". All of them gone, there
  // is no run to show.
  const deleted = Math.min(last.deleted_count ?? 0, last.image_count);
  const left = !deleted ? '' : deleted === last.image_count ? ', all since deleted' : `, ${deleted} since deleted`;
  els.lastRunText.textContent =
    `Last run ${outcome} at ${when(last.finished_at * 1000)}: ${images}${cells}${left}.` +
    (last.error ? ` ${last.error}` : '') +
    (last.skipped ? ` ${last.skipped} ${last.skipped === 1 ? unit : units} skipped.` : '');
  els.lastRun.classList.toggle('bad', last.status === 'error');
  els.lastRun.dataset.job = last.job_id;
  els.lastRun.dataset.run = last.run_id || '';
  els.lastRun.dataset.loadFailedModel = last.status === 'error' && !last.started_at
    ? last.model_id || '' : '';
  els.lastRunShow.hidden = !last.image_count || deleted === last.image_count;
  // A run that finished: more seeds of every cell of it, beside Show run.
  // The checkpoint and its batches are the server's to judge (`foreign`).
  els.lastRunMore.hidden = !(!last.detailer && last.status === 'done' && last.run_id && last.image_count > deleted);
  syncMoreSeedsTool(els.lastRunMore, {
    title: `More seeds of every cell of run ${last.run_id}, starred or not, the seeds following on - each at its own settings and Batch`,
  });
  // Availability is the server's, including Repeat, comparisons and jobs
  // with no surviving images. The composer is never a run definition.
  els.lastRunResume.hidden = !!last.detailer || !last.run_id || (last.status === 'error' && !last.started_at);
  if (!els.lastRunResume.hidden) configureFinishRun(els.lastRunResume, last.run_id, { slot: els.error });
  syncLastRunFinish();
  els.lastRun.hidden = false;
}

function dismissLastRun() {
  remember(ANNOUNCED_KEY, els.lastRun.dataset.job || '');
  for (const key of LEGACY_ANNOUNCED_KEYS) forget(key);
  els.lastRun.hidden = true;
}

function resumeLastRun() {
  void pressFinishRun(els.lastRunResume, { slot: els.error });
}

// The banner's More seeds…: the dialog on the run. The banner stays until
// the job it queues hides it (setBusy), as a Cancel there leaves it.
function moreSeedsLastRun() {
  const run = els.lastRun.dataset.run;
  if (run) pressMoreSeedsTool(els.lastRunMore, moreSeedsRunTarget(run));
}

// One line per run in the gallery, newest first. Picking one is the card's ⊞
// button without having to find a card: it searches for the run and lays it
// out as a sheet.
//
// What a sheet is for is a grid or a batch, and every plain Generate is a run
// of its own: an afternoon's twenty of them pushed last night's grid off a
// list of twenty, under twenty lines that differed in the minute alone. So
// the server is asked for 200, the runs of more than one image (or one
// resumed) come first, and after them the newest single images, eight at
// most, each by its second and its seed - what tells two of them apart.
const SINGLE_RUNS = 8;
const whenExactly = (ms) => new Date(ms).toLocaleString([], {
  month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit',
});

// What a run varied, ahead of its prompt in the picker (/api/runs' `axes`):
// "steps×CFG 3×2", "steps ×8 · 5 seeds", "strength 0.05-0.15 of #37",
// "comparison · 3 versions", "4 seeds". Every line of a session read
// "6 img · A weathered…", and a steps × CFG grid, a batch and a refine sweep
// told apart by count and time.
const RUN_AXIS_NAMES = {
  steps: 'steps', cfg: 'CFG', mu: 'Mu', true_cfg: 'True CFG', lora_scale: 'LoRA', reference: 'refs', crop_anchor: 'crop anchors',
};
const runSizesWords = (run) => run.sizes?.length > 1
  ? `${run.sizes.length} sizes (${run.sizes.map(([w, h]) => `${w}\u00d7${h}`).join(', ')})` : '';
function runAxes(run) {
  const axes = run.axes ?? {};
  const sizes = runSizesWords(run);
  if (axes.variant) return [`comparison \u00b7 ${axes.variant} versions`, sizes].filter(Boolean).join(' \u00b7 ');
  if (run.refine != null) {
    const [low, high] = run.strengths ?? [];
    const at = low == null ? '' : low === high ? `strength ${low} ` : `strength ${low}-${high} `;
    return [`${at}of #${run.refine}`, sizes, axes.crop_anchor > 1 ? `${axes.crop_anchor} crop anchors` : ''].filter(Boolean).join(' \u00b7 ');
  }
  const varied = Object.keys(RUN_AXIS_NAMES).filter((key) => axes[key] > 1);
  const seeds = axes.seed > 1 ? `${axes.seed} seeds` : '';
  if (!varied.length) return [sizes, seeds].filter(Boolean).join(' \u00b7 ');
  const names = varied.map((key) => RUN_AXIS_NAMES[key]);
  const counts = varied.map((key) => axes[key]);
  const grid = varied.length === 1 ? `${names[0]} ×${counts[0]}` : `${names.join('×')} ${counts.join('×')}`;
  return [grid, sizes, seeds].filter(Boolean).join(' \u00b7 ');
}

let runsEpoch = 0;
// The runs the picker lists, by id, as /api/runs answered them: what a
// phone's run rows and its run chip draw (phone-runs.js) beside the
// picker's own options, which stay the one list of what can be picked.
let runsListed = new Map();
let runsShownScope = null;
let runsHaveList = false;
let runsLoading = false;
let runsFailed = false;

function runsScope() {
  return { model: loadedModel, revision: modelRevision, allModels: els.allModels.checked, server: serverStartedAt };
}

// A known identity is directional: it must still match. An unknown initial
// identity can learn the first matching observation, then stops being a wildcard.
function currentRunsScope(scope) {
  if (!scope || scope.model !== loadedModel || scope.revision !== modelRevision
      || scope.allModels !== els.allModels.checked
      || (scope.server !== null && scope.server !== serverStartedAt)) return false;
  if (scope.server === null && serverStartedAt !== null) scope.server = serverStartedAt;
  return true;
}

const optionInRunList = (option) => !!option
  && (option.parentElement === els.runList || option.parentElement?.parentElement === els.runList);
const runsRetryOption = () => [...els.runList.options].find((option) => option.dataset.runsRetry === 'true');
const realRunOption = (option) => optionInRunList(option)
  && !option.disabled && !!option.value && option.dataset.runsRetry !== 'true';
const readyRunList = () => runsHaveList && currentRunsScope(runsShownScope);
const readyRunsRetry = () => runsFailed && !runsLoading && currentRunsScope(runsShownScope) && !!runsRetryOption();

function runListHead(label) {
  els.runList.innerHTML = '';
  const head = new Option(label, '');
  head.disabled = head.hidden = true;
  els.runList.append(head);
}

function removeRunsRetry() {
  for (const option of [...els.runList.options]) if (option.dataset.runsRetry === 'true') option.remove();
}

function addRunsRetry() {
  if (runsRetryOption()) return;
  // The marker and selected option own this action. A real imported run may
  // have this same value, so a value string alone must never mean Retry.
  const option = new Option('Retry loading runs', '__runs_retry__');
  option.dataset.runsRetry = 'true';
  els.runList.append(option);
}

async function loadRuns() {
  const epoch = ++runsEpoch;
  const scope = runsScope();
  const keep = readyRunList();
  runsLoading = true;
  runsFailed = false;
  runRetryPending = false;
  removeRunsRetry();
  if (!keep) {
    runsHaveList = false;
    runsShownScope = scope;
    runPending = null;
    runKeyed = false;
    runsListed = new Map();
    runListHead('Loading runs…');
  }
  syncRunList();
  const current = () => epoch === runsEpoch && currentRunsScope(scope);
  let runs;
  // Under the gallery's scope: a run picked here opens as a sheet, and a run
  // the grid would not show is an empty one.
  const params = new URLSearchParams({ limit: 200 });
  if (scope.allModels) params.set('all_models', 'true');
  try { runs = await api(`/api/runs?${params}`); } catch {
    if (!current()) return;
    runsLoading = false;
    runsFailed = true;
    if (!keep) runListHead('Runs unavailable');
    addRunsRetry();
    syncRunList();
    return;
  }
  if (!current()) return;
  runsLoading = false;
  runsFailed = false;
  runsShownScope = scope;
  runsHaveList = !!runs.length;
  runsListed = new Map(runs.map((run) => [run.run_id, run]));
  // An independently completed refresh retires a browsed Retry choice.
  runRetryPending = false;
  const several = (run) => run.images !== 1 || run.jobs > 1;
  const singles = runs.filter((run) => !several(run));
  els.runList.innerHTML = '';
  // What the picker shows while the gallery shows no run; not a run to pick.
  const head = new Option(runs.length ? 'Runs…' : 'No runs yet', '');
  head.disabled = head.hidden = true;
  els.runList.append(head);
  const group = (label, list, line) => {
    if (!list.length) return;
    const box = document.createElement('optgroup');
    box.label = label;
    for (const run of list) box.append(new Option(line(run), run.run_id));
    els.runList.append(box);
  };
  const stars = (run) => (run.favorites ? ` · ${run.favorites}★` : '');
  // Its words on one line, an XML prompt's without the markup every run of
  // it opens with (promptGist, generation.js): three NewBie runs that
  // differed in an attribute read "<character_1>\n<n>hatsune_miku</n>\n<gen…".
  const words = (run) => clip(promptGist(run.prompt ?? ''));
  group('Grids and batches', runs.filter(several), (run) => {
    // A run that made fewer pictures than images says so in the list.
    const distinct = typeof run.distinct === 'number' && run.distinct < run.images
      ? ` (${run.distinct} distinct)` : '';
    const prompts = run.prompts > 1 && !run.axes?.variant ? ` · ${run.prompts} prompts` : '';
    const axes = runAxes(run);
    return `${when(Date.parse(run.started_at))} · ${run.images} img${distinct}${prompts}${stars(run)}`
      + `${axes ? ` · ${axes}` : ''} · ${words(run)}`;
  });
  group(singles.length > SINGLE_RUNS ? `Single images (the newest ${SINGLE_RUNS} of ${singles.length})` : 'Single images',
    singles.slice(0, SINGLE_RUNS),
    (run) => `${whenExactly(Date.parse(run.started_at))} · seed ${run.seed}${stars(run)} · ${words(run)}`);
  els.runList.disabled = !runs.length;
  syncRunList();
  refreshFinishRuns(true);
}

// The run the search box shows, if it shows one.
const shownRun = () => /^run:(\S+)$/.exec(els.search.value.trim())?.[1] ?? null;

// The picker names the run the gallery is showing - the search box's
// `run:<id>`, however it got there: a pick here, a card's ⊞, Show run, the
// sheet's return, typing - and "Runs…" for anything else. It used to go back
// to "Runs…" the moment a run was picked, leaving a hex id in the box as the
// only label of what was on screen.
function syncRunList() {
  const current = currentRunsScope(runsShownScope);
  if (binMode || !current) {
    runPending = null;
    runRetryPending = false;
    runKeyed = false;
  }
  const options = els.runList.options;
  const shownNow = shownRun();
  let retry = null;
  let retryIndex = -1;
  let hasPending = false;
  let hasShownNow = false;
  for (let i = 0; i < options.length; i++) {
    const option = options[i];
    if (!retry && option.dataset.runsRetry === 'true') { retry = option; retryIndex = i; }
    if (!option.disabled && option.value && option.dataset.runsRetry !== 'true') {
      if (runPending !== null && option.value === runPending) hasPending = true;
      if (shownNow && option.value === shownNow) hasShownNow = true;
    }
  }
  const hasReadyRetry = runsFailed && !runsLoading && current && !!retry;
  if (!hasReadyRetry) runRetryPending = false;
  if (runPending !== null && !hasPending) {
    runPending = null;
  }
  if (runRetryPending && retry) {
    // Selecting by index preserves the action even if a real run's value
    // happens to collide with its value or the hidden head is empty.
    els.runList.selectedIndex = retryIndex;
  } else {
    const shown = runPending ?? shownNow;
    els.runList.value = current && shown && (runPending !== null ? hasPending : hasShownNow) ? shown : '';
  }
  els.runList.disabled = !current || (!runsHaveList && !hasReadyRetry);
  const selected = els.runList.selectedOptions[0];
  els.runList.title = binMode ? BIN_HELD
    : !current || (runsLoading && !runsHaveList) ? 'Loading runs…'
    : runsFailed ? `${runsHaveList ? 'Could not refresh recent runs.' : 'Recent runs unavailable.'} Choose Retry loading runs.`
    : realRunOption(selected) ? selected.text : 'Recent runs';
  // A phone's Runs row, its sheet and its run chip read the same state.
  syncPhoneRuns();
  syncReviewRuns();
}

// Closed-picker navigation is only a candidate. Enter or blur commits it;
// Escape cancels it. Retry has its own candidate, never a synthetic run id.
let runKeyed = false;
let runPending = null;
let runRetryPending = false;
const RUN_BROWSE_KEYS = new Set(['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Home', 'End', 'PageUp', 'PageDown']);
function runListKey(e) {
  if (keyboardEventHeld(e) || keyboardCommandModifier(e) || e.shiftKey) return;
  if (e.key === 'Enter') {
    const selected = els.runList.selectedOptions[0];
    const retry = selected?.dataset.runsRetry === 'true' && readyRunsRetry();
    if (runPending !== null || runRetryPending || retry) {
      e.preventDefault();
      if (!e.repeat) {
        if (retry) { runRetryPending = true; runPending = null; }
        commitRunList();
      }
    }
    return;
  }
  if (e.key === 'Escape') {
    if (runPending !== null || runRetryPending) {
      e.preventDefault();
      if (!e.repeat) { runPending = null; runRetryPending = false; syncRunList(); }
    }
    return;
  }
  if (RUN_BROWSE_KEYS.has(e.key) || (e.key.length === 1 && e.key !== ' ')) {
    runKeyed = true;
    setTimeout(() => { runKeyed = false; });
  }
}

function runListChange() {
  const option = els.runList.selectedOptions[0];
  if (binMode || !currentRunsScope(runsShownScope) || !optionInRunList(option)) {
    runPending = null;
    runRetryPending = false;
    syncRunList();
    return;
  }
  if (option.dataset.runsRetry === 'true') {
    if (!readyRunsRetry()) { syncRunList(); return; }
    runPending = null;
    runRetryPending = true;
    if (runKeyed) syncRunList(); else commitRunList();
    return;
  }
  runRetryPending = false;
  if (!readyRunList() || !realRunOption(option)) { runPending = null; syncRunList(); return; }
  if (runKeyed) {
    runPending = option.value;
    syncRunList();
    return;
  }
  runPending = null;
  void showRun(option.value);
}

function commitRunList() {
  const run = runPending;
  const retry = runRetryPending;
  const option = els.runList.selectedOptions[0];
  runPending = null;
  runRetryPending = false;
  if (binMode || !currentRunsScope(runsShownScope)) { syncRunList(); return; }
  if (retry) {
    if (readyRunsRetry() && option === runsRetryOption()) void loadRuns();
    else syncRunList();
  } else if (run && readyRunList() && realRunOption(option) && option.value === run && run !== shownRun()) {
    void showRun(run);
  } else syncRunList();
}

// `fresh` is a comparison this page has just made: nothing in it is
// starred yet, so under the Starred tick its sheet opened empty. The tick
// comes off rather than being bypassed - the gallery's filters are the
// sheet's, and Re-render sends the tick with the search, so a sheet of
// unstarred images under a ticked box would re-render none of them - and the
// sheet says so.
function showRun(runId, options = {}) {
  if (!runId) return;
  return showSheetScope(`run:${runId}`, options);
}

function showJob(jobId, { fresh = false, asker } = {}) {
  if (!jobId) return;
  return showSheetScope(`job:${jobId}`, { fresh, asker });
}

// Every sheet the page opens comes through here: a comparison, a refine sweep,
// the Runs picker, a card's ⊞, Show run. It keeps the search it replaces for
// Sheet off to put back (sheetReturn) - back to back, one comparison's sheet
// after another's, still the search from before the first - and `notice` is a
// line for the note while this query is the one shown.
//
// Then, once setSheet has resolved (after renderSheet) and only if this is
// still the sheet shown, the page goes to it: a finished comparison's sheet
// opened at y = 1650 on a 1305 px screen, under the prompt check and the
// viewer, with nothing in view changed but a line in the panel. To the gallery
// head rather than the sheet, so the search, Starred and Sheet - the sheet's
// own filters - stay in view above it. Not for the Sheet button (`scroll:
// false`), pressed at the gallery head already - unless the gallery stood
// beside the viewer, where the sheet opens under it (setSheet). The scroll
// hides nothing - the check and the viewer, where a running job lands, are a
// scroll up - and takes focus along only where the control that asked
// (`asker`: the one focused now, unless the caller knows better - a job's
// sheet, the one its submission was pressed on) is left out of sight, or
// focus has fallen out of the page (sheet-render.js's focusSheet).
function showSheetScope(search, { fresh = false, reviewModel = null, notice = null, scroll = true, asker = document.activeElement } = {}) {
  // A sheet is the gallery's: opened from the recycle bin, the bin closes.
  leaveBin();
  if (!sheetMode || !sheetReturn || els.search.value.trim() !== sheetReturn.wrote) {
    sheetReturn = { ...sheetReturn, search: els.search.value };
  }
  sheetReturn.wrote = search;
  if (reviewModel) {
    // Review counts every live output of this run. Show the actual query
    // in the gallery controls, and restore the user's filters on Sheet off.
    const changed = [];
    if (els.favOnly.checked) {
      sheetReturn.restoreStarred = true;
      els.favOnly.checked = false;
      changed.push('Starred off');
    }
    if (!els.allModels.checked && loadedModel !== reviewModel) {
      sheetReturn.restoreCurrentModel = true;
      els.allModels.checked = true;
      void loadRuns();
      changed.push('All models on');
    }
    if (changed.length) notice = `Showing all saved outputs (${changed.join(', ')}). Close the sheet to restore your gallery filters.`;
  } else if (fresh && els.favOnly.checked) {
    els.favOnly.checked = false;
    notice = 'Starred unticked: nothing in a new comparison is starred yet';
  }
  els.search.value = search;
  const opened = setSheet(true, { land: scroll, asker });
  // setSheet has begun the query the notice belongs to; another one drops it.
  const epoch = galleryEpoch;
  if (notice) sheetNotice = { epoch, text: notice };
  return opened;
}

// Where a sheet is landed on, once drawn (setSheet, only if it is still the
// sheet shown): the gallery head under the topbar, room reserved under the
// sheet for it to get there - and, once the scroll is over and if the sheet
// is still the one shown, the focus (focusSheet).
function landOnSheet(asker = null) {
  const head = document.querySelector('.gallery-head');
  reserveSheetRoom(head);
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const epoch = galleryEpoch;
  const landed = () => {
    if (!sheetMode || epoch !== galleryEpoch) return true;
    const target = head.getBoundingClientRect().top + scrollY - parseFloat(getComputedStyle(head).scrollMarginTop);
    const end = Math.max(0, document.documentElement.scrollHeight - innerHeight);
    return Math.abs(scrollY - Math.min(end, Math.max(0, target))) <= 1;
  };
  head.scrollIntoView({ block: 'start', behavior: reduce ? 'auto' : 'smooth' });
  void scrollSettled(landed).then(() => { if (sheetMode && epoch === galleryEpoch) focusSheet(asker); });
}

// Room under a sheet for its head to come up to the topbar: a short sheet
// under a tall viewer - a refine sweep's three passes at QHD - ended the page
// before the head could get there, and the scroll stopped 43 px down with the
// sheet's cells at the window's foot. A margin, outside the sheet's box,
// which fitSheet measures; setSheet takes it off again.
function reserveSheetRoom(head) {
  els.sheet.style.marginBottom = '';
  const landing = head.getBoundingClientRect().top + scrollY - parseFloat(getComputedStyle(head).scrollMarginTop);
  // From where the page's content ends, not the document's scroll height,
  // which is never less than the window: a page shorter than the window got
  // a margin short by the difference, and the scroll stopped 85 px short,
  // the viewer's tools row cut in half under the topbar above the head.
  const end = document.querySelector('main').getBoundingClientRect().bottom + scrollY;
  const short = landing + innerHeight - end;
  if (short > 0) els.sheet.style.marginBottom = `${Math.ceil(short)}px`;
}

// Explicit recovery discovery. One bounded list read; detailed replay plans
// are fetched only for rows the user checks, never for all recent runs.
let reviewRunsEpoch = 0;
let reviewRunsScope = null;
let reviewRunsLimit = 20;
let reviewRunsLoading = false;
let reviewRunsMore = false;
let reviewRunsFromBundle = false;
const reviewRunsKey = () => JSON.stringify([finishIdentity(), runsScope()]);
const reviewRunsCurrent = () => reviewRunsScope === reviewRunsKey() && (!binMode || reviewRunsFromBundle);

function filterReviewRuns() {
  const query = $('review-runs-find').value.trim().toLocaleLowerCase();
  const rows = [...$('review-runs-list').children];
  for (const row of rows) row.hidden = !!query && !row.dataset.find.includes(query);
  const shown = rows.filter(row => !row.hidden).length;
  $('review-runs-matches').textContent = query
    ? `${shown} of ${plural(rows.length, 'loaded run')} match. This searches loaded runs only.` : '';
}

let reviewRunsCheckingAll = false;

function reviewRunHasMissing(state) {
  return !!state?.preview?.available && ((state.preview.images ?? 0) + (state.preview.passes ?? 0)) > 0;
}

function syncReviewRuns() {
  const dialog = $('review-runs');
  if (!dialog?.open) return;
  const current = reviewRunsCurrent();
  if (!current && reviewRunsScope !== null) { reviewRunsEpoch++; reviewRunsScope = null; }
  const older = $('review-runs-older');
  older.hidden = !reviewRunsMore;
  older.setAttribute('aria-disabled', String(!current || reviewRunsLoading));
  older.title = !current ? 'Context changed. Refresh recent runs.' : reviewRunsLoading ? 'Loading recent runs' : 'Read up to 200 recent run summaries; no replay checks are started';
  const checkAll = $('review-runs-check-all');
  if (checkAll) {
    const rows = [...$('review-runs-list').children].filter((r) => !r.hidden);
    const checkAllWhy = !current ? 'Context changed. Refresh recent runs.'
      : reviewRunsLoading ? 'Loading recent runs'
        : reviewRunsCheckingAll ? 'Checking remaining work…'
          : !rows.length ? 'No loaded runs to check' : '';
    checkAll.setAttribute('aria-disabled', String(!!checkAllWhy));
    checkAll.title = checkAllWhy || 'Check remaining work for all visible runs and lift unfinished runs to the top';
  }
  if (!current) $('review-runs-scope').textContent = 'The checkpoint or gallery scope changed. Refresh recent runs before continuing.';
  for (const row of $('review-runs-list').children) {
    const state = finishRuns.get(row.dataset.run);
    const checked = row.dataset.checked === 'true';
    const check = row.querySelector('.review-check');
    const why = !current ? 'Context changed. Refresh recent runs.' : state?.pending ? 'Checking remaining work' : '';
    check.setAttribute('aria-disabled', String(!!why));
    check.title = why || 'Read the saved run and its current missing work';
    const view = row.querySelector('.review-view');
    view.setAttribute('aria-disabled', String(!current));
    view.title = current ? 'Inspect saved outputs without changing your draft' : 'Context changed. Refresh recent runs.';
    const finish = row.querySelector('.finish-run-tool');
    const hasMissing = checked && reviewRunHasMissing(state);
    const isComplete = checked && !!state?.preview && !hasMissing && !state?.pending;
    row.classList.toggle('has-missing', hasMissing);
    row.classList.toggle('complete', isComplete);
    if (finish) {
      syncFinishRunButton(finish);
      const actionable = hasMissing && finish.getAttribute('aria-disabled') !== 'true';
      finish.classList.toggle('primary', actionable);
      finish.classList.toggle('ghost', !actionable);
    }
    const text = row.querySelector('.review-state');
    if (!current) text.textContent = 'Not checked for the current scope.';
    else if (checked) {
      const details = state?.details;
      const saved = details ? `${plural(details.images, 'saved image')}${details.binned ? `; ${details.binned} in the recycle bin` : ''}. ` : '';
      const missingImages = (state?.preview?.images ?? 0) + (state?.preview?.passes ?? 0);
      const outputs = state?.preview?.available && missingImages ? `${plural(missingImages, 'image')} to generate; ` : '';
      text.textContent = saved + outputs + (finishRunCounts(state) ?? 'Checking remaining work...');
    }
  }
}

async function checkAllReviewRuns() {
  const dialog = $('review-runs');
  const checkAll = $('review-runs-check-all');
  if (!dialog?.open || reviewRunsCheckingAll) return;
  if (checkAll?.getAttribute('aria-disabled') === 'true') {
    showError(checkAll.title, true, { slot: $('review-runs-error'), mirror: false });
    return;
  }
  const epoch = reviewRunsEpoch;
  const current = () => dialog.open && epoch === reviewRunsEpoch && reviewRunsCurrent();
  const list = $('review-runs-list');
  const rows = [...list.children].filter((r) => !r.hidden);
  reviewRunsCheckingAll = true;
  syncReviewRuns();
  try {
    for (const row of rows) {
      if (!current() || !row.isConnected) return;
      row.dataset.checked = 'true';
      const state = await readFinishRun(row.dataset.run, { force: true });
      if (!current() || !row.isConnected) return;
      const actions = row.querySelector('.review-actions');
      const feedback = row.querySelector('.review-feedback');
      if (state && actions && !actions.querySelector('.finish-run-tool')) {
        const cls = reviewRunHasMissing(state) ? 'primary' : 'ghost';
        actions.append(finishRunButton(row.dataset.run, { className: cls, slot: feedback }));
      }
      syncReviewRuns();
    }
    if (!current()) return;
    // Lift checked runs with remaining work above completed runs.
    const allRows = [...list.children];
    allRows.sort((a, b) => {
      const rank = (r) => (r.classList.contains('has-missing') ? 0 : r.classList.contains('complete') ? 2 : 1);
      return rank(a) - rank(b);
    });
    list.append(...allRows);
    const unfinished = allRows.filter((r) => r.classList.contains('has-missing')).length;
    const complete = allRows.filter((r) => r.classList.contains('complete')).length;
    $('review-runs-scope').textContent = unfinished
      ? `${plural(unfinished, 'unfinished run')} shown first · ${plural(complete, 'complete run')} checked.`
      : `All ${plural(complete, 'checked run')} are complete — nothing is missing.`;
  } finally {
    reviewRunsCheckingAll = false;
    syncReviewRuns();
  }
}

async function loadReviewRuns({ older = false } = {}) {
  if (older && (!reviewRunsCurrent() || reviewRunsLoading || !reviewRunsMore)) return;
  reviewRunsLimit = older ? 200 : reviewRunsCurrent() ? reviewRunsLimit : 20;
  reviewRunsLoading = true;
  reviewRunsMore = false;
  const dialog = $('review-runs');
  const epoch = ++reviewRunsEpoch;
  reviewRunsScope = reviewRunsKey();
  const current = () => dialog.open && epoch === reviewRunsEpoch && reviewRunsCurrent();
  $('review-runs-list').replaceChildren();
  showError('', false, {slot: $('review-runs-error'), mirror: false});
  if (binMode && !reviewRunsFromBundle) { reviewRunsLoading = false; $('review-runs-scope').textContent = 'Leave the recycle bin to review unfinished work.'; return; }
  syncReviewRuns();
  filterReviewRuns();
  $('review-runs-scope').textContent = `Loading up to ${reviewRunsLimit} recent runs...`;
  const params = new URLSearchParams({limit: reviewRunsLimit});
  const all = reviewRunsFromBundle || els.allModels.checked;
  if (all) params.set('all_models', 'true');
  try {
    const runs = await api(`/api/runs?${params}`);
    if (!current()) { syncReviewRuns(); return; }
    reviewRunsMore = runs.length === reviewRunsLimit && reviewRunsLimit < 200;
    $('review-runs-scope').textContent = runs.length
      ? `${plural(runs.length, 'recent run')}${all ? ' across all checkpoints' : ' on the current checkpoint'}. This list is limited to the latest ${reviewRunsLimit}; it is not all history. Gallery Search and Starred do not narrow it. Check remaining work before finishing.`
      : 'No recent runs in this checkpoint scope.';
    const list = $('review-runs-list');
    const fragment = runs.length ? document.createDocumentFragment() : null;
    for (const run of runs) {
      const row = document.createElement('section');
      row.className = 'review-run'; row.dataset.run = run.run_id;
      row.dataset.find = `${run.prompt || ''} ${run.run_id}`.toLocaleLowerCase();
      const title = document.createElement('h3');
      title.textContent = promptGist(run.prompt || '') || `Run ${run.run_id}`;
      const whenLine = document.createElement('p');
      whenLine.textContent = `${when(Date.parse(run.started_at))} · ${runAxes(run) || `seed ${run.seed}`} · run ${run.run_id}`;
      const stateLine = document.createElement('p'); stateLine.className = 'review-state';
      stateLine.textContent = `${plural(run.images, 'saved image')} listed. Remaining work not checked.`;
      const check = document.createElement('button'); check.type = 'button'; check.className = 'ghost review-check';
      check.textContent = 'Check remaining work';
      const actions = document.createElement('div'); actions.className = 'review-actions'; actions.append(check);
      const feedback = document.createElement('p'); feedback.className = 'review-feedback'; feedback.setAttribute('role', 'alert'); feedback.hidden = true;
      check.onclick = async () => {
        if (!current()) { syncReviewRuns(); return; }
        if (finishRuns.get(run.run_id)?.pending) return;
        row.dataset.checked = 'true';
        const state = await readFinishRun(run.run_id, {force: true});
        if (!current() || !row.isConnected || !state) return;
        if (!actions.querySelector('.finish-run-tool')) {
          const finish = finishRunButton(run.run_id, { className: reviewRunHasMissing(state) ? 'primary' : 'ghost', slot: feedback });
          actions.append(finish);
        }
        syncReviewRuns();
      };
      const view = document.createElement('button'); view.type = 'button'; view.className = 'ghost review-view'; view.textContent = 'View saved outputs';
      view.onclick = () => {
        if (!current()) { syncReviewRuns(); return; }
        dialog.close();
        if (reviewRunsFromBundle) els.bundlesDialog.close();
        const filters = $('gallery-filter-sheet');
        if (filters.open) closeGallerySheetFor(filters);
        void showRun(run.run_id, { reviewModel: run.model_id });
      };
      actions.append(view);
      row.append(title, whenLine, stateLine, actions, feedback);
      fragment.append(row);
    }
    if (fragment) list.append(fragment);
    filterReviewRuns();
    syncReviewRuns();
  } catch (err) {
    if (!current()) return;
    $('review-runs-scope').textContent = 'Recent runs could not be loaded. Refresh to try again.';
    showError(err.message, false, {slot: $('review-runs-error'), mirror: false});
  } finally {
    if (epoch === reviewRunsEpoch) { reviewRunsLoading = false; syncReviewRuns(); }
  }
}

function openReviewRuns(fromBundle = false) {
  const dialog = $('review-runs');
  if (dialog.open) return;
  reviewRunsFromBundle = fromBundle;
  reviewRunsLimit = 20;
  $('review-runs-find').value = '';
  dialog.showModal();
  void loadReviewRuns();
}

function initReviewRuns() {
  const dialog = $('review-runs');
  $('btn-review-runs').onclick = () => openReviewRuns();
  $('bundle-review-runs').onclick = () => openReviewRuns(true);
  $('review-runs-find').oninput = filterReviewRuns;
  $('review-runs-older').onclick = () => { void loadReviewRuns({older: true}); };
  $('review-runs-close').onclick = () => dialog.close();
  $('review-runs-refresh').onclick = () => { void loadReviewRuns(); };
  $('review-runs-check-all').onclick = () => { void checkAllReviewRuns(); };
  dialog.addEventListener('close', () => { reviewRunsEpoch++; reviewRunsCheckingAll = false; reviewRunsScope = null; $('review-runs-list').replaceChildren(); });
}
