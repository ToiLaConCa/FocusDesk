/**
 * FocusDesk Progress view (tab "Ghi chú" / Tiến độ): stats mockup port with live /api/progress, state.game, state.dailyPlan.
 */

let _progressSelectedSubjectId = null;
// The newest drawing since the page was opened: { numbers, enters, done }. An older one stops. The same numbers again
// are not drawn, which would cut the entrance off, unless this drawing stopped half-way (not `done`).
let _progressDrawn = null;

function progressPageOpened() {
  _progressDrawn = null;
  const fireBtn = document.getElementById("progressFireBtn");
  if (window.FocusDeskFlame && fireBtn) FocusDeskFlame.syncPause(fireBtn);
}

function progressPageLeft() {
  const fireBtn = document.getElementById("progressFireBtn");
  if (window.FocusDeskFlame && fireBtn) FocusDeskFlame.syncPause(fireBtn);
}

function continueFromProgress() {
  const active = state.subjects.some((s) => s.id === state.activeSubjectId)
    ? state.activeSubjectId
    : (state.subjects[0]?.id ?? null);
  if (!active) {
    switchTab("home");
    openAddSubjectModal();
    return;
  }
  startSubjectStudyFlow(active);
}

function subjectColorsForProgress(dataSubjects) {
  if (!window.FocusDeskSubjectColor) return {};
  const list = state.subjects && state.subjects.length ? state.subjects : (dataSubjects || []);
  return FocusDeskSubjectColor.assign(list);
}

function renderProgressHero(data, shouldBurst) {
  const fireBtn = document.getElementById("progressFireBtn");
  const daysEl = document.getElementById("progressStreakDays");
  const titleEl = document.getElementById("progressTodayTitle");
  const segsEl = document.getElementById("progressTodaySegs");
  const subEl = document.getElementById("progressTodaySub");
  const streak = Math.max(0, Number(state.game?.streak ?? data?.streak ?? state.bootstrap?.streak) || 0);

  if (window.FocusDeskFlame && fireBtn) {
    FocusDeskFlame.update(fireBtn, daysEl, streak, { burstOnOpen: shouldBurst });
  } else if (daysEl) {
    daysEl.textContent = String(streak);
  }

  const summary = window.FocusDeskDailyPlan
    ? FocusDeskDailyPlan.summary(state.dailyPlan, {
        user: getAuthenticatedUserKey(),
        today: localToday(),
        mood: state.today_mood || "normal",
        activeSubjectId: state.activeSubjectId,
        subjects: state.subjects,
      })
    : { done: 0, target: 0, reviewed: 0 };

  const done = Math.max(0, Number(summary.done) || 0);
  const target = Math.max(0, Number(summary.target) || 0);
  const reviewed = Math.max(0, Number(summary.reviewed) || 0);

  if (titleEl) {
    if (target > 0 && done >= target) {
      titleEl.textContent = "Xong hôm nay";
    } else if (target > 0) {
      titleEl.textContent = `Còn ${Math.max(0, target - done)} câu nữa là xong hôm nay`;
    } else {
      titleEl.textContent = "Chưa có câu hỏi hôm nay";
    }
  }

  if (segsEl) {
    if (target <= 0) {
      segsEl.innerHTML = `<div class="stats-segs-bar"><i style="transform:scaleX(0)"></i></div>`;
    } else if (target > 30) {
      const ratio = Math.min(1, Math.max(0, done / target));
      segsEl.innerHTML = `<div class="stats-segs-bar"><i style="transform:scaleX(${ratio.toFixed(4)})"></i></div>`;
    } else {
      const filled = Math.min(done, target);
      const parts = [];
      for (let i = 0; i < target; i++) {
        parts.push(`<i${i < filled ? ' class="d"' : ""}></i>`);
      }
      segsEl.innerHTML = parts.join("");
    }
  }

  if (subEl) {
    const stats = getNormalizedGameStats();
    const revHtml = reviewed > 0 ? `<span class="progress-reviewed"> · ôn lại +${reviewed}</span>` : "";
    subEl.innerHTML = `Đã làm ${done}/${target}${revHtml} · cấp ${stats.level}, còn ${stats.remaining} XP tới cấp ${stats.level + 1}`;
  }
}

// One bar, two parts: dark = known, light = learning (right once, not known yet) going on where the dark part ends.
function twoPartBar(known, learning, total) {
  const upTo = (n) => (total > 0 ? Math.min(1, n / total) : 0).toFixed(4);
  return `<i class="is-learning" style="transform:scaleX(${upTo(known + learning)})"></i><i style="transform:scaleX(${upTo(known)})"></i>`;
}

