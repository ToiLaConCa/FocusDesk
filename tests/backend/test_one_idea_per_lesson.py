"""Two questions about the same idea never meet in one lesson (Fish, 25/12/2026)."""

from backend.app.logic.daily import select_daily_questions, select_reopen_questions
from backend.app.logic.practice import select_practice_questions

TODAY = "2026-12-25"


def _q(number, excerpt, **more):
    return {"id": number, "origin": "luat", "source_excerpt": excerpt, "session_id": None, "wrong_count": 0, "created_at": TODAY, **more}


def _ids(rows):
    return [row["id"] for row in rows]


def test_new_questions_take_one_of_each_idea_and_the_next_lesson_the_other():
    rows = [_q(1, "Hub là thiết bị."), _q(2, "Hub  là thiết bị. "), _q(3, "Bridge là thiết bị."), _q(4, "Hub nối các máy.")]
    first = select_daily_questions(rows, today=TODAY, bank_only_new=True)
    assert _ids(first.new) == [1, 3, 4]
    left = [{**row, "session_id": 9, "next_review_date": "2026-12-26"} if row["id"] in _ids(first.new) else row for row in rows]
    assert _ids(select_daily_questions(left, today=TODAY, bank_only_new=True).new) == [2]


def test_a_new_question_waits_when_its_idea_is_reviewed_today():
    rows = [_q(1, "Hub là thiết bị.", next_review_date=TODAY, repetitions=1), _q(2, "Hub là thiết bị.", next_review_date=TODAY, repetitions=1),
            _q(3, "Hub là thiết bị."), _q(4, "Bridge là thiết bị.")]
    chosen = select_daily_questions(rows, today=TODAY, bank_only_new=True)
    assert (_ids(chosen.due), _ids(chosen.new)) == ([1], [4])


def test_questions_written_by_hand_or_without_a_source_are_left_alone():
    rows = [_q(1, ""), _q(2, ""), _q(3, "Cùng đoạn.", origin="tay"), _q(4, "Cùng đoạn.", origin="tay")]
    assert len(select_daily_questions(rows, today=TODAY).new) == 4


def test_a_reopened_lesson_and_free_practice_keep_to_it():
    seen = {"next_review_date": TODAY, "repetitions": 1}
    rows = [_q(1, "Hub là thiết bị.", session_id=5), _q(2, "Hub là thiết bị.", **seen), _q(3, "Bridge là thiết bị.", **seen), _q(4, "Modem là thiết bị.", **seen),
            _q(5, "Modem là thiết bị.", session_id=5, **seen)]
    reopened = select_reopen_questions(rows, session_id=5, total_questions=5, completed_questions=1, answered_since_ids=[5], today=TODAY)
    assert _ids(reopened.questions) == [1, 3]
    assert _ids(select_practice_questions(rows)) == [2, 3, 4]


def test_a_new_question_never_pushes_a_due_one_out_of_a_reopened_lesson():
    """Found in review: the pair was thinned before the due question was known to come first."""
    due = {"next_review_date": TODAY, "repetitions": 1}
    later = {"next_review_date": "2027-01-20", "repetitions": 1, "wrong_count": 2}
    for other in ({}, later):
        rows = [_q(2, "Hub là thiết bị.", **other), _q(3, "Hub là thiết bị.", **due)]
        reopened = select_reopen_questions(rows, session_id=5, total_questions=2, completed_questions=1, today=TODAY)
        assert _ids(reopened.questions) == [3]
        assert not reopened.should_complete


def test_a_reopened_lesson_does_not_ask_an_idea_answered_in_it():
    rows = [_q(1, "Hub là thiết bị.", session_id=5, next_review_date="2026-12-26", repetitions=1), _q(2, "Hub là thiết bị.", next_review_date=TODAY, repetitions=1)]
    reopened = select_reopen_questions(rows, session_id=5, total_questions=2, completed_questions=1, answered_since_ids=[1], today=TODAY)
    assert reopened.questions == []
