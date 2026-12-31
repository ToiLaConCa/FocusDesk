"""CONTRACT C34, with a false clock in the page and in the server: a night, a lesson over midnight, a lid closed for two days."""
import sqlite3
from datetime import datetime, time, timedelta
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright
from test_count_once import ANSWER, SYNC
from test_session_port import _setup

from tests.e2e.isolated_server import IsolatedServer, settle

TONIGHT = datetime.combine(datetime.now().date(), time(23, 50))
# Every number of the day as it stands on the screen: [done today, streak, studied today, last day of the activity, day of the state]
NUMBERS = """() => [document.getElementById('topProgress').textContent, document.getElementById('sidebarStreakCount').textContent,
    document.querySelector('.day-circle.today').dataset.state, state.progress.activity_14d.at(-1).date, state.bootstrap.today]"""
# All that was on the screen at any moment, while the day turns over.
WATCH = """(numbers) => {
    const read = eval(numbers), seen = window.__seen = [];
    const look = () => { const now = JSON.stringify(read()); if (seen.at(-1) !== now) seen.push(now); };
    look();
    new MutationObserver(look).observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true });
}"""


class Desk:
    def __init__(self, srv, page, subject, session, questions):
        self.srv, self.page, self.subject = srv, page, subject
        self.questions = [{**q, "subject_id": subject, "session_id": session} for q in questions]
        self.greetings = []
        page.on("request", lambda r: r.url.endswith("/api/greeting") and self.greetings.append(r.url))

    def go_to(self, when, fire=True):
        """fire: the app is awake and its timers run. Not fire: the lid is closed, nothing runs."""
        now = datetime.fromtimestamp(self.page.evaluate("Date.now()") / 1000)
        self.srv.set_clock(when)
        if fire:
            self.page.clock.fast_forward(int((when - now).total_seconds() * 1000))
        else:
            self.page.clock.set_system_time(when)

    def move_mouse(self):
        self.page.mouse.move(300, 300)
        self.page.mouse.move(340, 320)
        self.page.wait_for_timeout(500)

    def rows(self):
        with sqlite3.connect(Path(self.srv.tmp_dir) / "moodlearn.db") as conn:
            return conn.execute("SELECT r.question_id, a.local_date FROM activity_log a JOIN review_log r USING (event_id, user_id) ORDER BY 2, 1").fetchall()


@pytest.fixture
def desk():
    with IsolatedServer(shifted=True) as srv, sync_playwright() as p:
        srv.set_clock(TONIGHT)
        token, subject, session, questions, _, _ = _setup(srv, 3)
        with sqlite3.connect(Path(srv.tmp_dir) / "moodlearn.db") as conn:
            conn.execute("DELETE FROM mood_logs")
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800}, service_workers="block")
        page = context.new_page()
        page.clock.install(time=TONIGHT)
        page.goto(f"{srv.url}/api/health")
        page.evaluate("""([t]) => { localStorage.setItem('auth_token', t); localStorage.setItem('auth_user', JSON.stringify({ id: 'user-0', username: 'user-0' })); }""", [token])
        made = Desk(srv, page, subject, session, questions)
        with settle(page):
            page.goto(srv.url, wait_until="load")
        expect(page.locator("#moodModal")).to_be_visible()  # the first opening of this day
        page.keyboard.press("Escape")
        expect(page.locator("#moodModal")).to_be_hidden()
        page.evaluate(SYNC)
        yield made
        context.close()
        browser.close()


def day(n):
    return (TONIGHT.date() + timedelta(days=n)).isoformat()


