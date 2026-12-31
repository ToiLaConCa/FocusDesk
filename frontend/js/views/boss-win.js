/**
 * FocusDeskBossWin - Winning scene and player finishing move for boss battles.
 * Matches docs/design/ui8/tran/thang.part.html, using Lua canvas flame and AM.phat.
 */
(function (root) {
  "use strict";

  const STAR_PATH =
    "M32 6l8 17 18.5 2-13.7 12.5 3.8 18.3L32 46.6 15.4 55.8l3.8-18.3L5.5 25 24 23Z";
  const LA_COLORS = [
    ["var(--boss-card-la-1a)", "var(--boss-card-la-1b)"],
    ["var(--boss-card-la-2a)", "var(--boss-card-la-2b)"],
    ["var(--boss-card-la-3a)", "var(--boss-card-la-3b)"],
    ["var(--boss-card-la-4a)", "var(--boss-card-la-4b)"],
    ["var(--boss-card-la-5a)", "var(--boss-card-la-5b)"],
  ];
  const GRAVITY_EASE = "cubic-bezier(0.55, 0, 1, 0.55)";

  let _active = null;

  function Scene() {
    return root.FocusDeskBossScene;
  }

  function praiseByStars(stars) {
    if (stars >= 4) return "Không sót câu nào… Ta tâm phục khẩu phục.";
    if (stars >= 3) return "Nhớ dai thật đấy! Lần này ta phục ngươi.";
    return "Lì đòn ghê! Suýt nữa thì ta thắng rồi.";
  }

  function buildWinMarkup(opts) {
    const { ctx, bossName, subjectName, sent, gameStats, alreadySettled } = opts;
    const S = Scene();
    const r = ctx.replay;
    const attempt = Number(ctx.battle.attempt || 1);
    const maxStars = attempt >= 2 ? Number(ctx.rules.rematch_max_stars || 3) : 4;
    const rematchPct = Number(ctx.rules.rematch_exp_percent || 50);
    const scoreMax = Number(ctx.rules.score_max || 4000);
    const dayNum = Math.max(1, Number(ctx.battle.number) || 1) * 15;
    const mon = subjectName || "Môn học";
    const monFont = Math.min(34, 104 / Math.max(1, mon.length) / 0.62).toFixed(1);

    const bossArt =
      ctx.battle.kind === "main"
        ? `<div class="boss-win-major-wrap">${S.MAJOR_BOSS_SVG}</div>`
        : `<img src="${S.ART.defeated}" alt="${escapeHtml(bossName)}">`;

    const strips = [6, 20, 33, 52, 66, 78, 88]
      .map((l, n) => `<i style="--l:${l}%;--r:${[20, -14, 8, -26, 34, -10, 18][n]}deg"></i>`)
      .join("");

    const starsMarkup = Array.from({ length: maxStars }, (_, n) => {
      const lit = n < r.stars;
      return `<span class="boss-win-star-slot"><svg viewBox="0 0 64 62"><path d="${STAR_PATH}"/></svg>${
        lit
          ? `<svg class="s" viewBox="0 0 64 62"><path d="${STAR_PATH}"/><path d="M24 27l-7 1.5"/></svg>`
          : ""
      }</span>`;
    }).join("");

    let levelHtml = `<p class="boss-win-offline" id="bossWinOfflineNote">EXP cộng khi có mạng</p>`;
    if (sent && gameStats) {
      const can = Math.max(1, Number(gameStats.expForNext) || 100);
      const after = Math.min(can, Number(gameStats.expInto) + (alreadySettled ? 0 : r.bonus_exp));
      levelHtml =
        `<div class="boss-win-exp" id="bossWinExpTrack"><i id="bossWinExpFill" style="transform:scaleX(${(after / can).toFixed(4)})"></i></div>` +
        `<p id="bossWinLvRow"><span id="bossWinCap">Cấp ${gameStats.level}</span><span id="bossWinLv">${after}/${can} EXP</span></p>`;
    }

    const rematchNote =
      attempt >= 2
        ? `<div class="boss-win-rematch">Đấu lại · tối đa ${maxStars} sao, ${rematchPct}% thưởng</div>`
        : "";

    return `
      <div class="boss-win-mo" id="bossWinMo"></div>
      <div class="boss-win-glow" id="bossWinGlow"><i></i></div>
      <h1 class="boss-win-title" id="bossWinTitle" aria-live="polite"></h1>
      <div class="boss-win-pages" id="bossWinNotebook">
        <svg viewBox="0 0 200 180" aria-hidden="true" stroke="var(--boss-ink)" stroke-width="6" stroke-linejoin="round" stroke-linecap="round">
          <g transform="rotate(-4 100 90)">
            <rect x="34" y="16" width="154" height="152" rx="12" fill="var(--boss-win-book-back)"/>
            <rect x="28" y="10" width="154" height="152" rx="14" fill="var(--boss-win-book-top)"/>
            <path d="M28 118h154v30q0 14-14 14H42q-14 0-14-14Z" fill="var(--boss-win-book-bot)" stroke="none"/>
            <rect x="28" y="10" width="154" height="152" rx="14" fill="none"/>
            <rect x="52" y="38" width="112" height="56" rx="9" fill="var(--boss-shout-cream)" stroke-width="5"/>
            <text id="bossWinSubjCode" x="108" y="76" text-anchor="middle" font-size="${monFont}" font-weight="700" fill="var(--boss-ink-warm)" stroke="none">${escapeHtml(mon)}</text>
            <path d="M16 34h22M16 62h22M16 90h22M16 118h22M16 146h22" stroke-width="13"/>
            <path d="M17 34h20M17 62h20M17 90h20M17 118h20M17 146h20" stroke="var(--boss-win-book-wire)" stroke-width="5"/>
          </g>
        </svg>
        <p><b id="bossWinPages">0</b>trang ký ức đã về</p>
      </div>
      <div class="boss-win-globe-wrap" id="bossWinGlobeWrap">
        <div class="boss-win-globe" id="bossWinGlobe">
          <div class="boss-win-sky"></div>
          ${bossArt}
          ${strips}
        </div>
        <div class="boss-win-pedestal">
          <b id="bossWinDe">${escapeHtml(mon)}</b>
          <small id="bossWinDay">Ngày ${dayNum}</small>
          <div class="boss-win-stars" id="bossWinStars" role="img" aria-label="${r.stars} trên ${maxStars} sao"><span class="sr-only">${r.stars} sao</span>${starsMarkup}</div>
        </div>
      </div>
      <div class="boss-win-card" id="bossWinCard">
        <div><span>Điểm</span><b><span id="bossWinScore">${r.score}</span><small id="bossWinMax">/${Number(scoreMax).toLocaleString("vi")}</small></b></div>
        <div class="e"><span>Thưởng</span><b id="bossWinExp">+${r.bonus_exp} EXP</b></div>
        ${rematchNote}
        <div class="boss-win-level-wrap" id="bossWinLevelWrap">${levelHtml}</div>
      </div>
      <div class="boss-win-praise boss-bong" id="bossWinPraise" role="status"></div>
      <div class="boss-win-actions" id="bossWinActions">
        <button type="button" class="go" id="bossWinShelfBtn">
          <svg viewBox="0 0 64 64" aria-hidden="true" stroke="var(--boss-ink)" stroke-width="5" stroke-linejoin="round" stroke-linecap="round">
            <circle cx="32" cy="25" r="20" fill="var(--boss-tool-shield-a)"/>
            <path d="M20 22q3-8 11-10" stroke="var(--boss-hit-shine)" fill="none"/>
            <path d="M26 34q-1-10 6-14 7 4 6 14Z" fill="var(--boss-btn-ke-shine)" stroke-width="4"/>
            <path d="M13 43H51L56 58H8Z" fill="var(--boss-win-wood-a)"/>
          </svg>Đặt lên kệ
        </button>
        <button type="button" class="ke" id="bossEndLeaveBtn">
          <svg viewBox="0 0 64 64" aria-hidden="true" stroke="var(--boss-ink)" stroke-width="5" stroke-linejoin="round" stroke-linecap="round">
            <path d="M22 6L8 58M42 6L56 58" stroke="var(--boss-win-book-wire)" stroke-width="6"/>
            <path d="M20 16H44M17 29H47M13 43H51M10 56H54" stroke="var(--boss-gold-warm)" stroke-width="6"/>
          </svg>Về đường ray
        </button>
      </div>
      <button type="button" class="boss-win-skip" id="bossWinSkipBtn">Bỏ qua</button>
      <div class="boss-win-fin-nen hidden" id="bossWinFinNen" aria-hidden="true"></div>
      <div class="boss-win-fin hidden" id="bossWinFin" aria-hidden="true">
        <div class="bar t"></div>
        <div class="bar b2"></div>
        <div class="boss-win-cut" id="bossWinCut"><div class="soc"></div></div>
        <div class="boss-win-lua" id="bossWinLua">
          <canvas></canvas>
          <svg viewBox="0 0 64 72" stroke="var(--boss-ink-warm)" stroke-width="2.3" stroke-linejoin="round" stroke-linecap="round">
            <path d="M22 55Q32 59 42 55Q41 65 32 65Q23 65 22 55Z" fill="var(--boss-fin-flame-mouth)"/>
            <path d="M23.5 57Q32 60.5 40.5 57L40 59.5Q32 62.5 24 59.5Z" fill="var(--boss-shout-cream)" stroke="none"/>
            <path d="M19 43L28 47M45 43L36 47" stroke-width="3.2" fill="none"/>
            <path d="M25 47.5v4M39 47.5v4" stroke-width="3.4"/>
          </svg>
        </div>
        <div class="boss-win-fin-title" id="bossWinFinTitle"><b></b></div>
        <img class="k-chem" alt="" />
        <img class="k-chem" alt="" />
        <img class="boss-win-impact" id="bossWinImpact" alt="" />
        <svg class="boss-win-crack" id="bossWinCrack" viewBox="0 0 100 100" preserveAspectRatio="none" stroke="var(--boss-win-star-hi)" fill="none" stroke-width=".35">
          <path d="M50 45L38 30L41 18L28 0M50 45L66 38L71 22L88 8M50 45L70 56L86 55L100 66M50 45L55 66L49 80L57 100M50 45L32 56L18 54L0 70M38 30L20 27L0 14M70 56L74 76L90 100M32 56L28 78L10 100M66 38L84 36L100 26"/>
        </svg>
        <div class="boss-win-flash" id="bossWinFlash"></div>
      </div>
    `;
  }

  function applyLevelWrap(sent, gameStats, bonusExp, alreadySettled, animateBar, goFn) {
    const wrap = document.getElementById("bossWinLevelWrap");
    if (!wrap) return;
    if (!sent || !gameStats) {
      wrap.innerHTML = `<p class="boss-win-offline" id="bossWinOfflineNote">EXP cộng khi có mạng</p>`;
      return;
    }
    const can = Math.max(1, Number(gameStats.expForNext) || 100);
    const after = Math.min(can, Number(gameStats.expInto) + (alreadySettled ? 0 : bonusExp)); // the real number: a new level starts again from 0
    const beforeRatio = Math.max(0, after - bonusExp) / can;
    const afterRatio = after / can;
    wrap.innerHTML =
      `<div class="boss-win-exp" id="bossWinExpTrack"><i id="bossWinExpFill" style="transform:scaleX(${afterRatio.toFixed(4)})"></i></div>` +
      `<p id="bossWinLvRow"><span id="bossWinCap">Cấp ${gameStats.level}</span><span id="bossWinLv">${after}/${can} EXP</span></p>`;
    const fill = document.getElementById("bossWinExpFill");
    if (animateBar && fill && typeof goFn === "function") {
      goFn(
        fill,
        [
          { transform: `scaleX(${beforeRatio.toFixed(4)})` },
          { transform: `scaleX(${afterRatio.toFixed(4)})` },
        ],
        { duration: 700, delay: 420 }
      );
    }
  }

  function stop() {
    const inst = _active;
    if (!inst) return;
    _active = null;
    inst.aborted = true;
    inst.abortListeners();
    inst.clearHeld();
    if (inst.lua) {
      inst.lua.stop();
      inst.lua = null;
    }
    document.querySelectorAll(".t-tr, .t-tia, .t-bui").forEach((el) => el.remove());
  }

  function show(opts) {
    stop();
    const {
      endEl,
      ctx,
      bossName,
      subjectName,
      gameStats,
      alreadySettled,
      isOnline,
      snap,
      playSound,
      onShelf,
      onLeave,
      onAnimChange,
    } = opts;
    if (!endEl) return;

    const S = Scene();
    const calm = S.isReducedMotion();
    const r = ctx.replay;
    const scoreMax = Number(ctx.rules.score_max || 4000);
    const held = [];
    const listenerAc = new AbortController();
    const inst = {
      aborted: false,
      skip: calm,
      lua: null,
      soundedEnd: false,
      sent: Boolean(isOnline && gameStats),
      held,
      abortListeners: () => listenerAc.abort(),
      clearHeld: () => {
        while (held.length > 0) {
          try {
            held.pop()();
          } catch (_) {}
        }
      },
    };
    _active = inst;

    const isAlive = () => _active === inst && !inst.aborted && FocusDeskSession.isCurrent(snap);
    const playThangOnce = () => {
      if (inst.soundedEnd || !isAlive()) return;
      inst.soundedEnd = true;
      playSound("thang");
    };

    endEl.className = "boss-end boss-win-root";
    endEl.innerHTML = buildWinMarkup({
      ctx,
      bossName,
      subjectName,
      sent: inst.sent,
      gameStats,
      alreadySettled,
    });
    const praiseEl = document.getElementById("bossWinPraise");
    if (praiseEl) {
      S.bong(praiseEl, "nho");
      praiseEl.insertAdjacentHTML("beforeend", `<span class="boss-loi"></span>`);
    }
    S.chu(document.getElementById("bossWinTitle"), `Hạ được ${bossName}!`, { kieu: null });

    const nap = (ms) =>
      new Promise((resolve) => {
        if (inst.skip || calm || inst.aborted) return resolve();
        const t = setTimeout(resolve, ms);
        held.push(() => {
          clearTimeout(t);
          resolve();
        });
      });

    const go = (el, kf, o = {}) => {
      if (calm || inst.skip || inst.aborted || !el || typeof el.animate !== "function") {
        return Promise.resolve();
      }
      const anim = el.animate(kf, { easing: S.EASE_JOLLY, fill: "backwards", ...o });
      held.push(() => {
        try {
          anim.finish();
        } catch (_) {}
      });
      return anim.finished.catch(() => {});
    };

    const showEl = (id) => {
      const el = document.getElementById(id);
      if (el) el.classList.add("on");
      return el;
    };

    const box = (el) => {
      const rect = el.getBoundingClientRect();
      return {
        x: rect.left + rect.width / 2,
        y: rect.top + rect.height / 2,
        b: rect.bottom,
        w: rect.width,
        h: rect.height,
      };
    };

    const shake = (n, ms = 300) =>
      go(
        document.getElementById("bossStage") || document.body,
        [0, -n, n * 0.8, -n * 0.5, n * 0.3, 0].map((x) => ({
          transform: `translate(${x}px, ${Math.abs(x) * 0.6}px)`,
        })),
        { duration: ms }
      );

    const nhay = (el, h = 7) =>
      go(
        el,
        [{ transform: "none" }, { transform: `translateY(${h}px) scale(1.03, 0.95)` }, { transform: "none" }],
        { duration: 170 }
      );

    const vn = (n) => Number(n).toLocaleString("vi");

    function count(el, to, ms, fmt = vn) {
      if (!el) return;
      if (calm || inst.skip || inst.aborted) {
        el.textContent = fmt(to);
        return;
      }
      const t0 = performance.now();
      const step = (t) => {
        if (inst.skip || inst.aborted || !el.isConnected) {
          el.textContent = fmt(to);
          return;
        }
        const p = Math.min(1, Math.max(0, (t - t0) / ms));
        el.textContent = fmt(Math.round(to * (1 - (1 - p) ** 3)));
        if (p < 1) requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    }

    function bits(x, y, n, cls, far, up = 0) {
      if (calm || inst.skip || inst.aborted) return;
      const palette = ["var(--boss-gold-bright)", "var(--boss-fuse-spark-a)", "var(--boss-win-spark-c)"];
      for (let k = 0; k < n; k++) {
        const e = document.createElement("i");
        const a = cls === "t-bui" ? (k / Math.max(1, n - 1) - 0.5) * Math.PI : (k / n) * 6.283 + Math.random() * 0.4;
        const d = far * (0.7 + Math.random() * 0.5);
        const X = cls === "t-bui" ? Math.sin(a) * d : Math.cos(a) * d;
        const Y = cls === "t-bui" ? -Math.cos(a) * d * 0.16 : Math.sin(a) * d - up;
        e.className = cls;
        e.style.cssText = `left:${x}px;top:${y}px;` + (cls === "t-tia" ? `background:${palette[k % 3]}` : "");
        document.body.append(e);
        const rStr = cls === "t-tia" ? `rotate(${a + 1.57}rad) ` : "";
        const anim = e.animate(
          [
            { transform: rStr + "scale(0.3)", opacity: 1 },
            { transform: `translate(${X}px, ${Y}px) ${rStr}scale(1)`, opacity: 1, offset: 0.55 },
            { transform: `translate(${X * 1.2}px, ${Y * 1.15 + 14}px) ${rStr}scale(0)`, opacity: 0.6 },
          ],
          { duration: cls === "t-bui" ? 700 : 560, easing: S.EASE_JOLLY }
        );
        anim.onfinish = () => e.remove();
        held.push(() => e.remove());
      }
    }

    function swirl() {
      endEl.querySelectorAll(".boss-win-globe i").forEach((p, k) => {
        const x = (k - 3) * -90;
        const y = -520 - (k % 4) * 150;
        go(
          p,
          [
            { transform: "none" },
            { transform: `translate(${x}%, ${y}%) rotate(${220 + k * 60}deg)`, offset: 0.3 },
            { transform: `translate(${-x * 0.9}%, ${y * 0.55}%) rotate(${420 + k * 50}deg)`, offset: 0.65 },
            { transform: "none" },
          ],
          { duration: 2100, easing: "ease-in-out" }
        );
      });
    }

    function bindActionButtons() {
      const shelfBtn = document.getElementById("bossWinShelfBtn");
      const railBtn = document.getElementById("bossEndLeaveBtn");
      if (shelfBtn) {
        shelfBtn.onclick = async () => {
          endEl.querySelectorAll("#bossWinActions button").forEach((b) => {
            b.disabled = true;
          });
          stop();
          const globeWrap = document.getElementById("bossWinGlobeWrap");
          if (!calm && globeWrap && typeof globeWrap.animate === "function") {
            await globeWrap
              .animate(
                [
                  { transform: "none" },
                  { transform: "translateY(3%) scale(1.06, 0.9)", offset: 0.3 },
                  { transform: "translateY(-130vh) rotate(9deg)" },
                ],
                { duration: 430, easing: "ease-in", fill: "forwards" }
              )
              .finished.catch(() => {});
          }
          FocusDeskSession.continueIfCurrent(snap, () => onShelf());
        };
      }
      if (railBtn) {
        railBtn.onclick = () => {
          endEl.querySelectorAll("#bossWinActions button").forEach((b) => {
            b.disabled = true;
          });
          stop();
          onLeave();
        };
      }
    }

    function snapToScoreCard() {
      if (!isAlive()) return;
      inst.skip = true;
      inst.abortListeners();
      onAnimChange?.(false);
      if (inst.lua) {
        inst.lua.stop();
        inst.lua = null;
      }
      inst.clearHeld();

      const fin = document.getElementById("bossWinFin");
      const finNen = document.getElementById("bossWinFinNen");
      const skipBtn = document.getElementById("bossWinSkipBtn");
      if (fin) fin.classList.add("hidden");
      if (finNen) finNen.classList.add("hidden");
      if (skipBtn) skipBtn.classList.remove("on");

      for (const s of [".boss-topbar", "#bossQuestion", "#bossHand", "#bossMe", "#bossSay", ".boss-ring", "#bossActor"]) {
        const el = document.querySelector(s);
        if (el) el.style.visibility = "hidden";
      }

      showEl("bossWinMo");
      showEl("bossWinGlow");
      showEl("bossWinNotebook");
      const pagesEl = document.getElementById("bossWinPages");
      if (pagesEl) pagesEl.textContent = String(r.right);

      const globeWrap = showEl("bossWinGlobeWrap");
      if (globeWrap) {
        globeWrap.classList.add("day");
        globeWrap.getAnimations({ subtree: true }).forEach((a) => a.cancel());
      }
      endEl.querySelectorAll("#bossWinStars .s").forEach((s) => s.classList.add("on"));

      const titleEl = showEl("bossWinTitle");
      if (titleEl) {
        titleEl.getAnimations({ subtree: true }).forEach((a) => a.cancel());
        S.chu(titleEl, `Hạ được ${bossName}!`, { kieu: null });
      }

      const cardEl = showEl("bossWinCard");
      if (cardEl) cardEl.getAnimations({ subtree: true }).forEach((a) => a.cancel());
      const scoreEl = document.getElementById("bossWinScore");
      const expEl = document.getElementById("bossWinExp");
      if (scoreEl) scoreEl.textContent = vn(r.score);
      if (expEl) expEl.textContent = `+${r.bonus_exp} EXP`;
      applyLevelWrap(inst.sent, gameStats, r.bonus_exp, alreadySettled, false);

      showEl("bossWinActions");
      const kh = showEl("bossWinPraise");
      if (kh) {
        kh.getAnimations({ subtree: true }).forEach((a) => a.cancel());
        kh.style.cssText = "";
        kh.classList.add("cuoi");
        const loiEl = kh.querySelector(".boss-loi");
        if (loiEl) {
          loiEl.textContent = praiseByStars(r.stars);
          loiEl.classList.add("boss-loi");
        }
      }

      bindActionButtons();
      playThangOnce();
      document.getElementById("bossWinShelfBtn")?.focus({ preventScroll: true });
    }

    async function blow(bossEl) {
      if (calm || inst.skip || inst.aborted || !bossEl) return;
      const K = document.getElementById("bossWinFin");
      const D = document.getElementById("bossWinFinNen");
      const luaBox = document.getElementById("bossWinLua");
      const cut = document.getElementById("bossWinCut");
      const ten = document.getElementById("bossWinFinTitle");
      if (!K || !D || !luaBox || !cut || !ten) return;

      const B = box(bossEl);
      const W = root.innerWidth;
      const H = root.innerHeight;
      const nho = W <= 700;
      const reveal = (el) => {
        el.style.visibility = "visible";
        return el;
      };
      const bar = (sel, a, b) => go(K.querySelector(sel), [{ transform: a }, { transform: b }], { duration: 260, fill: "forwards" });

      K.classList.remove("hidden");
      D.classList.remove("hidden");
      bossEl.style.zIndex = "59";
      D.style.zIndex = "58";

      S.setPose(ctx.battle.kind, "hit");
      go(D, [{ opacity: 0 }, { opacity: 1 }], { duration: 200 });
      bar(".t", "translateY(-100%)", "none");
      bar(".b2", "translateY(100%)", "none");
      go(bossEl, [0, -9, 8, -6, 4, 0].map((x) => ({ transform: `translateX(${x}px)` })), { duration: 330 });
      await nap(300);
      if (!isAlive() || inst.skip) return;

      let F = null;
      FocusDeskSession.commitIfCurrent(snap, () => {
        const cv = luaBox.querySelector("canvas");
        const faceSvg = luaBox.querySelector("svg");
        if (typeof root.Lua === "function" && cv) {
          F = root.Lua(cv, {
            each: (v) => {
              if (faceSvg) {
                faceSvg.style.transform = `translate(${v.sway * 0.5}%, 0) rotate(${v.sway * 0.5}deg)`;
              }
            },
          });
          inst.lua = F;
          F.to("wow");
          F.kick(2.6, -1.2);
        }
        const tilt = "rotate(-5deg)";
        const mat = bossEl.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 150, delay: 160, fill: "forwards" });
        held.push(() => mat.cancel());
        go(reveal(cut), [{ transform: `translateX(-108%) ${tilt}` }, { transform: tilt }], {
          duration: 230,
          easing: "cubic-bezier(0.2, 0.9, 0.3, 1)",
          fill: "both",
        });
        go(cut.firstElementChild, [{ transform: "none" }, { transform: "translateX(-640px)" }], {
          duration: 420,
          iterations: 3,
          easing: "linear",
        });
        go(
          reveal(luaBox),
          [
            { transform: "translateX(-70vw) scale(0.8) rotate(-20deg)" },
            { transform: "translateX(3vw) scale(1.16, 1.1) rotate(4deg)", offset: 0.5 },
            { transform: "none" },
          ],
          { duration: 430, delay: 90, easing: "cubic-bezier(0.2, 0.8, 0.3, 1)" }
        );
        reveal(ten);
        S.chu(ten.querySelector("b"), "Nhớ ra rồi!", { nhip: 38, tre: 250, ms: 270 });
      });

      await nap(700);
      if (!isAlive() || inst.skip) return;
      F?.kick(1.8, 1);
      await nap(700);
      if (!isAlive() || inst.skip) return;

      let matReset = null;
      FocusDeskSession.commitIfCurrent(snap, () => {
        go(ten, [{ transform: "none" }, { transform: "translateX(-120vw) skewX(20deg)" }], {
          duration: 250,
          easing: "ease-in",
          fill: "forwards",
        });
        go(luaBox, [{ transform: "none" }, { transform: "translate(120vw, -20vh) scale(0.6, 1.2) rotate(70deg)" }], {
          duration: 290,
          easing: "ease-in",
          fill: "forwards",
        });
        bossEl.getAnimations().forEach((a) => a.cancel());
        bossEl.style.transform = `translate(${W / 2 - B.x}px, ${H * 0.5 - B.y}px) scale(${nho ? 1 : 0.94})`;
        S.setPose(ctx.battle.kind, "windup");
        matReset = go(bossEl, [{ opacity: 0 }, { opacity: 1 }], { duration: 120, delay: 120 });
      });
      await go(cut, [{ transform: "rotate(-5deg)" }, { transform: "translateX(108%) rotate(-5deg)" }], {
        duration: 270,
        easing: "ease-in",
        fill: "forwards",
      });
      if (F) {
        F.stop();
        if (inst.lua === F) inst.lua = null;
      }
      if (!isAlive() || inst.skip) return;

      const n = Math.max(1, Math.min(12, r.right));
      const rx = Math.min(W * (nho ? 0.38 : 0.33), H * 0.6);
      const ry = H * (nho ? 0.24 : 0.3);
      const kw = H * (nho ? 0.07 : 0.088);
      const X0 = W / 2;
      const Y0 = H * 0.5;
      const cards = [];
      const at = (x, y, g, k = 1) => `translate(${X0 + x}px, ${Y0 + y}px) rotate(${g}deg) scale(${k})`;
      const timeToSlash = (n * 40 + 330) + (n * 26 + 110) + 330;
      const ketlieuDelay = Math.max(0, timeToSlash - 680);

      FocusDeskSession.commitIfCurrent(snap, () => {
        K.style.setProperty("--kw", `${kw}px`);
        for (let i = 0; i < n; i++) {
          const e = document.createElement("div");
          const a = (i / n) * 6.283;
          const g = a > 3.15 ? a * 57.3 - 360 : a * 57.3;
          const [c1, c2] = LA_COLORS[i % 5];
          e.className = "k-la";
          e.style.cssText = `--a:${c1};--b:${c2}`;
          e.innerHTML =
            `<svg viewBox="0 0 48 48" style="rotate:${-g * 0.35}deg" aria-hidden="true">` +
            `<path d="M8 26L19 37L40 12" fill="none" stroke="var(--boss-ink)" stroke-width="14" stroke-linecap="round" stroke-linejoin="round"/>` +
            `<path d="M8 26L19 37L40 12" fill="none" stroke="var(--boss-hit-shine)" stroke-width="6.5" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
          K.append(e);
          cards.push([e, Math.sin(a) * rx, -Math.cos(a) * ry, g * 0.35]);
        }
        cards.forEach(([e, x, y, g], i) =>
          go(
            reveal(e),
            [
              { transform: at(-W * 0.6, H * 0.7, -200, 0.5) },
              { transform: at(x * 1.12, y * 1.12, g + 16, 1.25), offset: 0.7 },
              { transform: at(x, y, g) },
            ],
            { duration: 380, delay: i * 40, easing: "cubic-bezier(0.2, 0.7, 0.3, 1)", fill: "both" }
          )
        );
        const klTimer = setTimeout(() => {
          if (isAlive() && !inst.skip) playSound("ketlieu");
        }, ketlieuDelay);
        held.push(() => clearTimeout(klTimer));
      });

      await nap(n * 40 + 330);
      if (!isAlive() || inst.skip) return;

      FocusDeskSession.commitIfCurrent(snap, () => {
        S.setPose(ctx.battle.kind, "hit");
        cards.forEach(([e, x, y, g], i) =>
          go(e, [{ transform: at(x, y, g) }, { transform: at(x * 1.06, y * 1.06, g, 1.34) }, { transform: at(x, y, g) }], {
            duration: 180,
            delay: i * 26,
            fill: "forwards",
          })
        );
      });
      await nap(n * 26 + 110);
      if (!isAlive() || inst.skip) return;

      FocusDeskSession.commitIfCurrent(snap, () => {
        cards.forEach(([e, x, y, g]) =>
          go(
            e,
            [
              { transform: at(x, y, g) },
              { transform: at(x * 1.22, y * 1.2, g - 18, 1.16), offset: 0.5, easing: "cubic-bezier(0.6, 0, 1, 0.6)" },
              { transform: at(0, 0, g + 170, 0.45) },
            ],
            { duration: 460, easing: "ease-out", fill: "forwards" }
          )
        );
      });
      await nap(330);
      if (!isAlive() || inst.skip) return;

      FocusDeskSession.commitIfCurrent(snap, () => {
        const slashes = K.querySelectorAll(".k-chem");
        const chem = (e, g, d) => {
          if (!e) return;
          e.src = S.ART.slash;
          const m = (k) => `translate(${X0}px, ${Y0}px) ${g} scale(${k})`;
          go(
            e,
            [
              { transform: m(0.3), opacity: 0 },
              { transform: m(1.02), opacity: 1, offset: 0.38 },
              { transform: m(1.1), opacity: 1, offset: 0.6 },
              { transform: m(1.3), opacity: 0 },
            ],
            { duration: 430, delay: d, easing: "cubic-bezier(0.2, 0.7, 0.3, 1)" }
          );
        };
        chem(slashes[0], "rotate(-16deg)", 0);
        chem(slashes[1], "scaleX(-1) rotate(-34deg)", 130);
      });
      await nap(230);
      if (!isAlive() || inst.skip) return;

      FocusDeskSession.commitIfCurrent(snap, () => {
        cards.forEach(([e]) => e.remove());
        const no = document.getElementById("bossWinImpact");
        if (no) {
          const im = (k) => `translate(${X0}px, ${Y0}px) scale(${k})`;
          no.src = S.ART.impact;
          go(
            no,
            [
              { transform: im(0.25), opacity: 1 },
              { transform: im(1.05), opacity: 1, offset: 0.4 },
              { transform: im(1.5), opacity: 0 },
            ],
            { duration: 620 }
          );
        }
        go(document.getElementById("bossWinFlash"), [{ opacity: 0 }, { opacity: 1, offset: 0.12 }, { opacity: 1, offset: 0.24 }, { opacity: 0 }], {
          duration: 660,
          easing: "ease-out",
        });
      });
      await nap(90);
      if (!isAlive() || inst.skip) return;

      FocusDeskSession.commitIfCurrent(snap, () => {
        bossEl.style.transform = "";
        S.setPose(ctx.battle.kind, "knockback");
        const nut = document.getElementById("bossWinCrack");
        if (nut) {
          nut.style.transformOrigin = "50% 50%";
          go(nut, [{ opacity: 0.95 }, { opacity: 0.95, offset: 0.55 }, { opacity: 0 }], { duration: 700 });
        }
        shake(24, 560);
        go(
          bossEl,
          [
            { transform: "none" },
            { transform: "translate(5vw, -3vh) rotate(9deg)", offset: 0.3 },
            { transform: "translateX(2vw) rotate(-3deg)", offset: 0.7 },
            { transform: "none" },
          ],
          { duration: 760, easing: "ease-out" }
        );
        bits(X0, Y0, 22, "t-tia", H * 0.46);
      });
      await nap(420);
      if (!isAlive() || inst.skip) return;

      bar(".t", "none", "translateY(-100%)");
      bar(".b2", "none", "translateY(100%)");
      await go(D, [{ opacity: 1 }, { opacity: 0 }], { duration: 300, fill: "forwards" });
    }

    async function runSequence() {
      // Check pending sync events asynchronously while offline immediately flags not sent.
      if (isOnline && root.FocusDeckDB) {
        const queue = await root.FocusDeckDB.getPendingSyncEvents(snap.user).catch(() => []);
        if (!isAlive()) return;
        const battlePending = (queue || []).some(
          (ev) => ev && ev.payload && ev.payload.battle && ev.payload.battle.id === ctx.battle.id
        );
        inst.sent = Boolean(isOnline && gameStats && !battlePending);
      }

      if (calm) {
        FocusDeskSession.commitIfCurrent(snap, () => {
          snapToScoreCard();
        });
        return;
      }

      onAnimChange?.(true);
      FocusDeskSession.commitIfCurrent(snap, () => {
        showEl("bossWinSkipBtn");
        const jump = (e) => {
          if (e.type === "keydown" && !["Escape", "Enter", " "].includes(e.key)) return;
          e.preventDefault?.();
          snapToScoreCard();
        };
        endEl.addEventListener("pointerdown", jump, { signal: listenerAc.signal });
        root.addEventListener("keydown", jump, { signal: listenerAc.signal });

        for (const s of [".boss-topbar", "#bossQuestion", "#bossHand", "#bossMe", "#bossSay", ".boss-ring"]) {
          const el = document.querySelector(s);
          if (el) {
            el.style.visibility = "hidden";
            go(el, [{ visibility: "visible", opacity: 1 }, { visibility: "visible", opacity: 0 }], { duration: 240 });
          }
        }
      });

      const bossEl = document.getElementById("bossActor");
      const cau = document.getElementById("bossWinGlobeWrap");
      const so = document.getElementById("bossWinNotebook");
      await FocusDeskSession.continueIfCurrent(snap, () => blow(bossEl));
      if (!isAlive() || inst.skip) return;

      FocusDeskSession.commitIfCurrent(snap, () => {
        document.getElementById("bossWinFin")?.classList.add("hidden");
        document.getElementById("bossWinFinNen")?.classList.add("hidden");
        if (bossEl) {
          bossEl.style.zIndex = "";
          bossEl.style.transform = "";
          bossEl.getAnimations().forEach((a) => a.cancel());
        }
        S.setPose(ctx.battle.kind, "weakened");
        go(
          bossEl,
          [
            { transform: "none" },
            { transform: "translateX(3vw) rotate(5deg)" },
            { transform: "translateX(-1vw) rotate(-5deg)" },
            { transform: "none" },
          ],
          { duration: 560, easing: "ease-in-out" }
        );
      });
      await nap(420);
      if (!isAlive() || inst.skip) return;

      const kh = document.getElementById("bossWinPraise");
      if (kh && bossEl) {
        FocusDeskSession.commitIfCurrent(snap, () => {
          const BB = box(bossEl);
          kh.style.cssText =
            root.innerWidth <= 700
              ? "left:5vw;top:15vh"
              : `right:${root.innerWidth - BB.x + BB.w * 0.16}px;top:${Math.max(70, BB.y - BB.h * 0.5)}px`;
          showEl("bossWinPraise");
          S.noi(kh.querySelector(".boss-loi"), praiseByStars(r.stars), { nhip: 75, tre: 120 });
          go(kh, [{ transform: "scale(0.6)", opacity: 0 }, { transform: "none", opacity: 1 }], {
            duration: 240,
            easing: S.EASE_SPRING,
          });
        });
        await nap(2100);
        if (!isAlive() || inst.skip) return;
        await go(kh, [{ opacity: 1 }, { opacity: 0, transform: "translateY(-12px)" }], {
          duration: 160,
          fill: "forwards",
        });
        if (!isAlive() || inst.skip) return;
        FocusDeskSession.commitIfCurrent(snap, () => {
          kh.classList.remove("on");
        });
      }

      let B = null;
      let ve = "";
      FocusDeskSession.commitIfCurrent(snap, () => {
        const C = box(cau);
        const lui = bossEl ? Math.min(0, root.innerWidth - C.w / 2 - 10 - box(bossEl).x) : 0;
        ve = `translateX(${lui}px)`;
        if (bossEl) bossEl.style.transform = ve;
        S.setPose(ctx.battle.kind, "defeated");
        go(
          bossEl,
          [{ transform: "translateY(-6vh)" }, { transform: `${ve} scale(1.1, 0.86)`, offset: 0.5 }, { transform: ve }],
          { duration: 400, easing: "ease-in" }
        );
      });
      await nap(200);
      if (!isAlive() || inst.skip) return;

      FocusDeskSession.commitIfCurrent(snap, () => {
        shake(7);
        if (bossEl) {
          B = box(bossEl);
          bits(B.x, B.b - 10, 7, "t-bui", B.w * 0.6);
        } else {
          B = { x: root.innerWidth * 0.7, y: root.innerHeight * 0.5, b: root.innerHeight * 0.75, w: 200, h: 200 };
        }
        showEl("bossWinNotebook");
        go(so, [{ transform: "translateY(70vh)" }, { transform: "translateY(-5%) rotate(3deg)", offset: 0.65 }, { transform: "none" }], {
          duration: 460,
        });
      });
      await nap(240);
      if (!isAlive() || inst.skip) return;

      const Hbox = box(so.querySelector("svg"));
      const nEl = document.getElementById("bossWinPages");
      const pageCount = Math.max(0, r.right);
      await Promise.all(
        Array.from({ length: pageCount }, async (_, k) => {
          await nap(k * 75);
          if (!isAlive() || inst.skip) return;
          let pageEl = null;
          let animP = Promise.resolve();
          FocusDeskSession.commitIfCurrent(snap, () => {
            pageEl = document.createElement("i");
            const X = Hbox.x - B.x + ((k % 3) - 1) * 14;
            const Y = Hbox.y - (B.y + B.h * 0.12);
            const up = -Hbox.h * (0.7 + (k % 4) * 0.32);
            pageEl.className = "t-tr";
            pageEl.style.cssText = `left:${B.x}px;top:${B.y + B.h * 0.12}px`;
            document.body.append(pageEl);
            animP = go(
              pageEl,
              [
                { transform: "scale(0.2) rotate(0)", opacity: 0 },
                {
                  transform: `translate(${X * 0.34}px, ${Y * 0.3 + up}px) scale(1.15) rotate(${-150 + k * 24}deg)`,
                  opacity: 1,
                  offset: 0.42,
                },
                {
                  transform: `translate(${X}px, ${Y}px) scale(0.45) rotate(${-340 + k * 20}deg)`,
                  opacity: 1,
                },
              ],
              { duration: 640, easing: "cubic-bezier(0.4, 0, 0.6, 1)" }
            );
          });
          await animP;
          if (!isAlive()) {
            pageEl?.remove();
            return;
          }
          FocusDeskSession.commitIfCurrent(snap, () => {
            pageEl?.remove();
            if (!inst.skip) nhay(so.querySelector("svg"), 4);
            if (nEl) nEl.textContent = String(Math.max(Number(nEl.textContent) || 0, k + 1));
          });
        })
      );
      if (!isAlive() || inst.skip) return;

      FocusDeskSession.commitIfCurrent(snap, () => {
        if (nEl) nEl.textContent = String(pageCount);
      });

      const C = box(cau);
      const dx = B.x - C.x;
      const dy = B.b - C.b + root.innerHeight * 0.02;
      FocusDeskSession.commitIfCurrent(snap, () => {
        showEl("bossWinGlobeWrap");
      });
      await go(
        cau,
        [{ transform: `translate(${dx}px, ${dy - root.innerHeight * 1.15}px)` }, { transform: `translate(${dx}px, ${dy}px)` }],
        { duration: 400, easing: GRAVITY_EASE }
      );
      if (!isAlive() || inst.skip) return;

      FocusDeskSession.commitIfCurrent(snap, () => {
        cau.classList.add("day");
        if (bossEl) bossEl.style.visibility = "hidden";
        const ring = document.querySelector(".boss-ring");
        if (ring) ring.style.visibility = "hidden";
        shake(15, 380);
        bits(B.x, C.b + dy - 14, 11, "t-bui", C.w * 0.85);
        swirl();
        go(
          cau.querySelector(".boss-win-globe img, .boss-win-major-wrap"),
          [{ transform: "scale(1.25, 1.1)" }, { transform: "scale(0.92, 1.05)", offset: 0.5 }, { transform: "none" }],
          { duration: 380 }
        );
      });
      await go(
        cau,
        [
          { transform: `translate(${dx}px, ${dy}px) scale(1.07, 0.9)` },
          { transform: `translate(${dx}px, ${dy}px) scale(0.98, 1.03)`, offset: 0.35 },
          { transform: `translate(${dx}px, ${dy}px)`, offset: 0.6 },
          { transform: `translate(${dx}px, ${dy}px)` },
        ],
        { duration: 460 }
      );
      if (!isAlive() || inst.skip) return;

      FocusDeskSession.commitIfCurrent(snap, () => {
        go(showEl("bossWinMo"), [{ opacity: 0 }, { opacity: 1 }], { duration: 500 });
        go(showEl("bossWinGlow"), [{ opacity: 0 }, { opacity: 1 }], { duration: 700, delay: 250 });
      });
      await go(
        cau,
        [
          { transform: `translate(${dx}px, ${dy}px)` },
          {
            transform: `translate(${dx * 0.5}px, ${Math.min(dy, 0) - root.innerHeight * 0.13}px) rotate(-9deg) scale(0.96, 1.04)`,
            offset: 0.48,
            easing: "ease-in",
          },
          { transform: "scale(1.07, 0.9)", offset: 0.82 },
          { transform: "none" },
        ],
        { duration: 620, easing: "ease-out" }
      );
      if (!isAlive() || inst.skip) return;

      const starList = Array.from(endEl.querySelectorAll("#bossWinStars .s"));
      for (const s of starList) {
        FocusDeskSession.commitIfCurrent(snap, () => {
          s.classList.add("on");
          go(
            s,
            [
              { transform: "translateY(-40%) scale(4.6) rotate(-50deg)", opacity: 0 },
              { transform: "scale(0.86) rotate(5deg)", opacity: 1, offset: 0.72 },
              { transform: "none" },
            ],
            { duration: 300, easing: "cubic-bezier(0.5, 0, 0.9, 0.6)" }
          );
        });
        await nap(205);
        if (!isAlive() || inst.skip) return;
        FocusDeskSession.commitIfCurrent(snap, () => {
          const c = box(s);
          bits(c.x, c.y, 9, "t-tia", c.w * 1.5);
          nhay(cau);
        });
        await nap(110);
        if (!isAlive() || inst.skip) return;
      }

      await nap(120);
      if (!isAlive() || inst.skip) return;

      FocusDeskSession.commitIfCurrent(snap, () => {
        showEl("bossWinTitle");
        S.chu(document.getElementById("bossWinTitle"), `Hạ được ${bossName}!`, { nhip: 24 });
      });
      await nap(300);
      if (!isAlive() || inst.skip) return;

      FocusDeskSession.commitIfCurrent(snap, () => {
        count(document.getElementById("bossWinScore"), r.score, 750);
        count(document.getElementById("bossWinExp"), r.bonus_exp, 750, (v) => `+${v} EXP`);
        go(
          showEl("bossWinCard"),
          [
            { transform: "translateX(60vw) rotate(16deg)" },
            { transform: "translateX(-3%) rotate(-3deg)", offset: 0.7 },
            { transform: "none" },
          ],
          { duration: 480 }
        );
        applyLevelWrap(inst.sent, gameStats, r.bonus_exp, alreadySettled, true, go);
      });
      await nap(520);
      if (!isAlive() || inst.skip) return;

      FocusDeskSession.commitIfCurrent(snap, () => {
        go(showEl("bossWinActions"), [{ transform: "translateY(130%)" }, { transform: "none" }], {
          duration: 300,
          easing: S.EASE_SPRING,
        });
        document.getElementById("bossWinSkipBtn")?.classList.remove("on");
        inst.abortListeners();
        onAnimChange?.(false);
        bindActionButtons();
        playThangOnce();
      });
      await nap(260);
      if (!isAlive() || inst.skip) return;

      FocusDeskSession.commitIfCurrent(snap, () => {
        if (kh) {
          kh.getAnimations().forEach((a) => a.cancel());
          kh.style.cssText = "";
          kh.classList.add("cuoi");
          S.noi(kh.querySelector(".boss-loi"), praiseByStars(r.stars), { nhip: 30, tre: 120 });
          go(showEl("bossWinPraise"), [{ transform: "scale(0.5) rotate(8deg)", opacity: 0 }, { transform: "none", opacity: 1 }], {
            duration: 260,
            easing: S.EASE_SPRING,
          });
        }
        document.getElementById("bossWinShelfBtn")?.focus({ preventScroll: true });
      });
    }

    runSequence();
  }

  root.FocusDeskBossWin = {
    show,
    stop,
  };
})(typeof globalThis !== "undefined" ? globalThis : window);
