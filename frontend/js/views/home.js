/**
 * FocusDesk Home view rendering helpers.
 */

function getNormalizedGameStats() {
  const game = state.game || {
    exp: 0,
    level: 1,
    exp_into_level: 0,
    exp_for_next: 100,
    streak: 0,
    longest_streak: 0,
    at_risk: false,
  };
  const level = Math.max(1, Number(game.level) || 1);
  const totalExp = Math.max(0, Number(game.exp) || 0);
  const expInto = Math.max(0, Number(game.exp_into_level) || 0);
  const expForNext = Math.max(1, Number(game.exp_for_next) || 100);
  const streak = Math.max(0, Number(game.streak) || 0);
  const longestStreak = Math.max(0, Number(game.longest_streak) || 0);
  const remaining = Math.max(0, expForNext - expInto);
  const ratio = Math.min(1, Math.max(0, expInto / expForNext));
  return { game, level, totalExp, expInto, expForNext, streak, longestStreak, remaining, ratio };
}

function renderHomeGameStats(stats) {
  const s = stats || getNormalizedGameStats();
  const levelBadge = document.getElementById("homeLevelBadge");
  const levelNum = document.getElementById("homeLevelNum");
  const levelArc = document.getElementById("homeLevelArc");
  const expNext = document.getElementById("homeExpNextText");
  const expBarTrack = document.getElementById("homeExpProgressBar");
  const expBarFill = document.getElementById("homeExpBarFill");
  const ticksEl = document.getElementById("homeXpTicks");

  if (levelNum) levelNum.textContent = String(s.level);
  if (levelBadge) levelBadge.setAttribute("aria-label", `Level ${s.level}`);
  if (levelArc) {
    const circumference = 2 * Math.PI * 19;
    const pct = Math.max(0, Math.min(1, Number(s.ratio) || 0));
    levelArc.style.strokeDasharray = `${circumference.toFixed(2)}`;
    levelArc.style.strokeDashoffset = `${(circumference * (1 - pct)).toFixed(2)}`;
    levelArc.style.opacity = pct > 0 ? "1" : "0";
  }
  if (expNext) expNext.textContent = `Còn ${s.remaining} EXP tới Level ${s.level + 1}`;
  if (expBarFill) expBarFill.style.transform = `scaleX(${s.ratio.toFixed(4)})`;
  if (expBarTrack) expBarTrack.setAttribute("aria-valuenow", String(Math.round(s.ratio * 100)));
  if (ticksEl) {
    const steps = 5;
    const html = [];
    for (let i = 0; i <= steps; i++) {
      html.push(`<span>${Math.round((s.expForNext * i) / steps)}</span>`);
    }
    ticksEl.innerHTML = html.join("");
  }
}

function renderStreakWeekDays() {
  const container = document.getElementById("streakWeekDays");
  if (!container) return;

  const labels = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"];
  const activityList = (state.progress && Array.isArray(state.progress.activity_14d))
    ? state.progress.activity_14d
    : [];
  const activityMap = {};
  for (const item of activityList) {
    if (item && item.date) {
      activityMap[item.date] = item.count || 0;
    }
  }

  const todayStr = localToday();
  const parts = todayStr.split("-").map(Number);
  const todayDate = parts.length === 3 ? new Date(Date.UTC(parts[0], parts[1] - 1, parts[2])) : new Date();
  const jsDay = todayDate.getUTCDay(); // 0=Sun..6=Sat
  const mondayOffset = jsDay === 0 ? -6 : 1 - jsDay;
  const mondayDate = new Date(todayDate.getTime() + mondayOffset * 86400000);

  container.innerHTML = labels
    .map((lbl, idx) => {
      const d = new Date(mondayDate.getTime() + idx * 86400000);
      const iso = d.toISOString().slice(0, 10);
      const count = activityMap[iso] || 0;
      const isToday = iso === todayStr;
      const isPast = iso < todayStr;
      let dayState;
      let stateCls;
      let ariaLabel;
      let iconHtml;

      if (count > 0) {
        dayState = "studied";
        stateCls = isToday ? "on today" : "on";
        ariaLabel = isToday
          ? `${lbl} (${iso}): Hôm nay, đã học (${count} lượt)`
          : `${lbl} (${iso}): Đã học (${count} lượt)`;
        iconHtml = FocusDeckIcons.svg("flame", { className: "flame-icon day-flame-on" });
      } else if (isPast) {
        dayState = "missed";
        stateCls = "missed";
        ariaLabel = `${lbl} (${iso}): Bỏ lỡ (chưa học)`;
        iconHtml = FocusDeckIcons.svg("flame", { className: "day-flame-off" });
      } else if (isToday) {
        // Moodboard has no unstudied-today state; fall back to dim dot (with today ring) so today is never marked missed.
        dayState = "today";
        stateCls = "today";
        ariaLabel = `${lbl} (${iso}): Hôm nay, chưa học`;
        iconHtml = `<span class="day-dot" aria-hidden="true"></span>`;
      } else {
        dayState = "future";
        stateCls = "future";
        ariaLabel = `${lbl} (${iso}): Ngày sắp tới`;
        iconHtml = `<span class="day-dot" aria-hidden="true"></span>`;
      }

      return `<span class="day-circle ${stateCls}" role="listitem" data-state="${dayState}" aria-label="${escapeHtml(ariaLabel)}" title="${escapeHtml(ariaLabel)}"><span class="day-label" aria-hidden="true">${lbl}</span><span class="day-flame-wrap" style="animation-delay:${idx * 60}ms">${iconHtml}</span></span>`;
    })
    .join("");
}

