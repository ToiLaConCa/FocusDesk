/**
 * FocusDesk Lesson Choose & Results views (docs/design/focusdesk-quiz-khong-font.html).
 * Owns mode choice ("Hôm nay ôn kiểu nào?"), quiz result slip ("PHIẾU KẾT QUẢ"),
 * and flashcard completion summary ("Đọc xong n thẻ").
 */

function getLessonSubjectMeta(subjectId) {
  const subj = (state.subjects || []).find((s) => Number(s.id) === Number(subjectId));
  const name = subj && subj.name ? String(subj.name).trim() : "";
  const colorMap = window.FocusDeskSubjectColor ? FocusDeskSubjectColor.assign(state.subjects || []) : {};
  const pair = subjectId != null && colorMap[subjectId] ? colorMap[subjectId] : null;
  return {
    name,
    c1: pair ? pair[0] : null,
    c2: pair ? pair[1] : null,
  };
}

function getLessonDayLabel(session) {
  if (!session) return "Phiên học";
  if (session.sessionId === -1) {
    return session.seedRow && session.seedRow.offline ? "Luyện tập lại (Ngoại tuyến)" : "Luyện tập lại";
  }
  if (session.sessionId === null) {
    return "Flashcard tự do";
  }
  if (session.studyDay) {
    return `Ngày ${session.studyDay}`;
  }
  return "Phiên học";
}

function renderLessonTagHtml(subjectId) {
  const meta = getLessonSubjectMeta(subjectId);
  if (!meta.name) return "";
  const styleAttr = meta.c1 && meta.c2 ? ` style="--c1:${escapeHtml(meta.c1)};--c2:${escapeHtml(meta.c2)}"` : "";
  return `<span class="lesson-tag"${styleAttr}>${escapeHtml(meta.name)}</span>`;
}

function getLessonFlameMarkup(faceMouth, active) {
  const face = faceMouth || "M24 56q8 7 16 0";
  return FocusDeskFlame.svg({
    eyes: active ? "M25 46v4M39 46v4" : "M22 49h6M36 49h6",
    mouth: active ? face : "M29 58q3 3 6 0",
    cls: `lesson-flame-svg${active ? "" : " is-off"}`,
  });
}

function renderLessonChoose(session, body, focusMain = false) {
  const arenaEl = document.getElementById("studyModalArena");
  if (arenaEl) arenaEl.dataset.view = "choose";
  renderArenaHud(session);

  const ownCount = session.entries.filter((e) => !e.retry && (e.correct !== null || !e.reported)).length;
  const tagHtml = renderLessonTagHtml(session.subjectId);
  const dayLabel = getLessonDayLabel(session);
  const quizName = session.entries.every((e) => answerKind(e.question) === "choice") ? "Trắc nghiệm" : "Trả lời câu hỏi";

  body.innerHTML = `
    <div class="lesson-choose" id="lessonChoose">
      <h1>Hôm nay ôn kiểu nào?</h1>
      <p class="lesson-choose-sub">${tagHtml}<small id="arenaDayBadge">${escapeHtml(dayLabel)}</small></p>
      <div class="lesson-two">
        <button type="button" class="lesson-way" data-way="quiz" onclick="chooseLessonMode('quiz')">
          <svg viewBox="0 0 120 100" aria-hidden="true">
            <rect x="14" y="10" width="92" height="22" rx="7" class="way-bar"/>
            <rect x="14" y="40" width="92" height="22" rx="7" class="way-bar-hit"/>
            <rect x="14" y="70" width="92" height="22" rx="7" class="way-bar"/>
            <path d="M80 51l6 6 12-13" class="way-check"/>
          </svg>
          <b>${quizName}</b>
          <span>Kiểm tra xem mình nhớ tới đâu</span>
          <em>${ownCount} câu · có XP</em>
        </button>
        <button type="button" class="lesson-way" data-way="flashcard" onclick="chooseLessonMode('flashcard')">
          <svg viewBox="0 0 120 100" aria-hidden="true">
            <rect x="16" y="20" width="46" height="66" rx="9" class="way-card-l" transform="rotate(-14 39 53)"/>
            <rect x="58" y="20" width="46" height="66" rx="9" class="way-card-r" transform="rotate(14 81 53)"/>
            <rect x="37" y="12" width="46" height="70" rx="9" class="way-card-m"/>
            <path d="M48 34h24M48 46h24M48 58h14" class="way-lines"/>
          </svg>
          <b>Flashcard</b>
          <span>Đọc lại để nhớ kiến thức</span>
          <em>${ownCount} thẻ · không tính điểm</em>
        </button>
      </div>
    </div>
  `;

  if (!FocusDeskMotion.calm()) {
    body.querySelectorAll(".lesson-way").forEach((btn, idx) => {
      btn.animate(
        [{ opacity: 0, transform: `translateY(60px) rotate(${idx ? 6 : -6}deg)` }, { opacity: 1, transform: "none" }],
        { duration: 300, delay: idx * 90, easing: "cubic-bezier(0.175, 0.885, 0.32, 1.275)", fill: "backwards" }
      );
    });
  }

  if (focusMain) {
    const firstWay = body.querySelector(".lesson-way");
    if (firstWay) firstWay.focus({ preventScroll: true });
  }
}

