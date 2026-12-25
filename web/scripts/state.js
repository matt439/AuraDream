// AuraDream's page script: shared state, the element table and
// the fetch/error helpers. index.html loads these files in order as classic
// scripts, so they share one global scope: a top-level `let`, `const` or
// function in any of them is visible to all the others and to a smoke step's
// `eval` (tools/browser.mjs). Only app.js, the last, runs anything at load;
// the rest only declare. index.html is the load-order list: state first,
// each feature's declarations together, and app last. Keep shared bindings
// at top level so the page and browser smokes can reach them by name.
'use strict';

const $ = (id) => document.getElementById(id);
// Whether an element is drawn - not display: none or inside one, and not
// visibility: hidden, as the gallery's column is under the prompt check with
// Gallery beside (styles/gallery.css) - so that focus sent to it would land. True
// where the browser cannot say.
const isShown = (el) => el.checkVisibility?.({ visibilityProperty: true, checkVisibilityCSS: true }) ?? true;
// The same conditions as styles/touch.css: a coarse primary pointer (a
// finger, never a PC's mouse) and, for the phone, under 700 px wide or at most
// 500 tall - an iPhone either way up, and an iPad's Split View or Slide Over
// pane short of the tablet's columns; for those two columns, 700-900 px wide
// and taller than 500. A window that is neither keeps the PC's layout.
const PHONE_MEDIA = '(pointer: coarse) and ((width < 700px) or (max-height: 500px))';
const TABLET_COLUMNS_MEDIA = '(pointer: coarse) and (700px <= width <= 900px) and (height > 500px)';
// Two columns - the panel beside the stage: a window over 900 px but a
// phone on its side (one column at any width: a Pro Max's 932 px had the
// PC's two), or a tablet in portrait (tag-chips.js reads it to place the
// chips' host). style.css's one-column query is this one's complement.
const TWO_COLUMNS_MEDIA = `(min-width: 901px) and (not ((pointer: coarse) and (max-height: 500px))), ${TABLET_COLUMNS_MEDIA}`;
// The touch tier: a coarse primary pointer, the phone's and the tablet's.
const TOUCH_MEDIA = '(pointer: coarse)';
// The lightbox with its column under the stage rather than beside it: a
// window under 901 px, but for a phone (PHONE_MEDIA), whose viewer is the
// picture across the whole screen with its bars and facts over it
// (styles/phone-viewer.css; styles/lightbox.css has the same text).
// lightbox.js and lightbox-compare.js read it for the facts' room, side by
// side's split and which comparisons have room.
const LB_STACKED_MEDIA = '(max-width: 900px) and (not ((pointer: coarse) and ((width < 700px) or (max-height: 500px))))';

// The part of the window the page's content shows in: from the topbar's foot
// (0 where it has scrolled away, as on a phone on its side) down to the
// window's foot less what is fixed over it there - on the phone the tab bar
// and the home indicator's inset, `--phone-bottom-chrome` (styles/touch.css;
// 0 while a box has the keyboard and the bar steps aside). Everywhere else
// that is 0, so `bottom` is innerHeight: a PC's checks are what they were.
// The reveal and in-sight checks read this rather than innerHeight, so a
// control under the tab bar counts as out of sight.
function viewBand() {
  const top = Math.max(0, document.querySelector('.topbar').getBoundingClientRect().bottom);
  const chrome = parseFloat(getComputedStyle(document.body).getPropertyValue('--phone-bottom-chrome')) || 0;
  return { top, bottom: innerHeight - chrome };
}

const PAGE = 48;
// A sheet wants the whole run in one go - it is a matrix, and a matrix with a
// page boundary through it is a puzzle. The rows are small and the thumbnails
// load lazily, so a full grid is cheaper than it sounds. The size follows the
// server's grid ceiling (/api/status), so a raised AURADREAM_MAX_GRID_IMAGES does
// not silently drop the earliest seeds off a sheet.
let sheetPage = 1024;

