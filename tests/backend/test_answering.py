"""Tests for shared answer grading/recording and sync push answer events (CONTRACT C9.1)."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from backend.app import answering
from backend.app.auth import (
    generate_token,
    get_token_expiration,
    hash_password,
    hash_token,
)
from backend.app.database import db_session
from backend.app.srs import sm2_update


def _create_subject(client: TestClient, name: str = "Answering Test") -> int:
    res = client.post("/api/subjects", json={"name": name, "color": "#3b82f6", "icon": "📘"})
    assert res.status_code == 200, res.text
    return int(res.json()["id"])


def _insert_question(
    subject_id: int,
    *,
    user_id: str = "user-0",
    session_id: int | None = None,
    correct_index: int = 0,
) -> int:
    with db_session(mode="immediate") as conn:
        cur = conn.execute(
            """
            INSERT INTO questions (
                user_id, subject_id, session_id, question, options_json,
                correct_index, explanation, flashcard_front, flashcard_back, gen_source
            )
            VALUES (?, ?, ?, 'Q?', '["A", "B"]', ?, 'Exp', 'Front', 'Back', 'offline')
            """,
            (user_id, subject_id, session_id, correct_index),
        )
        assert cur.lastrowid is not None
        return int(cur.lastrowid)


def _insert_session(
    subject_id: int,
    *,
    user_id: str = "user-0",
    day_number: int = 1,
    total_questions: int = 2,
    completed_questions: int = 0,
    correct_count: int = 0,
    status: str = "active",
) -> int:
    with db_session(mode="immediate") as conn:
        cur = conn.execute(
            """
            INSERT INTO daily_sessions (
                user_id, subject_id, day_number, session_date,
                total_questions, completed_questions, correct_count, status
            )
            VALUES (?, ?, ?, '2026-12-11', ?, ?, ?, ?)
            """,
            (user_id, subject_id, day_number, total_questions, completed_questions, correct_count, status),
        )
        assert cur.lastrowid is not None
        return int(cur.lastrowid)


def _create_other_user(user_id: str, username: str) -> dict[str, str]:
    token = generate_token()
    with db_session(mode="immediate") as conn:
        conn.execute(
            "INSERT OR IGNORE INTO users (id, username, password_hash) VALUES (?, ?, ?)",
            (user_id, username, hash_password("OtherUserPass123!")),
        )
        conn.execute(
            """
            INSERT INTO auth_tokens (id, user_id, token_hash, expires_at, revoked)
            VALUES (?, ?, ?, ?, 0)
            """,
            (str(uuid.uuid4()), user_id, hash_token(token), get_token_expiration()),
        )
    return {"Authorization": f"Bearer {token}"}


def test_resolve_activity_time_valid_pair_and_boundaries() -> None:
    tz_plus_7 = timezone(timedelta(hours=7))
    now = datetime(2026, 12, 11, 14, 30, tzinfo=tz_plus_7)

    # Valid pair used directly even if client_ts differs
    assert answering.resolve_activity_time(
        local_date="2026-12-10",
        local_hour=0,
        client_ts="2026-12-11T05:00:00Z",
        now=now,
        tz=tz_plus_7,
    ) == ("2026-12-10", 0)

    # +1 day relative to server date is allowed
    assert answering.resolve_activity_time(
        local_date="2026-12-12",
        local_hour=23,
        client_ts=None,
        now=now,
        tz=tz_plus_7,
    ) == ("2026-12-12", 23)


@pytest.mark.parametrize(
    ("bad_date", "bad_hour"),
    [
        (None, 10),
        ("2026-12-11", None),
        ("20261211", 10),
        ("2026-12-1", 10),
        ("2026-02-30", 10),
        ("2025-02-29", 10),
        ("2026-12-13", 10),  # > server_today + 1 day
        (20261211, 10),
        ("2026-12-11", True),
        ("2026-12-11", False),
        ("2026-12-11", "10"),
        ("2026-12-11", 10.5),
        ("2026-12-11", 10.0),
        ("2026-12-11", -1),
        ("2026-12-11", 24),
    ],
)
def test_resolve_activity_time_invalid_pair_drops_both_to_client_ts(
    bad_date: object,
    bad_hour: object,
) -> None:
    tz_plus_7 = timezone(timedelta(hours=7))
    now = datetime(2026, 12, 11, 14, 30, tzinfo=tz_plus_7)

    # 2026-12-10T20:15:00 naive -> UTC -> 2026-12-11 03:15+07:00
    resolved = answering.resolve_activity_time(
        local_date=bad_date,
        local_hour=bad_hour,
        client_ts="2026-12-10T20:15:00",
        now=now,
        tz=tz_plus_7,
    )
    assert resolved == ("2026-12-11", 3)


def test_resolve_activity_time_client_ts_fallback_and_server_fallback() -> None:
    tz_plus_7 = timezone(timedelta(hours=7))
    now = datetime(2026, 12, 11, 9, 45, tzinfo=tz_plus_7)

    # Offset client_ts converted to server local tz
    assert answering.resolve_activity_time(
        local_date=None,
        local_hour=None,
        client_ts="2026-12-11T16:20:00+02:00",  # 14:20 UTC -> 21:20+07:00
        now=now,
        tz=tz_plus_7,
    ) == ("2026-12-11", 21)

    # Malformed client_ts -> server time
    assert answering.resolve_activity_time(
        local_date="bad",
        local_hour=99,
        client_ts="not-an-iso-timestamp",
        now=now,
        tz=tz_plus_7,
    ) == ("2026-12-11", 9)

    # Future client_ts (> server_today + 1 day after tz conversion) -> server time
    assert answering.resolve_activity_time(
        local_date=None,
        local_hour=None,
        client_ts="2026-12-12T20:00:00Z",  # 2026-12-13 03:00+07:00
        now=now,
        tz=tz_plus_7,
    ) == ("2026-12-11", 9)


def test_sync_push_answer_records_all_tables_and_uses_resolved_local_time(client: TestClient) -> None:
    subj_id = _create_subject(client, "Giải tích")
    q_id = _insert_question(subj_id, correct_index=1)

    with db_session() as conn:
        q_before = conn.execute("SELECT * FROM questions WHERE id = ?", (q_id,)).fetchone()
    expected_sm2 = sm2_update(
        quality=4,
        repetitions=q_before["repetitions"],
        interval_days=q_before["interval_days"],
        ease_factor=q_before["ease_factor"],
    )

    ev_correct = str(uuid.uuid4())
    invalid = str(uuid.uuid4())
    ev_wrong_bad_time = str(uuid.uuid4())
    today_local = datetime.now().astimezone().date()
    past_date = (today_local - timedelta(days=3)).isoformat()

    res = client.post(
        "/api/sync/push",
        json={
            "device_id": "phone-01",
            "events": [
                {
                    "event_id": ev_correct,
                    "type": "answer",
                    "payload": {
                        "question_id": q_id,
                        "mode": "quiz",
                        "selected_index": 1,
                        "local_date": past_date,
                        "local_hour": 22,
                    },
                    "client_ts": "2026-12-11T00:00:00Z",
                },
                {
                    "event_id": invalid,
                    "type": "answer",
                    "payload": {"question_id": q_id, "mode": "flashcard", "quality": 2},
                },
                {
                    "event_id": ev_wrong_bad_time,
                    "type": "answer",
                    "payload": {
                        "question_id": q_id,
                        "mode": "flashcard",
                        "quality": 1,
                        "local_date": "9999-99-99",
                        "local_hour": True,
                    },
                    "client_ts": "bad-ts",
                },
            ],
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert ev_correct in body["accepted"]
    assert ev_wrong_bad_time in body["accepted"]
    assert body["rejected"] == [{"event_id": invalid, "code": "INVALID_PAYLOAD"}]

    with db_session() as conn:
        assert conn.execute(
            """SELECT 1 FROM activity_log WHERE event_id = ?
               UNION ALL SELECT 1 FROM review_log WHERE event_id = ?
               UNION ALL SELECT 1 FROM sync_events WHERE event_id = ?""",
            (invalid, invalid, invalid),
        ).fetchone() is None
        q_after = conn.execute("SELECT * FROM questions WHERE id = ?", (q_id,)).fetchone()
        assert q_after["wrong_count"] == 1
        assert q_after["last_result"] == "wrong"

        logs = conn.execute(
            "SELECT mode, is_correct, quality, study_date FROM study_logs WHERE question_id = ? ORDER BY id",
            (q_id,),
        ).fetchall()
        assert len(logs) == 2
        assert tuple(logs[0]) == ("quiz", 1, 4, past_date)
        assert tuple(logs[1]) == ("flashcard", 0, 1, today_local.isoformat())

        act1 = conn.execute(
            "SELECT user_id, subject_id, kind, is_correct, local_date, local_hour FROM activity_log WHERE event_id = ?",
            (ev_correct,),
        ).fetchone()
        assert tuple(act1) == ("user-0", subj_id, "answer", 1, past_date, 22)

        act2 = conn.execute(
            "SELECT user_id, subject_id, kind, is_correct, local_date, local_hour FROM activity_log WHERE event_id = ?",
            (ev_wrong_bad_time,),
        ).fetchone()
        assert act2["user_id"] == "user-0"
        assert act2["subject_id"] == subj_id
        assert act2["kind"] == "card"
        assert act2["is_correct"] == 0
        assert act2["local_date"] == today_local.isoformat()
        assert isinstance(act2["local_hour"], int) and 0 <= act2["local_hour"] <= 23

        changes = conn.execute(
            "SELECT COUNT(*) FROM change_log WHERE user_id = 'user-0' AND entity = 'question' AND entity_id = ? AND op = 'update'",
            (str(q_id),),
        ).fetchone()[0]
        assert changes == 2

    # Check SM-2 first transition matches srs.sm2_update on a fresh question
    q_sm2 = _insert_question(subj_id, correct_index=0)
    ev_sm2 = str(uuid.uuid4())
    res_sm2 = client.post(
        "/api/sync/push",
        json={
            "device_id": "phone-01",
            "events": [
                {
                    "event_id": ev_sm2,
                    "type": "answer",
                    "payload": {"question_id": q_sm2, "mode": "quiz", "selected_index": 0},
                }
            ],
        },
    )
    assert res_sm2.status_code == 200
    assert ev_sm2 in res_sm2.json()["accepted"]
    with db_session() as conn:
        q_row = conn.execute("SELECT * FROM questions WHERE id = ?", (q_sm2,)).fetchone()
        assert (q_row["repetitions"], q_row["interval_days"], q_row["ease_factor"], q_row["next_review_date"]) == expected_sm2
        assert q_row["last_result"] == "correct"


def test_duplicate_event_id_in_activity_log_changes_nothing(client: TestClient) -> None:
    subj_id = _create_subject(client, "Hóa học")
    sess_id = _insert_session(subj_id, day_number=1, total_questions=3)
    q_id = _insert_question(subj_id, session_id=sess_id, correct_index=0)

    existing_ev = str(uuid.uuid4())
    with db_session(mode="immediate") as conn:
        conn.execute(
            """
            INSERT INTO activity_log (event_id, user_id, subject_id, kind, is_correct, local_date, local_hour)
            VALUES (?, 'user-0', ?, 'answer', 1, '2026-12-01', 8)
            """,
            (existing_ev, subj_id),
        )

    # 1. Direct call changes nothing
    with db_session(mode="immediate") as conn:
        result = answering.record_answer(
            conn,
            user_id="user-0",
            question_id=q_id,
            event_id=existing_ev,
            mode="quiz",
            selected_index=1,
        )
        assert result.duplicate is True
        assert result.recorded is False

    # 2. Sync push with event_id already in activity_log (not sync_events) changes nothing
    res = client.post(
        "/api/sync/push",
        json={
            "device_id": "phone-01",
            "events": [
                {
                    "event_id": existing_ev,
                    "type": "answer",
                    "payload": {"question_id": q_id, "mode": "quiz", "selected_index": 1},
                }
            ],
        },
    )
    assert res.status_code == 200
    assert existing_ev in res.json()["duplicate"]
    assert res.json()["accepted"] == []

    with db_session() as conn:
        q = conn.execute("SELECT repetitions, wrong_count, last_result FROM questions WHERE id = ?", (q_id,)).fetchone()
        assert (q["repetitions"], q["wrong_count"], q["last_result"]) == (0, 0, None)
        assert conn.execute("SELECT COUNT(*) FROM study_logs WHERE question_id = ?", (q_id,)).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM activity_log WHERE event_id = ?", (existing_ev,)).fetchone()[0] == 1
        sess = conn.execute("SELECT completed_questions, correct_count, status FROM daily_sessions WHERE id = ?", (sess_id,)).fetchone()
        assert (sess["completed_questions"], sess["correct_count"], sess["status"]) == (0, 0, "active")
        assert conn.execute("SELECT COUNT(*) FROM change_log WHERE entity = 'question' AND entity_id = ?", (str(q_id),)).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM sync_events WHERE event_id = ?", (existing_ev,)).fetchone()[0] == 0


def test_session_update_bounds_completion_and_ownership(client: TestClient) -> None:
    subj_a = _create_subject(client, "Môn A")
    subj_b = _create_subject(client, "Môn B")

    sess_a = _insert_session(subj_a, day_number=1, total_questions=2)
    sess_b = _insert_session(subj_b, day_number=1, total_questions=2)
    q_a_with_sess = _insert_question(subj_a, session_id=sess_a, correct_index=0)
    q_a_with_sess_2 = _insert_question(subj_a, session_id=sess_a, correct_index=0)
    q_a_no_sess = _insert_question(subj_a, session_id=None, correct_index=0)

    # Other user's subject and session
    other_headers = _create_other_user("user-other-ans", "other_ans")
    res_other_subj = client.post("/api/subjects", headers=other_headers, json={"name": "Other Subj"})
    assert res_other_subj.status_code == 200
    other_subj_id = int(res_other_subj.json()["id"])
    other_sess = _insert_session(other_subj_id, user_id="user-other-ans", day_number=1, total_questions=2)

    # 1. Payload session_id from another subject -> ignored, does not update sess_b
    # 2. Payload session_id from another user -> ignored, does not update other_sess
    res_mismatch = client.post(
        "/api/sync/push",
        json={
            "device_id": "phone-01",
            "events": [
                {
                    "event_id": str(uuid.uuid4()),
                    "type": "answer",
                    "payload": {"question_id": q_a_no_sess, "mode": "quiz", "selected_index": 0, "session_id": sess_b},
                },
                {
                    "event_id": str(uuid.uuid4()),
                    "type": "answer",
                    "payload": {"question_id": q_a_no_sess, "mode": "quiz", "selected_index": 0, "session_id": other_sess},
                },
            ],
        },
    )
    assert res_mismatch.status_code == 200
    assert len(res_mismatch.json()["accepted"]) == 2

    with db_session() as conn:
        sb = conn.execute("SELECT completed_questions, correct_count, status FROM daily_sessions WHERE id = ?", (sess_b,)).fetchone()
        so = conn.execute("SELECT completed_questions, correct_count, status FROM daily_sessions WHERE id = ?", (other_sess,)).fetchone()
        assert tuple(sb) == (0, 0, "active")
        assert tuple(so) == (0, 0, "active")

    # 3. Fallback to question's session_id, reach total_questions=2, then extra answer stays capped
    res_sess = client.post(
        "/api/sync/push",
        json={
            "device_id": "phone-01",
            "events": [
                {
                    "event_id": str(uuid.uuid4()),
                    "type": "answer",
                    "payload": {"question_id": q_a_with_sess, "mode": "quiz", "selected_index": 0},
                },
                {
                    "event_id": str(uuid.uuid4()),
                    "type": "answer",
                    "payload": {"question_id": q_a_with_sess_2, "mode": "quiz", "selected_index": 0},
                },
                {
                    "event_id": str(uuid.uuid4()),
                    "type": "answer",
                    "payload": {"question_id": q_a_with_sess, "mode": "quiz", "selected_index": 0},
                },
            ],
        },
    )
    assert res_sess.status_code == 200
    assert len(res_sess.json()["accepted"]) == 3

    with db_session() as conn:
        sa = conn.execute(
            "SELECT completed_questions, correct_count, status, completed_at FROM daily_sessions WHERE id = ?",
            (sess_a,),
        ).fetchone()
        assert sa["completed_questions"] == 2
        assert sa["correct_count"] == 2
        assert sa["status"] == "completed"
        assert sa["completed_at"] is not None


def test_sync_push_answer_rejection_codes_unchanged(client: TestClient) -> None:
    other_headers = _create_other_user("user-other-q", "other_q")
    other_subj = int(client.post("/api/subjects", headers=other_headers, json={"name": "Other Q"}).json()["id"])
    other_q_id = _insert_question(other_subj, user_id="user-other-q")

    ev_missing = str(uuid.uuid4())
    ev_not_found = str(uuid.uuid4())
    ev_other_user = str(uuid.uuid4())

    res = client.post(
        "/api/sync/push",
        json={
            "device_id": "phone-01",
            "events": [
                {"event_id": ev_missing, "type": "answer", "payload": {"mode": "quiz", "selected_index": 0}},
                {"event_id": ev_not_found, "type": "answer", "payload": {"question_id": 999999, "mode": "quiz", "selected_index": 0}},
                {"event_id": ev_other_user, "type": "answer", "payload": {"question_id": other_q_id, "mode": "quiz", "selected_index": 0}},
            ],
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["accepted"] == []
    assert body["rejected"] == [
        {"event_id": ev_missing, "code": "MISSING_QUESTION_ID"},
        {"event_id": ev_not_found, "code": "QUESTION_NOT_FOUND"},
        {"event_id": ev_other_user, "code": "QUESTION_NOT_FOUND"},
    ]
    with db_session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM activity_log WHERE event_id IN (?, ?, ?)", (ev_missing, ev_not_found, ev_other_user)).fetchone()[0] == 0


def test_invalid_flashcard_quality_returns_422(client: TestClient) -> None:
    question = _insert_question(_create_subject(client))
    response = client.post(
        f"/api/questions/{question}/answer", json={"mode": "flashcard", "quality": 9}
    )
    assert response.status_code == 422
    assert response.json().get("code") == "INVALID_QUALITY"


@pytest.fixture
def parity_subject(client):
    subject = _create_subject(client)
    yield subject
    client.delete(f"/api/subjects/{subject}")


@pytest.mark.parametrize(("payload", "quality", "result"), [
    ({"selected_index": 0}, 4, "correct"),
    ({"selected_index": 1}, 1, "wrong"),
    ({"selected_index": 0, "confidence": "sure", "response_ms": 800, "quality": "ignored"}, 5, "correct"),
    ({"selected_index": 0, "confidence": "sure", "response_ms": 799}, 3, "correct"),
    ({"selected_index": 0, "response_ms": 0}, 3, "correct"),
    ({"selected_index": 1, "response_ms": 0}, 1, "wrong"),
    ({"answer_text": " a. "}, 5, "correct"),
    ({"answer_text": "a", "used_hint": True, "response_ms": 0}, 3, "correct"),
    ({"answer_text": "b"}, 1, "wrong"),
    ({"answer_text": "", "dont_know": True}, 0, "dont_know"),
    ({"selected_index": 0, "confidence": "guess", "response_ms": 3_600_000}, 3, "correct"),
    ({"selected_index": 0, "dont_know": True, "confidence": "sure"}, 0, "dont_know"),
    ({"mode": "flashcard"}, 4, "correct"),
    ({"mode": "flashcard", "quality": 5}, 5, "correct"),
])
def test_answer_parity(client, parity_subject, payload, quality, result):
    _assert_answer_parity(client, parity_subject, payload, quality, result)


def _assert_answer_parity(client, subject, payload, quality, result):
    rest_id, sync_id = _insert_question(subject), _insert_question(subject)
    rest = client.post(f"/api/questions/{rest_id}/answer", json=payload)
    assert rest.status_code == 200
    event = str(uuid.uuid4())
    response = client.post("/api/sync/push", json={"device_id": "phone", "events": [
        {"event_id": event, "type": "answer", "payload": dict(payload, question_id=sync_id)}
    ]}).json()
    assert response["accepted"] == [event]
    assert (rest.json()["quality"], rest.json()["result"]) == (quality, result)
    for key in ("quality", "result", "next_review_date", "interval_days"):
        assert response["results"][event][key] == rest.json()[key]
    with db_session() as conn:
        rows = conn.execute(
            "SELECT response_ms FROM review_log WHERE question_id IN (?, ?)", (rest_id, sync_id)
        ).fetchall()
        assert [row[0] for row in rows] == [payload.get("response_ms")] * 2


def test_ask_confidence_settings(client, parity_subject):
    headers = _create_other_user("sm2-settings", "sm2-settings")
    assert client.get("/api/bootstrap", headers=headers).json()["ask_confidence"] == 1
    with db_session() as conn:
        previous = conn.execute(
            "SELECT ask_confidence FROM user_settings WHERE user_id = ?", ("user-0",)
        ).fetchone()[0]
        conn.execute("UPDATE user_settings SET ask_confidence = 0 WHERE user_id = ?", ("user-0",))
    try:
        for path in ("/api/bootstrap", "/api/progress"):
            assert client.get(path).json()["ask_confidence"] == 0
        _assert_answer_parity(client, parity_subject, {"selected_index": 0, "confidence": "sure"}, 4, "correct")
    finally:
        with db_session() as conn:
            conn.execute("UPDATE user_settings SET ask_confidence = ? WHERE user_id = ?", (previous, "user-0"))
