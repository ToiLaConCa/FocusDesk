"""E2E tests for ui3-quiz (choose screen, quiz UI3 notebook/options/flame, result slip, flashcard summary)."""

import re

import pytest
from conftest import answer_quiz, pick_first_card
from playwright.sync_api import expect, sync_playwright
from test_study_session import (
    SAMPLE_DOC_A,
    IsolatedServer,
    _abort_sync,
    _launch_day,
    _read_sync_queue,
    _seed_user_and_subjects,
)

from tests.e2e.isolated_server import FIRST_SYNC


@pytest.fixture(scope="module")
def ui3_server():
    with IsolatedServer() as srv:
        token, seeded = _seed_user_and_subjects(
            srv.url,
            [("Cấu trúc dữ liệu", SAMPLE_DOC_A, 4)],
        )
        yield srv.url, token, seeded[0]


def _open_page(browser, server_url: str, token: str, width: int = 1280, height: int = 800, *, reduced_motion: bool = False):
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        service_workers="block",
        reduced_motion="reduce" if reduced_motion else "no-preference",
    )
    page = ctx.new_page()
    page.goto(server_url, wait_until="commit")
    page.evaluate(
        """([t]) => {
            localStorage.setItem('auth_token', t);
            localStorage.setItem('auth_user', JSON.stringify({ id: 'user-0', username: 'user-0' }));
            localStorage.setItem('today_mood', 'normal');
        }""",
        [token],
    )
    page.goto(server_url, wait_until="load")
    page.wait_for_function("() => window.FocusDeckDB && typeof FocusDeckDB.getAll === 'function'")
    page.evaluate("async () => { await FocusDeckDB.init(); }")
    page.wait_for_function("() => state.bootstrap !== null", timeout=5000)
    page.evaluate("""async () => {
        if (window.FocusDeskDeviceRole) {
            await FocusDeskDeviceRole.claimPrimary('SuperSecret12345!').catch(() => {});
        }
        if (typeof closeModal === 'function') {
            closeModal('authModal');
            closeModal('moodModal');
        }
    }""")
    return ctx, page


def _seed_ui3_arena(
    page,
    *,
    mode=None,
    ask_confidence: bool = True,
    streak: int = 4,
    questions: list[dict] | None = None,
    session_id: int | None = 501,
):
    default_qs = [
        {
            "id": 9501 + i,
            "subject_id": 77,
            "session_id": session_id,
            "question": f"Câu hỏi thuật toán số {i + 1}?",
            "options": ["Phương án A", "Phương án B", "Phương án C", "Phương án D"],
            "correct_index": 1,
            "explanation": f"Giải thích chi tiết cho câu {i + 1}.",
            "source_file": "algo_notes.pdf",
            "source_excerpt": f"Trích dẫn đoạn {i + 1}",
            "flashcard_front": f"Thẻ ghi nhớ số {i + 1}",
            "flashcard_back": f"Đáp án thẻ {i + 1}",
            "repetitions": 0,
            "interval_days": 0,
            "ease_factor": 2.5,
            "next_review_date": "2000-01-01",
            "is_review": i == 0,
        }
        for i in range(4)
    ]
    qs = questions if questions is not None else default_qs
    page.evaluate(FIRST_SYNC)
    page.evaluate(
        """async ([qs, mode, ask, streak, sessId]) => {
            await FocusDeckDB.clear("questions").catch(() => {});
            await FocusDeckDB.clear("sync_queue").catch(() => {});
            await FocusDeckDB.clear("sessions").catch(() => {});
            // Its 5th study day: "Ngày N" is this number, not that of the lesson (day_number 2 below).
            state.subjects = [{ id: 77, name: "Cấu trúc dữ liệu", icon: "🧠", study_days: 4, last_study_day: "2000-01-01" }];
            state.game = { level: 4, exp: 320, exp_into_level: 160, exp_for_next: 400, streak, longest_streak: Math.max(5, streak) };
            state.bootstrap = { ...(state.bootstrap || {}), ask_confidence: ask, streak };
            await FocusDeckDB.setAskConfidence(ask).catch(() => {});
            await FocusDeckDB.setMeta("bootstrap", state.bootstrap).catch(() => {});
            await FocusDeckDB.setMeta("game", state.game).catch(() => {});
            await FocusDeckDB.saveSubjects(state.subjects).catch(() => {});
            await FocusDeckDB.saveQuestions(qs).catch(() => {});
            const sess = sessId === -1
                ? { id: -1, day_number: null, offline: false, total_questions: qs.length }
                : sessId === null
                    ? null
                    : { id: sessId, subject_id: 77, day_number: 2, total_questions: qs.length, completed_questions: 0, correct_count: 0, status: "active" };
            if (sess && sessId > 0) await FocusDeckDB.saveSessions([sess]).catch(() => {});
            _openSessionArena(77, sess, qs, mode);
        }""",
        [qs, mode, ask_confidence, streak, session_id],
    )
    page.wait_for_selector("#studyModal:not(.hidden)", timeout=5000)


def _swipe_flashcard(page, direction: str = "right") -> None:
    card = page.locator("#flashcardEl")
    expect(card).to_be_visible(timeout=5000)
    if not card.evaluate("el => el.classList.contains('flipped')"):
        card.click()
        expect(card).to_have_class(re.compile(r"\bflipped\b"))
    box = card.bounding_box()
    assert box is not None
    cx = box["x"] + box["width"] * 0.5
    cy = box["y"] + box["height"] * 0.5
    dx = max(140, box["width"] * 0.45) * (-1 if direction == "left" else 1)
    index = page.evaluate("() => state.arena.index")
    page.mouse.move(cx, cy)
    page.mouse.down()
    page.mouse.move(cx + dx, cy, steps=8)
    page.mouse.up()
    page.wait_for_function("(i) => state.arena.index === i + 1", arg=index, timeout=5000)  # the next one is drawn