const els = {
  prompt: $('prompt'), negative: $('negative'), negField: $('negative-field'),
  negNote: $('neg-note'), negEnable: $('neg-enable'), promptTip: $('prompt-tip'), sizeTip: $('size-tip'),
  examplesBtn: $('btn-examples'), examplesMenu: $('examples-menu'), expandPrompt: $('btn-expand'),
  examplesBox: $('examples'),
  promptNote: $('prompt-note'), promptNoteText: $('prompt-note-text'), promptNoteUndo: $('prompt-note-undo'),
  promptNoteDiscard: $('prompt-note-discard'),
  promptExpandStop: $('prompt-expand-stop'),
  tagHelper: $('tag-helper'), tagsBtn: $('btn-tags'), tagsMenu: $('tags-menu'),
  tagFinderMenu: $('tag-finder'),
  tagSuggestions: $('tag-suggestions'), negativeTagSuggestions: $('negative-tag-suggestions'),
  tagValidation: $('tag-validation'),
  tagValidationHome: $('tag-validation-home'), tagValidationWide: $('tag-validation-wide'),
  tagChipsWide: $('tag-chips-wide'),
  tagTip: $('tag-tip'), tagSummary: $('tag-summary'), promptTokens: $('prompt-tokens'),
  analyze: $('btn-analyze'), promptAnalysis: $('prompt-analysis'),
  analysisModel: $('analysis-model'), analysisSummary: $('analysis-summary'),
  analysisStale: $('analysis-stale'), analysisAgain: $('analysis-again'), analysisClose: $('analysis-close'),
  analysisEncoders: $('analysis-encoders'), analysisOrder: $('analysis-order'),
  analysisFindings: $('analysis-findings'), analysisCritic: $('analysis-critic'),
  criticAsk: $('critic-ask'), criticLine: $('critic-line'), criticResult: $('critic-result'),
  criticProgress: $('critic-progress'), criticCost: $('critic-cost'),
  criticClock: $('critic-clock'), analysisStatus: $('analysis-status'),
  assistantSidebar: $('prompt-assistant-sidebar'), assistantToggle: $('btn-prompt-assistant'), assistantMode: $('assistant-mode'), assistantModel: $('assistant-model'),
  assistantInstruction: $('assistant-instruction'), assistantAsk: $('assistant-ask'),
  assistantStop: $('assistant-stop'), assistantReset: $('assistant-reset'), assistantClose: $('assistant-close'),
  assistantStatus: $('assistant-status'), assistantCost: $('assistant-cost'), assistantClock: $('assistant-clock'),
  assistantStale: $('assistant-stale'), assistantResult: $('assistant-result'),
  assistantHistory: $('assistant-history'), assistantHistoryWrap: $('assistant-history-wrap'),
  compareOptions: $('compare-options'), compareSeeds: $('compare-seeds'), compareBatch: $('compare-batch'),
  compareOwn: $('compare-own'), compareOwnFill: $('compare-own-fill'), compareOwnNote: $('compare-own-note'),
  comparePreview: $('compare-preview'), compareRun: $('compare-run'),
  promptTranslationField: $('prompt-translation-field'), promptTranslation: $('prompt-translation'),
  width: $('width'), height: $('height'), steps: $('steps'), cfg: $('cfg'),
  customSize: $('custom-size'), customSizeValue: $('custom-size-value'),
  conditioningSection: $('conditioning-section'), conditioningSummary: $('conditioning-summary'),
  samplingSection: $('sampling-section'), samplingCaption: $('sampling-caption'),
  samplingValue: $('sampling-value'),
  mu: $('mu'), muField: $('mu-field'), seed: $('seed'), batch: $('batch'), runs: $('runs'),
  trueCfg: $('true-cfg'), trueCfgField: $('true-cfg-field'), trueCfgTip: $('true-cfg-tip'),
  stepsTip: $('steps-tip'), cfgTip: $('cfg-tip'), muTip: $('mu-tip'),
  stepCache: $('step-cache'), stepCacheNote: $('step-cache-note'),
  cfgLabel: $('cfg-label'), gridCfgLabel: $('grid-cfg-label'), refineCfgLabel: $('refine-cfg-label'),
  referenceField: $('reference-field'), referenceList: $('reference-list'),
  referenceNote: $('reference-note'), referenceTip: $('reference-tip'),
  lora: $('lora'), loraScale: $('lora-scale'), loraField: $('lora-field'),
  loraTip: $('lora-tip'), gridLoraScale: $('grid-lora-scale'),
  gridLoraField: $('grid-lora-field'), gridLoraTip: $('grid-lora-tip'),
  generate: $('btn-generate'), dice: $('btn-dice'), unload: $('btn-unload'), load: $('btn-load'),
  models: $('btn-models'), modelPicker: $('model-picker'),
  modelCapabilitiesText: $('model-capabilities-text'), modelContinue: $('btn-model-continue'),
  shortcuts: $('btn-shortcuts'), shortcutsDialog: $('shortcuts-dialog'),
  shortcutsClose: $('shortcuts-close'), shortcutsBody: $('shortcuts-body'),
  snippetsDialog: $('snippets-dialog'), snippetsClose: $('snippets-close'), snippetsReload: $('snippets-reload'),
  snippetsList: $('snippets-list'), snippetsName: $('snippets-name'), snippetsText: $('snippets-text'),
  snippetsTarget: $('snippets-target'), snippetsPlacement: $('snippets-placement'), snippetsStatus: $('snippets-status'),
  snippetsSave: $('snippets-save'), snippetsNew: $('snippets-new'), snippetsDelete: $('snippets-delete'), snippetsInsert: $('snippets-insert'),
  savedSearches: $('btn-saved-searches'), savedSearchDialog: $('saved-searches-dialog'),
  savedSearchList: $('saved-searches-list'), savedSearchName: $('saved-searches-name'), savedSearchQuery: $('saved-searches-query'),
  savedSearchFavorites: $('saved-searches-favorites'), savedSearchAllModels: $('saved-searches-all-models'),
  savedSearchStatus: $('saved-searches-status'), savedSearchNew: $('saved-searches-new'), savedSearchSave: $('saved-searches-save'),
  savedSearchDelete: $('saved-searches-delete'), savedSearchCurrent: $('saved-searches-current'), savedSearchApply: $('saved-searches-apply'),
  savedSearchReload: $('saved-searches-reload'), savedSearchClose: $('saved-searches-close'), savedSearchReplace: $('saved-searches-replace'),
  setupsDialog: $('setups-dialog'), setupsClose: $('setups-close'), setupsList: $('setups-list'),
  setupsName: $('setups-name'), setupsNew: $('setups-new'), setupsSave: $('setups-save'),
  setupsUpdate: $('setups-update'), setupsRename: $('setups-rename'), setupsDelete: $('setups-delete'),
  setupsRestore: $('setups-restore'), setupsReload: $('setups-reload'), setupsAll: $('setups-all'),
  setupsModels: $('setups-models'), setupsSummary: $('setups-summary'), setupsStatus: $('setups-status'),
  modelTable: $('model-table'), modelTableHead: $('model-table-head'), modelTableHeld: $('model-table-held'),
  modelSwitch: $('btn-model-switch'), modelSave: $('btn-model-save'), modelPickerNote: $('model-picker-note'),
  modelPickerNoteText: $('model-picker-note-text'), modelRevert: $('btn-model-revert'), modelPickerHelp: $('model-picker-help'),
  modelQuantization: $('model-quantization'), modelOffload: $('model-offload'),
  modelCompilation: $('model-compilation'), modelAttention: $('model-attention'),
  modelCompilationHelp: $('model-compilation-help'), modelAttentionHelp: $('model-attention-help'),
  modelPerformance: $('model-performance'), modelPerformanceChoices: $('model-performance-choices'),
  modelPerformanceNote: $('model-performance-note'),
  modelQuantizationHelp: $('model-quantization-help'), modelOffloadHelp: $('model-offload-help'),
  modelFormat: $('model-format'), modelFormatField: $('model-format-field'), modelFormatHelp: $('model-format-help'),
  modelLoadOnStartup: $('model-load-on-startup'), modelGroupByType: $('model-group-by-type'),
  modelPickerBody: $('model-picker-body'),
  modelPickerLabel: $('model-picker-label'), modelListCount: $('model-list-count'),
  btnModelBrowse: $('btn-model-browse'), modelBrowseActions: $('model-browse-actions'),
  modelBrowseSummary: $('model-browse-summary'), btnModelBrowseDone: $('btn-model-browse-done'),
  modelListOffer: $('model-list-offer'), modelListOfferText: $('model-list-offer-text'),
  btnModelListImport: $('btn-model-list-import'), btnModelListDismiss: $('btn-model-list-dismiss'),
  modelStorage: $('model-storage'), modelStorageBody: $('model-storage-body'),
  modelStorageStatus: $('model-storage-status'), btnModelStorageRefresh: $('btn-model-storage-refresh'),
  modelShots: $('model-shots'), modelShotsLabel: $('model-shots-label'), modelShotsAll: $('btn-model-shots-all'),
  modelShotsList: $('model-shots-list'), modelShotsEmpty: $('model-shots-empty'),
  reset: $('btn-reset'), pngButton: $('btn-png'), pngFile: $('png-file'),
  cancel: $('btn-cancel'), pause: $('btn-pause'), skip: $('btn-skip'), front: $('btn-queue-front'),
  queueNote: $('queue-note'), queueText: $('queue-text'), queueList: $('queue-list'),
  cancelQueued: $('btn-cancel-queued'),
  progress: $('progress'), fill: $('progress-fill'), progressText: $('progress-text'),
  progressNow: $('progress-now'), newImage: $('btn-new-image'),
  stepRow: $('step-row'), stepFill: $('step-fill'), stepText: $('step-text'),
  cellNote: $('cell-note'), finishNote: $('finish-note'), jobSaid: $('job-said'),
  notifyDone: $('notify-done'), notifyDoneLabel: $('notify-done-label'), notifyDoneNote: $('notify-done-note'),
  thenRefineOpen: $('then-refine-open'), thenRefineDialog: $('then-refine-dialog'),
  thenRefineClose: $('then-refine-close'),
  thenRefine: $('then-refine'), thenRefineLabel: $('then-refine-label'),
  thenRefineStrength: $('then-refine-strength'), thenRefineScales: $('then-refine-scales'),
  thenRefineSteps: $('then-refine-steps'), thenRefineHint: $('then-refine-hint'),
  gridSection: $('grid-section'), gridPrompt: $('grid-prompt'), gridTagSuggestions: $('grid-tag-suggestions'),
  gridPromptMode: $('grid-prompt-mode'), gridSize: $('grid-size'), gridSizeAdd: $('grid-size-add'),
  gridSteps: $('grid-steps'), gridCfg: $('grid-cfg'),
  gridMu: $('grid-mu'), gridMuField: $('grid-mu-field'), gridMuTip: $('grid-mu-tip'),
  gridSeeds: $('grid-seeds'), gridSeedList: $('grid-seed-list'),
  gridBudget: $('grid-budget'), gridPreview: $('grid-preview'),
  gridRun: $('btn-grid'),
  error: $('error'), galleryError: $('gallery-error'), starSaid: $('star-said'),
  viewer: $('viewer'), viewerNote: $('viewer-note'), gallery: $('gallery'), galleryEmpty: $('gallery-empty'),
  confirmDialog: $('confirm-dialog'), confirmTitle: $('confirm-title'), confirmText: $('confirm-text'),
  confirmCountField: $('confirm-count-field'), confirmCountLabel: $('confirm-count-label'),
  confirmCount: $('confirm-count'), confirmCancel: $('confirm-cancel'), confirmOk: $('confirm-ok'),
  viewerExamples: $('viewer-examples'), recent: $('recent'), recentList: $('recent-list'),
  count: $('gallery-count'), search: $('search'), favOnly: $('fav-only'), cardView: $('card-view'),
  allModels: $('all-models'), otherModels: $('other-models'),
  stage: $('stage'), library: $('library'), libraryScroll: $('library-scroll'), galleryTop: $('btn-gallery-top'),besideTick: $('gallery-beside'),
  more: $('btn-more'), presets: $('presets'), tiers: $('tiers'),
  orientation: $('btn-orientation'), sizeHint: $('size-hint'),
  gridResume: $('grid-resume'),
  sheetBtn: $('btn-sheet'), rerender: $('btn-rerender'), deleteUnstarred: $('btn-delete-unstarred'),
  select: $('btn-select'), selectClear: $('btn-select-clear'), selectCount: $('select-count'),
  picked: $('picked'), pickedBtn: $('btn-picked'), pickedMenu: $('picked-menu'),
  contextMenu: $('context-menu'),
  swap: $('btn-swap'), swapDialog: $('swap-dialog'), swapScope: $('swap-scope'), swapRows: $('swap-rows'),
  swapTagSuggestions: $('swap-tag-suggestions'), swapTags: $('swap-tags'),
  swapAdd: $('swap-add'), swapNegative: $('swap-negative-label'), swapCount: $('swap-count'),
  swapResults: $('swap-results'), swapError: $('swap-error'), swapCancel: $('swap-cancel'), swapQueue: $('swap-queue'),
  swapHintToggle: $('swap-hint-toggle'), swapHint: $('swap-hint'),
  refineBatch: $('btn-refine-batch'), refineBatchDialog: $('refine-batch-dialog'),
  refineBatchTitle: $('refine-batch-title'), refineBatchScope: $('refine-batch-scope'),
  refineBatchStrength: $('refine-batch-strength'),
  refineBatchScales: $('refine-batch-scales'), refineBatchSteps: $('refine-batch-steps'),
  refineBatchVersions: $('refine-batch-versions'),
  refineBatchSkip: $('refine-batch-skip'), refineBatchForeign: $('refine-batch-foreign'),
  refineBatchForeignLabel: $('refine-batch-foreign-label'), refineBatchCount: $('refine-batch-count'),
  refineBatchResults: $('refine-batch-results'), refineBatchError: $('refine-batch-error'),
  refineBatchCancel: $('refine-batch-cancel'), refineBatchRun: $('refine-batch-run'),
  moreSeeds: $('btn-more-seeds'), moreSeedsDialog: $('more-seeds-dialog'),
  moreSeedsTitle: $('more-seeds-title'), moreSeedsScope: $('more-seeds-scope'),
  moreSeedsCount: $('more-seeds-count'), moreSeedsLine: $('more-seeds-line'),
  moreSeedsResults: $('more-seeds-results'), moreSeedsError: $('more-seeds-error'),
  moreSeedsCancel: $('more-seeds-cancel'), moreSeedsRun: $('more-seeds-run'),
  moreSeedsCountLabel: $('more-seeds-count-label'), moreSeedsHold: $('more-seeds-hold'),
  moreSeedsDetails: $('more-seeds-details'), moreSeedsNotes: $('more-seeds-notes'),
  moreSeedsThenRefine: $('more-seeds-then-refine'), moreSeedsThenRefineLabel: $('more-seeds-then-refine-label'),
  viewerSeeds: $('viewer-seeds'), viewerMoreSeeds: $('viewer-more-seeds'),
  viewerMoreSeedsTarget: $('viewer-more-seeds-target'), viewerNoteText: $('viewer-note-text'),
  viewerFailure: $('viewer-failure'),
  bin: $('btn-bin'), emptyBin: $('btn-empty-bin'), restorePicked: $('btn-restore-picked'), purgePicked: $('btn-purge-picked'),
  binAge: $('bin-age'), galleryTitle: $('gallery-title'), lbRestore: $('lb-restore'),
  bundles: $('btn-bundles'), bundlesDialog: $('bundles-dialog'), bundlesClose: $('bundles-close'),
  bundleRefresh: $('bundle-refresh'), bundlePreview: $('bundle-preview'), bundleCount: $('bundle-count'),
  bundleCountLabel: $('bundle-count-label'), bundleExport: $('bundle-export'), bundleFile: $('bundle-file'),
  bundleUpload: $('bundle-upload'), bundleUploadCancel: $('bundle-upload-cancel'), bundleStatus: $('bundle-status'),
  bundleProgress: $('bundle-progress'), bundleDownload: $('bundle-download'),
  bundleRetained: $('bundle-retained'), bundleDirectory: $('bundle-directory'), bundleList: $('bundle-list'),
  bundlePassword: $('bundle-password'), bundlePasswordAgain: $('bundle-password-again'), bundleUnlock: $('bundle-unlock'),
  bundleBackup: $('bundle-backup'), bundleScopePicked: $('bundle-scope-picked'),
  bundleScopeStarred: $('bundle-scope-starred'), bundleScopeHint: $('bundle-scope-hint'),
  sheet: $('sheet'), sheetControls: $('sheet-controls'),
  sheetFixed: $('sheet-fixed'), sheetGrid: $('sheet-grid'), sheetNote: $('sheet-note'), sheetSaid: $('sheet-said'),
  sheetZoomSaid: $('sheet-zoom-said'),
  runHint: $('run-hint'),
  lastRun: $('last-run'), lastRunText: $('last-run-text'), lastRunFinish: $('last-run-finish'),
  lastRunShow: $('last-run-show'), lastRunMore: $('last-run-more'), lastRunResume: $('last-run-resume'), lastRunDismiss: $('last-run-dismiss'),
  runList: $('run-list'),
  dot: $('status-dot'), statusText: $('status-text'), statusAside: $('status-aside'), vram: $('vram'),
  signIn: $('btn-sign-in'), signOut: $('btn-sign-out'), signOutRow: $('model-sign-out'),
  jobMirror: $('job-mirror'), topbarLine: $('topbar-line'), topbarFill: $('topbar-fill'),
  lightbox: $('lightbox'), lbImg: $('lb-img'), lbMeta: $('lb-meta'), lbClose: $('lb-close'),
  lbPrompt: $('lb-prompt'), lbSettings: $('lb-settings'), lbCount: $('lb-count'),
  lbError: $('lb-error'), lbStage: $('lb-stage'), lbZoom: $('lb-zoom'), lbZoomSaid: $('lb-zoom-said'),
  lbFit: $('lb-fit'), lbOne: $('lb-one'),
  lbReuse: $('lb-reuse'), lbMoreSeeds: $('lb-more-seeds'), lbRefine: $('lb-refine'), lbPrev: $('lb-prev'), lbNext: $('lb-next'),
  lbFav: $('lb-fav'), lbDownload: $('lb-download'), lbDelete: $('lb-delete'), lbStarSaid: $('lb-star-said'),
  lbMain: $('lb-main'), lbDesc: $('lb-desc'), lbSrcImg: $('lb-src-img'), lbSplit: $('lb-split'),
  lbTagSrc: $('lb-tag-src'), lbTagPass: $('lb-tag-pass'), lbCompare: $('lb-compare'),
  lbCompareOn: $('lb-compare-on'), lbSwipe: $('lb-swipe'), lbSideBySide: $('lb-side-by-side'),
  lbCompareNote: $('lb-compare-note'), lbKeys: $('lb-keys'),
  lbCompareCfg: $('lb-compare-cfg'), lbCompareAgainst: $('lb-compare-against'),
  lbCfgSteps: $('lb-cfg-steps'), lbCfgLower: $('lb-cfg-lower'), lbCfgHigher: $('lb-cfg-higher'),
  lbCompareSteps: $('lb-compare-steps'), lbStepsSteps: $('lb-steps-steps'),
  lbStepsLower: $('lb-steps-lower'), lbStepsHigher: $('lb-steps-higher'),
  lbAgainst: $('lb-against'),
  refineDialog: $('refine-dialog'), refineTitle: $('refine-title'), refineClose: $('refine-close'),
  refineThumb: $('refine-thumb'), refineSourceLine: $('refine-source-line'),
  refineFigure: $('refine-figure'), refineKept: $('refine-kept'), refineReused: $('refine-reused'),
  refineDraft: $('refine-draft'), refineDraftText: $('refine-draft-text'),
  refineStartOver: $('refine-start-over'), refinePasses: $('refine-passes'),
  refinePassesHead: $('refine-passes-head'), refinePassList: $('refine-pass-list'),
  refinePromptLine: $('refine-prompt-line'), refineUnavailable: $('refine-unavailable'),
  refineWhole: $('refine-whole'), refineTiled: $('refine-tiled'), refineTiledHint: $('refine-tiled-hint'),
  refineSizeField: $('refine-size-field'), refineStrengthField: $('refine-strength-field'),
  refineSamplingFields: $('refine-sampling-fields'), refineMoreLabel: $('refine-more-label'),
  refineScales: $('refine-scales'), refineCompareScales: $('refine-compare-scales'), refineWidth: $('refine-width'), refineHeight: $('refine-height'), refineCropAnchor: $('refine-crop-anchor'),
  refineLock: $('refine-lock'),
  refineSizeHint: $('refine-size-hint'), refineStrength: $('refine-strength'),
  refineCropField: $('refine-crop-field'), refineRecipeFix: $('refine-recipe-fix'), refineFixRecipe: $('refine-fix-recipe'),
  refineUpscalerField: $('refine-upscaler-field'), refineUpscaler: $('refine-upscaler'),
  refineUpscalerNote: $('refine-upscaler-note'),
  refineStrengthTip: $('refine-strength-tip'), refineCompare: $('refine-compare'),
  refineSweepHint: $('refine-sweep-hint'), refineLarge: $('refine-large'),
  refineVersions: $('refine-versions'),
  refineSeed: $('refine-seed'), refineDice: $('refine-dice'), refineSeedHint: $('refine-seed-hint'),
  refineMore: $('refine-more'), refineMoreNote: $('refine-more-note'),
  refinePrompt: $('refine-prompt'), refineTags: $('refine-tags'), refineNegative: $('refine-negative'),
  refineFromPanel: $('refine-from-panel'), refineFromNote: $('refine-from-note'),
  refineTagSuggestions: $('refine-tag-suggestions'),
  refineNegField: $('refine-negative-field'), refineNegNote: $('refine-neg-note'),
  refineSteps: $('refine-steps'), refineCfg: $('refine-cfg'),
  refineMu: $('refine-mu'), refineMuField: $('refine-mu-field'),
  refineTrueCfg: $('refine-true-cfg'), refineTrueCfgField: $('refine-true-cfg-field'),
  refineCarried: $('refine-carried'), refineCheck: $('refine-check'),
  refineCheckSaid: $('refine-check-said'), refinePreview: $('refine-preview'),
  refineError: $('refine-error'), refineCancel: $('refine-cancel'), refineRun: $('refine-run'),
  lbInpaint: $('lb-inpaint'),
  inpaintDialog: $('inpaint-dialog'), inpaintTitle: $('inpaint-title'), inpaintClose: $('inpaint-close'),
  inpaintStage: $('inpaint-stage'), inpaintImage: $('inpaint-image'), inpaintCanvas: $('inpaint-canvas'),
  inpaintPicture: $('inpaint-picture'), inpaintFit: $('inpaint-fit'), inpaintActual: $('inpaint-actual'),
  inpaintPan: $('inpaint-pan'),
  inpaintBrush: $('inpaint-brush'), inpaintTools: $('inpaint-tools'),
  inpaintBrushTool: $('inpaint-brush-tool'), inpaintEraserTool: $('inpaint-eraser-tool'),
  inpaintInvert: $('inpaint-invert'), inpaintClear: $('inpaint-clear'),
  inpaintUndo: $('inpaint-undo'), inpaintRedo: $('inpaint-redo'), inpaintShow: $('inpaint-show'),
  inpaintSize: $('inpaint-size'), inpaintSizeOut: $('inpaint-size-out'),
  inpaintFeather: $('inpaint-feather'), inpaintFeatherOut: $('inpaint-feather-out'),
  inpaintStatus: $('inpaint-status'), inpaintSourceLine: $('inpaint-source-line'),
  inpaintReused: $('inpaint-reused'), inpaintDraft: $('inpaint-draft'), inpaintDraftText: $('inpaint-draft-text'),
  inpaintStartOver: $('inpaint-start-over'), inpaintUnavailable: $('inpaint-unavailable'),
  inpaintStrength: $('inpaint-strength'), inpaintStrengthNote: $('inpaint-strength-note'),
  inpaintStrengthTipNote: $('inpaint-strength-tip-note'), inpaintCompare: $('inpaint-compare'),
  inpaintVersions: $('inpaint-versions'), inpaintSeed: $('inpaint-seed'), inpaintDice: $('inpaint-dice'),
  inpaintCropField: $('inpaint-crop-field'), inpaintCrop: $('inpaint-crop'), inpaintCropPad: $('inpaint-crop-pad'),
  inpaintCropBox: $('inpaint-crop-box'),
  inpaintSeedHint: $('inpaint-seed-hint'), inpaintMore: $('inpaint-more'), inpaintMoreNote: $('inpaint-more-note'),
  inpaintPrompt: $('inpaint-prompt'), inpaintNegative: $('inpaint-negative'),
  inpaintFromPanel: $('inpaint-from-panel'), inpaintFromNote: $('inpaint-from-note'),
  inpaintTagSuggestions: $('inpaint-tag-suggestions'), inpaintTags: $('inpaint-tags'),
  inpaintNegField: $('inpaint-negative-field'), inpaintNegNote: $('inpaint-neg-note'),
  inpaintSteps: $('inpaint-steps'), inpaintCfg: $('inpaint-cfg'),
  inpaintMu: $('inpaint-mu'), inpaintMuField: $('inpaint-mu-field'),
  inpaintTrueCfg: $('inpaint-true-cfg'), inpaintTrueCfgField: $('inpaint-true-cfg-field'),
  inpaintCarried: $('inpaint-carried'), inpaintCheck: $('inpaint-check'), inpaintCheckSaid: $('inpaint-check-said'),
  inpaintPreview: $('inpaint-preview'), inpaintError: $('inpaint-error'),
  inpaintCancel: $('inpaint-cancel'), inpaintRun: $('inpaint-run'),
  lbOutpaint: $('lb-outpaint'),
  outpaintDialog: $('outpaint-dialog'), outpaintTitle: $('outpaint-title'), outpaintClose: $('outpaint-close'),
  outpaintTop: $('outpaint-top'), outpaintLeft: $('outpaint-left'),
  outpaintRight: $('outpaint-right'), outpaintBottom: $('outpaint-bottom'),
  outpaintFrame: $('outpaint-frame'), outpaintCanvas: $('outpaint-canvas'), outpaintImage: $('outpaint-image'),
  outpaintBandEdge: $('outpaint-band-edge'), outpaintFrameLine: $('outpaint-frame-line'),
  outpaintStatus: $('outpaint-status'), outpaintGrow: $('outpaint-grow'), outpaintWide: $('outpaint-wide'),
  outpaintTall: $('outpaint-tall'), outpaintShape: $('outpaint-shape'),
  outpaintShapeApply: $('outpaint-shape-apply'),
  outpaintBand: $('outpaint-band'), outpaintBandNote: $('outpaint-band-note'), outpaintBandTip: $('outpaint-band-tip'),
  outpaintCropField: $('outpaint-crop-field'), outpaintCrop: $('outpaint-crop'), outpaintCropPad: $('outpaint-crop-pad'),
  outpaintCropBox: $('outpaint-crop-box'),
  outpaintSourceLine: $('outpaint-source-line'), outpaintReused: $('outpaint-reused'),
  outpaintDraft: $('outpaint-draft'), outpaintDraftText: $('outpaint-draft-text'),
  outpaintStartOver: $('outpaint-start-over'), outpaintUnavailable: $('outpaint-unavailable'),
  outpaintStrength: $('outpaint-strength'), outpaintStrengthNote: $('outpaint-strength-note'),
  outpaintStrengthTipNote: $('outpaint-strength-tip-note'), outpaintCompare: $('outpaint-compare'),
  outpaintVersions: $('outpaint-versions'), outpaintSeed: $('outpaint-seed'), outpaintDice: $('outpaint-dice'),
  outpaintSeedHint: $('outpaint-seed-hint'), outpaintMore: $('outpaint-more'), outpaintMoreNote: $('outpaint-more-note'),
  outpaintPrompt: $('outpaint-prompt'), outpaintNegative: $('outpaint-negative'),
  outpaintFromPanel: $('outpaint-from-panel'), outpaintFromNote: $('outpaint-from-note'),
  outpaintTagSuggestions: $('outpaint-tag-suggestions'), outpaintTags: $('outpaint-tags'),
  outpaintNegField: $('outpaint-negative-field'), outpaintNegNote: $('outpaint-neg-note'),
  outpaintSteps: $('outpaint-steps'), outpaintCfg: $('outpaint-cfg'),
  outpaintMu: $('outpaint-mu'), outpaintMuField: $('outpaint-mu-field'),
  outpaintTrueCfg: $('outpaint-true-cfg'), outpaintTrueCfgField: $('outpaint-true-cfg-field'),
  outpaintCarried: $('outpaint-carried'), outpaintCheck: $('outpaint-check'), outpaintCheckSaid: $('outpaint-check-said'),
  outpaintPreview: $('outpaint-preview'), outpaintError: $('outpaint-error'),
  outpaintCancel: $('outpaint-cancel'), outpaintRun: $('outpaint-run'),
  editDialog: $('edit-dialog'), editTitle: $('edit-title'), editClose: $('edit-close'),
  editStage: $('edit-stage'), editImage: $('edit-image'), editSourceLine: $('edit-source-line'),
  editReused: $('edit-reused'), editDraft: $('edit-draft'),
  editUnavailable: $('edit-unavailable'), editUnavailableText: $('edit-unavailable-text'),
  editOpenModels: $('edit-open-models'), editInstruction: $('edit-instruction'),
  modelContinueEdit: $('model-continue-edit'), galleryContinueEdit: $('gallery-continue-edit'),
  galleryEditHandoff: $('gallery-edit-handoff'), modelEditMessage: $('model-edit-message'), galleryEditMessage: $('gallery-edit-message'),
  editCheckpoint: $('edit-checkpoint'), editSeed: $('edit-seed'), editDice: $('edit-dice'),
  editSteps: $('edit-steps'), editGuidance: $('edit-guidance'),
  editPreview: $('edit-preview'), editError: $('edit-error'),
  editCancel: $('edit-cancel'), editRun: $('edit-run'),
  detailerDialog: $('detailer-dialog'), detailerTitle: $('detailer-title'), detailerClose: $('detailer-close'),
  detailerStage: $('detailer-stage'), detailerImage: $('detailer-image'), detailerBoxes: $('detailer-boxes'),
  detailerDraftBox: $('detailer-draft-box'), detailerDrawEdit: $('detailer-draw-edit'),
  detailerDrawFace: $('detailer-draw-face'), detailerDrawHand: $('detailer-draw-hand'),
  detailerBounds: $('detailer-bounds'), detailerDrawCancel: $('detailer-draw-cancel'), detailerDrawApply: $('detailer-draw-apply'),
  detailerSourceLine: $('detailer-source-line'), detailerDetectors: $('detailer-detectors'),
  detailerDetectorNote: $('detailer-detector-note'), detailerPrepare: $('detailer-prepare'),
  detailerRefresh: $('detailer-refresh'), detailerDetect: $('detailer-detect'), detailerBusy: $('detailer-busy'),
  detailerRegions: $('detailer-regions'), detailerRecipe: $('detailer-recipe'),
  detailerOrderNote: $('detailer-order-note'),
  detailerUnavailable: $('detailer-unavailable'), detailerRecipeNote: $('detailer-recipe-note'),
  detailerPrompt: $('detailer-prompt'), detailerNegative: $('detailer-negative'), detailerCarried: $('detailer-carried'),
  detailerFromPanel: $('detailer-from-panel'), detailerFromNote: $('detailer-from-note'),
  detailerTagSuggestions: $('detailer-tag-suggestions'), detailerTags: $('detailer-tags'),
  detailerNegField: $('detailer-negative-field'), detailerNegNote: $('detailer-neg-note'),
  detailerSteps: $('detailer-steps'), detailerGuidance: $('detailer-guidance'), detailerStrength: $('detailer-strength'),
  detailerSeed: $('detailer-seed'), detailerDice: $('detailer-dice'),
  detailerCheck: $('detailer-check'), detailerCheckSaid: $('detailer-check-said'),
  detailerSummary: $('detailer-summary'), detailerError: $('detailer-error'),
  detailerCancel: $('detailer-cancel'), detailerRun: $('detailer-run'),
};

