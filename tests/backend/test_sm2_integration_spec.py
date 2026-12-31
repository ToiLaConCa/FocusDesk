"""Executable integration expectations from SM2_INTEGRATION.md section 5."""

import json
from datetime import UTC, datetime
from inspect import getsource
from pathlib import Path
from uuid import uuid4

import pytest
from test_answering import _create_subject, _insert_question, _insert_session

from backend.app import answering, database, srs
from backend.app.api_game import get_user_game_state
from backend.app.database import db_session
from backend.app.logic.exp import load_game_config


@pytest.fixture(autouse=True)
def isolated_answer_db(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "answers.db")


def test_adapter_delegates_quality_unchanged(monkeypatch):
    from backend.sim import sm2

    calls = []
    error = ValueError("invalid quality")

    def update(quality, repetitions, interval, ef):
        calls.append((quality, repetitions, interval, ef))
        if not 0 <= quality <= 5:
            raise error
        return 3, 17, 2.7

    monkeypatch.setattr(sm2, "sm2_update", update)
    assert srs.sm2_update(4, 2, 6, 2.5, "2026-12-01") == (3, 17, 2.7, "2026-12-18")
    for raw in (9, -1):
        with pytest.raises(ValueError) as exc:
            srs.sm2_update(raw, 2, 6, 2.5)
        assert exc.value is error
    assert calls == [(4, 2, 6, 2.5), (9, 2, 6, 2.5), (-1, 2, 6, 2.5)]


def test_adapter_has_no_local_formula():
    source = getsource(srs)
    assert "0.08" not in source and "0.02" not in source


@pytest.mark.parametrize(
    "mode,index,confidence,dont_know,quality,q",
    [
        ("quiz", 0, "sure", False, None, 5),
        ("quiz", 0, "guess", False, None, 3),
        ("quiz", 0, None, False, 5, 4),
        ("quiz", 1, "sure", False, 5, 1),
        ("quiz", 0, None, True, 5, 0),
        ("flashcard", None, None, False, None, 4),
        ("flashcard", None, None, False, 1, 1),
        ("flashcard", None, None, False, 3, 3),
        ("flashcard", None, None, False, 4, 4),
        ("flashcard", None, None, False, 5, 5),
    ],
)
def test_quality_mapping(client, mode, index, confidence, dont_know, quality, q):
    subject = _create_subject(client)
    question = _insert_question(subject)
    with db_session(mode="immediate") as conn:
        conn.execute("DELETE FROM user_settings WHERE user_id = ?", ("user-0",))
        conn.execute("UPDATE questions SET bloom = ? WHERE id = ?", ("3", question))
        answer = answering.record_answer(
            conn, "user-0", question, mode=mode, selected_index=index,
            confidence=confidence, dont_know=dont_know, quality=quality,
            client_ts="2026-12-01T02:30:00+07:00", response_ms=3_600_000,
            now=datetime(2026, 12, 1, tzinfo=UTC),
        )
        assert (answer.quality, answer.is_correct) == (q, q >= 3)
        # I(1)=1. q=5: EF 2.5 + 0.1 = 2.6. q=3: 2.5 + 0.1 - 2*(0.08 + 2*0.02) = 2.36.
        row = conn.execute(
            "SELECT repetitions, interval_days, ease_factor FROM questions WHERE id = ?",
            (question,),
        ).fetchone()
        assert tuple(row) == pytest.approx((int(q >= 3), 1, {5: 2.6, 3: 2.36}.get(q, 2.5)))
        result = "dont_know" if dont_know else "correct" if q >= 3 else "wrong"
        assert answer.result == result
        log, = conn.execute("SELECT * FROM review_log")
        assert dict(log) == {
            "event_id": answer.event_id, "user_id": "user-0", "subject_id": subject,
            "question_id": question, "concept_id": None, "bloom_level": 3,
            "shown_at": None, "answered_at": "2026-11-30T19:30:00+00:00",
            "response_ms": 3_600_000, "hidden_ms": None, "result": result,
            "confidence": confidence, "speed_flag": None, "session_id": None,
            "mode": "practice", "format": mode, "quality": q,
            "local_date": "2026-11-30", "source": "live",
            "prev_repetitions": 0, "prev_interval_days": 0, "prev_ease_factor": 2.5,
            "new_repetitions": row[0], "new_interval_days": row[1], "new_ease_factor": row[2],
        }


def test_dont_know_resets_schedule_and_earns_participation_exp(client):
    subject = _create_subject(client)
    session = _insert_session(subject)
    question = _insert_question(subject, session_id=session)
    with db_session(mode="immediate") as conn:
        before = get_user_game_state(conn, "user-0")
        assert (before["streak"], before["exp"]) == (0, 0)
        conn.execute(
            "UPDATE questions SET repetitions = 2, interval_days = 6, ease_factor = 2.7 WHERE id = ?",
            (question,),
        )
        answer = answering.record_answer(
            conn, "user-0", question, selected_index=0, dont_know=True, confidence="sure",
        )
        assert answer.quality == 0
        row = conn.execute(
            "SELECT repetitions, interval_days, ease_factor FROM questions WHERE id = ?",
            (question,),
        ).fetchone()
        assert tuple(row) == (0, 1, 2.7)
        log = conn.execute(
            "SELECT result, confidence, mode, session_id, bloom_level, response_ms, "
            "prev_repetitions, prev_interval_days, prev_ease_factor FROM review_log WHERE event_id = ?", (answer.event_id,)
        ).fetchone()
        assert tuple(log) == ("dont_know", None, "daily", session, 1, None, 2, 6, 2.7)
        after = get_user_game_state(conn, "user-0")
        assert after["streak"] == 1
        assert after["exp"] == load_game_config()["exp"]["wrong"] == 2
        assert conn.execute(
            "SELECT correct_count FROM daily_sessions WHERE id = ?", (session,)
        ).fetchone()[0] == 0
        assert conn.execute(
            "SELECT is_correct FROM activity_log WHERE event_id = ?", (answer.event_id,)
        ).fetchone()[0] == 0


