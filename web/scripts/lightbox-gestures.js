// Lightbox wheel, pointer, touch pinch/swipe and double-click gesture handlers.
// Split out from lightbox.js; loaded right after it, before lightbox-compare.js.
// Declarations only; state.js has the shared-global load-order contract.
'use strict';

// Wheel: zoom about the pointer. Wired non-passive (app.js), or the page
// behind the dialog scrolls with it, and on the stage's parent, so the
// arrows' strips over its edges zoom too: on the stage alone they were a
// band each side the wheel scrolled the page behind the dialog.
function lbWheel(e) {
  e.preventDefault();
  zoomLightbox(Math.exp(-e.deltaY * 0.002), ...stagePoint(e), false);
}

// Drag to pan. A press that never moved is a click: on the stage beside the
// image, it closes the lightbox - but only at or below the fit size, where
// nothing is being panned and the stage is the backdrop it used to be. Zoomed
// in, the whole stage is a pan surface and only Escape or the cross close it.
// Where the press landed is read here, on the way down: once the stage has
// pointer capture, every later event's target is the stage, image or not. A
// press on the swipe's divider drags the divider instead.
let lbDrag = null;
// A press on an arrow, for the stage to know the second half of a
// double-click begun on one: the step can take the strip from under it - the
// next picture fills the width - and that press is still the arrow's, neither
// a close nor the double-click's 1:1. Half a second, Windows' default
// double-click time.
let lbArrowPress = -Infinity;
let lbAfterArrow = false;
function lbArrowDown(e) { lbArrowPress = e.timeStamp; }

// A finger (styles/touch.css gives the stage `touch-action: none` on a
// coarse pointer, so the page neither scrolls nor zooms under it): two pinch
// the picture about their midpoint and pan it as they move together; one,
// zoomed in, pans as a mouse's drag does; one at or below fit is a swipe -
// sideways to the next or previous image, down to close - with the picture
// following it until it lets go; after a pinch, the finger left down pans. A
// tap is the mouse's click (beside the picture at fit it closes), and a
// second tap within 300 ms on the picture is its double-click, 1:1 there or
// back to fit.
const lbTouches = new Map();
let lbPinch = null;
let lbSwipe = null;
let lbLastTap = { time: -Infinity, x: 0, y: 0 };
let lbTouchDouble = -Infinity;
const SWIPE_STEP = 50, SWIPE_CLOSE = 90;

function lbPinchState() {
  const [a, b] = [...lbTouches.values()];
  const mid = { clientX: (a.x + b.x) / 2, clientY: (a.y + b.y) / 2 };
  return { dist: Math.hypot(a.x - b.x, a.y - b.y), mid, at: stagePoint(mid) };
}

function lbTouchDown(e) {
  clearTimeout(lbCloseTimer);
  lbTouches.set(e.pointerId, { x: e.clientX, y: e.clientY });
  capturePointer(els.lbStage, e.pointerId);
  if (lbTouches.size === 2) {
    lbDrag = null;
    lbSwipe = null;
    translateLightboxImage('');
    lbPinch = lbPinchState();
    return;
  }
  if (lbTouches.size > 2) return;
  lbAfterArrow = false;
  lbDrag = { x: e.clientX, y: e.clientY, moved: false, onStage: e.target === els.lbStage, split: e.target === els.lbSplit };
  lbSwipe = !lbDrag.split && lbView.scale <= 1 ? { x: e.clientX, y: e.clientY, dx: 0, dy: 0 } : null;
}

function lbTouchMove(e) {
  const touch = lbTouches.get(e.pointerId);
  if (!touch) return;
  touch.x = e.clientX; touch.y = e.clientY;
  if (lbPinch && lbTouches.size === 2) {
    const now = lbPinchState();
    lbView.x += now.at[0] - lbPinch.at[0];
    lbView.y += now.at[1] - lbPinch.at[1];
    zoomLightbox(lbPinch.dist ? now.dist / lbPinch.dist : 1, ...now.at, false);
    lbPinch = lbPinchState();
    return;
  }
  if (!lbSwipe) { lbDragMove(e); return; }
  const dx = e.clientX - lbSwipe.x, dy = e.clientY - lbSwipe.y;
  if (!lbDrag.moved && Math.hypot(dx, dy) < 8) return;
  lbDrag.moved = true;
  lbSwipe.dx = dx; lbSwipe.dy = dy;
  // Sideways follows the finger; down only, and only as a close would.
  const across = Math.abs(dx) >= Math.abs(dy);
  translateLightboxImage(across ? `${dx}px 0` : `0 ${Math.max(0, dy)}px`);
}

