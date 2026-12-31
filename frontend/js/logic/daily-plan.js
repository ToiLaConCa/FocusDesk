/**
 * FocusDeskDailyPlan - Today's progress x/y (docs/STUDY_SESSION.md R15). Pure: no DOM, no storage.
 * x = questions of today's sessions first answered today, y = x + what is left of those sessions. A question answered
 * on an earlier day belongs to that day (CONTRACT C34). One session counts once, by id.
 */
(function (root) {
  "use strict";

  /** `known`: how many the server says were answered before today, undefined when it lists no answer of today. */
  function sizeToday(session, today, known) {
    const total = Number(session.total_questions) || 0;
    const completed = Math.min(Number(session.completed_questions) || 0, total);
    const byDay = session.by_day || {};
    let before = completed - (byDay[today] || 0);
    if (known !== undefined || session.session_date === today) {
      // Answers of an earlier day that the server had not received yet are in by_day only.
      const earlier = Object.keys(byDay).filter((day) => day < today).reduce((sum, day) => sum + byDay[day], 0);
      before = Math.max(known || 0, earlier);
    }
    before = Math.max(0, Math.min(before, completed));
    return { total: total - before, done: completed - before, subject: Number(session.subject_id) };
  }

  /**
   * @param {Object|null} input.plan bootstrap.daily_plan of today, or null
   * @param {Array} input.rows session rows stored on this device
   * @param {Object|null} input.opened { today, sessions } opened on this device
   * @param {Object|null} input.reviewed { today, count } answers of today that add nothing to x: a finished day done again
   */
  function build({ plan, rows, opened, reviewed, subjects, user, today }) {
    const subjectIds = new Set(subjects.map((s) => Number(s.id)));
    const sessions = {};
    const before = Object.fromEntries(Object.keys(plan?.sessions || {}).map((id) => [id, plan.before?.[id] || 0]));
    const byId = new Map();
    const bySubject = { ...plan?.by_subject };
    const local = opened?.today === today ? { ...opened.sessions } : {};
    for (const session of rows) {
      if (!subjectIds.has(Number(session.subject_id)) || (session.user_id && session.user_id !== user)) continue;
      byId.set(String(session.id), session);
      // studied_on: an older day answered here today, also after midnight without a new opening.
      if (session.session_date === today || session.studied_on === today) sessions[session.id] = sizeToday(session, today, before[session.id]);
      // A prefetched day can be opened offline before its scheduled date.
      if (!plan && session.status !== "completed" && !bySubject[session.subject_id]) {
        const size = Math.max(0, session.total_questions - (session.completed_questions || 0));
        bySubject[session.subject_id] = { tired: size, normal: size, hyped: size };
      }
    }
    // The server and the opened list say which sessions belong to today. The stored row has the numbers.
    for (const [id, total] of Object.entries(plan?.sessions || {})) {
      sessions[id] = sizeToday(byId.get(id) || { total_questions: total }, today, before[id]);
    }
    for (const [id, session] of Object.entries(local)) {
      if (subjectIds.has(Number(session.subject_id))) sessions[id] = sizeToday(byId.get(id) || session, today, before[id]);
    }
    return { user, today, sessions, before, bySubject, local, reviewed: reviewed?.today === today ? reviewed.count : 0 };
  }

  /** The plan with an opened session, or null if that session is not part of today. */
  function withOpened(plan, session) {
    if (!plan || !session || (session.user_id && session.user_id !== plan.user)) return null;
    // Reviewing a day finished earlier is not today's progress. An older day that this opening completed is.
    const doneToday = session.completed_at && formatLocalDate(new Date(session.completed_at)) === plan.today;
    if (session.status === "completed" && session.session_date !== plan.today && !doneToday &&
        !(session.id in plan.sessions)) return null;
    return {
      ...plan,
      sessions: { ...plan.sessions, [session.id]: sizeToday(session, plan.today, plan.before[session.id]) },
      local: {
        ...plan.local,
        [session.id]: { subject_id: session.subject_id, total_questions: session.total_questions },
      },
    };
  }

  function summary(plan, { user, today, mood, activeSubjectId, subjects }) {
    if (!plan || plan.user !== user || plan.today !== today) return { done: 0, target: 0, reviewed: 0 };
    const sessions = Object.values(plan.sessions);
    // A session counts from its first answer on. Before any answer: the size of what the learner would do next.
    const begun = sessions.filter((s) => s.done > 0);
    const target = begun.length
      ? begun.reduce((sum, s) => sum + s.total, 0)
      : sessions.find((s) => s.subject === Number(activeSubjectId))?.total ??
        plan.bySubject[activeSubjectId]?.[mood] ??
        sessions[0]?.total ??
        subjects.map((s) => plan.bySubject[s.id]?.[mood]).find((size) => size > 0) ?? 0;
    return { done: begun.reduce((sum, s) => sum + s.done, 0), target, reviewed: plan.reviewed };
  }

  const FocusDeskDailyPlan = { build, withOpened, summary };
  if (typeof module !== "undefined" && module.exports) module.exports = FocusDeskDailyPlan;
  root.FocusDeskDailyPlan = FocusDeskDailyPlan;
})(typeof globalThis !== "undefined" ? globalThis : window);