// Aspect × megapixel tier. Every side is a multiple of 16 (the VAE downsamples by
// 16) and every entry lands within a few percent of its tier. The whole 4 MP row
// is within 0.4% of the old 2K preset's pixel
// count, so it costs the same VRAM whichever framing you pick. The 1.5 MP row's
// non-square entries are Qwen-Image's README shapes, and the row sits inside
// FLUX.1 Krea's recommended 1024-1280 px (1-1.64 MP). The 1 MP row carries
// the Animagine, ERNIE-Image and Qwen-Image model-card aspects.
const SIZES = {
  '1:1':  { 1: [1024, 1024], 1.5: [1248, 1248], 2: [1440, 1440], 4: [2048, 2048] },
  '7:9':  { 1: [896, 1152],  1.5: [1120, 1440], 2: [1264, 1632], 4: [1808, 2320] },
  '9:7':  { 1: [1152, 896],  1.5: [1440, 1120], 2: [1632, 1264], 4: [2320, 1808] },
  '3:4':  { 1: [896, 1200],  1.5: [1104, 1472], 2: [1248, 1664], 4: [1776, 2368] },
  '4:3':  { 1: [1200, 896],  1.5: [1472, 1104], 2: [1664, 1248], 4: [2368, 1776] },
  '2:3':  { 1: [848, 1264],  1.5: [1056, 1584], 2: [1184, 1776], 4: [1680, 2496] },
  '3:2':  { 1: [1264, 848],  1.5: [1584, 1056], 2: [1776, 1184], 4: [2496, 1680] },
  '4:7':  { 1: [768, 1344],  1.5: [960, 1680],  2: [1088, 1904], 4: [1552, 2704] },
  '7:4':  { 1: [1344, 768],  1.5: [1680, 960],  2: [1904, 1088], 4: [2704, 1552] },
  '9:16': { 1: [768, 1360],  1.5: [928, 1664],  2: [1088, 1920], 4: [1536, 2736] },
  '16:9': { 1: [1360, 768],  1.5: [1664, 928],  2: [1920, 1088], 4: [2736, 1536] },
  '5:12': { 1: [640, 1536],  1.5: [800, 1920],  2: [928, 2224],  4: [1328, 3168] },
  '12:5': { 1: [1536, 640],  1.5: [1920, 800],  2: [2224, 928],  4: [3168, 1328] },
};
const ASPECTS = Object.keys(SIZES);
const TIERS = [1, 1.5, 2, 4];