def test_ui3_choose_entry_points_banner_removed_controls_and_close(ui3_server):
    """Choose screen cards/colours, launchDaySession/startPracticeSession mode args, free flashcards, banner, removed parts."""
    server_url, token, subj = ui3_server
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx, page = _open_page(browser, server_url, token, 1280, 800)
        try:
            _abort_sync(page)

            # Removed APIs/elements stay absent
            removed = page.evaluate("""() => ({
                setModeType: typeof StudySession.setMode,
                modeQuiz: document.getElementById('modeQuizBtn'),
                modeFlash: document.getElementById('modeFlashBtn'),
                companion: document.getElementById('quizCompanionCard'),
                levelRing: document.getElementById('arenaLevelRing'),
                footer: document.getElementById('arenaFooter'),
            })""")
            assert removed["setModeType"] == "undefined"
            assert removed["modeQuiz"] is None and removed["modeFlash"] is None
            assert removed["companion"] is None and removed["levelRing"] is None and removed["footer"] is None

            # Day choose screen (mode=null)
            _seed_ui3_arena(page, mode=None, session_id=501)
            expect(page.locator("#lessonChoose h1")).to_have_text("Hôm nay ôn kiểu nào?")
            expect(page.locator("#lessonChoose .lesson-tag")).to_have_text("Cấu trúc dữ liệu")
            tag_vars = page.locator("#lessonChoose .lesson-tag").evaluate(
                "el => ({ c1: el.style.getPropertyValue('--c1').trim(), c2: el.style.getPropertyValue('--c2').trim() })"
            )
            assert tag_vars["c1"] and tag_vars["c2"]
            expect(page.locator("#arenaDayBadge")).to_have_text("Ngày 5")
            expect(page.locator(".lesson-way[data-way='quiz'] em")).to_have_text("4 câu · có XP")
            expect(page.locator(".lesson-way[data-way='flashcard'] em")).to_have_text("4 thẻ · không tính điểm")
            expect(page.locator("#arenaSegs")).to_be_hidden()
            expect(page.locator("#arenaCombo")).to_be_hidden()
            expect(page.locator("#arenaXpChip")).to_be_hidden()
            assert "Offline Fallback" not in page.locator("#studyModal").inner_text()

            # X closes from choose screen
            page.locator("#arenaCloseBtn").click()
            expect(page.locator("#studyModal")).to_be_hidden()

            # Practice choose screen ("Luyện tập lại") + startPracticeSession(null) vs ('quiz')
            _seed_ui3_arena(page, mode=None, session_id=-1)
            expect(page.locator("#arenaDayBadge")).to_have_text("Luyện tập lại")
            page.locator(".lesson-way[data-way='quiz']").click()
            expect(page.locator("#quizPage")).to_be_visible()
            page.locator("#arenaCloseBtn").click()

            # launchDaySession(subj, day, 'quiz') skips choose screen directly
            _launch_day(page, subj["id"], 0, mode="quiz")
            expect(page.locator("#lessonChoose")).to_have_count(0)
            expect(page.locator("#quizPage")).to_be_visible()
            page.locator("#arenaCloseBtn").click()

            # startFreeFlashcards enters flashcard directly without choose screen
            page.evaluate("([sid]) => startFreeFlashcards(sid)", [subj["id"]])
            expect(page.locator("#studyModal")).to_be_visible(timeout=5000)
            expect(page.locator("#lessonChoose")).to_have_count(0)
            expect(page.locator("#fcFanHost .fc-fan-card, #flashcardEl").first).to_be_visible(timeout=5000)
            page.locator("#arenaCloseBtn").click()
            expect(page.locator("#studyModal")).to_be_hidden()
        finally:
            ctx.close()
            browser.close()


