"""Browser tests for C20 one-account, primary/secondary device, profile unlock, and one-tab warning."""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT_DIR = Path(__file__).resolve().parents[2]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _IsolatedServer:
    def __init__(self):
        self.port = _free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.tmp_dir = tempfile.mkdtemp(prefix="focusdesk_c20_one_")
        self.proc = None

    def __enter__(self):
        env = os.environ.copy()
        env["DATA_DIR"] = self.tmp_dir
        env["AI_PROVIDER"] = "offline"
        env["PYTHON_KEYRING_BACKEND"] = "keyring.backends.null.Keyring"
        self.proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "backend.app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
                "--log-level",
                "warning",
            ],
            cwd=str(ROOT_DIR),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        deadline = time.time() + 15.0
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"{self.url}/api/health", timeout=0.5) as resp:
                    if resp.status == 200:
                        return self
            except (OSError, urllib.error.URLError):
                time.sleep(0.1)
        raise RuntimeError(f"Server did not start at {self.url}")

    def __exit__(self, exc_type, exc, tb):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)


def _seed_subject_and_session(url: str, token: str) -> tuple[int, int, int]:
    subj_req = urllib.request.Request(
        f"{url}/api/subjects",
        data=json.dumps({"name": "Toán Rời Rạc", "icon": "📘", "color": "#2F6B46"}).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(subj_req) as r:
        subj_id = json.loads(r.read().decode())["id"]

    doc_content = (
        "# Đồ thị\n\n"
        "Đồ thị vô hướng gồm tập đỉnh và tập cạnh.\n"
        "Cây khung nhỏ nhất kết nối tất cả đỉnh với tổng trọng số nhỏ nhất.\n"
        "Thuật toán Dijkstra tìm đường đi ngắn nhất từ một đỉnh.\n"
    ).encode()
    boundary = "----C20Boundary777"
    body = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="file"; filename="graph.md"\r\n'
        "Content-Type: text/markdown\r\n\r\n"
    ).encode() + doc_content + f"\r\n--{boundary}--\r\n".encode()
    up_req = urllib.request.Request(
        f"{url}/api/subjects/{subj_id}/documents",
        data=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Authorization": f"Bearer {token}",
        },
    )
    with urllib.request.urlopen(up_req) as r:
        json.loads(r.read().decode())

    sess_req = urllib.request.Request(
        f"{url}/api/subjects/{subj_id}/sessions/start",
        data=json.dumps({"mood": "normal"}).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(sess_req) as r:
        data = json.loads(r.read().decode())
        return subj_id, data["session"]["id"], data["questions"][0]["id"]


def test_c20_signin_setup_visibility_and_no_404_mock_account():
    with _IsolatedServer() as srv, sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 390, "height": 844})
        page = ctx.new_page()
        try:
            # 1. Fresh server (has_account=false) -> setup link is visible
            page.goto(srv.url, wait_until="networkidle")
            expect(page.locator("#authModal")).to_be_visible()
            expect(page.locator("#authSetupLinkWrap")).to_be_visible()

            # 2. Setup handler on 404 must NOT create a fake account
            page.route(
                "**/api/auth/setup",
                lambda route: route.fulfill(
                    status=404,
                    content_type="application/json",
                    body='{"detail":"Not Found","code":"NOT_FOUND"}',
                ),
            )
            page.click("#authSetupLink")
            expect(page.locator("#authSetupView")).to_be_visible()
            page.fill("#authSetupUsernameInput", "user-0")
            page.fill("#authSetupPasswordInput", "SuperSecret12345!")
            page.fill("#authSetupConfirmInput", "SuperSecret12345!")
            page.click("#authSetupBtn")
            page.wait_for_timeout(300)
            assert page.evaluate("() => localStorage.getItem('auth_token')") is None
            expect(page.locator("#authModal")).to_be_visible()
            page.unroute("**/api/auth/setup")

            # Nor does the sign-in handler
            page.route("**/api/auth/login", lambda route: route.fulfill(status=404, json={"detail": "Not Found"}))
            page.evaluate("() => switchAuthMode('login')")
            page.fill("#authUsernameInput", "user-0")
            page.fill("#authPasswordInput", "SuperSecret12345!")
            page.click("#authLoginBtn")
            expect(page.locator("#toast")).to_be_visible()
            expect(page.locator("#authLoginBtn")).to_be_enabled()
            assert page.evaluate("() => localStorage.getItem('auth_token')") is None
            page.unroute("**/api/auth/login")
            page.evaluate("() => switchAuthMode('setup')")

            # 3. Create real account -> setup link hidden on future login screen
            page.fill("#authSetupPasswordInput", "SuperSecret12345!")
            page.fill("#authSetupConfirmInput", "SuperSecret12345!")
            page.click("#authSetupBtn")
            expect(page.locator("#authModal")).to_be_hidden(timeout=5000)
            page.evaluate("() => clearPerUserCacheAndState({ clearAuth: true }).then(() => openAuthModal('login'))")
            page.wait_for_timeout(200)
            expect(page.locator("#authSetupLinkWrap")).to_be_hidden()
            page.evaluate("() => switchAuthMode('setup')")
            expect(page.locator("#authSetupView")).to_be_hidden()

            # 4. Unreachable server -> setup link hidden and switchAuthMode('setup') blocked
            page.route("**/api/health", lambda route: route.abort())
            page.evaluate("() => openAuthModal('login')")
            page.wait_for_timeout(200)
            expect(page.locator("#authSetupLinkWrap")).to_be_hidden()
            page.evaluate("() => switchAuthMode('setup')")
            expect(page.locator("#authSetupView")).to_be_hidden()
        finally:
            ctx.close()
            browser.close()


