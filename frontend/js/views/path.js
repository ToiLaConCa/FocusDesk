/**
 * FocusDesk learning rail screen (tab "Luyện tập", docs/CONTRACT.md C22 & C23).
 */

let _pathLoadSeq = 0;
let _pathShownFor = null; // Subject whose name and numbers stand beside the rail.
let _pathDrawn = null; // What the rail shows: the same again is not drawn, which would cut its entrance off.
let _pathEnteredAt = null; // When the rail filled in; null = not since the page was opened or a subject was picked.
// Where the rail stood when it was opened or a subject was picked; null = today's stage was already shown.
// If it stands elsewhere when the reply arrives, the learner scrolled (wheel, touch, keys or scrollbar): leave it.
let _pathScrollFrom = null;
let _pathMotionCleanup = null;
let _pathNodeInView = true;
let _railPopupCleanup = null;
let _railRedrawing = false;
let _railChapterSeen = null;

const RAIL_W = 560;
const RAIL_H = 1904;
const RAIL_X = [-130, 90, 150, 20, -140, -100, 80, 130, 10, -120, -50, 110, 140, -20];
const RAIL_POINTS = [
  ...RAIL_X.map((x, k) => ({ x: RAIL_W / 2 + x, y: RAIL_H - 90 - k * 108 })),
  { x: RAIL_W / 2, y: 330 },
];
const RAIL_ALL_POINTS = [{ x: RAIL_POINTS[0].x, y: RAIL_H + 40 }, ...RAIL_POINTS];
const RAIL_EASE = "cubic-bezier(0.16, 1, 0.3, 1)";
const RAIL_ENTER_MS = 900; // the ride of the cart; the last station has popped up by then
const RAIL_POP = "cubic-bezier(0.175, 0.885, 0.32, 1.275)";

const RAIL_MAJOR_BOSS_SVG =
  '<svg class="rail-boss-major" viewBox="0 0 200 232" stroke="var(--boss-ink)" stroke-width="5" stroke-linejoin="round" aria-hidden="true"><path fill="var(--boss-major-cloak)" d="M55 222q4-90 25-122h40q21 32 25 122q-45 14-90 0Z"/><circle cx="100" cy="72" r="46" fill="var(--boss-parchment)" stroke="var(--boss-gold-mid)" stroke-width="10"/><circle cx="100" cy="72" r="46" fill="none" stroke-width="3"/><path fill="none" d="M100 44v28l20 12" stroke-linecap="round"/><path fill="var(--boss-gold-bright)" d="M66 30l6-24 14 16 14-20 14 20 14-16 6 24q-34-12-68 0Z"/></svg>';
const RAIL_BOOK_SVG =
  '<svg viewBox="0 0 64 64" stroke="#120c08" stroke-width="3.5" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path fill="#e9c46a" d="M10 14q12-5 22 3q10-8 22-3v36q-12-5-22 3q-10-8-22-3Z"/><path fill="none" d="M32 17v36M17 24l8 2M17 32l8 2M39 26l8-2M39 34l8-2"/></svg>';
const RAIL_CART_SVG =
  '<svg viewBox="0 0 66 84" stroke="#1c120a" stroke-width="3.5" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><g class="rail-fl"><path class="rail-flame-o" fill="#ff8a2a" d="M34 4C36 17 52 22 52 38C52 50 43 58 33 58C22 58 14 50 14 40C14 33 19 28 23 25C24 30 27 31 29 31C27 21 30 11 34 4Z"/><path fill="none" d="M26 38v4M40 38v4M27 48q6 6 12 0"/></g><path fill="#8a5a3a" d="M5 52h56l-7 20H12Z"/><path fill="none" d="M10 60h46"/><circle cx="19" cy="74" r="8" fill="#b9bdd4"/><circle cx="47" cy="74" r="8" fill="#b9bdd4"/></svg>';

const RAIL_DECOR = (() => {
  let seed = 3;
  const rand = (a, b) => a + ((seed = (seed * 16807) % 2147483647) / 2147483647) * (b - a);
  let dec = "";
  for (let k = 0; k < 110; k++) {
    const x = rand(20, 540).toFixed(1);
    const y = rand(300, RAIL_H - 20).toFixed(1);
    const t = rand(0, 3) | 0;
    if (t === 0) {
      dec += `<path d="M${x} ${y}l6-16 6 16M${Number(x) + 8} ${y}l7-12 5 12" stroke="var(--rail-dec-grass)" stroke-width="3" fill="none"/>`;
    } else if (t === 1) {
      dec += `<g transform="translate(${x} ${y}) rotate(${rand(-30, 30).toFixed(1)})" opacity=".5"><rect width="22" height="28" rx="3" fill="var(--rail-dec-paper)" stroke="var(--rail-ink)" stroke-width="2"/><path d="M4 8h14M4 14h14M4 20h9" stroke="var(--rail-dec-paper-line)" stroke-width="2"/></g>`;
    } else {
      dec += `<circle cx="${x}" cy="${y}" r="${rand(1.5, 3).toFixed(2)}" fill="var(--rail-exp-hi)" opacity=".55"/>`;
    }
  }
  return dec;
})();

