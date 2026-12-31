"""Tests for practice question selection logic and GET /api/practice (P1-5)."""

import json
import uuid
from typing import Any

from fastapi.testclient import TestClient

from backend.app.auth import (
    generate_token,
    get_token_expiration,
    hash_password,
    hash_token,
)
from backend.app.database import db_session, init_db
from backend.app.logic.practice import clamp_practice_size, select_practice_questions


def _create_subject(client: TestClient, name: str, headers: dict[str, str] | None = None) -> int:
    res = client.post(
        "/api/subjects",
        headers=headers,
        json={"name": name, "icon": "📘", "color": "#2F6B46"},
    )
    assert res.status_code == 200, res.text
    return int(res.json()["id"])


def _insert_question(
    subject_id: int,
    *,
    user_id: str = "user-0",
    session_id: int | None = None,
    question_text: str = "Q?",
    correct_index: int = 0,
    wrong_count: int = 0,
    repetitions: int = 0,
    last_result: str | None = None,
    is_reported: int = 0,
    created_at: str | None = None,
) -> int:
    with db_session(mode="immediate") as conn:
        if created_at is not None:
            cur = conn.execute(
                """
                INSERT INTO questions (
                    user_id, subject_id, session_id, question, options_json,
                    correct_index, explanation, flashcard_front, flashcard_back,
                    wrong_count, repetitions, last_result, is_reported, gen_source, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, 'Exp', 'Front', 'Back', ?, ?, ?, ?, 'offline', ?)
                """,
                (
                    user_id,
                    subject_id,
                    session_id,
                    question_text,
                    json.dumps(["A", "B", "C", "D"]),
                    correct_index,
                    wrong_count,
                    repetitions,
                    last_result,
                    is_reported,
                    created_at,
                ),
            )
        else:
            cur = conn.execute(
                """
                INSERT INTO questions (
                    user_id, subject_id, session_id, question, options_json,
                    correct_index, explanation, flashcard_front, flashcard_back,
                    wrong_count, repetitions, last_result, is_reported, gen_source
                )
                VALUES (?, ?, ?, ?, ?, ?, 'Exp', 'Front', 'Back', ?, ?, ?, ?, 'offline')
                """,
                (
                    user_id,
                    subject_id,
                    session_id,
                    question_text,
                    json.dumps(["A", "B", "C", "D"]),
                    correct_index,
                    wrong_count,
                    repetitions,
                    last_result,
                    is_reported,
                ),
            )
        assert cur.lastrowid is not None
        return int(cur.lastrowid)


def _create_other_user(user_id: str, username: str) -> dict[str, str]:
    init_db()
    token = generate_token()
    with db_session(mode="immediate") as conn:
        conn.execute(
            "INSERT OR IGNORE INTO users (id, username, password_hash) VALUES (?, ?, ?)",
            (user_id, username, hash_password("OtherUserPass123!")),
        )
        conn.execute(
            "INSERT OR IGNORE INTO user_settings (user_id, daily_gen_limit, questions_per_session) VALUES (?, 25, 10)",
            (user_id,),
        )
        conn.execute(
            """
            INSERT INTO auth_tokens (id, user_id, token_hash, expires_at, revoked)
            VALUES (?, ?, ?, ?, 0)
            """,
            (str(uuid.uuid4()), user_id, hash_token(token), get_token_expiration()),
        )
    return {"Authorization": f"Bearer {token}"}


def test_select_practice_orders_wrong_first_then_oldest_and_answered_oldest() -> None:
    pool: list[dict[str, Any]] = [
        {"id": 10, "wrong_count": 0, "repetitions": 2, "last_result": "correct", "is_reported": 0, "created_at": "2026-12-03 10:00:00"},
        {"id": 11, "wrong_count": 0, "repetitions": 1, "last_result": "correct", "is_reported": 0, "created_at": "2026-12-01 10:00:00"},
        {"id": 12, "wrong_count": 2, "repetitions": 0, "last_result": "wrong", "is_reported": 0, "created_at": "2026-12-04 10:00:00"},
        {"id": 13, "wrong_count": 2, "repetitions": 0, "last_result": "wrong", "is_reported": 0, "created_at": "2026-12-02 10:00:00"},
        {"id": 14, "wrong_count": 5, "repetitions": 0, "last_result": "wrong", "is_reported": 0, "created_at": "2026-12-05 10:00:00"},
        {"id": 15, "wrong_count": 0, "repetitions": 0, "last_result": None, "is_reported": 0, "created_at": "2026-12-01 08:00:00"},
        {"id": 16, "wrong_count": 9, "repetitions": 0, "last_result": "wrong", "is_reported": 1, "created_at": "2026-12-01 07:00:00"},
        {"id": 14, "wrong_count": 5, "repetitions": 0, "last_result": "wrong", "is_reported": 0, "created_at": "2026-12-05 10:00:00"},
    ]

    selected = select_practice_questions(pool, size=10)
    assert [q["id"] for q in selected] == [14, 13, 12, 11, 10]


