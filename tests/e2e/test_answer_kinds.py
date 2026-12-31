"""CONTRACT C29 in the browser: typed, flashcard and list questions in a lesson, each answer counted once."""

import json
import sqlite3
import sys
from pathlib import Path

import pytest
from playwright.sync_api import expect
from test_no_ai import _app

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.app.logic.grading import grade_typed  # noqa: E402

KINDS = {
    "tu_go": ("Thủ đô của Việt Nam là _____?", ["Hà Nội"]),
    "lat_the": ("“Thấu kính” nghĩa là gì?", ["Khối trong suốt <b>làm lệch</b> tia sáng"]),
    "liet_ke": ("Ba thành phần của máu?", ["hồng cầu; bạch cầu; tiểu cầu"]),
    "trac_nghiem": ("2 + 2 = ?", ["3", "4", "5", "6"]),
}


def _seed(*kinds):
    def write(srv, seeded):
        with sqlite3.connect(Path(srv.tmp_dir) / "moodlearn.db") as conn:
            subject = conn.execute("INSERT INTO subjects (user_id, name) VALUES ('user-0', 'Địa lý')").lastrowid
            for kind in kinds:
                question, options = KINDS[kind]
                conn.execute(
                    """INSERT INTO questions (user_id, subject_id, dang, origin, question, options_json, correct_index, explanation, flashcard_front, flashcard_back)
                       VALUES ('user-0', ?, ?, 'tay', ?, ?, ?, 'Vì vậy.', ?, ?)""",
                    (subject, kind, question, json.dumps(options), int(len(options) > 1), question, options[0]))
        conn.close()
    return write


def _lesson(page):
    page.evaluate("async () => { await refreshAll(); await launchDaySession(state.subjects[0].id, undefined, 'quiz'); }")
    expect(page.locator("#quizQuestion")).to_be_visible()


def _counted(page) -> int:
    return page.evaluate("async () => (await api('/api/bootstrap')).studied_today_count")


@pytest.mark.parametrize("typed, hint, title, right", [
    ("hà nội.", False, "Đúng rồi!", True), ("ha noi", False, "Gần đúng, sai dấu hoặc chính tả", True),
    ("Hà Nội", True, "Đúng, có xem gợi ý", True), ("Huế", False, "Chưa đúng", False),
])
def test_a_typed_answer(typed, hint, title, right):
    with _app(before=_seed("tu_go")) as (page, _):
        _lesson(page)
        field = page.locator("#quizTypedInput")
        expect(field).to_be_focused()
        page.keyboard.press("Enter")
        expect(page.locator("#quizTypedHint")).to_contain_text("Hãy gõ câu trả lời")
        if hint:
            page.locator("#quizHintBtn").click()
            expect(page.locator("#quizTypedHint")).to_have_text("Bắt đầu bằng “H”, 5 chữ cái, 2 từ")
        field.fill(typed)
        field.press("Enter")
        page.evaluate("document.getElementById('quizTypedForm')?.requestSubmit()")
        expect(page.locator(".feedback-box h3")).to_have_text(title)
        expect(page.locator("#quizAnswerCard p")).to_have_text("Hà Nội")
        expect(page.locator("#arenaNextBtn")).to_be_focused()
        expect(page.locator("#reviewHint")).to_contain_text("Ôn lại sau")
        assert page.evaluate("FocusDeskQuizRun.quiz(state.arena).xp") == (10 if right else 2)
        assert _counted(page) == 1
        row = page.evaluate("async () => (await api('/api/game')).total_exp ?? (await api('/api/game')).exp")
        assert row == (10 if right else 2)


@pytest.mark.parametrize("kind", ["lat_the", "liet_ke"])
@pytest.mark.parametrize("size", [(1280, 655), (390, 844)])
def test_an_answer_the_learner_grades(kind, size):
    with _app(size, before=_seed(kind, "tu_go")) as (page, _):
        _lesson(page)
        if page.locator("#quizTypedInput").count():
            page.locator("#quizDontKnowBtn").click()
            expect(page.locator(".feedback-box h3")).to_have_text("Không sao, xem lại nhé")
            page.locator("#arenaNextBtn").click()
        expect(page.locator("#quizDontKnowBtn")).to_be_hidden()
        page.keyboard.press("3")  # Nothing to grade before the answer is seen.
        expect(page.locator("#quizRevealBtn")).to_be_focused()
        page.keyboard.press("Enter")
        card = page.locator("#quizAnswerCard")
        if kind == "liet_ke":
            expect(card.locator("li")).to_have_text(["hồng cầu", "bạch cầu", "tiểu cầu"])
        else:
            expect(card.locator("p")).to_have_text("Khối trong suốt <b>làm lệch</b> tia sáng")
        expect(page.locator(".quiz-grades button").first).to_be_focused()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        xp = page.evaluate("FocusDeskQuizRun.quiz(state.arena).xp")
        page.keyboard.press("3")
        page.keyboard.press("4")
        expect(page.locator(".feedback-box h3")).to_have_text("Đã ghi: Nhớ")
        expect(page.locator(".quiz-grades [aria-pressed=true]")).to_contain_text("Nhớ")
        assert page.evaluate("FocusDeskQuizRun.quiz(state.arena).xp") == xp  # as on the server