// The two axes are picked independently - changing one holds the other - so the
// same framing at four sizes is four clicks in the same place.
let pickedAspect = '1:1';
let pickedTier = 1;

// Paging is by id, not by offset: the gallery is a table a sweep is inserting
// into, and an offset over it repeats the tail of one page at the head of the
// next and skips as many older rows for good. The anchor is the smallest id on
// the page (the last record - they arrive newest first), and the server says
// whether anything older exists, exactly.
let galleryMore = false;
// The grid pages itself: an IntersectionObserver on the "Load more" button,
// made by `armMore` (from app.js, and again where the gallery's scroll moves
// to a column of its own) and re-armed by `watchMore` after every page,
// fetches the next page as the button scrolls near the viewport. The button
// stays as the sign that older rows exist and as the retry after a page that
// failed.
let moreWatcher = null;
let total = 0;
let busy = false;
// Which sampling controls the user has taken off the checkpoint's profile.
// Per control, not one flag for all three: touching Seed before the first
// /api/status used to freeze steps, CFG and mu at the page's fallback numbers,
// and on Turbo that is 28 steps at CFG 3.5 for a model trained for 8 at 0.
const owned = { steps: false, cfg: false, mu: false, trueCfg: false };
// The checkpoint the server is running, once /api/status has said. Reuse
// compares a record against it: steps, CFG and mu are checkpoint-specific.
// And the start-up catalogue's name for it (`ModelStatus.model_label`), which
// the page shows in its place (checkpointName): the repository's name hid a
// pinned version. Null off the catalogue.
let loadedModel = null;
let checkpointLabel = null;
let statusPending = false;
// The image model's state as the last status gave it (null before the
// first), whether the last poll got no answer at all, and when the server
// that did answer started - a change is a restart, which ended every job.
let modelState = null;
let modelDownload = null;
let modelLoadStartedAt = null;
let serverOffline = false;
// The server asks for a passcode and this browser's session has ended (a
// 401 coded `passcode_required`, api()): the topbar says so, with Sign in.
let signedOut = false;
let serverStartedAt = null;
// The server's clock less this page's (seconds), from the last status: a
// pause's `paused_at` is the server's time, and a WSL server's clock drifts
// from the host's over a sleep (pausedFor).
let serverClockOffset = 0;
// The job whose stream the page is watching, and the ids queued behind it.
// The server was written for a queue - jobs wait on its gate, a queued one
// can be cancelled on the spot - and the browser used to refuse a second
// submission outright, so the queue was unreachable from the UI.
let currentJob = null;
let queuedIds = [];
// A job another tab or window started is on the server while this page
// watches none (`ModelStatus.active_jobs`, job-queue.js's followServerJobs):
// Unload, the critic and Expand are held with that reason, and the gallery
// takes in its images once it has gone. Generate stays live - the server
// queues it.
let elsewhereBusy = false;
// The gallery's newest id as the last status said it (`ModelStatus.
// newest_image_id`, binned rows included), null before the first gallery
// page, which sets it (`GalleryPage.newest_image_id`, read with it): a job
// queued, run and ended between two polls never showed in `active_jobs`, so
// only this moving says another tab's (or the CLI's) images are in
// (job-queue.js's followGalleryHead). And the ids this page's watched jobs
// streamed to it (job-stream.js), which explain a move without a catch-up;
// pruned below what the status has said.
let newestImageSeen = null;
const ownImageIds = new Set();
// The listing a page between jobs waits on to pick its next one (watchNext,
// resumeActiveJob, through adoptListedJob), while it is out, and every job
// a stream has been opened for. Which job the page watches next is that
// listing's to say: a Generate pressed meanwhile took the page as well, and
// when the listing found the new job the page streamed it twice - two tiles
// of one image, a lost Retry, a second watch of the next job too.
let jobListing = null;
const watchedJobs = new Set();
// The stream of each job being watched, by id, until it ends: a submission
// the listing adopted before its POST answered waits on it, so startJob
// resolves at the job's end whichever of the two opened the stream.
const jobStreams = new Map();
let submitting = false;
// What this page knows of a job it submitted, by id: the submission itself
// ({path, payload, seed, sheet, at}) - a grid's Retry sends its own payload
// again, never the panel as it is now - the queue note's name for it, and
// what the viewer shows of a pass until its first frame (refine.js).
const submissions = new Map();
const jobLabels = new Map();
// Each job's stored price ({seconds, budget}), from the reply that accepted
// it or the snapshot that named it: the server's, set once at submission
// (`Job.estimate_seconds`), with `seconds` null where nothing like it has
// run here. `budget` is a time budget's seconds, or null. job-queue.js reads it.
const jobEstimates = new Map();
const jobPlaceholders = new Map();
// Browser storage from before the rename to AuraDream, kept under
// 'local-diffusion.*': each key moved once to its 'auradream.*' name, in both
// stores, before anything reads them - here, ahead of the tab sets below,
// which are the first read at load (every other is app.js's boot). Moved, not
// copied: a key the page forgets (Reset, Gallery beside off, a reverted
// draft) would otherwise come back from the old copy at the next load. A new
// key already there wins and the old one just goes; a write that throws (a
// full store) leaves the old key for the next load to try again.
const LEGACY_STORAGE_PREFIX = 'local-diffusion.';
const STORAGE_PREFIX = 'auradream.';
function carryLegacyStorage(storeOf) {
  let store;
  const legacy = [];
  try {
    store = storeOf();
    for (let i = 0; i < store.length; i += 1) {
      const key = store.key(i);
      if (key?.startsWith(LEGACY_STORAGE_PREFIX)) legacy.push(key);
    }
  } catch { return; /* unavailable: nothing to carry */ }
  for (const key of legacy) {
    try {
      const renamed = STORAGE_PREFIX + key.slice(LEGACY_STORAGE_PREFIX.length);
      const value = store.getItem(key);
      if (value !== null && store.getItem(renamed) === null) store.setItem(renamed, value);
      store.removeItem(key);
    } catch { /* kept for the next load */ }
  }
}
carryLegacyStorage(() => localStorage);
carryLegacyStorage(() => sessionStorage);
// Job ids this tab has a word about, kept in sessionStorage: a reload keeps
// a tab's sessionStorage and another tab has its own, so what this tab did
// before a reload is still this tab's when the reloaded page sees the job.
// Read once, at load (an iframe of the page shares it); every change is
// written through, the newest 50 kept. Never the page's state: a store that
// throws or comes back empty leaves a set of this page's own memory.
class TabJobIds extends Set {
  constructor(key) {
    super();
    this.key = key;
    try {
      const ids = JSON.parse(sessionStorage.getItem(key) ?? '[]');
      if (Array.isArray(ids)) for (const id of ids) if (typeof id === 'string') super.add(id);
    } catch { /* unavailable */ }
  }
  add(id) { super.add(id); this.save(); return this; }
  delete(id) { const had = super.delete(id); if (had) this.save(); return had; }
  save() {
    try { sessionStorage.setItem(this.key, JSON.stringify([...this].slice(-50))); } catch { /* unavailable */ }
  }
}
// Every job this page's own submissions made, for good (a submission is
// forgotten at its end): a job the page watches that it did not submit -
// another tab's, picked up when its own ended - is said to be another tab's,
// and so is a queue row (queueRow). Kept across a reload, whose listing
// would otherwise call this tab's own queued jobs another tab's.
const ownJobs = new TabJobIds('auradream.own-jobs');
// Cancels this page asked for - Cancel, a queued row's ×, Cancel queued - by
// job id: finishJob says any other as one from elsewhere. Kept across a
// reload: a Cancel pressed just before one is still this tab's when the
// reloaded page sees the job end.
const cancelledHere = new TabJobIds('auradream.cancelled-jobs');
// The seed the page itself put in the Seed box - a grid's base, written back
// for Resume, or a finished image's through Use seed - while it is still
// there: the run hint says the next Generate repeats it.
let pageSeed = null;
// Jobs that open as a sheet when their stream reports done, by job id:
// the prompt check's comparison, which is a question the sheet answers. Kept
// here rather than on the stream, since the job may queue behind another and
// be picked up by watchNext long after its submission returned.
const jobsToShow = new Set();
// ERNIE's optional rewriter is an editor action, not part of image generation.
// Its first use may load a separate 7.7 GB component, so the button owns its
// own busy state and never lets a late response overwrite text edited meanwhile.
let promptExpansionSupported = false;
let expandingPrompt = false;
let translatedSource = null;
// ModelStatus.prompt_expander: whether the rewriter is loaded and what a
// first use downloads - what Expand's title and its running line say.
let expanderStatus = null;
// What holds the card now (`ModelStatus.card_holder`: "job", "critic",
// "expand", "detailer", or null) and the ticket an editor action holding it was sent
// with (`card_ticket`): an Expand of this page's whose ticket it is not
// waits for the card, and its running line says so (expandRunningText).
let cardHolder = null;
let cardTicket = null;
// The prompt critic is the other editor action on the card: a local model
// started for one answer and stopped after it, so it holds the same things
// Expand does while it runs. Supported and ready follow /api/status - ready
// is whether a first use still has llama.cpp and the model to download.
let promptCritiqueSupported = false;
let promptCritiqueReady = false;
// ModelStatus.prompt_critic: the model's name, whether it is the pinned pair
// and what a first use downloads - what the line under the button says.
let criticStatus = null;
let critiquing = false;
// One gallery page in flight at a time, and a token so a page that was already
// on its way when the filters changed can be dropped rather than appended.
let galleryPending = null;
let galleryEpoch = 0;
// The gallery's newest id as this epoch's grid last read it: its first page
// (loadGallery) or a head page joined to it (prependFinished), each
// `GalleryPage.newest_image_id`; null after a reset until that page lands.
// A catch-up for images up to it has nothing to fetch (prependFinished's
// `upTo`): the grid's own read had them.
let galleryReadHead = null;
// The CFG above which a negative prompt does anything: 1 on FLUX, where
// guidance_scale is a conditioning value baked into the model and only
// true_cfg_scale runs an uncond pass, 0 on Krea 2, which guides from 0 up. Not
// a control, so unlike the seeded defaults it follows the server all session.
let cfgThreshold = 1;
// FLUX.2 klein's pipeline takes no negative prompt at any CFG; the field greys
// out for the checkpoint rather than for the value.
let negativeSupported = true;
// Whether real CFG is a knob of its own (FLUX.1, where the CFG box is the
// distilled guidance value the model takes as an input) or the CFG box is real
// CFG already (Krea 2, klein). Decides which box the negative prompt follows,
// and whether the True CFG box is live at all.
let trueCfgSupported = false;
// Whether this checkpoint uses a flow-matching schedule to which Mu applies.
// SDXL accepts custom sigmas but is not flow matching, so argument presence is
// not enough to make this control safe.
let muSupported = true;
// Free space on the images volume, from the last status poll; null if unknown.
let diskFreeMb = null;
// The gallery ids this run will be conditioned on, in the order they were
// added - which is the order their tokens are concatenated in. Ids and not
// files: the server resolves them through the images table, so nothing here
// can name a path.
let referenceIds = [];
// Whether the loaded pipeline takes reference images at all (klein does,
// nothing else here), and whether this installation can apply an adapter
// (peft, and a base that is not pre-quantized). Both follow the server all
// session, like the CFG threshold.
let referenceSupported = false;
let loraSupported = false;
// The refine pass: whether the checkpoint has one (diffusers ships an
// image-to-image pipeline beside its own - FLUX.1, SDXL, Z-Image, Qwen-Image),
// following the server like the two above, and the record the Refine dialog
// is open on - null while it is closed. Only the dialog sends a pass: the
// panel's requests never carry a source.
let refineSupported = false;
let refineSource = null;
// The adapter a pass carries over from its record, {name, scale}, or null:
// shown in the dialog rather than editable there, since the adapter is part
// of how the picture was made.
let refineLora = null;
// What the scale buttons offer, and what the dialog opens at:
// backend/refine.py's DEFAULT_SCALE. Strength starts at the checkpoint's
// profile (`defaults.refine_strength`): what a strength does depends on the
// schedule it indexes into. REFINE_STRENGTH is the server's own fallback,
// DEFAULT_STRENGTH, for the moment before the first status lands.
const REFINE_SCALES = [1, 1.25, 1.5, 2];
const REFINE_SCALE = 1.5;
const REFINE_STRENGTH = 0.4;
let lorasLoaded = false;
// Whether the adapter list was fetched with the model loaded: the fit check
// answers from the checkpoint's configs before that and from the live
// denoiser after, so the list is fetched once more when the load lands.
let lorasLive = false;
// The LoRA tooltip as the page shipped it, put back when a refetch has
// nothing to say over it.
const loraTipDefault = els.loraTip.textContent;
// The Reference images tooltip for a checkpoint that takes none, and the
// prompt's placeholder for one that reads prose: what the page shipped.
const referenceTipDefault = els.referenceTip.textContent;
// The grid's Mu and LoRA weight axes' syntax help, as nodes (its examples are
// bold): put back where the axis applies again, after a reason stood in it.
const gridMuTipDefault = [...els.gridMuTip.childNodes];
const gridLoraTipDefault = [...els.gridLoraTip.childNodes];
const promptPlaceholderDefault = els.prompt.placeholder;
// The checkpoint's prompting guide: the pixel range its authors document
// (megapixels, [low, high], null until a status lands) for the size line's
// warning, and the example prompts behind the Examples button.
let sizeRange = null;
let sizeRangeWord = 'documented';
// Whose an "example" span's sizes are, as the size prose names them ("the
// author's reference sizes"); null for a range in writing.
let sizeRangeSource = null;
// Null means the checkpoint accepts any framing in its pixel range. Animagine
// publishes a finite table, so its guide names the aspect buttons too.
let sizeAspects = null;
let guideResolutions = null;
let examples = [];
let exampleNotes = {};
// The authors' template slots in those examples (`guide.slots`: Z-Anime's
// "[character]" and "[location]"), as RegExps, case aside.
let exampleSlots = [];
// Null for prose checkpoints. A tag checkpoint supplies its own finite,
// documented vocabulary; the browser never guesses a generic tag cloud.
let tagHelper = null;
let tagVocabularyEnabled = false;
let tagSuggestionTimer = null;
let tagValidationTimer = null;
let tagSuggestionEpoch = 0;
let tagValidationEpoch = 0;
let tagSuggestions = [];
let tagSuggestionIndex = -1;
let lastTagValidationResults = [];
// 'pending' (a lookup on its way), 'checked' or 'offline' (the index unreachable).
let lastTagValidationState = 'checked';
let lastTagValidationDetail = '';
let draggedTagIndex = null;
// The inline chip editor: at most one open, inserting before `tagInsertAt` or
// replacing the item at `tagEditAt`.
let tagInsertAt = null;
let tagEditAt = null;
// The pending lookup of the editor's suggestion list - the chip editor's, the
// Refine dialog's prompt's, the panel's negative box's, the Grid's Prompt
// variables box's or Swap tags' Find and Replace boxes', which share it
// (tag-lists.js, scheduleEditorSuggestions): never two at once, each asking only
// for the box with the focus, and the dialog being modal.
let tagEditorSuggestionTimer = null;
let tagEditorSuggestionEpoch = 0;
// A remembered adapter name waiting for the list it belongs to.
let pendingLora = '';
// Why this server applies no adapter at all - /api/loras' detail, which the
// LoRA badge shows - or null: the grid's LoRA weight axis quotes it.
let loraRefusal = null;