def test_correct_without_confidence_defaults_to_four(client):
    question = _insert_question(_create_subject(client))
    with db_session(mode="immediate") as conn:
        answer = answering.record_answer(
            conn, "user-0", question, selected_index=0, quality=5, dont_know=False,
        )
        assert (answer.quality, answer.is_correct) == (4, True)


def test_correct_with_confidence_disabled_is_four(client):
    # ask_confidence=0: a correct answer is q=4 (EF-neutral) even if the client sent confidence="sure".
    question = _insert_question(_create_subject(client))
    with db_session(mode="immediate") as conn:
        conn.execute(
            "INSERT INTO user_settings (user_id, ask_confidence) VALUES (?, 0) "
            "ON CONFLICT(user_id) DO UPDATE SET ask_confidence = 0",
            ("user-0",),
        )
        answer = answering.record_answer(
            conn, "user-0", question, selected_index=0, confidence="sure", dont_know=False,
        )
        assert (answer.quality, answer.is_correct) == (4, True)

        wrong = answering.record_answer(
            conn, "user-0", question, selected_index=1, confidence="guess",
            client_ts="invalid", now=datetime(2026, 12, 1, tzinfo=UTC), response_ms=0,
        )
        assert wrong.quality == 1
        assert conn.execute("SELECT COUNT(confidence) FROM review_log").fetchone()[0] == 0
        assert tuple(conn.execute(
            "SELECT answered_at, response_ms FROM review_log WHERE event_id = ?", (wrong.event_id,)
        ).fetchone()) == ("2026-12-01T00:00:00+00:00", 0)


@pytest.mark.parametrize("payload", [
    {"confidence": "maybe"}, {"confidence": []}, {"dont_know": 0},
    {"dont_know": 1}, {"dont_know": "false"}, {"dont_know": None},
    {"response_ms": -1}, {"response_ms": 3_600_001}, {"response_ms": True},
    {"response_ms": 1.0}, {"response_ms": "1"}, {"mode": "practice"},
])
def test_invalid_inputs_leave_no_changes(client, payload):
    question = _insert_question(_create_subject(client))
    with db_session(mode="immediate") as conn:
        before = conn.execute("SELECT * FROM questions").fetchall()
        with pytest.raises(ValueError):
            answering.record_answer(conn, "user-0", question, selected_index=0, **payload)
        assert conn.execute("SELECT * FROM questions").fetchall() == before
        assert not conn.execute("SELECT * FROM study_logs").fetchall()
        assert not conn.execute("SELECT * FROM activity_log").fetchall()
        assert not conn.execute("SELECT * FROM review_log").fetchall()


def test_duplicate_event_does_not_reschedule(client):
    question = _insert_question(_create_subject(client))
    event = str(uuid4())
    with db_session(mode="immediate") as conn:
        for replay in (False, True):
            answer = answering.record_answer(
                conn, "user-0", question, event_id=event, selected_index=0,
                confidence="sure", dont_know=False,
            )
            assert answer.duplicate is replay
            assert conn.execute("SELECT COUNT(*) FROM review_log").fetchone()[0] == 1
            # I(1)=1, I(2)=6. A replay must stay at the first review.
            row = conn.execute(
                "SELECT repetitions, interval_days, ease_factor FROM questions WHERE id = ?",
                (question,),
            ).fetchone()
            assert tuple(row) == pytest.approx((1, 1, 2.6))

        conn.execute("DELETE FROM activity_log WHERE event_id = ?", (event,))
        replay = answering.record_answer(conn, "user-0", question, event_id=event, selected_index=0)
        assert replay.duplicate and not replay.recorded
        assert conn.execute("SELECT repetitions FROM questions").fetchone()[0] == 1
        assert not conn.execute("SELECT * FROM activity_log").fetchall()


def test_shared_sm2_vectors():
    from backend.sim.sm2 import sm2_update

    path = Path(__file__).parents[1] / "vectors" / "sm2.json"
    cases = json.loads(path.read_text(encoding="utf-8"))["cases"]
    assert cases
    for case in cases:
        inputs = case["input"]
        expected = case["expected"]
        args = (
            inputs["quality"], inputs["repetitions"], inputs["interval_days"], inputs["ease_factor"]
        )
        if "error" in expected:
            assert expected == {"error": "ValueError"}
            with pytest.raises(ValueError):
                sm2_update(*args)
            continue
        reps, interval, ef = sm2_update(*args)
        assert (reps, interval) == (expected["repetitions"], expected["interval_days"]), case["name"]
        assert ef == pytest.approx(expected["ease_factor"], rel=1e-9), case["name"]