let _dailyPlanSeq = 0; // Counts readings of today's sessions and lessons opened: only the newest reading is used.

// Reads the numbers of today's progress from this device. The caller commits them.
async function readDailyPlan(boot, subjects, user) {
  const seq = ++_dailyPlanSeq;
  const today = localToday();
  const [rows, opened, reviewed] = window.FocusDeckDB
    ? await Promise.all([
        FocusDeckDB.getSessions().catch(() => []),
        FocusDeckDB.getMeta("openedSessions", null).catch(() => null),
        FocusDeckDB.getMeta(FocusDeskSessionCount.reviewedKey(user), null).catch(() => null),
      ])
    : [[], null, null];
  const plan = FocusDeskDailyPlan.build({
    plan: isBootstrapForCurrentDayAndUser(boot) ? boot.daily_plan : null, rows, opened, reviewed, subjects, user, today,
  });
  return { plan, seq };
}

// An answer was saved or a lesson opened since this reading began: read again, with the bootstrap just taken over.
function useDailyPlan(reading) {
  if (reading.seq === _dailyPlanSeq || state.dailyPlan?.today !== reading.plan.today) state.dailyPlan = reading.plan;
  if (reading.seq !== _dailyPlanSeq) refreshDailyPlan().catch(() => {});
}

async function refreshDailyPlan({ alone = false } = {}) {
  // Another day than the one on the screen: all its numbers change together (new-day.js), not this one before the others.
  if (!alone && state.dailyPlan && state.dailyPlan.today !== localToday()) return showNewDay();
  const snap = FocusDeskSession.snapshot();
  if (!snap.user) return; // Signed out: a sync that ends late has nobody to count for.
  const reading = await readDailyPlan(state.bootstrap, state.subjects, snap.user);
  FocusDeskSession.commitIfCurrent({ ...snap, still: () => reading.seq === _dailyPlanSeq }, () => {
    state.dailyPlan = reading.plan;
    renderDailyProgress();
  });
}

// Session start can precede the next bootstrap or happen entirely offline.
function showSessionProgress(session) {
  const plan = FocusDeskDailyPlan.withOpened(state.dailyPlan, session);
  if (!plan || plan.today !== localToday()) return;
  _dailyPlanSeq += 1;
  state.dailyPlan = plan;
  if (window.FocusDeckDB) {
    const { owner } = FocusDeskSession.snapshot();
    FocusDeckDB.setMeta("openedSessions", { today: plan.today, sessions: plan.local }, owner)
      .then(() => refreshDailyPlan()).catch(() => {});
  }
  renderDailyProgress();
}

function renderDailyProgress() {
  const { done: todayDone, target: todayTarget, reviewed } = FocusDeskDailyPlan.summary(state.dailyPlan, {
    user: getAuthenticatedUserKey(),
    today: localToday(),
    mood: state.today_mood || "normal",
    activeSubjectId: state.activeSubjectId,
    subjects: state.subjects,
  });
  const sidebarTodayDone = document.getElementById("sidebarTodayDone");
  if (sidebarTodayDone) {
    sidebarTodayDone.textContent = todayDone;
  }
  const sidebarTodayTarget = document.getElementById("sidebarTodayTarget");
  if (sidebarTodayTarget) {
    sidebarTodayTarget.textContent = todayTarget;
  }
  const mobileTodayDone = document.getElementById("mobileTodayDone");
  if (mobileTodayDone) {
    mobileTodayDone.textContent = todayDone;
  }
  const mobileTodayTarget = document.getElementById("mobileTodayTarget");
  if (mobileTodayTarget) {
    mobileTodayTarget.textContent = todayTarget;
  }
  const topProgress = document.getElementById("topProgress");
  if (topProgress) {
    topProgress.textContent = `${todayDone}/${todayTarget}`;
  }
  const reviewedText = reviewed > 0 ? ` · ôn lại +${reviewed}` : "";
  for (const id of ["topReviewed", "sidebarReviewed", "mobileReviewed"]) {
    const el = document.getElementById(id);
    if (!el) continue;
    el.textContent = reviewedText;
    el.classList.toggle("hidden", !(reviewed > 0));
  }
  const pageNotes = document.getElementById("page-notes");
  if (pageNotes && pageNotes.classList.contains("active")) {
    renderProgressHero(state.progress, false);
  }
}