def test_ui3_quiz_options_confidence_keys_flame_and_sync_hint(ui3_server):
    """2..6 options A-F, sibling confidence seg, keys 1-6/D/C, combo flame 6 moods + loops + pause, syncAnswer on both right/wrong."""
    server_url, token, _ = ui3_server
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx, page = _open_page(browser, server_url, token, 1280, 800)
        try:
            _abort_sync(page)
            qs = [
                {
                    "id": 9601,
                    "subject_id": 77,
                    "session_id": 501,
                    "question": "Câu 6 lựa chọn?",
                    "options": ["Opt 1", "Opt 2", "Opt 3", "Opt 4", "Opt 5", "Opt 6"],
                    "correct_index": 5,
                    "explanation": "F là đúng",
                    "source_file": "algo.pdf",
                    "source_excerpt": "Đoạn A",
                    "flashcard_front": "Q1",
                    "flashcard_back": "Opt 6",
                    "is_review": True,
                },
                {
                    "id": 9602,
                    "subject_id": 77,
                    "session_id": 501,
                    "question": "Câu 2 lựa chọn?",
                    "options": ["Đúng", "Sai"],
                    "correct_index": 0,
                    "explanation": "A là đúng",
                    "source_file": "algo.pdf",
                    "source_excerpt": "Đoạn B",
                    "flashcard_front": "Q2",
                    "flashcard_back": "Đúng",
                    "is_review": False,
                },
                {
                    "id": 9603,
                    "subject_id": 77,
                    "session_id": 501,
                    "question": "Câu 3?",
                    "options": ["One", "Two", "Three"],
                    "correct_index": 1,
                    "explanation": "Two",
                    "source_file": "algo.pdf",
                    "source_excerpt": "Đoạn C",
                    "flashcard_front": "Q3",
                    "flashcard_back": "Two",
                    "is_review": False,
                },
                {
                    "id": 9604,
                    "subject_id": 77,
                    "session_id": 501,
                    "question": "Câu 4?",
                    "options": ["X", "Y", "Z", "W"],
                    "correct_index": 2,
                    "explanation": "Z",
                    "source_file": "algo.pdf",
                    "source_excerpt": "Đoạn D",
                    "flashcard_front": "Q4",
                    "flashcard_back": "Z",
                    "is_review": False,
                },
            ]
            _seed_ui3_arena(page, mode="quiz", ask_confidence=True, questions=qs)

            # Flame starts asleep with <=2 endless CSS animations (sway + zzz; sleep has no blink)
            assert page.locator("#arenaCombo").get_attribute("data-mood") == "sleep"
            sleep_loops = page.evaluate("""() => {
                const anims = document.getAnimations().filter(a => {
                    const el = a.effect && a.effect.target;
                    return el && document.getElementById('studyModalArena').contains(el)
                        && a.effect.getComputedTiming().iterations === Infinity;
                });
                const eyeAnim = document.querySelector('#arenaCombo .eyes').getAnimations();
                return { total: anims.length, eyeInfinite: eyeAnim.filter(a => a.effect.getComputedTiming().iterations === Infinity).length };
            }""")
            assert sleep_loops["total"] <= 2 and sleep_loops["eyeInfinite"] == 0

            # Option letters A..F on 6-option question
            letters = page.locator("#quizOptions .quiz-opt-letter").all_inner_texts()
            assert letters == ["A", "B", "C", "D", "E", "F"]

            # Keyboard '6' picks option F (idx 5) -> flame mood 'think', sibling #quizConfidenceSeg mounted
            page.keyboard.press("6")
            expect(page.locator("#quizConfidenceSeg")).to_be_visible()
            assert page.locator("#arenaCombo").get_attribute("data-mood") == "think"
            assert page.evaluate("""() => {
                const row = document.querySelector("#quizOptions .quiz-opt-card[data-opt-row='5']");
                const btn = row.querySelector(".quiz-opt");
                const seg = document.getElementById("quizConfidenceSeg");
                return seg && seg.parentElement === row && !btn.contains(seg);
            }""")

            # Keyboard 'C' submits "Chắc chắn" -> combo=1 -> happy, focus moves to #arenaNextBtn
            page.keyboard.press("c")
            expect(page.locator("#quizFeedback .feedback-box")).to_be_visible(timeout=5000)
            assert page.locator("#arenaCombo").get_attribute("data-mood") == "happy"
            expect(page.locator("#arenaNextBtn")).to_be_focused()
            expect(page.locator("#arenaXp")).to_have_text("10")

            # Sync on RIGHT answer fills #reviewHint via syncAnswer
            page.evaluate("""async () => {
                FocusDeckSync.sync = async () => {};
                await FocusDeckDB.clear('sync_queue');
                const q = await FocusDeckDB.get('questions', 9601);
                await FocusDeckDB.saveQuestions([{ ...q, interval_days: 3, next_review_date: '2099-01-03' }]);
                await syncAnswer(9601, 'ev-1', document.getElementById('reviewHint'));
            }""")
            expect(page.locator("#reviewHint")).to_have_text("Ôn lại sau 3 ngày (2099-01-03)")

            # Visibilitychange / hidden modal pauses CSS animations
            page.evaluate("() => { Object.defineProperty(document, 'hidden', { configurable: true, get: () => true }); syncStudyMotionPause(); }")
            expect(page.locator("#studyModalArena")).to_have_class(re.compile(r"\bstudy-animations-paused\b"))
            page.evaluate("() => { Object.defineProperty(document, 'hidden', { configurable: true, get: () => false }); syncStudyMotionPause(); }")

            # Q2: 2 options A-B, key '1' + 'D' -> đoán trúng, combo=2 (happy)
            page.locator("#arenaNextBtn").click()
            assert page.locator("#quizOptions .quiz-opt-letter").all_inner_texts() == ["A", "B"]
            page.keyboard.press("1")
            page.keyboard.press("d")
            expect(page.locator("#quizFeedback .feedback-box")).to_contain_text("Đúng rồi, đoán trúng.")

            # Q3: right -> combo=3 -> wow!
            page.locator("#arenaNextBtn").click()
            answer_quiz(page, 1, confidence="sure")
            assert page.locator("#arenaCombo").get_attribute("data-mood") == "wow"
            active_loops = page.evaluate("""() => document.getAnimations().filter(a => {
                const el = a.effect && a.effect.target;
                return el && document.getElementById('studyModalArena').contains(el)
                    && a.effect.getComputedTiming().iterations === Infinity;
            }).length""")
            assert active_loops <= 2

            # Q4: wrong -> sad, syncAnswer ALSO updates #reviewHint on wrong answer
            page.locator("#arenaNextBtn").click()
            page.keyboard.press("1")
            page.keyboard.press("d")
            expect(page.locator("#quizFeedback .feedback-box")).to_contain_text("Chưa đúng")
            assert page.locator("#arenaCombo").get_attribute("data-mood") == "sad"
            page.evaluate("""async () => {
                FocusDeckSync.sync = async () => {};
                await FocusDeckDB.clear('sync_queue');
                const q = await FocusDeckDB.get('questions', 9604);
                await FocusDeckDB.saveQuestions([{ ...q, interval_days: 1, next_review_date: '2099-01-02' }]);
                await syncAnswer(9604, 'ev-4', document.getElementById('reviewHint'));
            }""")
            expect(page.locator("#reviewHint")).to_have_text("Ôn lại sau 1 ngày (2099-01-02)")
        finally:
            ctx.close()
            browser.close()


