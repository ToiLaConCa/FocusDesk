/**
 * FocusDeskFlame - Animated SVG streak flame (docs/design/focusdesk-mau.html).
 * Colour levels at 0, 1, 3, 7, 14, 30 days; burst on level up, page open, and tap.
 * Loops pause when tab is hidden, flame is off screen, or reduced motion is preferred.
 */
(function (root) {
  "use strict";

  const LEVELS = [
    [0, "#5b6072", "#787e92", "0px"],
    [1, "#ffd666", "#fff0b0", "4px"],
    [3, "#ffa552", "#ffd666", "7px"],
    [7, "#ff7a2f", "#ffc04d", "10px"],
    [14, "#f4502a", "#ff9b3d", "13px"],
    [30, "#d81f45", "#ff6a3d", "17px"],
  ];

  const FLAME_OUT_PATH =
    "M33 4C36 18 54 24 54 45C54 59 44 68 32 68C19 68 10 59 10 47C10 39 15 33 20 29C21 35 24 37 27 37C25 25 28 13 33 4Z";
  const FLAME_IN_PATH =
    "M32 30C35 40 45 43 45 53C45 61 39 65 32 65C24 65 19 61 19 54C19 48 24 45 25 40C28 44 30 43 32 30Z";

  const FACES = {
    calm: ["M25 46v4M39 46v4", "M24 56q8 7 16 0"],
    write: ["M24 44v4M38 44v4", "M27 57q5 5 10-1"],
    oops: [
      "M22.500 46.500a2.700 3.300 0 1 0 5.400 0a2.700 3.300 0 1 0-5.400 0M36.500 46.500a2.700 3.300 0 1 0 5.400 0a2.700 3.300 0 1 0-5.400 0",
      "M28 59h8",
    ],
    happy: ["M22 49q3-6 6 0M36 49q3-6 6 0", "M23 55q9 13 18 0Z"],
  };

  function figure() {
    return (
      '<g transform="translate(29 -16) scale(2.680)" stroke="#1c120a" stroke-width="2.300">' +
      '<g class="cb-sway">' +
      `<path fill="#ff7d26" d="${FLAME_OUT_PATH}"/>` +
      '<path fill="#ffa63a" stroke="none" d="M33 15C36 27 50 32 50 47C50 58 42 65 32 65C21 65 14 58 14 48C14 43 16 39 19 36C21 40 25 42 29 41C28 32 30 23 33 15Z"/>' +
      '<path fill="#ffd666" stroke="none" d="M32 31C35 40 46 43 46 53C46 61 39 65 32 65C24 65 18 61 18 54C18 48 24 45 25 41C28 44 30 43 32 31Z"/>' +
      '<g class="cb-face"><path class="cb-mouth"/><path class="cb-eyes" stroke-width="2.700"/></g>' +
      "</g>" +
      "</g>"
    );
  }

  function setFace(el, face) {
    if (!el) return;
    const spec = FACES[face];
    if (!spec) return;
    const eyes = el.querySelector(".cb-eyes");
    const mouth = el.querySelector(".cb-mouth");
    if (eyes) {
      eyes.setAttribute("d", spec[0]);
      eyes.setAttribute("fill", face === "oops" ? "#1c120a" : "none");
    }
    if (mouth) {
      mouth.setAttribute("d", spec[1]);
      mouth.setAttribute("fill", face === "happy" ? "#6b1d14" : "none");
    }
  }

  const SVG_HTML =
    '<svg viewBox="0 0 64 72" fill="none" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    `<path class="out" d="${FLAME_OUT_PATH}"/>` +
    `<path class="in" stroke="none" d="${FLAME_IN_PATH}"/>` +
    '<g class="face"><path class="eyes" d="M22 49h6M36 49h6"/><path class="mouth" d="M27 59q5-3 10 0"/></g>' +
    '<circle class="sp a" cx="14" cy="24" r="2.2" stroke="none"/><circle class="sp b" cx="50" cy="20" r="1.8" stroke="none"/>' +
    "</svg>";

  function svg({ eyes = "M22 49h6M36 49h6", mouth = "M29 58q3 3 6 0", cls = "" } = {}) {
    const classAttr = cls ? ` class="${String(cls).replace(/"/g, "&quot;")}"` : "";
    const eyesAttr = String(eyes).replace(/"/g, "&quot;");
    const mouthAttr = String(mouth).replace(/"/g, "&quot;");
    return (
      `<svg${classAttr} viewBox="0 0 64 72" aria-hidden="true">` +
      `<path class="flame-out" d="${FLAME_OUT_PATH}"/>` +
      `<path class="flame-in" d="${FLAME_IN_PATH}"/>` +
      `<path class="eyes" d="${eyesAttr}"/>` +
      `<path class="mouth" d="${mouthAttr}"/>` +
      `</svg>`
    );
  }

  let prevRank = null;
  let observer = null;
  let observedBtn = null;
  let inView = true;
  let watchersBound = false;

  function isCalm() {
    return Boolean(root.FocusDeskMotion && root.FocusDeskMotion.calm());
  }

  function levelFor(days) {
    const n = Math.max(0, Number(days) || 0);
    let rank = 0;
    let found = LEVELS[0];
    for (let i = 0; i < LEVELS.length; i++) {
      if (n >= LEVELS[i][0]) {
        found = LEVELS[i];
        rank = i;
      }
    }
    return { outer: found[1], inner: found[2], glow: found[3], rank };
  }

  function syncPause(btn) {
    if (!btn) return;
    const page = btn.closest(".page");
    const pageActive = !page || page.classList.contains("active");
    const paused = document.hidden || !inView || !pageActive || isCalm();
    btn.classList.toggle("fire-paused", paused);
  }

  function bindWatchers(btn) {
    if (observedBtn !== btn) {
      if (observer) observer.disconnect();
      observedBtn = btn;
      inView = true;
      if (typeof IntersectionObserver === "function" && btn) {
        observer = new IntersectionObserver(
          (entries) => {
            for (const entry of entries) {
              inView = entry.isIntersecting;
            }
            syncPause(observedBtn);
          },
          { threshold: 0.05 }
        );
        observer.observe(btn);
      }
    }
    if (watchersBound) return;
    watchersBound = true;
    document.addEventListener("visibilitychange", () => syncPause(observedBtn));
    const mql = root.matchMedia ? root.matchMedia("(prefers-reduced-motion: reduce)") : null;
    if (mql) {
      const onChange = () => syncPause(observedBtn);
      if (typeof mql.addEventListener === "function") mql.addEventListener("change", onChange);
      else if (typeof mql.addListener === "function") mql.addListener(onChange);
    }
  }

  function ensureMounted(btn) {
    if (!btn) return;
    if (!btn.querySelector("svg")) {
      btn.innerHTML = SVG_HTML;
    }
    if (!btn.dataset.flameBound) {
      btn.dataset.flameBound = "1";
      btn.addEventListener("click", () => {
        const n = Math.max(0, Number(btn.dataset.streak) || 0);
        const lv = levelFor(n);
        burst(btn, lv.outer, lv.inner);
      });
    }
    bindWatchers(btn);
  }

  function burst(btn, outer, inner) {
    if (!btn || isCalm() || typeof btn.animate !== "function") return;
    ensureMounted(btn);
    const stale = btn.querySelectorAll(".ring, .spit");
    if (stale.length > 24) stale.forEach((el) => el.remove());

    const add = (cls, css) => {
      const span = document.createElement("span");
      span.className = cls;
      span.style.cssText = css;
      btn.append(span);
      return span;
    };
    const cleanup = (el, anim, fallbackMs) => {
      const remove = () => {
        if (el.isConnected) el.remove();
      };
      if (anim) anim.onfinish = remove;
      setTimeout(remove, fallbackMs);
    };

    const ring = add("ring", `border-color:${outer}`);
    cleanup(
      ring,
      ring.animate(
        [{ transform: "scale(0.3)", opacity: 1 }, { transform: "scale(1.9)", opacity: 0 }],
        { duration: 600, easing: "cubic-bezier(0.16, 1, 0.3, 1)" }
      ),
      650
    );

    for (let i = 0; i < 14; i++) {
      const deg = (i / 14) * 360 + Math.random() * 16;
      const dist = 62 + Math.random() * 34;
      const dur = 650 + Math.random() * 300;
      const spit = add("spit", `background:${i % 2 ? outer : inner};box-shadow:0 0 8px ${outer}`);
      cleanup(
        spit,
        spit.animate(
          [
            { transform: `rotate(${deg}deg) translateY(-18px) scale(1.3)`, opacity: 1 },
            { transform: `rotate(${deg}deg) translateY(-${dist}px) scale(0.3)`, opacity: 0 },
          ],
          { duration: dur, easing: "cubic-bezier(0.3, 0.7, 0.4, 1)", fill: "forwards" }
        ),
        dur + 60
      );
    }

    const svg = btn.querySelector("svg");
    if (svg && typeof svg.animate === "function") {
      svg.animate(
        [{ transform: "scale(1)" }, { transform: "scale(1.35, 1.25)", offset: 0.35 }, { transform: "scale(1)" }],
        { duration: 520, easing: "cubic-bezier(0.175, 0.885, 0.32, 1.275)" }
      );
    }
  }

  function update(btn, daysEl, streak, { burstOnOpen = false } = {}) {
    if (!btn) return;
    ensureMounted(btn);
    const n = Math.max(0, Math.round(Number(streak) || 0));
    const lv = levelFor(n);

    btn.style.setProperty("--f1", lv.outer);
    btn.style.setProperty("--f2", lv.inner);
    btn.style.setProperty("--glow", lv.glow);
    btn.classList.toggle("off", n === 0);
    btn.dataset.streak = String(n);
    btn.setAttribute(
      "aria-label",
      n > 0 ? `Ngọn lửa chuỗi ${n} ngày — chạm để thổi bùng` : "Ngọn lửa chuỗi 0 ngày — chạm để thử"
    );

    const eyes = btn.querySelector(".eyes");
    const mouth = btn.querySelector(".mouth");
    if (eyes) eyes.setAttribute("d", n ? "M25 46v4M39 46v4" : "M22 49h6M36 49h6");
    if (mouth) {
      mouth.setAttribute(
        "d",
        !n ? "M27 59q5-3 10 0" : n >= 14 ? "M23 55q9 14 18 0Z" : "M24 56q8 7 16 0"
      );
    }

    if (daysEl) {
      daysEl.textContent = String(n);
      daysEl.style.color = n ? lv.outer : "var(--flame-off)";
    }

    const leveledUp = prevRank !== null && lv.rank > prevRank;
    prevRank = lv.rank;
    syncPause(btn);

    if (leveledUp || (burstOnOpen && n > 0)) {
      burst(btn, lv.outer, lv.inner);
    }
  }

  function reset() {
    prevRank = null;
    if (observedBtn) {
      observedBtn.querySelectorAll(".ring, .spit").forEach((el) => el.remove());
      observedBtn.classList.add("off");
    }
  }

  root.FocusDeskFlame = {
    LEVELS,
    levelFor,
    svg,
    mount: ensureMounted,
    update,
    burst,
    syncPause,
    reset,
    figure,
    setFace,
  };
})(window);