function isRailReducedMotion() {
  return Boolean(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
}

function railCurvePath(pts) {
  return pts.reduce((s, p, k) => {
    if (!k) return `M${p.x} ${p.y}`;
    const q = pts[k - 1];
    const m = (p.y + q.y) / 2;
    return `${s}C${q.x} ${m} ${p.x} ${m} ${p.x} ${p.y}`;
  }, "");
}

function railPointOnSeg(segIdx, t) {
  const p0 = RAIL_ALL_POINTS[segIdx];
  const p1 = RAIL_ALL_POINTS[segIdx + 1];
  const m = (p0.y + p1.y) / 2;
  const u = 1 - t;
  return {
    x: u * u * u * p0.x + 3 * u * u * t * p0.x + 3 * u * t * t * p1.x + t * t * t * p1.x,
    y: u * u * u * p0.y + 3 * u * u * t * m + 3 * u * t * t * m + t * t * t * p1.y,
  };
}

function railCartPoint(k0) {
  const pt = RAIL_POINTS[k0];
  if (k0 === 14) {
    return { x: pt.x - 110, y: pt.y + 70 };
  }
  return pt;
}

// The map is as wide as its frame, up to RAIL_W, so this is also right before the map is drawn.
function railScale() {
  const width = document.getElementById("railMid")?.clientWidth || Math.max(RAIL_W / 2, window.innerWidth - 24);
  return Math.min(1, width / RAIL_W);
}

// The two colours of the subject's tile on Home; without a subject, those of the stylesheet.
function setRailColors(subject) {
  const [c1, c2] = (subject && FocusDeskSubjectColor.assign(state.subjects)[subject.id]) || ["", ""];
  const style = document.getElementById("railWrap").style;
  style.setProperty("--rail-c1", c1);
  style.setProperty("--rail-c2", c2);
}

function closeRailPopup({ restoreFocus = false } = {}) {
  const pop = document.getElementById("railPop");
  const opener = pop ? pop._opener : null;
  if (pop) pop.remove();
  if (_railPopupCleanup) {
    _railPopupCleanup();
    _railPopupCleanup = null;
  }
  if (restoreFocus && opener && opener.isConnected && typeof opener.focus === "function") {
    opener.focus();
  }
}

function positionMapPopup(pop, s) {
  const mapEl = document.getElementById("railMap");
  if (!pop || !mapEl || pop.classList.contains("rail-pop--fixed")) return;
  const ptX = Number(pop.dataset.ptX || 0);
  const ptY = Number(pop.dataset.ptY || 0);
  const isNow = pop.dataset.isNow === "1";
  const narrow = window.innerWidth <= 899;
  const mapW = mapEl.clientWidth || RAIL_W;
  const mapH = mapEl.clientHeight || RAIL_H * s;
  const popW = pop.offsetWidth || (narrow ? 240 : 290);
  const popH = pop.offsetHeight || 148;
  const halfPopW = popW / 2;
  const rawX = ptX * s;
  const clampedX = Math.max(halfPopW + 10, Math.min(mapW - halfPopW - 10, rawX));
  const arrowPct = Math.max(14, Math.min(86, 50 + ((rawX - clampedX) / popW) * 100));
  const nodeHalf = (isNow ? 54 : 43) * (narrow ? 0.68 : 1);
  const belowTop = ptY * s + nodeHalf + 18;
  const aboveTop = ptY * s - nodeHalf - popH - 18;
  const placeAbove = belowTop + popH + 12 > mapH && aboveTop >= 10;
  pop.classList.toggle("rail-pop--above", placeAbove);
  pop.style.left = `${clampedX.toFixed(1)}px`;
  pop.style.top = `${(placeAbove ? aboveTop : belowTop).toFixed(1)}px`;
  pop.style.setProperty("--pop-arrow-x", `${arrowPct.toFixed(1)}%`);
}

function positionFixedPopup(pop, anchorEl) {
  if (!pop || !anchorEl) return;
  const rect = anchorEl.getBoundingClientRect();
  const popW = pop.offsetWidth || (window.innerWidth <= 899 ? 240 : 290);
  const popH = pop.offsetHeight || 152;
  const left = Math.max(10, Math.min(window.innerWidth - popW - 10, rect.left + rect.width / 2 - popW / 2));
  let top = rect.top - popH - 12;
  if (top < 72) top = Math.min(window.innerHeight - popH - 12, rect.bottom + 12);
  pop.style.left = `${left.toFixed(1)}px`;
  pop.style.top = `${Math.max(10, top).toFixed(1)}px`;
}

function openRailPopup({ anchorEl, inMap, pt, isNow, title, sub, lesson = "", onQuiz, onFlashcard }) {
  closeRailPopup({ restoreFocus: false });

  const pop = document.createElement("div");
  pop.id = "railPop";
  pop.className = `rail-box rail-pop${inMap ? "" : " rail-pop--fixed"}`;
  pop.setAttribute("role", "dialog");
  pop.setAttribute("aria-modal", "false");
  pop.setAttribute("aria-label", title);
  pop.tabIndex = -1;
  pop.dataset.lesson = lesson;
  pop._opener = anchorEl || null;
  pop.innerHTML = `
    <h3>${escapeHtml(title)}</h3>
    <p>${escapeHtml(sub)}</p>
    <div class="rail-pop-two">
      <button type="button" class="rail-pop-quiz">Trắc nghiệm</button>
      <button type="button" class="rail-pop-flash">Flashcard</button>
    </div>
  `;

  const quizBtn = pop.querySelector(".rail-pop-quiz");
  const flashBtn = pop.querySelector(".rail-pop-flash");
  quizBtn.onclick = () => {
    closeRailPopup({ restoreFocus: false });
    onQuiz();
  };
  flashBtn.onclick = () => {
    closeRailPopup({ restoreFocus: false });
    onFlashcard();
  };

  if (inMap) {
    const mapEl = document.getElementById("railMap");
    if (!mapEl) return;
    pop.dataset.ptX = String(pt.x);
    pop.dataset.ptY = String(pt.y);
    pop.dataset.isNow = isNow ? "1" : "0";
    mapEl.append(pop);
    positionMapPopup(pop, railScale());
    const box = pop.getBoundingClientRect();
    const seen = document.getElementById("railMid").getBoundingClientRect();
    const hidden = Math.max(0, box.bottom + 18 - seen.bottom) || Math.min(0, box.top - 10 - seen.top);
    if (hidden) {
      const behavior = isRailReducedMotion() || _railRedrawing ? "auto" : "smooth";
      document.getElementById("railMid").scrollBy({ top: hidden, behavior });
    }
  } else {
    const pageEl = document.getElementById("page-path");
    if (!pageEl) return;
    pageEl.append(pop);
    positionFixedPopup(pop, anchorEl);
  }

  if (!isRailReducedMotion() && !_railRedrawing) {
    pop.animate(
      [{ transform: "scale(0.4)", opacity: 0 }, { transform: "none", opacity: 1 }],
      { duration: 220, easing: RAIL_POP }
    );
  }

  const onKeyDown = (e) => {
    if (!document.getElementById("railPop")) return;
    if (e.key === "Escape") {
      e.preventDefault();
      closeRailPopup({ restoreFocus: true });
      return;
    }
    if (e.key === "Tab") {
      const buttons = [quizBtn, flashBtn];
      const idx = buttons.indexOf(document.activeElement);
      e.preventDefault();
      const next = e.shiftKey
        ? buttons[(idx <= 0 ? buttons.length : idx) - 1]
        : buttons[(idx + 1) % buttons.length];
      next.focus();
    }
  };

  const onPointerDown = (e) => {
    if (pop.contains(e.target)) return;
    if (anchorEl && anchorEl.contains(e.target)) return;
    closeRailPopup({ restoreFocus: false });
  };

  document.addEventListener("keydown", onKeyDown);
  document.addEventListener("pointerdown", onPointerDown, true);
  _railPopupCleanup = () => {
    document.removeEventListener("keydown", onKeyDown);
    document.removeEventListener("pointerdown", onPointerDown, true);
  };

  quizBtn.focus({ preventScroll: true });
}

function placeRailItems(s = railScale()) {
  document.querySelectorAll("#railMap [data-x]").forEach((el) => {
    el.style.left = `${(Number(el.dataset.x) * s).toFixed(1)}px`;
    el.style.top = `${(Number(el.dataset.y) * s).toFixed(1)}px`;
  });
  const cartEl = document.getElementById("railCart");
  if (cartEl && cartEl.dataset.cartIdx !== undefined) {
    const k0 = Number(cartEl.dataset.cartIdx);
    const pt = railCartPoint(k0);
    cartEl.style.transform = `translate(${(pt.x * s).toFixed(1)}px,${(pt.y * s).toFixed(1)}px)`;
  }
  const pop = document.getElementById("railPop");
  if (pop) {
    if (pop.classList.contains("rail-pop--fixed")) positionFixedPopup(pop, pop._opener);
    else positionMapPopup(pop, s);
  }
}

function teardownPathMotion() {
  if (_pathMotionCleanup) {
    _pathMotionCleanup();
    _pathMotionCleanup = null;
  }
}

function updatePathMotionState() {
  const mid = document.getElementById("railMid");
  if (!mid) return;
  const pagePath = document.getElementById("page-path");
  const isPageOpen = Boolean(pagePath && pagePath.classList.contains("active"));
  const isStudyOpen =
    document.body.classList.contains("study-open") || document.body.classList.contains("boss-open");
  const reduced = isRailReducedMotion();
  const shouldRun = isPageOpen && !isStudyOpen && !document.hidden && _pathNodeInView && !reduced;
  mid.classList.toggle("motion-paused", !shouldRun);
}

function setupPathMotion(midEl, activeEl) {
  teardownPathMotion();
  if (!midEl) return;

  const rect = activeEl ? activeEl.getBoundingClientRect() : null;
  _pathNodeInView = rect ? rect.bottom >= 0 && rect.top <= window.innerHeight : true;

  let observer = null;
  if (activeEl && typeof IntersectionObserver === "function") {
    observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          _pathNodeInView = entry.isIntersecting;
        }
        updatePathMotionState();
      },
      { threshold: 0.05 }
    );
    observer.observe(activeEl);
  }

  const onVisibility = () => updatePathMotionState();
  document.addEventListener("visibilitychange", onVisibility);

  const onResize = () => placeRailItems();
  window.addEventListener("resize", onResize);
  // With less movement a new width is reached a moment after the resize event (every change is a short transition).
  const widthObserver = new ResizeObserver(onResize);
  widthObserver.observe(midEl);

  const mql = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : null;
  const onMotionPref = () => updatePathMotionState();
  if (mql) {
    if (typeof mql.addEventListener === "function") mql.addEventListener("change", onMotionPref);
    else if (typeof mql.addListener === "function") mql.addListener(onMotionPref);
  }

  updatePathMotionState();

  _pathMotionCleanup = () => {
    if (observer) observer.disconnect();
    document.removeEventListener("visibilitychange", onVisibility);
    window.removeEventListener("resize", onResize);
    widthObserver.disconnect();
    if (mql) {
      if (typeof mql.removeEventListener === "function") mql.removeEventListener("change", onMotionPref);
      else if (typeof mql.removeListener === "function") mql.removeListener(onMotionPref);
    }
  };
}

