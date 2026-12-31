"""Four faults Fish met before, looked for in the installed app: the wrong document deleted, an upload button that stays
grey, days counted differently from screen to screen, an answer counted twice."""

import re

import pytest
from material import material
from playwright.sync_api import expect
from test_boss_battle import DATABASES, _seed_subject
from test_desktop_app import (
    _a_subject_with_questions,
    _dont_know_or_forgot,
    _open_a_lesson,
    _say_the_name,
    _start,
)


def _count(call) -> int:
    return call("GET", "/api/bootstrap")[1]["studied_today_count"]


def test_only_the_chosen_document_goes(tmp_path):
    with _start(tmp_path / "du-lieu") as (page, call):
        _say_the_name(page)
        subjects = page.evaluate("""async (text) => {
            const made = [];
            for (const name of ['Sinh', 'Sử']) {
                const subject = await api('/api/subjects', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name }) });
                const form = new FormData();
                form.append('file', new File([`${name}. ${text}`], 'bài 1.txt'));
                await api(`/api/subjects/${subject.id}/documents`, { method: 'POST', body: form });
                made.push(subject.id);
            }
            await refreshAll();
            await openSubjectDetail(made[0]);
            return made;
        }""", material().read_text(encoding="utf-8"))
        held = []
        page.route("**/api/documents/*", lambda route: held.append(route) if route.request.method == "DELETE" else route.continue_())
        page.locator("#detailDocList button", has_text=re.compile("^Xóa$")).click()
        expect(page.locator("#confirmTitle")).to_have_text("Xóa tài liệu “bài 1.txt”?")
        page.locator("#confirmYes").click()
        page.evaluate("(id) => openSubjectDetail(id)", subjects[1])
        expect(page.locator("#detailName")).to_have_text("Sử")
        page.wait_for_function("() => document.querySelectorAll('#detailDocList .btn-danger-outline').length === 1")
        assert len(held) == 1
        held[0].continue_()
        expect(page.locator("#toast")).to_contain_text("Đã xóa tài liệu.")
        expect(page.locator("#detailName")).to_have_text("Sử")
        expect(page.locator("#detailDocList")).to_contain_text("bài 1.txt")
        assert [len(call("GET", f"/api/subjects/{one}/documents")[1]) for one in subjects] == [0, 1]


def test_the_upload_button_is_free_after_every_kind_of_trouble(tmp_path):
    with _start(tmp_path / "du-lieu") as (page, call):
        _say_the_name(page)
        subject = call("POST", "/api/subjects", {"name": "Sinh"})[1]["id"]
        page.evaluate("async (id) => { await refreshAll(); await openSubjectDetail(id); }", subject)
        button, picker = page.locator("#uploadDocBtn"), page.locator("#detailFileUpload")

        def send(name, content):
            picker.set_input_files({"name": name, "mimeType": "application/octet-stream", "buffer": content})

        send("hỏng.pdf", b"%PDF-1.4 not a pdf")
        expect(button).to_be_enabled()
        send("lớn.txt", b"a" * (20 * 1024 * 1024 + 1))
        expect(page.locator("#toast")).to_contain_text("20MB")
        expect(button).to_be_enabled()
        page.route("**/api/uploads", lambda route: route.abort())  # the answer is lost
        send("mất.txt", b"abc")
        expect(button).to_be_enabled()
        page.unroute("**/api/uploads")
        held = []
        page.route("**/api/uploads", lambda route: held.append(route))
        send("đóng.txt", material().read_bytes())
        expect(button).to_be_disabled()
        page.evaluate("(id) => { closeModal('subjectDetailModal'); openSubjectDetail(id); }", subject)
        expect(button).to_be_enabled()
        page.wait_for_timeout(300)
        held[0].continue_()
        page.unroute("**/api/uploads")
        send("tốt.txt", b"Sau cung. " + material().read_bytes())
        page.wait_for_function("async (id) => (await api(`/api/subjects/${id}/documents`)).some((d) => d.filename === 'tốt.txt')", arg=subject)
        expect(button).to_be_enabled()


def test_every_screen_counts_the_same_questions_of_today(tmp_path):
    with _start(tmp_path / "du-lieu") as (page, call):
        _say_the_name(page)
        _a_subject_with_questions(page)
        _open_a_lesson(page)

        def everywhere(number):
            page.evaluate("async () => { await closeStudyArena(); await switchTab('home'); await refreshAll(); }")
            expect(page.locator("#topProgress")).to_have_text(f"{number}/12")
            expect(page.locator("#sidebarTodayDone")).to_have_text(str(number))
            page.evaluate("() => switchTab('notes')")
            expect(page.locator("#progressTodayTitle")).to_have_text(f"Còn {12 - number} câu nữa là xong hôm nay")

        seen = set(page.evaluate("() => state.arena.entries.slice(0, 3).map((entry) => entry.question.id)"))
        for _ in range(2):  # two new questions
            _dont_know_or_forgot(page)
            page.locator("#arenaNextBtn").click()
        expect(page.locator("#arenaCounter")).to_have_text(re.compile(r"^Câu 3/"))
        page.locator("#arenaReportBtn").click()  # a broken one, never answered
        expect(page.locator("#toast")).to_contain_text("Đã bỏ câu hỏi này.")
        everywhere(2)
        page.evaluate("async () => { await startPracticeSession(); }")  # the same two once more
        expect(page.locator("#studyModal")).to_be_visible()
        if page.locator(".lesson-way[data-way=quiz]").count():
            page.locator(".lesson-way[data-way=quiz]").click()
        _dont_know_or_forgot(page)
        expect(page.locator(".feedback-box h3")).to_be_visible()
        everywhere(2)
        # The lesson goes on with what is left: neither the answered ones nor the broken one.
        page.evaluate("async () => { await launchDaySession(state.subjects[0].id, 0, 'quiz'); }")
        expect(page.locator("#quizQuestion")).to_be_visible()
        assert not set(page.evaluate("() => state.arena.entries.map((entry) => entry.question.id)")) & seen


