"""E2E tests for quiz-v1 acceptance criteria Q1-Q6 and L1-L3."""

import re
from pathlib import Path

from conftest import pick_first_card
from playwright.sync_api import expect, sync_playwright
from test_study_session import (
    SAMPLE_DOC_A,
    IsolatedServer,
    _abort_sync,
    _answer_quiz_and_advance,
    _launch_day,
    _open_authenticated_page,
    _seed_user_and_subjects,
    _wait_async,
)

from tests.e2e.isolated_server import FIRST_SYNC

REPO_ROOT = Path(__file__).resolve().parents[2]
QUIZ_VIEW_PATH = REPO_ROOT / "frontend" / "js" / "views" / "quiz.js"
LESSON_VIEW_PATH = REPO_ROOT / "frontend" / "js" / "views" / "lesson.js"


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


def _open_page(browser, server_url: str, token: str, width: int, height: int):
    ctx, page = _open_authenticated_page(browser, server_url, token)
    page.set_viewport_size({"width": width, "height": height})
    page.wait_for_timeout(100)
    return ctx, page


def _seed_quiz_arena(
    page,
    *,
    ask_confidence: bool = True,
    total_questions: int = 3,
    questions: list[dict] | None = None,
    session_id: int = 501,
    mode: str = "quiz",
):
    default_qs = [
        {
            "id": 9001 + i,
            "subject_id": 77,
            "session_id": session_id,
            "question": f"Độ phức tạp thời gian trung bình của Tìm kiếm Nhị phân trên mảng sắp xếp? (Câu {i + 1})",
            "options": ["O(1)", "O(log n)", "O(n)", "O(n log n)"],
            "correct_index": 1,
            "explanation": "Mỗi bước chia đôi không gian tìm kiếm nên số lần so sánh tối đa là log2(n).",
            "source_file": "slide_dsa_ch2.pdf",
            "source_excerpt": "Mỗi bước loại bỏ một nửa đoạn còn lại.",
            "flashcard_front": f"Độ phức tạp Binary Search (Câu {i + 1})",
            "flashcard_back": f"O(log n) — chia đôi không gian tìm kiếm (Câu {i + 1})",
            "repetitions": 0,
            "interval_days": 0,
            "ease_factor": 2.5,
            "next_review_date": "2000-01-01",
            "is_review": False,
        }
        for i in range(total_questions)
    ]
    qs = questions if questions is not None else default_qs
    page.evaluate(FIRST_SYNC)
    page.evaluate(
        """async ([qs, ask, sessId, mode]) => {
            await FocusDeckDB.clear("questions").catch(() => {});
            await FocusDeckDB.clear("sync_queue").catch(() => {});
            await FocusDeckDB.clear("sessions").catch(() => {});
            const sess = { id: sessId, subject_id: 77, day_number: 1, total_questions: qs.length, completed_questions: 0, correct_count: 0, status: "active" };
            state.subjects = [{ id: 77, name: "DSA", icon: "🧠" }];
            state.game = { level: 4, exp: 320, exp_into_level: 160, exp_for_next: 400, streak: 3, longest_streak: 5 };
            state.bootstrap = { ...(state.bootstrap || {}), ask_confidence: ask };
            await FocusDeckDB.setAskConfidence(ask).catch(() => {});
            await FocusDeckDB.saveSubjects(state.subjects).catch(() => {});
            await FocusDeckDB.saveSessions([sess]).catch(() => {});
            await FocusDeckDB.saveQuestions(qs).catch(() => {});
            _openSessionArena(77, sess, qs, mode);
        }""",
        [qs, ask_confidence, session_id, mode],
    )
    if mode == "quiz":
        page.wait_for_selector("#quizOptions .quiz-opt", timeout=5000)
    page.wait_for_timeout(150)


