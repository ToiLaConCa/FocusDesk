"""E2E tests for UI4 practice rail (docs/CONTRACT.md C22 & C23)."""

from __future__ import annotations

import json
import re
import sqlite3
import urllib.request
import uuid
from datetime import date, timedelta
from pathlib import Path

import pytest
from conftest import STATIONS_UP
from playwright.sync_api import expect, sync_playwright

from tests.e2e.isolated_server import IsolatedServer, settle

ROOT_DIR = Path(__file__).resolve().parents[2]
DATABASES: dict[str, Path] = {}


def _api(url: str, *, method: str = "GET", token: str | None = None, body: dict | None = None) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _push_answers(server_url: str, token: str, events: list[dict]) -> dict:
    return _api(
        f"{server_url}/api/sync/push",
        method="POST",
        token=token,
        body={"device_id": "rail-e2e-dev", "events": events},
    )


def _answer_event(
    q: dict,
    *,
    correct: bool,
    local_date: str,
    minute: int = 0,
    session_id: int = -1,
    battle: dict | None = None,
) -> dict:
    sel = q["correct_index"] if correct else (q["correct_index"] + 1) % len(q["options"])
    payload: dict = {
        "question_id": q["id"],
        "mode": "quiz",
        "selected_index": sel,
        "confidence": "sure",
        "session_id": session_id,
        "local_date": local_date,
        "local_hour": 9 + (minute // 60),
    }
    if battle is not None:
        payload["battle"] = battle
    return {
        "event_id": str(uuid.uuid4()),
        "type": "answer",
        "payload": payload,
        "client_ts": f"{local_date}T09:{minute % 60:02d}:00Z",
    }


def _seed_subject(
    server_url: str,
    token: str,
    name: str,
    *,
    color: str = "#2F6B46",
    study_days: int = 0,
    include_today: bool = False,
    question_target: int = 16,
    due_right_extra: int = 0,
) -> tuple[int, list[dict]]:
    subj = _api(
        f"{server_url}/api/subjects",
        method="POST",
        token=token,
        body={"name": name, "description": "Rail E2E", "icon": "📘", "color": color},
    )
    sid = subj["id"]
    questions: list[dict] = []
    with sqlite3.connect(DATABASES[server_url]) as conn:
        user_id = conn.execute("SELECT id FROM users").fetchone()[0]
        doc_id = conn.execute(
            "INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count) VALUES (?, ?, 'notes.md', 'notes.md', 'md', 200, 2)",
            (user_id, sid),
        ).lastrowid
        conn.execute(
            "INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, heading, content) VALUES (?, ?, ?, 0, 'C1', 'H1', 'Nội dung học tập cơ bản.')",
            (user_id, sid, doc_id),
        )
        for n in range(question_target):
            options = [f"Lựa chọn A {n}", f"Lựa chọn B {n}", f"Lựa chọn C {n}", f"Lựa chọn D {n}"]
            q_obj = {"question": f"{name}: câu {n}?", "options": options, "correct_index": n % 4}
            q_obj["id"] = conn.execute(
                """INSERT INTO questions (user_id, subject_id, question, options_json, correct_index, explanation,
                   flashcard_front, flashcard_back, bloom, next_review_date)
                   VALUES (?,?,?,?,?,'Giải thích',?,?,?,'2025-01-01')""",
                (user_id, sid, q_obj["question"], json.dumps(options), n % 4, q_obj["question"], options[n % 4], n % 4 + 1),
            ).lastrowid
            questions.append(q_obj)

    base = date(2025, 3, 1)
    events: list[dict] = []
    for d in range(study_days):
        d_str = (base + timedelta(days=d)).isoformat()
        for k in range(5):
            q = questions[(d * 5 + k) % len(questions)]
            events.append(_answer_event(q, correct=True, local_date=d_str, minute=k))
    if include_today:
        today_str = date.today().isoformat()
        for k in range(5):
            q = questions[k % len(questions)]
            events.append(_answer_event(q, correct=k < 4, local_date=today_str, minute=k))
    for n in range(due_right_extra):
        q = questions[n % len(questions)]
        events.append(_answer_event(q, correct=True, local_date="2025-10-01", minute=n))
    if events:
        _push_answers(server_url, token, events)
    return sid, questions


@pytest.fixture(scope="module")
def rail_server():
    with IsolatedServer() as srv:
        DATABASES[srv.url] = Path(srv.tmp_dir) / "moodlearn.db"
        setup = _api(
            f"{srv.url}/api/auth/setup",
            method="POST",
            body={"username": "user-0", "password": "SuperSecret12345!", "device_name": "RailE2E"},
        )
        token = setup["token"]
        _api(f"{srv.url}/api/mood", method="POST", token=token, body={"mood": "normal"})
        yield srv.url, token


@pytest.fixture(autouse=True)
def _own_primary_device(rail_server):
    with sqlite3.connect(DATABASES[rail_server[0]]) as conn:
        conn.execute("UPDATE user_settings SET primary_device_id = NULL")


def _open_rail_for(page, url: str, token: str, subject_id: int) -> None:
    page.goto(f"{url}/api/health")
    page.evaluate(
        """([t, sid]) => {
            localStorage.setItem('auth_token', t);
            localStorage.setItem('auth_user', JSON.stringify({ id: 'user-0', username: 'user-0' }));
            localStorage.setItem('today_mood', 'normal');
            localStorage.setItem('active_subject_id', String(sid));
        }""",
        [token, subject_id],
    )
    with settle(page):
        page.goto(url, wait_until="load")
    page.evaluate(
        """async (sid) => {
            if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }
            state.activeSubjectId = sid;
            await switchTab('path');
        }""",
        subject_id,
    )
    expect(page.locator("#railMap")).to_be_visible()


def test_rail_14_stages_stars_lock_popup_modes_and_contrast(rail_server):
    url, token = rail_server
    # Seed 11 study days -> stage 12 is now, 1..11 done with stars, 13..14 locked
    sid_dark, qs_dark = _seed_subject(url, token, "DSA Tối", color="#2F6B46", study_days=11)
    # Seed a completed daily session (Day 0: 8/10) tied to study day 1 + unfinished Day 1 (4 left)
    with sqlite3.connect(DATABASES[url]) as conn:
        user_id = conn.execute("SELECT id FROM users").fetchone()[0]
        s0_id = conn.execute(
            """INSERT INTO daily_sessions (user_id, subject_id, day_number, session_date, total_questions, completed_questions, correct_count, status)
               VALUES (?, ?, 0, '2025-03-01', 10, 10, 8, 'completed')""",
            (user_id, sid_dark),
        ).lastrowid
        s1_id = conn.execute(
            """INSERT INTO daily_sessions (user_id, subject_id, day_number, session_date, total_questions, completed_questions, correct_count, status)
               VALUES (?, ?, 1, '2025-03-02', 6, 2, 2, 'active')""",
            (user_id, sid_dark),
        ).lastrowid
        for q in qs_dark[:6]:
            conn.execute("UPDATE questions SET session_id = ? WHERE id = ?", (s1_id, q["id"]))
        for q in qs_dark[6:12]:
            conn.execute("UPDATE questions SET session_id = ? WHERE id = ?", (s0_id, q["id"]))
        conn.execute(
            "UPDATE review_log SET session_id = ? WHERE subject_id = ? AND local_date = '2025-03-01'",
            (s0_id, sid_dark),
        )

    _sid_empty, _ = _seed_subject(url, token, "Môn Trống", color="#ffb454", study_days=0)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 720})
        try:
            page = ctx.new_page()
            _open_rail_for(page, url, token, sid_dark)
            tile = page.locator("#subjectGrid .subject-tile", has_text="DSA Tối").locator(".tile-meta-line")
            assert tile.text_content().endswith("Ngày 12")

            # 14 stages, tag, boss, donut, hourglass, contrast >= 4.5
            expect(page.locator("#railTag")).to_have_text("Chương 1 · ngày 1–15")
            expect(page.locator("#railMap .rail-node")).to_have_count(14)
            expect(page.locator("#railMap .rail-node.done")).to_have_count(11)
            expect(page.locator("#railMap .rail-node.now")).to_have_count(1)
            expect(page.locator("#railMap .rail-node.lock")).to_have_count(2)
            expect(page.locator("#railMap .rail-node.now")).to_contain_text("12")
            expect(page.locator("#railMap .rail-lab", has_text="Hôm nay")).to_be_visible()
            expect(page.locator("#railMap .rail-node.done").first.locator(".rail-stars")).to_contain_text("★")
            expect(page.locator("#railBossBtn img")).to_have_attribute("src", "/assets/boss/idle.webp")
            expect(page.locator("#bossStartBtn")).to_have_count(0)
            expect(page.locator("#railCountNum")).to_have_text("3")
            expect(page.locator("#railCountKind")).to_have_text("tới boss phụ")
            expect(page.locator("#railDaysGrid i")).to_have_count(15)
            expect(page.locator("#railDaysGrid i.d")).to_have_count(11)
            expect(page.locator("#railDonutCount")).to_have_text("55 câu")
            expect(page.locator("#railDonutSub")).to_have_text("đúng trên 55 lượt")

            # Subject color contrast >= 4.5 on subject name & active pill
            import sys
            sys.path.insert(0, str(ROOT_DIR / "scripts"))
            import theme_review as T
            assert page.evaluate(T.CONTRAST) == []

            # Tap locked node 13 -> shakes & shows message, no popup
            page.wait_for_function(STATIONS_UP)
            page.locator('#railMap .rail-node[data-stage="13"]').click(force=True)
            expect(page.locator("#toast")).to_contain_text("Chặng này mở vào ngày học sau.")
            page.locator('#railMap .rail-node[data-stage="14"]').click(force=True)
            expect(page.locator("#toast")).to_contain_text("Chặng này mở sau 2 ngày học nữa.")
            expect(page.locator("#railPop")).to_have_count(0)

            # Tap now node 12 -> popup with focus inside, Esc closes & restores focus
            now_node = page.locator("#nextDayBtn")
            now_node.click()
            pop = page.locator("#railPop")
            expect(pop).to_be_visible()
            expect(pop).to_contain_text("Ngày 12")
            expect(pop).to_contain_text("Còn 4 câu")
            expect(pop).not_to_contain_text("Day")  # one day number on every screen
            expect(pop).to_have_attribute("data-lesson", "1")
            assert page.evaluate("() => document.getElementById('railPop').contains(document.activeElement)")
            # Popup stays inside #railMap
            inside = page.evaluate("""() => {
                const m = document.getElementById('railMap').getBoundingClientRect();
                const p = document.getElementById('railPop').getBoundingClientRect();
                return p.left >= m.left - 1 && p.right <= m.right + 1 && p.top >= m.top - 1 && p.bottom <= m.bottom + 1;
            }""")
            assert inside
            page.keyboard.press("Escape")
            expect(pop).to_have_count(0)
            assert page.evaluate("() => document.activeElement.id === 'nextDayBtn'")

            # Outside click closes popup
            now_node.click()
            expect(pop).to_be_visible()
            page.locator("#railTag").click(force=True)
            expect(pop).to_have_count(0)

            # Now -> Flashcard mode opens #studyModal in flashcard mode
            now_node.click()
            page.locator("#railPop .rail-pop-flash").click()
            expect(page.locator("#studyModal")).to_be_visible(timeout=10000)
            assert page.evaluate("() => state.arena.mode") == "flashcard"
            assert page.evaluate("() => getLessonDayLabel(state.arena)") == "Ngày 12"  # on the slip at the end; the cards do not show it
            assert page.evaluate("() => state.arena.seedRow.day_number") == 1
            page.locator("#studyModal button[aria-label='Đóng bài tập']").click()
            expect(page.locator("#studyModal")).to_be_hidden()

            # Done stage with lessonDay=0 -> shows Đã xong · đúng 8/10 câu & reopens Day 0
            page.locator('#railMap .rail-node[data-stage="1"]').click()
            expect(page.locator("#railPop")).to_contain_text("Đã xong · đúng 8/10 câu")
            page.locator("#railPop .rail-pop-quiz").click()
            expect(page.locator("#studyModal")).to_be_visible(timeout=10000)
            assert page.evaluate("() => state.arena.mode") == "quiz"
            expect(page.locator("#quizPage .lesson-tag")).to_have_text("DSA Tối")
            expect(page.locator("#arenaDayBadge")).to_have_text("Ngày 1")
            assert page.evaluate("() => state.arena.seedRow.day_number") == 0
            page.locator("#studyModal button[aria-label='Đóng bài tập']").click()

            # Done stage with lessonDay=null -> calls startPracticeSession(mode)
            page.locator('#railMap .rail-node[data-stage="2"]').click()
            page.locator("#railPop .rail-pop-flash").click()
            expect(page.locator("#studyModal")).to_be_visible(timeout=10000)
            assert page.evaluate("() => state.arena.sessionId === -1 && state.arena.mode === 'flashcard'")
            page.locator("#studyModal button[aria-label='Đóng bài tập']").click()

            # Boss not open yet -> tapping opens boss modal with reason
            page.locator("#railBossBtn").click()
            expect(page.locator("#bossModal")).to_be_visible()
            expect(page.locator("#bossModal")).to_contain_text("Còn 3 ngày học tới boss phụ")
            page.locator("#bossLeaveBtn").click()

            # Ôn tự do popup + Tài liệu button + empty answers subject
            page.locator("#practiceStartBtn").click()
            expect(page.locator("#railPop")).to_be_visible()
            page.locator("#railPop .rail-pop-flash").click()
            expect(page.locator("#studyModal")).to_be_visible(timeout=10000)
            page.locator("#studyModal button[aria-label='Đóng bài tập']").click()

            page.locator("#railDocsBtn").click()
            expect(page.locator("#subjectDetailModal")).to_be_visible()
            page.evaluate("closeModal('subjectDetailModal')")

            page.locator(".subj-pill", has_text="Môn Trống").click()
            expect(page.locator("#railDonutCount")).to_have_text("Chưa có câu nào")
            assert page.evaluate(T.CONTRAST) == []

            # Answering 5 questions today -> todayDone adds stars to today's now stage
            _push_answers(
                url,
                token,
                [_answer_event(qs_dark[k], correct=True, local_date=date.today().isoformat(), minute=k) for k in range(5)],
            )
            page.locator(".subj-pill", has_text="DSA Tối").click()
            expect(page.locator("#nextDayBtn")).to_contain_text("12")
            expect(page.locator("#nextDayBtn .rail-stars")).to_contain_text("★★★")
        finally:
            ctx.close()
            browser.close()


