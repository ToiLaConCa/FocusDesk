/**
 * FocusDeskQuizRun - What a lesson on screen has reached: results per question, answers right in a row, XP,
 * questions to do again (docs/STUDY_SESSION.md R20). Read from the entries of the session, nothing is counted twice:
 * `correct` of an entry is null until its answer is saved.
 * Pure: no DOM, no storage.
 */
(function (root) {
  "use strict";

  const XP_RIGHT = 10; // backend/app/game_config.json, compared in tests/backend/test_exp.py
  const XP_WRONG = 2;

  // The lesson's own questions. One reported before it was answered is out of the lesson.
  function own(session) {
    return session.entries.filter((e) => !e.retry && (e.correct !== null || !e.reported));
  }

  /** The lesson's questions that may come back: a reported one is out from then on, also when it was answered before. */
  function askable(session) {
    const reported = new Set(session.entries.filter((e) => e.reported).map((e) => e.question.id));
    return own(session).map((e) => e.question).filter((q) => !reported.has(q.id));
  }

  // A question the learner grades alone earns nothing, as on the server (CONTRACT C12): it is sent as a flashcard.
  const earns = (e) => e.question.dang !== "lat_the" && e.question.dang !== "liet_ke";

  /** A quiz: `results` has "right", "wrong" or null per question, in the order of the lesson. */
  function quiz(session) {
    const entries = own(session);
    const results = entries.map((e) => (e.correct === null ? null : e.correct ? "right" : "wrong"));
    const given = results.filter(Boolean);
    const right = given.filter((r) => r === "right").length;
    const open = askable(session);
    const paid = entries.filter(earns).map((e) => e.correct).filter((correct) => correct !== null);
    const paidRight = paid.filter(Boolean).length;
    return {
      results,
      right,
      total: entries.length,
      combo: given.length - 1 - given.lastIndexOf("wrong"),
      xp: paidRight * XP_RIGHT + (paid.length - paidRight) * XP_WRONG,
      wrong: entries.filter((e, i) => results[i] === "wrong").map((e) => e.question).filter((q) => open.includes(q)),
    };
  }

  /** Flashcards: `known` = cards remembered the last time they were turned, `forgotten` = every card forgotten once and not reported, `combo` = remembered in a row. */
  function cards(session) {
    const known = new Set();
    const forgotten = new Map();
    for (const e of session.entries) {
      if (e.correct) known.add(e.question.id);
      if (e.correct === false) forgotten.set(e.question.id, e.question);
    }
    const open = askable(session);
    const given = session.entries.map((e) => e.correct).filter((correct) => correct !== null);
    return { total: own(session).length, known: known.size, combo: given.length - 1 - given.lastIndexOf(false), forgotten: [...forgotten.values()].filter((q) => open.includes(q)) };
  }

  /**
   * How many of these questions are due by `today` and how many on `tomorrow` (YYYY-MM-DD): a lesson that goes over
   * midnight has both. Null while an answer is not on the server yet (`waiting`: ids of those questions) or a date is
   * missing: the schedule is made by the server only.
   */
  function due(questionIds, rows, waiting, today, tomorrow) {
    const dates = questionIds.map((id) => (waiting.has(id) ? null : rows.get(id)?.next_review_date));
    if (!dates.every(Boolean)) return null;
    return { today: dates.filter((date) => date <= today).length, tomorrow: dates.filter((date) => date === tomorrow).length };
  }

  /** The explanation of a question: why the answer is right, and one line per wrong option (docs/CONTRACT.md C24), or "". */
  function explanationParts(text) {
    const [why, wrong] = String(text || "").split(/\n+Vì sao các lựa chọn khác sai:\s*/);
    return { why: why.trim(), wrong: (wrong || "").trim() };
  }

  const FocusDeskQuizRun = { XP_RIGHT, XP_WRONG, askable, quiz, cards, due, explanationParts };
  if (typeof module !== "undefined" && module.exports) module.exports = FocusDeskQuizRun;
  root.FocusDeskQuizRun = FocusDeskQuizRun;
})(typeof globalThis !== "undefined" ? globalThis : window);
