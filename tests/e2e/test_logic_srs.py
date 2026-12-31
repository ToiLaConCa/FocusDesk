"""Server-owned review schedules, local answer timestamps and offline app shell."""

import json
import re
import urllib.error
import urllib.request
from pathlib import Path

from conftest import answer_quiz
from playwright.sync_api import sync_playwright

ROOT_DIR = Path(__file__).resolve().parents[2]
PLACEHOLDER_JS_PATH = ROOT_DIR / "frontend" / "js" / "placeholder-ui.js"
APP_JS_PATH = ROOT_DIR / "frontend" / "js" / "app.js"
SYNC_JS_PATH = ROOT_DIR / "frontend" / "js" / "sync.js"
SW_JS_PATH = ROOT_DIR / "frontend" / "sw.js"


def _get_auth_token(server_url: str) -> str:
    payload = json.dumps({
        "username": "user-0",
        "password": "SuperSecret12345!",
        "device_name": "LogicSrsTestDevice",
    }).encode("utf-8")
    last_err: Exception | None = None
    for path in ("/api/auth/setup", "/api/auth/login"):
        req = urllib.request.Request(
            f"{server_url}{path}",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req) as resp:
                return json.loads(resp.read().decode())["token"]
        except (urllib.error.HTTPError, urllib.error.URLError) as exc:
            last_err = exc
    raise RuntimeError("Could not authenticate user-0") from last_err


def test_app_and_sync_have_no_formula_copy() -> None:
    app_src = APP_JS_PATH.read_text(encoding="utf-8")
    sync_src = SYNC_JS_PATH.read_text(encoding="utf-8")
    assert "calculateClientSM2" not in app_src
    assert "calculateClientSM2" not in sync_src
    assert "0.08 + (5 -" not in app_src
    assert "0.08 + (5 -" not in sync_src


def test_placeholder_is_precached() -> None:
    assert PLACEHOLDER_JS_PATH.is_file(), "frontend/js/placeholder-ui.js must exist"
    sw_src = SW_JS_PATH.read_text(encoding="utf-8")
    assert '"/js/placeholder-ui.js"' in sw_src
    m = re.search(r'const\s+CACHE_NAME\s*=\s*["\']focusdeck-v(\d+)["\']\s*;', sw_src)
    assert m and int(m.group(1)) >= 4, f"sw.js CACHE_NAME must be bumped >= focusdeck-v4, got: {m and m.group(0)}"


def test_answer_event_sends_local_time_keeps_server_schedule_and_loads_offline(live_server: str) -> None:
    token = _get_auth_token(live_server)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(timezone_id="Asia/Ho_Chi_Minh")
        page = ctx.new_page()
        page_errors = []
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        try:
            page.goto(f"{live_server}/api/health")
            page.evaluate(f"""() => {{
                localStorage.setItem('auth_token', '{token}');
                localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
                localStorage.setItem('today_mood', 'normal');
            }}""")
            page.goto(live_server, wait_until="networkidle")
            page.evaluate("if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }")

            # Wait for service worker activation
            sw_ready = page.evaluate("""async () => {
                if (!('serviceWorker' in navigator)) return false;
                const reg = await navigator.serviceWorker.ready;
                return !!reg.active;
            }""")
            assert sw_ready is True

            # Keep the cached server schedule and queue local_date/local_hour.
            page.route("**/api/sync/**", lambda route: route.abort())
            page.evaluate("""async () => {
                const q = {
                    id: 7701,
                    subject_id: 1,
                    question: 'SM-2 second review?',
                    options: ['4 ngay', '6 ngay'],
                    correct_index: 0,
                    explanation: 'Second review = 4 days.',
                    repetitions: 1,
                    interval_days: 1,
                    ease_factor: 2.5,
                    next_review_date: "2026-12-11",
                    flashcard_front: 'F',
                    flashcard_back: 'B',
                };
                await FocusDeckDB.saveQuestions([q]);
                state.arena = StudySession.create({
                    subjectId: 1,
                    sessionId: null,
                    seedRow: null,
                    questions: [q],
                    mode: 'quiz',
                });
                openModal('studyModal');
                renderArenaCard();
            }""")
            answer_quiz(page, 0)

            queued = page.evaluate("""async () => {
                const updated = await FocusDeckDB.get('questions', 7701);
                const evs = await FocusDeckDB.getPendingSyncEvents();
                const ev = evs.find(e => e.type === 'answer' && e.payload && e.payload.question_id === 7701);
                await FocusDeckDB.clear('sync_queue');
                return { updated, ev };
            }""")
            assert queued["updated"]["repetitions"] == 1
            assert queued["updated"]["interval_days"] == 1
            assert queued["updated"]["ease_factor"] == 2.5
            assert queued["updated"]["next_review_date"] == "2026-12-11"
            assert queued["ev"] is not None
            assert re.match(r"^\d{4}-\d{2}-\d{2}$", queued["ev"]["payload"]["local_date"])
            assert isinstance(queued["ev"]["payload"]["local_hour"], int)
            assert 0 <= queued["ev"]["payload"]["local_hour"] <= 23
            page.unroute("**/api/sync/**")

            ctx.set_offline(True)
            page.reload(wait_until="domcontentloaded")
            assert page.evaluate("typeof window.FocusDeskPlaceholderUI === 'object'")
            assert page_errors == [], f"Unexpected page errors: {page_errors}"
        finally:
            ctx.close()
            browser.close()
