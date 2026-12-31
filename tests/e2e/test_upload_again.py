"""A file added again, and the question before something is deleted (askConfirm)."""

import re

import pytest
from material import material
from playwright.sync_api import expect
from test_no_ai import _app
from test_rule_upload import OPEN_NEW_SUBJECT

NAME = "kiến thức hướng đối tượng.txt"
DELETE = re.compile("^Xóa$")


def _add(page, content, name=NAME):
    page.locator("#detailFileUpload").set_input_files({"name": name, "mimeType": "text/plain", "buffer": content})


def test_a_file_already_there_is_full_at_once_and_says_so():
    with _app() as (page, _):
        page.evaluate(OPEN_NEW_SUBJECT)
        _add(page, material().read_bytes())
        card = page.locator("#detailUploadJobs .job-item")
        expect(card.locator(".job-message")).to_contain_text("Tạo được", timeout=30_000)
        expect(page.locator("#detailDocList")).to_contain_text(NAME)
        _add(page, material().read_bytes())
        expect(page.locator("#toast")).to_have_text("1 tài liệu đã có sẵn trong môn.")
        expect(card).to_have_count(1)
        expect(card.locator(".job-badge-ready")).to_be_visible()
        expect(card.locator(".job-message")).to_have_text("Tài liệu này đã có sẵn trong môn, không cần thêm lại.")
        assert "scaleX(1.00)" in card.locator(".job-progress-fill").get_attribute("style")
        _add(page, material().read_bytes(), "tên khác.txt")
        expect(card.locator(".job-message")).to_have_text(f"Nội dung này đã có sẵn trong môn với tên “{NAME}”.")
        expect(page.locator("#detailDocList .doc-item")).to_have_count(1)


def test_a_failed_file_tells_the_real_reason_each_time():
    with _app() as (page, _):
        page.evaluate(OPEN_NEW_SUBJECT)
        jobs = []
        page.on("response", lambda res: res.url.endswith("/api/uploads") and jobs.append(res.json()["job_id"]))
        _add(page, b"  \n ")
        cards = page.locator("#detailUploadJobs .job-item")
        expect(cards.first).to_contain_text("File không có nội dung chữ", timeout=30_000)
        cards.first.locator(".job-retry-btn").click()
        page.wait_for_function("() => Object.values(activeUploadJobs).length === 1 && Object.values(activeUploadJobs)[0].status === 'failed'")
        expect(cards.first).to_contain_text("File không có nội dung chữ")
        _add(page, b"  \n ")
        expect(cards).to_have_count(2)
        expect(cards.last).to_contain_text("File không có nội dung chữ", timeout=30_000)
        assert len(set(jobs)) == 3


def test_a_deleted_document_can_be_added_again():
    with _app() as (page, _):
        page.evaluate(OPEN_NEW_SUBJECT)
        documents = page.locator("#detailDocList .doc-item")
        _add(page, material().read_bytes())
        expect(documents).to_have_count(1, timeout=30_000)
        page.locator("#detailDocList button", has_text=DELETE).click()
        page.locator("#confirmYes").click()
        expect(documents).to_have_count(0)
        _add(page, material().read_bytes())
        expect(documents).to_have_count(1, timeout=30_000)


@pytest.mark.parametrize("size", [(1280, 655), (390, 844)])
def test_the_question_before_deleting(size):
    with _app(size) as (page, _):
        page.evaluate(OPEN_NEW_SUBJECT)
        _add(page, material().read_bytes(), "rất-dài-" * 12 + ".txt")
        documents = page.locator("#detailDocList .doc-item")
        expect(documents).to_have_count(1, timeout=30_000)
        native = []
        page.on("dialog", lambda dialog: (native.append(dialog.message), dialog.dismiss()))
        delete, box = page.locator("#detailDocList button", has_text=DELETE), page.locator("#confirmDialog")

        def ask():
            delete.click()
            expect(box).to_be_visible()
            expect(box.locator("button", has_text="Hủy")).to_be_focused()

        ask()
        assert page.evaluate("() => { const r = confirmDialog.getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth && confirmDialog.scrollWidth <= confirmDialog.clientWidth; }")
        page.keyboard.press("Escape")
        expect(box).to_be_hidden()
        expect(page.locator("#subjectDetailModal")).to_be_visible()  # only the question went away
        ask()
        page.keyboard.press("Enter")  # the button that has the keyboard is "Hủy"
        expect(box).to_be_hidden()
        expect(documents).to_have_count(1)
        ask()
        page.locator("#confirmYes").click()
        expect(documents).to_have_count(0)
        page.locator("#subjectDetailModal button", has_text="Xóa môn").click()
        expect(box).to_contain_text("Xóa môn học này?")
        page.locator("#confirmYes").click()
        expect(page.locator("#subjectDetailModal")).to_be_hidden()
        assert native == []


@pytest.mark.parametrize("call", ["handleLogout()", "handleRevokeDevice('x')", "handleClearAiKey()"])
def test_the_other_three_ask_the_same_way_and_no_means_no(call):
    with _app() as (page, _):
        page.evaluate("""() => {
            if (!document.getElementById('aiProviderSelect')) document.body.insertAdjacentHTML('beforeend', '<select id="aiProviderSelect"></select>');
            window.sent = [];
            const real = window.fetch;
            window.fetch = (url, options) => { if (options?.method && options.method !== 'GET') sent.push(String(url)); return real(url, options); };
        }""")
        if not page.evaluate(f"() => typeof {call.split('(')[0]} === 'function'"):
            page.add_script_tag(path="frontend/js/views/ai-settings.js")  # not served while AI is off
        page.evaluate(f"() => {{ window.answer = {call}; }}")
        expect(page.locator("#confirmDialog button", has_text="Hủy")).to_be_focused()
        page.keyboard.press("Escape")
        page.evaluate("() => window.answer")
        assert not [url for url in page.evaluate("() => sent") if "logout" in url or "devices" in url or "ai-config" in url]
