"""Progress pill x/y (docs/STUDY_SESSION.md R15): x = completed questions of today's sessions, y = their size."""

import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright
from test_session_port import _setup
from test_study_session import (
    SAMPLE_DOC_A,
    SAMPLE_DOC_B,
    IsolatedServer,
    _abort_sync,
    _answer_quiz_and_advance,
    _close_arena_via_ui,
    _find_session_row,
    _launch_day,
    _open_authenticated_page,
    _seed_user_and_subjects,
    _wait_async,
)

PLACES = """() => [
    document.getElementById('topProgress').textContent.trim(),
    document.getElementById('sidebarTodayDone').textContent.trim() + '/' + document.getElementById('sidebarTodayTarget').textContent.trim(),
    document.getElementById('mobileTodayDone').textContent.trim() + '/' + document.getElementById('mobileTodayTarget').textContent.trim(),
]"""


def _expect_pill(page, text):
    expect(page.locator("#topProgress")).to_have_text(text, timeout=5000)
    page.wait_for_timeout(300)  # a late async redraw must not change it
    assert page.evaluate(PLACES) == [text] * 3


def test_restore_keeps_the_newer_local_total_over_the_cached_bootstrap():
    with IsolatedServer() as srv, sync_playwright() as p:
        token, subj_id, sess_id, _qs, right, _wrong = _setup(srv, 3)
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        try:
            _abort_sync(page)
            _launch_day(page, subj_id, 0)
            _answer_quiz_and_advance(page, right[0])
            _expect_pill(page, "1/3")
            assert page.evaluate("async () => (await FocusDeckDB.getMeta('bootstrap')).daily_plan.sessions") == {
                str(sess_id): 3
            }
            # An offline reopen found one question fewer and stored the smaller total.
            row = _find_session_row(page, sess_id)
            page.evaluate("(row) => FocusDeckDB.saveSessions([row])", {**row, "total_questions": 2})
            page.evaluate("async () => { await restorePerUserCacheFromDB(); }")
            _expect_pill(page, "1/2")
        finally:
            context.close()
            browser.close()


def test_replaying_an_answered_card_does_not_raise_the_pill():
    with IsolatedServer() as srv, sync_playwright() as p:
        token, subj_id, sess_id, qs, right, _wrong = _setup(srv, 2)
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        try:
            _abort_sync(page)
            _launch_day(page, subj_id, 0)
            _expect_pill(page, "0/2")
            _answer_quiz_and_advance(page, right[0])
            _expect_pill(page, "1/2")
            page.evaluate(
                """async (id) => {
                    const q = await FocusDeckDB.get('questions', id);
                    const s = StudySession.create({ subjectId: q.subject_id, sessionId: null, seedRow: null, questions: [q], mode: "flashcard" });
                    StudySession.flipCard(s, 0);
                    await StudySession.submit(s, 0, { mode: "flashcard", quality: 4 });
                    onAnswerSaved();
                }""",
                qs[0]["id"],
            )
            _expect_pill(page, "1/2")
            assert _find_session_row(page, sess_id)["completed_questions"] == 1
            _answer_quiz_and_advance(page, right[1])
            _expect_pill(page, "2/2")
        finally:
            context.close()
            browser.close()