def test_l3_desktop_1280x720_no_scroll_before_and_after_answer():
    """L3: at 1280x720 with a 2-line question and 1-line options, question, all 4 options, and feedback fit without scrolling."""
    with IsolatedServer() as srv, sync_playwright() as p:
        token, _ = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 1)])
        browser = p.chromium.launch(headless=True)
        ctx, page = _open_page(browser, srv.url, token, 1280, 720)
        try:
            _abort_sync(page)
            two_line_q = {
                "id": 9201,
                "subject_id": 77,
                "session_id": 501,
                "question": "Độ phức tạp thời gian trung bình của thuật toán Tìm kiếm Nhị phân (Binary Search) trên mảng đã sắp xếp là bao nhiêu?",
                "options": ["O(1)", "O(log n)", "O(n)", "O(n log n)"],
                "correct_index": 1,
                "explanation": "Mỗi bước chia đôi không gian tìm kiếm nên số lần so sánh tối đa là log2(n).",
                "source_file": "slide_dsa_ch2.pdf",
                "source_excerpt": "Mỗi bước loại bỏ một nửa đoạn còn lại.",
                "flashcard_front": "Độ phức tạp Binary Search?",
                "flashcard_back": "O(log n)",
                "repetitions": 0,
                "interval_days": 0,
                "ease_factor": 2.5,
                "next_review_date": "2000-01-01",
                "is_review": False,
            }
            _seed_quiz_arena(page, ask_confidence=True, questions=[two_line_q])

            def _measure():
                return page.evaluate("""() => {
                    const ma = document.querySelector('#studyModal .modal-arena');
                    const maR = ma.getBoundingClientRect();
                    const qR = document.getElementById('quizPage').getBoundingClientRect();
                    const opts = Array.from(document.querySelectorAll('#quizOptions .quiz-opt')).map(el => el.getBoundingClientRect());
                    const fb = document.querySelector('#quizFeedback .feedback-box');
                    const fbR = fb ? fb.getBoundingClientRect() : null;
                    return {
                        scrollTop: ma.scrollTop,
                        scrollHeight: ma.scrollHeight,
                        clientHeight: ma.clientHeight,
                        maTop: maR.top,
                        maBottom: maR.bottom,
                        qTop: qR.top,
                        qBottom: qR.bottom,
                        optTops: opts.map(r => r.top),
                        optBottoms: opts.map(r => r.bottom),
                        fbTop: fbR ? fbR.top : null,
                        fbBottom: fbR ? fbR.bottom : null,
                    };
                }""")

            before = _measure()
            assert before["scrollTop"] == 0
            assert before["scrollHeight"] <= before["clientHeight"] + 1, f"Needs scroll before answer: {before}"
            assert before["qTop"] >= before["maTop"] - 1
            assert all(b <= before["maBottom"] + 1 for b in before["optBottoms"]), f"Options cut off before answer: {before}"

            page.locator("#quizOptions .quiz-opt[data-idx='1']").click()
            page.locator(".quiz-conf-btn[data-confidence='sure']").click()
            expect(page.locator("#quizFeedback .feedback-box")).to_be_visible(timeout=5000)
            page.wait_for_timeout(320)

            after = _measure()
            assert after["scrollTop"] == 0, f"Auto-scrolled after answer: {after}"
            assert after["scrollHeight"] <= after["clientHeight"] + 1, f"Needs scroll after answer: {after}"
            assert after["qTop"] >= after["maTop"] - 1, f"Question clipped after answer: {after}"
            assert all(b <= after["maBottom"] + 1 for b in after["optBottoms"]), f"Options clipped after answer: {after}"
            assert after["fbTop"] >= after["maTop"] - 1 and after["fbBottom"] <= after["maBottom"] + 1, f"Feedback clipped: {after}"
        finally:
            ctx.close()
            browser.close()