def test_all_kinds_in_one_lesson_with_the_slip_and_without_a_connection():
    with _app(before=_seed(*KINDS)) as (page, _):
        page.evaluate("async () => { await refreshAll(); await launchDaySession(state.subjects[0].id, undefined); }")
        expect(page.locator(".lesson-way[data-way=quiz] b")).to_have_text("Trả lời câu hỏi")
        page.locator(".lesson-way[data-way=quiz]").click()
        page.route("**/api/sync/**", lambda route: route.abort())
        for _ in KINDS:
            expect(page.locator("#quizQuestion")).to_be_visible()
            if page.locator("#quizTypedInput").count():
                page.locator("#quizTypedInput").fill("sai hẳn")
                page.keyboard.press("Enter")
                expect(page.locator("#reviewHint")).to_have_text("Lịch ôn sẽ tính khi đồng bộ")
            elif page.locator("#quizRevealBtn").count():
                page.locator("#quizRevealBtn").click()
                page.locator(".quiz-grades button").nth(1).dblclick()
            else:
                page.locator(".quiz-opt").nth(1).click()
                page.locator("[data-confidence=sure]").click()
            page.locator("#arenaNextBtn").click()
        expect(page.locator("#lessonDone li")).to_have_count(4)
        expect(page.locator("#lessonDone li.bad")).to_have_count(1)
        expect(page.locator("#lessonDone li.bad small")).to_have_text("Hà Nội")
        waiting = "async () => (await FocusDeckDB.getPendingSyncEvents(FocusDeckDB.currentUserId())).length"
        assert page.evaluate(waiting) == 4
        page.unroute("**/api/sync/**")
        page.evaluate("() => FocusDeckSync.sync(true)")
        page.wait_for_function(f"async () => (await ({waiting})()) === 0")
        assert _counted(page) == 4
        page.locator("#lessonRetryWrongBtn").click()
        expect(page.locator("#quizTypedInput")).to_be_visible()


def test_an_input_method_does_not_send_a_half_typed_word():
    with _app(before=_seed("tu_go")) as (page, _):
        _lesson(page)
        page.locator("#quizTypedInput").fill("Hà Nộ")
        page.evaluate("""() => {
            const field = document.getElementById('quizTypedInput');
            field.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }));
            field.form.requestSubmit();
        }""")
        expect(page.locator("#quizTypedForm")).to_be_visible()
        assert page.evaluate("state.arena.entries[0].state") == "open"
        page.evaluate("document.getElementById('quizTypedInput').dispatchEvent(new CompositionEvent('compositionend', { bubbles: true }))")
        page.locator("#quizTypedInput").fill("Hà Nội")
        page.keyboard.press("Enter")
        expect(page.locator(".feedback-box h3")).to_have_text("Đúng rồi!")


def _finish(page, kind):
    if kind == "typed":
        page.locator("#quizTypedInput").fill("Hà Nội")
        page.keyboard.press("Enter")
    elif kind == "self":
        page.locator("#quizRevealBtn").click()
        page.locator(".quiz-grades button").nth(3).click()
    else:
        page.locator(".quiz-opt").nth(1).click()
        page.locator("[data-confidence=sure]").click()
    expect(page.locator("#arenaNextBtn")).to_be_visible()


REPORTED = "async () => (await api(`/api/subjects/${state.subjects[0].id}/questions`)).total"
ON_DEVICE = "async () => (await FocusDeckDB.getQuestions(state.subjects[0].id)).filter((q) => Number(q.is_reported)).length"


