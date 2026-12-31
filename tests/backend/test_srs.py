"""Tests for backend/app/srs.py and answering SM-2 parity driven by tests/vectors/sm2.json."""

import inspect
import json
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app import srs
from backend.app.answering import record_answer
from backend.app.database import db_session
from backend.app.srs import sm2_update
from backend.sim import sm2 as _core

VECTORS_PATH = Path(__file__).resolve().parents[1] / "vectors" / "sm2.json"
VECTORS = json.loads(VECTORS_PATH.read_text(encoding="utf-8"))["cases"]


@pytest.mark.parametrize("case", VECTORS, ids=[c["name"] for c in VECTORS])
def test_sm2_update_matches_shared_vectors(case: dict) -> None:
    inp = case["input"]
    exp = case["expected"]
    for today in (inp["today"], date.fromisoformat(inp["today"])):
        args = {**inp, "today": today}
        if "error" in exp:
            assert exp == {"error": "ValueError"}
            with pytest.raises(ValueError):
                sm2_update(**args)
            continue
        reps, interval, ef, next_date = sm2_update(**args)
        assert reps == exp["repetitions"]
        assert interval == exp["interval_days"]
        assert ef == pytest.approx(exp["ease_factor"], rel=1e-9)
        assert next_date == exp["next_review_date"]


def test_hand_computed_reviews() -> None:
    assert sm2_update(3, 0, 0, 2.5)[:3] == (1, 1, pytest.approx(2.36))
    assert sm2_update(5, 1, 1, 2.5)[:3] == (2, 6, pytest.approx(2.6))
    assert sm2_update(5, 2, 6, 2.5)[:3] == (3, 15, pytest.approx(2.6))
    assert sm2_update(3, 2, 6, 1.4)[2] == 1.3
    for quality in range(3):
        assert sm2_update(quality, 2, 6, 2.543)[:3] == (0, 1, 2.543)


def test_adapter_delegates(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    error = ValueError("invalid quality")

    def spy(*args):
        calls.append(args)
        if args[0] == 9:
            raise error
        return 7, 19, 2.54321

    monkeypatch.setattr(_core, "sm2_update", spy)
    assert sm2_update(4, 2, 6, 2.567, "2026-12-20") == (7, 19, 2.54321, "2027-01-08")
    with pytest.raises(ValueError) as exc:
        sm2_update(9, 2, 6, 2.567)
    assert exc.value is error
    assert calls == [(4, 2, 6, 2.567), (9, 2, 6, 2.567)]


def test_adapter_has_no_local_formula() -> None:
    source = inspect.getsource(srs)
    assert "ef +" not in source and "0.08" not in source


def test_sm2_update_default_today_uses_current_date() -> None:
    reps, interval, ef, next_date = sm2_update(4, 1, 1, 2.5)
    assert reps == 2
    assert interval == 6
    assert ef == 2.5
    assert next_date == (date.today() + timedelta(days=6)).isoformat()


def test_record_answer_uses_resolved_local_date_for_sm2(client: TestClient) -> None:
    res = client.post("/api/subjects", json={"name": "SRS Parity", "color": "#2F6B46", "icon": "📘"})
    assert res.status_code == 200
    subj_id = int(res.json()["id"])

    with db_session(mode="immediate") as conn:
        cur = conn.execute(
            """
            INSERT INTO questions (
                user_id, subject_id, question, options_json, correct_index,
                explanation, flashcard_front, flashcard_back,
                repetitions, interval_days, ease_factor, gen_source, next_review_date
            )
            VALUES ('user-0', ?, 'Q?', '["A", "B"]', 0, 'Exp', 'F', 'B', 1, 1, 2.5, 'offline', '2020-01-01')
            """,
            (subj_id,),
        )
        q_id = int(cur.lastrowid)

    past_date = (datetime.now().astimezone().date() - timedelta(days=5)).isoformat()
    expected_next = (date.fromisoformat(past_date) + timedelta(days=6)).isoformat()

    with db_session(mode="immediate") as conn:
        result = record_answer(
            conn,
            user_id="user-0",
            question_id=q_id,
            event_id=str(uuid.uuid4()),
            mode="quiz",
            selected_index=0,
            local_date=past_date,
            local_hour=8,
        )

    assert result.interval_days == 6
    assert result.next_review_date == expected_next