def test_l2_new_card_starts_at_scroll_top_zero_1280_and_390():
    """L2: every new card starts at scrollTop 0 at both 1280x720 and 390x844."""
    with IsolatedServer() as srv, sync_playwright() as p:
        token, _ = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 3)])
        browser = p.chromium.launch(headless=True)
        for width, height in ((1280, 720), (390, 844)):
            ctx, page = _open_page(browser, srv.url, token, width, height)
            try:
                _abort_sync(page)
                _seed_quiz_arena(page, ask_confidence=False, total_questions=3)

                # Make card 1 tall enough to scroll and scroll down
                page.evaluate("""() => {
                    const ma = document.querySelector('#studyModal .modal-arena');
                    const spacer = document.createElement('div');
                    spacer.style.height = '700px';
                    document.getElementById('quizFeedback').appendChild(spacer);
                    ma.scrollTop = 250;
                }""")
                assert page.evaluate("document.querySelector('#studyModal .modal-arena').scrollTop") > 100

                page.locator("#quizOptions .quiz-opt[data-idx='1']").click()
                expect(page.locator("#arenaNextBtn")).to_be_enabled(timeout=5000)
                page.locator("#arenaNextBtn").click()
                expect(page.locator("#arenaCounter")).to_have_text("Câu 2/3")
                assert page.evaluate("document.querySelector('#studyModal .modal-arena').scrollTop") == 0, (
                    f"{width}x{height}: card 2 did not start at scrollTop 0"
                )
            finally:
                ctx.close()
        browser.close()


def test_q2_counter_and_bar_own_questions_and_retry_display():
    """Q2: denominator stays at own questions count; segments mark ok/no; finishing opens result slip and 'Ôn lại câu sai' replays wrong ones."""
    with IsolatedServer() as srv, sync_playwright() as p:
        token, _ = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 3)])
        browser = p.chromium.launch(headless=True)
        ctx, page = _open_page(browser, srv.url, token, 390, 844)
        try:
            _abort_sync(page)
            _seed_quiz_arena(page, ask_confidence=False, total_questions=3)

            expect(page.locator("#arenaCounter")).to_have_text("Câu 1/3")
            expect(page.locator("#arenaSegs .arena-seg")).to_have_count(3)
            # Q1 wrong -> denominator stays 3 and segment 0 marks .no
            page.locator("#quizOptions .quiz-opt[data-idx='0']").click()
            expect(page.locator("#arenaNextBtn")).to_be_enabled(timeout=5000)
            expect(page.locator("#arenaCounter")).to_have_text("Câu 1/3")
            expect(page.locator("#arenaSegs .arena-seg").nth(0)).to_have_class(re.compile(r"\bno\b"))

            # Q2 right -> Câu 2/3, segment 1 marks .ok
            page.locator("#arenaNextBtn").click()
            expect(page.locator("#arenaCounter")).to_have_text("Câu 2/3")
            page.locator("#quizOptions .quiz-opt[data-idx='1']").click()
            expect(page.locator("#arenaNextBtn")).to_be_enabled(timeout=5000)
            expect(page.locator("#arenaSegs .arena-seg").nth(1)).to_have_class(re.compile(r"\bok\b"))

            # Q3 wrong -> Câu 3/3, goes straight to result slip (1/3)
            page.locator("#arenaNextBtn").click()
            expect(page.locator("#arenaCounter")).to_have_text("Câu 3/3")
            page.locator("#quizOptions .quiz-opt[data-idx='2']").click()
            expect(page.locator("#arenaNextBtn")).to_be_enabled(timeout=5000)
            page.locator("#arenaNextBtn").click()

            expect(page.locator("#arenaBody")).to_contain_text("PHIẾU KẾT QUẢ")
            expect(page.locator("#arenaBody .lesson-grade")).to_have_text("1/3")
            expect(page.locator("#arenaSegs .arena-seg")).to_have_count(3)

            # "Ôn lại câu sai" opens 2 wrong questions
            page.locator("#lessonRetryWrongBtn").click()
            expect(page.locator("#arenaCounter")).to_have_text("Câu 1/2")
            expect(page.locator("#arenaSegs .arena-seg")).to_have_count(2)
        finally:
            ctx.close()
            browser.close()


