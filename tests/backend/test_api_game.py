import json
import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi.testclient import TestClient

from backend.app.auth import (
    generate_token,
    get_token_expiration,
    hash_password,
    hash_token,
)
from backend.app.database import db_session, init_db
from backend.app.main import app


def _seed_subject_and_questions(user_id: str = "user-0", count: int = 3) -> tuple[int, list[int]]:
    init_db()
    with db_session() as conn:
        cur = conn.execute(
            "INSERT INTO subjects (user_id, name, icon, color) VALUES (?, ?, '📘', '#2F6B46')",
            (user_id, f"Subj-{uuid.uuid4().hex[:6]}"),
        )
        subj_id = cur.lastrowid
        q_ids = []
        for idx in range(count):
            q_cur = conn.execute(
                """
                INSERT INTO questions (
                    user_id, subject_id, question, options_json, correct_index,
                    explanation, flashcard_front, flashcard_back
                )
                VALUES (?, ?, ?, ?, 0, 'Exp', 'Front', 'Back')
                """,
                (user_id, subj_id, f"Q{idx}?", json.dumps(["A", "B", "C", "D"])),
            )
            q_ids.append(q_cur.lastrowid)
        return subj_id, q_ids


def _create_isolated_user(username: str) -> dict[str, str]:
    init_db()
    user_id = f"user-{uuid.uuid4().hex[:8]}"
    token = generate_token()
    with db_session() as conn:
        conn.execute(
            "INSERT INTO users (id, username, password_hash, created_at) VALUES (?, ?, ?, datetime('now'))",
            (user_id, username, hash_password("StrongPass1234!")),
        )
        conn.execute(
            "INSERT OR IGNORE INTO user_settings (user_id, daily_gen_limit, questions_per_session) VALUES (?, 25, 10)",
            (user_id,),
        )
        conn.execute(
            """
            INSERT INTO auth_tokens (id, user_id, token_hash, device_name, created_at, expires_at, revoked)
            VALUES (?, ?, ?, 'GameTest', datetime('now'), ?, 0)
            """,
            (str(uuid.uuid4()), user_id, hash_token(token), get_token_expiration()),
        )
    return {"Authorization": f"Bearer {token}"}


def test_game_requires_auth(unauth_client: TestClient):
    res = unauth_client.get("/api/game")
    assert res.status_code == 401


def test_game_endpoint_updates_resync_idempotent_and_survives_subject_delete():
    headers = _create_isolated_user(f"gamer_{uuid.uuid4().hex[:6]}")
    with TestClient(app, headers=headers) as c:
        initial = c.get("/api/game").json()
        assert initial["exp"] == 0
        assert initial["level"] == 1
        assert initial["exp_into_level"] == 0
        assert initial["exp_for_next"] == 100
        assert initial["streak"] == 0
        assert initial["longest_streak"] == 0
        assert initial["at_risk"] is False
        assert len(initial["days"]) == 365

        # Find created user_id via /api/bootstrap
        user_id = c.get("/api/bootstrap").json()["user_id"]
        subj_id, q_ids = _seed_subject_and_questions(user_id=user_id, count=3)

        today_str = date.today().isoformat()
        evt_correct = str(uuid.uuid4())
        evt_wrong = str(uuid.uuid4())
        now_iso = datetime.now(UTC).isoformat()

        push1 = c.post(
            "/api/sync/push",
            json={
                "device_id": "dev-1",
                "events": [
                    {
                        "event_id": evt_correct,
                        "type": "answer",
                        "payload": {
                            "question_id": q_ids[0],
                            "mode": "quiz",
                            "selected_index": 0,
                            "local_date": today_str,
                            "local_hour": 9,
                        },
                        "client_ts": now_iso,
                    },
                    {
                        "event_id": evt_wrong,
                        "type": "answer",
                        "payload": {
                            "question_id": q_ids[1],
                            "mode": "quiz",
                            "selected_index": 1,
                            "local_date": today_str,
                            "local_hour": 9,
                        },
                        "client_ts": now_iso,
                    },
                ],
            },
        )
        assert push1.status_code == 200
        assert set(push1.json()["accepted"]) == {evt_correct, evt_wrong}

        after_push = c.get("/api/game").json()
        assert after_push["exp"] == 12
        assert after_push["level"] == 1
        assert after_push["exp_into_level"] == 12
        assert after_push["exp_for_next"] == 100
        assert after_push["streak"] == 1
        assert after_push["longest_streak"] == 1
        assert after_push["at_risk"] is False
        assert after_push["days"][-1] == {"date": today_str, "count": 2}

        # Resync same event_ids -> duplicate, no double count
        push_dup = c.post(
            "/api/sync/push",
            json={
                "device_id": "dev-1",
                "events": [
                    {
                        "event_id": evt_correct,
                        "type": "answer",
                        "payload": {
                            "question_id": q_ids[0],
                            "mode": "quiz",
                            "selected_index": 0,
                            "local_date": today_str,
                            "local_hour": 9,
                        },
                        "client_ts": now_iso,
                    }
                ],
            },
        )
        assert push_dup.status_code == 200
        assert push_dup.json()["duplicate"] == [evt_correct]
        assert c.get("/api/game").json()["exp"] == 12

        # Delete subject -> EXP and streak must remain
        del_res = c.delete(f"/api/subjects/{subj_id}")
        assert del_res.status_code == 200

        after_del = c.get("/api/game").json()
        assert after_del["exp"] == 12
        assert after_del["streak"] == 1

        # /api/bootstrap and /api/progress use the same streak function
        assert c.get("/api/bootstrap").json()["streak"] == after_del["streak"]
        assert c.get("/api/progress").json()["streak"] == after_del["streak"]


