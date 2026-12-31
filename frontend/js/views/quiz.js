/**
 * FocusDesk Quiz & Flashcard Study Arena view rendering and interaction handlers.
 * Choose & result screens live in /js/views/lesson.js.
 */

let _lastRenderedArenaCard = null;
let _cachedAskConfidence = null;

const QUIZ_FLAME_MOODS = {
  sleep: ["M22 49h6M36 49h6", "M29 58q3 3 6 0"],
  idle: ["M25 46v4M39 46v4", "M24 56q8 7 16 0"],
  think: ["M24 44v4M38 44v4", "M28 59h9"],
  happy: ["M22 49q3-6 6 0M36 49q3-6 6 0", "M23 55q9 13 18 0Z"],
  wow: ["M22 46a3 3.5 0 1 0 6 0a3 3.5 0 1 0-6 0M36 46a3 3.5 0 1 0 6 0a3 3.5 0 1 0-6 0", "M23 54q9 17 18 0Z"],
  sad: ["M22 46l7 3M42 46l-7 3", "M25 61q7-7 14 0"],
};

const QUIZ_FLAME_GESTURES = {
  think: [["none", "rotate(-10deg)", "rotate(8deg)", "rotate(-6deg)", "none"], 900],
  happy: [["none", "translateY(-16px) scale(.9,1.15)", "translateY(0) scale(1.18,.82)", "translateY(-7px)", "none"], 620],
  wow: [["none", "translateY(-22px) rotate(-180deg) scale(1.25)", "translateY(-22px) rotate(-360deg) scale(1.25)", "rotate(-360deg) scale(1.15,.85)", "rotate(-360deg)"], 850],
  sad: [["none", "scale(1.15,.7) translateY(6px)", "scale(1.1,.78) translateY(5px)", "scale(1.1,.78) translateY(5px)", "none"], 1100],
};

// What the learner tapped or submitted on a card, per (session, key). View state only: it locks nothing.
const _cardViews = new WeakMap();

function cardView(session, key) {
  let cards = _cardViews.get(session);
  if (!cards) _cardViews.set(session, (cards = new Map()));
  let view = cards.get(key);
  if (!view) {
    cards.set(key, (view = {
      option: null,
      confidence: null,
      submitted: null,
      saveError: null,
      typed: "",
      usedHint: false,
    }));
  }
  return view;
}

function isStudyModalOpen() {
  const modal = document.getElementById("studyModal");
  return Boolean(modal && !modal.classList.contains("hidden"));
}

function formatSaveError(err) {
  if (err && err.name === "QuotaExceededError") {
    return "Bộ nhớ thiết bị đã đầy, không thể lưu câu trả lời. Hãy giải phóng dung lượng rồi thử lại.";
  }
  return (err && err.message) || "Không thể lưu câu trả lời. Vui lòng thử lại.";
}

// The same user signed in again is another owner too (docs/ARCHITECTURE.md rule 3).
function isStaleArena(session) {
  return Boolean(window.FocusDeckDB) && session.cacheOwner !== FocusDeckDB.currentOwner();
}

// What a finished save or animation shows. After another sign-in the lesson on screen belongs to nobody here: it closes.
function commitToArena(snap, session, change) {
  if (FocusDeskSession.commitIfCurrent(snap, change)) return;
  if (state.arena === session && isStudyModalOpen()) leaveStaleArena();
}

function hideFlashcardGradePill() {
  const pill = document.getElementById("fcGradePill");
  if (!pill) return;
  clearTimeout(pill._hideTimer);
  pill.classList.add("hidden");
}

function showFlashcardGradePill(grade, thoughtMs) {
  const pill = document.getElementById("fcGradePill");
  if (!pill || !grade) return;
  const secs = Math.max(0, Math.round((thoughtMs || 0) / 1000));
  pill.textContent = `${grade.label} · nghĩ ${secs} giây`;
  pill.className = `fc-grade-pill is-${grade.tone}`;
  clearTimeout(pill._hideTimer);
  pill._hideTimer = setTimeout(() => {
    pill.classList.add("hidden");
  }, 1600);
}

function leaveStaleArena() {
  if (window.FocusDeskFlashcard) window.FocusDeskFlashcard.detach();
  if (window.FocusDeskStudyCards) window.FocusDeskStudyCards.detach();
  const comboEl = document.getElementById("arenaCombo");
  if (comboEl && comboEl._moodTimer) {
    clearTimeout(comboEl._moodTimer);
    comboEl._moodTimer = null;
  }
  hideFlashcardGradePill();
  closeModal("studyModal");
  showToast("Tài khoản đã thay đổi — bài học này đã đóng. Hãy mở lại.", 4500);
}

function onAnswerSaved() {
  refreshDailyPlan().catch(() => {});
}

// Call after the new content is in place: scrolling the old content first makes the browser lay it out for nothing.
function resetArenaScrollIfNewCard(session, key, mode, preserveOnError) {
  if (preserveOnError) return false;
  const changed =
    !_lastRenderedArenaCard ||
    _lastRenderedArenaCard.session !== session ||
    _lastRenderedArenaCard.key !== key ||
    _lastRenderedArenaCard.mode !== mode;
  _lastRenderedArenaCard = { session, key, mode };
  if (changed) {
    const modalArena = document.querySelector("#studyModal .modal-arena");
    if (modalArena) modalArena.scrollTop = 0;
  }
  return changed;
}

function syncStudyMotionPause() {
  const arenaEl = document.getElementById("studyModalArena");
  if (!arenaEl) return;
  const paused = document.hidden || !isStudyModalOpen() || FocusDeskMotion.calm();
  arenaEl.classList.toggle("study-animations-paused", paused);
}

function ensureStudyMotionVisibilityWatcher() {
  if (document.body.dataset.studyVisBound) return;
  document.body.dataset.studyVisBound = "1";
  document.addEventListener("visibilitychange", syncStudyMotionPause);
}

function setFlameMoodFace(comboEl, mood) {
  const svg = comboEl && comboEl.querySelector("svg");
  if (!svg || !QUIZ_FLAME_MOODS[mood]) return;
  comboEl.dataset.mood = mood;
  const eyes = svg.querySelector(".eyes");
  const mouth = svg.querySelector(".mouth");
  if (eyes) eyes.setAttribute("d", QUIZ_FLAME_MOODS[mood][0]);
  if (mouth) mouth.setAttribute("d", QUIZ_FLAME_MOODS[mood][1]);
}