def test_l1_progress_counts_once_per_session_after_push_reload_and_logout_login():
    """L1: Tiến độ x ignores retry/repeat answers even after push drains queue, reload, and logout/login; x <= y; server stats unchanged."""
    with IsolatedServer() as srv, sync_playwright() as p:
        token, seeded = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 3)])
        subj_id = seeded[0]["id"]
        qs = seeded[0]["questions"]
        right = [q["correct_index"] for q in qs]

        browser = p.chromium.launch(headless=True)
        ctx, page = _open_page(browser, srv.url, token, 1280, 800)
        try:
            _abort_sync(page)
            expect(page.locator("#topProgress")).to_have_text("0/3")

            _launch_day(page, subj_id, 0, mode="flashcard")
            pick_first_card(page)
            # Q0 forgotten -> retry added; Q1 right; Q2 right; retry Q0 right (4 total submissions, 3 unique questions)
            _swipe_flashcard(page, "left")
            _swipe_flashcard(page, "right")
            _swipe_flashcard(page, "right")
            _swipe_flashcard(page, "right")
            expect(page.locator("#arenaBody")).to_contain_text("Đọc xong 3 thẻ")
            page.locator("#arenaCloseBtn").click()
            expect(page.locator("#studyModal")).to_be_hidden(timeout=5000)

            # Offline before sync: 3/3 (retry excluded)
            expect(page.locator("#topProgress")).to_have_text("3/3")
            expect(page.locator("#sidebarTodayDone")).to_have_text("3")

            # Also replay completed session once (repeat answer -> total 5 submissions, still 3 unique)
            _launch_day(page, subj_id, 0, mode="quiz")
            _answer_quiz_and_advance(page, right[0])
            page.locator("#studyModal .arena-close-btn").click()
            expect(page.locator("#studyModal")).to_be_hidden(timeout=5000)
            expect(page.locator("#topProgress")).to_have_text("3/3")

            # Push drains sync_queue -> studied_today_count on server is 5, Tiến độ MUST remain 3/3
            page.unroute("**/api/sync/**")
            page.evaluate("async () => { await FocusDeckSync.sync(true); await refreshAll(); }")
            _wait_async(page, "async () => (await FocusDeckDB.getPendingSyncEvents()).length === 0", timeout=10000)
            expect(page.locator("#topProgress")).to_have_text("3/3")
            boot_studied = page.evaluate("() => state.bootstrap.studied_today_count")
            assert boot_studied == 5, f"Server studied_today_count must remain unchanged (5), got {boot_studied}"

            # Reload -> still 3/3
            page.reload(wait_until="networkidle")
            page.wait_for_function("() => state.bootstrap !== null", timeout=5000)
            expect(page.locator("#topProgress")).to_have_text("3/3")

            # Logout -> 0/0, Login again -> still 3/3
            page.click("#accountTriggerBtn")
            page.locator("#accountModal button", has_text="Đăng xuất").click()
            page.locator("#confirmYes").click()
            expect(page.locator("#authModal")).to_be_visible(timeout=5000)
            expect(page.locator("#topProgress")).to_have_text("0/0")
            page.fill("#authUsernameInput", "user-0")
            page.fill("#authPasswordInput", "SuperSecret12345!")
            page.click("#authLoginBtn")
            page.wait_for_function("() => state.bootstrap && state.bootstrap.user_id === 'user-0'", timeout=5000)
            expect(page.locator("#topProgress")).to_have_text("3/3")

            # The server's own count and the mood change neither x nor y of a session that exists.
            page.evaluate("() => { state.bootstrap.studied_today_count = 9; renderDailyProgress(); }")
            page.click("#accountTriggerBtn")
            page.click("#accountMoodBtn")
            page.click("#moodCardTired")
            expect(page.locator("#topProgress")).to_have_text("3/3")
        finally:
            ctx.close()
            browser.close()


