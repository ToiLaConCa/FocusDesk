"""CONTRACT C27 in the browser: drop a file, watch it being read, see the message, start the lesson."""

import json

import pytest
from material import material
from playwright.sync_api import expect
from test_no_ai import _app

OPEN_NEW_SUBJECT = """async () => {
    const { id } = await api('/api/subjects', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: 'Sinh học', description: '', icon: '📘', color: '#2F6B46' }) });
    await refreshAll();
    await openSubjectDetail(id);
    return id;
}"""


@pytest.mark.parametrize("size", [(1280, 655), (390, 844)])
def test_a_dropped_file_gives_a_message_and_a_lesson(size, tmp_path):
    lines = "\n\n".join(material(name).read_text(encoding="utf-8") for name in (
        "en_bio_components_of_the_blood", "en_bio_meiosis", "en_bio_homeostasis_and_osmoregulation"))
    file = tmp_path / "sinh-hoc.txt"
    file.write_text(lines, encoding="utf-8")
    with _app(size) as (page, _):
        subject = page.evaluate(OPEN_NEW_SUBJECT)
        page.locator("#detailFileUpload").set_input_files(str(file))
        message = page.locator("#detailUploadJobs .job-message")
        expect(message).to_contain_text("Tạo được", timeout=30_000)
        expect(message).to_contain_text("Hãy xem lại trước khi ôn.")
        expect(page.locator("#detailUploadJobs .job-badge-ready")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        lesson = page.evaluate("""async (id) => (await api(`/api/subjects/${id}/sessions/start`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ mood: 'normal' }) }))""", subject)
        assert lesson["questions"][0]["origin"] == "luat"


def test_the_message_is_text_and_never_markup():
    with _app() as (page, _):
        subject = page.evaluate(OPEN_NEW_SUBJECT)
        text = '<img src=x onerror="window.__run = 1"> 0 câu'
        page.evaluate("""([id, text]) => {
            activeUploadJobs['a'] = { id: 'a', subjectId: id, filename: 'a.txt', status: 'ready', progress: 1, result: { message: text } };
            activeUploadJobs['b'] = { id: 'b', subjectId: id, filename: 'b.txt', status: 'generating', progress: 0.6, result: { message: 'cũ' } };
            renderUploadJobs();
        }""", [subject, text])
        expect(page.locator("#job-card-a .job-message")).to_have_text(text)
        expect(page.locator("#job-card-b .job-message")).to_be_hidden()
        assert page.locator("#detailUploadJobs img").count() == 0
        assert json.loads(page.evaluate("JSON.stringify(window.__run ?? null)")) is None


def test_the_first_file_goes_in_with_the_new_subject(tmp_path):
    """The dialog "Thêm môn học" takes the same way as a file dropped later: questions of the rules, and a word when they are there."""
    file, scan = tmp_path / "máu.txt", tmp_path / "trống.txt"
    file.write_text(material().read_text(encoding="utf-8"), encoding="utf-8")
    scan.write_text(" \n ", encoding="utf-8")
    with _app() as (page, _):
        page.evaluate("() => openAddSubjectModal()")
        page.locator("#subjName").fill("Sinh học")
        page.locator("#subjInitFiles").set_input_files(str(file))
        page.locator("#createSubjectSubmitBtn").click()
        expect(page.locator("#addSubjectModal")).to_be_hidden()
        toast = page.locator("#toast")
        expect(toast).to_contain_text("Tạo được", timeout=30_000)
        subject = page.evaluate("() => state.subjects.find((s) => s.name === 'Sinh học').id")
        expect(page.locator("#subjectGrid")).to_contain_text("1 tài liệu")
        page.evaluate("async (id) => launchDaySession(id, undefined, 'quiz')", subject)
        page.wait_for_function("() => state.arena.entries.length > 0")
        assert set(page.evaluate("() => state.arena.entries.map((entry) => entry.question.origin)")) == {"luat"}
        page.evaluate("() => closeStudyArena()")

        page.evaluate("() => openAddSubjectModal()")
        page.locator("#subjName").fill("Trống")
        page.locator("#subjInitFiles").set_input_files(str(scan))
        page.locator("#createSubjectSubmitBtn").click()
        expect(toast).to_contain_text("không có nội dung", timeout=30_000)


def test_practice_without_the_server_asks_each_idea_once():
    with _app() as (page, _):
        chosen = page.evaluate("""() => {
            const row = (id, text, more) => ({ id, origin: 'luat', source_excerpt: text, options: [], last_result: 'correct', ...more });
            return selectPracticeQuestionsLocal([
                row(1, 'Hub là thiết bị.'), row(2, ' Hub  là THIẾT bị. ', { wrong_count: 2 }), row(3, 'Bridge là thiết bị.'),
                row(4, 'Cùng đoạn.', { origin: 'tay' }), row(5, 'Cùng đoạn.', { origin: 'tay' }), row(6, ''), row(7, null),
            ]).map((q) => q.id);
        }""")
        assert chosen == [2, 3, 4, 5, 6, 7]
