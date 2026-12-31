"""E2E tests for ui-a5-quiz (quiz screen per mockup Q1-Q12)."""
import json
import re
import urllib.error
import urllib.request

from conftest import answer_quiz, pick_first_card
from playwright.sync_api import expect, sync_playwright
from test_study_session import (
    _hold_questions_tx,
    _install_sync_queue_quota_error,
    _release_questions_tx,
    _remove_sync_queue_quota_error,
)

from tests.e2e.isolated_server import FIRST_SYNC, settle


def _get_or_create_auth_token(server_url: str) -> str:
    payload = json.dumps({
        "username": "user-0",
        "password": "SuperSecret12345!",
        "device_name": "UiQuizDevice",
    }).encode("utf-8")
    for path in ("/api/auth/setup", "/api/auth/login"):
        req = urllib.request.Request(
            f"{server_url}{path}",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req) as resp:
                return json.loads(resp.read().decode())["token"]
        except (urllib.error.HTTPError, urllib.error.URLError):
            continue
    raise RuntimeError("Could not authenticate user-0 for UI quiz test")


def _open_authed_page(browser, server_url: str, token: str, width: int, height: int):
    ctx = browser.new_context(viewport={"width": width, "height": height})
    page = ctx.new_page()
    errors = []
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"{server_url}/api/health")
    page.evaluate(f"""() => {{
        localStorage.setItem('auth_token', '{token}');
        localStorage.setItem('auth_user', JSON.stringify({{ id: 'user-0', username: 'user-0' }}));
        localStorage.setItem('today_mood', 'normal');
    }}""")
    with settle(page):
        page.goto(server_url, wait_until="load")
    page.wait_for_function("() => state.bootstrap !== null", timeout=5000)
    page.evaluate("""async () => {
        if (window.FocusDeskDeviceRole) {
            await FocusDeskDeviceRole.claimPrimary('SuperSecret12345!');
        }
        if (window.FocusDeckSync) {
            await FocusDeckSync.sync().catch(() => {});
        }
    }""")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(150)
    page.evaluate("if (typeof closeModal === 'function') { closeModal('authModal'); closeModal('moodModal'); }")
    return ctx, page, errors


def _seed_quiz_arena(
    page,
    *,
    cached: bool = True,
    ask_confidence: bool = True,
    question_overrides: dict | None = None,
    total_questions: int = 10,
    start_index: int = 3,
    subject_name: str = "DSA",
    mode: str | None = "quiz",
):
    q = {
        "id": 901,
        "subject_id": 77,
        "question": "Độ phức tạp thời gian trung bình của Tìm kiếm Nhị phân? <img src=x onerror=alert(1)>",
        "options": ["O(1)", "O(log n)", "O(n) <script>alert(2)</script>", "O(n log n)"],
        "correct_index": 1,
        "explanation": "Mỗi bước chia đôi không gian tìm kiếm nên số lần so sánh tối đa là log2(n). <b>safe</b>",
        "source_excerpt": "slide_dsa_ch2.pdf · Trang 14",
        "flashcard_front": "Binary Search complexity",
        "flashcard_back": "O(log n)",
        "repetitions": 0,
        "interval_days": 0,
        "ease_factor": 2.5,
        "next_review_date": "2000-01-01",
    }
    if question_overrides:
        q.update(question_overrides)

    page.evaluate(FIRST_SYNC)
    page.evaluate(
        """async ([q, cached, ask, totalQ, startIdx, subjName, mode]) => {
            await FocusDeckDB.clear("questions").catch(() => {});
            await FocusDeckDB.clear("sync_queue").catch(() => {});
            await FocusDeckDB.clear("notes").catch(() => {});
            const qs = Array.from({ length: totalQ }, (_, i) => ({
                ...q,
                id: q.id + i,
                question: i === 0 ? q.question : `${q.question} (#${i + 1})`,
            }));
            state.subjects = [{ id: 77, name: subjName, icon: "🧠" }];
            state.game = { level: 4, exp: 320, exp_into_level: 160, exp_for_next: 400, streak: 3, longest_streak: 5 };
            state.bootstrap = { ask_confidence: ask };
            await FocusDeckDB.setAskConfidence(ask).catch(() => {});
            await FocusDeckDB.setMeta("bootstrap", state.bootstrap).catch(() => {});
            await FocusDeckDB.setMeta("game", state.game).catch(() => {});
            await FocusDeckDB.clear("subjects").catch(() => {});
            await FocusDeckDB.saveSubjects(state.subjects).catch(() => {});
            if (cached) {
                await FocusDeckDB.saveQuestions(qs);
            }
            _openSessionArena(77, { id: 501, day_number: 1, total_questions: totalQ, completed_questions: startIdx }, qs, mode);
            state.arena.index = startIdx;
            renderArenaCard();
        }""",
        [q, cached, ask_confidence, total_questions, start_index, subject_name, mode],
    )
    page.wait_for_timeout(260)