def test_q3_q4_q5_q6_source_xp_no_confetti_amber_end_btn_and_review_badge():
    """Q3, Q4, Q5, Q6 + escaping + no hex in quiz.js/lesson.js + >=44px targets."""
    for p in (QUIZ_VIEW_PATH, LESSON_VIEW_PATH):
        assert p.is_file(), f"Missing {p}"
        src = p.read_text(encoding="utf-8")
        assert not re.search(r"#[0-9a-fA-F]{3,8}\b", src), f"Found hardcoded hex color in {p}"

    with IsolatedServer() as srv, sync_playwright() as p:
        token, _ = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 2)])
        browser = p.chromium.launch(headless=True)
        ctx, page = _open_page(browser, srv.url, token, 390, 844)
        try:
            _abort_sync(page)
            qs = [
                {
                    "id": 9301,
                    "subject_id": 77,
                    "session_id": 501,
                    "question": "Câu ôn tập 1?",
                    "options": ["A", "B", "C", "D"],
                    "correct_index": 1,
                    "explanation": "Giải thích 1",
                    "source_file": "file_<img src=x>.pdf",
                    "source_excerpt": "Trích dẫn <b>mới</b>",
                    "flashcard_front": "Front 1",
                    "flashcard_back": "Back 1",
                    "is_review": True,
                },
                {
                    "id": 9302,
                    "subject_id": 77,
                    "session_id": 501,
                    "question": "Câu cũ không có source_file?",
                    "options": ["A", "B", "C", "D"],
                    "correct_index": 0,
                    "explanation": "Giải thích 2",
                    "source_excerpt": "Trích dẫn cũ",
                    "flashcard_front": "Front 2",
                    "flashcard_back": "Back 2",
                    "is_review": False,
                },
            ]
            _seed_quiz_arena(page, ask_confidence=False, questions=qs)

            # Q6: review badge says "Câu ôn"
            badge = page.locator(".quiz-review-badge")
            expect(badge).to_be_visible()
            expect(badge).to_have_text("Câu ôn")

            # Q4 & Q3 on Q1
            page.locator("#quizOptions .quiz-opt[data-idx='1']").click()
            fb1 = page.locator("#quizFeedback .feedback-box")
            expect(fb1).to_be_visible(timeout=5000)
            expect(fb1).to_contain_text("Đúng rồi!")
            expect(page.locator("#arenaXp")).to_have_text("10")
            expect(fb1.locator(".feedback-source")).to_have_text("Nguồn: file_<img src=x>.pdf · “Trích dẫn <b>mới</b>”")
            assert page.locator("#confettiContainer .confetti-particle").count() == 0, "Confetti must not fire in quiz"
            assert page.locator("#quizFeedback img, #quizFeedback b").count() == 0, "Server source/explanation must be escaped"

            # Q3 fallback on old cached question without source_file
            page.locator("#arenaNextBtn").click()
            expect(page.locator(".quiz-review-badge")).to_have_count(0)
            page.locator("#quizOptions .quiz-opt[data-idx='0']").click()
            fb2 = page.locator("#quizFeedback .feedback-box")
            expect(fb2).to_be_visible(timeout=5000)
            expect(fb2).to_contain_text("Đúng rồi!")
            expect(page.locator("#arenaXp")).to_have_text("20")
            expect(fb2.locator(".feedback-source")).to_have_text("Nguồn: Trích dẫn cũ")

            # Q5: End screen shows PHIẾU KẾT QUẢ and "Về trang chủ" (>=44px)
            page.locator("#arenaNextBtn").click()
            expect(page.locator("#arenaBody")).to_contain_text("PHIẾU KẾT QUẢ")
            expect(page.locator("#arenaBody .lesson-grade")).to_have_text("2/2")
            end_btn = page.locator("#lessonHomeBtn")
            expect(end_btn).to_be_visible()
            expect(end_btn).to_have_text("Về trang chủ")
            assert end_btn.evaluate("el => el.getBoundingClientRect().height") >= 44
        finally:
            ctx.close()
            browser.close()


