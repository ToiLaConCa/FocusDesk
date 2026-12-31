/**
 * FocusDeskMotion - Shared movement (docs/UI_MOTION.md). Changes transform and opacity only.
 */
(function (root) {
  "use strict";

  const EASE = "cubic-bezier(0.16, 1, 0.3, 1)";
  const POP = "cubic-bezier(0.175, 0.885, 0.32, 1.275)";
  const calmQuery = window.matchMedia("(prefers-reduced-motion: reduce)");

  /** The person asked the system for less movement. */
  function calm() {
    return calmQuery.matches;
  }

  /**
   * Moves el from {x, y, r} to {x, y, r} like a spring; a new call replaces the one under way.
   * el._pos is where it is now. onRest runs when it stands still, not when it was replaced.
   */
  function spring(el, from, to, { pull = 0.16, damp = 0.74, onRest } = {}) {
    const pos = { ...from };
    const speed = { x: 0, y: 0, r: 0 };
    cancelAnimationFrame(el._raf);
    (function step() {
      let rest = true;
      for (const axis of ["x", "y", "r"]) {
        speed[axis] = (speed[axis] + (to[axis] - pos[axis]) * pull) * damp;
        pos[axis] += speed[axis];
        if (Math.abs(speed[axis]) > 0.05 || Math.abs(to[axis] - pos[axis]) > 0.3) rest = false;
      }
      el._pos = pos;
      el.style.transform = `translate(${pos.x}px,${pos.y}px) rotate(${pos.r}deg)`;
      if (!rest) el._raf = requestAnimationFrame(step);
      else if (onRest) onRest();
    })();
  }

  /** Staggered WAAPI entrance; transform and opacity only. */
  function go(els, from, dur, gap, delay = 0, ease = EASE) {
    if (calm() || !els) return;
    const list = Array.from(els);
    for (let i = 0; i < list.length; i++) {
      const el = list[i];
      if (el && typeof el.animate === "function") {
        el.animate([from, {}], {
          duration: dur,
          delay: delay + i * gap,
          easing: ease,
          fill: "backwards",
        });
      }
    }
  }

  /** Counts the number in el up from 0 over 600ms, with its "%" if it has one. What the page writes into el meanwhile is where it ends. */
  function count(el, delay = 0) {
    if (calm() || !el) return;
    const last = el._counter;
    if (last && last.parentNode === el) el.textContent = last.value; // a count is under way: its end, not the number passing by
    cancelAnimationFrame(el._countRaf);
    // The passing number is an element of its own: when it is gone, the page wrote something else, whatever that says.
    const counter = (el._counter = document.createElement("data"));
    const t0 = performance.now() + delay;
    (function tick(t) {
      if (counter.parentNode !== el) counter.value = el.textContent;
      const [, end, unit] = /^(\d+)(%?)$/.exec(counter.value) || [];
      const k = Math.min(1, Math.max(0, (t - t0) / 600));
      if (!end || k === 1) {
        el.textContent = counter.value;
        return;
      }
      counter.textContent = `${Math.round(end * (1 - (1 - k) ** 3))}${unit}`;
      if (counter.parentNode !== el) el.replaceChildren(counter);
      el._countRaf = requestAnimationFrame(tick);
    })(performance.now());
  }

  /** Counts an integer up to `end` over `dur` ms, or sets it immediately when reduced motion is on. */
  function countInt(el, end, delay = 0, dur = 600) {
    if (!el) return;
    const target = Math.max(0, Math.round(Number(end) || 0));
    cancelAnimationFrame(el._countRaf);
    if (calm() || target === 0) {
      el.textContent = String(target);
      return;
    }
    el.textContent = "0";
    const t0 = performance.now() + delay;
    (function tick(t) {
      const k = Math.min(1, Math.max(0, (t - t0) / dur));
      el.textContent = String(Math.round(target * k));
      if (k < 1) el._countRaf = requestAnimationFrame(tick);
    })(performance.now());
  }

  /** The heatmap cells of the two brightest levels flare once, from the oldest week to today. */
  function flare(cells, { delay = 450, step = 14 } = {}) {
    if (calm()) return;
    const waiting = Array.from(cells, (cell, i) => [cell, delay + Math.floor(i / 7) * step]).filter(([cell]) => cell.matches(".l3, .l4"));
    const start = performance.now();
    (function sweep() {
      while (waiting.length && waiting[0][1] <= performance.now() - start) {
        // The flame over the cell grows, not the cell: a scaled cell makes the browser lift every cell after it (130 ms a frame at CPU 4x).
        waiting.shift()[0].animate(
          [{ opacity: 0, transform: "scale(1)" }, { opacity: 1, transform: "scale(1.45)", offset: 0.25 }, { opacity: 0, transform: "scale(1)" }],
          { duration: 650, easing: "ease-out", pseudoElement: "::after" }
        );
      }
      if (waiting.length && waiting[0][0].isConnected) requestAnimationFrame(sweep);
    })();
  }

  /** Bars of several parts lying on each other: the parts of one bar grow together, the bars one after the other. */
  function growBars(bars, dur, gap, delay = 0) {
    Array.from(bars).forEach((bar, i) => go(bar.children, { transform: "scaleX(0)" }, dur, 0, delay + i * gap));
  }

  function radarIn(container) {
    const scope = container || document;
    const polys = scope.querySelectorAll("#progressRadar polygon:last-of-type");
    go(polys, { transform: "scale(0)", opacity: 0 }, 450, 0, 0, POP);
  }

  function enterHome(container) {
    if (calm() || !container) return;
    go(container.querySelectorAll(".subject-tile, .add-tile"), { opacity: 0, transform: "translateY(18px)" }, 300, 60);
    const bars = container.querySelectorAll(".tile-bar i");
    bars.forEach((b) => {
      b.style.transformOrigin = "left";
    });
    go(bars, { transform: "scaleX(0)" }, 600, 70, 200);
  }

  /** What stands around the tiles of Home; not at the start of the app, where it is on show before the tiles are known. */
  function enterHomeSide(page) {
    go(page.querySelectorAll(".home-sidebar .box"), { opacity: 0, transform: "translateX(-26px)" }, 300, 80);
    go(page.querySelectorAll(".home-tools > *"), { opacity: 0, transform: "translateY(-12px)" }, 260, 60);
    go(page.querySelectorAll("#homeExpBarFill"), { transform: "scaleX(0)" }, 800, 0, 260);
    count(page.querySelector("#sidebarStreakCount"), 120);
  }

  /** What stands beside the rail: it is known before the rail is, except the days left to the boss. */
  function enterPathSide(page) {
    go(page.querySelectorAll(".rail-aside-left .rail-box"), { opacity: 0, transform: "translateX(-40px)" }, 280, 60);
    go(page.querySelectorAll(".rail-aside-right .rail-box"), { opacity: 0, transform: "translateX(40px)" }, 280, 60, 180);
    go(page.querySelectorAll("#railExpBarFill"), { transform: "scaleX(0)" }, 700, 0, 200);
    count(page.querySelector("#pathStreakCount"), 240);
  }

  /** The stations pop up one after the other, and the days left to the boss count up. The first `late` ms of it are over. */
  function enterRail(page, late) {
    go(page.querySelectorAll(".rail-node"), { transform: "scale(0)" }, 260, 45, -late, POP);
    if (!late) count(page.querySelector("#railCountNum"), 180);
  }

  function enterProgress(container) {
    if (calm() || !container) return;
    count(container.querySelector("#progressStreakDays"), 80);
    go(
      container.querySelectorAll(".stats-hero, .stats-cols h3, .stats-chips, .stats-wrong"),
      { opacity: 0, transform: "translateY(10px)" },
      260,
      35
    );
    go(container.querySelectorAll(".stats-segs i"), { opacity: 0, transform: "scale(0.3)" }, 260, 40, 120, POP);
    go(container.querySelectorAll("#subjectProgressList .stats-row"), { opacity: 0, transform: "translateX(-24px)" }, 300, 90, 100);
    growBars(container.querySelectorAll("#subjectProgressList .stats-bar"), 700, 90, 220);
    growBars(container.querySelectorAll("#progressRadarWrap .stats-chap-bar"), 550, 60, 180);
    container.querySelectorAll("#subjectProgressList .stats-pct-num").forEach((el, i) => count(el, 220 + i * 90));
    const dueBars = container.querySelectorAll("#progressDue7d i");
    dueBars.forEach((i) => {
      i.style.transformOrigin = "bottom";
    });
    go(dueBars, { transform: "scaleY(0)" }, 450, 50, 250, POP);
    radarIn(container);
  }

  function enterHeatmap(heatmap) {
    go([heatmap], { opacity: 0, transform: "translateY(12px)" }, 300, 0, 200);
    flare(heatmap.children);
  }

  root.FocusDeskMotion = { calm, spring, go, count, countInt, flare, growBars, radarIn, enterHome, enterHomeSide, enterPathSide, enterRail, enterProgress, enterHeatmap };
})(window);