def test_boss_day_today_btn_chapter_growth_today_done_offline_and_phone(rail_server):
    url, token = rail_server
    # 15 study days (including today!) -> cart at boss, todayDone=true, Bài hôm nay button, boss ready
    sid_boss, _ = _seed_subject(url, token, "Sẵn Boss", color="#5ee7d0", study_days=13, include_today=True, due_right_extra=26)  # the extra answers are a day too

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        # Desktop test for boss day + chapter growth + todayDone + tomorrow + offline
        ctx = browser.new_context(viewport={"width": 1280, "height": 720})
        try:
            page = ctx.new_page()
            _open_rail_for(page, url, token, sid_boss)

            expect(page.locator("#railCountPrefix")).to_have_text("Đến lượt:")
            expect(page.locator("#railCountNum")).to_have_text("Nay")
            expect(page.locator("#nextDayBtn")).to_have_text("Bài hôm nay")

            # Bài hôm nay opens current lesson popup (learning never blocked by boss)
            page.locator("#nextDayBtn").click()
            expect(page.locator("#railPop")).to_be_visible()
            expect(page.locator("#railPop")).to_contain_text("Bài mới")
            expect(page.locator("#railPop")).to_have_attribute("data-lesson", "0")
            page.keyboard.press("Escape")

            # Win minor boss while page-path is open -> chapter grows to 2, tag grows, stage 16 shows Ngày mai, main boss silhouette
            page.locator("#railBossBtn").click()
            page.locator("#bossEnterBtn").click()
            expect(page.locator("#bossHand .boss-card").first).to_be_visible(timeout=5000)
            battle = _api(f"{url}/api/boss?subject_id={sid_boss}", token=token)["battle"]
            q_by_text = {q["question"].strip(): q for q in battle["questions"] + battle["spares"]}
            for _ in range(12):
                if page.locator("#bossEnd").is_visible():
                    break
                info = page.locator("#bossInfo").inner_text()
                txt = page.locator("#bossQuestionText").inner_text().strip()
                q = q_by_text[txt]
                page.locator(f"#bossHand .boss-card[data-idx='{q['correct_index']}']").click()
                page.wait_for_function(
                    "(was) => !document.querySelector('#bossEnd').classList.contains('hidden') || (document.querySelector('#bossInfo').innerText !== was"
                    " && document.querySelector('#bossHand .boss-card:not([disabled])'))", arg=info)
            expect(page.locator("#bossEnd")).to_be_visible(timeout=4000)
            page.locator("#bossEndLeaveBtn").click()
            expect(page.locator("#bossModal")).to_be_hidden()

            expect(page.locator("#railTag")).to_have_text("Chương 2 · ngày 16–30")
            expect(page.locator("#railMap .rail-lab", has_text="Ngày mai")).to_be_visible()
            assert page.locator("#railDaysGrid i.d").count() == 0  # nothing of the new chapter is done
            assert page.evaluate("""() => {  // the new rail opens at its first stage, not at the next boss
                const now = document.getElementById('nextDayBtn').getBoundingClientRect(), mid = document.getElementById('railMid').getBoundingClientRect();
                return now.top >= mid.top && now.bottom <= mid.bottom;
            }""")
            expect(page.locator("#nextDayBtn")).to_have_attribute("aria-label", "Ngày 16, ngày mai")
            page.locator("#nextDayBtn").click()  # what is learned now still counts for day 15
            expect(page.locator("#railPop h3")).to_have_text("Bài hôm nay")
            page.keyboard.press("Escape")
            expect(page.locator("#railBossBtn .rail-boss-major")).to_be_visible()

            # Offline from cached path & boss_<môn>
            ctx.set_offline(True)
            page.evaluate("loadPathPage()")
            expect(page.locator("#railTag")).to_have_text("Chương 2 · ngày 16–30")
            expect(page.locator("#railBossBtn .rail-boss-major")).to_be_visible()

            # Motion pauses when hidden & at most 2 infinite animations
            inf_count = page.evaluate(
                "() => document.getAnimations().filter(a => a.effect?.target?.closest('#page-path') && a.effect.getTiming().iterations === Infinity).length"
            )
            assert inf_count <= 2
            # Curve math does not use getPointAtLength in views/path.js
            assert "getPointAtLength" not in (ROOT_DIR / "frontend/js/views/path.js").read_text(encoding="utf-8")
        finally:
            ctx.close()

        # Phone 390x844: rail box as in the mockup (66vh) less the app bar, no horizontal overflow, nothing hidden behind dock
        ctx_mob = browser.new_context(viewport={"width": 390, "height": 844})
        try:
            page = ctx_mob.new_page()
            _open_rail_for(page, url, token, sid_boss)
            page.wait_for_function("() => !document.getElementById('page-path').getAnimations({ subtree: true }).some((a) => a.playState === 'running' && a.effect.getTiming().iterations !== Infinity)")
            metrics = page.evaluate("""() => {
                const wrap = document.getElementById('railMidWrap').getBoundingClientRect();
                const dock = document.querySelector('.bottom-nav').getBoundingClientRect();
                const streak = document.getElementById('railStreakBox').getBoundingClientRect();
                return {
                    midH: wrap.height,
                    vh: window.innerHeight,
                    overflowX: document.documentElement.scrollWidth > window.innerWidth,
                    streakBottom: streak.bottom,
                    dockTop: dock.top,
                    docScrollH: document.documentElement.scrollHeight,
                };
            }""")
            assert abs(metrics["midH"] - metrics["vh"] * 0.66 + 60) <= 4
            assert not metrics["overflowX"]
            # Scrolling to bottom places bottom boxes cleanly above the dock
            page.evaluate("() => window.scrollTo(0, document.documentElement.scrollHeight)")
            after_scroll = page.evaluate("""() => {
                const dock = document.querySelector('.bottom-nav').getBoundingClientRect();
                const streak = document.getElementById('railStreakBox').getBoundingClientRect();
                return streak.bottom <= dock.top + 2;
            }""")
            assert after_scroll
        finally:
            ctx_mob.close()
            browser.close()


