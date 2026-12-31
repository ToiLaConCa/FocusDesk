/**
 * FocusDesk answer kinds: the side of a quiz page where a question without choices is answered (CONTRACT C29).
 * tu_go is typed; lat_the and liet_ke are turned over and graded by the learner. quiz.js sends and shows the result.
 */

const SELF_GRADES = [[1, "Quên"], [3, "Khó"], [4, "Nhớ"], [5, "Dễ"]];

function answerKind(question) {
  if (question.dang === "tu_go") return "typed";
  return question.dang === "lat_the" || question.dang === "liet_ke" ? "self" : "choice";
}

function rightAnswerOf(question) {
  return String((Array.isArray(question.options) && question.options[question.correct_index]) ?? question.flashcard_back ?? "");
}

const listHtml = (answer) => `<ul>${answer.split("; ").map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul>`;

function rightAnswerHtml(question) {
  const answer = rightAnswerOf(question);
  return question.dang === "liet_ke" ? listHtml(answer) : `<p>${escapeHtml(answer)}</p>`;
}

/** The back of a flashcard. */
function cardBackHtml(question) {
  const back = String(question.flashcard_back ?? "");
  return question.dang === "liet_ke" ? listHtml(back) : escapeHtml(back);
}

function answerCardHtml(question, tone = "") {
  return `<div class="quiz-answer-card${tone ? ` ${tone}` : ""}" id="quizAnswerCard"><small>Đáp án</small>${rightAnswerHtml(question)}</div>`;
}

/** The right side while the question is open. */
function answerSideHtml(entry, view) {
  const q = entry.question;
  if (answerKind(q) === "typed") {
    return `
      <form class="quiz-typed" id="quizTypedForm" onsubmit="submitTypedAnswer(event)">
        <label for="quizTypedInput">Câu trả lời của bạn</label>
        <input type="text" id="quizTypedInput" name="answer" maxlength="300" autocomplete="off" autocapitalize="off" spellcheck="false" value="${escapeHtml(view.typed || "")}">
        <p id="quizTypedHint" class="quiz-typed-hint" role="status">${view.usedHint ? escapeHtml(FocusDeskTypedGrade.hint(rightAnswerOf(q))) : ""}</p>
        <div class="quiz-typed-actions">
          <button type="button" id="quizHintBtn" class="quiz-conf-btn" onclick="showTypedHint()"${view.usedHint ? " disabled" : ""}>Gợi ý</button>
          <button type="submit" class="quiz-conf-btn quiz-conf-sure">Trả lời</button>
        </div>
      </form>`;
  }
  if (!entry.revealed) {
    return `<button type="button" id="quizRevealBtn" class="quiz-reveal-btn" onclick="revealSelfAnswer()">Xem đáp án</button>`;
  }
  return answerCardHtml(q) + selfGradesHtml(null, false);
}

function selfGradesHtml(chosen, disabled) {
  const buttons = SELF_GRADES.map(([quality, label], i) =>
    `<button type="button" class="quiz-conf-btn" data-quality="${quality}" aria-pressed="${quality === chosen}"${disabled ? " disabled" : ""} onclick="submitSelfGrade(${quality})">${label}<kbd aria-hidden="true">${i + 1}</kbd></button>`);
  return `<div class="quiz-grades" role="group" aria-label="Bạn nhớ tới đâu?">${buttons.join("")}</div>`;
}

/** The right side after the answer. Returns the card with the right answer. */
function paintKindAnswer(entry, submitted) {
  const side = document.getElementById("quizOptions");
  if (!side) return null;
  const right = submitted.quality >= 3;
  if (answerKind(entry.question) === "typed") {
    const own = submitted.dontKnow ? "" : `<p class="quiz-typed-own ${right ? "ok" : "no"}"><small>Bạn gõ</small>${escapeHtml(submitted.typed)}</p>`;
    side.innerHTML = own + answerCardHtml(entry.question, right ? "ok" : "");
  } else {
    side.innerHTML = answerCardHtml(entry.question) + selfGradesHtml(submitted.quality, true);
  }
  return document.getElementById("quizAnswerCard");
}