def test_select_practice_default_10_and_max_20() -> None:
    pool: list[dict[str, Any]] = [
        {
            "id": i,
            "wrong_count": 0,
            "repetitions": 1,
            "last_result": "correct",
            "is_reported": 0,
            "created_at": f"2026-12-01 00:{i:02d}:00",
        }
        for i in range(1, 31)
    ]

    assert clamp_practice_size(None) == 10
    assert clamp_practice_size(50) == 20
    assert clamp_practice_size(0) == 1
    assert len(select_practice_questions(pool)) == 10
    assert len(select_practice_questions(pool, size=50)) == 20
    assert [q["id"] for q in select_practice_questions(pool, size=3)] == [1, 2, 3]


def test_practice_requires_auth(unauth_client: TestClient) -> None:
    res = unauth_client.get("/api/practice")
    assert res.status_code == 401


def test_practice_endpoint_user_isolation_and_subject_filter(client: TestClient) -> None:
    subj_a = _create_subject(client, "Môn A")
    subj_b = _create_subject(client, "Môn B")

    q_a_wrong = _insert_question(subj_a, question_text="A wrong", wrong_count=3, last_result="wrong", created_at="2026-12-02 09:00:00")
    q_a_old = _insert_question(subj_a, question_text="A old", wrong_count=0, repetitions=1, last_result="correct", created_at="2026-12-01 09:00:00")
    _insert_question(subj_a, question_text="A never", wrong_count=0, repetitions=0, last_result=None, created_at="2026-12-01 08:00:00")
    _insert_question(subj_a, question_text="A reported", wrong_count=5, last_result="wrong", is_reported=1, created_at="2026-12-01 07:00:00")
    q_b_wrong = _insert_question(subj_b, question_text="B wrong", wrong_count=4, last_result="wrong", created_at="2026-12-01 10:00:00")

    other_headers = _create_other_user("user-other-prac", "other_prac")
    other_subj = _create_subject(client, "Other Subj", headers=other_headers)
    q_other = _insert_question(other_subj, user_id="user-other-prac", question_text="Other wrong", wrong_count=99, last_result="wrong")

    # Filtered by subj_a
    res_a = client.get(f"/api/practice?subject_id={subj_a}")
    assert res_a.status_code == 200, res_a.text
    body_a = res_a.json()
    assert [q["id"] for q in body_a["questions"]] == [q_a_wrong, q_a_old]
    assert body_a["total"] == 2
    assert body_a["wrong_priority_count"] == 1

    # All subjects for user-0, including empty subject_id=&size= query syntax
    res_all = client.get("/api/practice?subject_id=&size=")
    assert res_all.status_code == 200, res_all.text
    ids_all = [q["id"] for q in res_all.json()["questions"]]
    assert ids_all == [q_b_wrong, q_a_wrong, q_a_old]
    assert q_other not in ids_all

    # Cannot read other user's subject
    res_foreign = client.get(f"/api/practice?subject_id={other_subj}")
    assert res_foreign.status_code == 200
    assert res_foreign.json()["questions"] == []


def test_practice_endpoint_size_cap_and_empty_reason(client: TestClient) -> None:
    subj_empty = _create_subject(client, "Môn Rỗng")
    res_empty = client.get(f"/api/practice?subject_id={subj_empty}")
    assert res_empty.status_code == 200
    empty_data = res_empty.json()
    assert empty_data["questions"] == []
    assert empty_data["total"] == 0
    assert isinstance(empty_data["empty_reason"], str) and len(empty_data["empty_reason"]) > 10

    # Add 25 answered questions, verify default=10 and max=20
    subj_many = _create_subject(client, "Môn Nhiều Câu")
    for idx in range(25):
        _insert_question(
            subj_many,
            question_text=f"Q{idx}",
            wrong_count=1 if idx < 5 else 0,
            repetitions=0 if idx < 5 else 1,
            last_result="wrong" if idx < 5 else "correct",
            created_at=f"2026-12-01 00:{idx:02d}:00",
        )

    res_default = client.get(f"/api/practice?subject_id={subj_many}")
    assert res_default.status_code == 200
    assert len(res_default.json()["questions"]) == 10

    res_capped = client.get(f"/api/practice?subject_id={subj_many}&size=50")
    assert res_capped.status_code == 200
    assert len(res_capped.json()["questions"]) == 20


