import hashlib
import time
from pathlib import Path

import pytest
import test_f9_sync_engine as f9
import test_q7_offline_first_scenarios as q7
from conftest import answer_quiz, pick_first_card
from playwright.sync_api import expect, sync_playwright

from backend.app.auth import hash_password
from backend.app.database import db_session

# Reuse fixtures from the F9/Q7 modules (module attributes, discovered by pytest here).
browser_page = f9.browser_page
logged_in_token = f9.logged_in_token
sample_subject = f9.sample_subject
https_server = q7.https_server


def show_quiz(page, question_id, subject_id, ask):
    page.evaluate("""async ([id, subject_id, ask]) => {
        const q = {id, subject_id, question: "Một tuần có bao nhiêu ngày?",
            options: ["7 ngày", "8 ngày"], correct_index: 0, repetitions: 0,
            interval_days: 0, ease_factor: 2.5, next_review_date: "2000-01-01"};
        await FocusDeckDB.saveQuestions([q]);
        state.subjects = [{id: subject_id}];
        if (ask === null) {
            state.bootstrap = {};
            await FocusDeckDB.setAskConfidence(false);
        } else {
            state.bootstrap = {ask_confidence: ask};
        }
        state.arena = StudySession.create({
            subjectId: subject_id,
            sessionId: null,
            seedRow: null,
            questions: [q],
            mode: "quiz",
        });
        closeModal("authModal");
        closeModal("moodModal");
        openModal("studyModal");
        renderArenaCard();
    }""", [question_id, subject_id, ask])


def _ensure_https_user0_token() -> str:
    with db_session(mode="immediate") as conn:
        user = conn.execute("SELECT id FROM users WHERE username = 'user-0'").fetchone()
        if not user:
            conn.execute(
                "INSERT INTO users (id, username, password_hash) VALUES ('user-0', 'user-0', ?)",
                (hash_password("SuperSecret12345!"),),
            )
        t_raw = f"token-c1b-{time.time_ns()}"
        t_hash = hashlib.sha256(t_raw.encode()).hexdigest()
        conn.execute(
            """
            INSERT INTO auth_tokens (user_id, token_hash, device_name, expires_at)
            VALUES ('user-0', ?, 'C1bOfflineDevice', datetime('now', '+30 days'))
            """,
            (t_hash,),
        )
        return t_raw


def open_offline_on_main_device(page, url):
    """Signed in as user-0 on the main device, server gone."""
    token = _ensure_https_user0_token()
    # Not the app itself: leaving it half loaded cuts many TLS connections, and Chromium then gives up on the next page.
    page.goto(f"{url}/api/health")
    page.evaluate(f"""() => {{
        localStorage.setItem('auth_token', '{token}');
        localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
        localStorage.setItem('today_mood', 'normal');
    }}""")
    page.goto(str(url), wait_until="networkidle")
    page.evaluate("""async () => {
        if (window.FocusDeskDeviceRole) {
            await FocusDeskDeviceRole.claimPrimary('SuperSecret12345!');
        }
    }""")
    page.context.set_offline(True)


@pytest.fixture
def offline_page(https_server):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(ignore_https_errors=True)
            open_offline_on_main_device(page, https_server)
            yield page
        finally:
            browser.close()


@pytest.mark.parametrize("choice,ask,width", [
    ("sure", True, 390), ("guess", True, 1280), ("unknown", True, 390),
    ("direct", False, 390), ("direct", None, 1280),
])
def test_offline_quiz(offline_page, choice, ask, width):
    page = offline_page
    page.set_viewport_size({"width": width, "height": 844 if width == 390 else 800})
    show_quiz(page, 81, 31, ask)
    assert page.evaluate("buildOfflinePathData(31).then(p => p.due_review_count)") == 1
    unknown = choice == "unknown"
    if unknown:
        page.get_by_role("button", name="Không biết").click(timeout=3000)
    else:
        page.locator("[data-idx='0'].quiz-opt").click()
    if choice in ("sure", "guess"):
        sure = page.get_by_role("button", name="Chắc chắn", exact=True)
        guess = page.get_by_role("button", name="Đoán", exact=True)
        for button in (sure, guess):
            expect(button).to_be_in_viewport(timeout=2500)
        assert not page.evaluate("FocusDeckDB.getPendingSyncEvents()")
        Path(".shots").mkdir(exist_ok=True)
        page.screenshot(path=f".shots/m-sm2-c1b-{width}.png")
        (sure if choice == "sure" else guess).evaluate("b => { b.click(); b.click() }")
        expect(sure).to_have_count(0)  # Answered: nothing left to press twice.
        expect(guess).to_have_count(0)
    feedback = page.locator("#quizFeedback")
    expect(feedback).to_contain_text("Lịch ôn sẽ tính khi đồng bộ")
    expect(page.locator(".quiz-opt.correct")).to_have_attribute("data-idx", "0")
    if unknown:
        expect(feedback).to_contain_text("Không sao, xem lại nhé")
    (event,) = page.evaluate("FocusDeckDB.getPendingSyncEvents()")
    assert event["type"] == "answer"
    payload = event["payload"]
    assert payload["mode"] == "quiz" and payload["question_id"] == 81
    assert payload["local_date"] == page.evaluate("formatLocalDate(new Date())")
    assert 0 <= payload["local_hour"] <= 23
    assert payload["selected_index"] == (None if unknown else 0)
    assert payload.get("dont_know", False) is unknown
    if choice in ("sure", "guess"):
        assert payload["confidence"] == choice
    else:
        assert "confidence" not in payload
    assert type(payload["response_ms"]) is int and 0 <= payload["response_ms"] <= 3600000
    q = page.evaluate("FocusDeckDB.get('questions', 81)")
    assert (q["last_result"], q["wrong_count"]) == (int(not unknown), int(unknown))
    assert (q["repetitions"], q["interval_days"], q["ease_factor"]) == (0, 0, 2.5)
    assert q["next_review_date"] == "2000-01-01"
    assert page.evaluate("buildOfflinePathData(31).then(p => p.due_review_count)") == 0
    if choice == "unknown":
        # This pending answer predates the session, so the session skip list alone cannot hide it.
        page.evaluate("""async () => {
            const q = await FocusDeckDB.get("questions", 81);
            await FocusDeckDB.saveQuestions([{...q, id: 82, wrong_count: 0, last_result: 1}]);
            await FocusDeckDB.saveSessions([{id: 42, subject_id: 31, day_number: 0,
                status: "active", total_questions: 1, completed_questions: 0}]);
        }""")
        for _ in range(2):
            page.evaluate("closeModal('studyModal')")
            page.evaluate("launchDaySession(31, 0, 'quiz')")
            expect(page.locator("#studyModal")).to_be_visible()
            assert page.evaluate("state.arena.questions.map(q => q.id)") == [82]