def test_game_user_isolation_and_streak_consistency():
    headers_a = _create_isolated_user(f"iso_a_{uuid.uuid4().hex[:6]}")
    headers_b = _create_isolated_user(f"iso_b_{uuid.uuid4().hex[:6]}")

    with TestClient(app, headers=headers_a) as ca, TestClient(app, headers=headers_b) as cb:
        uid_a = ca.get("/api/bootstrap").json()["user_id"]
        _, q_ids_a = _seed_subject_and_questions(user_id=uid_a, count=2)

        today = date.today()
        yesterday = today - timedelta(days=1)
        ca.post(
            "/api/sync/push",
            json={
                "device_id": "dev-a",
                "events": [
                    {
                        "event_id": str(uuid.uuid4()),
                        "type": "answer",
                        "payload": {
                            "question_id": q_ids_a[0],
                            "mode": "quiz",
                            "selected_index": 0,
                            "local_date": yesterday.isoformat(),
                            "local_hour": 8,
                        },
                        "client_ts": datetime.now(UTC).isoformat(),
                    }
                ],
            },
        )

        game_a = ca.get("/api/game").json()
        game_b = cb.get("/api/game").json()

        assert game_a["exp"] == 10
        assert game_a["streak"] == 1
        assert game_a["at_risk"] is True
        assert ca.get("/api/bootstrap").json()["streak"] == 1
        assert ca.get("/api/progress").json()["streak"] == 1

        assert game_b["exp"] == 0
        assert game_b["streak"] == 0
        assert game_b["longest_streak"] == 0
        assert game_b["at_risk"] is False


def test_a_flashcard_gives_no_exp_but_counts_as_study():
    """C12: reading cards keeps the streak and the heatmap; EXP comes from quizzes, and EXP given before stays."""
    with TestClient(app, headers=_create_isolated_user(f"reader_{uuid.uuid4().hex[:6]}")) as c:
        user_id = c.get("/api/bootstrap").json()["user_id"]
        subj_id, q_ids = _seed_subject_and_questions(user_id=user_id, count=2)
        today = date.today().isoformat()
        with db_session() as conn:
            conn.execute(
                "INSERT INTO activity_log (event_id, user_id, subject_id, kind, is_correct, local_date, local_hour) "
                "VALUES (?, ?, ?, 'answer', 1, ?, 8)",
                (str(uuid.uuid4()), user_id, subj_id, today),
            )
        events = [
            {
                "event_id": str(uuid.uuid4()),
                "type": "answer",
                "payload": {"question_id": q_id, "mode": "flashcard", "quality": quality, "local_date": today, "local_hour": 9},
                "client_ts": datetime.now(UTC).isoformat(),
            }
            for q_id, quality in zip(q_ids, (5, 1), strict=True)
        ]
        pushed = c.post("/api/sync/push", json={"device_id": "dev-1", "events": events})
        assert len(pushed.json()["accepted"]) == 2
        game = c.get("/api/game").json()
        assert (game["exp"], game["streak"], game["days"][-1]["count"]) == (10, 1, 3)
        assert len(c.post("/api/sync/push", json={"device_id": "dev-1", "events": events}).json()["duplicate"]) == 2
