"""E2E tests for P1-5 Practice ("Luyện tập lại"): wrong answer priority, offline IDB, empty explanation, and quota/session invariance."""

import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from conftest import answer_quiz, glossary, pick_first_card
from playwright.sync_api import expect, sync_playwright

from tests.e2e.isolated_server import IsolatedServer

ROOT_DIR = Path(__file__).resolve().parents[2]
SAMPLE_DOC_CONTENT = glossary("Thuật toán & Cấu trúc dữ liệu")


@pytest.mark.parametrize("viewport", [(390, 844), (1280, 800)])
def test_practice_wrong_answer_offline_and_empty_states(viewport):
    width, height = viewport
    with IsolatedServer() as srv:
        doc_path = Path(srv.tmp_dir) / "dsa_notes.txt"
        doc_path.write_text(SAMPLE_DOC_CONTENT, encoding="utf-8")

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": width, "height": height})
            page = context.new_page()

            page_errors = []
            console_errors = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.on(
                "console",
                lambda msg: msg.type == "error" and console_errors.append(msg.text),
            )

            try:
                # 1. Setup user-0
                page.goto(srv.url, wait_until="networkidle")
                expect(page.locator("#authModal")).to_be_visible()
                page.get_by_text("Chưa có tài khoản? Thiết lập chủ máy lần đầu").click()
                page.locator("#authSetupUsernameInput").fill("user-0")
                page.locator("#authSetupPasswordInput").fill("MatKhauTest123!")
                page.locator("#authSetupConfirmInput").fill("MatKhauTest123!")
                page.locator("#authSetupBtn").click()
                expect(page.locator("#authModal")).to_be_hidden()

                # Close mood modal if shown
                if page.locator("#moodModal").is_visible():
                    page.locator("#moodModal button[aria-label='Đóng']").click()

                # 2. Create Subject 1 (with doc) and Subject 2 (empty)
                page.locator(".kho-add-btn").click()
                page.locator("#subjName").fill("Cấu trúc dữ liệu")
                page.locator("#createSubjectSubmitBtn").click()
                expect(page.locator("#addSubjectModal")).to_be_hidden()

                page.locator(".kho-add-btn").click()
                page.locator("#subjName").fill("Môn trống")
                page.locator("#createSubjectSubmitBtn").click()
                expect(page.locator("#addSubjectModal")).to_be_hidden()

                # Upload doc to Subject 1
                page.locator('.tile-mini-btn:visible:has-text("Tài liệu"), .tile-body-trigger:visible').first.click()
                expect(page.locator("#subjectDetailModal")).to_be_visible()
                page.locator("#detailFileUpload").set_input_files(str(doc_path))
                expect(page.locator("#detailUploadJobs")).to_contain_text("Sẵn sàng", timeout=20000)

                # 3. Go to Luyện tập page -> start Day 0
                page.get_by_role("button", name="Vào đường ray").click()
                expect(page.locator("#page-path")).to_be_visible()
                expect(page.locator("#nextDayBtn")).to_be_visible()
                page.locator("#nextDayBtn").click()
                page.locator("#railPop .rail-pop-quiz").click()

                study_modal = page.locator("#studyModal")
                expect(study_modal).to_be_visible(timeout=15000)

                # Answer Q1 WRONG and leave rest of Day 0 unanswered
                wrong_q_text = page.locator(".quiz-question").inner_text().strip()
                wrong_idx = page.evaluate(
                    "() => { const q = state.arena.questions[0]; return (Number(q.correct_index) + 1) % q.options.length; }"
                )
                answer_quiz(page, wrong_idx)
                expect(page.locator("#quizFeedback")).to_contain_text("Chắc mà chưa đúng, nhớ kỹ chỗ này")

                # Close Day 0 arena early -> flush sync runs
                page.locator("#studyModal button[aria-label='Đóng bài tập']").click()
                expect(study_modal).to_be_hidden()

                # Record Day 0 station and quota before practice
                page.locator("#nextDayBtn").click()
                expect(page.locator("#railPop")).to_contain_text(re.compile(r"Còn \d+ câu"), timeout=10000)
                expect(page.locator("#railPop")).to_have_attribute("data-lesson", "0")
                page.keyboard.press("Escape")
                quota_before = page.locator("#settingsNewQuota").text_content().strip()

                # 4. Click "Ôn tự do" -> Trắc nghiệm -> opens the wrong question at once in the chosen way
                page.locator("#practiceStartBtn").click()
                page.locator("#railPop .rail-pop-quiz").click()
                expect(study_modal).to_be_visible(timeout=10000)
                expect(page.locator("#arenaDayBadge")).to_contain_text("Luyện tập lại")
                expect(page.locator(".quiz-question")).to_have_text(wrong_q_text)
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/1")

                # Answer right in practice quiz mode
                correct_idx = page.evaluate("() => Number(state.arena.questions[0].correct_index)")
                answer_quiz(page, correct_idx)
                expect(page.locator("#quizFeedback")).to_contain_text("Đúng, và bạn chắc!")
                expect(page.locator("#quizFeedback")).to_contain_text("Ôn lại sau")
                page.locator("#arenaNextBtn").click()
                expect(page.locator("#arenaBody")).to_contain_text("PHIẾU KẾT QUẢ", timeout=10000)
                page.get_by_role("button", name="Về trang chủ").click()
                expect(study_modal).to_be_hidden()

                # Verify quota and Day 0 session counters are unchanged, EXP & streak updated
                page.locator('.nav-item[data-tab="path"]').click()
                expect(page.locator("#settingsNewQuota")).to_have_text(quota_before)
                page.locator("#nextDayBtn").click()
                expect(page.locator("#railPop")).to_contain_text(re.compile(r"Còn \d+ câu"))
                expect(page.locator("#railPop")).to_have_attribute("data-lesson", "0")
                page.keyboard.press("Escape")
                expect(page.locator("#sidebarStreakCount")).to_have_text("1", timeout=10000)

                # 5. Empty subject explanation in Vietnamese
                page.locator(".subj-pill", has_text="Môn trống").click()
                page.locator("#practiceStartBtn").click()
                page.locator("#railPop .rail-pop-quiz").click()
                expect(study_modal).to_be_hidden()
                expect(page.locator("#practiceHint")).to_be_visible()
                expect(page.locator("#practiceHint")).to_contain_text("Chưa có câu hỏi")

                # Switch back to Subject 1
                page.locator(".subj-pill", has_text="Cấu trúc dữ liệu").click()
                expect(page.locator("#practiceHint")).to_be_hidden()

                # Verify zero errors while online before offline phase
                assert page_errors == [], f"Uncaught page errors: {page_errors}"
                assert console_errors == [], f"Console errors: {console_errors}"

                # 6. Offline mode: works from IndexedDB for Subject 1, explains why not for Subject 2
                context.set_offline(True)
                page.locator("#practiceStartBtn").click()
                page.locator("#railPop .rail-pop-quiz").click()
                expect(study_modal).to_be_visible(timeout=10000)
                expect(page.locator("#arenaDayBadge")).to_contain_text("Ngoại tuyến")
                expect(page.locator(".quiz-question")).to_have_text(wrong_q_text)
                page.locator("#studyModal button[aria-label='Đóng bài tập']").click()
                expect(study_modal).to_be_hidden()

                # The flashcards of "Ôn tự do" are all cards of the subject, from the device as well
                page.locator("#practiceStartBtn").click()
                page.locator("#railPop .rail-pop-flash").click()
                pick_first_card(page)
                expect(page.locator("#flashcardEl")).to_be_visible()
                page.locator("#flashcardEl").click()
                expect(page.locator("#flashcardEl")).to_have_class(re.compile(r"\bflipped\b"))
                page.locator("#flashcardEl").press("ArrowRight")
                expect(page.locator("#arenaBody")).to_contain_text("1/24 đã nhớ")
                page.locator("#studyModal button[aria-label='Đóng bài tập']").click()
                expect(study_modal).to_be_hidden()

                # Offline on Subject 2 -> Vietnamese explanation why not
                page.locator(".subj-pill", has_text="Môn trống").click()
                page.locator("#practiceStartBtn").click()
                page.locator("#railPop .rail-pop-quiz").click()
                expect(study_modal).to_be_hidden()
                expect(page.locator("#practiceHint")).to_be_visible()
                expect(page.locator("#practiceHint")).to_contain_text("ngoại tuyến")

                # 7. Layout check (no horizontal overflow)
                overflow = page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")
                assert not overflow, f"Horizontal overflow detected at {width}x{height}"
                assert page_errors == [], f"Uncaught page errors: {page_errors}"
            finally:
                context.close()
                browser.close()