def _assert_mobile_dock_hidden_under_session(page):
    dock_info = page.evaluate("""() => {
        const nav = document.querySelector('.bottom-nav');
        const navRect = nav.getBoundingClientRect();
        const modalArena = document.querySelector('#studyModal .modal-arena');
        const modalRect = modalArena.getBoundingClientRect();
        return {
            navDisplay: window.getComputedStyle(nav).display,
            navHeight: navRect.height,
            modalHeight: modalRect.height,
            modalBottom: modalRect.bottom,
            vh: window.innerHeight,
        };
    }""")
    assert dock_info["navDisplay"] == "none" or dock_info["navHeight"] == 0, f"Mobile bottom dock should be hidden: {dock_info}"


def _assert_dock_visible_and_active_under_session(page):
    dock_info = page.evaluate("""() => {
        const nav = document.querySelector('.bottom-nav');
        const practiceBtn = nav.querySelector('.nav-item[data-tab="path"]');
        const homeBtn = nav.querySelector('.nav-item[data-tab="home"]');
        const homeIcon = homeBtn.querySelector('.nav-icon');
        const navRect = nav.getBoundingClientRect();
        const homeTop = (homeIcon || homeBtn).getBoundingClientRect().top;
        const dockTop = Math.min(navRect.top, homeTop);
        const modalArena = document.querySelector('#studyModal .modal-arena');
        const modalRect = modalArena.getBoundingClientRect();
        const pRect = practiceBtn.getBoundingClientRect();
        const hRect = homeBtn.getBoundingClientRect();
        const hitPractice = document.elementFromPoint(pRect.left + pRect.width / 2, pRect.top + pRect.height / 2);
        const hitHome = document.elementFromPoint(hRect.left + hRect.width / 2, hRect.top + hRect.height / 2);
        return {
            navVisible: window.getComputedStyle(nav).display !== 'none' && navRect.height > 0,
            practiceActive: practiceBtn.classList.contains('active'),
            activeTabs: Array.from(nav.querySelectorAll('.nav-item.active')).map(el => el.dataset.tab),
            dockTop,
            modalBottom: modalRect.bottom,
            practiceClickable: !!(hitPractice && practiceBtn.contains(hitPractice)),
            homeClickable: !!(hitHome && homeBtn.contains(hitHome)),
        };
    }""")
    assert dock_info["navVisible"], f"Bottom dock hidden: {dock_info}"
    assert dock_info["practiceActive"] and dock_info["activeTabs"] == ["path"], f"Expected Luyện tập active: {dock_info}"
    assert dock_info["practiceClickable"], f"Practice dock button covered: {dock_info}"
    assert dock_info["homeClickable"], f"Home dock button covered: {dock_info}"
    assert dock_info["modalBottom"] <= dock_info["dockTop"] + 1, f"Study modal overlaps dock: {dock_info}"


