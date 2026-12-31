/**
 * FocusDeskTypedGrade - The quality of a typed answer (docs/CONTRACT.md C29), so that the screen can say it at once and
 * without a connection. The same rules as backend/app/logic/grading.py, compared in tests/e2e/test_answer_kinds.py;
 * the schedule is still made by the server. Pure: no DOM, no storage.
 */
(function (root) {
  "use strict";

  const WRONG = 1, HARD = 3, GOOD = 4, EASY = 5;
  const OUTER = " .,;:!?…\"'“”‘’()[]{}«»";

  function sameText(value) {
    let text = String(value).normalize("NFC").toLowerCase().trim().split(/\s+/).join(" ");
    while (text && OUTER.includes(text[text.length - 1])) text = text.slice(0, -1);
    while (text && OUTER.includes(text[0]) && !/^[.,]\p{Nd}/u.test(text)) text = text.slice(1);
    return text;
  }

  const withoutAccents = (text) => text.replace(/đ/g, "d").normalize("NFD").replace(/\p{M}/gu, "");
  const numbers = (text) => (text.match(/\p{Nd}+/gu) || []).join(" ");

  // Whether at most `most` letters have to be added, removed or changed.
  function isWithin(first, second, most) {
    const a = [...first], b = [...second];
    if (Math.abs(a.length - b.length) > most) return false;
    let row = [...Array(b.length + 1).keys()];
    for (let i = 1; i <= a.length; i += 1) {
      const last = row;
      row = [i];
      for (let j = 1; j <= b.length; j += 1) {
        row.push(Math.min(last[j] + 1, row[j - 1] + 1, last[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1)));
      }
    }
    return row[b.length] <= most;
  }

  function isSmallSlip(typed, answer) {
    const a = sameText(typed), b = sameText(answer);
    if (numbers(a) !== numbers(b)) return false;
    const letters = (b.match(/[\p{L}\p{N}]/gu) || []).length;
    return withoutAccents(a) === withoutAccents(b) || isWithin(a, b, letters < 5 ? 0 : letters < 10 ? 1 : 2);
  }

  /** `otherAnswers`: of the same subject. One of them is another word of the material, not a slip. */
  function grade(typed, answer, otherAnswers, usedHint) {
    const text = sameText(typed), right = sameText(answer);
    if (text && text === right) return usedHint ? HARD : EASY;
    if (!text || !isSmallSlip(typed, answer)) return WRONG;
    if (otherAnswers.some((other) => sameText(other) === text && sameText(other) !== right)) return WRONG;
    return usedHint ? HARD : GOOD;
  }

  /** What the hint gives away: the first letter and the length. */
  function hint(answer) {
    const text = String(answer).trim();
    const letters = text.match(/[\p{L}\p{N}]/gu) || [];
    const words = text.split(/\s+/).length;
    return `Bắt đầu bằng “${letters[0] || text[0] || ""}”, ${letters.length} chữ cái${words > 1 ? `, ${words} từ` : ""}`;
  }

  const FocusDeskTypedGrade = { grade, hint, sameText };
  if (typeof module !== "undefined" && module.exports) module.exports = FocusDeskTypedGrade;
  root.FocusDeskTypedGrade = FocusDeskTypedGrade;
})(typeof globalThis !== "undefined" ? globalThis : window);
