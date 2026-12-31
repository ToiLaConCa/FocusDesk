"""Retry, owner and logout rules of the study session (docs/STUDY_SESSION.md R12-R15). Checks stored rows."""

import json

import pytest
from playwright.sync_api import expect, sync_playwright
from test_study_session import (
    SAMPLE_DOC_A,
    IsolatedServer,
    _abort_sync,
    _answer_quiz_and_advance,
    _api_json,
    _click_quiz_answer,
    _find_question_row,
    _find_session_row,
    _hold_questions_tx,
    _install_sync_queue_quota_error,
    _launch_day,
    _open_authenticated_page,
    _read_idb,
    _read_sync_queue,
    _release_questions_tx,
    _remove_sync_queue_quota_error,
    _seed_user_and_subjects,
    _wait_async,
    _wait_for_failure_toast,
)

QUEUE_EMPTY = "async () => (await FocusDeckDB.getAll('sync_queue')).length === 0"


def _setup(srv, count):
    token, seeded = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, count)])
    subj = seeded[0]
    qs = subj["questions"]
    right = [q["correct_index"] for q in qs]
    wrong = [(q["correct_index"] + 1) % len(q["options"]) for q in qs]
    return token, subj["id"], int(subj["session"]["id"]), qs, right, wrong


def _server_session(srv, token, subj_id, sess_id):
    path = _api_json(f"{srv.url}/api/subjects/{subj_id}/path", token=token)
    return next(s for s in path["sessions"] if int(s["id"]) == sess_id)


def _counts(row):
    return (row["total_questions"], row["completed_questions"], row["correct_count"])


def _sync(page):
    page.unroute("**/api/sync/**")
    page.evaluate("async () => { await FocusDeckSync.sync(true); }")
    _wait_async(page, QUEUE_EMPTY, timeout=10000)


def test_t1_wrong_then_right_on_retry_counts_once_as_wrong():
    with IsolatedServer() as srv, sync_playwright() as p:
        token, subj_id, sess_id, qs, _right, _wrong = _setup(srv, 2)
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        try:
            _abort_sync(page)
            _launch_day(page, subj_id, 0, mode="flashcard")
            page.locator(".fc-fan-card").first.press("Enter")
            expect(page.locator("#flashcardEl")).to_be_visible(timeout=5000)
            page.locator("#flashcardEl").click()
            page.locator("#flashcardEl").press("ArrowLeft")
            page.wait_for_function("() => state.arena.index === 1", timeout=5000)
            page.locator("#flashcardEl").click()
            page.locator("#flashcardEl").press("ArrowRight")
            page.wait_for_function("() => state.arena.index === 2", timeout=5000)
            expect(page.locator("#arenaCounter")).to_have_text("1/2 đã nhớ · 1 cần đọc lại")
            before = _find_session_row(page, sess_id)
            assert _counts(before) == (2, 2, 1)
            page.locator("#flashcardEl").click()
            page.locator("#flashcardEl").press("ArrowRight")
            expect(page.locator("#arenaBody")).to_contain_text("Đọc xong 2 thẻ", timeout=5000)

            queue = _read_sync_queue(page)
            q0 = [e for e in queue if e["payload"]["question_id"] == qs[0]["id"]]
            assert [e["payload"]["quality"] for e in q0] == [1, 5]
            assert [e["retry"] for e in q0] == [False, True]
            assert _find_session_row(page, sess_id) == before
            counted = page.evaluate("(id) => FocusDeckDB.getMeta('counted:user-0:' + id)", sess_id)
            assert counted[str(qs[0]["id"])]["correct"] is False

            _sync(page)
            assert _counts(_server_session(srv, token, subj_id, sess_id)) == (2, 2, 1)
        finally:
            context.close()
            browser.close()


