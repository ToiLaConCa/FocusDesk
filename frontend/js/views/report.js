/**
 * FocusDesk "Báo câu hỏng": one press takes the question on screen out of the lesson and of every later one, and five
 * seconds are left to undo it. The question is put aside, not deleted: the review screen can bring it back (CONTRACT C30).
 */

const REPORT_UNDO_MS = 5000;

async function sendReport(action, questionId, snap) {
  await api(`/api/questions/${action}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ids: [questionId] }),
  }, snap);
}

// Returns whether this device knows it too. If not, the next sync tells it.
async function rememberReport(session, question, reported, snap) {
  if (!window.FocusDeckDB) return true;
  if (!FocusDeskSession.isCurrent(snap)) return false;
  try {
    await StudySession.markQuestionReportedInDB(FocusDeckDB, question.id, question, session, reported);
    return true;
  } catch (_) {
    return false;
  }
}

function reportSnapshot(session) {
  return FocusDeskSession.snapshot(() => !isStaleArena(session));
}

function enableReportButton() {
  const button = document.getElementById("arenaReportBtn");
  if (button) button.disabled = false;
}

async function reportArenaQuestion() {
  const session = state.arena;
  const entry = StudySession.currentEntry(session);
  if (!entry || entry.reported || entry._reporting) return;
  if (isStaleArena(session)) return leaveStaleArena();

  const snap = reportSnapshot(session);
  const { key, question } = entry;
  const stateAtSend = entry.state;
  const failuresAtSend = entry.failures;
  let dropped = [];
  entry._reporting = true;
  document.getElementById("arenaReportBtn").disabled = true;
  try {
    await sendReport("drop", question.id, snap);
    if (!FocusDeskSession.commitIfCurrent(snap, () => {
      dropped = StudySession.markReported(session, key);
      let redraw = false;
      if (state.arena && state.arena !== session) {
        // "Ôn lại câu sai" was pressed while the report was on its way. Nothing left to ask: back to the result.
        const onScreen = StudySession.currentEntry(state.arena);
        const went = StudySession.leaveOut(state.arena, question.id);
        if (!state.arena.entries.length && !StudySession.currentEntry(session)) state.arena = session;
        // A later question went: the one on screen stays as it is, its clock too. Only a fan offers the later ones as well.
        redraw = StudySession.currentEntry(state.arena) !== onScreen || (went && Boolean(document.getElementById("fcFanHost")));
      }
      // The report may have dropped a pending retry: redraw the total.
      if (isStudyModalOpen()) redraw ? renderArenaCard() : updateArenaProgressDisplay();
    })) return;
    const stored = await rememberReport(session, question, 1, snap);
    FocusDeskSession.commitIfCurrent(snap, () => {
      const saveRejected = entry.failures > failuresAtSend;
      const canAdvance =
        state.arena === session &&
        isStudyModalOpen() &&
        StudySession.isCurrent(session, key) &&
        entry.state === stateAtSend &&
        entry.failures === failuresAtSend &&
        (entry.state === "open" || (entry.state === "answered" && session.mode === "quiz"));
      if (canAdvance && StudySession.advance(session, key)) renderArenaCard({ focusMain: true });
      showActionToast(
        (stored ? "Đã bỏ câu hỏi này." : "Đã bỏ câu hỏi này, nhưng thiết bị này chưa thể lưu thay đổi.") +
          (saveRejected ? " Câu trả lời chưa được lưu — hãy trả lời lại." : ""),
        REPORT_UNDO_MS, "Hoàn tác", () => undoReport(session, key, dropped)
      );
    });
  } catch (err) {
    FocusDeskSession.commitIfCurrent(snap, () => showToast(
      `Chưa bỏ được câu hỏi. ${err.message || "Hãy thử lại."}` +
        (entry.failures > failuresAtSend ? " Câu trả lời chưa được lưu — hãy trả lời lại." : ""), 4500));
  } finally {
    entry._reporting = false;
    FocusDeskSession.commitIfCurrent(snap, enableReportButton);
  }
}

function showActionToast(message, duration, label, action) {
  showToast(message, duration);
  const button = document.createElement("button");
  button.type = "button";
  button.id = "toastActionBtn";
  button.className = "toast-action";
  button.textContent = label;
  button.addEventListener("click", () => { button.disabled = true; action(); }, { once: true });
  document.getElementById("toast").append(button);
}

async function undoReport(session, key, dropped) {
  if (isStaleArena(session)) return;
  const snap = reportSnapshot(session);
  const { question } = StudySession.findEntry(session, key);
  try {
    await sendReport("restore", question.id, snap);
    if (!FocusDeskSession.commitIfCurrent(snap, () => {
      const onScreen = StudySession.currentEntry(session);
      const isBack = StudySession.takeBackReport(session, key, dropped);
      if (state.arena === session && isStudyModalOpen()) {
        StudySession.currentEntry(session) !== onScreen ? renderArenaCard({ focusMain: true }) : updateArenaProgressDisplay();
      }
      showToast(isBack && state.arena === session ? "Đã giữ lại câu hỏi." : "Đã giữ lại câu hỏi cho các bài sau.");
    })) return;
    await rememberReport(session, question, 0, snap);
  } catch (err) {
    FocusDeskSession.commitIfCurrent(snap, () => showToast(
      `Chưa hoàn tác được. ${err.message || ""} Bạn có thể giữ lại câu này ở màn xem lại.`, 4500));
  }
}