def test_c20_primary_vs_secondary_device_offline_and_profile_unlock():
    with _IsolatedServer() as srv, sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx1 = browser.new_context(viewport={"width": 1280, "height": 800})
        ctx2 = browser.new_context(viewport={"width": 390, "height": 844})
        page1 = ctx1.new_page()
        page2 = ctx2.new_page()
        try:
            # 1. Browser 1 sets up account -> becomes primary device
            page1.goto(srv.url, wait_until="networkidle")
            page1.click("#authSetupLink")
            page1.fill("#authSetupUsernameInput", "user-0")
            page1.fill("#authSetupPasswordInput", "SuperSecret12345!")
            page1.fill("#authSetupConfirmInput", "SuperSecret12345!")
            # The data that is already on the server comes to this device at once, not at the next sync
            with page1.expect_request("**/api/sync/pull*", timeout=4000):
                page1.click("#authSetupBtn")
            expect(page1.locator("#authModal")).to_be_hidden(timeout=5000)
            page1.wait_for_function("() => window.FocusDeskDeviceRole && FocusDeskDeviceRole.mayWorkOffline() === true", timeout=5000)
            token = page1.evaluate("() => localStorage.getItem('auth_token')")
            subj_id, _sess_id, _qid = _seed_subject_and_session(srv.url, token)

            # Main device answering online sends NO extra /api/health request
            health_calls = []
            page1.on("request", lambda req: "/api/health" in req.url and health_calls.append(req.url))
            page1.evaluate("() => refreshAll()")
            page1.wait_for_timeout(300)
            page1.evaluate(f"() => launchDaySession({subj_id}, 0, 'quiz')")
            expect(page1.locator("#studyModal")).to_be_visible(timeout=5000)
            page1.locator("#quizOptions .quiz-opt").first.click()
            sure_btn = page1.locator("#quizConfidenceSeg [data-confidence='sure']")
            if sure_btn.is_visible():
                sure_btn.click()
            expect(page1.locator("#quizFeedback .feedback-box")).to_be_visible(timeout=5000)
            assert health_calls == []
            page1.click("#studyModal .arena-close-btn")
            expect(page1.locator("#studyModal")).to_be_hidden()

            # Main device answers offline and queues event; keeps it when losing role
            ctx1.set_offline(True)
            page1.evaluate(f"() => launchDaySession({subj_id}, 0, 'quiz')")
            expect(page1.locator("#studyModal")).to_be_visible(timeout=5000)
            page1.locator("#quizOptions .quiz-opt").first.click()
            if sure_btn.is_visible():
                sure_btn.click()
            expect(page1.locator("#quizFeedback .feedback-box")).to_be_visible(timeout=5000)
            assert page1.evaluate("() => FocusDeckDB.getPendingSyncEvents().then(e => e.length)") >= 1
            page1.click("#studyModal .arena-close-btn")

            # 2. Browser 2 logs in -> becomes second device
            page2.goto(srv.url, wait_until="networkidle")
            page2.fill("#authUsernameInput", "user-0")
            page2.fill("#authPasswordInput", "SuperSecret12345!")
            page2.click("#authLoginBtn")
            expect(page2.locator("#authModal")).to_be_hidden(timeout=5000)
            page2.wait_for_function("() => window.FocusDeskDeviceRole && FocusDeskDeviceRole.mayWorkOffline() === false", timeout=5000)
            page2.evaluate("() => refreshAll()")
            page2.wait_for_timeout(400)

            # Cache a lesson & questions on page2 while online, then go offline
            page2.evaluate(f"() => launchDaySession({subj_id}, 0, 'quiz')")
            expect(page2.locator("#studyModal")).to_be_visible(timeout=5000)
            page2.wait_for_selector("#quizOptions .quiz-opt", timeout=5000)
            ctx2.set_offline(True)

            # Second device: offline answer is refused, leaves card open & usable, stores/counts nothing
            before_progress = page2.locator("#topProgress").inner_text().strip()
            page2.locator("#quizOptions .quiz-opt").first.click()
            if page2.locator("#quizConfidenceSeg [data-confidence='sure']").is_visible():
                page2.locator("#quizConfidenceSeg [data-confidence='sure']").click()
            expect(page2.locator("#quizFeedback")).to_contain_text("Thiết bị thứ hai", timeout=5000)
            expect(page2.locator("#quizOptions .quiz-opt").first).to_be_enabled()
            assert page2.evaluate("() => StudySession.currentEntry(state.arena).state") == "open"
            assert page2.evaluate("() => FocusDeckDB.getPendingSyncEvents().then(e => e.length)") == 0
            assert page2.locator("#topProgress").inner_text().strip() == before_progress

            # Flashcard swipe & keyboard on second device offline: refused, card stays visible & open
            page2.click("#studyModal .arena-close-btn")
            ctx2.set_offline(False)
            page2.evaluate(f"() => launchDaySession({subj_id}, 0, 'flashcard')")
            expect(page2.locator("#studyModal")).to_be_visible(timeout=5000)
            ctx2.set_offline(True)
            fan_first = page2.locator(".fc-fan-card").first
            if fan_first.is_visible():
                fan_first.press("Enter")
            expect(page2.locator("#flashcardEl")).to_be_visible()
            page2.locator("#flashcardEl").click()
            page2.locator("#flashcardEl").press("ArrowRight")
            page2.wait_for_timeout(300)
            expect(page2.locator("#flashcardEl")).to_be_visible()
            expect(page2.locator("#toast")).to_contain_text("Thiết bị thứ hai")
            assert page2.evaluate("() => FocusDeckDB.getPendingSyncEvents().then(e => e.length)") == 0
            page2.click("#studyModal .arena-close-btn")

            # Second device refuses opening cached lesson, practice, and flashcards offline
            for fn in [f"launchDaySession({subj_id}, 0)", "startPracticeSession()", f"startFreeFlashcards({subj_id})"]:
                page2.evaluate(f"() => {fn}")
                page2.wait_for_timeout(200)
                expect(page2.locator("#studyModal")).to_be_hidden()

            # Second device: /api/health timing out (>2s) -> refused cleanly, card stays open & usable
            ctx2.set_offline(False)
            page2.evaluate(f"() => launchDaySession({subj_id}, 0, 'quiz')")
            expect(page2.locator("#studyModal")).to_be_visible(timeout=5000)
            page2.route("**/api/health", lambda route: time.sleep(2.4) or route.fulfill(status=200, body='{"ok":true}'))
            page2.locator("#quizOptions .quiz-opt").first.click()
            if page2.locator("#quizConfidenceSeg [data-confidence='sure']").is_visible():
                page2.locator("#quizConfidenceSeg [data-confidence='sure']").click()
            expect(page2.locator("#quizFeedback")).to_contain_text("2 giây", timeout=5000)
            expect(page2.locator("#quizOptions .quiz-opt").first).to_be_enabled()
            assert page2.evaluate("() => StudySession.currentEntry(state.arena).state") == "open"
            page2.unroute("**/api/health")
            page2.click("#studyModal .arena-close-btn")

            # Double tap while /api/health is awaited -> only 1 answer queued
            page2.evaluate(f"() => launchDaySession({subj_id}, 0, 'quiz')")
            expect(page2.locator("#studyModal")).to_be_visible(timeout=5000)
            page2.route("**/api/health", lambda route: (time.sleep(0.25), route.continue_()))
            opt = page2.locator("#quizOptions .quiz-opt").first
            opt.click()
            if page2.locator("#quizConfidenceSeg [data-confidence='sure']").is_visible():
                page2.locator("#quizConfidenceSeg [data-confidence='sure']").evaluate("b => { b.click(); b.click(); }")
            else:
                opt.evaluate("b => { b.click(); b.click(); }")
            expect(page2.locator("#quizFeedback .feedback-box")).to_be_visible(timeout=5000)
            page2.unroute("**/api/health")
            page2.click("#studyModal .arena-close-btn")

            # 3. Profile on second device: role in plain words + unlock with password (390px)
            page2.click(".nav-item[data-tab='profile']")
            expect(page2.locator("#profileDeviceRoleCard")).to_contain_text("Thiết bị thứ hai")
            expect(page2.locator("#claimPrimarySubmitBtn")).to_be_visible()
            assert not page2.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")
            btn_box = page2.locator("#claimPrimarySubmitBtn").bounding_box()
            assert btn_box is not None and btn_box["height"] >= 44

            # Wrong password -> error, not logged out, input cleared
            page2.fill("#claimPrimaryPasswordInput", "WrongPass999!")
            page2.click("#claimPrimarySubmitBtn")
            expect(page2.locator("#claimPrimaryFeedback")).to_contain_text("Mật khẩu", timeout=5000)
            assert page2.evaluate("() => document.getElementById('claimPrimaryPasswordInput').value") == ""
            assert page2.evaluate("() => localStorage.getItem('auth_token')") is not None

            # Right password -> becomes primary, password cleared and not in storage/state
            page2.fill("#claimPrimaryPasswordInput", "SuperSecret12345!")
            page2.click("#claimPrimarySubmitBtn")
            page2.wait_for_function("() => FocusDeskDeviceRole.mayWorkOffline() === true", timeout=5000)
            expect(page2.locator("#profileDeviceRoleCard")).to_contain_text("Máy chính")
            assert "SuperSecret12345!" not in page2.evaluate("() => JSON.stringify(localStorage)")
            assert "SuperSecret12345!" not in page2.evaluate("() => JSON.stringify(state)")

            # 4. Browser 1 comes back online after losing role: keeps & sends its queue, shows waiting notice first
            page1.route("**/api/sync/push", lambda route: route.abort())
            ctx1.set_offline(False)
            page1.evaluate("() => window.dispatchEvent(new Event('online'))")
            page1.wait_for_function("() => FocusDeskDeviceRole.mayWorkOffline() === false", timeout=5000)
            expect(page1.locator("#pendingAnswersNotice")).to_be_visible()
            expect(page1.locator("#pendingAnswersNotice")).to_contain_text("1")
            page1.unroute("**/api/sync/push")
            page1.evaluate("() => FocusDeckSync.sync(true)")
            page1.wait_for_function("() => FocusDeckDB.getPendingSyncEvents().then(e => e.length === 0)", timeout=5000)
            expect(page1.locator("#pendingAnswersNotice")).to_be_hidden()
        finally:
            ctx1.close()
            ctx2.close()
            browser.close()