def test_t1b_retry_leaves_a_row_without_total_unchanged():
    with IsolatedServer() as srv, sync_playwright() as p:
        token, _ = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 2)])
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        try:
            _abort_sync(page)
            out = page.evaluate(
                """async () => {
                    const q = { id: 7001, subject_id: 88, options: ["a", "b"], correct_index: 1 };
                    const s = StudySession.create({ subjectId: 88, sessionId: 9001, seedRow: { id: 9001, subject_id: 88 }, questions: [q], mode: "flashcard" });
                    StudySession.flipCard(s, 0);
                    await StudySession.submit(s, 0, { mode: "flashcard", quality: 1 });
                    const first = await FocusDeckDB.get("sessions", 9001);
                    StudySession.advance(s, 0);
                    StudySession.flipCard(s, 1);
                    await StudySession.submit(s, 1, { mode: "flashcard", quality: 5 });
                    return { first, second: await FocusDeckDB.get("sessions", 9001), entries: s.entries.length };
                }"""
            )
            assert out["first"]["completed_questions"] == 1
            assert out["first"]["correct_count"] == 0
            assert out["second"] == out["first"]
            assert out["entries"] == 2
        finally:
            context.close()
            browser.close()


def test_t2_failed_save_adds_no_retry_and_success_adds_one():
    with IsolatedServer() as srv, sync_playwright() as p:
        token, subj_id, sess_id, _qs, _right, _wrong = _setup(srv, 2)
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        entries = "() => state.arena.entries.map((e) => e.retry)"
        try:
            _abort_sync(page)
            _launch_day(page, subj_id, 0, mode="flashcard")
            page.locator(".fc-fan-card").first.press("Enter")
            expect(page.locator("#flashcardEl")).to_be_visible(timeout=5000)
            page.locator("#flashcardEl").click()
            _install_sync_queue_quota_error(page)
            page.locator("#flashcardEl").press("ArrowLeft")
            expect(page.locator("#toast")).to_contain_text("không thể lưu câu trả lời", timeout=5000)
            assert page.evaluate(entries) == [False, False]
            assert _read_sync_queue(page) == []
            assert _find_session_row(page, sess_id)["completed_questions"] == 0

            _remove_sync_queue_quota_error(page)
            # The card that flew off is drawn again before it can be answered again.
            page.wait_for_function("() => !document.getElementById('flashcardSwipeWrap').getAttribute('style')", timeout=5000)
            page.locator("#flashcardEl").press("ArrowLeft")
            page.wait_for_function("() => state.arena.index === 1", timeout=5000)
            assert page.evaluate(entries) == [False, False, True]
            assert len(_read_sync_queue(page)) == 1
            assert _find_session_row(page, sess_id)["completed_questions"] == 1
        finally:
            context.close()
            browser.close()


SWITCH_TO_B = """() => {
    localStorage.setItem('auth_token', 'token-of-b');
    localStorage.setItem('auth_user', JSON.stringify({ id: 'user-b', username: 'user-b' }));
}"""


def _cache(page):
    return {
        "questions": _read_idb(page, "questions"),
        "sessions": _read_idb(page, "sessions"),
        "counted": page.evaluate(
            "async () => (await FocusDeckDB.getAll('meta')).filter((r) => r.key.startsWith('counted:'))"
        ),
    }


def test_t3_slow_save_then_logout_and_other_user_signs_in():
    with IsolatedServer() as srv, sync_playwright() as p:
        token, subj_id, _sess_id, qs, _right, wrong = _setup(srv, 2)
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        pushed = []

        def capture(route):
            pushed.append(route.request.post_data or "")
            route.abort()

        try:
            _abort_sync(page)
            _launch_day(page, subj_id, 0)
            _hold_questions_tx(page)
            _click_quiz_answer(page, wrong[0])
            page.evaluate("() => { window.askConfirm = async () => true; window.__logout = handleLogout(); }")
            page.wait_for_function("() => !localStorage.getItem('auth_token')")
            page.evaluate(SWITCH_TO_B)
            _release_questions_tx(page)
            page.evaluate("() => window.__logout")

            queue = _read_idb(page, "sync_queue")
            assert len(queue) == 1
            assert queue[0]["user_id"] == "user-0"
            assert queue[0]["payload"]["question_id"] == qs[0]["id"]
            assert _cache(page) == {"questions": [], "sessions": [], "counted": []}

            page.evaluate(SWITCH_TO_B)
            page.route("**/api/sync/push", capture)
            page.evaluate("async () => { await FocusDeckSync.sync(true).catch(() => {}); }")
            assert all(queue[0]["event_id"] not in body for body in pushed)
            assert len(_read_idb(page, "sync_queue")) == 1
        finally:
            context.close()
            browser.close()


