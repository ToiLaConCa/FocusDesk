/**
 * FocusDeskFlashcard - Pointer drag (both axes, grab-point tilt, spring physics),
 * tap-to-flip, velocity/distance throw, half-stage tinting, and long-text vertical scroll.
 */
(function (root) {
  "use strict";

  const MOVE_SLOP = 8;
  const HOME = { x: 0, y: 0, r: 0 };
  const { calm, spring } = root.FocusDeskMotion;
  let activeCleanup = null;

  function detach() {
    if (typeof activeCleanup === "function") {
      activeCleanup();
      activeCleanup = null;
    }
  }

  function attach(options) {
    detach();
    if (!options || !options.wrap || !options.card) return;

    const wrap = options.wrap;
    const card = options.card;
    const leftHalf = options.leftHalf || null;
    const rightHalf = options.rightHalf || null;
    const onFlip = typeof options.onFlip === "function" ? options.onFlip : function () {};
    const onSwipeStart = typeof options.onSwipeStart === "function" ? options.onSwipeStart : function () {};
    const onSwipe = typeof options.onSwipe === "function" ? options.onSwipe : function () {};
    const onBlockedSwipe = typeof options.onBlockedSwipe === "function" ? options.onBlockedSwipe : function () {};
    const onCancel = typeof options.onCancel === "function" ? options.onCancel : function () {};
    const canSwipe = typeof options.canSwipe === "function" ? options.canSwipe : function () { return true; };
    const beforeSwipe = typeof options.beforeSwipe === "function" ? options.beforeSwipe : null;
    const isLocked = typeof options.isLocked === "function" ? options.isLocked : function () { return false; };

    let activePointerId = null;
    let drag = null;
    let hist = [];
    let mode = "idle"; // "idle" | "pending" | "drag" | "scroll"
    let checking = false;
    let destroyed = false;
    let committed = false;
    let finished = false;
    let suppressClickUntil = 0;
    let textScrolls = false;
    let exitTimer = null;

    // Without a transform the text is sharp.
    function atHome() {
      wrap.style.transform = "";
      wrap.style.willChange = "";
    }

    if (calm()) {
      wrap._pos = { ...HOME };
      wrap.style.transform = "";
    } else {
      wrap._pos = { x: 0, y: 40, r: 0 };
      spring(wrap, wrap._pos, HOME, { onRest: atHome });
    }

    function getActiveScrollBox() {
      const selector = card.classList.contains("flipped")
        ? ".flashcard-face.back .fc-face-center"
        : ".flashcard-face.front .fc-face-center";
      return card.querySelector(selector);
    }

    function hasVerticalOverflow() {
      const box = getActiveScrollBox();
      return Boolean(box && box.scrollHeight > box.clientHeight + 1);
    }

    function isFingerOnOverflowingText(e) {
      if (e.pointerType === "mouse" || !hasVerticalOverflow()) return false;
      const box = getActiveScrollBox();
      return Boolean(box && e.target instanceof Node && box.contains(e.target));
    }

    function syncScrollPolicy() {
      wrap.classList.toggle("allow-pan-y", hasVerticalOverflow());
    }

    function tint(x) {
      if (leftHalf) {
        leftHalf.style.opacity = (0.12 + Math.min(0.88, Math.max(0, -x) / 140)).toFixed(3);
      }
      if (rightHalf) {
        rightHalf.style.opacity = (0.12 + Math.min(0.88, Math.max(0, x) / 140)).toFixed(3);
      }
    }

    function resetPosition(animate) {
      const reduced = calm();
      wrap.classList.remove("is-dragging");
      tint(0);
      if (!animate || reduced) {
        cancelAnimationFrame(wrap._raf);
        wrap._pos = { ...HOME };
        wrap.style.transform = "";
        wrap.style.opacity = "";
        wrap.style.willChange = "";
        return;
      }
      spring(wrap, wrap._pos, HOME, { pull: 0.18, damp: 0.72, onRest: atHome });
    }

    function performSwipeCommit(dir, releaseY) {
      if (destroyed || committed || isLocked() || !canSwipe()) return;
      committed = true;
      onSwipeStart(dir);

      const side = dir === "right" ? 1 : -1;
      const reduced = calm();
      wrap.classList.remove("is-dragging");

      if (reduced) {
        tint(0);
        wrap.style.opacity = "0";
        finished = true;
        onSwipe(dir);
        return;
      }

      tint(side * 140);
      wrap.classList.add("is-exiting");
      spring(
        wrap,
        wrap._pos,
        { x: side * window.innerWidth, y: releaseY, r: side * 35 },
        { pull: 0.07, damp: 0.78 }
      );
      exitTimer = setTimeout(() => {
        exitTimer = null;
        tint(0);
        finished = true;
        onSwipe(dir);
      }, 330);
    }

    function commitSwipe(dir, releaseY) {
      if (checking || committed || isLocked() || !canSwipe()) return;
      if (beforeSwipe) {
        const gate = beforeSwipe(dir);
        if (gate && typeof gate.then === "function") {
          checking = true;
          gate
            .then((allowed) => {
              checking = false;
              if (destroyed) return;
              if (!allowed) {
                resetPosition(true);
                return;
              }
              performSwipeCommit(dir, releaseY);
            })
            .catch(() => {
              checking = false;
              if (!destroyed) resetPosition(true);
            });
          return;
        }
        if (!gate) {
          resetPosition(true);
          return;
        }
      }
      performSwipeCommit(dir, releaseY);
    }

    function onPointerDown(e) {
      if (checking || committed || isLocked()) return;
      if (e.pointerType === "mouse" && e.button !== 0) return;
      if (activePointerId !== null) return;

      cancelAnimationFrame(wrap._raf);
      const pos = wrap._pos;
      const rect = wrap.getBoundingClientRect();
      const topSign = e.clientY - rect.top < rect.height / 2 ? 1 : -1;

      activePointerId = e.pointerId;
      drag = { x: e.clientX - pos.x, y: e.clientY - pos.y, ox: e.clientX, oy: e.clientY, top: topSign };
      hist = [];
      textScrolls = isFingerOnOverflowingText(e);
      mode = "pending";

      if (!textScrolls && typeof card.setPointerCapture === "function") {
        try {
          card.setPointerCapture(e.pointerId);
        } catch (_) {}
      }
    }

    function onPointerMove(e) {
      if (e.pointerId !== activePointerId || committed || !drag) return;
      const rawDx = e.clientX - drag.ox;
      const rawDy = e.clientY - drag.oy;

      if (mode === "pending") {
        if (Math.hypot(rawDx, rawDy) < MOVE_SLOP) return;
        if (textScrolls && Math.abs(rawDy) > Math.abs(rawDx) * 1.1) {
          mode = "scroll";
          return;
        }
        mode = "drag";
        wrap.classList.add("is-dragging");
        wrap.style.willChange = "transform, opacity";
        if (textScrolls && typeof card.setPointerCapture === "function") {
          try {
            card.setPointerCapture(e.pointerId);
          } catch (_) {}
        }
      }

      if (mode === "drag") {
        if (e.cancelable) e.preventDefault();
        const x = e.clientX - drag.x;
        const y = e.clientY - drag.y;
        const reduced = calm();
        const r = reduced ? 0 : (x / 14) * drag.top;
        wrap._pos = { x, y, r };
        wrap.style.transform = reduced
          ? `translate(${x}px,${y}px)`
          : `translate(${x}px,${y}px) rotate(${r}deg)`;
        hist.push([e.clientX, performance.now()]);
        if (hist.length > 5) hist.shift();
        tint(x);
      }
    }

    function onPointerUp(e) {
      if (e.pointerId !== activePointerId) return;
      const prevMode = mode;
      const moved = drag ? Math.hypot(e.clientX - drag.ox, e.clientY - drag.oy) : 0;
      const pos = wrap._pos;
      const x = pos.x;
      const y = pos.y;
      const h = hist[0];
      const vx = h ? (e.clientX - h[0]) / (performance.now() - h[1] || 1) : 0;

      activePointerId = null;
      drag = null;
      mode = "idle";

      if (prevMode !== "pending" || moved >= MOVE_SLOP) suppressClickUntil = Date.now() + 400;
      if (prevMode !== "drag") {
        resetPosition(true); // Touched while it was still coming in: go on from there.
        return;
      }

      if (checking || committed || isLocked()) return;
      const side = Math.abs(vx) > 0.6 ? Math.sign(vx) : Math.abs(x) > 100 ? Math.sign(x) : 0;
      tint(0);
      if (!side || !canSwipe()) {
        if (side && !canSwipe()) onBlockedSwipe();
        resetPosition(true);
        return;
      }
      commitSwipe(side < 0 ? "left" : "right", y + y * 1.5);
    }

    function onPointerCancel(e) {
      if (e.pointerId !== activePointerId) return;
      activePointerId = null;
      drag = null;
      mode = "idle";
      if (!committed) resetPosition(false);
    }

    function onClick() {
      if (checking || committed || isLocked()) return;
      if (Date.now() < suppressClickUntil) {
        suppressClickUntil = 0;
        return;
      }
      onFlip();
      syncScrollPolicy();
    }

    function onKeyDown(e) {
      if (checking || committed || isLocked()) return;
      if (!card.isConnected) return;
      const studyModal = document.getElementById("studyModal");
      if (studyModal && studyModal.classList.contains("hidden")) return;
      if (
        e.target !== card &&
        e.target instanceof Element &&
        e.target.closest("button, a, input, textarea, select, [role='dialog']:not(#studyModal)")
      ) {
        return;
      }
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        onFlip();
        syncScrollPolicy();
      } else if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        e.preventDefault();
        if (!canSwipe()) {
          onBlockedSwipe();
          return;
        }
        commitSwipe(e.key === "ArrowRight" ? "right" : "left", 0);
      }
    }

    syncScrollPolicy();
    card.addEventListener("pointerdown", onPointerDown);
    window.addEventListener("pointermove", onPointerMove, { passive: false });
    window.addEventListener("pointerup", onPointerUp);
    window.addEventListener("pointercancel", onPointerCancel);
    card.addEventListener("click", onClick);
    document.addEventListener("keydown", onKeyDown);

    activeCleanup = function cleanup() {
      destroyed = true;
      checking = false;
      const pendingExit = committed && !finished;
      if (exitTimer) {
        clearTimeout(exitTimer);
        exitTimer = null;
      }
      cancelAnimationFrame(wrap._raf);
      tint(0);
      committed = false;
      activePointerId = null;
      drag = null;
      mode = "idle";
      card.removeEventListener("pointerdown", onPointerDown);
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerup", onPointerUp);
      window.removeEventListener("pointercancel", onPointerCancel);
      card.removeEventListener("click", onClick);
      document.removeEventListener("keydown", onKeyDown);
      if (pendingExit) onCancel();
    };
  }

  root.FocusDeskFlashcard = {
    attach: attach,
    detach: detach,
  };
})(typeof globalThis !== "undefined" ? globalThis : window);