function ensureHeaderComboMounted(comboEl) {
  if (!comboEl) return;
  if (!comboEl.querySelector("svg")) {
    comboEl.innerHTML =
      FocusDeskFlame.svg({ eyes: "M22 49h6M36 49h6", mouth: "M29 58q3 3 6 0" }) +
      `<span><b id="arenaComboCount">0</b><small>đúng liền</small></span>`;
  }
}

function triggerFlameGesture(mood, session, snap, isCorrect, settleCombo) {
  const comboEl = document.getElementById("arenaCombo");
  if (!comboEl) return;
  clearTimeout(comboEl._moodTimer);
  comboEl.querySelector(".zzz")?.remove();
  setFlameMoodFace(comboEl, mood);
  if (!FocusDeskMotion.calm()) {
    const svg = comboEl.querySelector("svg");
    const spec = QUIZ_FLAME_GESTURES[mood];
    if (svg && spec) {
      svg.animate(spec[0].map((transform) => ({ transform })), {
        duration: spec[1],
        easing: "cubic-bezier(0.16, 1, 0.3, 1)",
      });
    }
    if (mood === "sad") {
      const tear = document.createElement("u");
      tear.className = "quiz-tear";
      comboEl.append(tear);
      const anim = tear.animate(
        [
          { transform: "translateY(0) scale(.3)", opacity: 0 },
          { opacity: 1, offset: 0.25 },
          { transform: "translateY(30px) scale(1)", opacity: 0 },
        ],
        { duration: 900, iterations: 1, delay: 250, fill: "both" }
      );
      const drop = () => { if (tear.isConnected) tear.remove(); };
      anim.onfinish = drop;
      setTimeout(drop, 1250);
    }
  }
  if (isCorrect !== undefined) {
    comboEl._moodTimer = setTimeout(() => {
      commitToArena(snap, session, () => {
        if (state.arena !== session || !isStudyModalOpen()) return;
        const c = document.getElementById("arenaCombo");
        if (!c) return;
        if (isCorrect) {
          setFlameMoodFace(c, settleCombo >= 3 ? "wow" : "happy");
        } else {
          renderArenaHud(session);
        }
      });
    }, 1700);
  }
}

function renderArenaHud(session) {
  ensureStudyMotionVisibilityWatcher();
  syncStudyMotionPause();
  const segsEl = document.getElementById("arenaSegs");
  const comboEl = document.getElementById("arenaCombo");
  const xpChipEl = document.getElementById("arenaXpChip");
  const xpEl = document.getElementById("arenaXp");
  const stillFlame = session.mode === "quiz" && session.index >= session.entries.length; // The slip is on screen.

  const showHud = Boolean(session && session.mode === "quiz");
  if (segsEl) segsEl.setAttribute("aria-hidden", "true");
  if (comboEl) comboEl.setAttribute("aria-hidden", showHud ? "false" : "true");
  if (xpChipEl) xpChipEl.setAttribute("aria-hidden", showHud ? "false" : "true");

  if (!session || session.mode !== "quiz" || !window.FocusDeskQuizRun) {
    return;
  }

  const run = FocusDeskQuizRun.quiz(session);
  const ownEntries = session.entries.filter((e) => !e.retry && (e.correct !== null || !e.reported));
  const cur = StudySession.currentEntry(session);
  const curOwnIdx = cur && !cur.retry ? ownEntries.indexOf(cur) : -1;

  if (segsEl) {
    const segClasses = run.results.map((r, idx) => {
      if (r === "right") return "arena-seg ok";
      if (r === "wrong") return "arena-seg no";
      if (idx === curOwnIdx) return "arena-seg now";
      return "arena-seg";
    });
    if (segsEl.children.length !== segClasses.length) {
      segsEl.innerHTML = segClasses.map((cls) => `<i class="${cls}"></i>`).join("");
    } else {
      for (let k = 0; k < segClasses.length; k += 1) {
        if (segsEl.children[k].className !== segClasses[k]) {
          segsEl.children[k].className = segClasses[k];
        }
      }
    }
  }

  if (comboEl) {
    ensureHeaderComboMounted(comboEl);
    const isHot = run.combo > 0;
    comboEl.className = `arena-chip arena-combo${isHot ? " hot" : ""}${stillFlame ? " is-still" : ""}`;
    const countEl = comboEl.querySelector("#arenaComboCount");
    if (countEl) countEl.textContent = String(run.combo);
    const baseMood = run.combo >= 3 ? "wow" : run.combo ? (stillFlame ? "happy" : "idle") : "sleep";
    setFlameMoodFace(comboEl, baseMood);
    if (!isHot && !stillFlame) {
      if (!comboEl.querySelector(".zzz")) {
        comboEl.insertAdjacentHTML("beforeend", '<i class="zzz" aria-hidden="true">z<small>z</small></i>');
      }
    } else {
      comboEl.querySelector(".zzz")?.remove();
    }
  }

  if (xpEl) {
    const prevXp = Number(xpEl.textContent) || 0;
    if (xpEl.textContent !== String(run.xp)) {
      xpEl.textContent = String(run.xp);
      if (run.xp > prevXp && !FocusDeskMotion.calm() && xpChipEl) {
        xpChipEl.animate(
          [{ transform: "scale(1)" }, { transform: "scale(1.18) rotate(4deg)", offset: 0.4 }, { transform: "scale(1)" }],
          { duration: 300, easing: "cubic-bezier(0.175, 0.885, 0.32, 1.275)" }
        );
        const coin = xpChipEl.querySelector("svg");
        if (coin) {
          coin.animate([{ transform: "rotateY(0)" }, { transform: "rotateY(360deg)" }], {
            duration: 300,
            easing: "cubic-bezier(0.16, 1, 0.3, 1)",
          });
        }
      }
    }
  }
}

function updateArenaProgressDisplay() {
  const session = state.arena;
  if (!session || !Array.isArray(session.entries)) return;

  if (session.mode === "quiz") {
    renderArenaHud(session);
    const ownEntries = session.entries.filter((e) => !e.retry && (e.correct !== null || !e.reported));
    const cur = StudySession.currentEntry(session);
    const counterEl = document.getElementById("arenaCounter");
    if (counterEl && cur) {
      const ownPos = Math.max(1, ownEntries.indexOf(cur) + 1);
      counterEl.textContent = `Câu ${ownPos}/${ownEntries.length}`;
    }
    const againBtn = document.getElementById("lessonRetryWrongBtn");
    if (againBtn) {
      const hasWrong = Boolean(FocusDeskQuizRun.quiz(session).wrong.length);
      againBtn.hidden = !hasWrong;
      if (!hasWrong) {
        const doneEl = document.getElementById("lessonDone");
        if (doneEl && typeof doneEl._restoreIfNoWrong === "function") {
          doneEl._restoreIfNoWrong();
        }
      }
    }
    const nextBtn = document.getElementById("arenaNextBtn");
    if (nextBtn) nextBtn.textContent = nextQuestionLabel(session);
    return;
  }

  if (session.mode === "flashcard" && window.FocusDeskQuizRun) {
    const run = FocusDeskQuizRun.cards(session);
    const counterEl = document.getElementById("arenaCounter");
    if (counterEl) {
      counterEl.innerHTML =
        `<b>${run.known}/${run.total}</b> đã nhớ` +
        (run.forgotten.length ? ` · <em>${run.forgotten.length} cần đọc lại</em>` : "");
    }
    const leftEl = document.getElementById("fcLeft");
    if (leftEl) leftEl.textContent = String(session.entries.length - session.index);
    const noteEl = document.getElementById("fcDoneNote");
    if (noteEl) noteEl.innerHTML = flashcardResultNoteHtml(run);
  }
}