def test_one_answer_counts_once(tmp_path):
    with _start(tmp_path / "du-lieu") as (page, call):
        _say_the_name(page)
        _a_subject_with_questions(page)
        # Two quick presses on the same lesson make one lesson.
        page.locator("#subjectGrid .tile-mini-btn.primary").first.dblclick()
        page.locator(".lesson-way[data-way=quiz]").click()
        expect(page.locator("#quizQuestion")).to_be_visible()
        assert call("GET", "/api/bootstrap")[1]["daily_plan"]["sessions"] == {"1": 12}
        for number in (1, 2, 3):
            kind = page.evaluate("answerKind(StudySession.currentEntry(state.arena).question)")
            if kind == "choice":
                page.locator(".quiz-opt").first.click()
                page.locator("[data-confidence=sure]").dblclick()
            elif kind == "typed":
                page.locator("#quizTypedInput").fill("một chữ")
                page.evaluate("() => { const form = document.getElementById('quizTypedForm'); form.requestSubmit(); form.requestSubmit(); }")
            else:
                page.locator("#quizRevealBtn").click()
                page.evaluate("() => { submitSelfGrade(4); submitSelfGrade(4); }")
            expect(page.locator(".feedback-box h3")).to_be_visible()
            assert _count(call) == number
            page.locator("#arenaNextBtn").click()
        assert page.evaluate("async () => (await FocusDeckDB.getPendingSyncEvents()).length") == 0


def test_a_battle_shows_a_result_only_when_the_server_has_the_answer(tmp_path):
    home = tmp_path / "du-lieu"
    with _start(home) as (page, call):
        _say_the_name(page)
        url = f"http://127.0.0.1:{call.port}"
        DATABASES[url] = str(home / "accounts/user-0/data/moodlearn.db")
        subject, _ = _seed_subject(url, "none", "Trận", days=15)
        page.evaluate("async (id) => { await refreshAll(); state.activeSubjectId = id; await switchTab('path'); }", subject)
        page.locator("#railBossBtn").click()
        page.locator("#bossEnterBtn").click()
        card = page.locator("#bossHand .boss-card").first
        expect(card).to_be_visible()
        page.route("**/api/sync/push", lambda route: route.fulfill(status=500, json={"detail": "hỏng", "code": "INTERNAL_ERROR"}))
        card.click()
        expect(page.locator("#toast")).to_contain_text("Máy chưa lưu được câu trả lời này.")
        assert page.locator("#bossResult").inner_text() == ""
        page.unroute("**/api/sync/push")
        page.locator("#toastActionBtn").click()
        expect(page.locator("#bossResult")).to_contain_text("Còn")
        assert len(call("GET", f"/api/boss?subject_id={subject}")[1]["battle"]["answers"]) == 1


@pytest.mark.parametrize("way", ["quiz", "flashcard"])
def test_an_answer_the_server_refuses_is_not_shown_as_done(tmp_path, way):
    with _start(tmp_path / "du-lieu") as (page, call):
        _say_the_name(page)
        _a_subject_with_questions(page)
        page.evaluate("async (way) => { await refreshAll(); await launchDaySession(state.subjects[0].id, undefined, way); }", way)

        def refuse(route):
            events = route.request.post_data_json["events"]
            route.fulfill(json={"accepted": [], "duplicate": [], "results": {},
                                "rejected": [{"event_id": event["event_id"], "code": "DAY_LOCKED"} for event in events]})

        page.route("**/api/sync/push", refuse)
        if way == "quiz":
            _dont_know_or_forgot(page)
        else:
            page.locator(".fc-fan-card").first.dispatch_event("click")
            page.locator("#flashcardEl").click()
            page.wait_for_function("() => StudySession.currentEntry(state.arena).revealed")
            page.wait_for_timeout(500)
            page.keyboard.press("ArrowLeft")
        expect(page.locator("#toast")).to_contain_text("Máy chưa nhận câu trả lời này")
        if way == "quiz":
            expect(page.locator(".feedback-box h3")).to_have_text("Không thể lưu câu trả lời")
        assert page.evaluate("() => [state.arena.index, state.arena.entries.length, StudySession.currentEntry(state.arena).state]") == [0, 12, "open"]
        assert _count(call) == 0
        page.unroute("**/api/sync/push")
        if way == "quiz":
            _dont_know_or_forgot(page)
            expect(page.locator(".feedback-box h3")).not_to_have_text("Không thể lưu câu trả lời")
            expect(page.locator("#arenaNextBtn")).to_be_visible()
            assert _count(call) == 1
