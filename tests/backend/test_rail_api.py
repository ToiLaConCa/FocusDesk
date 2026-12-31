"""Numbers of the rail in GET /subjects/{id}/path (docs/CONTRACT.md C23)."""

import uuid

import pytest
from fastapi.testclient import TestClient

from backend.app import database
from backend.app.logic.rail import day_stars
from backend.app.main import app
from tests.backend.test_boss_api import (
    _answer_event,
    _create_isolated_user,
    _push_answers,
    _seed_study_days,
    _seed_subject_and_questions,
)


@pytest.mark.parametrize(
    ("correct", "answers", "stars"),
    [(0, 5, 1), (3, 5, 1), (69, 100, 1), (7, 10, 2), (89, 100, 2), (9, 10, 3), (5, 5, 3)],
)
def test_stars_of_a_day(correct: int, answers: int, stars: int) -> None:
    assert day_stars([70, 90], correct, answers) == stars


def _lesson(user_id: str, subject_id: int, day_number: int, questions: int) -> int:
    with database.db_session() as conn:
        return conn.execute(
            """
            INSERT INTO daily_sessions (user_id, subject_id, day_number, session_date, total_questions, status)
            VALUES (?, ?, ?, '2026-01-01', ?, 'in_progress')
            """,
            (user_id, subject_id, day_number, questions),
        ).lastrowid


def test_path_has_the_study_days_of_the_subject() -> None:
    uid, headers = _create_isolated_user(f"rail_{uuid.uuid4().hex[:6]}")
    subj, qs = _seed_subject_and_questions(uid, count=12, answered=False)
    other, _ = _seed_subject_and_questions(uid, count=1)
    _seed_study_days(uid, other, 3)
    with TestClient(app, headers=headers) as c:
        assert c.get(f"/api/subjects/{subj}/path").json()["days"] == []

        first, second = _lesson(uid, subj, 0, questions=4), _lesson(uid, subj, 1, questions=10)
        events = [_answer_event(q, correct=i != 0, local_date="2026-01-05", minute=i) for i, q in enumerate(qs[:6])]
        for i, event in enumerate(events):
            event["payload"]["session_id"] = first if i < 4 else second
        events += [_answer_event(q, correct=False, local_date="2026-01-06", minute=i) for i, q in enumerate(qs[:4])]
        events += [_answer_event(q, correct=True, local_date="2026-01-07", minute=i) for i, q in enumerate(qs[:5])]
        assert len(_push_answers(c, events)["accepted"]) == 15

        path = c.get(f"/api/subjects/{subj}/path").json()
        assert path["days"] == [
            {"date": "2026-01-05", "answers": 6, "correct": 5, "stars": 2, "lesson_day": 0},
            {"date": "2026-01-07", "answers": 5, "correct": 5, "stars": 3, "lesson_day": None},
        ]
        assert (path["answers"], path["correct"]) == (15, 10)  # four answers on the 6th are no study day
        assert [d["date"] for d in path["days"]] == c.get(f"/api/boss?subject_id={subj}").json()["study_days"]


def test_subjects_have_their_study_days_and_the_last_one() -> None:
    """"Ngày N" is one number on every screen: made from the same study days as the rail and the boss."""
    uid, headers = _create_isolated_user(f"days_{uuid.uuid4().hex[:6]}")
    _, stranger = _create_isolated_user(f"days_{uuid.uuid4().hex[:6]}")
    subj, qs = _seed_subject_and_questions(uid, count=5, answered=False)
    other, _ = _seed_subject_and_questions(uid, count=1)
    new, _ = _seed_subject_and_questions(uid, count=1, answered=False)
    _seed_study_days(uid, other, 3)
    with TestClient(app, headers=headers) as c:
        for day, answers in (("2026-01-05", 5), ("2026-01-06", 5), ("2026-01-07", 4)):
            events = [_answer_event(q, correct=True, local_date=day, minute=i) for i, q in enumerate(qs[:answers])]
            assert len(_push_answers(c, events)["accepted"]) == answers
        rows = {row["id"]: row for row in c.get("/api/subjects").json()}
        for subject in (subj, other, new):
            days = [day["date"] for day in c.get(f"/api/subjects/{subject}/path").json()["days"]]
            assert (rows[subject]["study_days"], rows[subject]["last_study_day"]) == (len(days), max(days, default=None))
        assert (rows[subj]["study_days"], rows[subj]["last_study_day"], rows[new]["study_days"]) == (2, "2026-01-06", 0)
        assert rows[other]["study_days"] == 3
    with TestClient(app, headers=stranger) as c:
        assert c.get("/api/subjects").json() == []