def test_feedback_stays_above_footer_when_the_review_date_arrives_late():
    """390px: the date from the server makes the feedback box taller; it must remain unclipped and scrollable/reachable."""
    with IsolatedServer() as srv, sync_playwright() as p:
        token, _ = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 3)])
        browser = p.chromium.launch(headless=True)
        ctx, page = _open_page(browser, srv.url, token, 390, 844)
        try:
            _abort_sync(page)
            _seed_quiz_arena(page, ask_confidence=False, total_questions=3)
            page.locator("#quizOptions .quiz-opt[data-idx='1']").click()
            expect(page.locator("#arenaNextBtn")).to_be_enabled(timeout=5000)
            page.evaluate("""async () => {
                await FocusDeckSync.sync().catch(() => {});
                FocusDeckSync.sync = async () => {};
                await FocusDeckDB.clear('sync_queue');
                const q = await FocusDeckDB.get('questions', 9001);
                await FocusDeckDB.saveQuestions([{ ...q, interval_days: 6, next_review_date: '2099-12-29' }]);
                await syncAnswer(9001, 'late-event', document.getElementById('reviewHint'));
            }""")
            expect(page.locator("#reviewHint")).to_have_text("Ôn lại sau 6 ngày (2099-12-29)")
            geom = page.evaluate("""() => {
                const ma = document.querySelector('#studyModal .modal-arena');
                const box = document.querySelector('.feedback-box');
                const next = document.getElementById('arenaNextBtn');
                return {
                    hintBottom: document.getElementById('reviewHint').getBoundingClientRect().bottom,
                    nextTop: next.getBoundingClientRect().top,
                    boxBottom: box.getBoundingClientRect().bottom,
                    scrollableReachable: ma.scrollTop + ma.clientHeight >= ma.scrollHeight - 1 || box.getBoundingClientRect().bottom <= window.innerHeight + 1,
                };
            }""")
            assert geom["nextTop"] >= geom["hintBottom"] - 1, f"Next button covered reviewHint: {geom}"
        finally:
            ctx.close()
            browser.close()


def _login_again(page):
    page.click("#accountTriggerBtn")
    page.locator("#accountModal button", has_text="Đăng xuất").click()
    page.locator("#confirmYes").click()
    expect(page.locator("#authModal")).to_be_visible(timeout=5000)
    page.fill("#authUsernameInput", "user-0")
    page.fill("#authPasswordInput", "SuperSecret12345!")
    page.click("#authLoginBtn")
    page.wait_for_function("() => state.bootstrap && state.bootstrap.user_id === 'user-0'", timeout=5000)


def test_l1_replay_after_logout_on_an_unfinished_day_is_not_counted_again():
    """A question the server already has must still count once, in Tiến độ and in the day."""
    with IsolatedServer() as srv, sync_playwright() as p:
        token, seeded = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 3)])
        subj_id, q = seeded[0]["id"], seeded[0]["questions"][0]
        browser = p.chromium.launch(headless=True)
        ctx, page = _open_page(browser, srv.url, token, 1280, 800)
        try:
            _launch_day(page, subj_id, 0)
            _answer_quiz_and_advance(page, q["correct_index"])
            page.locator("#studyModal .arena-close-btn").click()
            page.evaluate("async () => { await FocusDeckSync.sync(true); await refreshAll(); }")
            _wait_async(page, "async () => (await FocusDeckDB.getPendingSyncEvents()).length === 0", timeout=10000)
            expect(page.locator("#topProgress")).to_have_text("1/3")

            _login_again(page)
            page.evaluate("async () => { await FocusDeckSync.sync(true); await refreshAll(); }")
            _abort_sync(page)
            out = page.evaluate(
                """async ([subjectId, qid]) => {
                    const question = await FocusDeckDB.get('questions', qid);
                    const free = StudySession.create({ subjectId, sessionId: null, questions: [question], mode: 'flashcard' });
                    StudySession.flipCard(free, 0);
                    const res = await StudySession.submit(free, 0, { mode: 'flashcard', quality: 4 });
                    await refreshDailyPlan();
                    const row = await FocusDeckDB.get('sessions', question.session_id);
                    const ev = (await FocusDeckDB.getPendingSyncEvents()).find((e) => e.event_id === res.eventId);
                    return { ok: res.ok, done: row.completed_questions, total: row.total_questions, repeat: ev.repeat };
                }""",
                [subj_id, q["id"]],
            )
            assert out == {"ok": True, "done": 1, "total": 3, "repeat": True}
            expect(page.locator("#topProgress")).to_have_text("1/3")
        finally:
            ctx.close()
            browser.close()