function renderPathGameStats() {
  const s = getNormalizedGameStats();
  const known = Boolean(state.game);
  const levelNumEl = document.getElementById("pathLevelNum");
  const expTextEl = document.getElementById("pathExpText");
  const expBarEl = document.getElementById("pathExpProgressBar");
  const expFillEl = document.getElementById("railExpBarFill");
  if (levelNumEl) levelNumEl.textContent = known ? String(s.level) : "–";
  if (expTextEl) expTextEl.textContent = known ? `${s.expInto} / ${s.expForNext} XP` : "– XP";
  if (expBarEl) expBarEl.setAttribute("aria-valuenow", String(Math.round(s.ratio * 100)));
  if (expFillEl) expFillEl.style.transform = `scaleX(${s.ratio.toFixed(4)})`;

  const streakEl = document.getElementById("pathStreakCount");
  if (streakEl) {
    const days = known ? s.streak : state.bootstrap?.streak;
    streakEl.textContent = days == null ? "–" : String(Number(days) || 0);
  }
}

function pathPageOpened() {
  _pathEnteredAt = null;
  FocusDeskMotion.enterPathSide(document.getElementById("page-path"));
  const midEl = document.getElementById("railMid");
  // The rail of last time is still there: it fills in at once, and the reply draws it again only if it says something new.
  if (_pathShownFor === state.activeSubjectId && railDrawn()) {
    const scale = railScale(); // the window may have changed while another page was open
    placeRailItems(scale);
    midEl.scrollTop = railTodayTop(Number(document.getElementById("railCart").dataset.cartIdx), scale, midEl.clientHeight);
    enterRail(scale);
  }
  _pathScrollFrom = midEl.scrollTop;
}

function railDrawn() {
  return Boolean(document.getElementById("railMap"));
}

// Today's stage stands low in the window, the days to come above it.
function railTodayTop(k0, scale, height) {
  return RAIL_POINTS[k0].y * scale - height * (k0 === 14 ? 0.9 : 0.62);
}

// Once for every opening of the page and every subject picked. A rail drawn anew meanwhile goes on where the last one was.
function enterRail(scale) {
  const pageEl = document.getElementById("page-path");
  if (!pageEl.classList.contains("active")) return;
  const now = performance.now();
  _pathEnteredAt ??= now;
  const late = now - _pathEnteredAt;
  if (late > RAIL_ENTER_MS) return;
  FocusDeskMotion.enterRail(pageEl, late);
  if (!FocusDeskMotion.calm()) rideCartIn(scale, late);
}

function pathPageLeft() {
  _pathLoadSeq += 1; // a reply still on its way must not draw, nor start the motion again
  teardownPathMotion(); // set up again when the rail is drawn
  document.getElementById("railMid")?.classList.add("motion-paused");
  _pathScrollFrom = null;
  closeRailPopup({ restoreFocus: false });
}

function leavePathOfAccount() {
  teardownPathMotion();
  closeRailPopup({ restoreFocus: false });
  _railPopupCleanup = null;
  _railRedrawing = false;
  _pathShownFor = null;
  _pathDrawn = null;
  _pathEnteredAt = null;
  _railChapterSeen = null;
  const contentEl = document.getElementById("pathContent");
  if (contentEl) contentEl.style.minHeight = "";
  const tagEl = document.getElementById("railTag");
  if (tagEl) {
    tagEl.textContent = "";
    tagEl.classList.add("hidden");
  }
  const docsBtn = document.getElementById("railDocsBtn");
  if (docsBtn) docsBtn.disabled = true;
  const freeBtn = document.getElementById("practiceStartBtn");
  if (freeBtn) freeBtn.disabled = true;
  renderPathSide(null);
  renderPathGameStats();
}

