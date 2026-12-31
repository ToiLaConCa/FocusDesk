"""Tests for POST /api/questions/{id}/answer using answering.record_answer."""

import uuid
from datetime import datetime

from fastapi.testclient import TestClient

from backend.app.auth import (
    generate_token,
    get_token_expiration,
    hash_password,
    hash_token,
)
from backend.app.database import db_session


def _create_subject(
    client: TestClient,
    name: str,
    *,
    headers: dict[str, str] | None = None,
) -> int:
    res = client.post(
        "/api/subjects",
        headers=headers,
        json={"name": name, "color": "#3b82f6", "icon": "📘"},
    )
    assert res.status_code == 200, res.text
    return int(res.json()["id"])


def _insert_session(
    subject_id: int,
    *,
    user_id: str = "user-0",
    day_number: int = 1,
    total_questions: int = 2,
) -> int:
    with db_session(mode="immediate") as conn:
        cur = conn.execute(
            """
            INSERT INTO daily_sessions (
                user_id, subject_id, day_number, session_date,
                total_questions, completed_questions, correct_count, status
            )
            VALUES (?, ?, ?, '2026-12-11', ?, 0, 0, 'active')
            """,
            (user_id, subject_id, day_number, total_questions),
        )
        assert cur.lastrowid is not None
        return int(cur.lastrowid)