def test_lost_push_reply_while_the_browser_reports_offline_counts_once():
    """The app runs on 127.0.0.1, so a push can reach the server while navigator.onLine is false."""
    with IsolatedServer() as srv, sync_playwright() as p:
        token, subj_id, _sess_id, _qs, right, _wrong = _setup(srv, 3)
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        pushed = []

        def drop_reply(route):
            pushed.append(route.fetch().status)
            route.abort("failed")

        try:
            _abort_sync(page)
            _launch_day(page, subj_id, 0)
            # Offline from before the answer, so no earlier push has marked it as sent.
            page.evaluate("() => Object.defineProperty(navigator, 'onLine', { configurable: true, get: () => false })")
            _answer_quiz_and_advance(page, right[0])
            _expect_pill(page, "1/3")
            _close_arena_via_ui(page)
            page.wait_for_load_state("networkidle")
            _wait_async(page, "() => !FocusDeckSync.isSyncing")

            page.route("**/api/sync/push", drop_reply)
            page.evaluate("async () => { await FocusDeckSync.sync(true); await refreshAll(); }")
            assert pushed and set(pushed) == {200}
            assert page.evaluate("() => state.bootstrap.studied_today_count") == 1
            assert len(page.evaluate("() => FocusDeckDB.getPendingSyncEvents()")) == 1
            _expect_pill(page, "1/3")
        finally:
            context.close()
            browser.close()


def test_half_done_day_from_yesterday_shows_the_same_size_before_and_after_opening():
    with IsolatedServer() as srv, sync_playwright() as p:
        token, subj_id, sess_id, qs, _right, _wrong = _setup(srv, 5)
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        with sqlite3.connect(Path(srv.tmp_dir) / "moodlearn.db") as conn:
            conn.execute(
                "UPDATE daily_sessions SET session_date = ?, completed_questions = 2, correct_count = 2 WHERE id = ?",
                (yesterday, sess_id),
            )
            conn.executemany(
                "UPDATE questions SET last_result = 1, repetitions = 1, next_review_date = '2099-01-01' WHERE id = ?",
                [(q["id"],) for q in qs[:2]],
            )
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        try:
            _expect_pill(page, "0/3")
            _launch_day(page, subj_id, 0)
            _expect_pill(page, "0/3")
        finally:
            context.close()
            browser.close()


def _make_yesterday(srv, sess_id, qs, *, completed_at=None):
    """Yesterday's day: 2 of 5 answered, the other 3 reported. `completed_at` set = it was already finished."""
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    with sqlite3.connect(Path(srv.tmp_dir) / "moodlearn.db") as conn:
        conn.execute(
            "UPDATE daily_sessions SET session_date = ?, completed_questions = 2, correct_count = 2 WHERE id = ?",
            (yesterday, sess_id),
        )
        conn.executemany(
            "UPDATE questions SET last_result = 1, repetitions = 1, next_review_date = '2099-01-01' WHERE id = ?",
            [(q["id"],) for q in qs[:2]],
        )
        conn.executemany("UPDATE questions SET is_reported = 1 WHERE id = ?", [(q["id"],) for q in qs[2:]])
        if completed_at:
            conn.execute(
                "UPDATE daily_sessions SET total_questions = 2, status = 'completed', completed_at = ? WHERE id = ?",
                (completed_at, sess_id),
            )


def _open_day_with_rows_cached(page, srv, subj_id, sess_id, offline):
    _wait_async(page, "async (id) => Boolean(await FocusDeckDB.get('sessions', id))", arg=sess_id, timeout=10000)
    _wait_async(page, "async (id) => (await FocusDeckDB.getQuestions(id)).length > 0", arg=subj_id, timeout=10000)
    _wait_async(page, "() => !FocusDeckSync.isSyncing", timeout=10000)
    if offline:
        page.route("**/api/**", lambda route: route.abort())
    page.evaluate("([s, d]) => launchDaySession(s, d, 'quiz')", [subj_id, 0])