def test_t3b_account_switched_in_another_tab_writes_only_the_event():
    """No cache clear happens here, so only the owner check keeps the rows of the new user untouched."""
    with IsolatedServer() as srv, sync_playwright() as p:
        token, subj_id, sess_id, qs, _right, wrong = _setup(srv, 2)
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        try:
            _abort_sync(page)
            _launch_day(page, subj_id, 0)
            _wait_async(page, "async (id) => Boolean(await FocusDeckDB.get('questions', id))", arg=qs[0]["id"])
            _wait_async(page, "async (id) => Boolean(await FocusDeckDB.get('sessions', id))", arg=sess_id)
            before = _cache(page)
            _hold_questions_tx(page)
            _click_quiz_answer(page, wrong[0])
            page.evaluate(SWITCH_TO_B)
            _release_questions_tx(page)
            _wait_async(page, "async () => (await FocusDeckDB.getAll('sync_queue')).length === 1")
            assert _read_idb(page, "sync_queue")[0]["user_id"] == "user-0"
            assert _cache(page) == before

            # The stale arena closes by itself; the new user sees no feedback of the old one's answer.
            expect(page.locator("#studyModal")).to_be_hidden(timeout=5000)
            assert len(_read_idb(page, "sync_queue")) == 1
            assert _cache(page) == before
        finally:
            context.close()
            browser.close()


def test_t4_offline_answer_logout_login_counted_once():
    with IsolatedServer() as srv, sync_playwright() as p:
        token, subj_id, sess_id, qs, right, _wrong = _setup(srv, 3)
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        try:
            _abort_sync(page)
            _launch_day(page, subj_id, 0)
            _answer_quiz_and_advance(page, right[0])
            assert _counts(_find_session_row(page, sess_id)) == (3, 1, 1)
            event_id = _read_sync_queue(page)[0]["event_id"]

            page.evaluate("async () => { window.askConfirm = async () => true; await handleLogout(); }")
            assert [e["event_id"] for e in _read_idb(page, "sync_queue")] == [event_id]
            assert _read_idb(page, "sessions") == []
            page.locator("#authUsernameInput").fill("user-0")
            page.locator("#authPasswordInput").fill("SuperSecret12345!")
            page.locator("#authLoginBtn").click()
            expect(page.locator("#authModal")).to_be_hidden(timeout=10000)
            page.wait_for_load_state("networkidle")
            page.evaluate("() => { closeModal('moodModal'); }")

            # The server has not seen the answer: its row says 0/3 and offers the same card again.
            _launch_day(page, subj_id, 0)
            expect(page.locator("#arenaBody .quiz-question")).to_have_text(qs[0]["question"])
            _answer_quiz_and_advance(page, right[0])
            assert _counts(_find_session_row(page, sess_id)) == (3, 1, 1)
            _answer_quiz_and_advance(page, right[1])
            assert _counts(_find_session_row(page, sess_id)) == (3, 2, 2)

            _sync(page)
            assert _counts(_server_session(srv, page.evaluate("localStorage.getItem('auth_token')"), subj_id, sess_id)) == (3, 2, 2)
        finally:
            context.close()
            browser.close()