def test_quiz_mobile_390_layout_confidence_and_wrong_state(live_server):
    token = _get_or_create_auth_token(live_server)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            ctx, page, errors = _open_authed_page(browser, live_server, token, 390, 844)
            try:
                _seed_quiz_arena(page, cached=True, ask_confidence=True)

                # Q1: Top bar - close X, 10 segments (4th .now), combo flame, XP chip
                close_btn = page.locator("#arenaCloseBtn")
                expect(close_btn).to_be_visible()
                expect(page.locator("#arenaSegs .arena-seg")).to_have_count(10)
                expect(page.locator("#arenaSegs .arena-seg").nth(3)).to_have_class(re.compile(r"\bnow\b"))
                expect(page.locator("#arenaCombo")).to_be_visible()
                expect(page.locator("#arenaXpChip")).to_be_visible()

                # Q2: Notebook header - subject tag, "Ngày 1", "Câu 4/10", report button
                expect(page.locator("#quizPage .lesson-tag")).to_have_text("DSA")
                expect(page.locator("#arenaDayBadge")).to_have_text("Ngày 1")
                expect(page.locator("#arenaCounter")).to_have_text("Câu 4/10")
                report_btn = page.locator("#arenaReportBtn")
                expect(report_btn).to_be_visible()

                # Confidence selector only mounts after picking an option; Không biết is on notebook page
                expect(page.locator("#quizConfidenceSeg")).to_have_count(0)
                dont_know_btn = page.locator("#quizDontKnowBtn")
                expect(dont_know_btn).to_be_visible()
                expect(dont_know_btn).to_have_text("Không biết")

                # Full-screen on mobile 390px, >=44px targets, >=56px quiz rows, no overflow
                geom = page.evaluate("""() => {
                    const mc = document.querySelector('#studyModal .modal-arena');
                    const mcRect = mc.getBoundingClientRect();
                    const opts = Array.from(document.querySelectorAll('#quizOptions .quiz-opt'));
                    const closeRect = document.getElementById('arenaCloseBtn').getBoundingClientRect();
                    const reportRect = document.getElementById('arenaReportBtn').getBoundingClientRect();
                    const dkRect = document.getElementById('quizDontKnowBtn').getBoundingClientRect();
                    const qPage = document.getElementById('quizPage');
                    return {
                        overflowDoc: document.documentElement.scrollWidth > window.innerWidth,
                        overflowModal: mc.scrollWidth > mc.clientWidth,
                        modalWidth: mcRect.width,
                        modalHeight: mcRect.height,
                        optHeights: opts.map(o => o.getBoundingClientRect().height),
                        optLetters: opts.map(o => o.querySelector('.quiz-opt-letter')?.textContent?.trim()),
                        closeH: closeRect.height,
                        closeW: closeRect.width,
                        reportH: reportRect.height,
                        reportW: reportRect.width,
                        dkH: dkRect.height,
                        qPageShadow: window.getComputedStyle(qPage).boxShadow,
                        xssImgCount: document.querySelectorAll('#studyModal img').length,
                    };
                }""")
                assert not geom["overflowDoc"]
                assert not geom["overflowModal"]
                assert geom["modalWidth"] >= 389 and geom["modalHeight"] >= 700
                _assert_mobile_dock_hidden_under_session(page)
                assert geom["optLetters"] == ["A", "B", "C", "D"]
                assert all(h >= 56 for h in geom["optHeights"]), f"Row heights < 56: {geom['optHeights']}"
                assert geom["closeH"] >= 44 and geom["closeW"] >= 44
                assert geom["reportH"] >= 44 and geom["reportW"] >= 44
                assert geom["dkH"] >= 44
                assert geom["qPageShadow"] != "none"
                assert geom["xssImgCount"] == 0

                # Block sync network calls so pending events stay inspectable in IndexedDB
                page.context.set_offline(True)

                # Tap wrong answer C (idx 2) -> mounts #quizConfidenceSeg as sibling beside .quiz-opt
                page.locator("#quizOptions .quiz-opt[data-idx='2']").click()
                expect(page.locator("#quizConfidenceSeg")).to_be_visible()
                assert page.evaluate("""() => {
                    const row = document.querySelector("#quizOptions .quiz-opt-card[data-opt-row='2']");
                    const btn = row.querySelector(".quiz-opt");
                    const seg = document.getElementById("quizConfidenceSeg");
                    return seg && seg.parentElement === row && !btn.contains(seg);
                }""")
                assert page.evaluate("FocusDeckDB.getPendingSyncEvents().then(e => e.length)") == 0

                # Tap "Chắc chắn" -> submits once with confidence="sure"
                chac_btn = page.locator("#quizConfidenceSeg").get_by_role("button", name="Chắc chắn", exact=True)
                chac_btn.click()
                feedback = page.locator("#quizFeedback .feedback-box")
                expect(feedback).to_be_visible(timeout=5000)

                events = page.evaluate("FocusDeckDB.getPendingSyncEvents()")
                assert len(events) == 1
                assert events[0]["payload"]["confidence"] == "sure"
                assert events[0]["payload"]["selected_index"] == 2

                # Check row classes, stamps, ARIA labels, NO opacity < 1
                row_styles = page.evaluate("""() => {
                    return Array.from(document.querySelectorAll('#quizOptions .quiz-opt')).map(el => {
                        const cs = window.getComputedStyle(el);
                        const txt = el.querySelector('.quiz-opt-text');
                        const statusEl = el.querySelector('.quiz-opt-status');
                        const statusHidden = statusEl ? statusEl.getAttribute('aria-hidden') === 'true' : true;
                        return {
                            idx: Number(el.dataset.idx),
                            classes: Array.from(el.classList),
                            ariaPressed: el.getAttribute('aria-pressed'),
                            statusHidden,
                            statusText: statusEl ? statusEl.textContent.trim() : '',
                            stamp: el.querySelector('.quiz-stamp')?.textContent?.trim() || '',
                            opacity: cs.opacity,
                            textOpacity: txt ? window.getComputedStyle(txt).opacity : null,
                            hasCheck: !!el.querySelector('.quiz-opt-status svg[data-icon="check"]'),
                            hasX: !!el.querySelector('.quiz-opt-status svg[data-icon="x"]'),
                        };
                    });
                }""")
                assert "correct" in row_styles[1]["classes"]
                assert row_styles[1]["hasCheck"]
                assert row_styles[1]["ariaPressed"] == "false"
                assert not row_styles[1]["statusHidden"] and "Đáp án đúng" in row_styles[1]["statusText"]

                assert "wrong" in row_styles[2]["classes"]
                assert row_styles[2]["hasX"]
                assert row_styles[2]["stamp"] == "SAI"
                assert row_styles[2]["ariaPressed"] == "true"
                assert not row_styles[2]["statusHidden"] and "Bạn chọn sai" in row_styles[2]["statusText"]

                for idx in (0, 3):
                    assert "dim" in row_styles[idx]["classes"]
                    assert row_styles[idx]["opacity"] == "1"
                    assert row_styles[idx]["textOpacity"] == "1"
                    assert row_styles[idx]["ariaPressed"] == "false"

                # Counter stays Câu 4/10 and 4th segment marks .no
                expect(page.locator("#arenaCounter")).to_have_text("Câu 4/10")
                expect(page.locator("#arenaSegs .arena-seg").nth(3)).to_have_class(re.compile(r"\bno\b"))

                # Wrong-with-sure feedback slip text, source, #reviewHint, actions
                fb_text = feedback.inner_text()
                assert "Chắc mà chưa đúng, nhớ kỹ chỗ này" in fb_text
                assert "Mỗi bước chia đôi không gian tìm kiếm" in fb_text
                assert "Nguồn: slide_dsa_ch2.pdf · Trang 14" in fb_text
                assert "Lịch ôn sẽ tính khi đồng bộ" in fb_text
                assert not re.search(r"Ôn lại sau \d+ ngày|\d{4}-\d{2}-\d{2}|SM-2|\+\d+\s*ngày", fb_text)

                expect(page.locator("#arenaSaveNoteBtn")).to_be_visible()
                expect(page.locator("#arenaSaveNoteBtn")).to_have_text("Lưu note")
                expect(page.locator("#arenaNextBtn")).to_be_visible()
                expect(page.locator("#arenaNextBtn")).to_be_enabled()
                expect(page.locator("#arenaNextBtn")).to_have_text("Câu tiếp theo")
                btn_rects = page.evaluate("""() => ({
                    saveH: document.getElementById('arenaSaveNoteBtn').getBoundingClientRect().height,
                    nextH: document.getElementById('arenaNextBtn').getBoundingClientRect().height,
                })""")
                assert btn_rects["saveH"] >= 44 and btn_rects["nextH"] >= 44
                assert [e for e in errors if "ERR_INTERNET_DISCONNECTED" not in e] == []
            finally:
                ctx.close()
        finally:
            browser.close()


