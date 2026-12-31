"""Tests for /api/bootstrap real planned session size fields (ui-review-progress)."""
import uuid
from datetime import date, datetime, time, timedelta

import pytest

from backend.app import config, database
from backend.app.auth import hash_password


def _create_subject(client, name: str = "Toan") -> int:
    resp = client.post(
        "/api/subjects",
        json={"name": name, "description": "desc", "icon": "📘", "color": "#2F6B46"},
    )
    assert resp.status_code == 200, resp.text
    return int(resp.json()["id"])


def _seed_chunk_and_questions(
    user_id: str,
    subject_id: int,
    *,
    num_chunks: int = 1,
    due_count: int = 0,
    wrong_count: int = 0,
    bank_new_count: int = 0,
    today_str: str | None = None,
) -> None:
    today_str = today_str or date.today().isoformat()
    with database.db_session(mode="immediate") as conn:
        doc_cur = conn.execute(
            """
            INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count)
            VALUES (?, ?, 'notes.md', '/tmp/notes.md', 'md', 1000, ?)
            """,
            (user_id, subject_id, num_chunks),
        )
        doc_id = doc_cur.lastrowid
        chunk_ids: list[int] = []
        for idx in range(num_chunks):
            c_cur = conn.execute(
                """
                INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, heading, content)
                VALUES (?, ?, ?, ?, 'Chuong 1', 'Muc 1', ?)
                """,
                (user_id, subject_id, doc_id, idx, f"Noi dung chunk {idx} ve thuat toan va cau truc du lieu."),
            )
            chunk_ids.append(int(c_cur.lastrowid))

        cid = chunk_ids[0] if chunk_ids else None

        def _insert_q(stem: str, *, next_rev: str, reps: int, wrong: int, last_res: str | None):
            conn.execute(
                """
                INSERT INTO questions (
                    user_id, subject_id, chunk_id, session_id,
                    question, options_json, correct_index, explanation,
                    flashcard_front, flashcard_back, source_excerpt,
                    repetitions, interval_days, ease_factor, next_review_date,
                    wrong_count, last_result
                ) VALUES (?, ?, ?, NULL, ?, '["A","B","C","D"]', 0, 'Giai thich', 'F', 'B', 'excerpt', ?, 1, 2.5, ?, ?, ?)
                """,
                (user_id, subject_id, cid, stem, reps, next_rev, wrong, last_res),
            )

        for i in range(due_count):
            _insert_q(
                f"Due question {subject_id}-{i}?",
                next_rev=today_str,
                reps=1,
                wrong=0,
                last_res="1",
            )
        future_rev = (date.fromisoformat(today_str) + timedelta(days=5)).isoformat()
        for i in range(wrong_count):
            _insert_q(
                f"Wrong question {subject_id}-{i}?",
                next_rev=future_rev,
                reps=1,
                wrong=2,
                last_res="0",
            )
        for i in range(bank_new_count):
            _insert_q(
                f"Bank new question {subject_id}-{i}?",
                next_rev=today_str,
                reps=0,
                wrong=0,
                last_res=None,
            )


@pytest.fixture(autouse=True)
def isolated_database(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "plans.db")


def test_bootstrap_empty_user_has_zero_plan(client):
    assert client.get("/api/bootstrap").json()["daily_plan"] == {"sessions": {}, "before": {}, "by_subject": {}}


def test_bootstrap_plan_includes_due_wrong_and_new_larger_than_mood(client):
    sid = _create_subject(client, "OS")
    _seed_chunk_and_questions("user-0", sid, due_count=8, wrong_count=2, bank_new_count=6)
    plan = client.get("/api/bootstrap").json()["daily_plan"]
    assert plan["sessions"] == {}
    assert plan["by_subject"][str(sid)] == {"tired": 8, "normal": 12, "hyped": 16}