def test_ui3_quiz_result_slip_grades_due_and_retry_wrong(ui3_server):
    """PHIẾU KẾT QUẢ: subject/day/real streak (>0 only), wrong rows with answer, grade colours, XP count, due text, retry wrong, home."""
    server_url, token, _ = ui3_server
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx, page = _open_page(browser, server_url, token, 1280, 800)
        try:
            _abort_sync(page)
            # Case A: 1/4 (<60% -> is-red), streak=0 -> no fake streak string, offline -> pending due text
            _seed_ui3_arena(page, mode="quiz", ask_confidence=False, streak=0)
            answer_quiz(page, 1)  # right Q1
            page.locator("#arenaNextBtn").click()
            for _ in range(3):
                answer_quiz(page, 0)  # wrong Q2, Q3, Q4
                page.locator("#arenaNextBtn").click()

            expect(page.locator("#lessonDone h2")).to_have_text("PHIẾU KẾT QUẢ")
            expect(page.locator("#lessonDoneSub")).to_have_text("Cấu trúc dữ liệu · Ngày 5")
            assert "chuỗi" not in page.locator("#lessonDoneSub").inner_text()
            expect(page.locator("#lessonDone .lesson-grade")).to_have_text("1/4")
            expect(page.locator("#lessonDone .lesson-grade")).to_have_class(re.compile(r"\bis-red\b"))
            expect(page.locator("#lessonDoneXp")).to_have_text("16", timeout=3000)  # 10 + 3 x 2, as the server counts (C12)
            expect(page.locator("#lessonDoneDue")).to_have_text("Lịch ôn sẽ tính khi đồng bộ")
            assert page.locator(".lesson-slip-list li.bad").count() == 3
            expect(page.locator(".lesson-slip-list li.bad").first.locator("small")).to_have_text("Phương án B")
            expect(page.locator("#arenaLive")).to_contain_text("1/4")
            # Header combo flame is still on result screen
            expect(page.locator("#arenaCombo")).to_have_class(re.compile(r"\bis-still\b"))

            # "Ôn lại câu sai" opens 3 wrong questions, and now test >=60% (2/3 -> is-orange) with streak=5
            page.locator("#lessonRetryWrongBtn").click()
            expect(page.locator("#arenaCounter")).to_have_text("Câu 1/3")
            page.evaluate("() => { state.game.streak = 5; state.bootstrap.streak = 5; }")
            answer_quiz(page, 1)
            page.locator("#arenaNextBtn").click()
            answer_quiz(page, 1)
            page.locator("#arenaNextBtn").click()
            answer_quiz(page, 0)
            page.locator("#arenaNextBtn").click()
            expect(page.locator("#lessonDoneSub")).to_contain_text("chuỗi 5 ngày liên tiếp")
            expect(page.locator("#lessonDone .lesson-grade")).to_have_text("2/3")
            expect(page.locator("#lessonDone .lesson-grade")).to_have_class(re.compile(r"\bis-orange\b"))

            # "Ôn lại câu sai" -> 1 question -> 100% (1/1 -> is-green), retry button hidden, the due text of tomorrow
            page.locator("#lessonRetryWrongBtn").click()
            expect(page.locator("#arenaCounter")).to_have_text("Câu 1/1")
            answer_quiz(page, 1)
            page.locator("#arenaNextBtn").click()
            expect(page.locator("#lessonDone .lesson-grade")).to_have_text("1/1")
            expect(page.locator("#lessonDone .lesson-grade")).to_have_class(re.compile(r"\bis-green\b"))
            expect(page.locator("#lessonRetryWrongBtn")).to_be_hidden()
            expect(page.locator("#lessonHomeBtn")).to_be_focused()

            # "Không còn câu nào nợ" and "1 câu quay lại vào ngày mai"
            due_texts = page.evaluate("""() => {
                const tomorrow = new Date();
                tomorrow.setDate(tomorrow.getDate() + 1);
                const tStr = formatLocalDate(tomorrow);
                const later = new Date();
                later.setDate(later.getDate() + 5);
                const lStr = formatLocalDate(later);
                const text = (day) => formatDueText(FocusDeskQuizRun.due(
                    [9504], new Map([[9504, { id: 9504, next_review_date: day }]]), new Set(), formatLocalDate(new Date()), tStr));
                return [text(lStr), text(tStr)];
            }""")
            assert due_texts == ["Không còn câu nào nợ", "1 câu quay lại vào ngày mai"]

            page.locator("#lessonHomeBtn").click()
            expect(page.locator("#studyModal")).to_be_hidden()
            expect(page.locator("#page-home")).to_be_visible()
        finally:
            ctx.close()
            browser.close()