def test_quiz_answer_first_then_confidence_and_answer_quiz_helper(live_server):
    token = _get_or_create_auth_token(live_server)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            ctx, page, errors = _open_authed_page(browser, live_server, token, 1280, 800)
            try:
                _seed_quiz_arena(page, cached=False, ask_confidence=True)
                assert not page.evaluate("document.documentElement.scrollWidth > window.innerWidth")

                # Desktop: bottom dock stays visible and usable under session with "Luyện tập" active
                _assert_dock_visible_and_active_under_session(page)

                page.context.set_offline(True)

                # Tap answer first (idx 1) -> highlights it, attaches #quizConfidenceSeg to row 1, does NOT submit yet
                opt1 = page.locator("#quizOptions .quiz-opt[data-idx='1']")
                opt1.click()
                expect(opt1).to_have_class(re.compile(r"\bpending-selected\b"))
                expect(page.locator("#quizOptions .quiz-opt-card[data-opt-row='1'] #quizConfidenceSeg")).to_be_visible()
                expect(page.locator("#quizFeedback .feedback-box")).to_be_hidden()
                assert page.evaluate("FocusDeckDB.getPendingSyncEvents().then(e => e.length)") == 0

                # Switch highlight to idx 0 before tapping confidence -> moves #quizConfidenceSeg to row 0
                opt0 = page.locator("#quizOptions .quiz-opt[data-idx='0']")
                opt0.click()
                expect(opt0).to_have_class(re.compile(r"\bpending-selected\b"))
                assert not opt1.evaluate("el => el.classList.contains('pending-selected')")
                expect(page.locator("#quizOptions .quiz-opt-card[data-opt-row='0'] #quizConfidenceSeg")).to_be_visible()

                # Now tap "Đoán" -> submits idx 0 with confidence="guess"
                page.locator("#quizConfidenceSeg").get_by_role("button", name="Đoán", exact=True).click()
                expect(page.locator("#quizConfidenceSeg")).to_have_count(0)
                expect(page.locator("#quizFeedback .feedback-box")).to_be_visible(timeout=5000)
                events = page.evaluate("FocusDeckDB.getPendingSyncEvents()")
                assert len(events) == 1
                assert events[0]["payload"]["selected_index"] == 0
                assert events[0]["payload"]["confidence"] == "guess"

                # Verify next question works with existing helper answer_quiz(page, index, confidence)
                page.locator("#arenaNextBtn").click()
                page.evaluate("FocusDeckDB.clear('sync_queue')")
                answer_quiz(page, 1, confidence="sure")
                events2 = page.evaluate("FocusDeckDB.getPendingSyncEvents()")
                assert len(events2) == 1
                assert events2[0]["payload"]["selected_index"] == 1
                assert events2[0]["payload"]["confidence"] == "sure"
                assert [e for e in errors if "ERR_INTERNET_DISCONNECTED" not in e] == []
            finally:
                ctx.close()
        finally:
            browser.close()


