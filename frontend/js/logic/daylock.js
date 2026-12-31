/**
 * FocusDeskDayLock - Pure sequential day-lock rules for Path UI (online & offline).
 * Matches backend/app/logic/daylock.py (CONTRACT C16).
 */
(function (root) {
  "use strict";

  function isSessionCompleted(session) {
    return Boolean(session && String(session.status || "").trim().toLowerCase() === "completed");
  }

  function indexSessionsByDay(sessions) {
    const byDay = new Map();
    if (!Array.isArray(sessions)) return byDay;
    for (const sess of sessions) {
      if (!sess || typeof sess.day_number !== "number" || !Number.isInteger(sess.day_number) || sess.day_number < 0) {
        continue;
      }
      const prev = byDay.get(sess.day_number);
      if (!prev || (!isSessionCompleted(prev) && isSessionCompleted(sess))) {
        byDay.set(sess.day_number, sess);
      }
    }
    return byDay;
  }

  function resolveTargetDay(sessions, requestedDay) {
    if (requestedDay !== null && requestedDay !== undefined) {
      return Number(requestedDay);
    }
    const byDay = indexSessionsByDay(sessions);
    let dayNum = 0;
    while (byDay.has(dayNum)) {
      dayNum++;
    }
    return dayNum;
  }

  function findBlockingDay(sessions, targetDay) {
    if (targetDay <= 0) return null;
    const byDay = indexSessionsByDay(sessions);
    for (let d = 0; d < targetDay; d++) {
      const sess = byDay.get(d);
      if (!sess || !isSessionCompleted(sess)) {
        return d;
      }
    }
    return null;
  }

  function getFirstIncompleteDay(sessions) {
    const byDay = indexSessionsByDay(sessions);
    if (byDay.size === 0) return 0;
    let maxDay = 0;
    for (const d of byDay.keys()) {
      if (d > maxDay) maxDay = d;
    }
    for (let d = 0; d <= maxDay; d++) {
      const sess = byDay.get(d);
      if (!sess || !isSessionCompleted(sess)) {
        return d;
      }
    }
    return maxDay + 1;
  }

  function checkDayAccess(sessions, requestedDay) {
    if (requestedDay !== null && requestedDay !== undefined) {
      const n = Number(requestedDay);
      if (!Number.isInteger(n) || n < 0) {
        return {
          allowed: false,
          targetDay: -1,
          blockingDay: 0,
          reason: "Số ngày học không hợp lệ.",
        };
      }
    }
    const targetDay = resolveTargetDay(sessions, requestedDay);
    const blockingDay = findBlockingDay(sessions, targetDay);
    if (blockingDay !== null) {
      return {
        allowed: false,
        targetDay,
        blockingDay,
        reason: `Hoàn thành Day ${blockingDay} trước để mở khóa Day ${targetDay}.`,
      };
    }
    return {
      allowed: true,
      targetDay,
      blockingDay: null,
      reason: "",
    };
  }

  function isQuestionAnswered(q) {
    if (!q) return false;
    if (q.last_result !== null && q.last_result !== undefined && String(q.last_result).trim() !== "") {
      return true;
    }
    if (Number(q.wrong_count || 0) > 0) return true;
    if (Number(q.repetitions || 0) > 0) return true;
    return Boolean(q.has_study_log);
  }

  function selectOfflineReopenQuestions(allQuestions, session, todayStr, answeredInSessionIds, pendingIds = []) {
    const pending = new Set(Array.from(pendingIds || [], Number));
    const skipSet = new Set();
    if (answeredInSessionIds) {
      for (const id of answeredInSessionIds) {
        skipSet.add(Number(id));
      }
    }

    const seen = new Set();
    const uniqueQs = [];
    for (const raw of allQuestions || []) {
      if (!raw || raw.id === null || raw.id === undefined || typeof raw.id === "boolean") continue;
      const qId = Number(raw.id);
      if (seen.has(qId) || Number(raw.is_reported || 0) !== 0) continue;
      seen.add(qId);
      uniqueQs.push(raw);
    }

    const sessId = Number(session && session.id);
    if (isSessionCompleted(session)) {
      const completedQs = uniqueQs
        .filter((q) => Number(q.session_id) === sessId)
        .sort((a, b) => Number(a.id) - Number(b.id));
      return {
        questions: completedQs,
        adjustedTotal: Number(session.total_questions || 0),
        shouldComplete: false,
        changed: false,
      };
    }

    const completed = Math.max(0, Number((session && session.completed_questions) || 0));
    const total = Math.max(0, Number((session && session.total_questions) || 0));
    const remainingNeeded = Math.max(0, total - completed);
    if (remainingNeeded === 0) {
      return {
        questions: [],
        adjustedTotal: completed,
        shouldComplete: true,
        changed: true,
      };
    }

    const ownPicked = uniqueQs
      .filter((q) => Number(q.session_id) === sessId && !isQuestionAnswered(q) && !skipSet.has(Number(q.id)))
      .sort((a, b) => Number(a.id) - Number(b.id))
      .slice(0, remainingNeeded)
      .map((q) => ({ ...q, is_review: false }));

    const pickedIds = new Set(ownPicked.map((q) => Number(q.id)));
    const stillNeeded = remainingNeeded - ownPicked.length;

    let duePicked = [];
    if (stillNeeded > 0) {
      const normToday = String(todayStr || "").trim().slice(0, 10);
      const dueCandidates = [];
      for (const q of uniqueQs) {
        const qId = Number(q.id);
        if (pending.has(qId) || pickedIds.has(qId) || skipSet.has(qId) || !isQuestionAnswered(q)) continue;
        const revDate = typeof q.next_review_date === "string" ? q.next_review_date.trim().slice(0, 10) : "";
        if (revDate.length === 10 && normToday.length === 10 && revDate <= normToday) {
          dueCandidates.push({ q, revDate, wrong: Number(q.wrong_count || 0), id: qId });
        }
      }
      dueCandidates.sort((a, b) => {
        if (b.wrong !== a.wrong) return b.wrong - a.wrong;
        if (a.revDate !== b.revDate) return a.revDate < b.revDate ? -1 : 1;
        return a.id - b.id;
      });
      duePicked = dueCandidates.slice(0, stillNeeded).map((item) => ({ ...item.q, is_review: true }));
    }

    const combined = ownPicked.concat(duePicked);
    const available = combined.length;
    const adjustedTotal = available < remainingNeeded ? completed + available : total;
    const shouldComplete = available === 0;
    const changed = shouldComplete || adjustedTotal !== total;
    return {
      questions: combined,
      adjustedTotal,
      shouldComplete,
      changed,
    };
  }

  const FocusDeskDayLock = {
    isSessionCompleted,
    resolveTargetDay,
    findBlockingDay,
    getFirstIncompleteDay,
    checkDayAccess,
    selectOfflineReopenQuestions,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = FocusDeskDayLock;
  }
  root.FocusDeskDayLock = FocusDeskDayLock;
})(typeof globalThis !== "undefined" ? globalThis : window);
