import json
import urllib.error
import urllib.request
from datetime import date

from conftest import STATIONS_UP, answer_quiz
from playwright.sync_api import sync_playwright

from backend.app.database import db_session, init_db


def _get_or_create_auth_token(server_url: str) -> str:
    setup_data = json.dumps({
        "username": "user-0",
        "password": "SuperSecret12345!",
        "device_name": "ProfileE2EDevice",
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{server_url}/api/auth/setup",
        data=setup_data,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode())["token"]
    except (urllib.error.HTTPError, urllib.error.URLError):
        login_data = json.dumps({
            "username": "user-0",
            "password": "SuperSecret12345!",
            "device_name": "ProfileE2EDevice",
        }).encode("utf-8")
        req2 = urllib.request.Request(
            f"{server_url}/api/auth/login",
            data=login_data,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req2) as resp2:
            return json.loads(resp2.read().decode())["token"]


def _seed_subject_with_question(server_url: str, token: str) -> tuple[int, int]:
    req = urllib.request.Request(
        f"{server_url}/api/subjects",
        data=json.dumps({
            "name": "Môn Profile E2E",
            "description": "Test profile stats",
            "icon": "🌿",
            "color": "#2F6B46",
        }).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
        },
    )
    with urllib.request.urlopen(req) as resp:
        subject_id = json.loads(resp.read().decode())["id"]

    init_db()
    with db_session(mode="immediate") as conn:
        doc_cur = conn.execute(
            """
            INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count)
            VALUES ('user-0', ?, 'notes.md', 'notes.md', 'md', 20, 1)
            """,
            (subject_id,),
        )
        doc_id = doc_cur.lastrowid
        conn.execute(
            """
            INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, heading, content)
            VALUES ('user-0', ?, ?, 0, 'Math', '2 + 2 = 4')
            """,
            (subject_id, doc_id),
        )
        sess_cur = conn.execute(
            """
            INSERT INTO daily_sessions (user_id, subject_id, day_number, session_date, total_questions, completed_questions, correct_count, status)
            VALUES ('user-0', ?, 0, ?, 1, 0, 0, 'active')
            """,
            (subject_id, date.today().isoformat()),
        )
        sess_id = sess_cur.lastrowid
        cur = conn.execute(
            """
            INSERT INTO questions (
                user_id, subject_id, session_id, question, options_json, correct_index,
                explanation, flashcard_front, flashcard_back
            )
            VALUES ('user-0', ?, ?, '2 + 2 bằng mấy?', ?, 0, '2 + 2 = 4', '2+2?', '4')
            """,
            (subject_id, sess_id, json.dumps(["4", "3", "5", "6"])),
        )
        q_id = cur.lastrowid
    return subject_id, q_id