def test_quiz_confidence_hidden_when_disabled_and_offline_save_note(live_server):
    token = _get_or_create_auth_token(live_server)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            ctx, page, errors = _open_authed_page(browser, live_server, token, 390, 844)
            try:
                _seed_quiz_arena(page, cached=True, ask_confidence=False)

                # Confidence segmented control hidden when ask_confidence is off; Không biết remains visible
                expect(page.locator("#quizConfidenceSeg")).to_be_hidden()
                expect(page.get_by_role("button", name="Không biết", exact=True)).to_be_visible()

                # Simulate offline mode
                page.context.set_offline(True)

                # Direct submit on option click without confidence
                page.locator("#quizOptions .quiz-opt[data-idx='1']").click()
                expect(page.locator("#quizFeedback .feedback-box")).to_be_visible(timeout=5000)
                events = page.evaluate("FocusDeckDB.getPendingSyncEvents()")
                assert len(events) == 1
                assert "confidence" not in events[0]["payload"]
                assert events[0]["payload"]["selected_index"] == 1

                # Save Note offline queues note_upsert in IndexedDB
                page.locator("#arenaSaveNoteBtn").click()
                page.wait_for_timeout(150)
                all_events = page.evaluate("FocusDeckDB.getPendingSyncEvents()")
                assert any(e["type"] == "note_upsert" for e in all_events)
                assert [e for e in errors if "ERR_INTERNET_DISCONNECTED" not in e] == []
            finally:
                ctx.close()
        finally:
            browser.close()


def test_quiz_retry_queue_wrong_and_dont_know(live_server):
    token = _get_or_create_auth_token(live_server)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            ctx, page, errors = _open_authed_page(browser, live_server, token, 390, 844)
            try:
                # UI3: quiz counts wrong and "Không biết" straight to PHIẾU KẾT QUẢ without auto-retry;
                # "Ôn lại câu sai" re-opens only the wrong questions.
                _seed_quiz_arena(page, cached=True, ask_confidence=True, total_questions=2, start_index=0)
                page.context.set_offline(True)
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/2")

                dk_btn = page.locator("#quizDontKnowBtn")
                dk_btn.click()
                expect(page.locator("#quizFeedback")).to_contain_text("Không sao, xem lại nhé")
                expect(dk_btn).to_have_attribute("aria-pressed", "true")
                assert page.locator("#quizOptions .quiz-opt[data-idx='1'] .quiz-opt-status").inner_text().strip() == "Đáp án đúng"
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/2")

                # Q2 right -> goes straight to result slip with 1/2
                page.locator("#arenaNextBtn").click()
                expect(page.locator("#arenaCounter")).to_have_text("Câu 2/2")
                answer_quiz(page, 1, confidence="sure")
                expect(page.locator("#arenaNextBtn")).to_have_text("Xem kết quả")
                page.locator("#arenaNextBtn").click()
                expect(page.locator("#arenaBody")).to_contain_text("PHIẾU KẾT QUẢ")
                expect(page.locator("#arenaBody .lesson-grade")).to_have_text("1/2")

                # Clicking "Ôn lại câu sai" starts a 1-question quiz with only Q1
                page.locator("#lessonRetryWrongBtn").click()
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/1")
                assert [e for e in errors if "ERR_INTERNET_DISCONNECTED" not in e] == []
            finally:
                ctx.close()
        finally:
            browser.close()


