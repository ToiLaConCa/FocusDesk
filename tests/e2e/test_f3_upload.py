import pytest
from playwright.sync_api import sync_playwright


@pytest.fixture(scope="module")
def browser_page(live_server):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        try:
            page = context.new_page()
            page.goto(live_server, wait_until="networkidle")
            yield page
        finally:
            context.close()
            browser.close()


def test_upload_dom_elements(browser_page, live_server):
    """Kiểm tra thuộc tính accept và cấu trúc DOM upload theo task F3."""
    browser_page.goto(live_server, wait_until="networkidle")

    # 1. Kiểm tra input tại addSubjectModal
    init_input = browser_page.locator("#subjInitFiles")
    assert init_input.count() == 1
    accept_val = init_input.get_attribute("accept")
    assert ".docx" in accept_val
    assert ".pptx" in accept_val
    assert ".pdf" in accept_val
    assert ".md" in accept_val
    assert ".txt" in accept_val

    # 2. Kiểm tra input tại subjectDetailModal
    detail_input = browser_page.locator("#detailFileUpload")
    assert detail_input.count() == 1
    accept_detail = detail_input.get_attribute("accept")
    assert ".docx" in accept_detail
    assert ".pptx" in accept_detail
    assert ".pdf" in accept_detail
    assert ".md" in accept_detail
    assert ".txt" in accept_detail

    # 3. Kiểm tra container cảnh báo warnings tồn tại
    warnings_el = browser_page.locator("#detailUploadWarnings")
    assert warnings_el.count() == 1


def test_client_side_validation(browser_page, live_server):
    """Kiểm tra chặn >20MB và đuôi file không hợp lệ phía client."""
    browser_page.goto(live_server, wait_until="networkidle")

    # Kiểm tra hàm validateUploadFiles chạy trên browser context
    result_too_large = browser_page.evaluate("""() => {
        const fakeFile = { name: "big_doc.docx", size: 21 * 1024 * 1024 };
        return validateUploadFiles([fakeFile]);
    }""")
    assert result_too_large["valid"] is False
    assert result_too_large["code"] == "FILE_TOO_LARGE"
    assert "20MB" in result_too_large["message"]

    result_unsupported = browser_page.evaluate("""() => {
        const fakeFile = { name: "malicious.exe", size: 1024 };
        return validateUploadFiles([fakeFile]);
    }""")
    assert result_unsupported["valid"] is False
    assert result_unsupported["code"] == "UNSUPPORTED_TYPE"
    assert "không được hỗ trợ" in result_unsupported["message"]

    result_valid_docx = browser_page.evaluate("""() => {
        const fakeDocx = { name: "slides_and_notes.docx", size: 5 * 1024 * 1024 };
        const fakePptx = { name: "lecture.pptx", size: 8 * 1024 * 1024 };
        return validateUploadFiles([fakeDocx, fakePptx]);
    }""")
    assert result_valid_docx["valid"] is True


def test_error_code_mapping_and_warnings(browser_page, live_server):
    """Kiểm tra map mã lỗi sang tiếng Việt và render warnings."""
    browser_page.goto(live_server, wait_until="networkidle")

    # Kiểm tra ERROR_CODE_MAP
    mapped = browser_page.evaluate("""() => {
        return {
            too_large: ERROR_CODE_MAP["FILE_TOO_LARGE"],
            unsupported: ERROR_CODE_MAP["UNSUPPORTED_TYPE"],
            empty: ERROR_CODE_MAP["EMPTY_CONTENT"],
            parse: ERROR_CODE_MAP["PARSE_FAILED"],
        };
    }""")
    assert "20MB" in mapped["too_large"]
    assert "không được hỗ trợ" in mapped["unsupported"]
    assert "không có nội dung" in mapped["empty"]
    assert "trích xuất" in mapped["parse"]

    # Kiểm tra renderUploadWarnings escape chống XSS
    browser_page.evaluate("""() => {
        const container = document.getElementById("detailUploadWarnings");
        const fakeWarnings = [
            {
                filename: "<script>alert(1)</script>.pptx",
                items: ["3 slide chỉ có ảnh, bỏ qua", "<img src=x onerror=alert(2)>"]
            }
        ];
        renderUploadWarnings(fakeWarnings, container);
    }""")
    container_html = browser_page.locator("#detailUploadWarnings").inner_html()
    assert "<script>" not in container_html
    assert "&lt;script&gt;" in container_html
    assert "3 slide chỉ có ảnh, bỏ qua" in container_html
    assert "&lt;img" in container_html


def test_f3b_job_progress_and_retry_ui(browser_page, live_server):
    """Kiểm tra F3b: hiển thị trạng thái job, tiến độ scaleX, badge và nút thử lại khi lỗi."""
    browser_page.goto(live_server, wait_until="networkidle")

    # 1. Kiểm tra phần tử container #detailUploadJobs tồn tại trong DOM
    jobs_container = browser_page.locator("#detailUploadJobs")
    assert jobs_container.count() == 1

    # 2. Render thử nghiệm các trạng thái job: received, parsing, generating, ready, failed
    browser_page.evaluate("""() => {
        state.detailSubjectId = 99;
        activeUploadJobs = {
            "job-1": {
                id: "job-1",
                subjectId: 99,
                filename: "bai_giang_1.pdf",
                status: "parsing",
                progress: 0.35,
                error: null,
            },
            "job-2": {
                id: "job-2",
                subjectId: 99,
                filename: "bai_tap_<xss>.docx",
                status: "failed",
                progress: 0.5,
                error: { code: "QUOTA_EXCEEDED", detail: "Hạn mức API đã chạm trần" },
            },
            "job-3": {
                id: "job-3",
                subjectId: 99,
                filename: "tai_lieu_chuan.txt",
                status: "ready",
                progress: 1.0,
                error: null,
            }
        };
        renderUploadJobs();
    }""")

    # Container hiển thị (bỏ class hidden)
    assert "hidden" not in jobs_container.get_attribute("class")

    # Kiểm tra badge hiển thị đúng tiếng Việt
    html = jobs_container.inner_html()
    assert "Đang trích xuất" in html
    assert "Lỗi" in html
    assert "Sẵn sàng" in html

    # Kiểm tra chống XSS trong filename
    assert "bai_tap_&lt;xss&gt;.docx" in html
    assert "<xss>" not in html

    # Kiểm tra tiến độ scaleX (compositor-only)
    assert "scaleX(0.35)" in html
    assert "scaleX(1.00)" in html or "scaleX(1)" in html

    # Kiểm tra nút Thử lại tồn tại khi job lỗi, có text và aria-label
    retry_btn = jobs_container.locator(".job-retry-btn")
    assert retry_btn.count() >= 1
    assert "Thử lại" in retry_btn.first.text_content()
    assert retry_btn.first.get_attribute("aria-label") is not None