def test_what_the_boxes_say_and_what_a_phone_can_reach(rail_server):
    """Faults seen in the first pictures: text over the rail, a covered button, a boss announced that then refuses."""
    url, token = rail_server
    long_name = "Kiến trúc máy tính và hợp ngữ nâng cao cho kỹ sư phần mềm"
    sid_few, _ = _seed_subject(url, token, "Ít Câu", study_days=15, question_target=5)
    sid_lost, _ = _seed_subject(url, token, "Thua Trận", study_days=15)
    sid_long, _ = _seed_subject(url, token, long_name, study_days=3)
    sid_bare = _api(f"{url}/api/subjects", method="POST", token=token, body={"name": "Chưa Có Gì", "icon": "📘", "color": "#2F6B46"})["id"]
    sid_many, _ = _seed_subject(url, token, "Lâu Năm", study_days=32)
    with sqlite3.connect(DATABASES[url]) as conn:
        user_id = conn.execute("SELECT id FROM users").fetchone()[0]
        conn.execute(
            """INSERT INTO boss_battles (user_id, subject_id, number, attempt, kind, questions, hp, hearts, started_on, finished_on, result, stars, score, bonus_exp)
               VALUES (?, ?, 1, 1, 'minor', '[]', 12, 3, ?, ?, 'lost', 0, 0, 0)""",
            (user_id, sid_lost, date.today().isoformat(), date.today().isoformat()),
        )
    texts = "() => ['railCountPrefix', 'railCountNum', 'railCountUnit', 'railCountKind'].map((id) => document.getElementById(id).textContent.trim()).join(' ')"
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 390, "height": 844})
        try:
            _open_rail_for(page, url, token, sid_few)
            expect(page.locator("#railCountNum")).to_have_text("8")
            assert page.evaluate(texts) == "Gặp boss phụ khi 8 câu đã làm của môn"
            page.evaluate("(id) => selectPathSubject(id)", sid_lost)
            expect(page.locator("#railCountKind")).to_have_text("đấu lại boss phụ")
            expect(page.locator("#railCountNum")).to_have_text("1")  # it counts up
            assert page.evaluate(texts) == "Còn 1 ngày đấu lại boss phụ"
            expect(page.locator("#railBossBtn")).to_have_attribute("aria-label", re.compile("Cần thêm 1 ngày học"))
            assert page.locator("#railBossBtn").inner_text().split("\n") == ["Kẻ Lãng Quên", "Boss phụ · ngày 15"]

            page.evaluate("(id) => selectPathSubject(id)", sid_long)
            expect(page.locator("#pathActiveSubjectName")).to_have_text(long_name)
            expect(page.locator("#railTag")).to_be_visible()
            seen = page.evaluate("""() => {
                const box = (el) => el.getBoundingClientRect();
                const row = box(document.getElementById('pathSubjectPills')), pill = box(document.querySelector('.subj-pill.active'));
                return { name: box(document.getElementById('pathActiveSubjectName')).height, pillFrom: pill.left - row.left,
                    wide: document.documentElement.scrollWidth - innerWidth, title: document.querySelector('#page-path h1').textContent };
            }""")
            assert seen["name"] < 30 and 0 <= seen["pillFrom"] < 40 and seen["wide"] == 0 and seen["title"] == "Luyện tập", seen
            page.locator("#practiceStartBtn").click()
            expect(page.locator("#railPop")).to_contain_text("Ôn tự do")

            page.keyboard.press("Escape")
            page.locator("#nextDayBtn").click()
            page.wait_for_function("""() => {
                const pop = document.getElementById('railPop').getBoundingClientRect(), mid = document.getElementById('railMid').getBoundingClientRect();
                return pop.width > 200 && pop.top >= mid.top && pop.bottom <= mid.bottom;
            }""", timeout=2000)
            page.locator("#railPop .rail-pop-flash").focus()
            page.evaluate("""async () => {
                document.getElementById('railMap').dataset.old = '1';
                _pathDrawn = null;  // as if the reply said something new; the same again is not drawn
                await loadPathPage({ preserveHint: true });
            }""")
            assert page.evaluate("() => document.getElementById('railMap').dataset.old") is None
            expect(page.locator("#railPop")).to_contain_text("Ngày 4")  # new numbers do not close what was just opened
            expect(page.locator("#railPop .rail-pop-flash")).to_be_focused()
            page.keyboard.press("Escape")
            expect(page.locator("#nextDayBtn")).to_be_focused()
            page.evaluate("() => loadPathPage({ preserveHint: true })")
            expect(page.locator("#nextDayBtn")).to_be_focused()  # a refresh leaves the keyboard where it was

            # No rail yet (no document): a refresh does not close "Ôn tự do" either
            page.evaluate("(id) => selectPathSubject(id)", sid_bare)
            expect(page.locator("#pathContent")).to_contain_text("Nạp tài liệu")
            page.locator("#practiceStartBtn").click()
            page.evaluate("() => loadPathPage({ preserveHint: true })")
            expect(page.locator("#railPop")).to_contain_text("Ôn tự do")
            page.keyboard.press("Escape")

            # The boss did not answer and nothing about it is stored: the right days, no invented countdown
            page.route("**/api/boss?**", lambda route: route.fulfill(status=500, body="{}"))
            page.evaluate("async (id) => { await FocusDeckDB.setMeta(`boss_${id}`, null); selectPathSubject(id); }", sid_many)
            expect(page.locator("#pathActiveSubjectName")).to_have_text("Lâu Năm")
            expect(page.locator("#railTag")).to_have_text("Chương 3 · ngày 31–45")
            expect(page.locator("#railCountNum")).to_have_text("–")
            page.evaluate("() => { state.game = null; state.bootstrap = null; renderPathGameStats(); }")
            assert page.evaluate("() => ['pathLevelNum', 'pathExpText', 'pathStreakCount'].map((id) => document.getElementById(id).textContent)") == ["–", "– XP", "–"]
        finally:
            browser.close()