function openBossBattle() {
  if (!state.activeSubjectId || !window.FocusDeskBossUI) return;
  window.FocusDeskBossUI.openForSubject(state.activeSubjectId);
}

function describeBossStatusLine(bossData) {
  if (!bossData || bossData.available || bossData.battle) return "";
  const kindLabel = bossData.kind === "main" ? "boss chính" : "boss phụ";
  if (bossData.reason === "NOT_YET") {
    return `Còn ${Number(bossData.days_left || 0)} ngày học tới ${kindLabel}`;
  }
  if (bossData.reason === "REMATCH_LATER") {
    return `Cần thêm 1 ngày học sau trận thua để đấu lại ${kindLabel}`;
  }
  if (bossData.reason === "NOT_ENOUGH_QUESTIONS") {
    const minQ = Number(bossData.rules && bossData.rules.min_questions) || 8;
    return `Chưa đủ ${minQ} câu hỏi đã làm để mở ${kindLabel}`;
  }
  return "";
}

function selectPathSubject(subjectId) {
  closeRailPopup({ restoreFocus: false });
  if (state.activeSubjectId === Number(subjectId)) {
    pathPageOpened(); // the open one again: it fills in like the open tab tapped again
    loadPathPage();
    return;
  }
  _pathScrollFrom = document.getElementById("railMid").scrollTop;
  FocusDeskMotion.enterPathSide(document.getElementById("page-path"));
  chooseSubject(Number(subjectId));
}

function renderPathSide(subject, info = {}) {
  const iconEl = document.getElementById("pathActiveSubjectIcon");
  const nameEl = document.getElementById("pathActiveSubjectName");
  const docsBtn = document.getElementById("railDocsBtn");
  const freeBtn = document.getElementById("practiceStartBtn");

  if (iconEl) {
    iconEl.innerHTML = subject
      ? FocusDeckIcons.subjectSvg(subject.icon, { size: 36 })
      : RAIL_BOOK_SVG;
  }
  if (nameEl) {
    nameEl.textContent = subject ? String(subject.name || "") : "Chưa chọn môn";
  }
  setRailColors(subject);
  if (subject) {
    if (docsBtn) {
      docsBtn.disabled = false;
      docsBtn.onclick = () => openSubjectDetail(Number(subject.id) || 0);
    }
    if (freeBtn) {
      freeBtn.disabled = false;
      freeBtn.onclick = () => {
        openRailPopup({
          anchorEl: freeBtn,
          inMap: false,
          title: "Ôn tự do",
          sub: "Chọn chế độ ôn tập mọi lúc",
          onQuiz: () => startPracticeSession("quiz"),
          onFlashcard: () => startFreeFlashcards(state.activeSubjectId),
        });
      };
    }
  } else {
    if (docsBtn) {
      docsBtn.disabled = true;
      docsBtn.onclick = null;
    }
    if (freeBtn) {
      freeBtn.disabled = true;
      freeBtn.onclick = null;
    }
  }

  // Donut: correct / answers
  const arcEl = document.getElementById("railDonutArc");
  const pctEl = document.getElementById("railDonutPct");
  const cntEl = document.getElementById("railDonutCount");
  const subEl = document.getElementById("railDonutSub");
  const answers = typeof info.answers === "number" ? info.answers : null;
  const correct = typeof info.correct === "number" ? info.correct : null;
  const circum = 144.5;

  if (answers === null || correct === null) {
    if (arcEl) arcEl.setAttribute("stroke-dashoffset", String(circum));
    if (pctEl) pctEl.textContent = "–";
    if (cntEl) cntEl.textContent = "–";
    if (subEl) subEl.textContent = "Chưa có dữ liệu";
  } else if (answers === 0) {
    if (arcEl) arcEl.setAttribute("stroke-dashoffset", String(circum));
    if (pctEl) pctEl.textContent = "–";
    if (cntEl) cntEl.textContent = "Chưa có câu nào";
    if (subEl) subEl.textContent = "";
  } else {
    const pct = Math.max(0, Math.min(100, Math.round((correct / answers) * 100)));
    if (arcEl) arcEl.setAttribute("stroke-dashoffset", (circum * (1 - pct / 100)).toFixed(1));
    if (pctEl) pctEl.textContent = `${pct}%`;
    if (cntEl) cntEl.textContent = `${correct} câu`;
    if (subEl) subEl.textContent = `đúng trên ${answers} lượt`;
  }

  // Hourglass & 15 diamonds
  const prefixEl = document.getElementById("railCountPrefix");
  const numEl = document.getElementById("railCountNum");
  const unitEl = document.getElementById("railCountUnit");
  const kindEl = document.getElementById("railCountKind");
  const daysEl = document.getElementById("railDaysGrid");

  const rail = info.rail || null;
  const bossKnown = Boolean(info.bossKnown && rail);
  if (!bossKnown) {
    if (prefixEl) prefixEl.textContent = "Còn";
    if (numEl) numEl.textContent = "–";
    if (unitEl) unitEl.textContent = " ngày";
    if (kindEl) kindEl.textContent = "tới boss";
    if (daysEl) {
      daysEl.innerHTML = Array.from({ length: 15 }, () => "<i></i>").join("");
    }
  } else {
    const n = rail.daysLeft;
    const bossLabel = rail.kind === "main" ? "boss chính" : "boss phụ";
    if (n > 0) {
      if (prefixEl) prefixEl.textContent = "Còn";
      if (numEl) numEl.textContent = String(n);
      if (unitEl) unitEl.textContent = " ngày";
      if (kindEl) kindEl.textContent = `tới ${bossLabel}`;
    } else if (info.bossReason === "REMATCH_LATER") {
      if (prefixEl) prefixEl.textContent = "Còn";
      if (numEl) numEl.textContent = "1";
      if (unitEl) unitEl.textContent = " ngày";
      if (kindEl) kindEl.textContent = `đấu lại ${bossLabel}`;
    } else if (info.bossReason === "NOT_ENOUGH_QUESTIONS") {
      if (prefixEl) prefixEl.textContent = `Gặp ${bossLabel} khi`;
      if (numEl) numEl.textContent = String(info.bossMinQuestions);
      if (unitEl) unitEl.textContent = " câu";
      if (kindEl) kindEl.textContent = "đã làm của môn";
    } else {
      if (prefixEl) prefixEl.textContent = "Đến lượt:";
      if (numEl) numEl.textContent = "Nay";
      if (unitEl) unitEl.textContent = "";
      if (kindEl) kindEl.textContent = `đánh ${bossLabel}`;
    }
    if (daysEl) {
      const doneDiamonds = rail.stages.map(
        (st) => `<i class="${st.state === "done" || (st.state === "now" && !st.tomorrow && rail.todayDone) ? "d" : ""}"></i>`
      );
      doneDiamonds.push("<i></i>");
      daysEl.innerHTML = doneDiamonds.join("");
    }
  }

  renderPathGameStats();
}

