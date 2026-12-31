/**
 * FocusDeskRail - Which stages the practice rail shows (docs/CONTRACT.md C23).
 * Pure: no DOM, no storage, no network, no clock.
 */
(function (root) {
  "use strict";

  // days: the study days of the subject, old ones first. A stage belongs to a study day, not to a daily lesson.
  // number: of the boss that is next; null when it is not known: then the chapter of today, which begins the next day only.
  function chapter({ number: known, days, today, daysPerBoss }) {
    const todaysNumber = days.filter((day) => day.date < today).length + 1;
    const number = known ?? Math.ceil(todaysNumber / daysPerBoss);
    const bossDay = daysPerBoss * number;
    const first = bossDay - daysPerBoss + 1;
    const cart = Math.min(Math.max(todaysNumber - first, 0), daysPerBoss - 1);
    const stages = [];
    for (let k = 0; k < daysPerBoss - 1; k++) {
      const day = first + k;
      const studied = days[day - 1] || null;
      stages.push({
        day,
        state: k === cart ? "now" : k < cart ? "done" : "lock",
        tomorrow: k === cart && todaysNumber < day,
        date: studied && studied.date,
        stars: studied ? studied.stars : 0,
        lessonDay: studied && studied.lesson_day,
      });
    }
    return {
      number,
      kind: number % 2 === 1 ? "minor" : "main",
      first,
      bossDay,
      today: todaysNumber,
      todayDone: days.some((day) => day.date === today),
      daysLeft: Math.max(0, bossDay - todaysNumber),
      cart,
      stages,
    };
  }

  /** Which study day of the subject `today` is, the N of "Ngày N": the study days before today + 1. `subject`: a row of GET /subjects. */
  function studyDay(subject, today) {
    const days = Number(subject?.study_days) || 0;
    return subject?.last_study_day === today ? days : days + 1;
  }

  /** The stored days of a rail, up to the count in the subject's own row, which is newer. Of the days added only the last date is known. */
  function upToDate(days, subject) {
    const missing = (Number(subject?.study_days) || 0) - days.length;
    if (missing <= 0) return days;
    const added = Array.from({ length: missing }, () => ({ date: "", answers: 0, correct: 0, stars: 0, lesson_day: null }));
    added[missing - 1].date = subject.last_study_day;
    return [...days, ...added];
  }

  const FocusDeskRail = { chapter, studyDay, upToDate };
  if (typeof module !== "undefined" && module.exports) module.exports = FocusDeskRail;
  root.FocusDeskRail = FocusDeskRail;
})(typeof globalThis !== "undefined" ? globalThis : window);