def test_ui3_a_long_slip_keeps_its_buttons_and_title_in_sight(ui3_server):
    """Ten questions make a slip longer than the window: "Ôn lại câu sai" and "Về trang chủ" stay on screen, the flame is clear of the title."""
    server_url, token, _ = ui3_server
    questions = [{
        "id": 9700 + i, "subject_id": 77, "session_id": 501, "question": f"Câu {i}: chiều cao nhỏ nhất của cây nhị phân có 7 nút là bao nhiêu tầng?",
        "options": ["2", "3", "4", "7"], "correct_index": 1, "explanation": "Cây đầy đủ.", "flashcard_front": "a", "flashcard_back": "b",
    } for i in range(1, 11)]
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            for width, height in ((1280, 720), (390, 844)):
                ctx, page = _open_page(browser, server_url, token, width, height)
                try:
                    _abort_sync(page)
                    _seed_ui3_arena(page, mode="quiz", ask_confidence=False, streak=8, questions=questions)
                    for i in range(10):
                        answer_quiz(page, 0 if i < 2 else 1)
                        if i == 0:  # reported after its wrong answer
                            page.evaluate("() => StudySession.markReported(state.arena, StudySession.currentEntry(state.arena).key)")
                        page.locator("#arenaNextBtn").click()
                    expect(page.locator("#lessonDone .lesson-grade")).to_have_text("8/10")
                    page.wait_for_timeout(350)
                    for button in ("#lessonRetryWrongBtn", "#lessonHomeBtn"):
                        expect(page.locator(button)).to_be_in_viewport(ratio=1)
                    page.evaluate("() => { document.getElementById('studyModalArena').scrollTop = 0; }")
                    for button in ("#lessonRetryWrongBtn", "#lessonHomeBtn"):
                        expect(page.locator(button)).to_be_in_viewport(ratio=1)
                    clear = page.evaluate("""() => {
                        const range = document.createRange(); range.selectNodeContents(document.querySelector('#lessonDone h2'));
                        const t = range.getBoundingClientRect(), f = document.querySelector('.lesson-hold > svg').getBoundingClientRect();
                        return f.left >= t.right || f.right <= t.left || f.bottom <= t.top || f.top >= t.bottom;
                    }""")
                    assert clear, (width, height)
                    page.locator("#lessonRetryWrongBtn").click()
                    expect(page.locator("#arenaCounter")).to_have_text("Câu 1/1")  # the reported one does not come back
                    expect(page.locator("#quizPage")).to_contain_text("Câu 2:")
                finally:
                    ctx.close()
        finally:
            browser.close()


def test_ui3_flashcard_header_back_explanation_and_summary_to_quiz(ui3_server):
    """Flashcard: header only X, x/n counter above, back shows explanation once if distinct, end summary + 'Làm trắc nghiệm'."""
    server_url, token, _ = ui3_server
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx, page = _open_page(browser, server_url, token, 390, 844)
        try:
            _abort_sync(page)
            qs = [
                {
                    "id": 9701,
                    "subject_id": 77,
                    "session_id": 501,
                    "question": "Thẻ 1?",
                    "options": ["A", "B"],
                    "correct_index": 0,
                    "explanation": "Giải thích bổ sung khác mặt sau.",
                    "flashcard_front": "Khái niệm Alpha",
                    "flashcard_back": "Mặt sau ngắn",
                },
                {
                    "id": 9702,
                    "subject_id": 77,
                    "session_id": 501,
                    "question": "Thẻ 2?",
                    "options": ["A", "B"],
                    "correct_index": 1,
                    "explanation": "Trùng lặp nội dung",
                    "flashcard_front": "Khái niệm Beta",
                    "flashcard_back": "Đáp án: Trùng lặp nội dung đầy đủ",
                },
            ]
            _seed_ui3_arena(page, mode="flashcard", questions=qs)
            expect(page.locator("#arenaCloseBtn")).to_be_visible()
            expect(page.locator("#arenaSegs")).to_be_hidden()
            expect(page.locator("#arenaCombo")).to_be_hidden()
            expect(page.locator("#arenaXpChip")).to_be_hidden()

            pick_first_card(page)
            expect(page.locator("#arenaCounter")).to_have_text("0/2 đã nhớ")

            # Back 1 includes distinct explanation once; Q2 hides duplicate explanation
            card1_front = page.locator("#flashcardEl .flashcard-face.front .fc-text").inner_text()
            expect(page.locator("#flashcardEl .flashcard-face.back .fc-excerpt")).to_have_count(
                1 if "Alpha" in card1_front else 0
            )
            _swipe_flashcard(page, "left")  # forgotten card 1
            expect(page.locator("#arenaCounter")).to_contain_text("1 cần đọc lại")

            # Remaining card 2 -> right, then retried card 1 -> right
            _swipe_flashcard(page, "right")
            _swipe_flashcard(page, "right")

            expect(page.locator("#fcDoneSummary h2")).to_have_text("Đọc xong 2 thẻ")
            expect(page.locator("#fcDoneSummary ul li")).to_have_text(card1_front)

            # "Làm trắc nghiệm" launches quiz with ALL 2 own questions
            page.locator("#fcToQuizBtn").click()
            expect(page.locator("#quizPage")).to_be_visible()
            expect(page.locator("#arenaCounter")).to_have_text("Câu 1/2")
            expect(page.locator("#arenaSegs .arena-seg")).to_have_count(2)
        finally:
            ctx.close()
            browser.close()


def _three_questions():
    return [{
        "id": 9750 + i, "subject_id": 77, "session_id": 501, "question": f"Câu hỏi số {i}?", "options": ["Sai", "Đúng"], "correct_index": 1,
        "explanation": "Vì thế.", "flashcard_front": f"Thẻ số {i}", "flashcard_back": f"Mặt sau {i}",
    } for i in (1, 2, 3)]


def _report_on_screen(page):
    """Reports the question on screen; the server's answer waits for the returned route."""
    held = []
    page.route("**/api/questions/drop", lambda route: held.append(route))
    page.locator("#arenaReportBtn").click()
    expect(page.locator("#arenaReportBtn")).to_be_disabled()
    page.wait_for_timeout(50)
    assert len(held) == 1
    return held[0]


def _let_the_report_through(page, route):
    route.fulfill(status=200, json={"ok": True})
    expect(page.locator("#toast")).to_contain_text("Đã bỏ câu hỏi này")