function nextQuestionLabel(session) {
  return session.index >= session.entries.length - 1 ? "Xem kết quả" : "Câu tiếp theo";
}

function formatQuizSourceLine(q) {
  const sourceFile = typeof q.source_file === "string" ? q.source_file.trim() : "";
  const sourceExcerpt = typeof q.source_excerpt === "string" ? q.source_excerpt.trim() : "";
  if (sourceFile && sourceExcerpt) {
    return `Nguồn: ${sourceFile} · “${sourceExcerpt}”`;
  }
  if (sourceFile) return `Nguồn: ${sourceFile}`;
  if (sourceExcerpt) return `Nguồn: ${sourceExcerpt}`;
  return "";
}

function formatFlashcardBackExplanation(q) {
  const backText = String(q.flashcard_back || "").trim();
  const explText = FocusDeskQuizRun.explanationParts(q.explanation).why;
  if (!explText) return "";
  const norm = (s) => s.trim().replace(/\s+/g, " ").toLowerCase();
  const nb = norm(backText);
  const ne = norm(explText);
  if (!ne || nb === ne || nb.includes(ne)) return "";
  return explText;
}

/** The question sheet and its answers. js/warm.js draws a sample with it too. */
function quizCardHtml(entry, view, { tagHtml, dayLabel, pos, total }) {
  const q = entry.question;
  const isOpen = entry.state === "open";
  const reviewTag = q.is_review
    ? `<span class="quiz-review-badge">${FocusDeckIcons.svg("rotate-ccw")}<span>Câu ôn</span></span>`
    : "";
  const disabled = isOpen ? "" : "disabled";
  const kind = answerKind(q);
  const options = kind === "choice" && Array.isArray(q.options) ? q.options.slice(0, 6) : [];

  return `
    <div class="quiz-cols" id="quizCols">
      <div class="quiz-left" id="quizLeft">
        <div class="quiz-page" id="quizPage">
          <div class="quiz-rings" aria-hidden="true"></div>
          <i class="quiz-tape" aria-hidden="true"></i>
          <header class="quiz-page-head">
            ${tagHtml}
            <small id="arenaDayBadge">${escapeHtml(dayLabel)}</small>
            ${reviewTag}
            <em id="arenaCounter">Câu ${pos}/${total}</em>
            <button type="button" class="arena-report-btn" id="arenaReportBtn" onclick="reportArenaQuestion()" title="Báo câu hỏng" aria-label="Báo câu hỏng">
              ${FocusDeckIcons.svg("flag")}
            </button>
          </header>
          <h2 id="quizQuestion" class="quiz-question">${escapeHtml(q.question || "")}</h2>
          <button type="button" id="quizDontKnowBtn" class="quiz-idk-btn" aria-pressed="false" ${disabled} onclick="submitQuizChoice(null, null, true)"${isOpen && kind !== "self" ? "" : " hidden"}>Không biết</button>
        </div>
        <div id="quizFeedback" class="quiz-feedback" aria-live="polite"></div>
      </div>
      <div class="quiz-options" id="quizOptions">
        ${kind !== "choice" && isOpen ? answerSideHtml(entry, view) : ""}
        ${options
          .map(
            (opt, idx) => `
          <div class="quiz-opt-card${String(opt).length > 32 ? " is-long" : ""}" data-opt-row="${idx}">
            <button type="button" class="quiz-opt" data-idx="${idx}" aria-pressed="false" ${disabled} onclick="chooseQuizOption(${idx})">
              <b class="quiz-opt-letter" aria-hidden="true">${String.fromCharCode(65 + idx)}</b>
              <span class="quiz-opt-text">${escapeHtml(opt)}</span>
              <span class="quiz-opt-status"></span>
            </button>
          </div>
        `
          )
          .join("")}
      </div>
    </div>
  `;
}

