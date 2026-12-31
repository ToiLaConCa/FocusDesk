"""The two ways of a lesson: rules without a screen (docs/STUDY_SESSION.md R12, R18-R21)."""

import pytest
from playwright.sync_api import sync_playwright
from test_study_session import (
    SAMPLE_DOC_A,
    IsolatedServer,
    _abort_sync,
    _open_authenticated_page,
    _read_sync_queue,
    _seed_user_and_subjects,
)

LESSON = """(mode) => StudySession.create({
    subjectId: 88, sessionId: 9001, seedRow: { id: 9001, subject_id: 88, total_questions: 4, day_number: 0 }, mode,
    questions: [1, 2, 3, 4].map((id) => ({ id, subject_id: 88, options: ['a', 'b'], correct_index: 1 })),
})"""


@pytest.fixture(scope="module")
def page():
    with IsolatedServer() as srv, sync_playwright() as p:
        token, _ = _seed_user_and_subjects(srv.url, [("Sinh học", SAMPLE_DOC_A, 1)])
        browser = p.chromium.launch(headless=True)
        context, opened = _open_authenticated_page(browser, srv.url, token)
        _abort_sync(opened)
        opened.evaluate(f"() => {{ window.lesson = {LESSON}; }}")
        yield opened
        context.close()
        browser.close()


def test_the_way_is_chosen_once(page):
    assert page.evaluate(
        """() => {
            const s = lesson(null);
            const seen = [s.mode, StudySession.chooseMode(s, 'other'), StudySession.chooseMode(s, 'flashcard'), s.mode];
            return [...seen, StudySession.chooseMode(s, 'quiz'), s.mode, lesson('flashcard').mode];
        }"""
    ) == [None, False, True, "flashcard", False, "flashcard", "flashcard"]


def test_a_quiz_counts_results_combo_and_xp_and_asks_nothing_again(page):
    out = page.evaluate(
        """async () => {
            const s = lesson('quiz');
            const seen = [FocusDeskQuizRun.quiz(s)];
            for (const [i, given] of [1, 0, 1, 1].entries()) {
                await StudySession.submit(s, i, { mode: 'quiz', selected_index: given });
                seen.push(FocusDeskQuizRun.quiz(s));
                StudySession.advance(s, i);
            }
            return { seen, entries: s.entries.length, over: StudySession.currentEntry(s) };
        }"""
    )
    first, *_, last = out["seen"]
    assert (first["results"], first["combo"], first["xp"], first["total"]) == ([None] * 4, 0, 0, 4)
    assert [s["combo"] for s in out["seen"]] == [0, 1, 0, 1, 2]
    assert [s["xp"] for s in out["seen"]] == [0, 10, 12, 22, 32]
    assert last["results"] == ["right", "wrong", "right", "right"]
    assert (last["right"], [q["id"] for q in last["wrong"]]) == (3, [2])
    assert (out["entries"], out["over"]) == (4, None)


def test_a_failed_save_and_a_reported_question_are_no_result(page):
    out = page.evaluate(
        """async () => {
            const s = lesson('quiz');
            const open = FocusDeckDB.open;
            FocusDeckDB.open = () => Promise.reject(new Error('full'));
            const failed = await StudySession.submit(s, 0, { mode: 'quiz', selected_index: 1 }).finally(() => { FocusDeckDB.open = open; });
            StudySession.markReported(s, 1);
            return [failed.ok, FocusDeskQuizRun.quiz(s)];
        }"""
    )
    assert out[0] is False
    assert (out[1]["results"], out[1]["total"], out[1]["xp"]) == ([None] * 3, 3, 0)


def test_cards_known_and_forgotten(page):
    out = page.evaluate(
        """async () => {
            const s = lesson('flashcard');
            const seen = [];
            for (const quality of [5, 1, 3, 4, 4]) {
                const { key } = StudySession.currentEntry(s);
                StudySession.flipCard(s, key);
                await StudySession.submit(s, key, { mode: 'flashcard', quality });
                StudySession.advance(s, key);
                const run = FocusDeskQuizRun.cards(s);
                seen.push([run.known, run.total, run.forgotten.map((q) => q.id)]);
            }
            return seen;
        }"""
    )
    # The forgotten card comes once more at the end: then it is known, and still one to read again.
    assert out == [[1, 4, []], [1, 4, [2]], [2, 4, [2]], [3, 4, [2]], [4, 4, [2]]]


