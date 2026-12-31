/**
 * FocusDeskStudySession - Pure study session & card state machine (no DOM access).
 * Implements docs/STUDY_SESSION.md rules R1-R21.
 */
(function (root) {
  "use strict";

  const Count = root.FocusDeskSessionCount;

  function nowPerf() {
    if (typeof performance !== "undefined" && typeof performance.now === "function") {
      return performance.now();
    }
    return Date.now();
  }

  function currentUser(db) {
    return db && typeof db.currentUserId === "function" ? db.currentUserId() : null;
  }

  function currentCacheOwner(db) {
    return db && typeof db.currentOwner === "function" ? db.currentOwner() : null;
  }

  // Reads who holds the cache inside a transaction; the returned check is valid once that read is done.
  function holdsCache(metaStore, db, user, cacheOwner) {
    const held = metaStore.get("cache_owner");
    return () => currentUser(db) === user && (!held.result || held.result.value === cacheOwner);
  }

  function battleMetaKey(owner, battleId) {
    return `battle:${owner}:${battleId}`;
  }

  function newEntry(key, question, retry) {
    return {
      key,
      question,
      retry,
      state: "open",
      correct: null,
      reported: false,
      revealed: false,
      flipped: false,
      shownAt: null,
      thoughtMs: null,
      saving: null,
      failures: 0,
    };
  }

  function baseCount(session) {
    return session.entries.filter((entry) => !entry.retry).length;
  }

  function createSession(options) {
    const opts = options || {};
    const questions = Array.isArray(opts.questions) ? opts.questions : [];
    const seedRow = opts.seedRow ? { ...opts.seedRow } : null;
    let sessionId = null;
    if (opts.sessionId !== undefined) {
      sessionId = opts.sessionId === null ? null : Number(opts.sessionId);
    } else if (seedRow && seedRow.id != null) {
      sessionId = Number(seedRow.id);
    }

    const entries = questions.map((q, idx) => newEntry(idx, q, false));

    const session = {
      owner: currentUser(opts.db || root.FocusDeckDB),
      cacheOwner: currentCacheOwner(opts.db || root.FocusDeckDB),
      subjectId: opts.subjectId !== undefined ? opts.subjectId : null,
      sessionId,
      seedRow,
      _sessionRow: sessionId !== null && sessionId > 0 ? seedRow : null,
      entries,
      index: 0,
      mode: opts.mode === "quiz" || opts.mode === "flashcard" ? opts.mode : null,
      fanDone: false,
      battle: opts.battle ? { ...opts.battle } : null,
      spares: Array.isArray(opts.spares) ? opts.spares.map((q) => ({ ...q })) : [],
      _battleInitialPick: Boolean(opts.battle),
    };

    Object.defineProperty(session, "session", {
      enumerable: true,
      configurable: true,
      get() {
        return session.sessionId !== null && session.sessionId > 0 ? session._sessionRow : null;
      },
    });

    Object.defineProperty(session, "questions", {
      enumerable: true,
      configurable: true,
      get() {
        return session.entries.map((entry) => entry.question);
      },
    });

    return session;
  }

  function currentEntry(session) {
    if (!session || !Array.isArray(session.entries)) return null;
    if (session.index < 0 || session.index >= session.entries.length) return null;
    return session.entries[session.index];
  }

  function findEntry(session, key) {
    if (!session || !Array.isArray(session.entries)) return null;
    return session.entries.find((entry) => entry.key === key) || null;
  }

  function isCurrent(session, key) {
    const cur = currentEntry(session);
    return Boolean(cur && cur.key === key);
  }

  function isCurrentOpen(session, key) {
    const cur = currentEntry(session);
    return Boolean(cur && cur.key === key && cur.state === "open");
  }

  function markShown(session, key, ts) {
    if (!isCurrent(session, key)) return false;
    const cur = currentEntry(session);
    cur.shownAt = ts != null ? ts : nowPerf();
    return true;
  }

  function canPickFan(session) {
    if (!session || session.mode !== "flashcard") return false;
    const cur = currentEntry(session);
    if (!cur || cur.state !== "open" || cur.revealed) return false;
    return fanSize(session) >= 2;
  }

  // Once per session: the view calls markFanDone as soon as the fan is on screen.
  function shouldShowFan(session) {
    return canPickFan(session) && !session.fanDone;
  }

  // Cards the fan may offer: the session's own open questions from here on, never re-asked ones (they come after).
  function fanSize(session) {
    return session.entries.filter((e, i) => i >= session.index && !e.retry && e.state === "open").length;
  }

  function markFanDone(session) {
    if (!session) return false;
    session.fanDone = true;
    return true;
  }

  function pickFan(session, offset) {
    if (!canPickFan(session)) return false;
    const idx = session.index;
    const off = Number(offset);
    if (!Number.isInteger(off) || off < 0 || off >= 5) return false;
    const targetIdx = idx + off;
    if (off >= fanSize(session)) return false;
    if (targetIdx > idx) {
      const [picked] = session.entries.splice(targetIdx, 1);
      session.entries.splice(idx, 0, picked);
    }
    const cur = currentEntry(session);
    if (cur) {
      cur.flipped = false;
      cur.revealed = false;
    }
    session.fanDone = true;
    return true;
  }

  // A new random order for all cards the fan may offer, also those beyond the five on screen.
  function shuffleFan(session) {
    if (!canPickFan(session)) return false;
    for (let i = session.index + fanSize(session) - 1; i > session.index; i -= 1) {
      const j = session.index + Math.floor(Math.random() * (i - session.index + 1));
      [session.entries[i], session.entries[j]] = [session.entries[j], session.entries[i]];
    }
    return true;
  }

  function answeredCount(session) {
    if (!session || !Array.isArray(session.entries)) return 0;
    return session.entries.filter((entry) => !entry.retry && entry.state === "answered").length;
  }

  function flipCard(session, key) {
    const cur = currentEntry(session);
    if (!cur || cur.key !== key || cur.state !== "open") return null;
    cur.flipped = !cur.flipped;
    if (!cur.revealed) {
      cur.revealed = true;
      cur.thoughtMs = cur.shownAt != null ? nowPerf() - cur.shownAt : null;
    }
    return { flipped: cur.flipped, revealed: cur.revealed };
  }

  /** Returns what left the lesson with it, for `takeBackReport`. */
  function markReported(session, key) {
    const entry = findEntry(session, key);
    if (!entry) return [];
    entry.reported = true;
    if (entry.question) entry.question.is_reported = 1;
    const qId = entry.question && entry.question.id;
    const before = session.entries;
    session.entries = before.filter(
      (other, i) => !(i > session.index && other.retry && other.state === "open" && other.question.id === qId)
    );
    return before.filter((other) => !session.entries.includes(other));
  }

  /**
   * The report is taken back. A question passed over unanswered is asked now, or after the one just answered.
   * After the last question the lesson is over and stays over: returns false, the question is for later lessons.
   */
  function takeBackReport(session, key, dropped) {
    const index = session.entries.findIndex((e) => e.key === key);
    const entry = session.entries[index];
    const cur = currentEntry(session);
    if (!entry) return false;
    entry.question.is_reported = 0;
    if (!cur) return false;
    entry.reported = false;
    if (entry.state === "open" && index < session.index) {
      session.entries.splice(index, 1);
      session.index -= 1;
      session.entries.splice(session.index + (cur.state === "open" ? 0 : 1), 0, entry);
    }
    session.entries.push(...dropped);
    return true;
  }

  // R21: the report was sent from an earlier lesson. Here the question goes if it was not answered yet, also the one
  // on screen; an answer stays counted. Returns whether something went.
  function leaveOut(session, questionId) {
    const before = session.entries.length;
    session.entries = session.entries.filter(
      (entry, i) => i < session.index || entry.state !== "open" || entry.question.id !== questionId
    );
    for (const entry of session.entries) {
      if (entry.question.id === questionId) entry.reported = true;
    }
    return session.entries.length < before;
  }

  function advance(session, key) {
    const cur = currentEntry(session);
    if (!cur || cur.key !== key) return false;
    const canAdvance = cur.state === "answered" || (cur.reported && cur.state !== "saving");
    if (!canAdvance) return false;
    session.index += 1;
    const next = currentEntry(session);
    if (next) {
      next.flipped = false;
    }
    return true;
  }

  function bringNext(session, key, questionId) {
    if (!session || !session.battle || !Array.isArray(session.entries)) return false;
    const cur = currentEntry(session);
    if (!cur || cur.key !== key || cur.state === "saving") return false;

    const spareIdx = Array.isArray(session.spares)
      ? session.spares.findIndex((q) => q && q.id === questionId)
      : -1;
    if (spareIdx >= 0) {
      if (cur.state !== "open") return false;
      const [spareQ] = session.spares.splice(spareIdx, 1);
      const nextKey = session.entries.reduce((max, e) => Math.max(max, e.key), -1) + 1;
      session.entries.splice(session.index, 1, newEntry(nextKey, spareQ, false));
      session._battleInitialPick = false;
      return true;
    }

    const targetIdx = session.entries.findIndex(
      (e) => e.state === "open" && e.question && e.question.id === questionId
    );
    if (targetIdx < 0) return false;

    if (cur.state === "answered") {
      session._battleInitialPick = false;
      if (targetIdx === session.index + 1) return true;
      const [picked] = session.entries.splice(targetIdx, 1);
      const insertAt = targetIdx < session.index ? session.index : session.index + 1;
      session.entries.splice(insertAt, 0, picked);
      return true;
    }

    if (cur.state === "open" && session._battleInitialPick) {
      session._battleInitialPick = false;
      if (targetIdx === session.index) return true;
      const [picked] = session.entries.splice(targetIdx, 1);
      const insertAt = targetIdx < session.index ? session.index - 1 : session.index;
      session.entries.splice(insertAt, 0, picked);
      return true;
    }

    return false;
  }

  // R18: the way is chosen once, on the first screen of the lesson.
  function chooseMode(session, mode) {
    if (!session || session.mode !== null || (mode !== "quiz" && mode !== "flashcard")) return false;
    session.mode = mode;
    return true;
  }

  // R21: these questions once more in the same lesson, begun at once in the given way.
  function again(session, questions, mode) {
    const next = createSession({ subjectId: session.subjectId, sessionId: session.sessionId, seedRow: session.seedRow, questions, mode });
    return Object.assign(next, { owner: session.owner, cacheOwner: session.cacheOwner, studyDay: session.studyDay });
  }

  async function _persistAnswerTx(db, dayLock, session, entry, payload, isCorrect, eventId, clientTs) {
    const owner = session.owner;
    const isRetry = entry.retry;
    const idb = await db.open();
    return new Promise((resolve, reject) => {
      let settled = false;
      let syncErr = null;
      let nextWrongCount = Number(entry.question.wrong_count || 0) + (isCorrect ? 0 : 1);
      let nextLastResult = isCorrect ? 1 : 0;
      let updatedSession = null;

      const fail = (err) => {
        if (settled) return;
        settled = true;
        reject(err || new Error("IndexedDB transaction failed"));
      };

      const tx = idb.transaction(["sync_queue", "meta", "questions", "sessions"], "readwrite");
      tx.oncomplete = () => {
        if (settled) return;
        settled = true;
        resolve({ nextWrongCount, nextLastResult, updatedSession });
      };
      tx.onabort = () => fail(syncErr || tx.error);
      tx.onerror = () => fail(syncErr || tx.error);

      const abortWith = (err) => {
        syncErr = err;
        try { tx.abort(); } catch (_) {}
      };

      const qStore = tx.objectStore("questions");
      const sStore = tx.objectStore("sessions");
      const mStore = tx.objectStore("meta");
      const ownerHere = holdsCache(mStore, db, owner, session.cacheOwner);
      const qId = entry.question.id;

      const qReq = qStore.get(qId);
      const syncFailedReq = mStore.get("sync_failed");
      const battleMetaReq =
        session.battle && payload.battle && owner
          ? mStore.get(battleMetaKey(owner, payload.battle.id))
          : null;
      let step1Remaining = battleMetaReq ? 3 : 2;

      const onStep1 = () => {
        step1Remaining -= 1;
        if (step1Remaining > 0) return;
        try {
          const cachedQ = qReq.result || entry.question;
          nextWrongCount = Number(cachedQ.wrong_count || 0) + (isCorrect ? 0 : 1);
          nextLastResult = isCorrect ? 1 : 0;
          if (ownerHere()) {
            qStore.put({ ...cachedQ, wrong_count: nextWrongCount, last_result: nextLastResult });
            if (battleMetaReq) {
              const bKey = battleMetaKey(owner, payload.battle.id);
              const prevList = Array.isArray(battleMetaReq.result?.value) ? battleMetaReq.result.value : [];
              const turnNum = Number(payload.battle.turn);
              const nextList = prevList
                .filter((item) => item && Number(item.turn) !== turnNum)
                .concat([{
                  turn: turnNum,
                  question_id: qId,
                  correct: Boolean(isCorrect),
                  cards: Array.isArray(payload.battle.cards) ? [...payload.battle.cards] : [],
                  swapped: payload.battle.swapped ?? null,
                }])
                .sort((a, b) => Number(a.turn) - Number(b.turn));
              mStore.put({ key: bKey, value: nextList });
            }
          }

          let targetSessionId = null;
          if (payload.session_id !== null && payload.session_id !== undefined) {
            targetSessionId = Number(payload.session_id);
          } else if (cachedQ.session_id !== null && cachedQ.session_id !== undefined) {
            targetSessionId = Number(cachedQ.session_id);
          }

          const hasTarget = targetSessionId !== null && Number.isFinite(targetSessionId) && targetSessionId > 0;
          let isRepeat = false;
          let dayLocked = false;
          const queueEvent = () => {
            db.queueSyncEventInTx(tx, "answer", payload, clientTs, eventId, abortWith, {
              user_id: owner,
              // The server rejects an answer on a locked day, so no later rebuild may count it.
              count_session_id: hasTarget && !dayLocked ? targetSessionId : null,
              retry: isRetry,
              repeat: isRepeat,
              correct: isCorrect,
            });
          };

          // R12: a retry never touches a counted list or a session row.
          // R13: read even when the owner is gone (the event needs `repeat` and the lock); only writes check the owner.
          if (hasTarget && !isRetry) {
            const sessReq = sStore.get(targetSessionId);
            const countedReq = mStore.get(Count.countedKey(owner, targetSessionId));
            const subjId = Number(cachedQ.subject_id ?? session.subjectId ?? 0);
            const allSubjSessReq = subjId ? sStore.index("subject_id").getAll(subjId) : null;
            const queuedReq = tx.objectStore("sync_queue").getAll();
            const reviewedReq = mStore.get(Count.reviewedKey(owner));
            let step2Remaining = allSubjSessReq ? 5 : 4;

            const onStep2 = () => {
              step2Remaining -= 1;
              if (step2Remaining > 0) return;
              try {
                // Already counted here: a later logout must not rebuild this event into a second count.
                isRepeat = Count.isListed(
                  countedReq.result ? countedReq.result.value : null,
                  syncFailedReq.result ? syncFailedReq.result.value : null,
                  qId
                );
                let row = sessReq.result || null;
                if (!row && session.seedRow && Number(session.seedRow.id) === targetSessionId) {
                  row = { ...session.seedRow };
                }
                if (
                  row &&
                  row.subject_id != null &&
                  cachedQ.subject_id != null &&
                  Number(row.subject_id) !== Number(cachedQ.subject_id)
                ) {
                  row = null;
                }

                // R17: a question counted before, or one of a day finished without this device's list.
                if (isRepeat || row?.status === "completed") {
                  const before = reviewedReq.result?.value;
                  const count = before?.today === payload.local_date ? before.count + 1 : 1;
                  mStore.put({ key: Count.reviewedKey(owner), value: { today: payload.local_date, count } });
                }

                if (row) {
                  const subjSessions = Array.isArray(allSubjSessReq && allSubjSessReq.result)
                    ? [...allSubjSessReq.result]
                    : [];
                  if (!subjSessions.some((s) => Number(s.id) === Number(row.id))) {
                    subjSessions.push(row);
                  }
                  const lockCheck =
                    dayLock && typeof row.day_number === "number"
                      ? dayLock.checkDayAccess(subjSessions, row.day_number)
                      : { allowed: true };

                  // A missing row of an earlier day also refuses access; only an unfinished one confirms the lock.
                  dayLocked =
                    !lockCheck.allowed &&
                    subjSessions.some((s) => s.day_number < row.day_number && !dayLock.isSessionCompleted(s));
                  if (lockCheck.allowed && ownerHere()) {
                    const counted = countedReq.result ? countedReq.result.value : null;
                    const syncFailed = syncFailedReq.result ? syncFailedReq.result.value : null;
                    const countResult = Count.computeCountedSessionProgress(
                      row,
                      counted,
                      syncFailed,
                      qId,
                      eventId,
                      isCorrect,
                      baseCount(session),
                      clientTs,
                      Count.queuedOffRow(queuedReq.result, owner, targetSessionId, counted, syncFailed),
                      payload.local_date
                    );
                    if (countResult.shouldUpdate) {
                      mStore.put({ key: Count.countedKey(owner, targetSessionId), value: countResult.counted });
                      updatedSession = { ...countResult.updatedRow, studied_on: payload.local_date };
                      sStore.put(updatedSession);
                    }
                  }
                }

                queueEvent();
              } catch (err) {
                abortWith(err);
              }
            };

            sessReq.onsuccess = onStep2;
            countedReq.onsuccess = onStep2;
            queuedReq.onsuccess = onStep2;
            reviewedReq.onsuccess = onStep2;
            if (allSubjSessReq) allSubjSessReq.onsuccess = onStep2;
          } else {
            queueEvent();
          }
        } catch (err) {
          abortWith(err);
        }
      };

      qReq.onsuccess = onStep1;
      syncFailedReq.onsuccess = onStep1;
      if (battleMetaReq) battleMetaReq.onsuccess = onStep1;
    });
  }

  function submit(session, key, answer, opts) {
    const cur = currentEntry(session);
    if (!cur || cur.key !== key || cur.state !== "open") return null;

    const ans = answer || {};
    const mode = ans.mode === "flashcard" ? "flashcard" : "quiz";
    if (mode === "flashcard" && !cur.revealed) return null;

    const db = (opts && opts.db) || root.FocusDeckDB;
    const dayLock = (opts && opts.dayLock) || root.FocusDeskDayLock;
    if (!db) return null;
    // R13: an arena opened by another account is stale.
    if (currentUser(db) !== session.owner) return null;

    const now = new Date();
    const clientTs = now.toISOString();
    const elapsed = cur.shownAt != null ? Math.round(nowPerf() - cur.shownAt) : 0;
    const responseMs = Math.max(0, Math.min(3600000, Number.isFinite(elapsed) ? elapsed : 0));
    const localDate = formatLocalDate(now);
    const localHour = now.getHours();

    const q = cur.question;
    let isCorrect = false;
    let payload;

    if (mode === "flashcard") {
      const quality = Number(ans.quality);
      isCorrect = quality >= 3;
      payload = {
        question_id: q.id,
        mode: "flashcard",
        quality,
        response_ms: responseMs,
        session_id: session.sessionId,
        local_date: localDate,
        local_hour: localHour,
      };
    } else {
      const dontKnow = Boolean(ans.dont_know);
      const selectedIndex = dontKnow ? null : ans.selected_index;
      const isTyped = !dontKnow && typeof ans.answer_text === "string";
      isCorrect = isTyped ? Boolean(ans.correct) : !dontKnow && selectedIndex === q.correct_index;
      payload = {
        question_id: q.id,
        mode: "quiz",
        selected_index: selectedIndex,
        response_ms: responseMs,
        session_id: session.sessionId,
        local_date: localDate,
        local_hour: localHour,
      };
      if (dontKnow) {
        payload.dont_know = true;
      } else if (isTyped) {
        payload.selected_index = null;
        payload.answer_text = ans.answer_text.slice(0, 300);
        payload.used_hint = Boolean(ans.used_hint);
      } else if (
        (ans.confidence === "sure" || ans.confidence === "guess") &&
        (!opts || opts.askConfidence !== false)
      ) {
        payload.confidence = ans.confidence;
      }
    }

    const eventId = db.uuid();
    if (session.battle && ans.battle) {
      payload.battle = {
        id: Number(session.battle.id),
        turn: Number(ans.battle.turn),
        cards: Array.isArray(ans.battle.cards) ? [...ans.battle.cards] : [],
        ...(ans.battle.swapped ? { swapped: Number(ans.battle.swapped) } : {}),
      };
    }
    // C20: a second device asks the server first (views/quiz.js). Without that nothing is stored.
    if (root.FocusDeskDeviceRole && !root.FocusDeskDeviceRole.mayWorkOffline() && !(opts && opts.healthChecked)) return null;

    session._battleInitialPick = false;
    cur.state = "saving";

    const savePromise = _persistAnswerTx(db, dayLock, session, cur, payload, isCorrect, eventId, clientTs)
      .then((txRes) => {
        cur.saving = null;
        cur.state = "answered";
        cur.correct = isCorrect;
        cur.question.wrong_count = txRes.nextWrongCount;
        cur.question.last_result = txRes.nextLastResult;
        if (txRes.updatedSession && session.sessionId !== null && session.sessionId > 0) {
          session._sessionRow = txRes.updatedSession;
        }
        let retryAdded = false;
        const shouldRetry = session.mode === "flashcard" && payload.quality === 1;
        if (shouldRetry && !cur.retry && !cur.reported && !cur.question.is_reported) {
          const nextKey = Math.max(...session.entries.map((e) => e.key)) + 1;
          session.entries.push(newEntry(nextKey, cur.question, true));
          retryAdded = true;
        }
        return {
          ok: true,
          session,
          key,
          entry: cur,
          eventId,
          isCorrect,
          retryAdded,
          payload,
          updatedSession: txRes.updatedSession,
        };
      })
      .catch((error) => {
        cur.saving = null;
        cur.state = "open";
        cur.failures += 1;
        return {
          ok: false,
          session,
          key,
          entry: cur,
          error,
        };
      });

    cur.saving = savePromise;
    return savePromise;
  }

  async function waitPendingSaves(session) {
    if (!session || !Array.isArray(session.entries)) return;
    while (true) {
      const pending = session.entries.map((entry) => entry.saving).filter(Boolean);
      if (pending.length === 0) break;
      await Promise.allSettled(pending);
    }
  }

  async function markQuestionReportedInDB(db, questionId, fallbackQuestion, session, reported = 1) {
    if (!db) return;
    const idb = await db.open();
    return new Promise((resolve, reject) => {
      let settled = false;
      const fail = (err) => {
        if (settled) return;
        settled = true;
        reject(err || new Error("IndexedDB transaction failed"));
      };
      const tx = idb.transaction(["questions", "meta"], "readwrite");
      tx.oncomplete = () => {
        if (settled) return;
        settled = true;
        resolve();
      };
      tx.onabort = () => fail(tx.error);
      tx.onerror = () => fail(tx.error);
      const ownerHere = holdsCache(tx.objectStore("meta"), db, session.owner, session.cacheOwner);
      const store = tx.objectStore("questions");
      const req = store.get(questionId);
      req.onsuccess = () => {
        const base = req.result || (fallbackQuestion ? { ...fallbackQuestion } : null);
        if (base && ownerHere()) {
          store.put({ ...base, is_reported: reported });
        }
      };
    });
  }

  async function repairSessionForReopen(db, sessionRow) {
    if (!db || !sessionRow || sessionRow.id == null) {
      return { session: sessionRow, knownQuestionIds: [], changed: false };
    }
    const owner = currentUser(db);
    const cacheOwner = currentCacheOwner(db);
    const sessionId = Number(sessionRow.id);
    const idb = await db.open();
    return new Promise((resolve, reject) => {
      let settled = false;
      let result = null;
      const fail = (err) => {
        if (settled) return;
        settled = true;
        reject(err || new Error("IndexedDB transaction failed"));
      };
      const tx = idb.transaction(["meta", "sync_queue", "sessions"], "readwrite");
      const meta = tx.objectStore("meta");
      const ownerHere = holdsCache(meta, db, owner, cacheOwner);
      const countedReq = meta.get(Count.countedKey(owner, sessionId));
      const failedReq = meta.get("sync_failed");
      const queuedReq = tx.objectStore("sync_queue").getAll();
      queuedReq.onsuccess = () => {
        const counted = countedReq.result ? countedReq.result.value : null;
        const failed = failedReq.result ? failedReq.result.value : null;
        const offRow = Count.queuedOffRow(queuedReq.result, owner, sessionId, counted, failed);
        result = Count.applyCountedMaxForReopen(sessionRow, counted, failed, new Date().toISOString(), offRow);
        // R14: save list and row together, so nothing is carried twice.
        if (
          Object.keys(offRow).length > 0 &&
          sessionRow.status !== "completed" &&
          ownerHere()
        ) {
          meta.put({ key: Count.countedKey(owner, sessionId), value: result.counted });
          tx.objectStore("sessions").put(result.session);
        }
      };
      tx.oncomplete = () => {
        if (settled) return;
        settled = true;
        resolve(result);
      };
      tx.onabort = () => fail(tx.error);
      tx.onerror = () => fail(tx.error);
    });
  }

  // `waiting`: the events not yet on the server when it sent `battle`; an answer that is in neither was refused.
  // Without it (offline) `battle` may be older than the answers kept here; those to questions it no longer has do not count.
  async function readBattleAnswers(db, battle, waiting = null) {
    const serverAnswers = Array.isArray(battle && battle.answers) ? battle.answers : [];
    const owner = currentUser(db);
    let localAnswers = [];
    if (db && owner && battle && battle.id != null) {
      try {
        const stored = await db.getMeta(battleMetaKey(owner, battle.id), []);
        if (Array.isArray(stored)) localAnswers = stored;
      } catch (_) {}
    }
    const byTurn = new Map();
    const waitingTurns = waiting && new Set(waiting.map((ev) => ev.payload && ev.payload.battle)
      .filter((sent) => sent && sent.id === battle.id).map((sent) => Number(sent.turn)));
    const asked = new Set([...(battle.questions || []), ...(battle.spares || [])].map((q) => Number(q.id)));
    for (const item of localAnswers) {
      if (!item || !Number.isFinite(Number(item.turn))) continue;
      if (waitingTurns ? waitingTurns.has(Number(item.turn)) : asked.has(Number(item.question_id))) {
        byTurn.set(Number(item.turn), {
          turn: Number(item.turn),
          question_id: item.question_id,
          correct: Boolean(item.correct),
          cards: Array.isArray(item.cards) ? [...item.cards] : [],
          swapped: item.swapped ?? null,
        });
      }
    }
    for (const item of serverAnswers) {
      if (item && Number.isFinite(Number(item.turn))) {
        byTurn.set(Number(item.turn), {
          turn: Number(item.turn),
          question_id: item.question_id,
          correct: Boolean(item.correct),
          cards: Array.isArray(item.cards) ? [...item.cards] : [],
          swapped: item.swapped ?? null,
        });
      }
    }
    return Array.from(byTurn.values()).sort((a, b) => a.turn - b.turn);
  }

  const StudySession = {
    create: createSession,
    currentEntry,
    findEntry,
    isCurrent,
    isCurrentOpen,
    markShown,
    shouldShowFan,
    fanSize,
    markFanDone,
    pickFan,
    shuffleFan,
    answeredCount,
    flipCard,
    submit,
    advance,
    bringNext,
    chooseMode,
    again,
    markReported,
    takeBackReport,
    leaveOut,
    waitPendingSaves,
    markQuestionReportedInDB,
    repairSessionForReopen,
    readBattleAnswers,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = StudySession;
  }
  root.StudySession = StudySession;
})(typeof globalThis !== "undefined" ? globalThis : window);