def test_bootstrap_today_sessions_two_subjects_and_ignores_yesterday(client):
    s1 = _create_subject(client, "Mon 1")
    s2 = _create_subject(client, "Mon 2")
    _seed_chunk_and_questions("user-0", s1, due_count=10, bank_new_count=6)
    _seed_chunk_and_questions("user-0", s2, due_count=2, bank_new_count=6)
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    with database.db_session(mode="immediate") as conn:
        conn.execute(
            """
            INSERT INTO daily_sessions (user_id, subject_id, day_number, session_date,
                                        total_questions, completed_questions, status)
            VALUES ('user-0', ?, 0, ?, 9, 9, 'completed')
            """,
            (s1, yesterday),
        )

    plan = client.get("/api/bootstrap").json()["daily_plan"]
    assert plan["sessions"] == {}
    expected = {}
    for sid, total in [(s2, 12), (s1, 12)]:
        assert plan["by_subject"][str(sid)]["normal"] == total
        start = client.post(f"/api/subjects/{sid}/sessions/start", json={"mood": "normal"})
        session = start.json()["session"]
        assert session["total_questions"] == total
        expected[str(session["id"])] = total
        assert client.get("/api/bootstrap").json()["daily_plan"]["sessions"] == expected


def test_bootstrap_quota_caps_new_questions_in_plan(client):
    with database.db_session(mode="immediate") as conn:
        conn.execute("UPDATE user_settings SET daily_gen_limit = 5 WHERE user_id = 'user-0'")
        conn.execute(
            """
            INSERT INTO generation_usage (user_id, usage_date, generated_count)
            VALUES ('user-0', ?, 4)
            ON CONFLICT(user_id, usage_date) DO UPDATE SET generated_count = 4
            """,
            (date.today().isoformat(),),
        )

    s1 = _create_subject(client, "QuotaSubj")
    # 3 due + 1 bank_new, remaining daily gen quota = 1 -> planned normal = 3 + 1 + 1 = 5
    _seed_chunk_and_questions("user-0", s1, num_chunks=1, due_count=3, bank_new_count=1)

    boot = client.get("/api/bootstrap").json()
    assert boot["daily_plan"]["by_subject"][str(s1)] == {
        "tired": 5,
        "normal": 5,
        "hyped": 5,
    }

    # Questions once answered wrong fill the places that stay empty: 3 due + 1 bank_new + 1 generated + 2 of them.
    s2 = _create_subject(client, "QuotaSubj2")
    _seed_chunk_and_questions("user-0", s2, num_chunks=1, due_count=3, wrong_count=2, bank_new_count=1)
    assert client.get("/api/bootstrap").json()["daily_plan"]["by_subject"][str(s2)]["normal"] == 7
    started = client.post(f"/api/subjects/{s2}/sessions/start", json={"mood": "normal"}).json()
    assert started["session"]["total_questions"] == len(started["questions"]) == 7
    assert [q["wrong_count"] for q in started["questions"]] == [0, 0, 0, 2, 2, 0, 0]


def test_bootstrap_isolates_plans_between_users(client):
    with database.db_session(mode="immediate") as conn:
        conn.execute(
            "INSERT OR IGNORE INTO users (id, username, password_hash, created_at) VALUES ('user-1', 'user-1', ?, datetime('now'))",
            (hash_password("SuperSecret12345!"),),
        )
        conn.execute(
            "INSERT OR IGNORE INTO user_settings (user_id, daily_gen_limit, questions_per_session) VALUES ('user-1', 25, 10)"
        )
        cur = conn.execute(
            "INSERT INTO subjects (user_id, name, description, icon, color) VALUES ('user-1', 'Secret1', '', '📘', '#10B981')"
        )
        u1_subj = int(cur.lastrowid)
        conn.execute(
            """
            INSERT INTO daily_sessions (user_id, subject_id, day_number, session_date, total_questions, status)
            VALUES ('user-1', ?, 0, ?, 14, 'active')
            """,
            (u1_subj, date.today().isoformat()),
        )

    boot = client.get("/api/bootstrap").json()
    assert boot["daily_plan"]["sessions"] == {}
    assert str(u1_subj) not in boot["daily_plan"]["by_subject"]


def test_bootstrap_preview_reopens_prefetched_day_without_generation(client):
    sid = _create_subject(client, "Prefetched")
    _seed_chunk_and_questions("user-0", sid, due_count=2, bank_new_count=6)
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    with database.db_session(mode="immediate") as conn:
        session_id = conn.execute(
            """
            INSERT INTO daily_sessions (user_id, subject_id, day_number, session_date, total_questions, status)
            VALUES ('user-0', ?, 0, ?, 10, 'active')
            """,
            (sid, tomorrow),
        ).lastrowid
        conn.execute(
            "UPDATE questions SET session_id = ? WHERE subject_id = ? AND last_result IS NULL",
            (session_id, sid),
        )
        conn.execute(
            "UPDATE questions SET is_reported = 1 WHERE id = (SELECT MAX(id) FROM questions WHERE subject_id = ?)",
            (sid,),
        )
    plan = client.get("/api/bootstrap").json()["daily_plan"]
    assert plan["sessions"] == {}
    assert plan["by_subject"][str(sid)] == {"tired": 7, "normal": 7, "hyped": 7}
    start = client.post(f"/api/subjects/{sid}/sessions/start", json={"day_number": 0})
    assert start.json()["session"]["total_questions"] == 7