def test_quiz_delayed_save_race_guard(live_server):
    """A slow save keeps the learner on its card: repeated taps and "next" are refused until it ends."""
    token = _get_or_create_auth_token(live_server)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            ctx, page, errors = _open_authed_page(browser, live_server, token, 390, 844)
            try:
                _seed_quiz_arena(page, cached=True, ask_confidence=False, total_questions=3, start_index=0)
                page.context.set_offline(True)
                queued = "FocusDeckDB.getPendingSyncEvents().then(e => e.length)"

                # Case 1: tapping again while slow does not duplicate or unlock controls
                _hold_questions_tx(page)
                page.locator("#quizOptions .quiz-opt[data-idx='1']").click()
                expect(page.locator("#quizDontKnowBtn")).to_be_disabled()
                expect(page.locator("#quizOptions .quiz-opt[data-idx='0']")).to_be_disabled()
                page.evaluate("chooseQuizOption(0)")
                _release_questions_tx(page)
                expect(page.locator("#quizFeedback .feedback-box")).to_be_visible(timeout=5000)
                expect(page.locator("#arenaNextBtn")).to_be_enabled()
                assert page.evaluate(queued) == 1

                # Case 2: "next" while the save is slow is refused; the result lands on the same card
                page.locator("#arenaNextBtn").click()
                expect(page.locator("#arenaCounter")).to_have_text("Câu 2/3")
                _hold_questions_tx(page)
                page.locator("#quizOptions .quiz-opt[data-idx='0']").click()
                page.evaluate("nextArenaQuestion()")
                expect(page.locator("#arenaCounter")).to_have_text("Câu 2/3")
                _release_questions_tx(page)
                expect(page.locator("#quizFeedback")).to_contain_text("Chưa đúng", timeout=5000)
                expect(page.locator("#arenaCounter")).to_have_text("Câu 2/3")
                assert page.evaluate(queued) == 2
                assert [e for e in errors if "ERR_INTERNET_DISCONNECTED" not in e] == []
            finally:
                ctx.close()
        finally:
            browser.close()



def test_quiz_idb_rejection_unlocks_for_retry_without_duplicate(live_server):
    token = _get_or_create_auth_token(live_server)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            ctx, page, errors = _open_authed_page(browser, live_server, token, 390, 844)
            try:
                _seed_quiz_arena(page, cached=True, ask_confidence=True, total_questions=2, start_index=0)
                page.context.set_offline(True)

                # The queue write fails inside the answer transaction
                _install_sync_queue_quota_error(page)

                page.locator("#quizOptions .quiz-opt[data-idx='1']").click()
                page.locator("#quizConfidenceSeg").get_by_role("button", name="Chắc chắn", exact=True).click()

                # Clear error shown at slip position, no Next button, answers unlocked for retry, 0 events queued
                expect(page.locator("#quizFeedback")).to_contain_text("Không thể lưu", timeout=5000)
                expect(page.locator("#arenaNextBtn")).to_have_count(0)
                for idx in range(4):
                    expect(page.locator(f"#quizOptions .quiz-opt[data-idx='{idx}']")).to_be_enabled()
                expect(page.locator("#quizDontKnowBtn")).to_be_enabled()
                assert page.evaluate("FocusDeckDB.getPendingSyncEvents().then(e => e.length)") == 0

                # Restore IDB and retry -> succeeds with exactly 1 event
                _remove_sync_queue_quota_error(page)
                page.locator("#quizOptions .quiz-opt[data-idx='1']").click()
                page.locator("#quizConfidenceSeg").get_by_role("button", name="Chắc chắn", exact=True).click()
                expect(page.locator("#quizFeedback")).to_contain_text("Đúng, và bạn chắc!", timeout=5000)
                expect(page.locator("#arenaNextBtn")).to_be_enabled()
                events = page.evaluate("FocusDeckDB.getPendingSyncEvents()")
                assert len(events) == 1
                assert events[0]["payload"]["selected_index"] == 1
                assert events[0]["payload"]["confidence"] == "sure"
                assert [e for e in errors if "ERR_INTERNET_DISCONNECTED" not in e] == []
            finally:
                ctx.close()
        finally:
            browser.close()