function chooseLessonMode(mode) {
  const session = state.arena;
  if (!session) return;
  if (isStaleArena(session)) return leaveStaleArena();
  if (!StudySession.chooseMode(session, mode)) return;
  renderArenaCard({ focusMain: true });
}

function formatDueText(due) {
  if (!due) return "Lịch ôn sẽ tính khi đồng bộ";
  const parts = [];
  if (due.today) parts.push(`${due.today} câu cần ôn lại hôm nay`);
  if (due.tomorrow) parts.push(`${due.tomorrow} câu quay lại vào ngày mai`);
  return parts.join(", ") || "Không còn câu nào nợ";
}

async function refreshQuizResultDueInfo(session, snap) {
  if (!window.FocusDeckDB || !window.FocusDeskQuizRun) return;
  const questionIds = FocusDeskQuizRun.askable(session).map((q) => Number(q.id)).filter(Number.isFinite);

  const readAndPaint = async () => {
    const [rowsList, waiting] = await Promise.all([
      Promise.all(questionIds.map((id) => FocusDeckDB.get("questions", id).catch(() => null))),
      typeof FocusDeckDB.getPendingAnswerQuestionIds === "function"
        ? FocusDeckDB.getPendingAnswerQuestionIds(snap.user).catch(() => new Set())
        : Promise.resolve(new Set()),
    ]);
    const rows = new Map();
    for (let i = 0; i < questionIds.length; i += 1) {
      if (rowsList[i]) rows.set(questionIds[i], rowsList[i]);
    }
    const tomorrow = new Date();
    tomorrow.setDate(tomorrow.getDate() + 1);
    const due = FocusDeskQuizRun.due(questionIds, rows, waiting, localToday(), formatLocalDate(tomorrow));
    commitToArena(snap, session, () => {
      if (state.arena !== session || !isStudyModalOpen()) return;
      const dueEl = document.getElementById("lessonDoneDue");
      if (dueEl) dueEl.textContent = formatDueText(due);
    });
  };

  await readAndPaint().catch(() => {});
  await flushPendingSyncBeforeRefresh().catch(() => {});
  if (!FocusDeskSession.isCurrent(snap)) return;
  await refreshAll().catch(() => {});
  if (!FocusDeskSession.isCurrent(snap)) return;
  await readAndPaint().catch(() => {});
  commitToArena(snap, session, () => {
    if (state.arena !== session || !isStudyModalOpen()) return;
    const subEl = document.getElementById("lessonDoneSub");
    if (subEl) {
      const slipEl = subEl.closest(".lesson-slip");
      subEl.innerHTML = formatQuizResultSublineHtml(session, Boolean(slipEl && slipEl.classList.contains("is-long")));
    }
  });
}

function buildQuizResultSublineParts(session) {
  const subjMeta = getLessonSubjectMeta(session.subjectId);
  const dayLabel = getLessonDayLabel(session);
  const streak = Math.max(0, Number(state.game?.streak ?? state.bootstrap?.streak) || 0);
  const main = [];
  if (subjMeta.name) main.push(subjMeta.name);
  if (dayLabel) main.push(dayLabel);
  return {
    mainText: main.join(" · "),
    streakText: streak > 0 ? `chuỗi ${streak} ngày liên tiếp` : "",
  };
}

function buildQuizResultSubline(session) {
  const { mainText, streakText } = buildQuizResultSublineParts(session);
  return [mainText, streakText].filter(Boolean).join(" · ");
}