def test_left_open_over_night(desk):
    page = desk.page
    page.evaluate(ANSWER, [desk.questions[0], True, False, False])
    page.evaluate(SYNC)
    page.evaluate("() => refreshAll()")
    before = ["1/3", "1", "studied", day(0), day(0)]
    assert page.evaluate(NUMBERS) == before
    asked = len(desk.greetings)
    page.evaluate(WATCH, NUMBERS)
    desk.go_to(TONIGHT + timedelta(minutes=30))
    expect(page.locator("#topProgress")).to_have_text("0/2", timeout=5000)
    after = ["0/2", "1", "today", day(1), day(1)]
    assert page.evaluate(NUMBERS) == after
    page.wait_for_timeout(400)
    assert [eval(s.replace("null", "None")) for s in page.evaluate("window.__seen")] == [before, after], "every number changes at the same moment"
    assert len(desk.greetings) == asked and page.locator("#moodModal").is_hidden(), "a clock alone greets nobody"
    desk.go_to(TONIGHT + timedelta(hours=8))
    desk.move_mouse()
    expect(page.locator("#moodModal")).to_be_visible()
    page.keyboard.press("Escape")
    for _ in range(2):  # neither the mouse nor an opening of the app brings it again
        desk.move_mouse()
        assert page.locator("#moodModal").is_hidden()
        with settle(page):
            page.reload(wait_until="load")
        page.wait_for_function("() => state.bootstrap !== null")
    desk.move_mouse()
    assert page.locator("#moodModal").is_hidden()


def test_a_lesson_over_midnight(desk):
    """Each answer belongs to the day it was given on, once; the greeting waits for the end of the lesson."""
    page = desk.page
    page.evaluate("(id) => launchDaySession(id, 0, 'quiz')", desk.subject)
    order = []
    for n in range(3):
        expect(page.locator("#arenaCounter")).to_have_text(f"Câu {n + 1}/3")
        q = page.evaluate("() => { const q = StudySession.currentEntry(state.arena).question; return [q.id, q.correct_index]; }")
        order.append(q[0])
        page.evaluate("(i) => { FocusDeckDB.setAskConfidence(false, FocusDeskSession.snapshot().owner); return submitQuizChoice(i, null); }", q[1])
        page.wait_for_function("() => StudySession.currentEntry(state.arena).state === 'answered'")
        if n == 0:
            desk.go_to(TONIGHT + timedelta(minutes=20))
            page.wait_for_function("(d) => state.bootstrap.today === d", arg=day(1))
        desk.move_mouse()
        assert page.locator("#moodModal").is_hidden() and page.locator("#studyModal").is_visible()
        page.evaluate("() => nextArenaQuestion()") if n < 2 else None
    page.evaluate(SYNC)
    page.evaluate(SYNC)
    assert desk.rows() == sorted([(order[0], day(0)), (order[1], day(1)), (order[2], day(1))], key=lambda r: (r[1], r[0]))
    with sqlite3.connect(Path(desk.srv.tmp_dir) / "moodlearn.db") as conn:
        assert conn.execute("SELECT COUNT(*) FROM activity_log").fetchone() == (3,)
    page.evaluate("() => closeModal('studyModal')")
    desk.move_mouse()
    expect(page.locator("#moodModal")).to_be_visible()
    page.keyboard.press("Escape")
    page.evaluate("() => refreshAll()")
    assert page.evaluate(NUMBERS)[:3] == ["2/2", "2", "studied"], "the answer of yesterday is not one of today"
    page.reload(wait_until="load")
    page.wait_for_function("() => state.bootstrap !== null")
    assert page.evaluate(NUMBERS)[:3] == ["2/2", "2", "studied"]


def test_the_lid_closed_for_two_days(desk):
    page = desk.page
    page.evaluate(ANSWER, [desk.questions[0], True, False, False])
    page.evaluate(SYNC)
    page.evaluate("() => refreshAll()")
    desk.go_to(TONIGHT + timedelta(days=2, hours=-10), fire=False)
    page.evaluate("() => window.dispatchEvent(new Event('focus'))")
    expect(page.locator("#moodModal")).to_be_visible()
    assert page.evaluate(NUMBERS) == ["0/2", "0", "today", day(2), day(2)], "a day was missed: the streak is gone"
    page.keyboard.press("Escape")
    desk.move_mouse()
    assert page.locator("#moodModal").is_hidden()