def _leave_through_dock_during_save(should_fail):
    with IsolatedServer() as srv, sync_playwright() as p:
        token, subj_id, sess_id, qs, right, _wrong = _setup(srv, 2)
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        try:
            _abort_sync(page)
            _launch_day(page, subj_id, 0)
            _hold_questions_tx(page)
            if should_fail:
                _install_sync_queue_quota_error(page)
            _click_quiz_answer(page, right[0])
            page.locator(".bottom-nav .nav-item[data-tab='notes']").click()
            expect(page.locator("#studyModal")).to_be_hidden()
            _release_questions_tx(page)
            if should_fail:
                _wait_for_failure_toast(page)
                assert _read_idb(page, "sync_queue") == []
                assert _find_session_row(page, sess_id)["completed_questions"] == 0
                assert not _find_question_row(page, qs[0]["id"]).get("last_result")
            else:
                _wait_async(page, "async () => (await FocusDeckDB.getAll('sync_queue')).length === 1")
                queue = _read_idb(page, "sync_queue")
                assert json.dumps(queue[0]["payload"]["question_id"]) == json.dumps(qs[0]["id"])
                assert _find_session_row(page, sess_id)["completed_questions"] == 1
                assert _find_question_row(page, qs[0]["id"]).get("last_result") == 1
            expect(page.locator("#page-notes")).to_be_visible()
        finally:
            context.close()
            browser.close()


def test_t5_leave_through_dock_slow_save_succeeds():
    _leave_through_dock_during_save(False)


def test_t5_leave_through_dock_slow_save_fails():
    _leave_through_dock_during_save(True)


def test_note_from_a_stale_arena_is_not_saved_for_the_new_user():
    with IsolatedServer() as srv, sync_playwright() as p:
        token, subj_id, _sess_id, _qs, right, _wrong = _setup(srv, 2)
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        try:
            _abort_sync(page)
            page.route("**/api/notes", lambda route: route.abort())
            _launch_day(page, subj_id, 0)
            _click_quiz_answer(page, right[0])
            expect(page.locator("#arenaSaveNoteBtn")).to_be_visible(timeout=5000)
            queue = [(e["event_id"], e["type"], e["user_id"]) for e in _read_idb(page, "sync_queue")]
            assert len(queue) == 1
            page.evaluate(SWITCH_TO_B)
            page.locator("#arenaSaveNoteBtn").click()
            expect(page.locator("#studyModal")).to_be_hidden(timeout=5000)
            assert _read_idb(page, "notes") == []
            # Only the answer given before (a failed send in the background may raise its retry count).
            assert [(e["event_id"], e["type"], e["user_id"]) for e in _read_idb(page, "sync_queue")] == queue
        finally:
            context.close()
            browser.close()


def test_flashcard_replay_then_logout_does_not_complete_the_day():
    with IsolatedServer() as srv, sync_playwright() as p:
        token, subj_id, sess_id, qs, right, _wrong = _setup(srv, 2)
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        try:
            _launch_day(page, subj_id, 0)
            _answer_quiz_and_advance(page, right[0])
            _wait_async(page, QUEUE_EMPTY, timeout=10000)

            _abort_sync(page)
            # Replay the synced question as a free flashcard would (session_id null).
            page.evaluate(
                """async (id) => {
                    const q = await FocusDeckDB.get('questions', id);
                    const s = StudySession.create({ subjectId: q.subject_id, sessionId: null, seedRow: null, questions: [q], mode: "flashcard" });
                    StudySession.flipCard(s, 0);
                    await StudySession.submit(s, 0, { mode: "flashcard", quality: 4 });
                }""",
                qs[0]["id"],
            )
            assert [e["repeat"] for e in _read_sync_queue(page)] == [True]

            # Logout drops the counted list; the server row (1/2) comes back.
            row = _find_session_row(page, sess_id)
            repaired = page.evaluate(
                """async (row) => {
                    await FocusDeckDB.clearUserCache();
                    return (await StudySession.repairSessionForReopen(FocusDeckDB, row)).session;
                }""",
                row,
            )
            assert _counts(repaired) == (2, 1, 1)
        finally:
            context.close()
            browser.close()