def test_bootstrap_preview_of_a_half_done_day_is_what_is_left(client):
    sid = _create_subject(client, "HalfDone")
    _seed_chunk_and_questions("user-0", sid, bank_new_count=6)
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    with database.db_session(mode="immediate") as conn:
        session_id = conn.execute(
            """
            INSERT INTO daily_sessions (user_id, subject_id, day_number, session_date,
                                        total_questions, completed_questions, status)
            VALUES ('user-0', ?, 0, ?, 6, 2, 'active')
            """,
            (sid, yesterday),
        ).lastrowid
        conn.execute("UPDATE questions SET session_id = ? WHERE subject_id = ?", (session_id, sid))
        conn.execute(
            """
            UPDATE questions SET last_result = 1, repetitions = 1, next_review_date = '2099-01-01'
            WHERE id IN (SELECT id FROM questions WHERE subject_id = ? ORDER BY id LIMIT 2)
            """,
            (sid,),
        )
    plan = client.get("/api/bootstrap").json()["daily_plan"]
    assert plan == {"sessions": {}, "before": {}, "by_subject": {str(sid): {"tired": 4, "normal": 4, "hyped": 4}}}
    start = client.post(f"/api/subjects/{sid}/sessions/start", json={"day_number": 0}).json()
    assert start["session"]["total_questions"] == 6
    assert len(start["questions"]) == 4


def test_bootstrap_preview_of_a_half_done_day_whose_other_questions_are_reported(client):
    """Nothing is left to ask, so opening completes the day at the questions already answered."""
    sid = _create_subject(client, "AllReported")
    _seed_chunk_and_questions("user-0", sid, bank_new_count=6)
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    with database.db_session(mode="immediate") as conn:
        session_id = conn.execute(
            """
            INSERT INTO daily_sessions (user_id, subject_id, day_number, session_date,
                                        total_questions, completed_questions, status)
            VALUES ('user-0', ?, 0, ?, 6, 2, 'active')
            """,
            (sid, yesterday),
        ).lastrowid
        conn.execute("UPDATE questions SET session_id = ?, is_reported = 1 WHERE subject_id = ?", (session_id, sid))
        conn.execute(
            """
            UPDATE questions SET is_reported = 0, last_result = 1, repetitions = 1, next_review_date = '2099-01-01'
            WHERE id IN (SELECT id FROM questions WHERE subject_id = ? ORDER BY id LIMIT 2)
            """,
            (sid,),
        )
    plan = client.get("/api/bootstrap").json()["daily_plan"]
    assert plan == {"sessions": {}, "before": {}, "by_subject": {str(sid): {"tired": 0, "normal": 0, "hyped": 0}}}
    session = client.post(f"/api/subjects/{sid}/sessions/start", json={"day_number": 0}).json()["session"]
    assert (session["total_questions"], session["completed_questions"], session["status"]) == (2, 2, "completed")


def _yesterdays_day(client, *, completed_at=None):
    """Two questions of a day dated yesterday, finished when `completed_at` is set. Returns (session id, question ids)."""
    sid = _create_subject(client, "Yesterday")
    _seed_chunk_and_questions("user-0", sid, bank_new_count=2)
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    with database.db_session(mode="immediate") as conn:
        session_id = conn.execute(
            """
            INSERT INTO daily_sessions (user_id, subject_id, day_number, session_date, total_questions,
                                        completed_questions, status, completed_at)
            VALUES ('user-0', ?, 0, ?, 2, ?, ?, ?)
            """,
            (sid, yesterday, 2 if completed_at else 0, "completed" if completed_at else "active", completed_at),
        ).lastrowid
        conn.execute("UPDATE questions SET session_id = ? WHERE subject_id = ?", (session_id, sid))
        ids = [r["id"] for r in conn.execute("SELECT id FROM questions WHERE subject_id = ? ORDER BY id", (sid,))]
    return session_id, ids


