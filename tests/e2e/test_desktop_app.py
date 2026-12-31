"""CONTRACT C31 in the browser: the window asks only for a name, and the server alone remembers."""

import re
from contextlib import contextmanager

from material import material
from playwright.sync_api import expect, sync_playwright
from test_desktop_mode import _server

SPEAKS_OF_LOGIN = re.compile(r"đăng nhập|đăng xuất|mật khẩu|lời mời|thiết bị|đồng bộ|ngoại tuyến|máy chủ|offline", re.I)


@contextmanager
def _start(home, size=(1280, 655), film=False, **options):
    """One start of the app: a new port and a browser that knows nothing. Without the film it begins where the film ends."""
    with _server(home) as call, sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": size[0], "height": size[1]}, **options)
        if not film:
            context.add_init_script("sessionStorage.setItem('film', 'seen')")
        page = context.new_page()
        asked, errors = [], []
        context.on("request", lambda request: asked.append(request.url))
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"http://127.0.0.1:{call.port}/", wait_until="networkidle")
        try:
            yield page, call
            assert errors == []
            assert [url for url in asked if not url.startswith((f"http://127.0.0.1:{call.port}/", "data:", "blob:"))] == []
            if not page.is_closed():
                assert page.evaluate("async () => (await navigator.serviceWorker.getRegistrations()).length") == 0
        finally:
            context.close()
            browser.close()


def _say_the_name(page, name="Cá"):
    """A name and no PIN, asked of the server; the page loaded again goes straight in. The way through the film is in test_opening.py."""
    page.evaluate("""async (name) => {
        const post = (path, body = {}) => fetch(`/api/desktop/${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
        await post('name', { name });
        await post('pin/skip');
        setTimeout(() => location.reload());  // after the answer to this call, which the new page would cut off
    }""", name)
    page.wait_for_function("() => localStorage.getItem('auth_user') && typeof state !== 'undefined' && state.bootstrap && !document.querySelector('body > .desk-host')")


def _a_subject_with_questions(page):
    page.evaluate("""async (text) => {
        const subject = await api('/api/subjects', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: 'Sinh' }) });
        const form = new FormData();
        form.append('file', new File([text], 'a.txt'));
        await api(`/api/subjects/${subject.id}/documents`, { method: 'POST', body: form });
        await refreshAll();
    }""", material().read_text(encoding="utf-8"))
    page.wait_for_function("async () => (await api(`/api/subjects/${state.subjects[0].id}/questions`)).total > 0")


def _open_a_lesson(page):
    page.evaluate("async () => { await refreshAll(); await launchDaySession(state.subjects[0].id, undefined, 'quiz'); }")
    expect(page.locator("#quizQuestion")).to_be_visible()


def _dont_know_or_forgot(page):
    if page.locator("#quizRevealBtn").count():
        page.locator("#quizRevealBtn").click()
        page.locator(".quiz-grades button").first.click()
    else:
        page.locator("#quizDontKnowBtn").click()


def test_nothing_in_the_app_speaks_of_logging_in(tmp_path):
    home = tmp_path / "du-lieu"
    with _start(home) as (page, _):
        _say_the_name(page)
        page.evaluate("() => selectMood('tired')")
        page.wait_for_function("async () => (await api('/api/bootstrap')).today_mood === 'tired'")
    with _start(home) as (page, _):
        page.wait_for_function("() => state.bootstrap && state.today_mood === 'tired'")
        assert page.locator(".modal-backdrop:not(.hidden)").count() == 0
        shown = []
        for tab in ("home", "path", "notes", "profile"):
            page.evaluate("(tab) => switchTab(tab)", tab)
            page.wait_for_timeout(400)
            shown += page.locator("body").inner_text().splitlines()
        page.evaluate("() => { switchTab('home'); openAccountModal(); }")
        expect(page.locator("#ten")).to_have_text("Cá")
        corner = "() => document.querySelector('#corner > div').shadowRoot.textContent"
        shown += page.evaluate(corner).splitlines()
        for sheet in ("hoc", "amthanh", "tam", "gioithieu", "anh", "pin", "saoluu"):
            page.evaluate("(sheet) => FocusDeskProfilePage.paper(sheet)", sheet)
            shown += page.locator("#giay").inner_text().splitlines()
        assert [line for line in shown if SPEAKS_OF_LOGIN.search(line)] == []