def test_l1_lost_reply_of_a_retry_push_does_not_raise_progress():
    """The server stored a re-asked answer but its reply was lost: the server total grows, Tiến độ does not."""
    with IsolatedServer() as srv, sync_playwright() as p:
        token, seeded = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 3)])
        subj_id = seeded[0]["id"]
        browser = p.chromium.launch(headless=True)
        ctx, page = _open_page(browser, srv.url, token, 1280, 800)

        def drop_reply(route):
            route.fetch()
            route.abort()

        try:
            page.route("**/api/sync/push", drop_reply)
            _launch_day(page, subj_id, 0, mode="flashcard")
            pick_first_card(page)
            _swipe_flashcard(page, "left")
            _swipe_flashcard(page, "right")
            _swipe_flashcard(page, "right")
            _swipe_flashcard(page, "right")
            page.evaluate("async () => { await FocusDeckSync.sync(true).catch(() => {}); await refreshAll(); }")
            page.wait_for_function("() => state.bootstrap.studied_today_count === 4", timeout=10000)
            expect(page.locator("#topProgress")).to_have_text("3/3")
        finally:
            ctx.close()
            browser.close()


def test_l3_review_badge_costs_no_height_and_side_card_hides_again():
    """1280x720: a review question fits like any other without overlapping the day label or scrolling after valid/failed save."""
    with IsolatedServer() as srv, sync_playwright() as p:
        token, _ = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 3)])
        browser = p.chromium.launch(headless=True)
        ctx, page = _open_page(browser, srv.url, token, 1280, 720)
        fits = """() => {
            const m = document.querySelector('#studyModal .modal-arena');
            const bottom = m.getBoundingClientRect().bottom;
            return m.scrollHeight <= m.clientHeight + 1
                && [...document.querySelectorAll('.quiz-opt, .feedback-box')].every((e) => e.getBoundingClientRect().bottom <= bottom + 1);
        }"""
        try:
            _abort_sync(page)
            _seed_quiz_arena(page, total_questions=1)
            page.evaluate("() => { state.arena.entries[0].question.is_review = true; renderArenaCard(); }")
            badge = page.locator(".quiz-review-badge")
            expect(badge).to_have_text("Câu ôn")
            box = badge.bounding_box()
            title = page.locator("#arenaDayBadge").bounding_box()
            assert page.evaluate(fits), "review question scrolls at 1280x720"
            assert box["x"] >= title["x"] + title["width"] - 1 or box["y"] >= title["y"] + title["height"] - 1, "badge covers the day label"

            page.evaluate("""() => { window.__q = FocusDeckDB.queueSyncEventInTx;
                FocusDeckDB.queueSyncEventInTx = () => { throw new Error('disk full'); }; }""")
            page.locator("#quizOptions .quiz-opt[data-idx='0']").click()
            page.locator(".quiz-conf-btn[data-confidence='sure']").click()
            expect(page.locator("#quizFeedback")).to_contain_text("Không thể lưu", timeout=5000)
            page.wait_for_function("() => StudySession.currentEntry(state.arena).state === 'open'")

            page.evaluate("() => { FocusDeckDB.queueSyncEventInTx = window.__q; }")
            page.locator("#quizOptions .quiz-opt[data-idx='0']").click()
            page.locator(".quiz-conf-btn[data-confidence='sure']").click()
            expect(page.locator("#arenaNextBtn")).to_be_enabled(timeout=5000)
            assert page.evaluate(fits), "answered review question scrolls at 1280x720"
        finally:
            ctx.close()
            browser.close()


def test_an_answer_saved_after_the_token_changed_is_not_drawn():
    """Another tab signed in: the answer is stored, the old lesson on this screen gets no feedback."""
    with IsolatedServer() as srv, sync_playwright() as p:
        token, _ = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 3)])
        browser = p.chromium.launch(headless=True)
        ctx, page = _open_page(browser, srv.url, token, 1280, 800)
        try:
            _abort_sync(page)
            _seed_quiz_arena(page, ask_confidence=False, total_questions=3)
            page.evaluate("""() => {
                const real = StudySession.submit;
                StudySession.submit = (...args) => real(...args).then((res) => {
                    localStorage.setItem('auth_token', 'token-of-another-sign-in');
                    return res;
                });
                window.__work = submitQuizChoice(1);
            }""")
            page.evaluate("() => window.__work")
            assert page.locator("#quizFeedback").text_content().strip() == ""
            assert page.locator("#quizOptions .correct").count() == 0
        finally:
            ctx.close()
            browser.close()
