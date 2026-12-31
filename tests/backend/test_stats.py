"""GET /api/stats and /api/compare: the numbers of the statistics screen (docs/CONTRACT.md C32, C33)."""

from statistics import mean

import pytest

from backend.app.database import db_session
from backend.sim.learner import LearnerParams
from backend.sim.runner import simulate
from backend.sim.schedulers import SM2Scheduler

from test_progress_page import _account, _activity, _answer, _day, _question, _remembered, _subject, client  # noqa: F401


def _get(client, path: str) -> dict:
    res = client.get(path)
    assert res.status_code == 200, res.text
    return res.json()


def test_an_empty_account_gets_whole_days_and_no_average(client):
    stats = _get(client, "/api/stats")
    assert [d["date"] for d in stats["days"]] == [_day(i) for i in range(-29, 1)]
    assert {(d["answered"], d["right"]) for d in stats["days"]} == {(0, 0)}
    assert [d["date"] for d in stats["due"]] == [_day(i) for i in range(14)]
    assert (stats["subjects"], stats["reviews_to_known"], stats["often_wrong"]) == ([], None, [])
    assert stats["rule_questions"] == {"total": 0, "reported": 0}


def test_answers_are_counted_per_day_and_per_subject(client):
    with db_session() as conn:
        one, two = _subject(conn, name="Một"), _subject(conn, name="Hai")
        _activity(conn, one, _day(0), right=3, wrong=1)
        _activity(conn, two, _day(0), right=1)
        _activity(conn, one, _day(-29), wrong=2)
        _activity(conn, one, _day(-30), right=5)
        _activity(conn, one, _day(0), right=1, kind="boss_bonus")
        _remembered(conn, one)
        _question(conn, one)
        _question(conn, one, is_reported=1)
    stats = _get(client, "/api/stats")
    assert (stats["days"][-1]["answered"], stats["days"][-1]["right"]) == (5, 4)
    assert (stats["days"][0]["answered"], stats["days"][0]["right"]) == (2, 0)
    assert [{k: s[k] for k in ("name", "answered", "right", "known", "total")} for s in stats["subjects"]] == [
        {"name": "Một", "answered": 11, "right": 8, "known": 1, "total": 2},
        {"name": "Hai", "answered": 1, "right": 1, "known": 0, "total": 0},
    ]


def test_reviews_to_known_stops_at_the_first_time_and_skips_what_is_not_known(client):
    with db_session() as conn:
        subject = _subject(conn)
        # Wrong, then right on days -20, -19, -13: known at the 4th answer. The two after it do not count.
        slow = _question(conn, subject, repetitions=5)
        for result, day in (("wrong", -21), ("correct", -20), ("correct", -19), ("correct", -13), ("correct", -7), ("correct", 0)):
            _answer(conn, subject, slow, result, _day(day))
        _remembered(conn, subject)                                            # 3 answers
        _answer(conn, subject, _question(conn, subject, repetitions=1), "correct", _day(0))
        _remembered(conn, subject, is_reported=1)
    assert _get(client, "/api/stats")["reviews_to_known"] == 3.5


def test_only_questions_of_the_rules_count_for_the_generator(client):
    with db_session() as conn:
        subject = _subject(conn)
        for origin, reported in (("luat", 0), ("luat", 0), ("luat", 1), ("tay", 1), ("ai_cu", 0)):
            question = _question(conn, subject, is_reported=reported)
            conn.execute("UPDATE questions SET origin = ? WHERE id = ?", (origin, question))
    assert _get(client, "/api/stats")["rule_questions"] == {"total": 3, "reported": 1}


def test_due_and_often_wrong_reach_further_than_the_progress_page(client):
    with db_session() as conn:
        subject = _subject(conn)
        _question(conn, subject, last_result="correct", next_review_date=_day(13))
        _question(conn, subject, last_result="correct", next_review_date=_day(14))
        for i in range(12):
            _question(conn, subject, text=f"Câu {i}?", wrong_count=i)
    stats = _get(client, "/api/stats")
    assert [d["count"] for d in stats["due"]] == [0] * 13 + [1]
    assert [q["wrong_count"] for q in stats["often_wrong"]] == list(range(11, 1, -1))


def test_another_account_is_not_seen(client):
    with db_session() as conn:
        other = _account(conn)
        subject = _subject(conn, other)
        known = _question(conn, subject, user_id=other, repetitions=3)
        for offset in (-7, -6, 0):
            _answer(conn, subject, known, "correct", _day(offset), user_id=other)
        _question(conn, subject, user_id=other, wrong_count=9, last_result="wrong")
    stats = _get(client, "/api/stats")
    assert (stats["subjects"], stats["often_wrong"], stats["rule_questions"]["total"]) == ([], [], 0)
    assert sum(d["count"] for d in stats["due"]) == 0


def test_the_comparison_is_the_simulation_of_the_outline(client):
    data = _get(client, "/api/compare")
    assert (data["items"], data["days"], data["seeds"]) == (100, 60, 10)
    assert [c["id"] for c in data["cases"]] == ["fast-forget", "medium", "slow-forget", "slower-forget", "slowest-forget"]
    assert [c["added_later"] for c in data["cases"]] == [False] * 3 + [True] * 2
    assert {tuple(a["id"] for a in c["algorithms"]) for c in data["cases"]} == {("sm2", "leitner", "fixed")}
    medium = data["cases"][1]
    runs = [simulate(SM2Scheduler(), LearnerParams(s0=medium["s0"], growth=medium["growth"]), 100, 60, seed) for seed in range(1, 11)]
    sm2 = medium["algorithms"][0]
    assert sm2["retention"] == pytest.approx(mean(r.mean_retention for r in runs), abs=1e-4)
    assert sm2["before"] == pytest.approx(mean(r.mean_before for r in runs), abs=1e-4)
    assert sm2["reviews"] == pytest.approx(mean(r.total_reviews for r in runs), abs=0.1)
    assert sm2["per_review"] == pytest.approx(sm2["retention"] / sm2["reviews"] * 100, rel=0.01)
    assert len(sm2["daily"]) == 60 and sm2["daily"][0] == pytest.approx(mean(r.daily_before[0] for r in runs), abs=1e-4)


@pytest.mark.parametrize("path", ["/api/stats", "/api/compare"])
def test_signing_in_is_needed(client, path):
    assert client.get(path, headers={"Authorization": "Bearer x"}).status_code == 401