function renderArenaCard(opts = {}) {
  const snap = FocusDeskSession.snapshot();
  const session = state.arena;
  if (!session) return;
  if (isStaleArena(session)) return leaveStaleArena();

  const body = document.getElementById("arenaBody");
  const arenaEl = document.getElementById("studyModalArena");
  if (!body) return;
  if (arenaEl) arenaEl.querySelectorAll(".lesson-slip-fly").forEach((el) => el.remove());
  const focusMain = Boolean(opts.focusMain);

  if (session.mode === null) {
    if (window.FocusDeskFlashcard) window.FocusDeskFlashcard.detach();
    if (window.FocusDeskStudyCards) window.FocusDeskStudyCards.detach();
    renderLessonChoose(session, body, focusMain);
    resetArenaScrollIfNewCard(session, "choose", null, false);
    return;
  }

  if (session.index >= session.entries.length) {
    if (window.FocusDeskFlashcard) window.FocusDeskFlashcard.detach();
    if (window.FocusDeskStudyCards) window.FocusDeskStudyCards.detach();
    if (session.mode === "quiz") {
      renderQuizResult(session, body, snap, focusMain);
    } else {
      renderFlashcardResult(session, body, snap, focusMain);
    }
    resetArenaScrollIfNewCard(session, "done", session.mode, false);
    return;
  }

  const entry = StudySession.currentEntry(session);
  const key = entry.key;
  const q = entry.question;
  const isOpen = entry.state === "open";
  const view = cardView(session, key);

  StudySession.markShown(session, key);

  if (session.mode === "quiz") {
    if (window.FocusDeskFlashcard) window.FocusDeskFlashcard.detach();
    if (window.FocusDeskStudyCards) window.FocusDeskStudyCards.detach();
    if (arenaEl) arenaEl.dataset.view = "quiz";

    const ownEntries = session.entries.filter((e) => !e.retry && (e.correct !== null || !e.reported));
    const ownPos = Math.max(1, ownEntries.indexOf(entry) + 1);
    const ownTotal = ownEntries.length;
    const tagHtml = renderLessonTagHtml(session.subjectId);
    const dayLabel = getLessonDayLabel(session);
    body.innerHTML = quizCardHtml(entry, view, { tagHtml, dayLabel, pos: ownPos, total: ownTotal });

    renderArenaHud(session);
    const isNewCard = resetArenaScrollIfNewCard(session, key, "quiz", Boolean(isOpen && view.saveError));
    const syncAsk = state.bootstrap?.ask_confidence;
    const initialAsk = Boolean(syncAsk ?? _cachedAskConfidence ?? true);

    paintChoice(view, initialAsk && isOpen);
    if (entry.state === "answered") {
      paintAnswer(session, entry);
    } else if (isOpen) {
      paintSaveError(view);
      if (isNewCard && !FocusDeskMotion.calm()) {
        FocusDeskMotion.go([document.getElementById("quizQuestion")], { opacity: 0, transform: "translateX(40px)" }, 260, 0);
        FocusDeskMotion.go(document.querySelectorAll("#quizOptions > *"), { opacity: 0, transform: "translateX(40px)" }, 260, 55, 60);
      }
      if (focusMain) {
        const firstOpt = document.querySelector("#quizOptions :is(.quiz-opt, input, .quiz-reveal-btn, .quiz-grades button)");
        if (firstOpt) firstOpt.focus({ preventScroll: true });
      }
    }

    if (syncAsk === undefined || syncAsk === null) {
      shouldAskConfidence()
        .then((ask) => {
          FocusDeskSession.commitIfCurrent(snap, () => {
            if (state.arena === session && StudySession.isCurrentOpen(session, key)) {
              paintChoice(view, Boolean(ask));
            }
          });
        })
        .catch(() => {});
    }
    return;
  }

  // Flashcard mode
  if (arenaEl) arenaEl.dataset.view = "flash";
  renderArenaHud(session);

  if (StudySession.shouldShowFan(session) && window.FocusDeskStudyCards) {
    StudySession.markFanDone(session);
    renderFlashcardFan(session, snap, body, focusMain);
    resetArenaScrollIfNewCard(session, "fan", "flashcard", false);
    return;
  }
  StudySession.markFanDone(session);
  if (window.FocusDeskStudyCards) window.FocusDeskStudyCards.detach();

  const run = FocusDeskQuizRun.cards(session);
  const doneCount = StudySession.answeredCount(session);
  const remaining = session.entries.length - session.index;
  const doneStackHtml =
    doneCount > 0
      ? `<div class="fc-done-stack" data-count="${doneCount}" aria-label="Thẻ cũ đã qua: ${doneCount}">
          ${doneCount >= 3 ? '<div class="fc-done-layer layer-2" aria-hidden="true"></div>' : ""}
          ${doneCount >= 2 ? '<div class="fc-done-layer layer-1" aria-hidden="true"></div>' : ""}
          <div class="fc-done-top">
            <span class="fc-done-count">${doneCount}</span>
            <span class="fc-done-label">Đã qua</span>
          </div>
        </div>`
      : "";
  const counterHtml =
    `<b>${run.known}/${run.total}</b> đã nhớ` +
    (run.forgotten.length ? ` · <em>${run.forgotten.length} cần đọc lại</em>` : "");
  const reviewTag = q.is_review
    ? `<span class="quiz-review-badge fc-review-badge">${FocusDeckIcons.svg("rotate-ccw")}<span>Câu ôn</span></span>`
    : "";
  const frontSizeClass = flashcardTextSizeClass(q.flashcard_front);
  const backSizeClass = flashcardTextSizeClass(q.flashcard_back);
  const backExpl = formatFlashcardBackExplanation(q);

  body.innerHTML = `
    <div class="fc-arena-stage">
      ${reviewTag}
      <div class="fc-count" id="arenaCounter">${counterHtml}</div>
      <div class="fc-msg" id="fcMsg">Còn <span id="fcLeft">${remaining}</span> thẻ · chạm để lật, rồi kéo theo hướng nào cũng được</div>
      <div class="flashcard-scene">
        ${doneStackHtml}
        <div class="fc-half l" id="fcHalfLeft" aria-hidden="true">Quên</div>
        <div class="fc-half r" id="fcHalfRight" aria-hidden="true">Nhớ</div>
        <div class="flashcard-swipe-wrap" id="flashcardSwipeWrap">
          <div
            class="flashcard ${entry.flipped ? "flipped" : ""}"
            id="flashcardEl"
            role="button"
            tabindex="0"
            aria-pressed="${entry.flipped ? "true" : "false"}"
            aria-label="Thẻ ghi nhớ: ${escapeHtml(q.flashcard_front)}. Chạm hoặc nhấn Space/Enter để lật; sau khi lật, kéo sang trái để Quên, kéo sang phải để Nhớ"
          >
            <div class="flashcard-face front">
              <div class="fc-face-center">
                <div class="fc-text ${frontSizeClass}">${escapeHtml(q.flashcard_front)}</div>
              </div>
              <small class="fc-face-hint">Chạm để xem đáp án</small>
            </div>
            <div class="flashcard-face back">
              <div class="fc-face-center">
                <div class="fc-text ${backSizeClass}">${cardBackHtml(q)}</div>
                ${backExpl ? `<div class="fc-excerpt">${escapeHtml(backExpl)}</div>` : ""}
              </div>
              <small class="fc-face-hint">Kéo sang trái: Quên · sang phải: Nhớ</small>
            </div>
          </div>
        </div>
      </div>
      <div class="fc-secondary-actions">
        <button type="button" class="arena-report-btn fc-report-btn" id="arenaReportBtn" onclick="reportArenaQuestion()" title="Báo câu hỏng" aria-label="Báo câu hỏng">
          ${FocusDeckIcons.svg("flag")}
        </button>
      </div>
    </div>
  `;

  resetArenaScrollIfNewCard(session, key, "flashcard", Boolean(isOpen && view.saveError));
  if (focusMain) {
    const cardEl = document.getElementById("flashcardEl");
    if (cardEl) cardEl.focus({ preventScroll: true });
  }

  if (window.FocusDeskFlashcard) {
    let swipeAnimDone = null;
    const swipeAnimPromise = new Promise((resolve) => {
      swipeAnimDone = resolve;
    });
    window.FocusDeskFlashcard.attach({
      wrap: document.getElementById("flashcardSwipeWrap"),
      card: document.getElementById("flashcardEl"),
      leftHalf: document.getElementById("fcHalfLeft"),
      rightHalf: document.getElementById("fcHalfRight"),
      onFlip: () => flipFlashcard(),
      onBlockedSwipe: () => {
        const msg = document.getElementById("fcMsg");
        if (msg) msg.textContent = "Lật thẻ xem đáp án trước đã";
      },
      canSwipe: () => entry.revealed && entry.state === "open" && !entry._healthChecking,
      beforeSwipe: () => serverMayBeAsked(session, entry, FocusDeskSession.snapshot()),
      onSwipeStart: (dir) => {
        if (isStaleArena(session)) {
          leaveStaleArena();
          return;
        }
        const swipeSnap = FocusDeskSession.snapshot();
        const thoughtMs = entry.thoughtMs;
        const cardGrade = FocusDeskCardGrade.grade(dir, thoughtMs);
        const saving = StudySession.submit(
          session,
          key,
          { mode: "flashcard", quality: cardGrade.quality },
          { healthChecked: true }
        );
        if (!saving) {
          swipeAnimDone();
          return;
        }
        const savePromise = FocusDeskDesktop.untilStored(saving);
        savePromise.then((res) => {
          commitToArena(swipeSnap, session, () => {
            if (!res.ok) {
              showToast(formatSaveError(res.error), 4500);
            } else {
              onAnswerSaved();
              FocusDeskSound.answer(cardGrade.quality >= 3, FocusDeskQuizRun.cards(session).combo);
              showFlashcardGradePill(cardGrade, thoughtMs);
              syncAnswer(q.id, res.eventId).catch(() => {});
            }
          });
        });
        Promise.all([savePromise, swipeAnimPromise]).then(([res]) => {
          commitToArena(swipeSnap, session, () => {
            if (res.ok) {
              if (state.arena === session && StudySession.advance(session, key) && isStudyModalOpen()) {
                renderArenaCard({ focusMain: true });
              }
            } else if (state.arena === session && StudySession.isCurrent(session, key) && isStudyModalOpen()) {
              renderArenaCard();
            }
          });
        });
      },
      onSwipe: () => {
        if (typeof swipeAnimDone === "function") swipeAnimDone();
      },
      onCancel: () => {
        if (typeof swipeAnimDone === "function") swipeAnimDone();
      },
      isLocked: () => entry.state !== "open" || Boolean(entry._healthChecking),
    });
  } else {
    const cardEl = document.getElementById("flashcardEl");
    if (cardEl) cardEl.addEventListener("click", flipFlashcard);
  }
}

