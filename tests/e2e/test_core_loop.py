"""E2E core study loop test: clicks-only from fresh user setup to SM-2, streak, and EXP update."""

import re
from pathlib import Path

import pytest
from conftest import answer_quiz, glossary, pick_first_card
from playwright.sync_api import expect, sync_playwright

from tests.e2e.isolated_server import IsolatedServer

ROOT_DIR = Path(__file__).resolve().parents[2]
SAMPLE_DOC_CONTENT = glossary("Sinh học tế bào")


@pytest.mark.parametrize("viewport", [(390, 844), (1280, 800)])
def test_new_user_core_study_loop_clicks_only(viewport):
    width, height = viewport
    with IsolatedServer() as srv:
        doc_path = Path(srv.tmp_dir) / "sinh_hoc_te_bao.txt"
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
                # 1. First visit: authModal opens; switch to setup by clicking link and create user-0
                page.goto(srv.url, wait_until="networkidle")
                auth_modal = page.locator("#authModal")
                expect(auth_modal).to_be_visible()

                page.get_by_text("Chưa có tài khoản? Thiết lập chủ máy lần đầu").click()
                expect(page.locator("#authSetupView")).to_be_visible()

                page.locator("#authSetupUsernameInput").fill("user-0")
                page.locator("#authSetupPasswordInput").fill("MatKhauTest123!")
                page.locator("#authSetupConfirmInput").fill("MatKhauTest123!")
                page.locator("#authSetupBtn").click()

                expect(auth_modal).to_be_hidden()
                expect(page.locator("#topAvatarInitials")).to_have_text("U0")

                # 2. Add subject via real clicks
                expect(page.locator("#day0Banner")).to_be_visible()
                page.locator(".kho-add-btn").click()
                expect(page.locator("#addSubjectModal")).to_be_visible()

                page.locator("#subjName").fill("Sinh học tế bào")
                page.locator("#subjDesc").fill("Ôn tập cấu trúc và chức năng bào quan")
                page.locator("#createSubjectSubmitBtn").click()

                expect(page.locator("#addSubjectModal")).to_be_hidden()
                expect(page.locator("#subjectGrid")).to_contain_text("Sinh học tế bào")

                # 3. Open subject detail, upload a document via real clicks, wait for job ready
                page.locator('.tile-mini-btn:visible:has-text("Tài liệu"), .tile-body-trigger:visible').first.click()
                expect(page.locator("#subjectDetailModal")).to_be_visible()
                expect(page.locator("#detailDocList")).to_contain_text("Chưa có tài liệu")

                page.locator("#detailFileUpload").set_input_files(str(doc_path))

                expect(page.locator("#detailUploadJobs")).to_contain_text("Sẵn sàng", timeout=20000)
                expect(page.locator("#detailDocList")).to_contain_text("sinh_hoc_te_bao.txt", timeout=10000)

                # 4. Go to subject path & start Day 0 (offline provider)
                page.get_by_role("button", name="Vào đường ray").click()
                expect(page.locator("#page-path")).to_be_visible()

                next_day_btn = page.locator("#nextDayBtn")
                expect(next_day_btn).to_be_visible()
                next_day_btn.click()
                page.locator("#railPop .rail-pop-quiz").click()

                study_modal = page.locator("#studyModal")
                expect(study_modal).to_be_visible(timeout=15000)
                assert "Offline Fallback" not in study_modal.inner_text()

                counter_text = page.locator("#arenaCounter").inner_text().strip()
                match = re.match(r"^Câu 1/(\d+)$", counter_text)
                assert match, f"Unexpected counter text: {counter_text}"
                total_q = int(match.group(1))
                assert total_q >= 2, f"Expected at least 2 questions to test quiz + flashcard, got {total_q}"

                # 5. Answer question 1 in Quiz mode and verify SM-2 interval/date feedback
                correct_idx = page.evaluate("() => Number(state.arena.questions[0].correct_index)")
                answer_quiz(page, correct_idx)
                feedback = page.locator("#quizFeedback")
                expect(feedback).to_be_visible()
                expect(feedback).to_contain_text("Ôn lại sau")
                # Must display a concrete SM-2 date (YYYY-MM-DD)
                assert re.search(r"\d{4}-\d{2}-\d{2}", feedback.inner_text()), (
                    f"Expected SM-2 review date (YYYY-MM-DD) in quiz feedback, got: {feedback.inner_text()}"
                )
                page.locator("#arenaNextBtn").click()

                # Complete remaining questions in the session
                for _ in range(total_q - 1):
                    answer_quiz(page, 0)
                    page.locator("#arenaNextBtn").click()

                expect(page.locator("#arenaBody")).to_contain_text("PHIẾU KẾT QUẢ", timeout=10000)
                page.get_by_role("button", name="Về trang chủ").click()
                expect(study_modal).to_be_hidden()

                # 6. Verify free flashcard flip, swipe right, and synced review interval
                page.locator('.nav-item[data-tab="path"]').click()
                expect(page.locator("#page-path")).to_be_visible()
                page.locator("#practiceStartBtn").click()
                page.locator("#railPop .rail-pop-flash").click()
                expect(study_modal).to_be_visible(timeout=10000)
                pick_first_card(page)
                card_el = page.locator("#flashcardEl")
                expect(card_el).to_be_visible()
                card_el.click()
                expect(card_el).to_have_class(re.compile(r"\bflipped\b"))
                card_el.press("ArrowRight")
                toast = page.locator("#toast")
                expect(toast).to_contain_text(re.compile(r"Ôn lại sau \d+ ngày"))
                page.locator("#studyModal button[aria-label='Đóng bài tập']").click()
                expect(study_modal).to_be_hidden()

                # 7. Verify path, streak, and EXP updates in UI via clicks
                expect(page.locator("#sidebarStreakCount")).to_have_text("1", timeout=10000)
                page.locator("#nextDayBtn").click()
                expect(page.locator("#railPop")).to_have_attribute("data-lesson", "1")  # Day 0 is over
                expect(page.locator("#railPop")).to_contain_text("Bài mới")
                page.keyboard.press("Escape")

                # Check Profile tab for EXP and Streak
                page.locator('.nav-item[data-tab="profile"]').click()
                expect(page.locator("#page-profile")).to_be_visible()
                expect(page.locator("#profileStreak")).to_have_text("1", timeout=10000)
                expect(page.locator("#profileLongestStreak")).to_have_text("1")
                exp_text = page.locator("#profileTotalExp").inner_text().strip()
                assert int(exp_text) > 0, f"Expected EXP > 0 after completing session, got {exp_text}"

                # Check Home tab for sidebar streak and today count
                page.locator('.nav-item[data-tab="home"]').click()
                expect(page.locator("#page-home")).to_be_visible()
                expect(page.locator("#sidebarStreakCount")).to_have_text("1", timeout=10000)
                page.wait_for_function(
                    f"() => Number(document.getElementById('sidebarTodayDone')?.textContent || '0') >= {total_q}",
                    timeout=10000,
                )
                today_done = int(page.locator("#sidebarTodayDone").inner_text().strip())
                assert today_done >= total_q, f"Expected sidebarTodayDone >= {total_q}, got {today_done}"

                assert page_errors == [], f"Uncaught page errors: {page_errors}"
                assert console_errors == [], f"Console errors: {console_errors}"
            finally:
                context.close()
                browser.close()
