"""Atomic sync pushes and exactly-once scheduling across replays."""

from uuid import uuid4

import pytest

from backend.app import sync
from backend.app.database import db_session


@pytest.fixture
def answer(client):
    subject = client.post("/api/subjects", json={"name": "Replay"}).json()
    with db_session() as conn:
        qid = conn.execute(
            """INSERT INTO questions (user_id, subject_id, question, options_json,
               correct_index, explanation, flashcard_front, flashcard_back, gen_source)
               VALUES ('user-0', ?, 'Q?', '["A","B"]', 0, 'Exp', 'Q', 'A', 'offline')""",
            (subject["id"],),
        ).lastrowid
    yield {"event_id": str(uuid4()), "type": "answer", "client_ts": "2026-01-01T00:00:00Z",
            "payload": {"question_id": qid, "selected_index": 0}}
    client.delete(f"/api/subjects/{subject['id']}")


def push(client, *events):
    response = client.post("/api/sync/push", json={"device_id": "replay", "events": events})
    assert response.status_code == 200
    return response.json()


def state(event):
    qid = event["payload"]["question_id"]
    with db_session() as conn:
        question = conn.execute("SELECT * FROM questions WHERE id = ?", (qid,)).fetchone()
        counts = conn.execute(
            """SELECT (SELECT count(*) FROM study_logs WHERE question_id = ?),
                      (SELECT count(*) FROM activity_log WHERE subject_id = ?),
                      (SELECT count(*) FROM change_log WHERE entity = 'question' AND entity_id = ?),
                      (SELECT count(*) FROM sync_events WHERE event_id = ?)""",
            (qid, question["subject_id"], str(qid), event["event_id"]),
        ).fetchone()
        return dict(question), tuple(counts)


def fail_after_writes(monkeypatch, event, error=RuntimeError):
    original = sync.record_answer

    def injected(*args, **kwargs):
        result = original(*args, **kwargs)
        if kwargs["event_id"] == event["event_id"]:
            raise error("injected after answer")
        return result

    monkeypatch.setattr(sync, "record_answer", injected)


@pytest.mark.parametrize(("error", "code"), [
    (ValueError, "INVALID_PAYLOAD"),
    (RuntimeError, "INTERNAL_ERROR"),
    (sync.QuestionNotFoundError, "QUESTION_NOT_FOUND"),
])
def test_rollback_and_replay(client, answer, monkeypatch, error, code):
    before = state(answer)
    with monkeypatch.context() as patch:
        fail_after_writes(patch, answer, error)
        assert push(client, answer) == {"accepted": [], "duplicate": [], "results": {},
                                        "rejected": [{"event_id": answer["event_id"], "code": code}]}
    assert state(answer) == before
    assert push(client, answer)["accepted"] == [answer["event_id"]]
    question, counts = state(answer)
    assert (question["repetitions"], question["interval_days"]) == (1, 1)
    assert counts == (1, 1, 1, 1)


@pytest.mark.parametrize("mode", ["practice", False, 0, []])
def test_invalid_mode_rejected_without_changes(client, answer, mode):
    answer["payload"]["mode"] = mode
    before = state(answer)
    assert push(client, answer) == {
        "accepted": [],
        "duplicate": [],
        "results": {},
        "rejected": [{"event_id": answer["event_id"], "code": "INVALID_PAYLOAD"}],
    }
    assert state(answer) == before
    with db_session() as conn:
        assert conn.execute(
            "SELECT 1 FROM review_log WHERE event_id = ?", (answer["event_id"],)
        ).fetchone() is None


def test_duplicate_does_not_reschedule(client, answer):
    assert push(client, answer)["accepted"] == [answer["event_id"]]
    before = state(answer)
    assert push(client, answer)["duplicate"] == [answer["event_id"]]
    assert state(answer) == before