function renderPathError(subject, message) {
  teardownPathMotion();
  closeRailPopup({ restoreFocus: false });
  const contentEl = document.getElementById("pathContent");
  contentEl.style.minHeight = "";
  contentEl.innerHTML = `<div class="rail-box rail-empty-card"><p>${escapeHtml(message)}</p></div>`;
  const tagEl = document.getElementById("railTag");
  if (tagEl) tagEl.classList.add("hidden");
  renderPathSide(subject);
}

async function loadPathPage(options = {}) {
  const subjectId = state.activeSubjectId;
  const reqId = ++_pathLoadSeq;
  const snap = FocusDeskSession.snapshot(
    () => state.activeSubjectId === subjectId && _pathLoadSeq === reqId
  );
  const pillsEl = document.getElementById("pathSubjectPills");
  const contentEl = document.getElementById("pathContent");
  if (!options.preserveHint) {
    hidePracticeHint();
  }

  if (FocusDeskNewAccount.drawMap()) {
    _pathShownFor = null;
    return;
  }
  if (state.subjects.length === 0) {
    closeRailPopup({ restoreFocus: false });
    teardownPathMotion();
    pillsEl.innerHTML = "";
    contentEl.style.minHeight = "";
    contentEl.innerHTML = `
      <div class="rail-box rail-empty-card">
        <h3>Chưa có môn học nào</h3>
        <p>Tạo môn học và upload tài liệu ở Trang chủ để mở khóa đường ray Day 0.</p>
        <button type="button" class="btn btn-primary" onclick="switchTab('home'); openAddSubjectModal();">+ Tạo môn ngay</button>
      </div>
    `;
    const tagEl = document.getElementById("railTag");
    if (tagEl) tagEl.classList.add("hidden");
    renderPathSide(null);
    _pathShownFor = null;
    return;
  }

  const subject = state.subjects.find((s) => s.id === subjectId);
  const pillAt = [...pillsEl.children].indexOf(document.activeElement);
  pillsEl.innerHTML = state.subjects
    .map(
      (s) => `
      <button type="button" class="subj-pill ${s.id === subjectId ? "active on" : ""}"
              title="${escapeHtml(s.name)}"
              onclick="selectPathSubject(${Number(s.id) || 0})">
        ${FocusDeckIcons.subjectSvg(s.icon)}<span>${escapeHtml(s.name)}</span>
      </button>
    `
    )
    .join("");
  pillsEl.children[pillAt]?.focus({ preventScroll: true });
  const onPill = pillsEl.querySelector(".active");
  if (onPill) { // the row scrolls sideways on phones, up and down on wide windows
    pillsEl.scrollLeft = onPill.offsetLeft - pillsEl.offsetLeft - 8;
    pillsEl.scrollTop = onPill.offsetTop - pillsEl.offsetTop - 8;
  }

  // The rail of the same subject stays, with its open popup, until the new numbers are here.
  if (_pathShownFor !== subjectId) {
    _pathEnteredAt = null;
    closeRailPopup({ restoreFocus: false });
    document.getElementById("railTag")?.classList.add("hidden");
  }
  if (_pathShownFor !== subjectId || !railDrawn()) {
    if (contentEl.offsetHeight > 0) contentEl.style.minHeight = `${contentEl.offsetHeight}px`;
    contentEl.innerHTML = '<div class="rail-box rail-empty-card"><p>Đang tải đường ray…</p></div>';
  }
  if (_pathShownFor !== subjectId) {
    renderPathSide(subject);
    if (_pathScrollFrom === null) {
      const mid = document.getElementById("railMid");
      _pathScrollFrom = mid ? mid.scrollTop : 0;
    }
  }
  _pathShownFor = subjectId;

  try {
    const askedAt = Date.now();
    const bossPromise = navigator.onLine
      ? api(`/api/boss?subject_id=${subjectId}`, {}, snap).catch(() => null)
      : Promise.resolve(null);
    const [data, liveBoss] = await Promise.all([
      api(`/api/subjects/${subjectId}/path`, {}, snap),
      bossPromise,
    ]);
    if (!FocusDeskSession.isCurrent(snap)) return;
    let bossData = liveBoss;
    if (window.FocusDeckDB) {
      FocusDeckDB.setMeta(`path_${subjectId}`, data, snap.owner).catch(() => {});
      if (bossData) {
        FocusDeckDB.setMeta(`boss_${subjectId}`, bossData, snap.owner).catch(() => {});
      } else {
        bossData = await FocusDeckDB.getMeta(`boss_${subjectId}`, null).catch(() => null);
        if (!FocusDeskSession.isCurrent(snap)) return;
      }
      if (Array.isArray(data.sessions) && typeof FocusDeckDB.saveSessions === "function") {
        FocusDeckDB.saveSessions(data.sessions, snap.owner, askedAt).then(() => refreshDailyPlan()).catch(() => {});
      }
    }
    FocusDeskSession.commitIfCurrent(snap, () => {
      renderLearningPath(data, bossData);
    });
  } catch (err) {
    if (!FocusDeskSession.isCurrent(snap)) return;
    const isOfflineErr = !navigator.onLine || !err.status || err.status >= 502;
    const [offlineData, cachedBoss] =
      isOfflineErr && window.FocusDeckDB
        ? await Promise.all([
            buildOfflinePathData(subjectId).catch(() => null),
            FocusDeckDB.getMeta(`boss_${subjectId}`, null).catch(() => null),
          ])
        : [null, null];
    FocusDeskSession.commitIfCurrent(snap, () => {
      if (offlineData) {
        renderLearningPath(offlineData, cachedBoss);
      } else {
        renderPathError(subject, err.message);
      }
    });
  }
}