def test_quiz_note_failure_honest_source_omitted_and_mobile_label_wrap(live_server):
    token = _get_or_create_auth_token(live_server)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            ctx, page, errors = _open_authed_page(browser, live_server, token, 390, 844)
            try:
                long_subject = "Lập trình hướng đối tượng và cấu trúc dữ liệu nâng cao"
                _seed_quiz_arena(
                    page,
                    cached=True,
                    ask_confidence=False,
                    subject_name=long_subject,
                    question_overrides={"source_excerpt": ""},
                    total_questions=2,
                    start_index=0,
                )

                # Mobile subject tag wraps cleanly instead of truncating with ellipsis
                label_geom = page.evaluate("""() => {
                    const el = document.querySelector('#quizPage .lesson-tag');
                    const cs = window.getComputedStyle(el);
                    const range = document.createRange();
                    range.selectNodeContents(el);
                    return {
                        text: el.textContent,
                        whiteSpace: cs.whiteSpace,
                        textOverflow: cs.textOverflow,
                        scrollW: el.scrollWidth,
                        clientW: el.clientWidth,
                        rects: range.getClientRects().length,
                    };
                }""")
                assert long_subject in label_geom["text"]
                assert label_geom["whiteSpace"] != "nowrap"
                assert label_geom["textOverflow"] != "ellipsis"
                assert label_geom["scrollW"] <= label_geom["clientW"] + 1
                assert label_geom["rects"] >= 2

                page.context.set_offline(True)
                page.locator("#quizOptions .quiz-opt[data-idx='1']").click()
                fb = page.locator("#quizFeedback .feedback-box")
                expect(fb).to_be_visible(timeout=5000)
                # No source line when source_excerpt is empty
                assert "Nguồn:" not in fb.inner_text()
                assert page.locator("#quizFeedback .feedback-source").count() == 0

                # Failure 1: FocusDeckDB.put rejects on notes -> toast announces failure, no fake success
                page.evaluate("""() => {
                    window.__origPut = FocusDeckDB.put.bind(FocusDeckDB);
                    window.__origEnqueue = FocusDeckDB.enqueueSyncEvent.bind(FocusDeckDB);
                    FocusDeckDB.put = (store, item) => store === 'notes'
                        ? Promise.reject(new Error('put failed'))
                        : window.__origPut(store, item);
                }""")
                page.locator("#arenaSaveNoteBtn").click()
                expect(page.locator("#toast")).to_contain_text("thất bại", timeout=5000)
                assert "đã lưu" not in page.locator("#toast").inner_text().lower()
                assert page.evaluate("FocusDeckDB.getNotes(77).then(n => n.length)") == 0

                # Failure 2: FocusDeckDB.put succeeds, enqueueSyncEvent rejects -> honest failure, no orphan note
                page.evaluate("""() => {
                    const t = document.getElementById('toast');
                    t.classList.add('hidden');
                    t.textContent = '';
                    FocusDeckDB.put = window.__origPut;
                    FocusDeckDB.enqueueSyncEvent = () => Promise.reject(new Error('queue failed'));
                }""")
                page.locator("#arenaSaveNoteBtn").click()
                expect(page.locator("#toast")).to_contain_text("thất bại", timeout=5000)
                expect(page.locator("#arenaSaveNoteBtn")).to_be_enabled(timeout=5000)
                assert "đã lưu" not in page.locator("#toast").inner_text().lower()
                assert page.evaluate("FocusDeckDB.getNotes(77).then(n => n.length)") == 0

                # Restore IDB -> Lưu Note succeeds and persists both note & sync event
                page.evaluate("""() => {
                    const t = document.getElementById('toast');
                    t.classList.add('hidden');
                    t.textContent = '';
                    FocusDeckDB.enqueueSyncEvent = window.__origEnqueue;
                }""")
                page.locator("#arenaSaveNoteBtn").click()
                expect(page.locator("#toast")).to_contain_text("đã lưu Note cục bộ", timeout=5000)
                expect(page.locator("#arenaSaveNoteBtn")).to_be_enabled(timeout=5000)
                assert page.evaluate("FocusDeckDB.getNotes(77).then(n => n.length)") == 1
                assert page.evaluate("FocusDeckDB.getPendingSyncEvents().then(e => e.some(x => x.type === 'note_upsert'))")
                assert [e for e in errors if "ERR_INTERNET_DISCONNECTED" not in e] == []
            finally:
                ctx.close()
        finally:
            browser.close()