function flashcardTextSizeClass(text) {
  const value = String(text || "");
  const lines = value.split("\n").length;
  if (value.length > 180 || lines > 5) return "is-long";
  if (value.length > 80 || lines > 2) return "is-medium";
  return "";
}

function renderFlashcardFan(session, snap, body, focusMain = false) {
  if (window.FocusDeskFlashcard) window.FocusDeskFlashcard.detach();
  const run = FocusDeskQuizRun.cards(session);
  const counterHtml =
    `<b>${run.known}/${run.total}</b> đã nhớ` +
    (run.forgotten.length ? ` · <em>${run.forgotten.length} cần đọc lại</em>` : "");
  body.innerHTML = `
    <div class="fc-arena-stage">
      <div class="fc-msg" id="fcMsg">Chọn một lá bất kỳ để bắt đầu</div>
      <div class="fc-count" id="arenaCounter">${counterHtml}</div>
      <div class="fc-fan-host" id="fcFanHost"></div>
    </div>
  `;
  const count = StudySession.fanSize(session);
  window.FocusDeskStudyCards.renderFan({
    container: document.getElementById("fcFanHost"),
    msgEl: document.getElementById("fcMsg"),
    cards: session.entries.slice(session.index, session.index + Math.min(5, count)).map((item) => item.question),
    totalCount: count,
    onPick: (pickedOffset, whileShuffling) => {
      commitToArena(snap, session, () => {
        if (state.arena !== session || !isStudyModalOpen()) return;
        if (whileShuffling) StudySession.shuffleFan(session);
        if (StudySession.pickFan(session, pickedOffset)) renderArenaCard({ focusMain: true });
      });
    },
    onShuffle: () => {
      commitToArena(snap, session, () => {
        if (state.arena !== session || !isStudyModalOpen() || session.mode !== "flashcard") return;
        if (StudySession.shuffleFan(session)) renderFlashcardFan(session, snap, body);
      });
    },
  });
  if (focusMain) {
    const firstFanCard = body.querySelector(".fc-fan-card");
    if (firstFanCard) firstFanCard.focus({ preventScroll: true });
  }
}

function paintChoice(view, showConfidence) {
  document.getElementById("quizConfidenceSeg")?.remove();
  document.querySelectorAll("#quizOptions .quiz-opt-card").forEach((row) => {
    const btn = row.querySelector(".quiz-opt");
    if (!btn) return;
    const idx = Number(btn.dataset.idx);
    const selected = idx === view.option;
    row.classList.toggle("pick", selected);
    btn.classList.toggle("pending-selected", selected);
    btn.setAttribute("aria-pressed", selected ? "true" : "false");
    if (selected && showConfidence) {
      const seg = document.createElement("div");
      seg.className = "quiz-sure";
      seg.id = "quizConfidenceSeg";
      seg.setAttribute("role", "group");
      seg.setAttribute("aria-label", "Độ chắc chắn");
      const guessBtn = document.createElement("button");
      guessBtn.type = "button";
      guessBtn.className = `quiz-conf-btn${view.confidence === "guess" ? " active" : ""}`;
      guessBtn.dataset.confidence = "guess";
      guessBtn.setAttribute("aria-pressed", view.confidence === "guess" ? "true" : "false");
      guessBtn.disabled = btn.disabled;
      guessBtn.textContent = "Đoán";
      guessBtn.onclick = () => chooseQuizConfidence("guess");

      const sureBtn = document.createElement("button");
      sureBtn.type = "button";
      sureBtn.className = `quiz-conf-btn quiz-conf-sure${view.confidence === "sure" ? " active" : ""}`;
      sureBtn.dataset.confidence = "sure";
      sureBtn.setAttribute("aria-pressed", view.confidence === "sure" ? "true" : "false");
      sureBtn.disabled = btn.disabled;
      sureBtn.textContent = "Chắc chắn";
      sureBtn.onclick = () => chooseQuizConfidence("sure");

      seg.append(guessBtn, sureBtn);
      row.append(seg);

      if (!FocusDeskMotion.calm() && !btn.disabled) {
        [guessBtn, sureBtn].forEach((b, j) => {
          b.animate(
            [{ transform: "scale(0.3)", opacity: 0 }, { transform: "none", opacity: 1 }],
            { duration: 220, delay: j * 50, easing: "cubic-bezier(0.175, 0.885, 0.32, 1.275)", fill: "backwards" }
          );
        });
      }
    }
  });
}

