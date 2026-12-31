"""A question counts once per account and session: after a sign-out, on the next day, after a lost reply."""

import uuid
from datetime import datetime, timedelta

import pytest
from playwright.sync_api import expect, sync_playwright
from test_session_port import _counts, _server_session, _setup
from test_study_session import IsolatedServer, _api_json, _open_authenticated_page, _wait_async

# The app starts a sync of its own 1 s after loading. sync() only joins a run under way, which may have left before the answer.
SYNC = "async () => { await FocusDeckSync._syncPromise; await FocusDeckSync.sync(); }"
# A free review: no session id in the card, as from "Ôn flashcard" or "Luyện tập".
ANSWER = """async ([q, right, free, retry]) => {
    const mode = retry ? 'flashcard' : 'quiz';
    const session = StudySession.create({
        subjectId: q.subject_id, sessionId: free ? null : q.session_id, questions: [q], mode,
    });
    if (retry) {
        StudySession.flipCard(session, 0);
        await StudySession.submit(session, 0, { mode: 'flashcard', quality: right ? 5 : 1 });
        StudySession.advance(session, 0);
        StudySession.flipCard(session, 1);
        await StudySession.submit(session, 1, { mode: 'flashcard', quality: 5 });
        return;
    }
    const other = q.options.findIndex((_, i) => i !== q.correct_index);
    await StudySession.submit(session, 0, { mode: 'quiz', selected_index: right ? q.correct_index : other });
}"""


class App:
    def __init__(self, srv, page, token, subject, session, questions):
        self.srv, self.page, self.token, self.subject, self.session = srv, page, token, subject, session
        self.questions = [{**q, "subject_id": subject, "session_id": session} for q in questions]

    def answer(self, n, right=True, free=False, retry=False):
        self.page.evaluate(ANSWER, [self.questions[n], right, free, retry])

    def sync(self):
        self.page.evaluate(SYNC)

    def local(self):
        row = self.page.evaluate("(id) => FocusDeckDB.get('sessions', id)", self.session)
        return _counts(row)

    def server(self):
        return _counts(_server_session(self.srv, self.token, self.subject, self.session))

    def lists(self):
        return self.page.evaluate(
            "async () => Object.fromEntries((await FocusDeckDB.getAll('meta'))"
            ".filter((r) => r.key.startsWith('counted:')).map((r) => [r.key, Object.keys(r.value).map(Number)]))"
        )

    def key(self):
        return f"counted:user-0:{self.session}"

    def pass_time(self, step):
        """What happens between two answers."""
        if step == "stay":
            return
        self.page.evaluate("() => clearPerUserCacheAndState({ clearAuth: true })")
        if step == "next day":
            self.page.clock.set_system_time(datetime.now() + timedelta(days=1))
        self.page.evaluate("(token) => signIn(token, { id: 'user-0', username: 'user-0' })", self.token)

    def lose_replies(self):
        """The server handles the push, its reply never arrives."""
        def handle(route):
            route.fetch()
            route.abort()
        self.page.route("**/api/sync/push", handle)
        self.sync()
        self.page.unroute("**/api/sync/push")

    def lose_replies_without_server(self):
        self.page.route("**/api/sync/push", lambda route: route.abort())
        self.sync()
        self.page.unroute("**/api/sync/push")

    def phone_answers(self, *numbers):
        now = datetime.now().astimezone()
        events = [{
            "event_id": str(uuid.uuid4()), "type": "answer", "client_ts": now.isoformat(),
            "payload": {"question_id": q["id"], "session_id": self.session, "mode": "quiz",
                        "selected_index": q["correct_index"], "local_date": now.date().isoformat(), "local_hour": 12},
        } for q in (self.questions[n] for n in numbers)]
        _api_json(f"{self.srv.url}/api/sync/push", method="POST", token=self.token,
                  body={"device_id": "phone", "events": events})