def test_a_reported_question_is_not_asked_again(page):
    """Reported after its wrong answer: the result stays, but it is neither in "Ôn lại câu sai" nor to be read again."""
    out = page.evaluate(
        """async () => {
            const ids = (questions) => questions.map((q) => q.id);
            const s = lesson('quiz');
            for (const [i, given] of [0, 0, 1, 1].entries()) {
                await StudySession.submit(s, i, { mode: 'quiz', selected_index: given });
                if (i === 0) StudySession.markReported(s, i);
                StudySession.advance(s, i);
            }
            const quiz = FocusDeskQuizRun.quiz(s);
            const c = lesson('flashcard');
            const reported = [];
            for (let entry = StudySession.currentEntry(c); entry; entry = StudySession.currentEntry(c)) {
                StudySession.flipCard(c, entry.key);
                await StudySession.submit(c, entry.key, { mode: 'flashcard', quality: entry.question.id < 4 && !entry.retry ? 1 : 4 });
                // Card 1 the first time it is seen, card 2 when it comes back.
                if (entry.question.id === 1 || (entry.question.id === 2 && entry.retry)) reported.push(ids(StudySession.markReported(c, entry.key).map((e) => e.question)));
                StudySession.advance(c, entry.key);
            }
            return {
                quiz: [quiz.results, quiz.right, quiz.total, ids(quiz.wrong), ids(FocusDeskQuizRun.askable(s))],
                cards: [reported, ids(FocusDeskQuizRun.cards(c).forgotten), ids(FocusDeskQuizRun.askable(c))],
            };
        }"""
    )
    assert out["quiz"] == [["wrong", "wrong", "right", "right"], 2, 4, [2], [2, 3, 4]]
    assert out["cards"] == [[[1], []], [3], [3, 4]]


def test_again_is_the_same_lesson_with_some_of_its_questions(page):
    before = len(_read_sync_queue(page))
    out = page.evaluate(
        """async () => {
            const s = lesson('quiz');
            const next = StudySession.again(s, FocusDeskQuizRun.quiz(s).results.map((_, i) => s.questions[i]).slice(1, 3), 'quiz');
            const res = await StudySession.submit(next, 0, { mode: 'quiz', selected_index: 1 });
            return [next.mode, next.sessionId, next.owner === s.owner, next.cacheOwner === s.cacheOwner, next.questions.map((q) => q.id), res.ok];
        }"""
    )
    assert out == ["quiz", 9001, True, True, [2, 3], True]
    event = _read_sync_queue(page)[before]
    assert (event["payload"]["session_id"], event["repeat"], event["retry"]) == (9001, True, False)


def test_dates_come_from_the_server_only(page):
    rows = "new Map([[1, { next_review_date: '2026-12-25' }], [2, { next_review_date: '2026-12-30' }], [3, {}]])"
    due = f"(ids, waiting) => FocusDeskQuizRun.due(ids, {rows}, new Set(waiting), '2026-12-24', '2026-12-25')"
    assert page.evaluate(f"() => [({due})([1, 2], []), ({due})([1, 2], [2]), ({due})([1, 3], []), ({due})([1, 9], []), ({due})([], [])]") == [
        {"today": 0, "tomorrow": 1}, None, None, None, {"today": 0, "tomorrow": 0},
    ]


def test_a_lesson_over_midnight_tells_today_from_tomorrow(page):
    """Wrong before midnight, finished after it: the question is due today, not tomorrow."""
    rows = "new Map([[1, { next_review_date: '2026-12-25' }], [2, { next_review_date: '2026-12-26' }], [3, { next_review_date: '2026-12-31' }]])"
    assert page.evaluate(
        f"""() => [[1, 2, 3], [1], [2, 3], [3]].map((ids) =>
            formatDueText(FocusDeskQuizRun.due(ids, {rows}, new Set(), '2026-12-25', '2026-12-26')))"""
    ) == [
        "1 câu cần ôn lại hôm nay, 1 câu quay lại vào ngày mai", "1 câu cần ôn lại hôm nay", "1 câu quay lại vào ngày mai", "Không còn câu nào nợ",
    ]
    assert page.evaluate("() => formatDueText(null)") == "Lịch ôn sẽ tính khi đồng bộ"