@pytest.mark.parametrize("motion", ["no-preference", "reduce"])
@pytest.mark.parametrize(("width", "then"), [(390, 700), (768, 640), (860, 1280), (1280, 860)])
def test_stages_and_cart_stand_on_the_rail_at_every_width(rail_server, width, then, motion):
    url, token = rail_server
    sid, _ = _seed_subject(url, token, f"Rộng {width} {motion}", study_days=3)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": width, "height": 900}, reduced_motion=motion)
        try:
            page = ctx.new_page()
            _open_rail_for(page, url, token, sid)
            off = """() => {
                const line = document.querySelector('#railMap path[stroke-width="50"]'), toScreen = line.getScreenCTM();
                const rail = Array.from({ length: 1201 }, (_, i) => line.getPointAtLength((line.getTotalLength() * i) / 1200).matrixTransform(toScreen));
                const cart = document.getElementById('railCart').getBoundingClientRect();
                const stages = [...document.querySelectorAll('#railMap .rail-node')].map((n) => n.getBoundingClientRect());
                const far = (r) => Math.min(...rail.map((pt) => Math.hypot(pt.x - r.left - r.width / 2, pt.y - r.top - r.height / 2)));
                const now = stages[3];  // the cart stands on it
                return { stages: stages.length, far: Math.max(...stages.map(far)), cart: [cart.left + cart.width / 2 - now.left - now.width / 2, cart.bottom - now.top] };
            }"""
            page.wait_for_timeout(1200)  # the entrance
            at = page.evaluate(off)
            assert at["stages"] == 14 and at["far"] < 4 and abs(at["cart"][0]) < 2 and 0 <= at["cart"][1] < 20, at
            page.set_viewport_size({"width": then, "height": 900})
            page.wait_for_timeout(100)
            at = page.evaluate(off)
            assert at["far"] < 4 and abs(at["cart"][0]) < 2 and 0 <= at["cart"][1] < 20, at
        finally:
            ctx.close()
            browser.close()