@pytest.fixture
def app():
    with IsolatedServer() as srv, sync_playwright() as p:
        token, subject, session, questions, _, _ = _setup(srv, 3)
        browser = p.chromium.launch(headless=True)
        context, page = _open_authenticated_page(browser, srv.url, token)
        page.wait_for_function("() => state.subjects.length === 1")
        page.evaluate(SYNC)
        page.evaluate("() => { FocusDeckSync.scheduleRetry = () => {}; }")
        try:
            yield App(srv, page, token, subject, session, questions)
        finally:
            context.close()
            browser.close()


STEPS = pytest.mark.parametrize("step", ["stay", "sign out and in", "next day"])


@STEPS
@pytest.mark.parametrize("free", [False, True])
def test_c1_a_question_learned_again_is_not_counted_again(app, step, free):
    app.answer(0)
    app.sync()
    assert app.local() == app.server() == (3, 1, 1)
    app.pass_time(step)
    app.sync()
    app.answer(0, free=free)
    assert app.local() == (3, 1, 1)
    app.answer(1, free=free)
    assert app.local() == (3, 2, 2)
    app.sync()
    assert app.local() == app.server() == (3, 2, 2)


@STEPS
@pytest.mark.parametrize("says_offline", [False, True])
def test_c2_a_lost_reply_counts_once(app, step, says_offline):
    """Also when the browser says it is offline: the server on 127.0.0.1 can still be reached."""
    app.answer(0)
    if says_offline:
        app.page.evaluate("() => Object.defineProperty(navigator, 'onLine', { value: false, configurable: true })")
    app.lose_replies()
    app.page.evaluate("() => { delete navigator.onLine; }")
    assert app.server() == (3, 1, 1)
    app.pass_time(step)
    # The path page brings the server's row while the answer is still in the queue.
    app.page.evaluate("async ([id, url]) => { const p = await api(url); await FocusDeckDB.saveSessions(p.sessions); }",
                      [app.session, f"/api/subjects/{app.subject}/path"])
    assert app.local() == (3, 1, 1)
    app.sync()
    assert app.local() == app.server() == (3, 1, 1)
    app.answer(0)
    assert app.local() == (3, 1, 1)


@STEPS
def test_c3_a_right_retry_changes_neither_total_nor_correct(app, step):
    app.answer(0, right=False, retry=True)
    assert app.local() == (3, 1, 0)
    app.pass_time(step)
    app.sync()
    assert app.local() == app.server() == (3, 1, 0)


@STEPS
def test_c4_an_older_server_row_does_not_lower_the_count(app, step):
    old = app.page.evaluate("(id) => FocusDeckDB.get('sessions', id)", app.session)
    app.answer(0)
    app.answer(1, right=False)
    app.pass_time(step)
    app.page.evaluate("(row) => FocusDeckDB.saveSessions([row])", old)
    assert app.local() == (3, 2, 1)
    app.page.evaluate("(row) => FocusDeckDB.applyPull({ changes: { sessions: [row] } }, FocusDeckDB.currentOwner())", old)
    assert app.local() == (3, 2, 1)
    app.answer(2)
    assert app.local() == (3, 3, 2)
    app.sync()
    assert app.local() == app.server() == (3, 3, 2)


@STEPS
def test_c4_answers_of_another_device_add_up(app, step):
    app.phone_answers(2)
    app.answer(0)
    app.pass_time(step)
    app.page.evaluate("async (url) => { const p = await api(url); await FocusDeckDB.saveSessions(p.sessions); }",
                      f"/api/subjects/{app.subject}/path")
    assert app.local() == (3, 2, 2)
    app.sync()
    assert app.local() == app.server() == (3, 2, 2)


