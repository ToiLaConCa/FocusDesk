/**
 * FocusDeskSessionCount - Which questions of a session are already counted (docs/STUDY_SESSION.md R4, R12, R14).
 * Pure: no DOM, no storage.
 *
 * Two facts are stored, and the numbers on screen are always computed from them, never added to or subtracted from:
 * - `row.server` {completed, correct, status}: the numbers of the newest server row.
 * - the counted list {question id: {eventId, correct, base?, unsure?}} of an account and a session. It survives a
 *   sign-out and the end of the day, so a question answered again is never counted twice.
 *   base: the server's numbers may already contain this answer. Without it they cannot.
 *   day: the local date it was answered on; the row's `by_day` {date: number of questions} is computed from it.
 *   unsure: given up after too many failed pushes; in no total, but answering the question again is not new.
 */
(function (root) {
  "use strict";

  function countedKey(user, sessionId) {
    return `counted:${user || "anon"}:${sessionId}`;
  }

  // {today, count}: answers of today to questions that were counted before.
  function reviewedKey(user) {
    return `reviewed:${user || "anon"}`;
  }

  // The list without answers the server refused.
  function withoutFailed(countedMap, syncFailedList) {
    const failed = new Set((Array.isArray(syncFailedList) ? syncFailedList : []).map((item) => item && item.event_id));
    return Object.fromEntries(
      Object.entries(countedMap || {}).filter(
        ([, info]) => info && info.eventId != null && (info.unsure || !failed.has(info.eventId))
      )
    );
  }

  /** Was this question already answered in this session, as far as this device knows? */
  function isListed(countedMap, syncFailedList, questionId) {
    return Boolean(withoutFailed(countedMap, syncFailedList)[String(questionId)]);
  }

  // R14: the owner's queued first answers for this session that the counted list does not hold.
  function queuedOffRow(events, owner, sessionId, countedMap, syncFailedList) {
    const listed = withoutFailed(countedMap, syncFailedList);
    const failed = new Set((Array.isArray(syncFailedList) ? syncFailedList : []).map((item) => item && item.event_id));
    const offRow = {};
    [...(events || [])]
      .sort((a, b) => (a.seq || 0) - (b.seq || 0))
      .forEach((ev) => {
        if (!ev || ev.type !== "answer" || ev.retry || ev.repeat || failed.has(ev.event_id)) return;
        if ((ev.user_id || null) !== (owner || null) || ev.count_session_id !== sessionId) return;
        const qKey = String(ev.payload && ev.payload.question_id);
        if (listed[qKey] || offRow[qKey]) return;
        offRow[qKey] = { eventId: ev.event_id, correct: Boolean(ev.correct), day: ev.payload.local_date, ...(ev.attempted ? { base: true } : {}) };
      });
    return offRow;
  }

  function tally(countedMap) {
    const sum = { listed: 0, listedCorrect: 0, outside: 0, outsideCorrect: 0 };
    for (const info of Object.values(countedMap)) {
      if (info.unsure) continue;
      sum.listed += 1;
      sum.listedCorrect += info.correct ? 1 : 0;
      if (info.base) continue;
      sum.outside += 1;
      sum.outsideCorrect += info.correct ? 1 : 0;
    }
    return sum;
  }

  function byDay(countedMap) {
    const days = {};
    for (const info of Object.values(countedMap)) {
      if (!info.unsure && info.day) days[info.day] = (days[info.day] || 0) + 1;
    }
    return days;
  }

  // Rows stored before `server` existed: what is left of their numbers without the listed answers.
  function serverNumbers(row, countedMap) {
    if (row.server) return row.server;
    const sum = tally(countedMap);
    return {
      completed: Math.max(0, Number(row.completed_questions || 0) - sum.outside),
      correct: Math.max(0, Number(row.correct_count || 0) - sum.outsideCorrect),
      status: "active",
    };
  }

  /** The one computation of a session's numbers: the server's, and the listed answers they cannot contain. */
  function numbersOf(row, server, countedMap, total, nowIso) {
    const sum = tally(countedMap);
    const upTo = (n) => (total > 0 ? Math.min(total, n) : n);
    const completed = upTo(Math.max(server.completed + sum.outside, sum.listed));
    const done = server.status === "completed" || (total > 0 && completed >= total);
    return {
      ...row,
      server,
      by_day: byDay(countedMap),
      completed_questions: completed,
      correct_count: upTo(Math.max(server.correct + sum.outsideCorrect, sum.listedCorrect)),
      status: done ? "completed" : "active",
      completed_at: done ? row.completed_at || nowIso : null,
    };
  }

  function sizeOf(row, fallbackTotal) {
    return Math.max(0, Number(row.total_questions || fallbackTotal || 0));
  }

  /** An answer given on this device. A completed day takes no more. */
  function computeCountedSessionProgress(row, countedMap, syncFailedList, questionId, eventId, isCorrect, fallbackTotal, nowIso, offRow, day) {
    if (!row || row.status === "completed") {
      return { shouldUpdate: false, counted: null, updatedRow: row };
    }
    const before = withoutFailed(countedMap, syncFailedList);
    const server = serverNumbers(row, before);
    const counted = { ...before, ...(offRow || {}) };
    const qKey = String(questionId);
    if (!counted[qKey]) counted[qKey] = { eventId, correct: Boolean(isCorrect), day };
    return { shouldUpdate: true, counted, updatedRow: numbersOf(row, server, counted, sizeOf(row, fallbackTotal), nowIso) };
  }

  /** Offline reopening: the row with every answer of this device, and the questions not to ask again. */
  function applyCountedMaxForReopen(row, countedMap, syncFailedList, nowIso, offRow) {
    const before = withoutFailed(countedMap, syncFailedList);
    const counted = { ...before, ...(offRow || {}) };
    const knownQuestionIds = Object.keys(counted).filter((id) => !counted[id].unsure).map(Number);
    if (!row || row.status === "completed") {
      return { session: row ? { ...row } : row, knownQuestionIds, counted, changed: false };
    }
    const session = numbersOf(row, serverNumbers(row, before), counted, sizeOf(row), nowIso);
    const changed = ["completed_questions", "correct_count", "status"].some((key) => session[key] !== row[key]);
    return { session, knownQuestionIds, counted, changed };
  }

  // The server's number of answered questions never goes down, and a finished day stays finished. With the same
  // numbers the reply asked for first is the older one (its total may be). A time ahead of now is a clock set back.
  function isOlderThan(row, server, askedAt, now) {
    if (!server) return false;
    const completed = Number(row.completed_questions || 0);
    return completed < server.completed ||
      (server.status === "completed" && row.status !== "completed") ||
      (completed === server.completed && row.status === server.status && askedAt < server.askedAt && server.askedAt <= now);
  }

  /**
   * A row from the server, with the answers it cannot contain: still queued and never sent.
   * `askedAt`: when this device sent the request (ms).
   * Returns the row to store and the counted list that goes with it, or null for a row older than the stored one.
   */
  function mergeServerRow(row, stored, countedMap, syncFailedList, events, user, nowIso, askedAt = Date.parse(nowIso)) {
    if (isOlderThan(row, stored && stored.server, askedAt, Date.parse(nowIso))) return null;
    const sessionId = Number(row.id);
    const neverSent = new Set((events || []).filter((ev) => ev && !ev.attempted).map((ev) => ev.event_id));
    const counted = {
      ...withoutFailed(countedMap, syncFailedList),
      ...queuedOffRow(events, user, sessionId, countedMap, syncFailedList),
    };
    for (const [qid, info] of Object.entries(counted)) {
      if (!info.unsure && !neverSent.has(info.eventId)) counted[qid] = { ...info, base: true };
    }
    const server = {
      completed: Number(row.completed_questions || 0),
      correct: Number(row.correct_count || 0),
      status: row.status,
      askedAt,
    };
    const here = (events || []).filter((ev) =>
      ev && ev.type === "answer" && !ev.retry && ev.count_session_id === sessionId && (ev.user_id || null) === (user || null));
    const lastFirstAnswer = here.filter((ev) => !ev.repeat).map((ev) => ev.client_ts).filter(Boolean).sort().pop();
    const merged = numbersOf(row, server, counted, sizeOf(row), lastFirstAnswer || nowIso);
    // The day of the last answer here: from the stored row, and from the queue when a sign-out emptied the cache.
    // Answering again in a finished day is a review, not progress.
    const days = row.status === "completed" ? [] : here.filter((ev) => merged.status !== "completed" || !ev.repeat)
      .map((ev) => ev.payload.local_date);
    const studiedOn = [stored && stored.studied_on, ...days].filter(Boolean).sort().pop();
    return { row: { ...merged, ...(studiedOn ? { studied_on: studiedOn } : {}) }, counted };
  }

  /**
   * An answer that left the queue without a confirmation. Refused: it is taken out of the list.
   * With `unsure` it was given up, not refused: the list keeps it as unsure.
   */
  function withoutAnswer(row, countedMap, event, unsure, nowIso) {
    const qid = String(event.payload.question_id);
    const info = (countedMap || {})[qid];
    const listed = Boolean(info && info.eventId === event.event_id);
    if (!listed && !(unsure && !info && !event.retry && !event.repeat)) return null;
    const server = row ? serverNumbers(row, countedMap || {}) : null;
    const counted = { ...countedMap };
    if (unsure) counted[qid] = { eventId: event.event_id, correct: Boolean(event.correct), unsure: true };
    else delete counted[qid];
    return { counted, row: row ? numbersOf(row, server, counted, sizeOf(row), nowIso) : null };
  }

  const FocusDeskSessionCount = {
    countedKey,
    reviewedKey,
    isListed,
    queuedOffRow,
    computeCountedSessionProgress,
    applyCountedMaxForReopen,
    mergeServerRow,
    withoutAnswer,
  };
  if (typeof module !== "undefined" && module.exports) module.exports = FocusDeskSessionCount;
  root.FocusDeskSessionCount = FocusDeskSessionCount;
})(typeof globalThis !== "undefined" ? globalThis : window);