def test_an_answer_is_there_at_the_next_start_when_the_window_closes_at_once(tmp_path):
    home = tmp_path / "du-lieu"
    with _start(home) as (page, _):
        _say_the_name(page)
        _a_subject_with_questions(page)
        _open_a_lesson(page)
        _dont_know_or_forgot(page)
        expect(page.locator(".feedback-box h3")).to_be_visible()
        page.close()
    with _start(home) as (page, call):
        assert call("GET", "/api/bootstrap")[1]["studied_today_count"] == 1
        assert page.evaluate("async () => (await FocusDeckDB.getPendingSyncEvents()).length") == 0


def test_an_answer_is_done_only_when_the_server_says_so(tmp_path):
    with _start(tmp_path / "du-lieu") as (page, call):
        _say_the_name(page)
        _a_subject_with_questions(page)
        _open_a_lesson(page)
        sent = []

        def refuse(route):
            sent.append([event["event_id"] for event in route.request.post_data_json["events"]])
            route.fulfill(status=500, json={"detail": "hỏng", "code": "INTERNAL_ERROR"})

        page.route("**/api/sync/push", refuse)
        _dont_know_or_forgot(page)
        expect(page.locator("#toast")).to_contain_text("Máy chưa lưu được câu trả lời này.")
        expect(page.locator(".feedback-box")).to_have_count(0)
        assert call("GET", "/api/bootstrap")[1]["studied_today_count"] == 0
        page.unroute("**/api/sync/push")
        page.locator("#toastActionBtn").click()
        expect(page.locator(".feedback-box h3")).to_be_visible()
        assert call("GET", "/api/bootstrap")[1]["studied_today_count"] == 1
        assert len(sent) >= 2 and len({tuple(events) for events in sent}) == 1  # always the same event_id


def test_a_note_and_a_file_that_did_not_arrive_are_not_called_saved(tmp_path):
    with _start(tmp_path / "du-lieu") as (page, call):
        _say_the_name(page)
        _a_subject_with_questions(page)
        page.evaluate("() => switchTab('notes')")
        page.evaluate("() => openNoteModal()")
        page.locator("#noteTitleInput").fill("Máu")
        page.locator("#noteContentInput").fill("Hồng cầu")
        ids = []

        def lose(route):  # the server stores it, the answer is lost
            ids.append(route.request.post_data_json["client_id"])
            route.fetch()
            route.abort()

        page.route("**/api/notes", lambda route: lose(route) if route.request.method == "POST" else route.continue_())
        page.locator("#noteModal button[type=submit]").click()
        expect(page.locator("#toast")).to_contain_text("Chưa lưu được ghi chú")
        expect(page.locator("#noteTitleInput")).to_have_value("Máu")
        page.unroute("**/api/notes")
        page.locator("#noteModal button[type=submit]").click()
        expect(page.locator("#noteModal")).to_be_hidden()
        assert [note["client_id"] for note in call("GET", "/api/notes")[1]] == ids

        page.route("**/api/uploads", lambda route: route.abort())
        page.evaluate("() => openSubjectDetail(state.subjects[0].id)")
        page.locator("#detailFileUpload").set_input_files({"name": "b.txt", "mimeType": "text/plain", "buffer": b"abc"})
        expect(page.locator("#toast")).not_to_contain_text("hàng chờ")
        expect(page.locator("#uploadDocBtn")).to_be_enabled()
        assert page.evaluate("async () => (await FocusDeckDB.getAll('upload_queue')).length") == 0


def test_it_works_with_the_network_switched_off(tmp_path):
    with _start(tmp_path / "du-lieu") as (page, _):
        page.evaluate("() => window.dispatchEvent(new Event('offline'))")
        assert page.evaluate("() => navigator.onLine") is True
        _say_the_name(page, "Không mạng")
        assert page.evaluate("() => state.authUser.username") == "Không mạng"