@STEPS
def test_c5_a_refused_answer_no_longer_counts(app, step):
    app.answer(0)
    app.answer(1)
    app.page.route("**/api/sync/push", lambda route: route.abort())  # Signing in syncs by itself: the answers have to wait.
    app.pass_time(step)
    if step != "stay":
        app.page.evaluate("async (url) => { const p = await api(url); await FocusDeckDB.saveSessions(p.sessions); }",
                          f"/api/subjects/{app.subject}/path")
    app.sync()
    app.page.unroute("**/api/sync/push")
    refused = app.page.evaluate("async () => (await FocusDeckDB.getPendingSyncEvents())[0].event_id")
    app.page.route("**/api/sync/push", lambda route: route.fulfill(json={
        "accepted": [], "duplicate": [], "rejected": [{"event_id": refused, "code": "DAY_LOCKED"}], "results": {}}))
    app.sync()
    app.page.unroute("**/api/sync/push")
    assert app.local() == (3, 1, 1)
    app.sync()
    assert app.local() == app.server() == (3, 1, 1)
    app.answer(0)
    assert app.local() == (3, 2, 2)


def test_a_refused_answer_opens_the_day_it_had_finished(app):
    for n in range(3):
        app.answer(n)
    row = "(id) => FocusDeckDB.get('sessions', id).then((r) => [r.status, r.completed_at === null])"
    assert app.page.evaluate(row, app.session) == ["completed", False]
    refused = app.page.evaluate("async () => (await FocusDeckDB.getPendingSyncEvents())[2].event_id")
    app.page.evaluate("(id) => FocusDeckDB.recordSyncFailures([{ event_id: id, code: 'DAY_LOCKED', transient: false }])", refused)
    assert app.page.evaluate(row, app.session) == ["active", True]
    assert app.local() == (3, 2, 2)


def test_the_list_belongs_to_the_account_and_ends_when_the_session_is_deleted(app):
    app.answer(0)
    app.sync()
    ids = [q["id"] for q in app.questions]
    assert app.lists() == {app.key(): [ids[0]]}
    app.page.evaluate("() => clearPerUserCacheAndState({ clearAuth: true })")
    app.page.evaluate("() => signIn('token-of-b', { id: 'user-b', username: 'user-b' })")
    app.answer(0)  # The same numbers under another account.
    assert app.lists()[app.key()] == [ids[0]]
    app.page.evaluate("() => clearPerUserCacheAndState({ clearAuth: true })")
    app.page.evaluate("(token) => signIn(token, { id: 'user-0', username: 'user-0' })", app.token)
    app.sync()
    app.answer(1)
    app.answer(2)
    app.sync()
    assert app.local() == app.server() == (3, 3, 3)
    assert len(app.lists()[app.key()]) == 3
    app.page.evaluate("(id) => FocusDeckDB.applyPull({ deleted: [{ entity: 'session', id }] }, FocusDeckDB.currentOwner())", app.session)
    assert app.key() not in app.lists()


@STEPS
@pytest.mark.parametrize("by_phone", [False, True])
def test_a_finished_day_is_not_opened_by_an_older_server_row(app, step, by_phone):
    old = app.page.evaluate("(id) => FocusDeckDB.get('sessions', id)", app.session)
    app.answer(0)
    if by_phone:
        app.phone_answers(1, 2)
    else:
        app.answer(1)
        app.answer(2)
    app.sync()
    app.sync()
    assert app.local() == app.server() == (3, 3, 3)
    app.pass_time(step)
    if step != "stay":
        app.sync()
    app.page.evaluate("(row) => FocusDeckDB.saveSessions([row])", old)
    assert app.local() == (3, 3, 3)
    assert app.page.evaluate("(id) => FocusDeckDB.get('sessions', id).then((r) => r.status)", app.session) == "completed"
    app.answer(0)
    assert app.local() == (3, 3, 3)


def test_two_answers_refused_together_are_both_taken_out(app):
    for n in range(3):
        app.answer(n)
    refuse = """async () => {
        const events = (await FocusDeckDB.getPendingSyncEvents()).slice(1);
        await FocusDeckDB.recordSyncFailures(events.map((ev) => ({ event_id: ev.event_id, code: 'DAY_LOCKED', transient: false })));
    }"""
    app.page.evaluate(refuse)
    assert app.local() == (3, 1, 1)
    assert app.lists() == {app.key(): [app.questions[0]["id"]]}