function paintSaveError(view) {
  const feedback = document.getElementById("quizFeedback");
  if (!feedback) return;
  if (!view.saveError) {
    feedback.innerHTML = "";
    return;
  }
  feedback.innerHTML = `
    <div class="feedback-box bad" role="alert">
      <h3>Không thể lưu câu trả lời</h3>
      <p class="feedback-explanation">${escapeHtml(view.saveError)} Vui lòng chọn lại đáp án để thử lại.</p>
    </div>
  `;
}

function triggerCorrectSparks(cardRow) {
  if (!cardRow || FocusDeskMotion.calm()) return;
  const r = cardRow.getBoundingClientRect();
  if (!r.width || !r.height) return;
  const x = r.left + 60;
  const y = r.top + r.height / 2;
  for (let k = 0; k < 12; k += 1) {
    const spit = document.createElement("u");
    spit.className = `quiz-spit${k % 2 ? " is-gold" : ""}`;
    spit.style.left = `${x}px`;
    spit.style.top = `${y}px`;
    document.body.append(spit);
    const deg = k * 30;
    const dist = 60 + Math.random() * 40;
    const anim = spit.animate(
      [
        { transform: `rotate(${deg}deg) translateY(-14px)`, opacity: 1 },
        { transform: `rotate(${deg}deg) translateY(-${dist}px) scale(0.3)`, opacity: 0 },
      ],
      { duration: 600, easing: "cubic-bezier(0.16, 1, 0.3, 1)", fill: "forwards" }
    );
    const rm = () => { if (spit.isConnected) spit.remove(); };
    anim.onfinish = rm;
    setTimeout(rm, 650);
  }
  const floatEl = document.createElement("div");
  floatEl.className = "quiz-xp-float";
  floatEl.setAttribute("aria-hidden", "true");
  floatEl.textContent = `+${FocusDeskQuizRun.XP_RIGHT} XP`;
  floatEl.style.left = `${Math.max(12, r.right - 130)}px`;
  floatEl.style.top = `${Math.max(12, r.top)}px`;
  document.body.append(floatEl);
  const fAnim = floatEl.animate(
    [
      { opacity: 0, transform: "translateY(10px)" },
      { opacity: 1, transform: "translateY(-20px)", offset: 0.3 },
      { opacity: 0, transform: "translateY(-70px)" },
    ],
    { duration: 900, fill: "forwards" }
  );
  const rmFloat = () => { if (floatEl.isConnected) floatEl.remove(); };
  fAnim.onfinish = rmFloat;
  setTimeout(rmFloat, 950);
}

function buildQuizFeedbackTitle(isCorrect, confidence, dontKnow) {
  if (dontKnow) return "Không sao, xem lại nhé";
  if (isCorrect) {
    if (confidence === "sure") return "Đúng, và bạn chắc!";
    if (confidence === "guess") return "Đúng rồi, đoán trúng.";
    return "Đúng rồi!";
  }
  if (confidence === "sure") return "Chắc mà chưa đúng, nhớ kỹ chỗ này";
  return "Chưa đúng";
}

// Shows the result of an answered quiz card. Returns the review hint element, if any.
function paintAnswer(session, entry, opts = {}) {
  const submitted = cardView(session, entry.key).submitted;
  if (!submitted) return null;
  const { selectedIndex, confidence, dontKnow } = submitted;
  const q = entry.question;
  const kind = answerKind(q);
  const isCorrect = !dontKnow && (kind === "choice" ? selectedIndex === q.correct_index : submitted.quality >= 3);
  const animateNow = Boolean(opts.animate);

  document.getElementById("quizConfidenceSeg")?.remove();
  const dkBtn = document.getElementById("quizDontKnowBtn");
  if (dkBtn) {
    dkBtn.setAttribute("aria-pressed", dontKnow ? "true" : "false");
    dkBtn.hidden = true;
    dkBtn.disabled = true;
  }

  let correctRow = kind === "choice" ? null : paintKindAnswer(entry, submitted);
  let wrongRow = kind === "choice" ? null : correctRow;

  document.querySelectorAll("#quizOptions .quiz-opt-card").forEach((row) => {
    const btn = row.querySelector(".quiz-opt");
    if (!btn) return;
    const idx = Number(btn.dataset.idx);
    const isChosen = !dontKnow && idx === selectedIndex;
    const statusEl = btn.querySelector(".quiz-opt-status");
    row.classList.remove("pick", "ok", "no", "dim");
    btn.classList.remove("pending-selected", "correct", "wrong", "dim");
    btn.disabled = true;
    btn.setAttribute("aria-pressed", isChosen ? "true" : "false");
    row.querySelectorAll(".quiz-stamp").forEach((el) => el.remove());

    if (idx === q.correct_index) {
      correctRow = row;
      row.classList.add("ok");
      btn.classList.add("correct");
      if (isChosen) {
        btn.insertAdjacentHTML("beforeend", '<i class="quiz-stamp" aria-hidden="true">ĐÚNG</i>');
      }
      if (statusEl) {
        statusEl.innerHTML = `${FocusDeckIcons.svg("check", { size: 22 })}<span class="sr-only">Đáp án đúng</span>`;
      }
    } else if (isChosen) {
      wrongRow = row;
      row.classList.add("no");
      btn.classList.add("wrong");
      btn.insertAdjacentHTML("beforeend", '<i class="quiz-stamp" aria-hidden="true">SAI</i>');
      if (statusEl) {
        statusEl.innerHTML = `${FocusDeckIcons.svg("x", { size: 22 })}<span class="sr-only">Bạn chọn sai</span>`;
      }
    } else {
      row.classList.add("dim");
      btn.classList.add("dim");
    }
  });

  if (animateNow && !FocusDeskMotion.calm()) {
    if (kind === "self") {
      // The learner knows already how it went; a card gives no XP either (C12).
    } else if (isCorrect && correctRow) {
      triggerCorrectSparks(correctRow);
      correctRow.animate(
        [{ transform: "scale(1)" }, { transform: "scale(1.06)", offset: 0.4 }, { transform: "scale(1)" }],
        { duration: 300, easing: "cubic-bezier(0.175, 0.885, 0.32, 1.275)" }
      );
    } else if (!isCorrect && wrongRow) {
      wrongRow.animate([0, -12, 10, -7, 5, 0].map((x) => ({ transform: `translateX(${x}px)` })), { duration: 300 });
    }
    const stampEl = document.querySelector("#quizOptions .quiz-stamp");
    if (stampEl) {
      stampEl.animate(
        [{ transform: "scale(2.6)", opacity: 0 }, { transform: "none", opacity: 1 }],
        { duration: 240, easing: "cubic-bezier(0.6, 0, 0.8, 0.6)", fill: "backwards" }
      );
    }
  }

  const feedback = document.getElementById("quizFeedback");
  if (!feedback) return null;
  const title = kind === "choice" ? buildQuizFeedbackTitle(isCorrect, confidence, dontKnow) : kindFeedbackTitle(q, submitted);
  const { why, wrong } = FocusDeskQuizRun.explanationParts(q.explanation);
  const sourceLine = formatQuizSourceLine(q);
  const metaParts = [];
  if (sourceLine) metaParts.push(`<span class="feedback-source">${escapeHtml(sourceLine)}</span>`);
  metaParts.push(`<span id="reviewHint" class="feedback-hint">Lịch ôn sẽ tính khi đồng bộ</span>`);

  feedback.innerHTML = `
    <div class="feedback-box ${isCorrect ? "ok" : "bad"}">
      <h3>${escapeHtml(title)}</h3>
      <div class="feedback-text">
        <p class="feedback-explanation">${escapeHtml(why)}</p>
        ${wrong ? `<details class="feedback-wrong"><summary>Vì sao các lựa chọn khác sai</summary><p class="feedback-explanation">${escapeHtml(wrong)}</p></details>` : ""}
      </div>
      <small class="feedback-meta">${metaParts.join(" · ")}</small>
      <div class="feedback-actions">
        <button type="button" id="arenaSaveNoteBtn" class="feedback-note-btn" onclick="saveArenaCurrentQuestionToNote()">Lưu note</button>
        <button type="button" id="arenaNextBtn" class="feedback-next-btn" onclick="nextArenaQuestion()">${nextQuestionLabel(session)}</button>
      </div>
    </div>
  `;

  if (animateNow && !FocusDeskMotion.calm()) {
    const box = feedback.querySelector(".feedback-box");
    if (box) {
      box.animate(
        [{ opacity: 0, transform: "translateY(12px)" }, { opacity: 1, transform: "none" }],
        { duration: 280, easing: "cubic-bezier(0.16, 1, 0.3, 1)" }
      );
    }
  }

  const nextBtn = document.getElementById("arenaNextBtn");
  if (nextBtn && animateNow) {
    nextBtn.focus({ preventScroll: true });
  }
  return feedback.querySelector("#reviewHint");
}