def test_practice_answer_sentinel_preserves_session_and_quota(client: TestClient) -> None:
    subj_id = _create_subject(client, "Session Quota Guard")
    with db_session(mode="immediate") as conn:
        sess_cur = conn.execute(
            """
            INSERT INTO daily_sessions (
                user_id, subject_id, day_number, session_date,
                total_questions, completed_questions, correct_count, status
            )
            VALUES ('user-0', ?, 0, '2026-12-12', 5, 1, 0, 'active')
            """,
            (subj_id,),
        )
        sess_id = int(sess_cur.lastrowid)

    q_id = _insert_question(
        subj_id,
        session_id=sess_id,
        question_text="Wrong in Day 0",
        correct_index=0,
        wrong_count=1,
        last_result="wrong",
    )

    with db_session() as conn:
        gen_before = conn.execute(
            "SELECT COALESCE(SUM(generated_count), 0) FROM generation_usage WHERE user_id = 'user-0'",
        ).fetchone()[0]
    exp_before = client.get("/api/game").json()["exp"]

    # Answer via sync/push with practice sentinel session_id=-1
    ev_id = str(uuid.uuid4())
    push_res = client.post(
        "/api/sync/push",
        json={
            "device_id": "practice-dev",
            "events": [
                {
                    "event_id": ev_id,
                    "type": "answer",
                    "payload": {
                        "question_id": q_id,
                        "mode": "quiz",
                        "selected_index": 0,
                        "session_id": -1,
                    },
                }
            ],
        },
    )
    assert push_res.status_code == 200
    assert ev_id in push_res.json()["accepted"]

    with db_session() as conn:
        sess = conn.execute(
            "SELECT completed_questions, correct_count, status FROM daily_sessions WHERE id = ?",
            (sess_id,),
        ).fetchone()
        assert tuple(sess) == (1, 0, "active")

        gen_after = conn.execute(
            "SELECT COALESCE(SUM(generated_count), 0) FROM generation_usage WHERE user_id = 'user-0'",
        ).fetchone()[0]
        assert gen_after == gen_before

        q_row = conn.execute(
            "SELECT repetitions, last_result FROM questions WHERE id = ?",
            (q_id,),
        ).fetchone()
        assert q_row["repetitions"] == 1
        assert q_row["last_result"] == "correct"

    game_res = client.get("/api/game")
    assert game_res.status_code == 200
    assert game_res.json()["exp"] == exp_before + 10
    assert game_res.json()["streak"] >= 1


def test_practice_serialization_includes_is_reported_and_created_at(client: TestClient) -> None:
    subj_id = _create_subject(client, "Cache Fields")
    q_id = _insert_question(
        subj_id,
        question_text="Q cache fields",
        wrong_count=1,
        last_result="wrong",
        created_at="2026-12-01 09:00:00",
    )

    res = client.get(f"/api/practice?subject_id={subj_id}")
    assert res.status_code == 200
    questions = res.json()["questions"]
    assert len(questions) == 1
    assert questions[0]["id"] == q_id
    assert questions[0]["is_reported"] == 0
    assert questions[0]["created_at"] == "2026-12-01 09:00:00"


def test_practice_reported_on_other_device_updates_sync_pull_and_excludes_practice(
    client: TestClient,
) -> None:
    subj_id = _create_subject(client, "Cross Device Report")
    q1 = _insert_question(
        subj_id,
        question_text="Q1 to report",
        wrong_count=2,
        last_result="wrong",
        created_at="2026-12-01 08:00:00",
    )
    q2 = _insert_question(
        subj_id,
        question_text="Q2 stays active",
        wrong_count=1,
        last_result="wrong",
        created_at="2026-12-01 09:00:00",
    )

    pull_init = client.get("/api/sync/pull?cursor=0")
    assert pull_init.status_code == 200
    cursor = pull_init.json()["cursor"]

    report_res = client.post(f"/api/questions/{q1}/report", json={"reason": "wrong"})
    assert report_res.status_code == 200

    practice_res = client.get(f"/api/practice?subject_id={subj_id}")
    assert practice_res.status_code == 200
    practice_ids = [q["id"] for q in practice_res.json()["questions"]]
    assert practice_ids == [q2]
    assert practice_res.json()["questions"][0]["is_reported"] == 0

    pull_delta = client.get(f"/api/sync/pull?cursor={cursor}")
    assert pull_delta.status_code == 200
    pulled_questions = {q["id"]: q for q in pull_delta.json()["changes"]["questions"]}
    assert q1 in pulled_questions
    assert pulled_questions[q1]["is_reported"] == 1
    assert pulled_questions[q1]["created_at"] is not None