def test_two_answers_confirmed_together_both_join_the_list(app):
    app.answer(0)
    app.answer(1)
    app.page.evaluate("(key) => FocusDeckDB.delete('meta', key)", app.key())
    app.page.evaluate("async () => FocusDeckDB.removeSyncEvents((await FocusDeckDB.getPendingSyncEvents()).map((ev) => ev.event_id))")
    assert app.lists() == {app.key(): [app.questions[0]["id"], app.questions[1]["id"]]}


def test_a_refused_answer_never_lowers_the_number_of_the_server(app):
    """The phone's answer is in the server row; the refused one of this device never was."""
    app.answer(0)
    app.lose_replies_without_server()
    app.phone_answers(1)
    app.page.evaluate("async (url) => { const p = await api(url); await FocusDeckDB.saveSessions(p.sessions); }",
                      f"/api/subjects/{app.subject}/path")
    app.page.evaluate("""async () => {
        const [ev] = await FocusDeckDB.getPendingSyncEvents();
        await FocusDeckDB.recordSyncFailures([{ event_id: ev.event_id, code: 'DAY_LOCKED', transient: false }]);
    }""")
    assert app.local() == app.server() == (3, 1, 1)


def test_a_list_from_before_accounts_is_taken_over(app):
    app.answer(0)
    app.page.evaluate(
        """async ([key, id]) => {
            const list = await FocusDeckDB.getMeta(key);
            await FocusDeckDB.setMeta('counted:' + id, list);
            await FocusDeckDB.delete('meta', key);
            await FocusDeckDB.openCache(FocusDeckDB.currentOwner());
        }""",
        [app.key(), app.session],
    )
    assert app.lists() == {app.key(): [app.questions[0]["id"]]}
    app.answer(0)
    assert app.local() == (3, 1, 1)


def test_the_pill_never_passes_its_total(app):
    """15/10: retries, reviews and answers of earlier in the day used to be added up."""
    for n in range(3):
        app.answer(n, right=False, retry=True)
    app.sync()
    for n in range(3):
        app.answer(n, free=True)
    app.sync()
    app.page.evaluate("() => refreshAll()")
    assert app.page.locator("#topProgress").inner_text() == "3/3"


def test_opening_the_path_brings_the_pill_up_to_date(app):
    """The phone finished the day: the path page gets the new row before the next sync does."""
    app.answer(0)
    app.sync()
    app.page.evaluate("() => refreshAll()")
    pill = app.page.locator("#topProgress")
    expect(pill).to_have_text("1/3")
    app.phone_answers(1, 2)
    app.page.evaluate("() => { FocusDeckSync.sync = async () => {}; switchTab('path'); }")
    expect(app.page.locator("#railMap")).to_be_visible()
    expect(pill).to_have_text("3/3")


def test_an_older_reply_does_not_bring_back_a_larger_total(app):
    """A question was reported in another tab, so the day has 2 left. The path asked before that and answers late."""
    app.answer(0)
    app.sync()
    app.page.evaluate("() => refreshAll()")
    app.page.evaluate(
        """() => {
            const real = window.fetch;
            const gate = new Promise((r) => { window.__release = r; });
            window.fetch = async (url, opts) => {
                const res = await real(url, opts);
                if (String(url).endsWith('/path')) { window.__held = 1; await gate; }
                return res;
            };
            FocusDeckSync.sync = async () => {};
            window.__work = loadPathPage();
        }"""
    )
    app.page.wait_for_function("() => window.__held === 1")
    row = app.page.evaluate("(id) => FocusDeckDB.get('sessions', id)", app.session)
    app.page.evaluate("(row) => FocusDeckDB.saveSessions([row])", {**row, "total_questions": 2, "completed_questions": 1})
    app.page.evaluate("async () => { window.__release(); await window.__work; }")
    app.page.wait_for_timeout(300)
    app.page.evaluate("() => refreshDailyPlan()")
    assert app.local() == (2, 1, 1)
    expect(app.page.locator("#topProgress")).to_have_text("1/2")


