"""E2E tests for p3-c-organize: subject detail chapter select, grouped counts/list, 390px layout, offline message."""

from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

from tests.e2e.isolated_server import IsolatedServer

ROOT_DIR = Path(__file__).resolve().parents[2]
SHOTS_DIR = ROOT_DIR / ".shots"

SAMPLE_DOC_MD = (
    "# Chương 1: Giới thiệu\n\n"
    "Cấu trúc dữ liệu là cách tổ chức và lưu trữ dữ liệu hiệu quả trong bộ nhớ.\n"
    "Thuật toán là dãy hữu hạn các bước rõ ràng để giải quyết một bài toán.\n"
    "Độ phức tạp thời gian đo lường số phép tính tăng theo kích thước đầu vào.\n\n"
    "# Chương 2: Ngăn xếp\n\n"
    "Ngăn xếp (Stack) hoạt động theo nguyên lý LIFO, phần tử vào sau sẽ ra trước.\n"
    "Thao tác Push thêm phần tử vào đỉnh ngăn xếp trong thời gian O(1).\n"
    "Thao tác Pop lấy phần tử ở đỉnh ngăn xếp ra ngoài trong thời gian O(1).\n"
)


def _save_failure_shot(page, label: str) -> None:
    SHOTS_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    shot_path = SHOTS_DIR / f"organize_fail_{label}_{ts}.png"
    page.screenshot(path=str(shot_path), full_page=True)
    shots = sorted(SHOTS_DIR.glob("organize_fail_*.png"), key=lambda p: p.stat().st_mtime)
    for old in shots[:-3]:
        old.unlink(missing_ok=True)


@pytest.mark.parametrize("viewport", [(390, 844), (1280, 800)])
def test_subject_detail_organize_by_chapter_difficulty_and_offline(viewport) -> None:
    width, height = viewport
    with IsolatedServer() as srv:
        doc_path = Path(srv.tmp_dir) / "chapters.md"
        doc_path.write_text(SAMPLE_DOC_MD, encoding="utf-8")

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": width, "height": height})
            page = context.new_page()

            page_errors: list[str] = []
            console_errors: list[str] = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.on(
                "console",
                lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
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

                if page.locator("#moodModal").is_visible():
                    page.locator("#moodModal button[aria-label='Đóng']").click()

                # 2. Create subject & upload doc with 2 chapters
                page.locator(".kho-add-btn").click()
                page.locator("#subjName").fill("Cấu trúc dữ liệu")
                page.locator("#createSubjectSubmitBtn").click()
                expect(page.locator("#addSubjectModal")).to_be_hidden()

                page.locator('.tile-mini-btn:visible:has-text("Tài liệu"), .tile-body-trigger:visible').first.click()
                expect(page.locator("#subjectDetailModal")).to_be_visible()
                page.locator("#detailFileUpload").set_input_files(str(doc_path))
                expect(page.locator("#detailUploadJobs")).to_contain_text("Sẵn sàng", timeout=20000)

                # 3. Generate Day 0 questions by starting a session, then come back to subject detail
                page.get_by_role("button", name="Vào đường ray").click()
                expect(page.locator("#page-path")).to_be_visible()
                expect(page.locator("#nextDayBtn")).to_be_visible()
                page.locator("#nextDayBtn").click()
                page.locator("#railPop .rail-pop-quiz").click()
                expect(page.locator("#studyModal")).to_be_visible(timeout=15000)
                page.locator("#studyModal button[aria-label='Đóng bài tập']").click()
                expect(page.locator("#studyModal")).to_be_hidden()

                # Go Home -> reopen Subject Detail modal
                page.locator(".bottom-nav .nav-item[data-tab='home']").click()
                page.locator('.tile-mini-btn:visible:has-text("Tài liệu"), .tile-body-trigger:visible').first.click()
                expect(page.locator("#subjectDetailModal")).to_be_visible()

                # 4. Verify chapter select + grouped counts & list
                chapter_select = page.locator("#detailChapterSelect")
                expect(chapter_select).to_be_visible()
                expect(page.locator("#detailQuestionSummary")).to_contain_text("Tổng")
                expect(page.locator("#detailQuestionGroups .chapter-group-card").first).to_be_visible(timeout=10000)

                option_values = chapter_select.locator("option").all_inner_texts()
                assert any("Tất cả chương" in opt for opt in option_values)
                non_all_values = [
                    opt.get_attribute("value") or ""
                    for opt in chapter_select.locator("option").all()
                    if (opt.get_attribute("value") or "") != ""
                ]
                assert len(non_all_values) >= 1, f"Expected chapter options, got: {option_values}"

                # Filter by first chapter
                target_chapter = non_all_values[0]
                chapter_select.select_option(target_chapter)
                expect(page.locator("#detailQuestionGroups .chapter-group-card")).to_have_count(1, timeout=10000)
                expect(page.locator("#detailQuestionGroups .chapter-group-card").first).to_contain_text(target_chapter)

                # Check no horizontal overflow on modal & viewport (especially 390px)
                overflow = page.evaluate(
                    """() => {
                        const docOverflow = document.documentElement.scrollWidth > window.innerWidth;
                        const modalCard = document.querySelector('#subjectDetailModal .modal-card');
                        const modalOverflow = modalCard ? modalCard.scrollWidth > modalCard.clientWidth + 1 : false;
                        return { docOverflow, modalOverflow };
                    }"""
                )
                assert not overflow["docOverflow"], f"Viewport horizontal overflow at {width}x{height}"
                assert not overflow["modalOverflow"], f"Modal horizontal overflow at {width}x{height}"

                # Switch back to all chapters
                chapter_select.select_option("")
                expect(page.locator("#detailQuestionGroups .chapter-group-card")).to_have_count(len(non_all_values), timeout=10000)

                assert page_errors == [], f"Uncaught page errors: {page_errors}"
                assert console_errors == [], f"Console errors: {console_errors}"

                # 5. Offline mode -> clearly explains why it is unavailable
                page.locator("#subjectDetailModal button[aria-label='Đóng']").click()
                expect(page.locator("#subjectDetailModal")).to_be_hidden()

                context.set_offline(True)
                page.locator('.tile-mini-btn:visible:has-text("Tài liệu"), .tile-body-trigger:visible').first.click()
                expect(page.locator("#subjectDetailModal")).to_be_visible()
                expect(page.locator("#detailQuestionGroups")).to_contain_text("ngoại tuyến", timeout=10000)
                assert page_errors == [], f"Uncaught page errors during offline: {page_errors}"
            except Exception:
                _save_failure_shot(page, f"{width}x{height}")
                raise
            finally:
                context.close()
                browser.close()