// Every size the page shows is binary and says so: the card's memory, the
// free disk, a download, a grid's PNGs. The arithmetic was always 1024's and
// the labels decimal's, so a first use's 4,856,283,677 bytes read "about
// 4.5 GB" where the Hub lists 4.86 GB. Labelled as computed (GiB, MiB), as
// nvidia-smi reads the card, rather than recomputed to a decimal gigabyte,
// in which a 16 GiB card is 17.1 GB.
const humanBytes = (n) => {
  let size = n;
  for (const unit of ['B', 'KiB', 'MiB', 'GiB']) {
    if (size < 1024 || unit === 'GiB') return `${size.toFixed(1)} ${unit}`;
    size /= 1024;
  }
  return `${size.toFixed(1)} GiB`;
};

// The strips the lightbox can walk: what this job produced, and what the
// gallery has paged in so far, both in the order they are displayed - and
// what this page's earlier jobs produced, newest first (the viewer's
// `#recent`), which outlives a gallery reset or a search.
let viewerRecords = [];
let galleryRecords = [];
let sessionRecords = [];
let lbList = [];
let lbIndex = -1;

// Contact sheet. `sheetAxes` is what the user picked; null means "work it out
// from the images", which is what happens on the first render of a new set.
let sheetMode = false;
let sheetAxes = { rows: null, cols: null, pins: {} };
let sheetRecords = [];