@pytest.mark.parametrize("answered", [False, True], ids=["before", "after"])
def test_one_press_takes_a_broken_question_out_and_undo_brings_it_back(answered):
    with _app(before=_seed(*KINDS)) as (page, _):
        _lesson(page)
        for left in (4, 3, 2, 1):
            kind = page.evaluate("answerKind(StudySession.currentEntry(state.arena).question)")
            question = page.locator("#quizQuestion").inner_text()
            if answered:
                _finish(page, kind)
            page.locator("#arenaReportBtn").dblclick()
            expect(page.locator("#toast")).to_contain_text("Đã bỏ câu hỏi này.")
            assert page.evaluate(REPORTED) == 3
            if left > 1:
                expect(page.locator("#quizQuestion")).not_to_have_text(question)
                expect(page.locator("#arenaCounter")).to_have_text(f"Câu {6 - left}/4" if answered else f"Câu {5 - left}/3")
            else:
                expect(page.locator("#lessonDone")).to_be_visible()
            page.locator("#toastActionBtn").click()
            expect(page.locator("#toast")).to_contain_text("Đã giữ lại câu hỏi")
            page.wait_for_function(f"async () => (await ({REPORTED})()) === 4")
            if left > 1 and not answered:
                expect(page.locator("#quizQuestion")).to_have_text(question)
                expect(page.locator("#arenaCounter")).to_have_text(f"Câu {5 - left}/4")
                _finish(page, kind)
                page.locator("#arenaNextBtn").click()
        # Taken back after the last question: the lesson is over, the question is for the next one.
        expect(page.locator("#lessonDone li")).to_have_count(4 if answered else 3)
        assert _counted(page) == (4 if answered else 3)
        page.wait_for_function(f"async () => (await ({ON_DEVICE})()) === 0")


def test_a_list_on_the_back_of_a_flashcard_is_a_list():
    with _app(before=_seed("liet_ke")) as (page, _):
        page.evaluate("async () => { await refreshAll(); await launchDaySession(state.subjects[0].id, undefined, 'flashcard'); }")
        page.locator("#flashcardEl").click()
        expect(page.locator(".fc-text li")).to_have_text(["hồng cầu", "bạch cầu", "tiểu cầu"])


def test_a_report_without_a_connection_says_so_and_the_question_stays():
    with _app(before=_seed("tu_go", "lat_the")) as (page, _):
        _lesson(page)
        question = page.locator("#quizQuestion").inner_text()
        page.route("**/api/questions/drop", lambda route: route.abort())
        page.locator("#arenaReportBtn").click()
        expect(page.locator("#toast")).to_contain_text("Chưa bỏ được câu hỏi.")
        expect(page.locator("#quizQuestion")).to_have_text(question)
        expect(page.locator("#arenaReportBtn")).to_be_enabled()


CASES = [
    ("mitosis", "meiosis", ["mitosis"]), ("mitosis", "meiosis", []), ("meoisis", "meiosis", []), ("Meiosis!", "meiosis", []), ("", "a", []),
    (" .,", "a", []), ("ha noi", "Hà Nội", []), ("đa giác", "da giác", []), ("da giac", "Đa giác", []), ("1945", "1946", []), ("năm 1945", "nam 1945", []),
    ("C", "C++", []), ("c++", "C++", []), ("-5", "5", []), ("5", "-5", []), (".5", "5", []), ("50%", "50", []), ("ti thể", "ty thể", []),
    ("a  b", "a b", []), ("Hà Nội", "ha noi", ["Hà Nội"]), ("photosynthesi", "photosynthesis", []), ("fotosinthesis", "photosynthesis", []),
    ("phtosyntesis", "photosynthesis", []), ("abcd", "abce", []), ("abcde", "abcdf", []), ("“serum”", "Serum", []), ("ribosome", "ribosomes", ["Ribosome."]),
    ("e\u0301", "é", []), ("x" * 40, "y" * 40, []), ("tế bào", "tế  bào  ", []), ("²", "2", []), ("ĐỎ", "đỏ", []),
]


def test_the_screen_grades_as_the_server_does():
    with _app() as (page, _):
        for hint in (False, True):
            shown = page.evaluate("([cases, hint]) => cases.map(([typed, answer, others]) => FocusDeskTypedGrade.grade(typed, answer, others, hint))", [CASES, hint])
            expected = [grade_typed(typed, answer, [o for o in others if o.casefold() != answer.casefold()], hint) for typed, answer, others in CASES]
            assert shown == expected, [case for case, a, b in zip(CASES, shown, expected, strict=True) if a != b]