def test_the_open_rail_goes_to_the_next_day_at_midnight(rail_server):
    """Five answers yesterday, the rail left open overnight: it says the same day as the lesson of the morning."""
    url, token = rail_server
    sid, _ = _seed_subject(url, token, "Qua Đêm", include_today=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 800})
        try:
            page = ctx.new_page()
            page.clock.install()
            _open_rail_for(page, url, token, sid)
            now = page.locator("#nextDayBtn")
            expect(now).to_have_attribute("aria-label", re.compile("^Ngày 1, hôm nay"))
            page.clock.set_system_time(page.evaluate("() => Date.now() + 86400000"))
            page.clock.run_for(31000)
            expect(now).to_have_attribute("aria-label", "Ngày 2, hôm nay")
            now.click()
            expect(page.locator("#railPop h3")).to_have_text("Ngày 2")
            page.locator("#railPop .rail-pop-quiz").click()
            expect(page.locator("#quizPage .lesson-tag")).to_have_text("Qua Đêm")
            expect(page.locator("#arenaDayBadge")).to_have_text("Ngày 2")
        finally:
            ctx.close()
            browser.close()


def test_the_next_day_offline_has_one_number_everywhere(rail_server):
    """The rail was stored before the answers, which were given from Home: the days it does not know yet are counted too."""
    url, token = rail_server
    sid, questions = _seed_subject(url, token, "Hôm Sau", study_days=2)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 800})
        try:
            page = ctx.new_page()
            _open_rail_for(page, url, token, sid)
            expect(page.locator("#nextDayBtn")).to_have_attribute("aria-label", "Ngày 3, hôm nay")
            page.evaluate("switchTab('home')")
            yesterday = date.today().isoformat()
            _push_answers(url, token, [_answer_event(q, correct=True, local_date=day, minute=k)
                                       for day in ("2025-03-20", yesterday) for k, q in enumerate(questions[:5])])
            page.evaluate("refreshAll()")
            tile = page.locator("#subjectGrid .subject-tile", has_text="Hôm Sau").locator(".tile-meta-line")
            expect(tile).to_contain_text("Ngày 4")

            page.clock.install()
            page.clock.set_system_time(page.evaluate("() => Date.now() + 86400000"))
            page.route("**/api/**", lambda route: route.abort())
            page.evaluate("refreshAll()")
            expect(tile).to_contain_text("Ngày 5")
            page.evaluate("switchTab('path')")
            expect(page.locator("#nextDayBtn")).to_have_attribute("aria-label", "Ngày 5, hôm nay")
            expect(page.locator("#railCountNum")).to_have_text("10")
            page.locator("#nextDayBtn").click()
            expect(page.locator("#railPop h3")).to_have_text("Ngày 5")
            page.keyboard.press("Escape")
            page.locator("#railMap [data-stage='3']").click()  # a day only its number is known of
            expect(page.locator("#railPop")).to_contain_text("Đã xong · ôn lại")
        finally:
            ctx.close()
            browser.close()