// ------------------------------------------------------------------ helpers

// No answer at all - the server stopped, or never started - rather than an
// answer that refuses: fetch's own words for it are "Failed to fetch", which
// named neither the app nor what to do. `offline` marks it, so the status poll
// can take the page into its offline state and clear the message once the
// server answers again.
const OFFLINE_MESSAGE = 'No answer from the AuraDream server — is it still running?';
// The topbar's words for that state, which the watched job's line, the
// topbar's mirror of it and the tab's title use too while its stream
// reconnects (job-stream.js): one phrase, not three.
const LOST_PHRASE = 'server not answering — retrying';
// The topbar's words, in the same place, for a server that asks for its
// passcode again (status.js, goSignedOut); Sign in is the button beside it.
const SIGNED_OUT_PHRASE = 'signed out';

// A read the page sends by itself on a timer - a retry after a failure, or
// a refresh a status poll asked for - carries this header, so the server
// never counts it as someone using AuraDream (backend/keep_awake.py's
// POLL_HEADER): an idle tab must not hold the PC awake or the model loaded.
// A read a press starts goes without it.
const POLL_HEADER = 'X-AuraDream-Poll';
function polledRead(options = {}) {
  const headers = new Headers(options.headers);
  headers.set(POLL_HEADER, '1');
  return { ...options, headers };
}