function kindFeedbackTitle(question, submitted) {
  if (submitted.dontKnow) return "Không sao, xem lại nhé";
  if (answerKind(question) === "self") {
    return submitted.quality === 1 ? "Không sao, câu này sẽ quay lại sớm" : `Đã ghi: ${SELF_GRADES.find(([quality]) => quality === submitted.quality)[1]}`;
  }
  if (submitted.quality < 3) return "Chưa đúng";
  if (submitted.usedHint) return "Đúng, có xem gợi ý";
  return submitted.quality === 4 ? "Gần đúng, sai dấu hoặc chính tả" : "Đúng rồi!";
}

/** The open question on screen, or null when this kind of answer does not belong to it. */
function openKindEntry(kind) {
  const session = state.arena;
  const entry = StudySession.currentEntry(session);
  if (!entry || entry.state !== "open" || entry._healthChecking || session.mode !== "quiz" || answerKind(entry.question) !== kind) return null;
  return { session, entry, view: cardView(session, entry.key) };
}

function showTypedHint() {
  const open = openKindEntry("typed");
  if (!open) return;
  open.view.usedHint = true;
  document.getElementById("quizTypedHint").textContent = FocusDeskTypedGrade.hint(rightAnswerOf(open.entry.question));
  document.getElementById("quizHintBtn").disabled = true;
  document.getElementById("quizTypedInput").focus({ preventScroll: true });
}

// An input method is still building a letter: its Enter only ends the word.
document.addEventListener("compositionstart", (event) => { event.target.dataset.composing = "1"; });
document.addEventListener("compositionend", ({ target }) => { setTimeout(() => { delete target.dataset.composing; }, 0); });

// The other answers of the subject: typing one of them is a mix-up, not a slip of the finger.
async function otherAnswersOf(question) {
  const rows = window.FocusDeckDB ? await FocusDeckDB.getQuestions(Number(question.subject_id)).catch(() => []) : [];
  return rows.filter((row) => row.id !== question.id).map((row) => rightAnswerOf(normalizeQuestionForArena({ ...row }))).filter(Boolean);
}

async function submitTypedAnswer(event) {
  event.preventDefault();
  const open = openKindEntry("typed");
  const input = document.getElementById("quizTypedInput");
  if (!open || input.dataset.composing) return;
  const { session, entry, view } = open;
  view.typed = input.value;
  if (!FocusDeskTypedGrade.sameText(view.typed)) {
    document.getElementById("quizTypedHint").textContent = "Hãy gõ câu trả lời, hoặc bấm Không biết.";
    input.focus({ preventScroll: true });
    return;
  }
  const snap = FocusDeskSession.snapshot(() => state.arena === session && StudySession.isCurrentOpen(session, entry.key));
  const typed = view.typed.trim();
  const usedHint = Boolean(view.usedHint);
  const quality = FocusDeskTypedGrade.grade(typed, rightAnswerOf(entry.question), await otherAnswersOf(entry.question), usedHint);
  return FocusDeskSession.continueIfCurrent(snap, () => submitQuizAnswer(
    { answer_text: typed, used_hint: usedHint, correct: quality >= 3 },
    { typed, quality, usedHint }
  ));
}

function revealSelfAnswer() {
  const open = openKindEntry("self");
  if (!open || open.entry.revealed) return;
  StudySession.flipCard(open.session, open.entry.key);
  AM.phat("lat");
  renderArenaCard();
  document.querySelector("#quizOptions .quiz-grades button")?.focus({ preventScroll: true });
}

function submitSelfGrade(quality) {
  const open = openKindEntry("self");
  if (!open || !open.entry.revealed) return;
  return submitQuizAnswer({ mode: "flashcard", quality }, { quality });
}

/** Keys 1-4 once the answer is turned over. Returns whether the key was meant for this kind of question. */
function handleKindKey(event) {
  const open = openKindEntry("self");
  if (!open) return Boolean(openKindEntry("typed"));
  const grade = open.entry.revealed && SELF_GRADES[Number(event.key) - 1];
  if (grade) {
    event.preventDefault();
    submitSelfGrade(grade[0]);
  }
  return true;
}