function syncHomeSearchPlaceholder() {
  const input = document.getElementById("subjectSearchInput");
  if (!input) return;
  const isMobile = window.innerWidth < 900;
  const target = isMobile ? "Tìm môn học..." : "Tìm môn học hoặc từ khóa tài liệu...";
  if (input.getAttribute("placeholder") !== target) {
    input.setAttribute("placeholder", target);
  }
}

let lastHomeCompactViewport = window.innerWidth < 900;

function deriveSubjectChaptersMap(questions) {
  const bySubject = {};
  if (!Array.isArray(questions)) return bySubject;

  const sorted = questions.slice().sort((a, b) => {
    const ca = a && a.chunk_id != null ? Number(a.chunk_id) : Number.MAX_SAFE_INTEGER;
    const cb = b && b.chunk_id != null ? Number(b.chunk_id) : Number.MAX_SAFE_INTEGER;
    if (ca !== cb) return ca - cb;
    return Number((a && a.id) || 0) - Number((b && b.id) || 0);
  });

  const seenBySubject = {};
  const hasDefaultBySubject = {};
  for (const q of sorted) {
    if (!q || q.subject_id == null) continue;
    if (Number(q.is_reported || 0) !== 0) continue;
    const rawChapter =
      typeof q.chapter === "string"
        ? q.chapter
        : typeof q.chunk_chapter === "string"
        ? q.chunk_chapter
        : "";
    const chapter = rawChapter.trim();
    if (!chapter) continue;

    const key = String(q.subject_id);
    if (chapter === "Khác") {
      hasDefaultBySubject[key] = true;
      continue;
    }
    if (!seenBySubject[key]) {
      seenBySubject[key] = [];
    }
    if (!seenBySubject[key].includes(chapter)) {
      seenBySubject[key].push(chapter);
    }
  }

  for (const key of new Set([...Object.keys(seenBySubject), ...Object.keys(hasDefaultBySubject)])) {
    const list = seenBySubject[key] ? seenBySubject[key].slice() : [];
    if (hasDefaultBySubject[key] && !list.includes("Khác")) {
      list.push("Khác");
    }
    bySubject[key] = list.slice(0, 3);
  }
  return bySubject;
}

async function readSubjectChapters() {
  if (!window.FocusDeckDB) return null;
  try {
    return deriveSubjectChaptersMap(await FocusDeckDB.getQuestions());
  } catch (_) {
    return null;
  }
}

async function refreshSubjectChapters(snap) {
  const chapters = await readSubjectChapters();
  FocusDeskSession.commitIfCurrent(snap, () => {
    if (!chapters || JSON.stringify(state.subjectChapters || {}) === JSON.stringify(chapters)) return;
    state.subjectChapters = chapters;
    renderHomeGrid();
  });
}

function getSubjectTopicTags(subj) {
  if (!subj || subj.id == null) return [];
  const chapters = state.subjectChapters && state.subjectChapters[String(subj.id)];
  return Array.isArray(chapters) ? chapters.slice(0, 3) : [];
}

let _homeEntered = false;
let _homeDrawn = null; // What the grid shows: the same again is not drawn, which would cut its entrance off.

function homePageOpened() {
  _homeEntered = false;
  renderHomeGrid();
  FocusDeskMotion.enterHomeSide(document.getElementById("page-home"));
}