@pytest.mark.parametrize(("asked", "completed", "total"), [
    (5, 1, 2),   # Asked earlier, same number: the total of the newer reply stays.
    (5, 2, 3),   # Asked earlier, but the server had handled it later.
    (20, 1, 3),  # Asked later.
])
def test_the_later_question_wins_between_two_replies(app, asked, completed, total):
    row = app.page.evaluate(
        """([asked, completed]) => {
            const C = FocusDeskSessionCount, now = new Date(100).toISOString();
            const row = (total, completed) => ({ id: 1, total_questions: total, completed_questions: completed, correct_count: 0, status: 'active' });
            const first = C.mergeServerRow(row(2, 1), null, {}, [], [], 'u', now, 10).row;
            return (C.mergeServerRow(row(3, completed), first, {}, [], [], 'u', now, asked) || { row: first }).row;
        }""", [asked, completed])
    assert (row["completed_questions"], row["total_questions"]) == (completed, total)


def test_a_clock_set_back_does_not_keep_new_rows_out(app):
    taken = app.page.evaluate(
        """() => {
            const C = FocusDeskSessionCount;
            const row = (total) => ({ id: 1, total_questions: total, completed_questions: 1, correct_count: 0, status: 'active' });
            const first = C.mergeServerRow(row(3), null, {}, [], [], 'u', new Date(1000).toISOString(), 1000).row;
            return C.mergeServerRow(row(2), first, {}, [], [], 'u', new Date(500).toISOString(), 500) !== null;
        }""")
    assert taken


PATH_PAGE = "async (url) => { const p = await api(url); await FocusDeckDB.saveSessions(p.sessions); }"
FAIL_OFTEN = """async () => {
    const [ev] = await FocusDeckDB.getPendingSyncEvents();
    for (let n = 0; n < 8; n += 1) {
        await FocusDeckDB.recordSyncFailures([{ event_id: ev.event_id, code: 'HTTP_503', transient: true }]);
    }
}"""
DUE_NOW = """async () => {
    for (const ev of await FocusDeckDB.getPendingSyncEvents()) await FocusDeckDB.put('sync_queue', { ...ev, next_retry_at: 0 });
}"""


@STEPS
@pytest.mark.parametrize("arrived", [True, False])
def test_an_answer_that_failed_many_times_is_kept_and_counts_once(app, step, arrived):
    """Nobody on this device knows whether the server has it: it is sent until the server confirms it (C20)."""
    app.answer(0)
    if arrived:
        app.lose_replies()
    else:
        app.lose_replies_without_server()
    app.page.evaluate(FAIL_OFTEN)
    app.pass_time(step)
    app.answer(1)
    app.page.evaluate(PATH_PAGE, f"/api/subjects/{app.subject}/path")
    assert app.local() == (3, 2, 2)
    app.page.evaluate(DUE_NOW)
    app.sync()
    assert app.page.evaluate("async () => (await FocusDeckDB.getPendingSyncEvents()).length") == 0
    assert app.local() == app.server() == (3, 2, 2)


def test_home_left_open_past_midnight_shows_the_new_day(app):
    """Nobody touches the app: the timer finds the new day, also without the server."""
    app.page.clock.install()
    app.page.reload()
    app.page.wait_for_function("() => state.subjects.length === 1")
    app.answer(0)
    app.page.evaluate("() => refreshDailyPlan()")
    expect(app.page.locator("#topProgress")).to_have_text("1/3")
    app.page.route("**/api/**", lambda route: route.abort())
    app.page.clock.fast_forward("24:00:00")
    expect(app.page.locator("#topProgress")).to_have_text("0/2", timeout=3000)
    assert app.page.locator("#sidebarTodayDone").inner_text() == "0"