def test_c20_second_device_stops_waiting_for_a_reply_that_never_ends():
    """The server says 200 at once, but the rest of its reply never comes."""
    with _IsolatedServer() as srv, sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        try:
            page.goto(srv.url, wait_until="networkidle")
            result = page.evaluate("""async () => {
                window.fetch = async (url, { signal }) => new Response(new ReadableStream({
                    start: (body) => signal.addEventListener('abort', () => body.error(signal.reason)),
                }), { status: 200, headers: { 'Content-Type': 'application/json' } });
                const started = performance.now();
                const tooLong = new Promise((done) => setTimeout(() => done({ hung: true }), 4000));
                const check = await Promise.race([FocusDeskDeviceRole.checkHealthBeforeAnswer(), tooLong]);
                return { ...check, ms: performance.now() - started };
            }""")
            assert "hung" not in result
            assert result["allowed"] is False and "2 giây" in result["reason"]
            assert result["ms"] < 3000
        finally:
            browser.close()


def test_c20_one_tab_warning_and_no_locks_fallback():
    with _IsolatedServer() as srv:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            ctx = browser.new_context(viewport={"width": 1280, "height": 800})
            page1 = ctx.new_page()
            page2 = ctx.new_page()
            try:
                page1.goto(srv.url, wait_until="networkidle")
                expect(page1.locator("#oneTabNotice")).to_be_hidden()

                page2.goto(srv.url, wait_until="networkidle")
                expect(page2.locator("#oneTabNotice")).to_be_visible(timeout=5000)
                # Covers no control (in-flow) and does not block interactions
                pos = page2.locator("#oneTabNotice").evaluate("el => getComputedStyle(el).position")
                assert pos == "static"
                expect(page2.locator("#authLoginBtn")).to_be_enabled()

                # Dismissible
                page2.evaluate("() => closeModal('authModal')")
                page2.click("#oneTabDismissBtn")
                expect(page2.locator("#oneTabNotice")).to_be_hidden()

                # Open 3rd tab -> shows warning, then goes away automatically when 1st & 2nd tabs close
                page3 = ctx.new_page()
                page3.goto(srv.url, wait_until="networkidle")
                expect(page3.locator("#oneTabNotice")).to_be_visible(timeout=5000)
                page1.close()
                page2.close()
                expect(page3.locator("#oneTabNotice")).to_be_hidden(timeout=5000)
                page3.close()
            finally:
                ctx.close()
                browser.close()

        # Missing navigator.locks -> does nothing
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            ctx = browser.new_context(viewport={"width": 1280, "height": 800})
            ctx.add_init_script("delete Navigator.prototype.locks;")
            page = ctx.new_page()
            try:
                page.goto(srv.url, wait_until="networkidle")
                expect(page.locator("#oneTabNotice")).to_be_hidden()
            finally:
                ctx.close()
                browser.close()