function formatQuizResultSublineHtml(session, isLong) {
  const { mainText, streakText } = buildQuizResultSublineParts(session);
  if (!isLong || !mainText || !streakText) {
    const line = escapeHtml([mainText, streakText].filter(Boolean).join(" · "));
    return isLong ? `<span class="lesson-sub-name">${line}</span>` : line;
  }
  return (
    `<span class="lesson-sub-name">${escapeHtml(mainText)}</span>` +
    `<span class="lesson-sub-sep"> · </span>` +
    `<span class="lesson-sub-streak">${escapeHtml(streakText)}</span>`
  );
}

function isWideSlipLayout() {
  return window.matchMedia ? !window.matchMedia("(max-width: 760px)").matches : window.innerWidth > 760;
}

function renderQuizResult(session, body, snap, focusMain = false) {
  const arenaEl = document.getElementById("studyModalArena");
  if (arenaEl && arenaEl.dataset.view !== "done") AM.phat("xong");
  if (arenaEl) arenaEl.dataset.view = "done";
  renderArenaHud(session);

  const run = FocusDeskQuizRun.quiz(session);
  const ownEntries = session.entries.filter((e) => !e.retry && (e.correct !== null || !e.reported));
  const isLong = ownEntries.length > 5;
  const isWide = isWideSlipLayout();
  const ratio = run.total > 0 ? run.right / run.total : 0;
  const gradeClass = run.total > 0 && run.right === run.total ? "is-green" : ratio >= 0.6 ? "is-orange" : "is-red";
  const faceMouth = ratio >= 0.8 ? "M23 55q9 14 18 0Z" : ratio >= 0.6 ? "M24 56q8 7 16 0" : "M26 58h12";
  const subHtml = formatQuizResultSublineHtml(session, isLong);
  const headingHtml = isLong ? 'PHIẾU <span class="lesson-slip-break">KẾT QUẢ</span>' : "PHIẾU KẾT QUẢ";
  const rowTabAttr = isLong ? ' tabindex="0"' : "";

  const itemsHtml = ownEntries
    .map((entry, idx) => {
      const ok = run.results[idx] === "right";
      const q = entry.question;
      const rightAnswer = !ok && Array.isArray(q.options) && q.options[q.correct_index] != null
        ? String(q.options[q.correct_index])
        : "";
      return (
        `<li class="${ok ? "is-right" : "bad"}"${rowTabAttr}>` +
        `<b aria-hidden="true">${ok ? "✓" : "✗"}</b><i class="sr-only">${ok ? "Đúng: " : "Sai: "}</i>` +
        `<span>${escapeHtml(q.question || "")}</span>` +
        `<small>${escapeHtml(rightAnswer)}</small>` +
        `</li>`
      );
    })
    .join("");

  const actsHtml =
    `<div class="lesson-acts">` +
    `<button type="button" id="lessonRetryWrongBtn" class="lesson-act-primary"${run.wrong.length ? "" : " hidden"} onclick="retryWrongQuizQuestions()">Ôn lại câu sai</button>` +
    `<button type="button" id="lessonHomeBtn" class="lesson-act-secondary" onclick="switchTab('home')">Về trang chủ</button>` +
    `</div>`;

  body.innerHTML = `
    <div class="lesson-done${isLong ? " is-long" : ""}" id="lessonDone">
      <div class="lesson-hold">
        ${getLessonFlameMarkup(faceMouth, true)}
        <div class="lesson-slip${isLong ? " is-long" : ""}">
          <h2>${headingHtml}</h2>
          <p class="lesson-slip-sub" id="lessonDoneSub">${subHtml}</p>
          <ul class="lesson-slip-list">${itemsHtml}</ul>
          <div class="lesson-sum">
            <p>
              Nhận <b id="lessonDoneXp">0</b> XP<br/>
              <span id="lessonDoneDue">Lịch ôn sẽ tính khi đồng bộ</span>
            </p>
            <div class="lesson-grade ${gradeClass}" role="img" aria-label="Điểm ${run.right} trên ${run.total}">
              <b>${run.right}/${run.total}</b>
            </div>
          </div>
          ${isLong && isWide ? actsHtml : ""}
        </div>
      </div>
      ${isLong && isWide ? "" : actsHtml}
    </div>
  `;

  if (isLong) {
    const doneEl = document.getElementById("lessonDone");
    const slipEl = doneEl && doneEl.querySelector(".lesson-slip");
    const ulEl = slipEl && slipEl.querySelector(".lesson-slip-list");
    const actsEl = doneEl && doneEl.querySelector(".lesson-acts");
    const updateMore = () => {
      if (!ulEl) return;
      const hasMore = isWideSlipLayout() && ulEl.scrollHeight - ulEl.scrollTop - ulEl.clientHeight > 4;
      ulEl.classList.toggle("is-more", hasMore);
    };
    if (ulEl) {
      ulEl.addEventListener("scroll", updateMore, { passive: true });
      updateMore();
      requestAnimationFrame(updateMore);
    }
    const mql = window.matchMedia ? window.matchMedia("(max-width: 760px)") : null;
    const syncLongLayout = () => {
      if (!doneEl || !doneEl.isConnected) {
        if (mql && typeof mql.removeEventListener === "function") mql.removeEventListener("change", syncLongLayout);
        window.removeEventListener("resize", syncLongLayout);
        return;
      }
      if (doneEl.dataset.retrying !== "1" && actsEl) {
        const targetParent = isWideSlipLayout() ? slipEl : doneEl;
        if (targetParent && actsEl.parentElement !== targetParent) {
          const active = actsEl.contains(document.activeElement) ? document.activeElement : null;
          targetParent.append(actsEl);
          if (active) active.focus({ preventScroll: true });
        }
      }
      updateMore();
    };
    if (mql && typeof mql.addEventListener === "function") mql.addEventListener("change", syncLongLayout);
    window.addEventListener("resize", syncLongLayout);
  }

  const liveEl = document.getElementById("arenaLive");
  if (liveEl) {
    liveEl.textContent = `Phiếu kết quả: đúng ${run.right}/${run.total} câu, nhận ${run.xp} XP.`;
  }

  const xpEl = document.getElementById("lessonDoneXp");
  if (FocusDeskMotion.calm()) {
    if (xpEl) xpEl.textContent = String(run.xp);
  } else {
    const hold = body.querySelector(".lesson-hold");
    if (hold) {
      hold.animate(
        [
          { transform: "translateY(-90vh) rotate(-6deg)" },
          { transform: "translateY(14px) rotate(1deg)", offset: 0.75 },
          { transform: "none" },
        ],
        { duration: 600, easing: "cubic-bezier(0.16, 1, 0.3, 1)" }
      );
    }
    const rows = body.querySelectorAll(".lesson-slip-list li");
    const step = rows.length ? Math.min(55, 600 / rows.length) : 0;
    const stampDelay = 450 + rows.length * step;
    FocusDeskMotion.go(rows, { opacity: 0, transform: "translateX(40px)" }, 260, step, 450);
    const grade = body.querySelector(".lesson-grade");
    if (grade) {
      grade.animate(
        [{ transform: "scale(3.2)", opacity: 0 }, { transform: "none", opacity: 1 }],
        { duration: 260, delay: stampDelay + 375, easing: "cubic-bezier(0.6, 0, 0.8, 0.6)", fill: "backwards" }
      );
    }
    const slip = body.querySelector(".lesson-slip");
    if (slip) {
      slip.animate([0, 6, -4, 0].map((y) => ({ transform: `translateY(${y}px)` })), {
        duration: 220,
        delay: stampDelay + 635,
      });
    }
    const mascot = body.querySelector(".lesson-hold > svg");
    if (mascot) {
      mascot.animate([{ transform: "scale(0)" }, { transform: "none" }], {
        duration: 300,
        delay: stampDelay + 675,
        easing: "cubic-bezier(0.175, 0.885, 0.32, 1.275)",
        fill: "backwards",
      });
    }
    FocusDeskMotion.countInt(xpEl, run.xp, 700, 600);
  }

  if (focusMain) {
    const target = run.wrong.length ? document.getElementById("lessonRetryWrongBtn") : document.getElementById("lessonHomeBtn");
    if (target) target.focus({ preventScroll: true });
  }

  refreshQuizResultDueInfo(session, snap).catch(() => {});
}