// The debounced previews (grid, comparison, Refine, Inpaint, Outpaint) are
// also asked again when a status poll sees the model load or unload - idle
// release's unload among them - and that POST /api/grid/preview is the
// page's own timer too. Each keeps a mark: a schedule a poll made sets it
// only while nothing else is pending, any other schedule clears it, and the
// send takes it (`polledIf`), so a preview someone's edit asked for always
// counts. The server accepts the header on that one advisory POST alone.
// A mark is a plain `{ pending: false, polled: false }` in its own script.
function markPreview(mark, polled) {
  if (!polled) mark.polled = false;
  else if (!mark.pending) mark.polled = true;
  mark.pending = true;
}
function takePreviewMark(mark) {
  const polled = mark.polled;
  mark.pending = false;
  mark.polled = false;
  return polled;
}
function polledIf(polled, options) { return polled ? polledRead(options) : options; }

// Every /api/ request carries the checkpoint revision the page last saw; the
// server alone decides which routes refuse a stale one, so a model-dependent
// route added there needs nothing here.
async function api(path, options, responseType = options?.responseType ?? 'json') {
  if (options && 'responseType' in options) {
    options = { ...options };
    delete options.responseType;
  }
  const revision = modelRevision;
  if (path.startsWith('/api/') && revision !== null) {
    const headers = new Headers(options?.headers);
    if (!headers.has('X-AuraDream-Model-Revision')) {
      headers.set('X-AuraDream-Model-Revision', String(revision));
    }
    options = { ...options, headers };
  }
  let res;
  try {
    res = await fetch(path, options);
  } catch (err) {
    // fetch's own network failure is a TypeError; anything else - an abort -
    // is not the server's silence.
    if (!(err instanceof TypeError)) throw err;
    throw Object.assign(new Error(OFFLINE_MESSAGE), { offline: true });
  }
  if (!res.ok) {
    let detail = res.statusText;
    let body = null;
    try { body = await res.json(); detail = body?.detail ?? detail; } catch { /* non-JSON body */ }
    // The status too, for a caller that tells "gone" from "refused" (a job
    // the server no longer knows is a 404), and the body for one that reads a
    // field beside `detail` (the bundle preview's missing `image_id`). And
    // the refusal's `code`, where the server gives one: what the page acts
    // on, never the sentence (the readers below).
    const code = typeof body?.code === 'string' ? body.code : null;
    // The passcode's gate (backend/passcode.py): this browser's session has
    // ended. Whatever was asked, the topbar says so; the caller still gets
    // the refusal, whose sentence says to reload and sign in.
    if (res.status === 401 && code === 'passcode_required') goSignedOut();
    throw Object.assign(new Error(readableDetail(detail)), { status: res.status, body, code });
  }
  const body = res.status === 204 ? null : responseType === 'blob' ? await res.blob() : await res.json();
  const cleanPath = path.split('?')[0];
  const ticketControl = /^\/api\/prompt\/(?:assist\/[^/]+\/status|(?:expand|assist)\/[^/]+\/stop)$/.test(cleanPath);
  const advisory = !ticketControl && /^\/api\/(?:prompt\/|tags\/|loras$|grid\/preview$|tiled-refine\/preview$|detailer\/preview$|swap-tags\/preview$|refine\/batch\/preview$|more-seeds\/preview$|png\/settings$|runs\/[^/]+(?:\/finish\/preview)?$)/.test(cleanPath);
  if (advisory && revision !== null && revision !== modelRevision) {
    throw Object.assign(new Error('The checkpoint changed while this request was running. Try again with the current checkpoint.'), { status: 409 });
  }
  return body;
}