def test_quiz_leaving_via_dock_closes_session_like_x(live_server):
    token = _get_or_create_auth_token(live_server)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            ctx, page, errors = _open_authed_page(browser, live_server, token, 1280, 800)
            try:
                # Start on Home tab, then open study session -> desktop dock stays visible and marks "Luyện tập" active
                expect(page.locator(".bottom-nav .nav-item[data-tab='home']")).to_have_class(re.compile(r"\bactive\b"))
                _seed_quiz_arena(page, cached=True, ask_confidence=False, total_questions=2, start_index=0)
                _assert_dock_visible_and_active_under_session(page)

                # Leave via "Ghi chú" in the bottom dock -> closes studyModal and switches to notes page
                page.locator(".bottom-nav .nav-item[data-tab='notes']").click()
                expect(page.locator("#studyModal")).to_be_hidden()
                expect(page.locator("#page-notes")).to_be_visible()
                expect(page.locator(".bottom-nav .nav-item[data-tab='notes']")).to_have_class(re.compile(r"\bactive\b"))

                # Reopen study session, then leave via "Luyện tập" in the dock -> closes studyModal and opens path page
                _seed_quiz_arena(page, cached=True, ask_confidence=False, total_questions=2, start_index=0)
                _assert_dock_visible_and_active_under_session(page)
                page.locator(".bottom-nav .nav-item[data-tab='path']").click()
                expect(page.locator("#studyModal")).to_be_hidden()
                expect(page.locator("#page-path")).to_be_visible()
                expect(page.locator(".bottom-nav .nav-item[data-tab='path']")).to_have_class(re.compile(r"\bactive\b"))
                assert [e for e in errors if "ERR_INTERNET_DISCONNECTED" not in e] == []
            finally:
                ctx.close()
        finally:
            browser.close()


def test_mobile_390_session_hides_dock_and_close_x_restores(live_server):
    token = _get_or_create_auth_token(live_server)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            ctx, page, errors = _open_authed_page(browser, live_server, token, 390, 844)
            try:
                expect(page.locator(".bottom-nav")).to_be_visible()
                _seed_quiz_arena(page, cached=True, ask_confidence=True, total_questions=2, start_index=0)
                _assert_mobile_dock_hidden_under_session(page)

                # Close X exits quiz and restores bottom nav
                page.locator("#studyModal button[aria-label='Đóng bài tập']").click()
                expect(page.locator("#studyModal")).to_be_hidden()
                expect(page.locator(".bottom-nav")).to_be_visible()

                # Flashcard mode (via choose screen) also hides bottom nav, targets >= 44px & reachable, close X restores it
                _seed_quiz_arena(page, cached=True, ask_confidence=True, total_questions=2, start_index=0, mode=None)
                page.locator(".lesson-way[data-way='flashcard']").click()
                pick_first_card(page)
                _assert_mobile_dock_hidden_under_session(page)
                fc_geom = page.evaluate("""() => {
                    const mc = document.querySelector('#studyModal .modal-arena');
                    const btns = Array.from(document.querySelectorAll('#studyModal button'))
                        .filter(el => window.getComputedStyle(el).display !== 'none' && el.offsetParent !== null);
                    const flag = document.querySelector('#arenaReportBtn');
                    return {
                        overflowDoc: document.documentElement.scrollWidth > window.innerWidth,
                        overflowModal: mc.scrollWidth > mc.clientWidth,
                        minBtnH: Math.min(...btns.map(b => b.getBoundingClientRect().height)),
                        minBtnW: Math.min(...btns.map(b => b.getBoundingClientRect().width)),
                        rateCount: document.querySelectorAll('.fc-rate-btn, #fcSkipBtn').length,
                        flagBottom: flag.getBoundingClientRect().bottom,
                        vh: window.innerHeight,
                    };
                }""")
                assert not fc_geom["overflowDoc"]
                assert not fc_geom["overflowModal"]
                assert fc_geom["minBtnH"] >= 44.0 and fc_geom["minBtnW"] >= 44.0
                assert fc_geom["rateCount"] == 0
                assert fc_geom["flagBottom"] <= fc_geom["vh"] + 1

                page.locator("#studyModal button[aria-label='Đóng bài tập']").click()
                expect(page.locator("#studyModal")).to_be_hidden()
                expect(page.locator(".bottom-nav")).to_be_visible()
                assert [e for e in errors if "ERR_INTERNET_DISCONNECTED" not in e] == []
            finally:
                ctx.close()
        finally:
            browser.close()