function retryWrongQuizQuestions() {
  const session = state.arena;
  if (!session) return;
  if (isStaleArena(session)) return leaveStaleArena();
  const doneEl = document.getElementById("lessonDone");
  if (!doneEl || doneEl.dataset.retrying === "1") return;
  const run = FocusDeskQuizRun.quiz(session);
  if (!run.wrong.length) return;

  const openRoundNow = (wrongQuestions) => {
    state.arena = StudySession.again(session, wrongQuestions, "quiz");
    renderArenaCard({ focusMain: true });
  };

  const arenaEl = document.getElementById("studyModalArena");
  const modalEl = document.getElementById("studyModal");
  const sai = Array.from(doneEl.querySelectorAll(".lesson-slip-list li.bad"));
  if (FocusDeskMotion.calm() || !sai.length || !arenaEl) {
    openRoundNow(run.wrong);
    return;
  }

  doneEl.dataset.retrying = "1";
  const retryBtn = document.getElementById("lessonRetryWrongBtn");
  if (retryBtn) retryBtn.disabled = true;

  const snap = FocusDeskSession.snapshot();
  const wide = isWideSlipLayout();
  const cx = window.innerWidth * (wide ? 0.32 : 0.5);
  const cy = window.innerHeight * (wide ? 0.46 : 0.27);
  const rowGapY = Math.min(12, 96 / sai.length);
  const stepDelay = Math.min(70, 370 / sai.length);
  const waitMs = Math.min(760, Math.round(480 + sai.length * stepDelay - 90));

  const rects = sai.map((li) => li.getBoundingClientRect());
  const bay = sai.map((li) => {
    const copy = document.createElement("div");
    copy.className = "lesson-slip-fly";
    copy.setAttribute("aria-hidden", "true");
    copy.innerHTML = li.innerHTML;
    copy.style.left = "0px";
    copy.style.top = "0px";
    arenaEl.append(copy);
    return copy;
  });
  const origin = bay[0].getBoundingClientRect();

  bay.forEach((copy, n) => {
    const r = rects[n];
    const startTop = Math.max(0, Math.min(r.top, window.innerHeight - Math.min(r.height, window.innerHeight)));
    copy.style.left = `${r.left - origin.left}px`;
    copy.style.top = `${startTop - origin.top}px`;
    copy.style.width = `${r.width}px`;
    copy.style.height = `${r.height}px`;
    sai[n].style.visibility = "hidden";

    const x = cx - (r.left + r.width / 2);
    const y = cy + n * rowGapY - (startTop + r.height / 2);
    const rot = (n % 2 ? 1 : -1) * (2 + Math.min(n, 8));
    copy.animate(
      [
        { transform: "none" },
        { transform: `scale(1.05) rotate(${-rot / 2}deg)`, offset: 0.22, easing: "cubic-bezier(0.45, 0, 0.2, 1)" },
        { transform: `translate(${x}px, ${y}px) scale(0.8) rotate(${rot}deg)` },
      ],
      { duration: 480, delay: n * stepDelay, fill: "both", easing: "ease-out" }
    );
  });

  const holdEl = doneEl.querySelector(".lesson-hold");
  const actsEl = doneEl.querySelector(".lesson-acts");
  const holdAnim = holdEl
    ? holdEl.animate(
        [{ transform: "none", opacity: 1 }, { transform: "translateY(46px) scale(0.97)", opacity: 0 }],
        { duration: 280, delay: 240, easing: "ease-in", fill: "forwards" }
      )
    : null;
  const actsAnim = actsEl
    ? actsEl.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 200, fill: "forwards" })
    : null;

  let timerId = 0;
  let leaveObserver = null;
  const clearWatchers = () => {
    if (timerId) {
      clearTimeout(timerId);
      timerId = 0;
    }
    if (leaveObserver) {
      leaveObserver.disconnect();
      leaveObserver = null;
    }
    delete doneEl._restoreIfNoWrong;
  };
  const cleanupCopies = () => {
    bay.forEach((c) => c.remove());
  };
  const restoreSlipWhole = () => {
    clearWatchers();
    cleanupCopies();
    if (holdAnim) holdAnim.cancel();
    if (actsAnim) actsAnim.cancel();
    sai.forEach((li) => {
      li.style.visibility = "";
    });
    delete doneEl.dataset.retrying;
    if (retryBtn) {
      retryBtn.disabled = false;
      retryBtn.hidden = !FocusDeskQuizRun.quiz(session).wrong.length;
    }
    if (retryBtn && retryBtn.hidden) {
      const homeBtn = document.getElementById("lessonHomeBtn");
      if (homeBtn) homeBtn.focus({ preventScroll: true });
    }
  };

  doneEl._restoreIfNoWrong = () => {
    if (!FocusDeskQuizRun.quiz(session).wrong.length && doneEl.isConnected) {
      restoreSlipWhole();
    }
  };

  if (modalEl && typeof MutationObserver === "function") {
    leaveObserver = new MutationObserver(() => {
      if (!isStudyModalOpen() || state.arena !== session || !doneEl.isConnected) {
        clearWatchers();
        cleanupCopies();
      }
    });
    leaveObserver.observe(modalEl, { attributes: true, attributeFilter: ["class"] });
  }

  timerId = setTimeout(() => {
    clearWatchers();
    if (!doneEl.isConnected || !isStudyModalOpen() || state.arena !== session) {
      cleanupCopies();
      return;
    }
    let shown = false;
    commitToArena(snap, session, () => {
      shown = true;
      const latestRun = FocusDeskQuizRun.quiz(session);
      if (!latestRun.wrong.length) {
        restoreSlipWhole();
        return;
      }
      openRoundNow(latestRun.wrong);
      const quizCols = document.getElementById("quizCols");
      if (quizCols && !FocusDeskMotion.calm()) {
        quizCols.animate(
          [{ transform: "scale(0.72) rotate(-3deg)", opacity: 0 }, { transform: "none", opacity: 1 }],
          { duration: 300, easing: "cubic-bezier(0.175, 0.885, 0.32, 1.275)" }
        );
      }
      bay.forEach((copy) => {
        if (!copy.isConnected) return;
        const fade = copy.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 160, fill: "forwards" });
        const rm = () => {
          if (copy.isConnected) copy.remove();
        };
        fade.onfinish = rm;
        setTimeout(rm, 200);
      });
    });
    if (!shown) cleanupCopies(); // another sign-in meanwhile: nothing of this lesson stays
  }, waitMs);
}