function renderProgressSubjects(subjects, colorMap) {
  const listEl = document.getElementById("subjectProgressList");
  if (!listEl) return;
  if (!Array.isArray(subjects) || subjects.length === 0) {
    listEl.innerHTML = `<p class="stats-empty">Chưa có dữ liệu tiến độ môn học.</p>`;
    return;
  }

  listEl.innerHTML = subjects
    .map((s) => {
      const [c1, c2] = colorMap[s.id] || ["#ffb454", "#ff7a45"];
      const totalQ = Number(s.total_questions) || 0;
      const masteredQ = Number(s.mastered_questions) || 0;
      const learningQ = Number(s.learning_questions) || 0;
      const knownPct = FocusDeskKnown.percent(masteredQ, totalQ);
      const completedDays = Number(s.completed_days) || 0;
      const accuracy = Number(s.accuracy_pct) || 0;
      const noteCount = Number(s.note_count) || 0;

      return `
        <div class="stats-row" style="--c1:${c1};--c2:${c2}">
          <div class="stats-row-head">
            <b title="${escapeHtml(s.name)}">${escapeHtml(s.name)}</b>
            <span class="stats-row-pct">Đã thuộc <em class="stats-pct-num">${knownPct}%</em></span>
          </div>
          <div class="stats-bar">${twoPartBar(masteredQ, learningQ, totalQ)}</div>
          <div class="stats-row-meta">
            <span>${completedDays} ngày hoàn thành</span>
            <span>Chính xác ${accuracy}%</span>
            <span>Thuộc ${masteredQ}/${totalQ} câu</span>
            <span class="stats-learning">Đang học ${learningQ} câu</span>
            <span>${noteCount} note</span>
          </div>
        </div>
      `;
    })
    .join("");
}

function renderYearHeatmap() {
  const heatEl = document.getElementById("activityHeatmap");
  if (!heatEl) return;
  const days = Array.isArray(state.game?.days) ? state.game.days : [];
  if (!days.length) {
    heatEl.innerHTML = `<p class="stats-empty">Chưa có dữ liệu hoạt động trong năm qua.</p>`;
    return;
  }

  const learned = days.filter((d) => Number(d?.count) > 0);
  heatEl.setAttribute("aria-label", `Cả năm qua: học ${learned.length} ngày, ${learned.reduce((sum, d) => sum + Number(d.count), 0)} câu`);
  const cells = new Array(days.length);
  for (let i = 0; i < days.length; i++) {
    const d = days[i] || {};
    const count = Math.max(0, Number(d.count) || 0);
    const lv = count >= 12 ? 4 : count >= 6 ? 3 : count >= 3 ? 2 : count > 0 ? 1 : 0;
    const parts = String(d.date || "").split("-");
    const ddmm = parts.length === 3 ? `${parts[2]}/${parts[1]}` : escapeHtml(d.date || "");
    const title = `${ddmm} · ${count} câu`;
    cells[i] = `<i${lv ? ` class="l${lv}"` : ""} title="${title}"></i>`;
  }
  const html = cells.join("");
  if (heatEl._drawn !== html || !heatEl.firstElementChild) { // 365 days: drawn again only when one of them changed
    heatEl.innerHTML = html;
    heatEl._drawn = html;
  }
  heatEl.scrollLeft = heatEl.scrollWidth;
}