@pytest.mark.parametrize("busy", ["typing", "uploading"])
def test_the_greeting_waits_for_someone_who_is_at_work(desk, busy):
    page = desk.page
    if busy == "typing":
        page.locator("#subjectSearchInput").fill("sinh")
    else:
        page.evaluate("() => { FocusDeskSession.waitedFor(new Promise((r) => { window.__sent = r; })); }")
    desk.go_to(TONIGHT + timedelta(minutes=30))
    desk.move_mouse()
    page.wait_for_function("(d) => state.bootstrap.today === d", arg=day(1))
    desk.move_mouse()
    assert page.locator("#moodModal").is_hidden()
    page.evaluate("() => { document.activeElement.blur(); window.__sent?.(); }")
    desk.move_mouse()
    expect(page.locator("#moodModal")).to_be_visible()


def test_someone_who_goes_on_using_the_app_over_midnight_is_not_interrupted(desk):
    page = desk.page
    desk.go_to(TONIGHT + timedelta(minutes=9, seconds=55))
    desk.move_mouse()
    desk.go_to(TONIGHT + timedelta(minutes=10, seconds=40))
    for _ in range(3):
        desk.move_mouse()
    page.wait_for_function("(d) => state.bootstrap.today === d", arg=day(1))
    desk.move_mouse()
    assert page.locator("#moodModal").is_hidden()
    desk.go_to(TONIGHT + timedelta(minutes=20))
    desk.move_mouse()
    expect(page.locator("#moodModal")).to_be_visible()


@pytest.mark.parametrize("close", ["Escape", "✕", "outside"])
def test_a_mood_dialog_closed_without_a_mood_opens_no_lesson_later(desk, close):
    page = desk.page
    page.evaluate("(id) => startSubjectStudyFlow(id)", desk.subject)
    expect(page.locator("#moodModal")).to_be_visible()
    if close == "Escape":
        page.keyboard.press("Escape")
    elif close == "✕":
        page.click("#moodModal [aria-label='Đóng']")
    else:
        page.mouse.click(5, 5)
    expect(page.locator("#moodModal")).to_be_hidden()
    page.evaluate("() => selectMood('normal')")
    page.clock.run_for(2000)
    assert page.locator("#studyModal").is_hidden()


def test_a_greeting_that_arrives_while_a_lesson_opens_waits_for_its_end(desk):
    page = desk.page
    held = []
    page.route("**/sessions/start", lambda route: held.append(route))
    desk.go_to(TONIGHT + timedelta(minutes=30))
    page.wait_for_function("(d) => state.bootstrap.today === d", arg=day(1))
    page.evaluate("(id) => { launchDaySession(id, 0, 'quiz'); }", desk.subject)
    page.wait_for_timeout(300)
    desk.move_mouse()
    assert held and page.locator("#moodModal").is_hidden()
    held[0].continue_()
    expect(page.locator("#studyModal")).to_be_visible()
    desk.move_mouse()
    assert page.locator("#moodModal").is_hidden()
    page.evaluate("() => closeModal('studyModal')")
    desk.move_mouse()
    expect(page.locator("#moodModal")).to_be_visible()


def test_a_new_account_is_not_asked_while_it_makes_its_first_subject():
    """The greeting of the first day belongs to the moment of signing up, when there is nothing to study yet."""
    with IsolatedServer() as srv, sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.goto(srv.url, wait_until="networkidle")
        page.click("#authSetupLink")
        page.fill("#authSetupUsernameInput", "user-0")
        for field in ("Password", "Confirm"):
            page.fill(f"#authSetup{field}Input", "SuperSecret12345!")
        with page.expect_response("**/api/greeting"):
            page.click("#authSetupBtn")
        page.evaluate("""async () => {
            await api('/api/subjects', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: 'Sinh' }) });
            await refreshAll();
        }""")
        page.wait_for_function("() => state.subjects.length === 1")  # A newer refresh may still be on its way.
        for x in (300, 340, 380):
            page.mouse.move(x, 300)
            page.wait_for_timeout(200)
        assert page.locator("#moodModal").is_hidden()
        browser.close()
