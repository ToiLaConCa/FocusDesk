"""CONTRACT C28, C30 in the browser: look through the questions of a document, choose parts, make more, learn them."""

import re

import pytest
from material import material
from playwright.sync_api import expect
from test_no_ai import _app
from test_rule_upload import OPEN_NEW_SUBJECT

CHAPTERS = ("en_bio_components_of_the_blood", "en_bio_meiosis", "en_bio_homeostasis_and_osmoregulation")
def _text() -> str:
    return "\n\n".join(f"# Chapter {i}\n\n{material(name).read_text(encoding='utf-8')}" for i, name in enumerate(CHAPTERS, 1))
OLD_DOCUMENT = """async ([id, text]) => {
    const body = new FormData();
    body.append('file', new File([text], 'sinh-hoc.md'));
    await api(`/api/subjects/${id}/documents`, { method: 'POST', body });
    await loadDetailDocs(id);
}"""


def _upload(page, tmp_path) -> int:
    subject = page.evaluate(OPEN_NEW_SUBJECT)
    file = tmp_path / "sinh-hoc.md"
    file.write_text(_text(), encoding="utf-8")
    page.locator("#detailFileUpload").set_input_files(str(file))
    expect(page.locator("#detailUploadJobs .job-badge-ready")).to_be_visible(timeout=30_000)
    return subject


def _cards(page):
    return page.locator("#reviewList > li")


def _open(page):
    page.locator("#detailDocList .doc-actions .btn-ghost").click()
    expect(page.locator("#reviewModal")).to_be_visible()


def _fits(page) -> bool:
    return page.evaluate("""() => document.documentElement.scrollWidth <= innerWidth
        && [...document.querySelectorAll('#reviewModal .modal-card, #reviewModal section')].every((e) => e.scrollWidth <= e.clientWidth)""")


@pytest.mark.parametrize("size", [(1280, 655), (1600, 855), (390, 844)])
def test_look_through_drop_and_take_back(size, tmp_path):
    with _app(size) as (page, _):
        _upload(page, tmp_path)
        button = page.locator("#detailDocList .doc-actions .btn-ghost")
        expect(button).to_contain_text(re.compile(r"Xem lại câu hỏi \(\d+\)"))
        before = int(re.search(r"\((\d+)\)", button.text_content())[1])
        _open(page)
        expect(page.locator("#reviewParts input:checked")).to_have_count(3)
        expect(page.locator("#reviewCount")).to_have_text(f"{before} câu")
        expect(_cards(page)).to_have_count(min(50, before))
        assert _fits(page)

        first = _cards(page).first
        expect(first.locator(".review-source mark")).to_have_count(1)
        first.get_by_role("button", name=re.compile("^Bỏ")).press("Enter")
        expect(first).to_have_class(re.compile("is-dropped"))
        back = first.get_by_role("button", name=re.compile("^Lấy lại"))
        expect(back).to_be_focused()
        page.keyboard.press("Escape")
        expect(page.locator("#reviewModal")).to_be_hidden()
        expect(button).to_contain_text(f"({before - 1})")

        _open(page)
        _cards(page).first.get_by_role("button", name=re.compile("^Lấy lại")).click()
        expect(_cards(page).first).not_to_have_class(re.compile("is-dropped"))
        page.locator("#reviewModal .icon-btn").click()
        expect(button).to_contain_text(f"({before})")


