/**
 * FocusDeskCardGrade - How well a flashcard was known: the side it was dragged to and the thinking time,
 * from the card on screen to its first flip (docs/STUDY_SESSION.md R17). Pure: no DOM, no storage.
 */
(function (root) {
  "use strict";

  const FORGOT = { quality: 1, label: "Quên", tone: "forgot" };
  const HARD = { quality: 3, label: "Khó", tone: "hard" };
  const GOOD = { quality: 4, label: "Nhớ", tone: "good" };
  const EASY = { quality: 5, label: "Dễ", tone: "easy" };

  function grade(side, thoughtMs) {
    if (side === "left") return FORGOT;
    // Over a minute: the learner left the computer, the time says nothing.
    if (thoughtMs == null || thoughtMs > 60000) return GOOD;
    if (thoughtMs < 4000) return EASY;
    return thoughtMs <= 12000 ? GOOD : HARD;
  }

  const FocusDeskCardGrade = { grade };
  if (typeof module !== "undefined" && module.exports) module.exports = FocusDeskCardGrade;
  root.FocusDeskCardGrade = FocusDeskCardGrade;
})(typeof globalThis !== "undefined" ? globalThis : window);