function flipFlashcard() {
  const session = state.arena;
  const entry = StudySession.currentEntry(session);
  if (!entry || entry._healthChecking || session.mode !== "flashcard") return;
  const res = StudySession.flipCard(session, entry.key);
  if (!res) return;
  AM.phat("lat");
  const el = document.getElementById("flashcardEl");
  if (el) {
    el.classList.toggle("flipped", res.flipped);
    el.setAttribute("aria-pressed", res.flipped ? "true" : "false");
  }
}

async function shouldAskConfidence() {
  const snap = FocusDeskSession.snapshot();
  const val = state.bootstrap?.ask_confidence ?? (await FocusDeckDB.getAskConfidence().catch(() => true));
  FocusDeskSession.commitIfCurrent(snap, () => {
    _cachedAskConfidence = Boolean(val);
  });
  return Boolean(val);
}

function chooseQuizConfidence(confidence) {
  if (confidence !== "sure" && confidence !== "guess") return;
  const session = state.arena;
  const entry = StudySession.currentEntry(session);
  if (!entry || entry.state !== "open" || entry._healthChecking || session.mode !== "quiz") return;
  const view = cardView(session, entry.key);
  if (view.option === null) return;
  view.confidence = confidence;
  submitQuizChoice(view.option, confidence, false);
}

async function chooseQuizOption(index) {
  const session = state.arena;
  const entry = StudySession.currentEntry(session);
  if (!entry || entry.state !== "open" || entry._healthChecking || session.mode !== "quiz") return;
  const key = entry.key;
  const snap = FocusDeskSession.snapshot(
    () => state.arena === session && StudySession.isCurrentOpen(session, key) && session.mode === "quiz"
  );
  const view = cardView(session, key);
  view.option = index;
  view.confidence = null;
  const ask = state.bootstrap?.ask_confidence ?? (await shouldAskConfidence());
  if (view.option === null || !FocusDeskSession.isCurrent(snap)) return;
  if (ask) {
    FocusDeskSession.commitIfCurrent(snap, () => {
      paintChoice(view, true);
      const comboEl = document.getElementById("arenaCombo");
      if (comboEl) triggerFlameGesture("think", session, snap);
    });
    return;
  }
  return FocusDeskSession.continueIfCurrent(snap, () => submitQuizChoice(view.option, null, false));
}

async function syncAnswer(questionId, eventId, hint, opts = {}) {
  const snap = FocusDeskSession.snapshot();
  if (!window.FocusDeckSync || !navigator.onLine) return;
  const joined = FocusDeckSync.isSyncing;
  await FocusDeckSync.sync();
  if (!FocusDeskSession.isCurrent(snap)) return;
  if (joined && (await FocusDeckDB.getPendingAnswerQuestionIds(snap.user)).has(questionId)) {
    await FocusDeckSync.sync();
    if (!FocusDeskSession.isCurrent(snap)) return;
  }
  if ((await FocusDeckDB.getPendingAnswerQuestionIds(snap.user)).has(questionId)) return;
  const failed = typeof FocusDeckDB.getSyncFailed === "function"
    ? await FocusDeckDB.getSyncFailed(snap.user)
    : await FocusDeckDB.getMeta("sync_failed", []);
  if (!FocusDeskSession.isCurrent(snap)) return;
  if (failed.some((event) => event.event_id === eventId)) return;
  const saved = await FocusDeckDB.get("questions", questionId);
  if (!saved?.next_review_date) return;
  FocusDeskSession.commitIfCurrent(snap, () => {
    if (opts.session && (state.arena !== opts.session || !StudySession.isCurrent(opts.session, opts.key))) return;
    const message = `Ôn lại sau ${saved.interval_days} ngày`;
    if (hint && hint.isConnected) {
      hint.textContent = `${message} (${saved.next_review_date})`;
    } else if (!hint && !opts.suppressToast) {
      showToast(message, 2500);
    }
  });
}

function setArenaCardControlsDisabled(session, _entry, disabled) {
  if (session.mode === "quiz") {
    document
      .querySelectorAll("#quizOptions :is(button, input), #quizConfidenceSeg button, #quizDontKnowBtn")
      .forEach((b) => (b.disabled = disabled));
  }
}

