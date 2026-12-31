"""CONTRACT C29: the quality of every kind of answer, worked out by hand from section 4.4 of the outline."""

import json

import pytest

from backend.app.database import db_session
from backend.app.logic import grading


@pytest.mark.parametrize(("right", "confidence", "response_ms", "quality"), [
    (True, "sure", 5000, 5),
    (True, "guess", 5000, 3),
    (True, None, 5000, 4),  # the app does not ask: the setting is off
    (False, "sure", 5000, 1),
    (False, "guess", 10, 1),
    (True, "sure", 999, 3),  # faster than the least time to read it
    (True, "sure", 1000, 5),
    (True, None, 0, 3),
    (True, "sure", None, 5),  # no time known
])
def test_a_choice(right, confidence, response_ms, quality):
    assert grading.grade_choice(right, confidence, response_ms, least_ms=1000) == quality


def test_the_least_time_to_read():
    assert grading.least_reading_ms(["Đây là gì?", "A", "B", "C", "D"]) == 800  # 7 words: 700 ms, but never under 800
    assert grading.least_reading_ms(["một hai ba bốn năm sáu", "bảy tám", "chín", "mười", "mười một"]) == 1200  # 12 words
    assert grading.least_reading_ms([]) == 800


def test_cards_and_lists_are_graded_by_the_student():
    assert [grading.grade_card(q) for q in (1, 3, 4, 5, None)] == [1, 3, 4, 5, 4]
    assert grading.SELF_GRADES == (1, 3, 4, 5)
    assert (grading.DONT_KNOW, grading.WRONG) == (0, 1)


@pytest.mark.parametrize(("typed", "answer", "quality"), [
    ("bộ nhớ đệm", "bộ nhớ đệm", 5),
    ("  Bộ  NHỚ đệm. ", "bộ nhớ đệm", 5),
    ("bo nho dem", "bộ nhớ đệm", 4),  # no accents
    ("bộ nhớ đêm", "bộ nhớ đệm", 4),
    ("ribosom", "ribosome", 4),  # 8 letters: one slip
    ("rybosom", "ribosome", 1),  # two
    ("chromosme", "chromosomes", 4),  # 11 letters: two slips
    ("chromsme", "chromosomes", 1),  # three
    ("heat", "heap", 1),  # under 5 letters: none
    ("HEAP", "heap", 5),
    ("1945", "1946", 1),  # a number is right or wrong
    ("năm 1945", "năm 1946", 1),
    ("log 2 n", "log 3 n", 1),
    ("5", "-5", 1),
    ("50", "50%", 1),
    ("C", "C++", 1),
    ("c++", "C++", 5),
    (".5", ".5", 5),
    ("5", ".5", 1),
    ("(ATP)", "ATP", 5),
    ("", "ATP", 1),
    ("...", "ATP", 1),
    ("một thứ hoàn toàn khác", "bộ nhớ đệm", 1),
])
def test_a_typed_answer(typed, answer, quality):
    assert grading.grade_typed(typed, answer, [], used_hint=False) == quality
    assert grading.grade_typed(typed, answer, [], used_hint=True) == (3 if quality >= 4 else 1)


def test_another_word_of_the_material_is_not_a_slip():
    assert grading.grade_typed("mitosis", "miosis", [], used_hint=False) == 4
    assert grading.grade_typed("Mitosis", "miosis", ["ATP", "mitosis"], used_hint=False) == 1
    assert grading.grade_typed("miosis", "miosis", ["mitosis"], used_hint=False) == 5


def test_two_answers_far_apart_are_compared_quickly():
    assert not grading.is_small_slip("a" * 300, "b" * 300)


@pytest.mark.parametrize(("quality", "due", "day", "early"), [
    (4, "2026-01-07", "2026-01-06", True),
    (3, "2026-01-07", "2026-01-06", True),
    (4, "2026-01-07", "2026-01-07", False),
    (4, "2026-01-07", "2026-01-08", False),
    (1, "2026-01-07", "2026-01-06", False),  # a wrong answer always counts
    (4, "", "2026-01-06", False),
    (4, None, "2026-01-06", False),
])
def test_early(quality, due, day, early):
    assert grading.is_early(quality, due, day) is early


def test_typed_answers_through_the_api_use_the_other_answers_of_the_subject_and_log_no_text(client):
    subject = client.post("/api/subjects", json={"name": "Sinh học", "icon": "📘", "color": "#2F6B46"}).json()["id"]
    try:
        with db_session() as conn:
            def question(*options, correct=0):
                return conn.execute(
                    """INSERT INTO questions (user_id, subject_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back)
                       VALUES ('user-0', ?, 'Quá trình nào chia nhân?', ?, ?, '', '', '')""",
                    (subject, json.dumps(options), correct),
                ).lastrowid

            first, second = question("miosis"), question("x", "Mitosis", "y", "z", correct=1)
            conn.execute("UPDATE questions SET options_json = 'broken' WHERE id = ?", (question("a"),))

        def send(qid, text, event_id, **more):
            payload = {"question_id": qid, "answer_text": text, "local_date": "2026-01-01", "local_hour": 9, **more}
            return client.post("/api/sync/push", json={"device_id": "d", "events": [
                {"event_id": event_id, "type": "answer", "client_ts": "2026-01-01T02:00:00Z", "payload": payload}]}).json()

        def quality(qid, text, event_id, **more):
            return send(qid, text, event_id, **more)["results"][event_id]["quality"]

        assert quality(first, "mitosis", "00000000-0000-4000-8000-0000000c2901") == 1
        assert quality(first, "myosis", "00000000-0000-4000-8000-0000000c2902") == 4
        assert quality(second, "chữ-tôi-gõ", "00000000-0000-4000-8000-0000000c2903") == 1
        assert quality(second, "mitosis", "00000000-0000-4000-8000-0000000c2904", used_hint=True) == 3
        assert send(second, "mitosis", "00000000-0000-4000-8000-0000000c2904")["duplicate"]
        assert send(second, "x" * 301, "00000000-0000-4000-8000-0000000c2905")["rejected"][0]["code"] == "INVALID_PAYLOAD"
        with db_session() as conn:
            assert conn.execute("SELECT COUNT(*) FROM review_log WHERE question_id = ?", (second,)).fetchone()[0] == 2
            tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
            stored = [str(tuple(row)) for table in tables for row in conn.execute(f'SELECT * FROM "{table}"')]
        assert not [row for row in stored if "chữ-tôi-gõ" in row]
    finally:
        client.delete(f"/api/subjects/{subject}")