@pytest.mark.parametrize("when", ["ahead", "on_screen"])
def test_ui3_a_late_report_reaches_the_lesson_begun_since(ui3_server, when):
    """Two wrong answers, the second question reported; the server answers after "Ôn lại câu sai" was pressed."""
    server_url, token, _ = ui3_server
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx, page = _open_page(browser, server_url, token)
        try:
            _abort_sync(page)
            _seed_ui3_arena(page, mode="quiz", questions=_three_questions())
            for i in range(3):
                answer_quiz(page, 0 if i < 2 else 1)
                if i == 1:
                    report = _report_on_screen(page)
                page.locator("#arenaNextBtn").click()
            page.locator("#lessonRetryWrongBtn").click()
            expect(page.locator("#arenaCounter")).to_have_text("Câu 1/2")
            expect(page.locator("#quizPage")).to_contain_text("Câu hỏi số 1?")
            if when == "ahead":
                _let_the_report_through(page, report)
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/1")
                expect(page.locator("#quizPage")).to_contain_text("Câu hỏi số 1?")
            answer_quiz(page, 1)
            page.locator("#arenaNextBtn").click()
            if when == "on_screen":
                expect(page.locator("#quizPage")).to_contain_text("Câu hỏi số 2?")
                _let_the_report_through(page, report)
            expect(page.locator("#lessonDone .lesson-grade")).to_have_text("1/1")
            expect(page.locator("#lessonDone .lesson-slip-list li")).to_have_count(1)
            expect(page.locator("#lessonRetryWrongBtn")).to_be_hidden()
        finally:
            ctx.close()
            browser.close()


@pytest.mark.parametrize("answered", [False, True], ids=["thinking", "answered"])
def test_ui3_a_late_report_of_a_later_question_leaves_the_one_on_screen_alone(ui3_server, answered):
    """Six seconds of thinking, the report of the next question confirmed in the fifth: the stored time is six seconds."""
    server_url, token, _ = ui3_server
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx, page = _open_page(browser, server_url, token)
        try:
            _abort_sync(page)
            _seed_ui3_arena(page, mode="quiz", questions=_three_questions())
            for i in range(3):
                answer_quiz(page, 0 if i < 2 else 1)
                if i == 1:
                    report = _report_on_screen(page)
                page.locator("#arenaNextBtn").click()
            page.locator("#lessonRetryWrongBtn").click()
            expect(page.locator("#arenaCounter")).to_have_text("Câu 1/2")
            before = len(_read_sync_queue(page))
            page.locator("#quizOptions [data-idx='1']").click()
            page.evaluate("() => { window.__page = document.getElementById('quizPage'); StudySession.currentEntry(state.arena).shownAt -= 5000; }")
            if answered:
                answer_quiz(page, 1)
                expect(page.locator("#arenaNextBtn")).to_have_text("Câu tiếp theo")
            _let_the_report_through(page, report)
            expect(page.locator("#arenaCounter")).to_have_text("Câu 1/1")
            assert page.evaluate("() => window.__page.isConnected")
            if not answered:
                expect(page.locator("#quizOptions [data-idx='1']")).to_have_attribute("aria-pressed", "true")
                page.wait_for_timeout(1000)
                answer_quiz(page, 1)
                assert 6000 <= _read_sync_queue(page)[before]["payload"]["response_ms"] < 9000
            expect(page.locator("#arenaNextBtn")).to_have_text("Xem kết quả")
            page.locator("#arenaNextBtn").click()
            expect(page.locator("#lessonDone .lesson-grade")).to_have_text("1/1")
        finally:
            ctx.close()
            browser.close()


def test_ui3_a_late_report_does_not_leave_a_fan_with_a_card_too_many(ui3_server):
    """Another lesson, as cards, was opened meanwhile: the fan offers the cards by their place."""
    server_url, token, _ = ui3_server
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx, page = _open_page(browser, server_url, token)
        try:
            _abort_sync(page)
            _seed_ui3_arena(page, mode="quiz", questions=_three_questions())
            page.evaluate("() => { StudySession.currentEntry(state.arena).question.id = 9752; }")
            report = _report_on_screen(page)
            _seed_ui3_arena(page, mode="flashcard", questions=_three_questions())
            expect(page.locator(".fc-fan-card")).to_have_count(3)
            _let_the_report_through(page, report)
            expect(page.locator(".fc-fan-card")).to_have_count(0)
            expect(page.locator("#fcLeft")).to_have_text("2")
        finally:
            ctx.close()
            browser.close()


@pytest.mark.parametrize("pressed", [True, False], ids=["asked_again", "still_on_the_slip"])
def test_ui3_a_late_report_of_the_only_wrong_question_leaves_nothing_to_do_again(ui3_server, pressed):
    server_url, token, _ = ui3_server
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx, page = _open_page(browser, server_url, token)
        try:
            _abort_sync(page)
            _seed_ui3_arena(page, mode="quiz", questions=_three_questions())
            for i in range(3):
                answer_quiz(page, 0 if i == 1 else 1)
                if i == 1:
                    report = _report_on_screen(page)
                page.locator("#arenaNextBtn").click()
            expect(page.locator("#lessonRetryWrongBtn")).to_be_visible()
            if pressed:
                page.locator("#lessonRetryWrongBtn").click()
                expect(page.locator("#quizPage")).to_contain_text("Câu hỏi số 2?")
            _let_the_report_through(page, report)
            expect(page.locator("#lessonDone .lesson-grade")).to_have_text("2/3")
            expect(page.locator("#lessonRetryWrongBtn")).to_be_hidden()
        finally:
            ctx.close()
            browser.close()


def test_ui3_a_late_report_reaches_the_quiz_made_of_the_cards(ui3_server):
    """The last card reported while it is on screen; the server answers after "Làm trắc nghiệm" was pressed."""
    server_url, token, _ = ui3_server
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx, page = _open_page(browser, server_url, token)
        try:
            _abort_sync(page)
            _seed_ui3_arena(page, mode="flashcard", questions=_three_questions())
            pick_first_card(page)
            for _ in range(2):
                _swipe_flashcard(page, "right")
            reported = page.evaluate("() => StudySession.currentEntry(state.arena).question.id")
            report = _report_on_screen(page)
            _swipe_flashcard(page, "right")
            page.locator("#fcToQuizBtn").click()
            expect(page.locator("#arenaCounter")).to_have_text("Câu 1/3")
            _let_the_report_through(page, report)
            expect(page.locator("#arenaCounter")).to_have_text("Câu 1/2")
            assert reported not in page.evaluate("() => state.arena.questions.map((q) => q.id)")
        finally:
            ctx.close()
            browser.close()