async function getCachedSessionsForSubject(subjectId) {
  if (!window.FocusDeckDB) return [];
  const subjNum = Number(subjectId);
  const [cachedPath, idbSessions] = await Promise.all([
    FocusDeckDB.getMeta(`path_${subjNum}`, null).catch(() => null),
    typeof FocusDeckDB.getSessions === "function" ? FocusDeckDB.getSessions(subjNum).catch(() => []) : Promise.resolve([]),
  ]);
  const byDay = new Map();
  const mergeList = (list) => {
    if (!Array.isArray(list)) return;
    for (const s of list) {
      if (!s || typeof s.day_number !== "number") continue;
      const prev = byDay.get(s.day_number);
      if (!prev) {
        byDay.set(s.day_number, { ...s });
      } else {
        const prevDone = prev.status === "completed";
        const curDone = s.status === "completed";
        const prevComp = Number(prev.completed_questions || 0);
        const curComp = Number(s.completed_questions || 0);
        if ((!prevDone && curDone) || (prevDone === curDone && curComp >= prevComp)) {
          byDay.set(s.day_number, { ...prev, ...s });
        }
      }
    }
  };
  if (cachedPath && Array.isArray(cachedPath.sessions)) mergeList(cachedPath.sessions);
  mergeList(idbSessions);
  return Array.from(byDay.values()).sort((a, b) => a.day_number - b.day_number);
}

async function buildOfflinePathData(subjectId) {
  if (!window.FocusDeckDB) return null;
  const subjNum = Number(subjectId);
  const [cachedPath, subjects, sessions, docs, questions, pendingIds] = await Promise.all([
    FocusDeckDB.getMeta(`path_${subjNum}`, null).catch(() => null),
    FocusDeckDB.getSubjects().catch(() => []),
    getCachedSessionsForSubject(subjNum),
    FocusDeckDB.getDocuments(subjNum).catch(() => []),
    FocusDeckDB.getQuestions(subjNum).catch(() => []),
    FocusDeckDB.getPendingAnswerQuestionIds(),
  ]);
  const row =
    subjects.find((s) => Number(s.id) === subjNum) || state.subjects.find((s) => Number(s.id) === subjNum);
  const subj = (cachedPath && cachedPath.subject) || row;
  if (!subj) return null;

  const activeQuestions = Array.isArray(questions) ? questions.filter((q) => !q.is_reported) : [];
  const todayStr = localToday();
  const dueCount = activeQuestions.filter(
    (q) => !pendingIds.has(q.id) && q.next_review_date && q.next_review_date <= todayStr
  ).length;
  const maxDay = sessions.length > 0 ? sessions[sessions.length - 1].day_number : -1;
  const chunkCount =
    cachedPath && typeof cachedPath.chunk_count === "number"
      ? cachedPath.chunk_count
      : docs.length > 0 || activeQuestions.length > 0 || sessions.length > 0
      ? 1
      : 0;

  return {
    subject: subj,
    days: cachedPath && Array.isArray(cachedPath.days) ? FocusDeskRail.upToDate(cachedPath.days, row) : null, // null = not known on this device
    answers: cachedPath && typeof cachedPath.answers === "number" ? cachedPath.answers : null,
    correct: cachedPath && typeof cachedPath.correct === "number" ? cachedPath.correct : null,
    chunk_count: chunkCount,
    total_questions: activeQuestions.length > 0 ? activeQuestions.length : (cachedPath ? cachedPath.total_questions || 0 : 0),
    due_review_count: activeQuestions.length > 0 ? dueCount : (cachedPath ? cachedPath.due_review_count || 0 : 0),
    daily_gen_used: cachedPath ? cachedPath.daily_gen_used || 0 : 0,
    daily_gen_limit: cachedPath ? cachedPath.daily_gen_limit || 25 : 25,
    sessions,
    latest_day: maxDay,
    next_day_number: maxDay + 1,
    _offline: true,
  };
}

function resolveStagePopupSpec(stage, data) {
  const safeSubjId = Number(data.subject && data.subject.id) || Number(state.activeSubjectId) || 0;
  const sessions = Array.isArray(data.sessions) ? data.sessions : [];
  const days = Array.isArray(data.days) ? data.days : [];

  if (!stage || stage.state === "now") {
    const firstIncomplete = window.FocusDeskDayLock
      ? FocusDeskDayLock.getFirstIncompleteDay(sessions)
      : sessions.length;
    const targetDay = Number(firstIncomplete) || 0;
    const sess = sessions.find((s) => Number(s.day_number) === targetDay) || null;
    const maxExisting = sessions.length > 0 ? Number(sessions[sessions.length - 1].day_number) : -1;
    const dayParam = sess ? targetDay : maxExisting < targetDay ? null : targetDay;
    const remaining = sess ? Math.max(0, (Number(sess.total_questions) || 0) - (Number(sess.completed_questions) || 0)) : 0;
    return {
      title: stage && !stage.tomorrow ? `Ngày ${stage.day}` : "Bài hôm nay",
      sub: remaining > 0 ? `Còn ${remaining} câu` : "Bài mới",
      lesson: targetDay,
      onQuiz: () => launchDaySession(safeSubjId, dayParam, "quiz"),
      onFlashcard: () => launchDaySession(safeSubjId, dayParam, "flashcard"),
    };
  }

  if (stage.lessonDay !== null && stage.lessonDay !== undefined) {
    const lessonNum = Number(stage.lessonDay);
    const sess = sessions.find((s) => Number(s.day_number) === lessonNum) || null;
    let sub;
    if (sess) {
      sub = `Đã xong · đúng ${Number(sess.correct_count) || 0}/${Number(sess.total_questions) || 0} câu`;
    } else {
      const dayRow = days[stage.day - 1] || null;
      sub =
        dayRow && Number(dayRow.answers) > 0
          ? `Đã xong · đúng ${Number(dayRow.correct) || 0}/${Number(dayRow.answers)} câu`
          : "Đã xong · ôn lại";
    }
    return {
      title: `Ngày ${stage.day}`,
      sub,
      lesson: lessonNum,
      onQuiz: () => launchDaySession(safeSubjId, lessonNum, "quiz", stage.day),
      onFlashcard: () => launchDaySession(safeSubjId, lessonNum, "flashcard", stage.day),
    };
  }

  const dayRow = days[stage.day - 1] || null;
  const sub =
    dayRow && Number(dayRow.answers) > 0
      ? `Đã xong · đúng ${Number(dayRow.correct) || 0}/${Number(dayRow.answers)} câu`
      : "Đã xong · ôn lại";
  return {
    title: `Ngày ${stage.day}`,
    sub,
    onQuiz: () => startPracticeSession("quiz"),
    onFlashcard: () => startPracticeSession("flashcard"),
  };
}