def test_a_server_that_never_replies_does_not_stop_later_syncs(app):
    app.answer(0)
    app.page.route("**/api/sync/push", lambda route: None)
    app.page.evaluate("() => { FocusDeckSync.requestTimeoutMs = 300; }")
    app.page.evaluate("() => { FocusDeckSync.sync(); }")
    app.page.wait_for_function("() => !FocusDeckSync.isSyncing", timeout=5000)
    app.page.unroute("**/api/sync/push")
    app.sync()
    assert app.local() == app.server() == (3, 1, 1)


@pytest.mark.parametrize("stuck", ["**/api/jobs?*", "**/api/uploads"], ids=["jobs", "upload"])
def test_a_later_step_that_never_replies_does_not_hold_a_waiting_answer(app, stuck):
    """The server fails on the answer, then never replies to a later request of the same sync. Nobody touches the app."""
    app.page.reload()  # brings the retry timer back
    app.page.wait_for_function("() => state.subjects.length === 1 && !FocusDeckSync.isSyncing")
    app.page.evaluate("""async (subject) => {
        FocusDeckSync.requestTimeoutMs = 300;
        await FocusDeckDB.put('jobs', { id: 'j1', subject_id: subject, filename: 'a.md', status: 'processing', progress: 0.1 });
        await FocusDeckDB.enqueueUpload(new File(['# A'], 'a.md'), subject, 'a.md');
    }""", app.subject)
    app.answer(0)
    pushed = []

    def fail_once(route):
        pushed.append(route.request.post_data_json["events"])
        if len(pushed) > 1:
            return route.continue_()
        refused = [{"event_id": ev["event_id"], "code": "INTERNAL_ERROR"} for ev in pushed[0]]
        return route.fulfill(json={"accepted": [], "duplicate": [], "rejected": refused, "results": {}})

    app.page.route("**/api/sync/push", fail_once)
    held = []
    app.page.route(stuck, lambda route: held.append(route))
    app.page.evaluate("() => { FocusDeckSync.sync(); }")
    _wait_async(app.page, "async () => (await FocusDeckDB.getPendingSyncEvents()).length === 0", timeout=8000)
    assert len(pushed) >= 2 and held, "the later step must really have been asked"
    # On a busy machine a reply takes longer than the 300 ms above and the answer goes once more: it is still one answer.
    assert len({ev["event_id"] for events in pushed for ev in events}) == 1
    assert app.local() == app.server() == (3, 1, 1)


def test_a_day_opened_yesterday_and_answered_after_midnight_is_todays_progress(app):
    app.page.evaluate("(id) => launchDaySession(id, 0, 'quiz')", app.subject)
    app.page.route("**/api/**", lambda route: route.abort())
    app.page.clock.set_system_time(datetime.now() + timedelta(days=1))
    app.page.evaluate("() => refreshDailyPlan()")
    assert app.page.locator("#topProgress").inner_text() == "0/3"
    app.answer(0)
    app.page.evaluate("() => refreshDailyPlan()")
    assert app.page.locator("#topProgress").inner_text() == "1/3"


def test_the_pill_follows_a_refused_answer_at_once(app):
    app.answer(0)
    app.answer(1)
    app.page.evaluate("() => refreshDailyPlan()")
    assert app.page.locator("#topProgress").inner_text() == "2/3"
    refused = app.page.evaluate("async () => (await FocusDeckDB.getPendingSyncEvents()).map((ev) => ev.event_id)")
    app.page.route("**/api/sync/push", lambda route: route.fulfill(json={
        "accepted": [], "duplicate": [], "rejected": [{"event_id": i, "code": "DAY_LOCKED"} for i in refused], "results": {}}))
    app.page.route("**/api/sync/pull*", lambda route: route.fulfill(json={
        "changes": {}, "deleted": [], "cursor": 0, "has_more": False}))
    app.sync()
    expect(app.page.locator("#topProgress")).to_have_text("0/3", timeout=2000)