function flashcardResultNoteHtml(run) {
  if (run.forgotten.length) {
    return `<p>Nên đọc lại:</p><ul>${run.forgotten
      .map((q) => `<li>${escapeHtml(q.flashcard_front || q.question || "")}</li>`)
      .join("")}</ul>`;
  }
  // A forgotten card that was reported is neither remembered nor to be read again.
  if (!run.known || run.known < run.total) return "<p>Thẻ chưa nhớ đã được báo lỗi, không cần đọc lại.</p>";
  return "<p>Nhớ hết, không thẻ nào bị quên.</p>";
}

function renderFlashcardResult(session, body, snap, focusMain = false) {
  const arenaEl = document.getElementById("studyModalArena");
  if (arenaEl && arenaEl.dataset.view !== "flash-done") AM.phat("xong");
  if (arenaEl) arenaEl.dataset.view = "flash-done";
  renderArenaHud(session);

  const run = FocusDeskQuizRun.cards(session);
  const counterHtml =
    `<b>${run.known}/${run.total}</b> đã nhớ` +
    (run.forgotten.length ? ` · <em>${run.forgotten.length} cần đọc lại</em>` : "");

  body.innerHTML = `
    <div class="fc-arena-stage fc-done-view">
      <div class="fc-count" id="arenaCounter">${counterHtml}</div>
      <div class="fc-done-summary" id="fcDoneSummary">
        <h2>Đọc xong ${run.total} thẻ</h2>
        <div id="fcDoneNote">${flashcardResultNoteHtml(run)}</div>
        <button type="button" id="fcToQuizBtn" class="fc-to-quiz-btn" onclick="startQuizFromFlashcards()">Làm trắc nghiệm</button>
      </div>
    </div>
  `;

  const liveEl = document.getElementById("arenaLive");
  if (liveEl) {
    liveEl.textContent = `Đọc xong ${run.total} thẻ, đã nhớ ${run.known} trên ${run.total} thẻ.`;
  }

  if (!FocusDeskMotion.calm()) {
    const sum = document.getElementById("fcDoneSummary");
    if (sum) {
      sum.animate(
        [{ opacity: 0, transform: "translateY(40px)" }, { opacity: 1, transform: "none" }],
        { duration: 300, easing: "cubic-bezier(0.16, 1, 0.3, 1)" }
      );
    }
  }

  if (focusMain) {
    const btn = document.getElementById("fcToQuizBtn");
    if (btn) btn.focus({ preventScroll: true });
  }

  flushPendingSyncBeforeRefresh()
    .then(() => {
      if (FocusDeskSession.isCurrent(snap)) return refreshAll();
    })
    .catch(() => {});
}

function startQuizFromFlashcards() {
  const session = state.arena;
  if (!session) return;
  if (isStaleArena(session)) return leaveStaleArena();
  const questions = FocusDeskQuizRun.askable(session);
  if (!questions.length) {
    closeStudyArena();
    return;
  }
  state.arena = StudySession.again(session, questions, "quiz");
  renderArenaCard({ focusMain: true });
}
