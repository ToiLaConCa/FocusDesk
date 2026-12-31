"""CONTRACT C15 (Fish, 26/12/2026): a question put right today waits for its day, and the app says when nothing is left."""

import sqlite3
from datetime import date, timedelta

import pytest
from desktop_app import data_of, server


def _ask(conn, subject, names):
    for name in names:
        conn.execute(
            """INSERT INTO questions (user_id, subject_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back, dang)
               VALUES ('user-0', ?, ?, '["a","b","c","d"]', 0, 'x', 'x', 'x', 'trac_nghiem')""", (subject, name))


@pytest.fixture
def desk(tmp_path):
    """Three questions of one subject, learned in lessons of any size."""
    home = tmp_path / "du-lieu"
    with server(home) as call:
        call("POST", "/api/desktop/name", {"name": "An"})
        sid = call("POST", "/api/subjects", {"name": "OOP"})[1]["id"]
        db = data_of(home) / "moodlearn.db"
        with sqlite3.connect(db) as conn:
            _ask(conn, sid, ["A", "B", "C"])

        class Desk:
            id = sid

            def add(self, *names):
                with sqlite3.connect(db) as conn:
                    _ask(conn, sid, names)

            def yesterday(self):
                """Everything so far happened a day earlier."""
                with sqlite3.connect(db) as conn:
                    conn.execute("UPDATE review_log SET local_date = date(local_date, '-1 day'), answered_at = datetime(answered_at, '-1 day')")
                    conn.execute("UPDATE questions SET next_review_date = date(next_review_date, '-1 day')")
                    conn.execute("UPDATE daily_sessions SET session_date = date(session_date, '-1 day')")

            def start(self, **more):
                return call("POST", f"/api/subjects/{sid}/sessions/start", {"mood": "normal", **more})

            def lesson(self, right, **more):
                """One lesson; `right`: the names answered right the first time, the others are wrong and stay so."""
                status, body = self.start(**more)
                assert status == 200, body
                for q in body["questions"]:
                    status, said = call("POST", f"/api/questions/{q['id']}/answer", {
                        "mode": "quiz", "selected_index": 0 if q["question"] in right else 1, "session_id": body["session"]["id"]})
                    assert status == 200, said
                return sorted(q["question"] for q in body["questions"])

            def subject(self):
                return call("GET", "/api/subjects")[1][0]

            def plan(self):
                return call("GET", "/api/bootstrap")[1]["daily_plan"]

        yield Desk()


def test_a_wrong_one_comes_back_until_it_is_right_and_then_waits(desk):
    assert desk.lesson("AB") == ["A", "B", "C"]
    assert desk.lesson("") == ["C"]  # wrong again
    assert desk.lesson("C") == ["C"]
    status, said = desk.start()
    assert (status, said["code"]) == (409, "DONE_TODAY")
    assert said["detail"] == "Hôm nay hết câu mới rồi, mai ôn tiếp 3 câu."


def test_nothing_is_stored_by_the_refusal_and_again_opens_a_lesson(desk):
    desk.lesson("ABC")
    before = desk.subject()["latest_day"]
    assert desk.start()[0] == 409
    assert desk.subject()["latest_day"] == before
    assert desk.lesson("AB", again=True) == ["A", "B", "C"]
    assert desk.lesson("C") == ["C"]  # wrong after it had been right: today again
    assert desk.start()[0] == 409


def test_a_lesson_gone_over_again_and_closed_at_once_can_be_opened_again(desk):
    desk.lesson("ABC")
    opened = desk.start(again=True)[1]
    day = opened["session"]["day_number"]
    assert desk.start(day_number=day)[1]["code"] == "DONE_TODAY"
    status, body = desk.start(day_number=day, again=True)
    assert status == 200 and len(body["questions"]) == 3 and body["session"]["status"] != "completed"
    assert desk.lesson("ABC", day_number=day, again=True) == ["A", "B", "C"]
    assert desk.start(day_number=day + 1)[1]["code"] == "DONE_TODAY"


def test_a_new_document_is_not_kept_waiting_by_such_a_lesson(desk):
    desk.lesson("ABC")
    day = desk.start(again=True)[1]["session"]["day_number"]
    desk.add("D")
    assert desk.start(day_number=day)[1]["session"]["status"] == "completed"
    assert desk.lesson("D") == ["D"]


def test_the_next_day_they_are_due(desk):
    desk.lesson("AB")
    desk.lesson("C")
    assert desk.start()[0] == 409
    desk.yesterday()
    assert desk.plan()["by_subject"] == {} or desk.plan()["by_subject"][str(desk.id)]["normal"] == 3
    assert desk.lesson("ABC") == ["A", "B", "C"]


def test_a_new_document_gives_only_the_new_ones(desk):
    desk.lesson("AB")
    desk.lesson("C")
    assert desk.start()[0] == 409
    desk.add("D", "E")
    assert desk.lesson("DE") == ["D", "E"]


def test_the_card_counts_what_is_remembered(desk):
    assert desk.subject()["remembering_count"] == 0
    desk.lesson("AB")
    assert (desk.subject()["remembering_count"], desk.subject()["question_count"], desk.subject()["mastered_count"]) == (2, 3, 0)
    desk.lesson("C")  # put right on the same day: the schedule, and so this number, moves when it is right on its day
    assert desk.subject()["remembering_count"] == 2
    desk.yesterday()
    desk.lesson("ABC")
    assert desk.subject()["remembering_count"] == 3


def test_none_due_tomorrow_is_said_without_a_number(desk, tmp_path):
    desk.lesson("ABC")
    with sqlite3.connect(data_of(tmp_path / "du-lieu") / "moodlearn.db") as conn:
        conn.execute("UPDATE questions SET next_review_date = ?", ((date.today() + timedelta(days=6)).isoformat(),))
    assert desk.start()[1]["detail"] == "Hôm nay hết câu mới rồi, mai cũng chưa có câu nào tới hạn ôn."