def test_offline_flashcard_ratings(offline_page):
    page = offline_page
    show_quiz(page, 81, 31, True)
    page.evaluate("""async () => {
        const q = state.arena.questions[0];
        const questions = [81, 82, 83, 84].map(id => ({
            ...q, id, flashcard_front: q.question, flashcard_back: q.options[0]
        }));
        await FocusDeckDB.saveQuestions(questions);
        state.arena = StudySession.create({
            subjectId: state.arena.subjectId,
            sessionId: null,
            seedRow: null,
            questions,
            mode: "flashcard",
        });
        renderArenaCard();
    }""")
    pick_first_card(page)
    steps = [
        ("ArrowLeft", 2000, "Quên"),
        ("ArrowRight", 14000, "Khó"),
        ("ArrowRight", 7000, "Nhớ"),
        ("ArrowRight", 1500, "Dễ"),
    ]
    for index, (key, thought_ms, expected_label) in enumerate(steps, 1):
        page.locator("#flashcardEl").click()
        page.evaluate(
            "(ms) => { StudySession.currentEntry(state.arena).thoughtMs = ms; }",
            thought_ms,
        )
        page.locator("#flashcardEl").press(key)
        page.wait_for_function("i => state.arena.index === i", arg=index)
        pill = page.locator("#fcGradePill")
        expect(pill).to_be_visible()
        expect(pill).to_have_attribute("role", "status")
        expect(pill).to_contain_text(f"{expected_label} · nghĩ {round(thought_ms / 1000)} giây")
    events = page.evaluate("FocusDeckDB.getPendingSyncEvents()")
    assert [e["payload"]["quality"] for e in events] == [1, 3, 4, 5]
    for event in events:
        payload = event["payload"]
        assert event["type"] == "answer" and payload["mode"] == "flashcard"
        assert "confidence" not in payload and "dont_know" not in payload
        assert type(payload["response_ms"]) is int and 0 <= payload["response_ms"] <= 3600000
        q = page.evaluate("id => FocusDeckDB.get('questions', id)", payload["question_id"])
        assert q["last_result"] == int(payload["quality"] >= 3)
        assert q["repetitions"] == 0 and q["next_review_date"] == "2000-01-01"


def test_server_schedule(browser_page, live_server, sample_subject):
    page = browser_page
    page.goto(live_server, wait_until="networkidle")
    subject_id = sample_subject["id"]
    with db_session(mode="immediate") as conn:
        qid = conn.execute("""
            INSERT INTO questions (user_id, subject_id, question, options_json, correct_index,
                                   explanation, flashcard_front, flashcard_back, gen_source)
            VALUES ('user-0', ?, 'Một tuần có bao nhiêu ngày?', '["7 ngày","8 ngày"]',
                    0, '7 ngày', 'Tuần', '7 ngày', 'manual')
        """, (subject_id,)).lastrowid
    show_quiz(page, qid, subject_id, True)
    answer_quiz(page, 0)
    feedback = page.locator("#quizFeedback")
    expect(feedback).to_contain_text("Ôn lại sau 1 ngày")
    q = page.evaluate("id => FocusDeckDB.get('questions', id)", qid)
    assert (q["repetitions"], q["interval_days"]) == (1, 1)
    expect(feedback).to_contain_text(f"({q['next_review_date']})")


def test_app_no_longer_depends_on_legacy_srs():
    app = Path(__file__).resolve().parents[2] / "frontend/js/app.js"
    assert "sm2Update" not in app.read_text(encoding="utf-8")