function rideCartIn(s, late) {
  const cartEl = document.getElementById("railCart");
  const k0 = Number(cartEl.dataset.cartIdx);
  const endSeg = k0 + 1;
  const startSeg = Math.max(0, endSeg - 2);
  const frames = [];
  for (let n = 0; n <= 24; n++) {
    const frac = n / 24;
    const pos = startSeg + (endSeg - startSeg) * frac;
    const seg = Math.min(endSeg - 1, Math.floor(pos));
    const t = pos >= endSeg ? 1 : pos - seg;
    const pt = railPointOnSeg(seg, t);
    if (k0 === 14 && frac > 0.7) {
      const blend = (frac - 0.7) / 0.3;
      pt.x -= 110 * blend;
      pt.y += 70 * blend;
    }
    frames.push({ transform: `translate(${(pt.x * s).toFixed(1)}px,${(pt.y * s).toFixed(1)}px)` });
  }
  cartEl.animate(frames, { duration: RAIL_ENTER_MS, delay: -late, easing: "ease-in-out" });
}

function announceChapter() {
  if (isRailReducedMotion()) return;
  document.getElementById("railTag").animate(
    [
      { transform: "translateY(60px) scale(2.4)", opacity: 0 },
      { transform: "translateY(60px) scale(2.2)", opacity: 1, offset: 0.35 },
      { transform: "translateY(60px) scale(2.2)", opacity: 1, offset: 0.7 },
      { transform: "none", opacity: 1 },
    ],
    { duration: 1500, easing: RAIL_EASE }
  );
}

function renderLearningPath(data, bossData = null) {
  const contentEl = document.getElementById("pathContent");
  const tagEl = document.getElementById("railTag");
  const midEl = document.getElementById("railMid");
  const subj = data.subject || {};
  const safeSubjId = Number(subj.id) || 0;
  const sessions = Array.isArray(data.sessions) ? data.sessions : [];
  const days = Array.isArray(data.days) ? data.days : [];
  const chunkCount = Number(data.chunk_count) || 0;
  const totalQuestions = Number(data.total_questions) || 0;
  const hasDocs = chunkCount > 0 || sessions.length > 0 || totalQuestions > 0 || days.length > 0;

  const drawn = JSON.stringify([data, bossData, localToday()]);
  const same = drawn === _pathDrawn && railDrawn();
  _pathDrawn = drawn;

  const openStage = same ? null : document.querySelector("#railMap #railPop")?._opener;
  const onFlashcard = Boolean(document.activeElement?.classList.contains("rail-pop-flash"));
  const held = same ? null : document.activeElement?.closest("#railMap button");
  const heldAt = held && (held.id ? `#${held.id}` : `[data-stage="${Number(held.dataset.stage)}"]`);
  if (openStage) closeRailPopup({ restoreFocus: false });

  if (!Array.isArray(data.days)) {
    teardownPathMotion();
    contentEl.style.minHeight = "";
    contentEl.innerHTML = `
      <div class="rail-box rail-empty-card">
        <h3>Chưa có dữ liệu ngoại tuyến</h3>
        <p>Đang ngoại tuyến và chưa có đường ray đã lưu cho môn này. ${
          sessions.length > 0 ? "Bài đã tải vẫn học được." : "Hãy kết nối mạng để tải về trước."
        }</p>
        ${sessions.length > 0 ? '<button type="button" id="nextDayBtn" class="btn btn-primary">Bài hôm nay</button>' : ""}
      </div>
    `;
    const lessonBtn = document.getElementById("nextDayBtn");
    if (lessonBtn) {
      lessonBtn.onclick = () => openRailPopup({ anchorEl: lessonBtn, inMap: false, ...resolveStagePopupSpec(null, data) });
    }
    if (tagEl) tagEl.classList.add("hidden");
    renderPathSide(subj, {
      answers: typeof data.answers === "number" ? data.answers : null,
      correct: typeof data.correct === "number" ? data.correct : null,
      bossKnown: false,
    });
    return;
  }

  if (!hasDocs) {
    teardownPathMotion();
    contentEl.style.minHeight = "";
    contentEl.innerHTML = `
      <div class="rail-box rail-empty-card">
        <h3>Day 0 • Nạp tài liệu</h3>
        <p>Chạm để nạp PDF / Word / PPTX</p>
        <button type="button" class="btn btn-primary" onclick="openSubjectDetail(${safeSubjId})">Nạp tài liệu</button>
      </div>
    `;
    if (tagEl) tagEl.classList.add("hidden");
    renderPathSide(subj, {
      answers: typeof data.answers === "number" ? data.answers : 0,
      correct: typeof data.correct === "number" ? data.correct : 0,
      bossKnown: false,
    });
    return;
  }

  const daysPerBoss =
    bossData && bossData.rules && Number(bossData.rules.days_per_boss) >= 2
      ? Number(bossData.rules.days_per_boss)
      : 15;
  const rail = FocusDeskRail.chapter({
    number: bossData && Number(bossData.number) >= 1 ? Number(bossData.number) : null,
    days,
    today: localToday(),
    daysPerBoss,
  });

  // Read before anything is written: every read after a write makes the browser lay out the page once more.
  const scale = railScale();
  const { scrollTop: prevScrollTop, clientHeight: midHeight } = midEl;
  const chapterGrew = Boolean(
    _railChapterSeen &&
      _railChapterSeen.subjectId === safeSubjId &&
      rail.number > _railChapterSeen.number
  );
  _railChapterSeen = { subjectId: safeSubjId, number: rail.number };
  const bossReady = Boolean(bossData && (bossData.available || bossData.battle));
  if (!same) drawRail(rail, data, bossData, bossReady);
  placeRailItems(scale);

  renderPathSide(subj, {
    answers: typeof data.answers === "number" ? data.answers : null,
    correct: typeof data.correct === "number" ? data.correct : null,
    rail,
    bossKnown: Boolean(bossData),
    bossReason: bossReady ? null : bossData?.reason,
    bossMinQuestions: Number(bossData?.rules?.min_questions) || 8,
  });

  // To today's stage, unless this is a refresh or the reader has scrolled since the subject was chosen.
  const toToday = chapterGrew || (_pathScrollFrom !== null && Math.abs(prevScrollTop - _pathScrollFrom) < 4);
  _pathScrollFrom = null;
  midEl.scrollTop = toToday ? railTodayTop(rail.cart, scale, midHeight) : prevScrollTop;
  enterRail(scale);
  if (chapterGrew) announceChapter();
  const mapEl = document.getElementById("railMap");
  if (heldAt && !openStage) mapEl.querySelector(heldAt)?.focus({ preventScroll: true });
  if (openStage) {
    const again = openStage.dataset.stage
      ? mapEl.querySelector(`[data-stage="${Number(openStage.dataset.stage)}"]:not(.lock)`)
      : mapEl.querySelector(".rail-today-btn");
    _railRedrawing = true;
    if (again) again.click();
    _railRedrawing = false;
    if (onFlashcard) document.querySelector("#railPop .rail-pop-flash")?.focus();
  }

  const activeLoopEl =
    document.querySelector("#railMap .rail-node.now") || document.getElementById("railCart");
  setupPathMotion(midEl, activeLoopEl);
}