def test_flashcard_replay_signed_out_before_the_save_runs_does_not_complete_the_day():
    """Blocker 1: `repeat` must be set even when the owner is gone by the time the transaction runs."""
    with IsolatedServer() as srv, sync_playwright() as p:
        token, subj_id, sess_id, qs, right, _wrong = _setup(srv, 2)
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        try:
            _launch_day(page, subj_id, 0)
            _answer_quiz_and_advance(page, right[0])
            _wait_async(page, QUEUE_EMPTY, timeout=10000)
            _abort_sync(page)
            row = _find_session_row(page, sess_id)
            assert _counts(row) == (2, 1, 1)
            question = _find_question_row(page, qs[0]["id"])

            _hold_questions_tx(page)
            page.evaluate(
                """(q) => {
                    const s = StudySession.create({ subjectId: q.subject_id, sessionId: null, seedRow: null, questions: [q], mode: "flashcard" });
                    StudySession.flipCard(s, 0);
                    window.__save = StudySession.submit(s, 0, { mode: "flashcard", quality: 4 });
                }""",
                question,
            )
            page.evaluate(
                """() => {
                    window.__user = localStorage.getItem('auth_user');
                    localStorage.removeItem('auth_user');
                    window.__cleared = FocusDeckDB.clearUserCache();
                }"""
            )
            _release_questions_tx(page)
            assert page.evaluate("async () => { await window.__cleared; return (await window.__save).ok; }")
            queue = _read_idb(page, "sync_queue")
            assert [(e["user_id"], e["payload"]["question_id"]) for e in queue] == [("user-0", qs[0]["id"])]

            # The same user signs in again; the server row (1/2) comes back.
            repaired = page.evaluate(
                """async (row) => {
                    localStorage.setItem('auth_user', window.__user);
                    return (await StudySession.repairSessionForReopen(FocusDeckDB, row)).session;
                }""",
                row,
            )
            assert _counts(repaired) == (2, 1, 1)
            assert queue[0]["repeat"] is True
        finally:
            context.close()
            browser.close()


def test_answer_on_a_locked_day_is_not_counted_after_the_day_unlocks():
    """Blocker 2: the server rejects an answer on a locked day, so the reopen repair must not count it."""
    with IsolatedServer() as srv, sync_playwright() as p:
        token, subj_id, sess_id, qs, _right, _wrong = _setup(srv, 2)
        locked_id = sess_id + 1000
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        try:
            _abort_sync(page)
            _launch_day(page, subj_id, 0)
            page.evaluate(
                """async ([subjId, lockedId, qId]) => {
                    await FocusDeckDB.saveSessions([{
                        id: lockedId, subject_id: subjId, day_number: 1, total_questions: 2,
                        completed_questions: 0, correct_count: 0, status: "active",
                    }]);
                    const q = { ...(await FocusDeckDB.get("questions", qId)), session_id: lockedId };
                    await FocusDeckDB.put("questions", q);
                    const s = StudySession.create({ subjectId: subjId, sessionId: null, seedRow: null, questions: [q], mode: "flashcard" });
                    StudySession.flipCard(s, 0);
                    await StudySession.submit(s, 0, { mode: "flashcard", quality: 4 });
                }""",
                [subj_id, locked_id, qs[1]["id"]],
            )
            assert _counts(_find_session_row(page, locked_id)) == (2, 0, 0)
            queue = _read_sync_queue(page)
            assert [e["payload"]["question_id"] for e in queue] == [qs[1]["id"]]

            # Day 0 is finished, so day 1 opens while the event is still queued.
            repaired = page.evaluate(
                """async ([day0Id, lockedId]) => {
                    const day0 = await FocusDeckDB.get("sessions", day0Id);
                    await FocusDeckDB.saveSessions([{ ...day0, status: "completed" }]);
                    const row = await FocusDeckDB.get("sessions", lockedId);
                    return (await StudySession.repairSessionForReopen(FocusDeckDB, row)).session;
                }""",
                [sess_id, locked_id],
            )
            assert _counts(repaired) == (2, 0, 0)
            assert queue[0]["count_session_id"] is None
        finally:
            context.close()
            browser.close()