def test_profile_page_stats_refresh_and_offline(live_server):
    token = _get_or_create_auth_token(live_server)
    subject_id, _ = _seed_subject_with_question(live_server, token)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 390, "height": 844})
        try:
            page = context.new_page()
            console_errors = []
            page.on("console", lambda m: m.type == "error" and console_errors.append(m.text))

            page.goto(f"{live_server}/api/health")
            page.evaluate(
                f"""() => {{
                    localStorage.setItem('auth_token', '{token}');
                    localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: '<img src=x onerror=alert(1)>' }}));
                    localStorage.setItem('today_mood', 'normal');
                }}"""
            )
            page.goto(live_server, wait_until="networkidle")
            page.evaluate("if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }")

            # 1. Open Cá nhân tab: no "Chưa làm", shows level, EXP bar (transform-only), streak, longest streak
            page.click('.nav-item[data-tab="profile"]')
            page.wait_for_timeout(200)
            profile_page = page.locator("#page-profile")
            assert "active" in (profile_page.get_attribute("class") or "")
            profile_text = profile_page.inner_text()
            assert "Chưa làm" not in profile_text
            assert "Level" in profile_text
            assert "EXP" in profile_text
            assert "Chuỗi" in profile_text or "Streak" in profile_text

            # Verify EXP bar uses transform, never width transition
            exp_bar_info = page.evaluate("""() => {
                const fill = document.getElementById('profileExpBarFill');
                if (!fill) return null;
                const cs = window.getComputedStyle(fill);
                return {
                    transform: fill.style.transform || cs.transform,
                    transitionProp: cs.transitionProperty,
                };
            }""")
            assert exp_bar_info is not None
            assert "width" not in exp_bar_info["transitionProp"]
            assert "scaleX" in (page.locator("#profileExpBarFill").get_attribute("style") or "")

            # No XSS from username
            assert page.locator("#page-profile img").count() == 0

            # No horizontal overflow at 390px
            assert not page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")

            exp_before = int(page.locator("#profileTotalExp").inner_text().strip())

            # 2. Complete a study session on that subject and verify Cá nhân refreshes
            page.evaluate(f"state.activeSubjectId = {subject_id};")
            page.click('.nav-item[data-tab="path"]')
            page.wait_for_selector("#nextDayBtn", timeout=5000)
            page.wait_for_function(STATIONS_UP)
            page.locator("#nextDayBtn").click(force=True)
            page.locator("#railPop .rail-pop-quiz").click()
            page.wait_for_selector("#studyModal:not(.hidden)", timeout=5000)

            # Answer the question (index 0 is correct -> +10 EXP)
            page.wait_for_selector(".quiz-opt", timeout=5000)
            answer_quiz(page, 0)
            page.get_by_role("button", name="Xem kết quả").click()
            page.get_by_role("button", name="Về trang chủ").click()
            page.wait_for_timeout(400)

            # Switch to Cá nhân and verify EXP increased & streak >= 1
            page.click('.nav-item[data-tab="profile"]')
            page.wait_for_timeout(300)
            exp_after = int(page.locator("#profileTotalExp").inner_text().strip())
            streak_after = int(page.locator("#profileStreak").inner_text().strip())
            longest_after = int(page.locator("#profileLongestStreak").inner_text().strip())
            assert exp_after >= exp_before + 10
            assert streak_after >= 1
            assert longest_after >= streak_after
            assert len(console_errors) == 0, f"Unexpected console errors: {console_errors}"

            # Desktop viewport check (1280x800)
            page.set_viewport_size({"width": 1280, "height": 800})
            page.wait_for_timeout(150)
            assert not page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")
            assert page.locator("#profileLevel").is_visible()
            assert page.locator("#profileExpBarFill").is_visible()
            assert page.locator("#profileStreak").is_visible()
            assert page.locator("#profileLongestStreak").is_visible()

            # 3. Simulate offline: /api/game fails, reload / switch tab still shows last saved values
            page.route("**/api/game", lambda route: route.abort())
            page.route("**/api/bootstrap", lambda route: route.abort())
            page.route("**/api/progress", lambda route: route.abort())
            page.route("**/api/subjects", lambda route: route.abort())
            page.evaluate("state.game = null;")
            page.click('.nav-item[data-tab="home"]')
            page.wait_for_timeout(150)
            page.click('.nav-item[data-tab="profile"]')
            page.wait_for_timeout(250)

            assert int(page.locator("#profileTotalExp").inner_text().strip()) == exp_after
            assert int(page.locator("#profileStreak").inner_text().strip()) == streak_after
            assert int(page.locator("#profileLongestStreak").inner_text().strip()) == longest_after

            # Home level/XP stays synced with Profile offline too
            profile_lvl = page.locator("#profileLevel").inner_text().strip()
            profile_scale = page.locator("#profileExpBarFill").get_attribute("style") or ""
            page.click('.nav-item[data-tab="home"]')
            page.wait_for_timeout(200)
            assert page.locator("#homeLevelNum").inner_text().strip() == profile_lvl
            assert page.locator("#homeExpBarFill").get_attribute("style") == profile_scale
        finally:
            context.close()
            browser.close()