def _push_answers(client, session_id, question_ids, day):
    events = [
        {
            "event_id": str(uuid.uuid4()),
            "type": "answer",
            "client_ts": datetime.combine(day, time(12, n)).astimezone().isoformat(),
            "payload": {
                "question_id": qid, "session_id": session_id, "mode": "quiz", "selected_index": 0,
                "local_date": day.isoformat(), "local_hour": 12,
            },
        }
        for n, qid in enumerate(question_ids)
    ]
    body = client.post("/api/sync/push", json={"device_id": "phone", "events": events}).json()
    assert len(body["accepted"]) == len(events), body


def _today_sessions(client):
    return client.get("/api/bootstrap").json()["daily_plan"]["sessions"]


@pytest.mark.parametrize("via", ["completed_at", "late sync"])
def test_reviewing_a_day_finished_yesterday_does_not_join_today(client, via):
    yesterday = date.today() - timedelta(days=1)
    if via == "completed_at":
        session_id, ids = _yesterdays_day(client, completed_at=f"{yesterday}T12:00:00")
    else:  # Finished offline yesterday, uploaded today.
        session_id, ids = _yesterdays_day(client)
        _push_answers(client, session_id, ids, yesterday)
        with database.db_session() as conn:
            row = conn.execute("SELECT status, completed_at FROM daily_sessions WHERE id = ?", (session_id,)).fetchone()
        assert (row["status"], row["completed_at"][:10]) == ("completed", yesterday.isoformat())
    assert _today_sessions(client) == {}
    _push_answers(client, session_id, ids[:1], date.today())
    assert _today_sessions(client) == {}


def test_an_old_day_finished_today_still_counts_today(client):
    session_id, ids = _yesterdays_day(client)
    _push_answers(client, session_id, ids[:1], date.today() - timedelta(days=1))
    _push_answers(client, session_id, ids[1:], date.today())
    assert _today_sessions(client) == {str(session_id): 2}


def test_an_old_day_completed_by_opening_it_today_counts_once_reviewed(client):
    session_id, ids = _yesterdays_day(client)
    _push_answers(client, session_id, ids[:1], date.today() - timedelta(days=1))
    with database.db_session(mode="immediate") as conn:
        conn.execute("UPDATE questions SET is_reported = 1 WHERE id = ?", (ids[1],))
        conn.execute("UPDATE questions SET next_review_date = '2099-01-01' WHERE id = ?", (ids[0],))
        sid = conn.execute("SELECT subject_id FROM daily_sessions WHERE id = ?", (session_id,)).fetchone()[0]
    started = client.post(f"/api/subjects/{sid}/sessions/start", json={"day_number": 0}).json()["session"]
    assert (started["status"], started["total_questions"]) == ("completed", 1)
    _push_answers(client, session_id, ids[:1], date.today())
    assert _today_sessions(client) == {str(session_id): 1}


def test_the_plan_counts_two_questions_from_one_sentence_once(client, monkeypatch):
    monkeypatch.setattr(config, "AI_ENABLED", False)  # with AI the older generator fills the lesson up
    sid = _create_subject(client, "Mạng")
    _seed_chunk_and_questions("user-0", sid, bank_new_count=6)
    with database.db_session(mode="immediate") as conn:
        conn.execute("UPDATE questions SET origin = 'luat', source_excerpt = 'Câu gốc ' || (id / 2) WHERE subject_id = ?", (sid,))
        ideas = conn.execute("SELECT COUNT(DISTINCT source_excerpt) FROM questions WHERE subject_id = ?", (sid,)).fetchone()[0]
    assert ideas < 6
    assert client.get("/api/bootstrap").json()["daily_plan"]["by_subject"][str(sid)]["normal"] == ideas
    session = client.post(f"/api/subjects/{sid}/sessions/start", json={"mood": "normal"}).json()["session"]
    assert session["total_questions"] == ideas


def test_answers_of_an_earlier_day_are_named_apart(client):
    """CONTRACT C34: one of two questions answered yesterday, the other today, then the first one again."""
    session_id, ids = _yesterdays_day(client)
    _push_answers(client, session_id, ids[:1], date.today() - timedelta(days=1))
    assert _today_sessions(client) == {}
    _push_answers(client, session_id, ids[1:], date.today())
    _push_answers(client, session_id, ids[:1], date.today())
    plan = client.get("/api/bootstrap").json()["daily_plan"]
    assert (plan["sessions"], plan["before"]) == ({str(session_id): 2}, {str(session_id): 1})