function renderHomeGrid() {
  syncHomeSearchPlaceholder();
  const grid = document.getElementById("subjectGrid");
  const banner = document.getElementById("day0Banner");
  const subjCountEl = document.getElementById("homeSubjectCount");
  const docCountEl = document.getElementById("homeDocCount");

  const totalDocs = state.subjects.reduce((sum, s) => sum + (Number(s.doc_count) || 0), 0);
  if (subjCountEl) subjCountEl.textContent = state.subjects.length;
  if (docCountEl) docCountEl.textContent = totalDocs;

  banner.classList.toggle("hidden", state.subjects.length > 0);

  const searchInput = document.getElementById("subjectSearchInput");
  const filterSelect = document.getElementById("subjectFilterSelect");
  const query = (searchInput ? searchInput.value : "").trim().toLowerCase();
  const isCompactViewport = window.innerWidth < 900;
  lastHomeCompactViewport = isCompactViewport;
  const filterHidden = !filterSelect || isCompactViewport || window.getComputedStyle(filterSelect).display === "none";
  const filter = filterHidden ? "all" : filterSelect.value;

  const filtered = state.subjects.filter((s) => {
    const tags = getSubjectTopicTags(s);
    const nameMatch = (s.name || "").toLowerCase().includes(query);
    const descMatch = (s.description || "").toLowerCase().includes(query);
    const tagMatch = tags.some((t) => t.toLowerCase().includes(query));
    if (query && !nameMatch && !descMatch && !tagMatch) return false;

    const docs = Number(s.doc_count) || 0;
    const totalQ = Number(s.question_count) || 0;
    const masteredQ = Number(s.mastered_count) || 0;
    if (filter === "no_docs") return docs === 0;
    if (filter === "mastered") return totalQ > 0 && masteredQ >= totalQ;
    if (filter === "in_progress") return docs > 0 && (totalQ === 0 || masteredQ < totalQ);
    return true;
  });

  const colorMap = window.FocusDeskSubjectColor ? FocusDeskSubjectColor.assign(state.subjects) : {};

  let html = filtered
    .map((s) => {
      const [c1, c2] = colorMap[s.id] || ["#ffb454", "#ff7a45"];
      const docs = Number(s.doc_count) || 0;
      const dayNum = FocusDeskRail.studyDay(s, localToday());
      const totalQ = Number(s.question_count) || 0;
      const masteredQ = Number(s.mastered_count) || 0;
      const knownPct = FocusDeskKnown.percent(masteredQ, totalQ);
      const safeName = escapeHtml(s.name);

      return `
        <article class="subject-tile" style="--c1:${c1};--c2:${c2}">
          <div class="tile-content">
            <p class="tile-meta-line">${docs} tài liệu · Ngày ${dayNum}</p>
            <h3 class="tile-name"><span class="tile-title-text" title="${safeName}">${safeName}</span></h3>
          </div>
          <div class="tile-progress-block">
            <div class="tile-bar"><i style="transform:scaleX(${(knownPct / 100).toFixed(4)})"></i></div>
            <small class="tile-known">${totalQ && s.remembering_count !== undefined ? `Đang nhớ ${Number(s.remembering_count)}/${totalQ} câu · thuộc` : "Đã thuộc"} ${knownPct}%</small>
          </div>
          <div class="tile-actions-row">
            <button type="button" class="tile-mini-btn tile-doc-btn" onclick="openSubjectDetail(${s.id})" title="Quản lý tài liệu">Tài liệu</button>
            <button type="button" class="tile-mini-btn primary tile-study-btn" onclick="startSubjectStudyFlow(${s.id})"><span>Học</span>${FocusDeckIcons.svg("chevron-right")}</button>
          </div>
        </article>
      `;
    })
    .join("");

  html += `
    <button type="button" class="add-tile add-subject-row" onclick="openAddSubjectModal()" title="Thêm môn học mới">
      <span class="add-plus" aria-hidden="true">${FocusDeckIcons.svg("plus", { size: 28 })}</span>
      <strong>+ Thêm môn học mới</strong>
      <span class="add-tile-sub">Tải lên PDF / Markdown / TXT</span>
    </button>
  `;

  if (html !== _homeDrawn) {
    _homeDrawn = html;
    // Every control is a new element afterwards: the one chosen with the keyboard keeps the focus.
    const held = grid.contains(document.activeElement) ? document.activeElement : null;
    grid.innerHTML = html;
    if (held) {
      [...grid.querySelectorAll("button")]
        .find((b) => b.className === held.className && b.getAttribute("onclick") === held.getAttribute("onclick"))
        ?.focus({ preventScroll: true });
    }
  }

  const pageHome = document.getElementById("page-home");
  const isOpen = Boolean(pageHome && pageHome.classList.contains("active"));
  if (isOpen && !_homeEntered && filtered.length > 0) {
    _homeEntered = true;
    grid.classList.remove("no-enter");
    if (window.FocusDeskMotion) FocusDeskMotion.enterHome(grid);
  } else {
    grid.classList.add("no-enter");
  }
}