@pytest.mark.parametrize("late", [False, True], ids=["in_time", "late"])
def test_ui3_a_forgotten_card_that_was_reported_is_not_remembered(ui3_server, late):
    """The only card, forgotten, comes back and is reported: the end does not say "0/1 đã nhớ" and "Nhớ hết" at once."""
    server_url, token, _ = ui3_server
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx, page = _open_page(browser, server_url, token)
        try:
            _abort_sync(page)
            _seed_ui3_arena(page, mode="flashcard", questions=_three_questions()[:1])
            _swipe_flashcard(page, "left")
            report = _report_on_screen(page)
            if late:
                _swipe_flashcard(page, "left")
                expect(page.locator("#fcDoneSummary ul li")).to_have_text("Thẻ số 1")
            _let_the_report_through(page, report)
            summary = page.locator("#fcDoneSummary")
            expect(summary.locator("h2")).to_have_text("Đọc xong 1 thẻ")
            expect(page.locator("#arenaCounter")).to_have_text("0/1 đã nhớ")
            expect(summary).to_contain_text("đã được báo lỗi")
            expect(summary).not_to_contain_text("Nhớ hết")
            expect(summary.locator("ul")).to_have_count(0)
        finally:
            ctx.close()
            browser.close()


def test_ui3_long_text_viewports_and_reduced_motion(ui3_server):
    """Long Vietnamese text does not overflow/clip at 390x844, 390x667, 1280x800, 1920x1080; reduced motion lands instantly."""
    server_url, token, _ = ui3_server
    long_qs = [
        {
            "id": 9801,
            "subject_id": 77,
            "session_id": 501,
            "question": "Một câu hỏi rất dài về phân tích độ phức tạp tiệm cận và tính đúng đắn bất biến vòng lặp trong thuật toán chia để trị nhiều tầng?",
            "options": [
                "Phương án A rất dài mô tả chi tiết từng bước quy nạp toán học và cận trên bất biến",
                "Phương án B rất dài giải thích trường hợp xấu nhất khi dữ liệu đầu vào đã sắp xếp ngược",
                "Phương án C mô tả chi phí bộ nhớ phụ trợ trên ngăn xếp đệ quy qua từng mức chia",
                "Phương án D mô tả cách hợp nhất kết quả từ các bài toán con độc lập không giao nhau",
                "Phương án E mô tả chi phí hoán đổi phần tử trong mảng phân hoạch tại chỗ",
                "Phương án F mô tả trường hợp cân bằng hoàn hảo với cây nhị phân đầy đủ",
            ],
            "correct_index": 0,
            "explanation": "Giải thích rất dài để kiểm tra không tràn ngang hay bị che khuất bởi bất kỳ nút nào trên cả màn hình nhỏ lẫn màn hình lớn.",
            "source_file": "tai_lieu_giai_thuat_chuong_03_phan_tich_do_phuc_tap.pdf",
            "source_excerpt": "Trích dẫn rất dài minh họa cho trường hợp văn bản nguồn kéo xuống nhiều dòng trên điện thoại.",
            "flashcard_front": "Front dài",
            "flashcard_back": "Back dài",
            "is_review": True,
        }
    ]
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            for width, height in ((390, 844), (390, 667), (1280, 800), (1920, 1080)):
                ctx, page = _open_page(browser, server_url, token, width, height, reduced_motion=(width == 390 and height == 667))
                try:
                    _abort_sync(page)
                    _seed_ui3_arena(page, mode="quiz", ask_confidence=True, questions=long_qs)
                    if width == 390 and height == 667:
                        assert page.evaluate("() => FocusDeskMotion.calm()") is True
                        expect(page.locator("#studyModalArena")).to_have_class(re.compile(r"\bstudy-animations-paused\b"))

                    page.locator("#quizOptions .quiz-opt[data-idx='0']").click()
                    sizes = page.locator("#quizConfidenceSeg button").evaluate_all("(els) => els.map((el) => [el.offsetWidth, el.offsetHeight])")
                    assert len(sizes) == 2 and all(w >= 44 and h >= 44 for w, h in sizes), (width, height, sizes)
                    page.locator("#quizConfidenceSeg .quiz-conf-sure").click()
                    expect(page.locator("#arenaNextBtn")).to_be_visible(timeout=5000)
                    page.wait_for_timeout(350)  # the slip has come up
                    # Without scrolling: the way on is on screen. On a phone the slip is stuck to the bottom, as in the mockup;
                    # scrolled to the end, it covers nothing.
                    expect(page.locator("#arenaNextBtn")).to_be_in_viewport(ratio=1)
                    page.evaluate("() => { const ma = document.querySelector('#studyModal .modal-arena'); ma.scrollTop = ma.scrollHeight; }")

                    layout = page.evaluate("""() => {
                        const ma = document.querySelector('#studyModal .modal-arena');
                        const qR = document.getElementById('quizPage').getBoundingClientRect();
                        const fbR = document.querySelector('#quizFeedback .feedback-box').getBoundingClientRect();
                        const nextR = document.getElementById('arenaNextBtn').getBoundingClientRect();
                        const optRects = Array.from(document.querySelectorAll('#quizOptions .quiz-opt')).map(el => el.getBoundingClientRect());
                        const optsTop = Math.min(...optRects.map(r => r.top));
                        const optsBottom = Math.max(...optRects.map(r => r.bottom));
                        return {
                            overflowDoc: document.documentElement.scrollWidth > window.innerWidth,
                            overflowModal: ma.scrollWidth > ma.clientWidth,
                            fbClippedLeftOrRight: fbR.left < 0 || fbR.right > window.innerWidth + 1,
                            nextReachable: nextR.height >= 44 && nextR.width >= 44,
                            qOverlapsFb: qR.bottom > fbR.top + 2 && qR.left < fbR.right && fbR.left < qR.right,
                            optsOverlapFb: optsBottom > fbR.top + 2 && optsTop < fbR.bottom - 2 && Math.max(...optRects.map(r => r.right)) > fbR.left && Math.min(...optRects.map(r => r.left)) < fbR.right,
                        };
                    }""")
                    assert not layout["overflowDoc"], f"Doc overflow at {width}x{height}: {layout}"
                    assert not layout["overflowModal"], f"Modal overflow at {width}x{height}: {layout}"
                    assert not layout["fbClippedLeftOrRight"], f"Feedback clipped at {width}x{height}: {layout}"
                    assert layout["nextReachable"], f"Next btn invalid at {width}x{height}: {layout}"
                    assert not layout["qOverlapsFb"] and not layout["optsOverlapFb"], f"Overlap at {width}x{height}: {layout}"
                finally:
                    ctx.close()
        finally:
            browser.close()