def test_middle_failure(client, answer, monkeypatch):
    first, last = [dict(answer, event_id=str(uuid4())) for _ in range(2)]
    original = sync.record_answer

    def fail_review_insert(conn, **kwargs):
        if kwargs["event_id"] == answer["event_id"]:
            conn.execute("""CREATE TEMP TRIGGER fail_review BEFORE INSERT ON review_log
                            BEGIN SELECT RAISE(ABORT, 'forced review failure'); END""")
        return original(conn, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(sync, "record_answer", fail_review_insert)
        result = push(client, first, answer, last)
    assert result["accepted"] == [first["event_id"], last["event_id"]]
    assert result["rejected"] == [{"event_id": answer["event_id"], "code": "INTERNAL_ERROR"}]
    assert set(result["results"]) == set(result["accepted"])
    assert state(answer)[1] == (2, 2, 2, 0)
    with db_session() as conn:
        assert conn.execute(
            "SELECT 1 FROM review_log WHERE event_id = ?", (answer["event_id"],)
        ).fetchone() is None
    assert push(client, answer)["accepted"] == [answer["event_id"]]
    assert push(client, answer)["duplicate"] == [answer["event_id"]]
    question, counts = state(answer)
    assert question["repetitions"] == 1  # the later ones came before the due date: practice
    assert counts == (3, 3, 3, 1)


@pytest.mark.parametrize("mode", ["deferred", "immediate"])
def test_request_rollback(answer, mode):
    before = state(answer)
    with pytest.raises(RuntimeError, match="request failed"), db_session(mode=mode) as conn:
        result = sync.push_events(conn, "user-0", "replay", [answer])
        assert result["accepted"] == [answer["event_id"]]
        raise RuntimeError("request failed")
    assert state(answer) == before


@pytest.mark.parametrize("path", ["rest", "sync"])
@pytest.mark.parametrize(("fields", "expected_mode"), [
    ({"response_ms": None}, "quiz"),
    ({"mode": None, "quality": {"ignored": True}}, "quiz"),
    ({"mode": "", "quality": [2]}, "quiz"),
    ({"mode": "flashcard", "quality": None}, "flashcard"),
    ({"confidence": None, "legacy_key": True}, "quiz"),
])
def test_legacy_answer_defaults(client, answer, path, fields, expected_mode):
    qid = answer["payload"]["question_id"]
    if path == "rest":
        response = client.post(f"/api/questions/{qid}/answer", json={"selected_index": 0, **fields})
        assert response.status_code == 200
        result = response.json()
    else:
        answer["payload"].update(fields)
        response = push(client, answer)
        assert response["accepted"] == [answer["event_id"]]
        result = response["results"][answer["event_id"]]
    assert (result["quality"], result["result"]) == (4, "correct")
    with db_session() as conn:
        row = conn.execute(
            "SELECT format, response_ms, confidence FROM review_log WHERE question_id = ?", (qid,)
        ).fetchone()
        assert tuple(row) == (expected_mode, None, None)


@pytest.mark.parametrize(("field", "values"), [
    ("mode", ["practice"]),
    ("confidence", ["maybe", True, 1, []]),
    ("dont_know", ["false", "true", 0, 1, None]),
    ("quality", [0, 2, 9, True, 3.0, "4"]),
    ("response_ms", [True, 1.0, "1", -1, 3_600_001]),
])
def test_invalid_answer_fields(client, answer, field, values):
    before = state(answer)
    qid = answer["payload"]["question_id"]
    for value in values:
        payload = {field: value}
        if field == "quality":
            payload["mode"] = "flashcard"
        response = client.post(f"/api/questions/{qid}/answer", json=payload)
        assert response.status_code == 422
        body = response.json()
        assert set(body) == {"code", "detail"}
        assert body["code"] == "INVALID_" + field.upper()
        assert isinstance(body["detail"], str) and body["detail"]
        answer["payload"].update(payload)
        result = push(client, answer)
        assert result["rejected"] == [{"event_id": answer["event_id"], "code": "INVALID_PAYLOAD"}]
        assert result["results"] == {}
        assert state(answer) == before
        with db_session() as conn:
            assert conn.execute("SELECT 1 FROM review_log WHERE question_id = ?", (qid,)).fetchone() is None


def test_replay_uses_original_schedule(client, answer):
    answer["payload"].update(local_date="2025-01-01", local_hour=10)
    first = answer["event_id"]
    second = dict(answer, event_id=str(uuid4()), payload={**answer["payload"], "local_date": "2025-01-02"})
    result = push(client, answer, second)
    assert result["results"][first] == {
        "quality": 4, "result": "correct", "next_review_date": "2025-01-02",
        "interval_days": 1, "repetitions": 1, "ease_factor": 2.5,
    }
    assert result["results"][second["event_id"]]["next_review_date"] == "2025-01-08"
    replay = push(client, answer, second)
    assert replay["duplicate"] == result["accepted"]
    assert replay["results"] == result["results"]
    with db_session() as conn:
        conn.execute("UPDATE review_log SET new_ease_factor = NULL WHERE event_id = ?", (first,))
    assert push(client, answer)["results"] == {}


def test_legacy_duplicate_without_review(client, answer):
    subject = state(answer)[0]["subject_id"]
    event = answer["event_id"]
    with db_session() as conn:
        conn.execute(
            """INSERT INTO activity_log (event_id, user_id, subject_id, kind, is_correct, local_date, local_hour)
               VALUES (?, 'user-0', ?, 'answer', 1, '2025-01-01', 10)""", (event, subject),
        )
        conn.execute(
            """INSERT INTO sync_events (event_id, user_id, device_id, event_type, status)
               VALUES (?, 'user-0', 'legacy', 'answer', 'accepted')""", (event,),
        )
    result = push(client, answer)
    assert result["duplicate"] == [event]
    assert result["results"] == {}