@pytest.mark.parametrize("offline", [False, True], ids=["online", "offline"])
def test_old_day_that_completes_on_opening_adds_nothing_to_today(offline):
    with IsolatedServer() as srv, sync_playwright() as p:
        token, subj_id, sess_id, qs, _right, _wrong = _setup(srv, 5)
        _make_yesterday(srv, sess_id, qs)
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        try:
            _expect_pill(page, "0/0")
            _open_day_with_rows_cached(page, srv, subj_id, sess_id, offline)
            _expect_pill(page, "0/0")
            row = _find_session_row(page, sess_id)
            assert (row["status"], row["completed_questions"], row["total_questions"]) == ("completed", 2, 2)
            # Still there after the data is loaded again.
            if not offline:
                with sqlite3.connect(Path(srv.tmp_dir) / "moodlearn.db") as conn:
                    server = conn.execute(
                        "SELECT status, completed_questions, total_questions FROM daily_sessions WHERE id = ?", (sess_id,)
                    ).fetchone()
                assert server == ("completed", 2, 2)
            page.reload(wait_until="networkidle")  # offline: every API call still fails
            _expect_pill(page, "0/0")
        finally:
            context.close()
            browser.close()


@pytest.mark.parametrize("offline", [False, True], ids=["online", "offline"])
def test_reviewing_a_day_finished_earlier_is_not_todays_progress(offline):
    with IsolatedServer() as srv, sync_playwright() as p:
        token, subj_id, sess_id, qs, right, _wrong = _setup(srv, 5)
        _make_yesterday(srv, sess_id, qs, completed_at=(date.today() - timedelta(days=1)).isoformat() + "T12:00:00")
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        try:
            page.wait_for_function("() => state.dailyPlan && Object.keys(state.dailyPlan.bySubject).length > 0")
            before = page.locator("#topProgress").text_content().strip()
            _open_day_with_rows_cached(page, srv, subj_id, sess_id, offline)
            expect(page.locator("#studyModal")).to_be_visible(timeout=5000)
            _expect_pill(page, before)
            _answer_quiz_and_advance(page, right[0])
            if not offline:
                _wait_async(page, "async () => (await FocusDeckDB.getPendingSyncEvents()).length === 0", timeout=10000)
            page.reload(wait_until="networkidle")
            _wait_async(page, "() => Boolean(state.dailyPlan)", timeout=10000)
            assert page.evaluate("() => state.dailyPlan.sessions") == {}
            _expect_pill(page, before)
        finally:
            context.close()
            browser.close()


def test_a_refresh_that_read_before_the_lesson_opened_does_not_take_its_numbers_away():
    """The refresh that runs one second after opening the app: it reads today's sessions, the lesson opens, it draws."""
    with IsolatedServer() as srv, sync_playwright() as p:
        token, subj_id, sess_id, qs, _right, _wrong = _setup(srv, 5)
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        try:
            _expect_pill(page, "0/5")
            page.evaluate("async () => { FocusDeckSync.init = () => {}; await FocusDeckSync.sync(); }")
            page.evaluate("""() => {
                const real = FocusDeckDB.getMeta.bind(FocusDeckDB);
                const gate = new Promise((r) => { window.__goOn = r; });
                let first = true;
                FocusDeckDB.getMeta = async (key, ...rest) => {
                    const value = await real(key, ...rest);
                    if (key === 'openedSessions' && first) { first = false; window.__read = true; await gate; }
                    return value;
                };
                window.__refresh = refreshAll();
            }""")
            page.wait_for_function("() => window.__read === true")
            page.evaluate("(s) => launchDaySession(s, 0, 'quiz')", subj_id)
            page.wait_for_function("(id) => id in state.dailyPlan.sessions", arg=sess_id)
            page.evaluate("async () => { window.__goOn(); await window.__refresh; }")
            page.wait_for_timeout(300)
            assert page.evaluate("(id) => id in state.dailyPlan.sessions", sess_id)
        finally:
            context.close()
            browser.close()


def _expect_reviewed(page, count):
    _wait_async(page, f"() => FocusDeskDailyPlan.summary(state.dailyPlan, {{ user: getAuthenticatedUserKey(), "
                      f"today: formatLocalDate(new Date()), subjects: state.subjects }}).reviewed === {count}")