def _api_request(url: str, token: str, method: str = "GET", body: dict | None = None) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Authorization": f"Bearer {token}"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _wait_sync_queue_empty(page, timeout_s: float = 15.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        pending_len = page.evaluate(
            "async () => (await FocusDeckDB.getPendingSyncEvents()).length"
        )
        is_syncing = page.evaluate("() => Boolean(window.FocusDeckSync && FocusDeckSync.isSyncing)")
        if pending_len == 0 and not is_syncing:
            return
        page.wait_for_timeout(100)
    raise AssertionError("Timed out waiting for FocusDeckDB sync_queue to drain")


def test_practice_reported_on_other_device_and_offline_answer_sync():
    with IsolatedServer() as srv:
        doc_path = Path(srv.tmp_dir) / "dsa_notes.txt"
        doc_path.write_text(SAMPLE_DOC_CONTENT, encoding="utf-8")

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1280, "height": 800})
            page = context.new_page()

            page_errors = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            try:
                # 1. Setup user-0, create subject, upload doc
                page.goto(srv.url, wait_until="networkidle")
                page.get_by_text("Chưa có tài khoản? Thiết lập chủ máy lần đầu").click()
                page.locator("#authSetupUsernameInput").fill("user-0")
                page.locator("#authSetupPasswordInput").fill("MatKhauTest123!")
                page.locator("#authSetupConfirmInput").fill("MatKhauTest123!")
                page.locator("#authSetupBtn").click()
                expect(page.locator("#authModal")).to_be_hidden()

                if page.locator("#moodModal").is_visible():
                    page.locator("#moodModal button[aria-label='Đóng']").click()

                page.locator(".kho-add-btn").click()
                page.locator("#subjName").fill("Cấu trúc dữ liệu")
                page.locator("#createSubjectSubmitBtn").click()
                expect(page.locator("#addSubjectModal")).to_be_hidden()

                page.locator('.tile-mini-btn:visible:has-text("Tài liệu"), .tile-body-trigger:visible').first.click()
                page.locator("#detailFileUpload").set_input_files(str(doc_path))
                expect(page.locator("#detailUploadJobs")).to_contain_text("Sẵn sàng", timeout=20000)

                # 2. Start Day 0 and answer Q1 & Q2 wrong
                page.get_by_role("button", name="Vào đường ray").click()
                expect(page.locator("#nextDayBtn")).to_be_visible()
                page.locator("#nextDayBtn").click()
                page.locator("#railPop .rail-pop-quiz").click()

                study_modal = page.locator("#studyModal")
                expect(study_modal).to_be_visible(timeout=15000)

                q1_id, _q1_text, q1_wrong_idx = page.evaluate(
                    "() => { const q = state.arena.questions[0]; return [q.id, q.question, (Number(q.correct_index) + 1) % q.options.length]; }"
                )
                answer_quiz(page, q1_wrong_idx)
                expect(page.locator("#quizFeedback")).to_contain_text("Chắc mà chưa đúng, nhớ kỹ chỗ này")
                page.get_by_role("button", name="Câu tiếp theo").click()

                q2_id, q2_text, q2_wrong_idx = page.evaluate(
                    "() => { const q = state.arena.questions[1]; return [q.id, q.question, (Number(q.correct_index) + 1) % q.options.length]; }"
                )
                answer_quiz(page, q2_wrong_idx)
                expect(page.locator("#quizFeedback")).to_contain_text("Chắc mà chưa đúng, nhớ kỹ chỗ này")

                page.locator("#studyModal button[aria-label='Đóng bài tập']").click()
                expect(study_modal).to_be_hidden()
                page.locator("#nextDayBtn").click()
                expect(page.locator("#railPop")).to_contain_text(re.compile(r"Còn \d+ câu"), timeout=10000)
                expect(page.locator("#railPop")).to_have_attribute("data-lesson", "0")
                page.keyboard.press("Escape")

                # Ensure initial sync queue is flushed before testing online practice cache
                _wait_sync_queue_empty(page)

                # 3. Open practice online once -> IndexedDB caches Q1 & Q2 with is_reported === 0
                page.locator("#practiceStartBtn").click()
                page.locator("#railPop .rail-pop-quiz").click()
                expect(study_modal).to_be_visible(timeout=10000)
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/2")
                page.locator("#studyModal button[aria-label='Đóng bài tập']").click()
                expect(study_modal).to_be_hidden()

                cached_q1 = page.evaluate(
                    "(id) => FocusDeckDB.get('questions', id)",
                    q1_id,
                )
                assert cached_q1 is not None
                assert cached_q1.get("is_reported") == 0

                # 4. Another device reports Q1 via API
                token = page.evaluate("() => localStorage.getItem('auth_token')")
                _api_request(
                    f"{srv.url}/api/questions/{q1_id}/report",
                    token,
                    method="POST",
                    body={"reason": "wrong"},
                )

                # Click practice online (with empty sync_queue) -> sync pull teaches IDB that Q1 is reported
                page.locator("#practiceStartBtn").click()
                page.locator("#railPop .rail-pop-quiz").click()
                expect(study_modal).to_be_visible(timeout=10000)
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/1")
                expect(page.locator(".quiz-question")).to_have_text(q2_text)
                page.locator("#studyModal button[aria-label='Đóng bài tập']").click()
                expect(study_modal).to_be_hidden()

                cached_q1_after = page.evaluate(
                    "(id) => FocusDeckDB.get('questions', id)",
                    q1_id,
                )
                assert cached_q1_after is not None
                assert cached_q1_after.get("is_reported") == 1

                # Record server EXP & quota before going offline
                exp_before = _api_request(f"{srv.url}/api/game", token)["exp"]
                quota_before = page.locator("#settingsNewQuota").text_content().strip()

                # 5. Offline practice must never serve reported Q1, only Q2
                context.set_offline(True)
                page.locator("#practiceStartBtn").click()
                page.locator("#railPop .rail-pop-quiz").click()
                expect(study_modal).to_be_visible(timeout=10000)
                expect(page.locator("#arenaDayBadge")).to_contain_text("Ngoại tuyến")
                expect(page.locator("#arenaCounter")).to_have_text("Câu 1/1")
                expect(page.locator(".quiz-question")).to_have_text(q2_text)
                assert page.evaluate(
                    "(q1) => state.arena.questions.every(q => q.id !== q1)",
                    q1_id,
                )

                # 6. Answer Q2 right while offline -> queued in IndexedDB with session_id = -1
                q2_correct_idx = page.evaluate("() => Number(state.arena.questions[0].correct_index)")
                answer_quiz(page, q2_correct_idx)
                expect(page.locator("#quizFeedback")).to_contain_text("Đúng, và bạn chắc!")
                page.locator("#arenaNextBtn").click()
                expect(page.locator("#arenaBody")).to_contain_text("PHIẾU KẾT QUẢ", timeout=10000)
                page.locator("#studyModal button[aria-label='Đóng bài tập']").click()
                expect(study_modal).to_be_hidden()

                pending = page.evaluate("() => FocusDeckDB.getPendingSyncEvents()")
                practice_events = [
                    ev
                    for ev in pending
                    if ev["type"] == "answer" and ev["payload"]["question_id"] == q2_id
                ]
                assert len(practice_events) == 1
                queued_event = practice_events[0]
                assert queued_event["payload"]["session_id"] == -1
                queued_event_id = queued_event["event_id"]

                # Server still has old EXP while offline
                assert _api_request(f"{srv.url}/api/game", token)["exp"] == exp_before

                # 7. Reconnect -> queued answer reaches server automatically, exactly once
                context.set_offline(False)
                _wait_sync_queue_empty(page)
                expect(page.locator("#syncStatusText")).to_contain_text("Đã đồng bộ", timeout=10000)

                assert _api_request(f"{srv.url}/api/game", token)["exp"] == exp_before + 10

                # Re-syncing or replaying same event_id must be idempotent (duplicate, no extra EXP)
                page.evaluate("() => FocusDeckSync.sync(true)")
                dup_res = _api_request(
                    f"{srv.url}/api/sync/push",
                    token,
                    method="POST",
                    body={
                        "device_id": "practice-replay-check",
                        "events": [
                            {
                                "event_id": queued_event_id,
                                "type": "answer",
                                "payload": queued_event["payload"],
                                "client_ts": queued_event["client_ts"],
                            }
                        ],
                    },
                )
                assert queued_event_id in dup_res["duplicate"]
                assert _api_request(f"{srv.url}/api/game", token)["exp"] == exp_before + 10
                expect(page.locator("#settingsNewQuota")).to_have_text(quota_before)
                assert page_errors == [], f"Uncaught page errors: {page_errors}"
            finally:
                context.close()
                browser.close()