function buildRadarSvg(subj, chapters, color) {
  const list = chapters.length > 8
    ? [...chapters]
        .map((c, idx) => ({
          ...c,
          _idx: idx,
          _ratio: Number(c.total) > 0 ? (Number(c.known) || 0) / Number(c.total) : 0,
        }))
        .sort((a, b) => a._ratio - b._ratio || (Number(b.total) || 0) - (Number(a.total) || 0) || a._idx - b._idx)
        .slice(0, 8)
    : chapters;

  const n = list.length;
  const R = 90;
  const pt = (i, r) => {
    const angle = (i / n) * 2 * Math.PI - Math.PI / 2;
    return [Math.cos(angle) * r, Math.sin(angle) * r, angle];
  };
  const polyPoints = (radiusAt) =>
    list
      .map((c, i) => {
        const [x, y] = pt(i, radiusAt(c, i));
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");

  const rings = [25, 50, 75, 100]
    .map((pct) => `<polygon points="${polyPoints(() => (pct / 100) * R)}" fill="none" stroke="var(--stats-radar-grid)"/>`)
    .join("");

  // Light = known and learning together, dark on top of it = known: the two parts of the bars.
  const upTo = (c, count) => (Number(c.total) > 0 ? Math.min(1, count / Number(c.total)) : 0) * R;
  const learningPoly = `<polygon class="is-learning" points="${polyPoints((c) => upTo(c, (Number(c.known) || 0) + (Number(c.learning) || 0)))}" fill="${color}" fill-opacity="0.18" stroke="${color}" stroke-width="2" stroke-opacity="0.5"/>`;
  const dataPoly = `<polygon points="${polyPoints((c) => upTo(c, Number(c.known) || 0))}" fill="${color}" fill-opacity="0.34" stroke="${color}" stroke-width="3"/>`;

  const labels = list
    .map((c, i) => {
      const [x, y, angle] = pt(i, R + 20);
      const cos = Math.cos(angle);
      const anchor = cos > 0.25 ? "start" : cos < -0.25 ? "end" : "middle";
      const raw = String(c.name || "");
      const short = raw.length > 14 ? `${raw.slice(0, 13)}…` : raw;
      const known = Number(c.known) || 0;
      const total = Number(c.total) || 0;
      return `<text x="${x.toFixed(1)}" y="${(y + 4).toFixed(1)}" text-anchor="${anchor}">${escapeHtml(short)}<title>${escapeHtml(raw)}: thuộc ${known}/${total}, đang học ${Number(c.learning) || 0}</title></text>`;
    })
    .join("");

  return `<svg id="progressRadar" class="stats-radar" viewBox="-175 -132 350 264" role="img" aria-label="Biểu đồ chương yếu môn ${escapeHtml(subj.name)}">${rings}${learningPoly}${dataPoly}${labels}</svg>`;
}

function renderChapterWeakness(subjects, colorMap, animateRadar = false) {
  const chipsEl = document.getElementById("progressChapterChips");
  const wrapEl = document.getElementById("progressRadarWrap");
  if (!chipsEl || !wrapEl) return;

  if (!Array.isArray(subjects) || subjects.length === 0) {
    chipsEl.innerHTML = "";
    wrapEl.innerHTML = `<p class="stats-empty">Chưa có dữ liệu chương yếu.</p>`;
    return;
  }

  if (!_progressSelectedSubjectId || !subjects.some((s) => s.id === _progressSelectedSubjectId)) {
    _progressSelectedSubjectId = subjects.some((s) => s.id === state.activeSubjectId)
      ? state.activeSubjectId
      : subjects[0].id;
  }

  chipsEl.innerHTML = subjects
    .map((s) => {
      const [c1, c2] = colorMap[s.id] || ["#ffb454", "#ff7a45"];
      const on = s.id === _progressSelectedSubjectId;
      const bookSvg = typeof subjectBookSvg === "function" ? subjectBookSvg(s.icon) : "";
      return `<button type="button" class="${on ? "on" : ""}" aria-pressed="${on}" style="--c1:${c1};--c2:${c2}" data-subject-id="${Number(s.id)}" title="${escapeHtml(s.name)}">${bookSvg}<span>${escapeHtml(s.name)}</span></button>`;
    })
    .join("");

  if (!chipsEl.dataset.bound) {
    chipsEl.dataset.bound = "1";
    chipsEl.addEventListener("click", (ev) => {
      const btn = ev.target.closest("button[data-subject-id]");
      if (!btn || !state.progress?.subjects) return;
      _progressSelectedSubjectId = Number(btn.dataset.subjectId);
      const colors = subjectColorsForProgress(state.progress.subjects);
      renderChapterWeakness(state.progress.subjects, colors, true);
      chipsEl.querySelector(".on")?.focus({ preventScroll: true }); // The chips are new elements now.
    });
  }

  const subj = subjects.find((s) => s.id === _progressSelectedSubjectId) || subjects[0];
  const [c1] = colorMap[subj.id] || ["#ffb454", "#ff7a45"];
  const chapters = Array.isArray(subj.chapters) ? subj.chapters : [];

  if (chapters.length === 0) {
    wrapEl.innerHTML = `<p class="stats-empty">Môn này chưa có câu hỏi theo chương.</p>`;
    return;
  }

  if (chapters.length < 3) {
    wrapEl.innerHTML = `<div class="stats-chap-bars">${chapters
      .map((c) => {
        const known = Number(c.known) || 0;
        const total = Number(c.total) || 0;
        const learning = Number(c.learning) || 0;
        return `
          <div class="stats-chap-row" style="--c1:${c1}">
            <div class="stats-chap-top"><span>${escapeHtml(c.name)}</span><span>${known}/${total} · đang học ${learning}</span></div>
            <div class="stats-chap-bar">${twoPartBar(known, learning, total)}</div>
          </div>
        `;
      })
      .join("")}</div>`;
    if (animateRadar && window.FocusDeskMotion) {
      FocusDeskMotion.growBars(wrapEl.querySelectorAll(".stats-chap-bar"), 550, 60);
    }
    return;
  }

  wrapEl.innerHTML = buildRadarSvg(subj, chapters, c1);
  if (animateRadar && window.FocusDeskMotion) {
    FocusDeskMotion.radarIn(wrapEl);
  }
}

function renderDue7d(dueList) {
  const el = document.getElementById("progressDue7d");
  if (!el) return;
  if (!Array.isArray(dueList) || dueList.length === 0 || dueList.every((d) => !(Number(d.count) > 0))) {
    el.innerHTML = `<p class="stats-empty">Chưa có câu nào đến hạn ôn trong 7 ngày tới.</p>`;
    return;
  }
  const maxDue = Math.max(1, ...dueList.map((d) => Number(d.count) || 0));
  const weekdays = ["CN", "T2", "T3", "T4", "T5", "T6", "T7"];
  el.innerHTML = dueList
    .map((d, idx) => {
      const count = Math.max(0, Number(d.count) || 0);
      let label = String(d.date || "").slice(5);
      if (idx === 0) {
        label = "Nay";
      } else if (d.date) {
        const parsed = new Date(`${d.date}T00:00:00`);
        if (!Number.isNaN(parsed.getTime())) label = weekdays[parsed.getDay()];
      }
      const heightPx = count > 0 ? Math.max(8, Math.round((count / maxDue) * 68)) : 3;
      return `<div class="stats-due-col" title="${escapeHtml(d.date || "")}: ${count} câu"><span>${count}</span><i style="height:${heightPx}px"></i><span>${escapeHtml(label)}</span></div>`;
    })
    .join("");
}

function renderOftenWrong(data) {
  const accEl = document.getElementById("progressAccuracy7d");
  const listEl = document.getElementById("progressOftenWrong");
  if (accEl) {
    const acc = data?.accuracy_7d;
    accEl.textContent = acc !== null && acc !== undefined ? `· 7 ngày qua đúng ${Number(acc)}%` : "";
  }
  if (!listEl) return;
  const items = Array.isArray(data?.often_wrong) ? data.often_wrong : [];
  if (!items.length) {
    listEl.innerHTML = `<p class="stats-empty">Chưa có câu hay sai.</p>`;
    return;
  }
  listEl.innerHTML = items
    .map(
      (item) => `
      <div class="stats-wrong">
        <span>${escapeHtml(item.question || "")}</span>
        <em>${Number(item.wrong_count) || 0} lần</em>
      </div>
    `
    )
    .join("");
}

/** Draws in steps, each a task of its own: at once it would hold a slow phone for 100 ms. */
async function showProgress(data, snap) {
  const pageEl = document.getElementById("page-notes");
  if (!pageEl.classList.contains("active")) return; // Opening it draws it.
  const last = _progressDrawn;
  const enters = !last || (last.enters && !last.done);
  const colors = subjectColorsForProgress(data?.subjects);
  const numbers = JSON.stringify([data, state.game?.days, colors]);
  if (last?.done && last.numbers === numbers) return renderProgressHero(data, false);

  const drawing = { numbers, enters, done: false };
  _progressDrawn = drawing;
  const steps = [
    () => {
      renderProgressHero(data, enters);
      renderProgressSubjects(data?.subjects || [], colors);
      renderChapterWeakness(data?.subjects || [], colors, false);
      renderDue7d(data?.due_7d);
      renderOftenWrong(data);
      if (enters) FocusDeskMotion.enterProgress(pageEl);
    },
    () => {
      renderYearHeatmap();
      if (enters) FocusDeskMotion.enterHeatmap(document.getElementById("activityHeatmap"));
      drawing.done = true;
    },
  ];
  for (const step of steps) {
    await new Promise((resolve) => setTimeout(resolve));
    if (_progressDrawn !== drawing || !FocusDeskSession.commitIfCurrent(snap, step)) return;
  }
}

/** Shows what this device holds, then what the server says: refreshAll asks for it and draws this page. */
async function loadProgress() {
  const snap = FocusDeskSession.snapshot();
  if (state.progress) await showProgress(state.progress, snap);
  const failed = await refreshAll().then(() => null, (err) => err);
  FocusDeskSession.commitIfCurrent(snap, () => {
    if (failed && !state.progress) showToast(failed.message);
  });
  if (failed) await FocusDeskSession.continueIfCurrent(snap, () => showProgress(state.progress, snap));
}