@pytest.mark.parametrize("case", ["row_not_cached", "earlier_day_not_cached", "day_open"])
def test_answer_on_a_day_not_known_to_be_locked_is_rebuilt_on_reopen(case):
    """Only a confirmed lock (test above) drops the answer from the rebuild; missing session rows do not."""
    with IsolatedServer() as srv, sync_playwright() as p:
        token, subj_id, sess_id, qs, _right, _wrong = _setup(srv, 2)
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        try:
            _abort_sync(page)
            _launch_day(page, subj_id, 0)
            _wait_async(page, "async (id) => Boolean(await FocusDeckDB.get('sessions', id))", arg=sess_id)
            _wait_async(page, "async (id) => Boolean(await FocusDeckDB.get('questions', id))", arg=qs[0]["id"])
            out = page.evaluate(
                """async ([sessId, qId, mode]) => {
                    const row = await FocusDeckDB.get("sessions", sessId);
                    // As day 1, its day 0 row is missing on this device.
                    if (mode === "earlier_day_not_cached") row.day_number = 1;
                    const q = await FocusDeckDB.get("questions", qId);
                    if (mode === "row_not_cached") await FocusDeckDB.delete("sessions", sessId);
                    else await FocusDeckDB.put("sessions", row);
                    const s = StudySession.create({ subjectId: q.subject_id, sessionId: null, seedRow: null, questions: [q], mode: "flashcard" });
                    StudySession.flipCard(s, 0);
                    const saved = await StudySession.submit(s, 0, { mode: "flashcard", quality: 4 });
                    // The local count is lost (logout) and the server row, without this answer, comes back.
                    await FocusDeckDB.delete("meta", "counted:" + sessId);
                    await FocusDeckDB.saveSessions([row]);
                    const repaired = await StudySession.repairSessionForReopen(FocusDeckDB, row);
                    return { row, counted: Boolean(saved.updatedSession), repaired: repaired.session };
                }""",
                [sess_id, qs[0]["id"], case],
            )
            assert _counts(out["row"]) == (2, 0, 0)
            assert out["counted"] is (case == "day_open")
            assert _counts(out["repaired"]) == (2, 1, 1)
            assert [e["count_session_id"] for e in _read_sync_queue(page)] == [sess_id]
        finally:
            context.close()
            browser.close()


def test_report_reply_that_drops_a_retry_redraws_the_counter():
    with IsolatedServer() as srv, sync_playwright() as p:
        token, subj_id, _sess_id, _qs, _right, _wrong = _setup(srv, 2)
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        held = []
        try:
            _abort_sync(page)
            _launch_day(page, subj_id, 0, mode="flashcard")
            page.locator(".fc-fan-card").first.press("Enter")
            expect(page.locator("#flashcardEl")).to_be_visible(timeout=5000)
            page.route("**/api/questions/drop", lambda route: held.append(route))
            page.locator("#arenaReportBtn").click()
            page.wait_for_timeout(200)
            # The reported card is forgotten before the reply comes: it waits to be asked again.
            page.locator("#flashcardEl").click()
            page.locator("#flashcardEl").press("ArrowLeft")
            page.wait_for_function("() => state.arena.index === 1", timeout=5000)
            assert page.evaluate("() => state.arena.entries.map((e) => e.retry)") == [False, False, True]
            expect(page.locator("#fcMsg")).to_contain_text("Còn 2 thẻ")
            held[0].fulfill(status=200, content_type="application/json", body='{"ok": true}')
            page.wait_for_function("() => state.arena.entries.length === 2", timeout=5000)
            expect(page.locator("#fcMsg")).to_contain_text("Còn 1 thẻ", timeout=5000)
            # R21: a reported card is not among those to read again.
            expect(page.locator("#arenaCounter")).to_have_text("0/2 đã nhớ")
        finally:
            context.close()
            browser.close()