def test_failed_pushes_do_not_hold_the_count_back_after_answers_of_the_phone(app):
    app.phone_answers(2)
    app.sync()
    for n in range(2):
        app.answer(n)
        app.lose_replies_without_server()
        assert app.local() == (3, n + 2, n + 2)
    app.sync()
    assert app.local() == app.server() == (3, 3, 3)


def test_answers_after_midnight_are_todays_progress_after_signing_in_again(app):
    app.page.clock.set_system_time(datetime.now() + timedelta(days=1))
    app.answer(0)
    app.page.route("**/api/sync/push", lambda route: route.abort())
    app.page.evaluate("() => clearPerUserCacheAndState({ clearAuth: true })")
    app.page.evaluate("(token) => signIn(token, { id: 'user-0', username: 'user-0' })", app.token)
    app.page.evaluate("() => refreshAll()")
    app.page.evaluate(PATH_PAGE, f"/api/subjects/{app.subject}/path")
    app.page.evaluate("() => refreshDailyPlan()")
    assert app.page.locator("#topProgress").inner_text() == "1/3"


def test_random_histories_never_count_a_question_twice(app):
    """Pure functions against a model: which questions did this device answer, which did the server really take?"""
    wrong = app.page.evaluate(
        """() => {
            const C = FocusDeskSessionCount, now = '2026-01-01T00:00:00Z', total = 6;
            let seed = 7;
            const pick = (n) => { seed = (seed * 1103515245 + 12345) % 2147483648; return Math.floor(seed / 65536) % n; };
            for (let run = 0; run < 3000; run += 1) {
                const server = new Set(), log = [];
                let queue = [], counted = {}, failed = [], id = 0, given = false;
                const serverRow = () => ({ id: 1, total_questions: total, completed_questions: server.size, correct_count: server.size,
                    status: server.size >= total ? 'completed' : 'active' });
                let row = C.mergeServerRow(serverRow(), null, counted, failed, queue, 'u', now).row;
                for (let step = 0; step < 14; step += 1) {
                    const what = pick(7);
                    log.push(what);
                    if (what <= 1) {                                    // answer here
                        const q = pick(total), eventId = `e${id += 1}`;
                        const repeat = C.isListed(counted, failed, q);
                        const out = C.computeCountedSessionProgress(row, counted, failed, q, eventId, true, total, now, C.queuedOffRow(queue, 'u', 1, counted, failed));
                        if (out.shouldUpdate) { row = out.updatedRow; counted = out.counted; }
                        queue.push({ event_id: eventId, type: 'answer', seq: id, user_id: 'u', count_session_id: 1, correct: true, repeat, payload: { question_id: q } });
                    } else if (what === 2) server.add(pick(total));     // the phone
                    else if (what === 3 && queue.length) {              // the server takes them, the reply is lost
                        queue = queue.map((ev) => ({ ...ev, attempted: true }));
                        queue.forEach((ev) => server.add(ev.payload.question_id));
                    } else if (what === 4 && queue.length) queue = queue.map((ev) => ({ ...ev, attempted: true }));
                    else if (what === 5) {                              // a server row arrives
                        const out = C.mergeServerRow(serverRow(), row, counted, failed, queue, 'u', now);
                        if (out) { row = out.row; counted = out.counted; }
                    } else if (what === 6 && queue.length) {            // given up
                        const ev = queue.shift();
                        failed.push({ event_id: ev.event_id });
                        const out = C.withoutAnswer(row, counted, ev, true, now);
                        if (out) { counted = out.counted; if (out.row) row = out.row; }
                        given = true;
                    }
                    // Never more than the questions somebody answered, never fewer than the server said.
                    const here = new Set(queue.map((ev) => ev.payload.question_id));
                    const all = new Set([...server, ...here]);
                    if (row.server && row.completed_questions < row.server.completed) return { why: 'below server', log, row, counted };
                    const overlap = [...here].filter((q) => server.has(q)).length;  // the limit written in the document
                    if (row.completed_questions > all.size + overlap) return { why: 'too many', log, row, counted, all: [...all] };
                }
                // Everything sent and the newest row here: exactly the server's number.
                queue.forEach((ev) => server.add(ev.payload.question_id));
                const last = C.mergeServerRow(serverRow(), row, counted, failed, [], 'u', now).row;
                if (last.completed_questions !== server.size) return { why: 'not the number of the server', log, last };
            }
            return null;
        }"""
    )
    assert wrong is None