function serverMayBeAsked(session, entry, snap) {
  if (!window.FocusDeskDeviceRole || window.FocusDeskDeviceRole.mayWorkOffline()) {
    return true;
  }
  const key = entry.key;
  if (entry._healthChecking || entry.state !== "open" || (session.mode === "flashcard" && !entry.revealed)) {
    return false;
  }
  if (isStaleArena(session)) {
    leaveStaleArena();
    return false;
  }
  entry._healthChecking = true;
  setArenaCardControlsDisabled(session, entry, true);
  return (async () => {
    let check;
    try {
      check = await window.FocusDeskDeviceRole.checkHealthBeforeAnswer();
    } finally {
      entry._healthChecking = false;
    }
    if (!FocusDeskSession.isCurrent(snap) || isStaleArena(session)) {
      commitToArena(snap, session, () => {
        if (state.arena === session && isStudyModalOpen()) leaveStaleArena();
      });
      return false;
    }
    if (!check.allowed) {
      FocusDeskSession.commitIfCurrent(snap, () => {
        if (state.arena === session && StudySession.isCurrent(session, key) && isStudyModalOpen()) {
          setArenaCardControlsDisabled(session, entry, false);
          if (session.mode === "quiz") {
            const view = cardView(session, key);
            view.option = null;
            view.confidence = null;
            view.saveError = check.reason;
            paintChoice(view, false);
            paintSaveError(view);
          }
        }
        showToast(check.reason, 4500);
      });
      return false;
    }
    return (
      entry.state === "open" &&
      state.arena === session &&
      StudySession.isCurrent(session, key) &&
      (session.mode !== "flashcard" || entry.revealed)
    );
  })();
}

function submitQuizChoice(selectedIndex, confidence = null, dontKnow = false) {
  const selected = dontKnow ? null : selectedIndex;
  return submitQuizAnswer(
    { selected_index: selected, confidence, dont_know: Boolean(dontKnow) },
    { selectedIndex: selected, confidence: dontKnow ? null : confidence, dontKnow: Boolean(dontKnow) }
  );
}

// `answer` is stored and sent, `shown` is what the result on this card says about it.
async function submitQuizAnswer(answer, shown) {
  const session = state.arena;
  const entry = StudySession.currentEntry(session);
  if (!entry || entry.state !== "open" || entry._healthChecking || session.mode !== "quiz") return;
  if (isStaleArena(session)) return leaveStaleArena();
  const snap = FocusDeskSession.snapshot();
  const key = entry.key;
  const q = entry.question;
  const view = cardView(session, key);

  const gate = serverMayBeAsked(session, entry, snap);
  if (gate !== true && !(await gate)) return;

  const ask = Boolean(state.bootstrap?.ask_confidence ?? _cachedAskConfidence ?? true);
  const savePromise = StudySession.submit(
    session,
    key,
    { mode: "quiz", ...answer },
    {
      askConfidence: ask,
      healthChecked: true,
    }
  );
  if (!savePromise) return;

  let started = false;
  commitToArena(snap, session, () => {
    started = true;
    view.submitted = { ...shown, confidence: ask ? shown.confidence : null };
    view.saveError = null;
    view.option = shown.selectedIndex ?? null;
    paintChoice(view, false);
    setArenaCardControlsDisabled(session, entry, true);
    const feedback = document.getElementById("quizFeedback");
    if (feedback) feedback.innerHTML = "";
  });
  if (!started) return;

  const res = await FocusDeskDesktop.untilStored(savePromise);
  const isShown = () => state.arena === session && StudySession.isCurrent(session, key) && isStudyModalOpen();
  if (!res.ok) {
    commitToArena(snap, session, () => {
      view.submitted = null;
      view.option = null;
      view.confidence = null;
      view.saveError = formatSaveError(res.error);
      showToast(view.saveError, 4500);
      if (isShown()) renderArenaCard();
    });
    return;
  }

  let hint = null;
  let painted = false;
  commitToArena(snap, session, () => {
    onAnswerSaved();
    if (!isShown()) return;
    renderArenaHud(session);
    const run = FocusDeskQuizRun.quiz(session);
    hint = paintAnswer(session, entry, { animate: true });
    FocusDeskSound.answer(res.isCorrect, run.combo);
    triggerFlameGesture(res.isCorrect ? (run.combo >= 3 ? "wow" : "happy") : "sad", session, snap, res.isCorrect, run.combo);
    if (!FocusDeskMotion.calm()) {
      const comboEl = document.getElementById("arenaCombo");
      if (comboEl) {
        comboEl.animate(
          [
            { transform: "scale(1)" },
            { transform: res.isCorrect ? "scale(1.5) rotate(-10deg)" : "scale(0.7)", offset: 0.4 },
            { transform: "scale(1)" },
          ],
          { duration: 300, easing: "cubic-bezier(0.175, 0.885, 0.32, 1.275)" }
        );
      }
    }
    painted = true;
  });

  if (painted && FocusDeskSession.isCurrent(snap)) {
    syncAnswer(q.id, res.eventId, hint, {
      suppressToast: !res.isCorrect,
      session,
      key,
    }).catch(() => {});
  }
}

function nextArenaQuestion() {
  const session = state.arena;
  const entry = StudySession.currentEntry(session);
  if (!entry) return;
  if (StudySession.advance(session, entry.key)) {
    renderArenaCard({ focusMain: true });
  }
}

function handleQuizKeydown(e) {
  if (!isStudyModalOpen()) return;
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  if (
    e.target instanceof Element &&
    e.target.closest("input, textarea, select, [contenteditable='true']")
  ) {
    return;
  }
  const session = state.arena;
  if (!session || session.mode !== "quiz") return;
  const entry = StudySession.currentEntry(session);
  if (!entry || entry.state !== "open" || entry._healthChecking) return;

  if (handleKindKey(e)) return;
  if (e.key >= "1" && e.key <= "6") {
    const idx = Number(e.key) - 1;
    const opts = Array.isArray(entry.question.options) ? entry.question.options : [];
    if (idx < opts.length) {
      e.preventDefault();
      chooseQuizOption(idx);
    }
    return;
  }

  const lower = e.key.toLowerCase();
  if (lower === "d" || lower === "c") {
    const seg = document.getElementById("quizConfidenceSeg");
    if (seg && seg.isConnected) {
      e.preventDefault();
      chooseQuizConfidence(lower === "d" ? "guess" : "sure");
    }
  }
}

document.addEventListener("keydown", handleQuizKeydown);