// What the page does about a refusal is decided by its `code`
// (backend/refusal_codes.py), never by the server's sentence, which may be
// reworded: an error without the code is only shown.
// The image asked for is no longer in the gallery - deleted, or in the
// recycle bin (`imageBinned`, where the server says which).
function imageGone(err) {
  return err?.code === 'image_unknown' || err?.code === 'image_binned';
}
function imageBinned(err) {
  return err?.code === 'image_binned';
}
// The gallery ids a refusal names: a submission's sources and references.
function refusedIds(err) {
  const ids = err?.body?.ids;
  return Array.isArray(ids) ? ids.filter((id) => Number.isInteger(id)) : [];
}
// The request's adapter was refused: no such file, or not this checkpoint's.
function loraRefused(err) {
  return err?.code === 'lora_missing' || err?.code === 'lora_mismatch';
}
// A checkpoint delete's refusals (Models > On disk, model-storage.js;
// backend/refusal_codes.py's MODEL_DELETE_CODES). Something else has the
// server: the row's Delete is held until the next status says what.
function modelDeleteBusy(err) {
  return err?.code === 'model_delete_busy';
}
// The cache changed between the plan and the delete: read it, ask again.
function modelDeleteChanged(err) {
  return err?.code === 'model_cache_changed';
}
// No such entry has files on disk any more: the fold is read again.
function modelDeleteGone(err) {
  return err?.code === 'model_not_on_disk';
}
// A part the server cannot prove safe: the row's Delete is held, its title
// the server's sentence.
function modelDeleteHeldByServer(err) {
  return err?.code === 'model_delete_held';
}
// Not now, for a reason the sentence names: the selected (or saved) entry,
// a download still writing, a file open in another program.
function modelDeleteNotNow(err) {
  return err?.code === 'model_selected' || err?.code === 'model_downloading' || err?.code === 'model_files_in_use';
}

// A gallery bundle import, export, clear or backup holds every counted route
// while it runs (backend/bundles/manager.py's GalleryAdmission). A panel whose
// read was refused so says these words in place of its contents, and may
// leave a read with `afterGalleryMaintenance` for when the operation ends.
const GALLERY_MAINTENANCE_WORDS = 'A gallery bundle import, export, backup or clear is running';
function galleryMaintenance(err) {
  return err?.code === 'gallery_maintenance';
}
// The reads refused that way, by key, each asked once when bundles.js's
// status poll - the one that already watches bundle operations, never a new
// timer - sees none running. Each read is the page's own timer: it carries
// POLL_HEADER, so it never counts as someone using AuraDream.
const galleryMaintenanceReads = new Map();
function afterGalleryMaintenance(key, read) {
  galleryMaintenanceReads.set(key, read);
}
function galleryMaintenanceEnded() {
  const reads = [...galleryMaintenanceReads.values()];
  galleryMaintenanceReads.clear();
  for (const read of reads) void read();
}

// FastAPI's own 422s carry a list of {loc, msg, ctx, input} objects, which as
// JSON.stringify is a wall of braces in the error slot. Ours are plain strings.
// A model validator's message arrives behind pydantic's "Value error, ", which
// is the library talking, not the sentence it wraps.
function readableDetail(detail) {
  if (typeof detail === 'string') return detail;
  if (!Array.isArray(detail)) return JSON.stringify(detail);
  return detail
    .map((e) => {
      const field = (e.loc ?? []).filter((part) => part !== 'body').join('.');
      const msg = String(e.msg ?? '').replace(/^Value error, /, '');
      return field ? `${field}: ${msg}` : msg;
    })
    .join('; ');
}

// `note` styles the same slot as muted rather than red, for outcomes that are
// not failures - a cancelled run in particular. `slot` is where it is said:
// the panel's line under Generate, or the gallery's under its head
// (`els.galleryError`) for what a gallery control did - a click among the
// cards at QHD used to be answered 2,400 px away, in the other column. One
// slot per message: both are role=alert, and a message in two is heard twice.
// `offline` is a message about the server not answering - any that carries
// OFFLINE_MESSAGE, and those that say so in their own words - which the
// first status poll the server answers takes back (clearOffline): it used to
// stay up, red, long after the server was back.
// `panelErrorWrites` counts writes to the panel's line, for a press to tell
// whether it was answered there (pressGenerate); each write also takes the
// line back from the phone's place by Generate (#error.at-generate,
// sayAtGenerate in touch.js).
const offlineSlots = new Map();
let panelErrorWrites = 0;
function showError(message, note = false, {
  slot = els.error, mirror = true, offline = !!message?.includes(OFFLINE_MESSAGE),
} = {}) {
  if (slot === els.error) {
    panelErrorWrites++;
    slot.classList.remove('at-generate');
  }
  // Unhide *before* writing: the slot is role=alert, and text written into a
  // display:none node is never announced.
  slot.hidden = !message;
  slot.textContent = message || '';
  slot.classList.toggle('note', note);
  // A one-line slot (the gallery's) cuts a long message with an ellipsis
  // rather than growing; its whole text is the title.
  if (slot.classList.contains('one-line')) slot.title = message || '';
  // A new message is nobody's "Previous job:" (job-results.js, syncFinishLead).
  slot.classList.remove('previous');
  if (offline && message) offlineSlots.set(slot, message);
  else offlineSlots.delete(slot);
  if (!mirror) return;
  // The lightbox covers both slots; mirror into its own while it is up.
  const shown = els.lightbox.open;
  els.lbError.hidden = !(shown && message);
  els.lbError.textContent = shown ? message || '' : '';
  els.lbError.classList.toggle('note', note);
}

// The page's own `error` and `unhandledrejection` listener (app.js adds it
// first of all): an exception nothing caught used to be said only in the
// console, which a phone does not have - a press that threw looked like a
// press that did nothing. One line in the panel's slot (the gallery's on the
// phone's Gallery view, where the panel is not drawn), naming the error and
// where the browser says it came from; the same error again writes nothing
// (a handler that throws on every poll would hold the slot against every
// other message, and announce itself each time). It never throws itself and
// never calls preventDefault: the console and the smoke driver still hear
// the error.
const pageErrorsSaid = new Set();
function sayPageError(event) {
  try {
    const rejected = event.type === 'unhandledrejection';
    const thrown = rejected ? event.reason : event.error;
    // A window `error` with no error object is the browser's own notice (a
    // ResizeObserver loop), not anything the page threw.
    if (!rejected && thrown == null) return;
    const said = String(thrown?.message || thrown || (rejected ? 'a promise was rejected' : 'unknown error'));
    const at = String(thrown?.stack ?? '').match(/([\w.-]+\.js):(\d+)/)
      ?? (event.filename ? [null, String(event.filename).split('/').pop(), event.lineno] : null);
    const line = `Page error: ${said.slice(0, 200)}${at ? ` (${at[1]}:${at[2]})` : ''}.`
      + ' Reload the page if something has stopped working.';
    if (pageErrorsSaid.has(line)) return;
    pageErrorsSaid.add(line);
    // On the phone the line is said where the screen is: under the gallery's
    // head in the Gallery view, over the bars in Create (sayAtGenerate).
    if (isPhone() && phoneView === 'gallery') showError(line, false, { slot: els.galleryError });
    else { showError(line); sayAtGenerate(); }
  } catch { /* the reporter itself must never be the next page error */ }
}

// The server answers again: every message about it not answering goes, where
// it is still the one shown - the lightbox's copy of one included.
function clearOffline() {
  for (const [slot, message] of offlineSlots) {
    if (slot.textContent === message) showError('', false, { slot, mirror: false });
    if (els.lbError.textContent === message) { els.lbError.hidden = true; els.lbError.textContent = ''; }
  }
  offlineSlots.clear();
}