def test_edit_and_add_keep_every_word_until_the_server_has_them(tmp_path):
    with _app() as (page, _):
        subject = _upload(page, tmp_path)
        _open(page)
        first = _cards(page).first
        first.get_by_role("button", name=re.compile("^Sửa")).click()
        words = '<img src=x onerror="window.__run = 1"> mới?'
        first.locator("[data-question]").fill(words)
        page.keyboard.press("Escape")
        expect(page.locator("#reviewLeave")).to_be_visible()
        expect(page.locator("#reviewStayBtn")).to_be_focused()
        page.keyboard.press("Enter")
        expect(page.locator("#reviewLeave")).to_be_hidden()
        expect(first.locator("[data-question]")).to_have_value(words)

        page.route("**/api/questions/*", lambda route: route.abort())
        first.get_by_role("button", name="Lưu").click()
        expect(first.locator(".review-error")).to_have_text("Không kết nối được máy chủ. Hãy thử lại.")
        expect(first.locator("[data-question]")).to_have_value(words)
        page.locator("#reviewParts input").nth(2).uncheck()  # The list is read again; the open form stays.
        expect(page.locator("#reviewList form")).to_have_count(1)
        page.unroute("**/api/questions/*")
        first.get_by_role("button", name="Lưu").click()
        expect(first.locator(".review-question")).to_have_text(words)
        assert page.evaluate("window.__run ?? null") is None and page.locator("#reviewList img").count() == 0

        page.locator("#reviewAddBtn").click()
        form = page.locator("#reviewAddForm form")
        form.get_by_role("button", name="Lưu").click()
        expect(form.locator(".review-error")).to_contain_text("đang để trống")
        form.locator("[data-question]").fill("Ba thành phần của máu?")
        form.locator("select").first.select_option("liet_ke")
        expect(form.locator("[data-question]")).to_have_value("Ba thành phần của máu?")
        form.locator(".review-answers textarea").fill("hồng cầu\n\nbạch cầu\ntiểu cầu")
        page.evaluate("""() => { const f = document.querySelector('#reviewAddForm form'); f.requestSubmit(); f.requestSubmit(); }""")
        expect(page.locator("#reviewAddForm form")).to_have_count(0)
        expect(_cards(page).first.locator(".review-options li")).to_have_text(["hồng cầu", "bạch cầu", "tiểu cầu"])
        assert page.evaluate("""async (id) => {
            let typed = 0, cursor = 0;
            while (cursor !== null) {
                const page = await api(`/api/subjects/${id}/review?cursor=${cursor}`);
                typed += page.questions.filter((q) => q.origin === 'tay').length;
                cursor = page.next_cursor;
            }
            return typed;
        }""", subject) == 1


def test_an_old_document_gets_questions_for_the_chosen_part_and_a_lesson_on_it():
    with _app() as (page, _):
        subject = page.evaluate(OPEN_NEW_SUBJECT)
        page.evaluate(OLD_DOCUMENT, [subject, _text()])
        _open(page)
        expect(page.locator("#reviewCount")).to_have_text("Chưa có câu hỏi nào ở đây.")
        expect(page.locator("#reviewStudyBtn")).to_be_disabled()
        page.locator("#reviewAllBtn").click()
        expect(page.locator("#reviewGenerateBtn")).to_be_disabled()
        expect(page.locator("#reviewCount")).to_have_text("Chọn ít nhất một phần để xem câu hỏi.")
        page.locator("#reviewParts input").nth(1).check()
        page.locator("#reviewGenerateBtn").click()
        expect(page.locator("#reviewStatus")).to_contain_text("Đang tạo câu")
        expect(page.locator("#reviewStatus")).to_contain_text("Tạo được", timeout=30_000)
        expect(_cards(page).first).to_be_visible()
        expect(page.locator("#reviewParts small").nth(0)).to_contain_text("chưa tạo câu")
        part = int(page.locator("#reviewParts input").nth(1).get_attribute("data-part-id"))

        page.locator("#reviewStudyBtn").click()
        expect(page.locator("#studyModal")).to_be_visible()
        expect(page.locator("#reviewModal")).to_be_hidden()
        assert page.evaluate("state.arena.questions.length") > 0
        assert page.evaluate("async (id) => (await api('/api/sync/pull?cursor=0')).changes.questions.filter((q) => q.phan_id !== id).length", part) == 0

        # The lesson is not finished, so another one is refused with the reason, and the screen stays.
        page.evaluate("async (id) => { closeModal('studyModal'); await openSubjectDetail(id); }", subject)
        _open(page)
        expect(page.locator("#reviewStudyBtn")).to_be_enabled()
        page.locator("#reviewStudyBtn").click()
        expect(page.locator("#toast")).to_contain_text("Hãy hoàn thành")
        expect(page.locator("#reviewModal")).to_be_visible()