function lbTouchUp(e) {
  lbTouches.delete(e.pointerId);
  if (lbPinch) {
    if (lbTouches.size < 2) {
      lbPinch = null;
      // Announce the final zoom once the two-finger pinch ends, even when
      // fingers lift one at a time (2 -> 1 -> 0).
      sayZoom();
    }
    // The finger still down pans on, as a photo viewer's does - a drag that
    // has moved already, so its lift is no tap.
    if (lbTouches.size === 1) {
      const [rest] = lbTouches.values();
      lbDrag = { x: rest.x, y: rest.y, moved: true, onStage: false, split: false };
    }
    if (!lbTouches.size) { lbDrag = null; els.lbStage.classList.remove('dragging'); }
    return;
  }
  const swipe = lbSwipe;
  lbSwipe = null;
  translateLightboxImage('');
  if (swipe && lbDrag?.moved) {
    lbDrag = null;
    const { dx, dy } = swipe;
    if (Math.abs(dx) >= SWIPE_STEP && Math.abs(dx) > Math.abs(dy) * 1.3) void stepLightbox(dx < 0 ? 1 : -1);
    else if (dy >= SWIPE_CLOSE && dy > Math.abs(dx) * 1.3) dismissLightbox();
    // Up, on the phone's viewer: its facts as a sheet (phone-viewer.js).
    else if (isPhone() && -dy >= SWIPE_CLOSE && -dy > Math.abs(dx) * 1.3) setPhoneFacts(true);
    return;
  }
  // A tap: a second on the picture soon after the first is a double-click.
  const drag = lbDrag;
  if (drag && !drag.moved && !drag.split) {
    const quick = e.timeStamp - lbLastTap.time < 300 && Math.hypot(e.clientX - lbLastTap.x, e.clientY - lbLastTap.y) < 30;
    if (quick && (onPicture(e) || lbView.scale !== 1)) {
      lbDrag = null;
      lbLastTap = { time: -Infinity, x: 0, y: 0 };
      if (lbView.scale !== 1) zoomFit(); else zoomOneToOne(...stagePoint(e));
      // The browser's own dblclick for the same two taps follows: not again.
      lbTouchDouble = e.timeStamp;
      return;
    }
    lbLastTap = { time: e.timeStamp, x: e.clientX, y: e.clientY };
  }
  lbPointerUp();
}

// A long press on the picture opened the image's menu (context-menu.js):
// this finger is the menu's now, so its lift is no tap and its moves no
// swipe or pan.
function lbForgetPress() {
  lbDrag = null;
  lbSwipe = null;
  translateLightboxImage('');
  els.lbStage.classList.remove('dragging');
}

function lbTouchCancel(e) {
  lbTouches.delete(e.pointerId);
  lbPinch = null; lbSwipe = null;
  translateLightboxImage('');
  lbPointerCancel();
}

function lbPointerDown(e) {
  if (e.pointerType === 'touch') { lbTouchDown(e); return; }
  if (e.button !== 0) return;
  clearTimeout(lbCloseTimer);
  lbAfterArrow = e.timeStamp - lbArrowPress < 500;
  lbDrag = { x: e.clientX, y: e.clientY, moved: false, onStage: e.target === els.lbStage, split: e.target === els.lbSplit };
  capturePointer(els.lbStage, e.pointerId);
}

function lbPointerMove(e) {
  if (e.pointerType === 'touch' && lbTouches.has(e.pointerId)) { lbTouchMove(e); return; }
  lbDragMove(e);
}

function lbDragMove(e) {
  if (!lbDrag) return;
  if (lbDrag.split) { lbDrag.moved = true; moveSplit(e.clientX); return; }
  const dx = e.clientX - lbDrag.x, dy = e.clientY - lbDrag.y;
  if (!lbDrag.moved && Math.hypot(dx, dy) < 4) return;  // a jittery click is a click
  lbDrag.moved = true;
  els.lbStage.classList.add('dragging');
  lbView.x += dx; lbView.y += dy;
  lbDrag.x = e.clientX; lbDrag.y = e.clientY;
  layoutLightbox();
}

function lbPointerUp(e) {
  if (e?.pointerType === 'touch' && lbTouches.has(e.pointerId)) { lbTouchUp(e); return; }
  const drag = lbDrag;
  lbDrag = null;
  els.lbStage.classList.remove('dragging');
  // On the phone's viewer a tap anywhere on the picture or beside it shows
  // or hides its bars, or lowers its facts (phone-viewer.js), never closes:
  // the picture is the whole screen. After a double tap's wait, which the
  // second tap's press clears (lbTouchDown).
  if (isPhone() && drag && !drag.moved && !drag.split) {
    lbCloseTimer = setTimeout(phoneViewerTap, 300);
    return;
  }
  if (!drag || drag.moved || drag.split || !drag.onStage || lbAfterArrow || lbView.scale > 1) return;
  if (lbView.scale === 1) dismissLightbox();
  else lbCloseTimer = setTimeout(dismissLightbox, 400);
}

function lbPointerCancel(e) {
  if (e?.pointerType === 'touch' && lbTouches.has(e.pointerId)) { lbTouchCancel(e); return; }
  lbDrag = null; els.lbStage.classList.remove('dragging'); }

// Double-click: 1:1 about the point on the picture, or back to fit from any
// other scale, 1:1 below fit included. On the stage, not the image: the click
// events come out of the captured pointer, so they are the stage's too, and
// the picture is found by hit-testing the point instead. Beside the picture
// at fit the first click already closed.
function lbDoubleClick(e) {
  clearTimeout(lbCloseTimer);
  if (e.timeStamp - lbTouchDouble < 500) return;
  if (lbAfterArrow) return;
  if (lbView.scale !== 1) { zoomFit(); return; }
  if (onPicture(e)) zoomOneToOne(...stagePoint(e));
}