def test_ui3_the_lesson_is_a_page_not_a_box(ui3_server):
    """Fish 24/12: the old quiz box is gone. Nothing of the page behind shows, the head is at the top, the dock stays on wide screens."""
    server_url, token, _ = ui3_server
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            for width, height in ((1280, 800), (1920, 1080), (390, 844)):
                ctx, page = _open_page(browser, server_url, token, width, height)
                try:
                    _abort_sync(page)
                    _seed_ui3_arena(page, mode="quiz")
                    page.wait_for_timeout(350)
                    look = page.evaluate("""() => {
                        const back = document.getElementById('studyModal'), box = document.getElementById('studyModalArena');
                        const b = back.getBoundingClientRect(), c = getComputedStyle(box), nav = document.querySelector('.bottom-nav').getBoundingClientRect();
                        const on = (x, y) => Boolean(document.elementFromPoint(x, y)?.closest('#studyModal'));
                        return {
                            covers: b.left <= 0 && b.top <= 0 && b.right >= innerWidth && b.bottom >= innerHeight,
                            colour: getComputedStyle(back).backgroundColor,
                            box: [c.borderTopWidth, c.boxShadow, c.backgroundColor, c.borderTopLeftRadius],
                            corners: [on(3, 3), on(innerWidth - 3, 3), on(3, innerHeight - 3)],
                            head: document.querySelector('.arena-top').getBoundingClientRect().top,
                            dock: nav.height > 0 && Boolean(document.elementFromPoint(nav.left + 60, nav.top + nav.height / 2)?.closest('.bottom-nav')),
                            clear: nav.height === 0 || box.getBoundingClientRect().bottom <= nav.top,
                        };
                    }""")
                    assert look["covers"] and re.fullmatch(r"rgb\(\d+, \d+, \d+\)", look["colour"]), look  # no alpha: nothing shows through
                    assert look["box"] == ["0px", "none", "rgba(0, 0, 0, 0)", "0px"], look
                    assert look["corners"] == [True, True, True], look
                    assert look["head"] <= 40, look
                    assert look["dock"] == (width > 760) and look["clear"], look
                finally:
                    ctx.close()
        finally:
            browser.close()


def test_ui3_a_long_explanation_scrolls_inside_the_slip(ui3_server):
    """An explanation with a reason for every wrong option (CONTRACT C24): the reasons open on demand, the buttons stay on screen."""
    server_url, token, _ = ui3_server
    wrong = "\n".join(f"- Lựa chọn {i}: " + "người học hay nhầm hai khái niệm gần nhau. " * 6 for i in (1, 3, 4))
    q = {
        "id": 9801, "subject_id": 77, "session_id": 501, "question": "Đoạn code in ra gì?\na = [1]\nprint(a)",
        "options": ["Lựa chọn 1", "Lựa chọn 2", "Lựa chọn 3", "Lựa chọn 4"], "correct_index": 1,
        "explanation": "Vì a là danh sách.\n\nVì sao các lựa chọn khác sai:\n" + wrong,
        "flashcard_front": "a là gì?", "flashcard_back": "Danh sách",
    }
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            for width, height in ((390, 667), (390, 844), (1280, 720)):
                ctx, page = _open_page(browser, server_url, token, width, height)
                try:
                    _abort_sync(page)
                    _seed_ui3_arena(page, mode="quiz", ask_confidence=False, questions=[q])
                    page.locator("#quizOptions .quiz-opt[data-idx='0']").click()
                    expect(page.locator(".feedback-explanation").first).to_have_text("Vì a là danh sách.")
                    reasons = page.locator(".feedback-wrong p")
                    expect(reasons).to_be_hidden()
                    page.locator(".feedback-wrong summary").click()
                    expect(reasons).to_be_visible()
                    expect(reasons).to_contain_text("Lựa chọn 4: người học")
                    page.wait_for_timeout(350)
                    expect(page.locator("#arenaNextBtn")).to_be_in_viewport(ratio=1)
                    assert page.locator(".feedback-text").evaluate("(el) => el.scrollHeight > el.clientHeight + 1"), (width, height)
                finally:
                    ctx.close()

            ctx, page = _open_page(browser, server_url, token, 390, 844)
            try:
                _abort_sync(page)
                _seed_ui3_arena(page, mode="flashcard", questions=[q])
                expect(page.locator("#flashcardEl .flashcard-face.back .fc-excerpt")).to_have_text("Vì a là danh sách.")
            finally:
                ctx.close()
        finally:
            browser.close()