function drawRail(rail, data, bossData, bossReady) {
  const contentEl = document.getElementById("pathContent");
  const tagEl = document.getElementById("railTag");
  if (tagEl) {
    tagEl.textContent = `Chương ${rail.number} · ngày ${rail.first}–${rail.bossDay}`;
    tagEl.classList.remove("hidden");
  }

  const k0 = rail.cart;
  const fullPath = railCurvePath(RAIL_ALL_POINTS);
  const litPath = railCurvePath(RAIL_ALL_POINTS.slice(0, k0 + 2));
  const isMajor = rail.kind === "main";
  const bossName = isMajor ? "Giám Khảo Đồng Hồ" : "Kẻ Lãng Quên";
  const bossSub = `${isMajor ? "Boss chính" : "Boss phụ"} · ngày ${rail.bossDay}`;
  const bossStatusText = describeBossStatusLine(bossData);
  const bossAria = bossStatusText ? `${bossName} · ${bossSub} · ${bossStatusText}` : `${bossName} · ${bossSub}`;

  contentEl.style.minHeight = "";
  contentEl.innerHTML = `
    <div class="rail-map" id="railMap">
      <svg viewBox="0 0 ${RAIL_W} ${RAIL_H}" aria-hidden="true">
        ${RAIL_DECOR}
        <ellipse cx="${RAIL_W / 2}" cy="300" rx="190" ry="44" fill="var(--rail-platform)" stroke="var(--rail-ink)" stroke-width="6"/>
        <path d="${fullPath}" fill="none" stroke="var(--rail-ink)" stroke-width="50" stroke-linecap="round"/>
        <path d="${fullPath}" fill="none" stroke="var(--rail-road-dirt)" stroke-width="40" stroke-dasharray="12 18"/>
        <path d="${fullPath}" fill="none" stroke="var(--rail-ink)" stroke-width="30"/>
        <path d="${fullPath}" fill="none" stroke="var(--rail-road-metal)" stroke-width="24"/>
        <path d="${fullPath}" fill="none" stroke="var(--rail-ink)" stroke-width="16"/>
        <path d="${fullPath}" fill="none" stroke="var(--rail-road-core)" stroke-width="12"/>
        <path id="railLit" d="${litPath}" fill="none" stroke="var(--rail-c1)" stroke-width="6" stroke-linecap="round"/>
      </svg>
      <button type="button" class="rail-boss${bossReady ? " ready" : ""}" id="railBossBtn" aria-label="${escapeHtml(bossAria)}">
        ${isMajor ? RAIL_MAJOR_BOSS_SVG : `<img class="rail-boss-img" src="/assets/boss/idle.webp" alt="${escapeHtml(bossName)}"/>`}
        <b>${escapeHtml(bossName)}</b>
        <small>${escapeHtml(bossSub)}</small>
      </button>
      <div class="rail-cart" id="railCart" data-cart-idx="${k0}" aria-hidden="true">${RAIL_CART_SVG}</div>
    </div>
  `;

  const mapEl = document.getElementById("railMap");
  const bossBtn = document.getElementById("railBossBtn");
  if (bossBtn) bossBtn.onclick = () => openBossBattle();

  const atMap = (el, x, y) => {
    el.dataset.x = String(x);
    el.dataset.y = String(y);
    mapEl.append(el);
    return el;
  };

  rail.stages.forEach((stage, k) => {
    const pt = RAIL_POINTS[k];
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `rail-node ${stage.state}`;
    btn.dataset.stage = String(stage.day);
    btn.dataset.state = stage.state;
    if (stage.lessonDay !== null && stage.lessonDay !== undefined) {
      btn.dataset.lessonDay = String(stage.lessonDay);
    }
    const known = { done: "đã xong", now: stage.tomorrow ? "ngày mai" : "hôm nay", lock: "chưa mở" }[stage.state];
    btn.setAttribute("aria-label", `Ngày ${stage.day}, ${known}${stage.stars > 0 ? `, ${stage.stars} sao` : ""}`);

    if (stage.state === "done") {
      const starsHtml = stage.stars > 0 ? `<span class="rail-stars" aria-hidden="true">${"★".repeat(stage.stars)}</span>` : "";
      btn.innerHTML = `${FocusDeckIcons.svg("check")}${starsHtml}`;
    } else if (stage.state === "now") {
      btn.id = "nextDayBtn";
      const starsHtml = rail.todayDone && stage.stars > 0 ? `<span class="rail-stars" aria-hidden="true">${"★".repeat(stage.stars)}</span>` : "";
      btn.innerHTML = `${stage.day}${starsHtml}`;
    } else {
      btn.setAttribute("aria-disabled", "true");
      btn.innerHTML = FocusDeckIcons.svg("lock");
    }

    btn.onclick = () => {
      if (stage.state === "lock") {
        if (!isRailReducedMotion()) {
          btn.animate(
            [0, -10, 8, -5, 0].map((dx) => ({ transform: `translateX(${dx}px)` })),
            { duration: 300 }
          );
        }
        const wait = stage.day - rail.today;
        showToast(wait > 1 ? `Chặng này mở sau ${wait} ngày học nữa.` : "Chặng này mở vào ngày học sau.", 3500);
        return;
      }
      const spec = resolveStagePopupSpec(stage, data);
      openRailPopup({
        anchorEl: btn,
        inMap: true,
        pt,
        isNow: stage.state === "now",
        ...spec,
      });
    };

    atMap(btn, pt.x, pt.y);

    const lab = document.createElement("span");
    lab.className = "rail-lab";
    lab.textContent =
      stage.state === "now" ? (stage.tomorrow ? "Ngày mai" : "Hôm nay") : `Ngày ${stage.day}`;
    atMap(lab, pt.x < RAIL_W / 2 ? pt.x + 66 : pt.x - 130, pt.y);
  });

  if (k0 === 14) {
    const todayBtn = document.createElement("button");
    todayBtn.type = "button";
    todayBtn.id = "nextDayBtn";
    todayBtn.className = "rail-today-btn";
    todayBtn.textContent = "Bài hôm nay";
    const bx = RAIL_POINTS[14].x - 145;
    const by = RAIL_POINTS[14].y + 46;
    todayBtn.onclick = () => {
      const spec = resolveStagePopupSpec(null, data);
      openRailPopup({
        anchorEl: todayBtn,
        inMap: true,
        pt: { x: bx, y: by },
        isNow: false,
        ...spec,
      });
    };
    atMap(todayBtn, bx, by);
  }
}