def test_reviewing_a_finished_day_is_not_todays_progress_after_signing_in_again(app):
    for n in range(3):
        app.answer(n)
    app.sync()
    app.page.clock.set_system_time(datetime.now() + timedelta(days=1))
    app.answer(0)
    app.page.route("**/api/sync/push", lambda route: route.abort())
    app.page.evaluate("() => clearPerUserCacheAndState({ clearAuth: true })")
    app.page.evaluate("(token) => signIn(token, { id: 'user-0', username: 'user-0' })", app.token)
    app.page.evaluate(PATH_PAGE, f"/api/subjects/{app.subject}/path")
    row = app.page.evaluate("(id) => FocusDeckDB.get('sessions', id)", app.session)
    assert (row["status"], row.get("studied_on")) == ("completed", None)


def test_reviewing_a_day_finished_offline_yesterday_is_not_todays_progress(app):
    app.page.route("**/api/sync/push", lambda route: route.abort())
    for n in range(3):
        app.answer(n)
    app.page.clock.set_system_time(datetime.now() + timedelta(days=1))
    app.answer(0, free=True)
    app.page.evaluate("() => clearPerUserCacheAndState({ clearAuth: true })")
    app.page.evaluate("(token) => signIn(token, { id: 'user-0', username: 'user-0' })", app.token)
    app.page.evaluate(PATH_PAGE, f"/api/subjects/{app.subject}/path")
    row = app.page.evaluate("(id) => FocusDeckDB.get('sessions', id)", app.session)
    yesterday = datetime.now().date().isoformat()
    assert (row["status"], row["studied_on"]) == ("completed", yesterday)
    assert datetime.fromisoformat(row["completed_at"]).astimezone().date().isoformat() == yesterday


def test_a_late_refusal_does_not_touch_the_cache_of_a_new_sign_in(app):
    """The same user signed in again: the row in the store belongs to the new sign-in."""
    app.answer(0)
    before = app.page.evaluate("""async (id) => {
        const owner = FocusDeckDB.currentOwner();
        const [ev] = await FocusDeckDB.getPendingSyncEvents();
        const row = await FocusDeckDB.get('sessions', id);
        await clearPerUserCacheAndState({ clearAuth: true });
        await signIn('another-token', { id: 'user-0', username: 'user-0' });
        await FocusDeckDB.put('sessions', row);
        await FocusDeckDB.recordSyncFailures([{ event_id: ev.event_id, code: 'DAY_LOCKED', transient: false }], owner);
        return [row, await FocusDeckDB.get('sessions', id)];
    }""", app.session)
    assert before[0] == before[1]


def test_the_pill_is_right_after_signing_in_on_the_form(app):
    for n in range(2):
        app.answer(n)
    app.sync()
    app.page.evaluate("() => { handleLogout(); }")
    app.page.locator("#confirmYes").click()
    expect(app.page.locator("#authModal")).to_be_visible()
    app.page.fill("#authUsernameInput", "user-0")
    app.page.fill("#authPasswordInput", "SuperSecret12345!")
    app.page.click("#authLoginBtn")
    expect(app.page.locator("#topProgress")).to_have_text("2/3")