def _insert_question(
    subject_id: int,
    *,
    user_id: str = "user-0",
    session_id: int | None = None,
    correct_index: int = 1,
) -> int:
    with db_session(mode="immediate") as conn:
        cur = conn.execute(
            """
            INSERT INTO questions (
                user_id, subject_id, session_id, question, options_json,
                correct_index, explanation, flashcard_front, flashcard_back, gen_source
            )
            VALUES (?, ?, ?, 'Q?', '["A", "B", "C"]', ?, 'Exp', 'Front', 'Back', 'offline')
            """,
            (user_id, subject_id, session_id, correct_index),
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


def test_rest_and_sync_push_produce_identical_state(client: TestClient) -> None:
    subj_rest = _create_subject(client, "Parity REST")
    subj_sync = _create_subject(client, "Parity Sync")

    sess_rest = _insert_session(subj_rest, day_number=1, total_questions=1)
    sess_sync = _insert_session(subj_sync, day_number=1, total_questions=1)

    q_rest = _insert_question(subj_rest, session_id=sess_rest, correct_index=1)
    q_sync = _insert_question(subj_sync, session_id=sess_sync, correct_index=1)

    # Same sequence: wrong quiz answer, then flashcard quality=4
    res_rest_1 = client.post(
        f"/api/questions/{q_rest}/answer",
        json={"mode": "quiz", "selected_index": 0, "session_id": sess_rest},
    )
    assert res_rest_1.status_code == 200, res_rest_1.text

    res_rest_2 = client.post(
        f"/api/questions/{q_rest}/answer",
        json={"mode": "flashcard", "quality": 4, "session_id": sess_rest},
    )
    assert res_rest_2.status_code == 200, res_rest_2.text

    ev_1 = str(uuid.uuid4())
    ev_2 = str(uuid.uuid4())
    res_sync = client.post(
        "/api/sync/push",
        json={
            "device_id": "phone-parity",
            "events": [
                {
                    "event_id": ev_1,
                    "type": "answer",
                    "payload": {
                        "question_id": q_sync,
                        "mode": "quiz",
                        "selected_index": 0,
                        "session_id": sess_sync,
                    },
                },
                {
                    "event_id": ev_2,
                    "type": "answer",
                    "payload": {
                        "question_id": q_sync,
                        "mode": "flashcard",
                        "quality": 4,
                        "session_id": sess_sync,
                    },
                },
            ],
        },
    )
    assert res_sync.status_code == 200, res_sync.text
    assert res_sync.json()["accepted"] == [ev_1, ev_2]

    with db_session() as conn:
        q_row_rest = conn.execute(
            """
            SELECT repetitions, interval_days, ease_factor, next_review_date, wrong_count, last_result
            FROM questions WHERE id = ?
            """,
            (q_rest,),
        ).fetchone()
        q_row_sync = conn.execute(
            """
            SELECT repetitions, interval_days, ease_factor, next_review_date, wrong_count, last_result
            FROM questions WHERE id = ?
            """,
            (q_sync,),
        ).fetchone()
        assert tuple(q_row_rest) == tuple(q_row_sync)

        logs_rest = conn.execute(
            """
            SELECT user_id, mode, is_correct, quality, study_date
            FROM study_logs WHERE question_id = ? ORDER BY id ASC
            """,
            (q_rest,),
        ).fetchall()
        logs_sync = conn.execute(
            """
            SELECT user_id, mode, is_correct, quality, study_date
            FROM study_logs WHERE question_id = ? ORDER BY id ASC
            """,
            (q_sync,),
        ).fetchall()
        assert [tuple(r) for r in logs_rest] == [tuple(r) for r in logs_sync]

        act_rest = conn.execute(
            """
            SELECT event_id, user_id, kind, is_correct, local_date, local_hour
            FROM activity_log WHERE subject_id = ? ORDER BY rowid ASC
            """,
            (subj_rest,),
        ).fetchall()
        act_sync = conn.execute(
            """
            SELECT event_id, user_id, kind, is_correct, local_date, local_hour
            FROM activity_log WHERE subject_id = ? ORDER BY rowid ASC
            """,
            (subj_sync,),
        ).fetchall()
        assert len(act_rest) == 2
        assert len(act_sync) == 2
        assert [tuple(r)[1:] for r in act_rest] == [tuple(r)[1:] for r in act_sync]
        assert {r["event_id"] for r in act_rest}.isdisjoint({r["event_id"] for r in act_sync})

        s_rest = conn.execute(
            """
            SELECT completed_questions, correct_count, status, completed_at
            FROM daily_sessions WHERE id = ?
            """,
            (sess_rest,),
        ).fetchone()
        s_sync = conn.execute(
            """
            SELECT completed_questions, correct_count, status, completed_at
            FROM daily_sessions WHERE id = ?
            """,
            (sess_sync,),
        ).fetchone()
        assert tuple(s_rest)[:3] == tuple(s_sync)[:3] == (1, 0, "completed")
        assert s_rest["completed_at"] is not None
        assert s_sync["completed_at"] is not None


def test_rest_writes_activity_log_uuid_and_server_local_time(client: TestClient) -> None:
    subj_id = _create_subject(client, "REST Activity Log")
    q_id = _insert_question(subj_id, correct_index=2)

    before = datetime.now().astimezone()
    res = client.post(
        f"/api/questions/{q_id}/answer",
        json={"mode": "quiz", "selected_index": 2},
    )
    after = datetime.now().astimezone()
    assert res.status_code == 200, res.text

    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT event_id, user_id, subject_id, kind, is_correct, local_date, local_hour
            FROM activity_log
            WHERE user_id = 'user-0' AND subject_id = ?
            """,
            (subj_id,),
        ).fetchall()

    assert len(rows) == 1
    row = rows[0]
    parsed_uuid = uuid.UUID(row["event_id"])
    assert parsed_uuid.version == 4
    assert row["kind"] == "answer"
    assert row["is_correct"] == 1
    assert (row["local_date"], row["local_hour"]) in {
        (before.date().isoformat(), before.hour),
        (after.date().isoformat(), after.hour),
    }


def test_rest_response_keys_and_errors_with_rollback(client: TestClient) -> None:
    subj_a = _create_subject(client, "REST Errors A")
    subj_b = _create_subject(client, "REST Errors B")
    sess_b = _insert_session(subj_b, day_number=1, total_questions=3)
    q_a = _insert_question(subj_a, correct_index=1)

    other_headers = _create_other_user("user-other-rest", "other_rest")
    other_subj = _create_subject(client, "Other REST Subj", headers=other_headers)
    other_sess = _insert_session(other_subj, user_id="user-other-rest", day_number=1, total_questions=3)
    other_q = _insert_question(other_subj, user_id="user-other-rest", correct_index=0)

    # 1. Unknown question -> 404
    res_unknown = client.post(
        "/api/questions/999999/answer",
        json={"mode": "quiz", "selected_index": 0},
    )
    assert res_unknown.status_code == 404

    # 2. Other user's question -> 404
    res_other_q = client.post(
        f"/api/questions/{other_q}/answer",
        json={"mode": "quiz", "selected_index": 0},
    )
    assert res_other_q.status_code == 404

    # 3. Foreign session & other-subject session -> 404 SESSION_NOT_FOUND, nothing written
    for bad_session_id in (other_sess, sess_b):
        res_bad_sess = client.post(
            f"/api/questions/{q_a}/answer",
            json={"mode": "quiz", "selected_index": 1, "session_id": bad_session_id},
        )
        assert res_bad_sess.status_code == 404
        assert res_bad_sess.json().get("code") == "SESSION_NOT_FOUND"

    with db_session() as conn:
        q_row = conn.execute(
            "SELECT repetitions, interval_days, wrong_count, last_result FROM questions WHERE id = ?",
            (q_a,),
        ).fetchone()
        assert tuple(q_row) == (0, 0, 0, None)
        assert conn.execute("SELECT COUNT(*) FROM study_logs WHERE question_id = ?", (q_a,)).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM activity_log WHERE subject_id = ?", (subj_a,)).fetchone()[0] == 0
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM change_log WHERE entity = 'question' AND entity_id = ?",
                (str(q_a),),
            ).fetchone()[0]
            == 0
        )
        sb = conn.execute("SELECT completed_questions, correct_count FROM daily_sessions WHERE id = ?", (sess_b,)).fetchone()
        so = conn.execute("SELECT completed_questions, correct_count FROM daily_sessions WHERE id = ?", (other_sess,)).fetchone()
        assert tuple(sb) == (0, 0)
        assert tuple(so) == (0, 0)

    # 4. Valid REST answer returns exact contract keys
    res_ok = client.post(
        f"/api/questions/{q_a}/answer",
        json={"mode": "quiz", "selected_index": 1},
    )
    assert res_ok.status_code == 200, res_ok.text
    body = res_ok.json()
    assert set(body.keys()) == {
        "is_correct",
        "correct_index",
        "explanation",
        "next_review_date",
        "interval_days",
        "quality",
        "result",
        "streak",
    }
    assert body["is_correct"] is True
    assert body["correct_index"] == 1
    assert body["explanation"] == "Exp"
    assert isinstance(body["next_review_date"], str)
    assert isinstance(body["interval_days"], int)
    assert body["streak"] >= 1


def test_rest_writes_single_change_log_entry_per_answer(client: TestClient) -> None:
    subj_id = _create_subject(client, "REST Change Log")
    q_id = _insert_question(subj_id, correct_index=0)

    res1 = client.post(
        f"/api/questions/{q_id}/answer",
        json={"mode": "quiz", "selected_index": 0},
    )
    assert res1.status_code == 200, res1.text

    with db_session() as conn:
        count1 = conn.execute(
            """
            SELECT COUNT(*) FROM change_log
            WHERE user_id = 'user-0' AND entity = 'question' AND entity_id = ? AND op = 'update'
            """,
            (str(q_id),),
        ).fetchone()[0]
    assert count1 == 1

    res2 = client.post(
        f"/api/questions/{q_id}/answer",
        json={"mode": "flashcard", "quality": 3},
    )
    assert res2.status_code == 200, res2.text

    with db_session() as conn:
        count2 = conn.execute(
            """
            SELECT COUNT(*) FROM change_log
            WHERE user_id = 'user-0' AND entity = 'question' AND entity_id = ? AND op = 'update'
            """,
            (str(q_id),),
        ).fetchone()[0]
    assert count2 == 2