def test_only_subjects_with_an_answer_today_are_in_the_total():
    """Fish 24/12: opening another subject must not make the total grow."""
    with IsolatedServer() as srv, sync_playwright() as p:
        token, seeded = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 3), ("Sử", SAMPLE_DOC_B, 2)])
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        try:
            _abort_sync(page)
            _launch_day(page, seeded[0]["id"], 0)
            _expect_pill(page, "0/3")
            _answer_quiz_and_advance(page, seeded[0]["questions"][0]["correct_index"])
            _expect_pill(page, "1/3")
            _close_arena_via_ui(page)
            _launch_day(page, seeded[1]["id"], 0)
            _expect_pill(page, "1/3")
            _answer_quiz_and_advance(page, seeded[1]["questions"][0]["correct_index"])
            _expect_pill(page, "2/5")
            page.reload()
            _expect_pill(page, "2/5")
        finally:
            context.close()
            browser.close()


def test_redoing_a_finished_day_counts_as_review():
    with IsolatedServer() as srv, sync_playwright() as p:
        token, subj_id, _sess_id, _qs, right, wrong = _setup(srv, 2)
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        try:
            _abort_sync(page)
            _launch_day(page, subj_id, 0)
            _answer_quiz_and_advance(page, right[0])
            _answer_quiz_and_advance(page, wrong[1])
            _expect_pill(page, "2/2")
            page.get_by_role("button", name="Ôn lại câu sai").click()
            _expect_reviewed(page, 0)
            _answer_quiz_and_advance(page, right[1])  # Done again after the day was finished: a review, the day stays 2/2.
            _expect_pill(page, "2/2")
            _expect_reviewed(page, 1)
            _close_arena_via_ui(page)
            _launch_day(page, subj_id, 0)
            for n, index in enumerate(right, start=1):
                _answer_quiz_and_advance(page, index)
                _expect_reviewed(page, 1 + n)
            _expect_pill(page, "2/2")
            page.reload()
            _expect_pill(page, "2/2")
            _expect_reviewed(page, 3)
        finally:
            context.close()
            browser.close()


def test_the_rules_for_the_grade_and_the_shuffle():
    """Pure functions: the grade of a drag (side and thinking time) and a new order for the fan."""
    with IsolatedServer() as srv, sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        try:
            page.goto(srv.url)
            grades = page.evaluate(
                """() => [['left', 1000], ['left', 90000], ['right', 0], ['right', 3999], ['right', 4000], ['right', 12000],
                          ['right', 12001], ['right', 60000], ['right', 60001], ['right', null]]
                    .map(([side, ms]) => { const g = FocusDeskCardGrade.grade(side, ms); return [g.quality, g.label]; })"""
            )
            assert grades == [[1, "Quên"], [1, "Quên"], [5, "Dễ"], [5, "Dễ"], [4, "Nhớ"], [4, "Nhớ"],
                              [3, "Khó"], [3, "Khó"], [4, "Nhớ"], [4, "Nhớ"]]
            shuffled = page.evaluate(
                """() => {
                    const s = StudySession.create({ sessionId: null, mode: 'flashcard', questions: [1, 2, 3, 4, 5, 6, 7].map((id) => ({ id })) });
                    s.entries[0].state = 'answered'; s.index = 1;
                    s.entries.push({ ...s.entries[0], key: 7, retry: true, state: 'open' });
                    const before = s.questions.map((q) => q.id);
                    const orders = new Set();
                    for (let i = 0; i < 30; i++) { StudySession.shuffleFan(s); orders.add(s.questions.map((q) => q.id).join()); }
                    const after = s.questions.map((q) => q.id);
                    s.entries[1].revealed = true;
                    return { before, after, orders: orders.size, refused: StudySession.shuffleFan(s) };
                }"""
            )
            assert (shuffled["after"][0], shuffled["after"][-1]) == (1, 1)
            assert sorted(shuffled["after"]) == sorted(shuffled["before"])
            assert shuffled["orders"] > 10
            assert shuffled["refused"] is False
        finally:
            browser.close()
