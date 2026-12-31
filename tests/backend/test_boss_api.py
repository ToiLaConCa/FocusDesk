"""Integration tests for Boss API, migration v13, sync/push battle handling, and /api/game (C22)."""

from __future__ import annotations

import json
import random
import sqlite3
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app import config, database
from backend.app.auth import (
    generate_token,
    get_token_expiration,
    hash_password,
    hash_token,
)
from backend.app.main import app


def _create_isolated_user(username: str) -> tuple[str, dict[str, str]]:
    database.init_db()
    user_id = f"user-{uuid.uuid4().hex[:8]}"
    token = generate_token()
    with database.db_session() as conn:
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
            VALUES (?, ?, ?, 'BossTest', datetime('now'), ?, 0)
            """,
            (str(uuid.uuid4()), user_id, hash_token(token), get_token_expiration()),
        )
    return user_id, {"Authorization": f"Bearer {token}"}


def _seed_subject_and_questions(
    user_id: str,
    count: int = 15,
    *,
    answered: bool = True,
    wrong_count: int = 0,
    reps: int = 1,
) -> tuple[int, list[int]]:
    with database.db_session() as conn:
        subj_id = conn.execute(
            "INSERT INTO subjects (user_id, name, icon, color) VALUES (?, ?, '📘', '#2F6B46')",
            (user_id, f"BossSubj-{uuid.uuid4().hex[:6]}"),
        ).lastrowid
        q_ids: list[int] = []
        for idx in range(count):
            last_res = ("wrong" if wrong_count > 0 and idx % 2 == 0 else "correct") if answered else None
            q_id = conn.execute(
                """
                INSERT INTO questions (
                    user_id, subject_id, question, options_json, correct_index,
                    explanation, flashcard_front, flashcard_back,
                    repetitions, interval_days, ease_factor, next_review_date,
                    wrong_count, last_result, bloom
                )
                VALUES (?, ?, ?, ?, 0, 'Exp', 'Front', 'Back', ?, 1, 2.5, '2026-01-02', ?, ?, ?)
                """,
                (
                    user_id,
                    subj_id,
                    f"Question {idx}?",
                    json.dumps(["A", "B", "C", "D"]),
                    reps if answered else 0,
                    wrong_count if (answered and last_res == "wrong") else 0,
                    last_res,
                    ((idx % 4) + 1),
                ),
            ).lastrowid
            q_ids.append(q_id)
        return int(subj_id), q_ids


def _seed_study_days(user_id: str, subject_id: int, num_days: int, *, start: str = "2026-01-01", answers_per_day: int = 5) -> list[str]:
    base = date.fromisoformat(start)
    days: list[str] = []
    with database.db_session() as conn:
        for d_idx in range(num_days):
            d_str = (base + timedelta(days=d_idx)).isoformat()
            days.append(d_str)
            for a_idx in range(answers_per_day):
                conn.execute(
                    """
                    INSERT INTO activity_log (event_id, user_id, subject_id, kind, is_correct, local_date, local_hour)
                    VALUES (?, ?, ?, 'answer', 1, ?, ?)
                    """,
                    (f"seed-{subject_id}-{d_str}-{a_idx}-{uuid.uuid4().hex[:6]}", user_id, subject_id, d_str, 10),
                )
    return days


def _push_answers(client: TestClient, events: list[dict]) -> dict:
    res = client.post("/api/sync/push", json={"device_id": "boss-dev", "events": events})
    assert res.status_code == 200
    return res.json()


def _answer_event(
    q_id: int,
    *,
    correct: bool,
    local_date: str,
    battle: dict | None = None,
    hour: int = 10,
    minute: int = 0,
    event_id: str | None = None,
) -> dict:
    payload: dict = {
        "question_id": q_id,
        "mode": "quiz",
        "session_id": -1,
        "selected_index": 0 if correct else 1,
        "local_date": local_date,
        "local_hour": hour,
    }
    if battle is not None:
        payload["battle"] = battle
    return {
        "event_id": event_id or str(uuid.uuid4()),
        "type": "answer",
        "payload": payload,
        "client_ts": f"{local_date}T{hour:02d}:{minute:02d}:00Z",
    }


def test_migration_v13_fresh_existing_and_idempotent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_path = tmp_path / "boss_mig.db"
    backup_dir = tmp_path / "backups"
    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setattr(config, "BACKUP_DIR", backup_dir)
    monkeypatch.setattr(database, "DB_PATH", db_path)
    monkeypatch.setattr(database, "BACKUP_DIR", backup_dir)

    # Build a v12 database first
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        conn.execute(
            "CREATE TABLE schema_version (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT (datetime('now')))"
        )
        for ver, _desc, fn in database.MIGRATIONS:
            if ver <= 12:
                fn(conn)
                conn.execute("INSERT INTO schema_version (version) VALUES (?)", (ver,))
        conn.execute("INSERT INTO users (id, username, password_hash) VALUES ('user-0', 'u0', 'h')")
        conn.commit()
    finally:
        conn.close()

    database.init_db()
    database.init_db()  # idempotent
    migrate_v13 = next(fn for ver, _, fn in database.MIGRATIONS if ver == 13)
    with database.db_session() as conn:
        migrate_v13(conn)
        versions = {r["version"] for r in conn.execute("SELECT version FROM schema_version").fetchall()}
        assert 13 in versions
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        assert {"boss_battles", "boss_answers"} <= tables
        act_cols = {r["name"]: r for r in conn.execute("PRAGMA table_info(activity_log)").fetchall()}
        assert "amount" in act_cols and act_cols["amount"]["notnull"] == 0
        # boss_answers has no FK to questions
        fks = conn.execute("PRAGMA foreign_key_list(boss_answers)").fetchall()
        assert all(fk["table"] != "questions" for fk in fks)


def test_boss_permissions_errors_and_concurrent_post() -> None:
    uid_a, headers_a = _create_isolated_user(f"b_a_{uuid.uuid4().hex[:6]}")
    _uid_b, headers_b = _create_isolated_user(f"b_b_{uuid.uuid4().hex[:6]}")
    subj_a, _ = _seed_subject_and_questions(uid_a, count=15)
    _seed_study_days(uid_a, subj_a, 15)

    with TestClient(app, headers=headers_a) as ca, TestClient(app, headers=headers_b) as cb:
        # Unknown and another user's subject -> 404 {"detail", "code"}
        for resp in (
            cb.get(f"/api/boss?subject_id={subj_a}"),
            cb.post("/api/boss/battles", json={"subject_id": subj_a, "cards": []}),
            ca.get("/api/boss?subject_id=999999"),
        ):
            assert resp.status_code == 404
            body = resp.json()
            assert "detail" in body and "code" in body

        # Invalid cards -> 422 INVALID_CARDS
        bad_cards = ca.post("/api/boss/battles", json={"subject_id": subj_a, "cards": ["shield"]})
        assert bad_cards.status_code == 422
        assert bad_cards.json()["code"] == "INVALID_CARDS"

        bad_unknown_card = ca.post("/api/boss/battles", json={"subject_id": subj_a, "cards": ["bogus"]})
        assert bad_unknown_card.status_code == 422
        assert bad_unknown_card.json()["code"] == "INVALID_CARDS"

        # Two concurrent POSTs create exactly one battle
        def do_post():
            with TestClient(app, headers=headers_a) as client_local:
                return client_local.post("/api/boss/battles", json={"subject_id": subj_a, "cards": []})

        with ThreadPoolExecutor(max_workers=2) as pool:
            r1, r2 = [f.result() for f in (pool.submit(do_post), pool.submit(do_post))]

        assert r1.status_code == 200 and r2.status_code == 200
        assert r1.json()["id"] == r2.json()["id"]
        with database.db_session() as conn:
            cnt = conn.execute(
                "SELECT COUNT(*) FROM boss_battles WHERE user_id = ? AND subject_id = ?",
                (uid_a, subj_a),
            ).fetchone()[0]
            assert cnt == 1


def test_boss_too_few_questions_and_scaled_battle() -> None:
    uid, headers = _create_isolated_user(f"b_scale_{uuid.uuid4().hex[:6]}")
    subj_few, _ = _seed_subject_and_questions(uid, count=7, answered=True)
    _seed_study_days(uid, subj_few, 15)

    subj_eight, _q_eight = _seed_subject_and_questions(uid, count=8, answered=True)
    _seed_study_days(uid, subj_eight, 15)

    with TestClient(app, headers=headers) as c:
        st_few = c.get(f"/api/boss?subject_id={subj_few}").json()
        assert st_few["available"] is False
        assert st_few["reason"] == "NOT_ENOUGH_QUESTIONS"

        create_few = c.post("/api/boss/battles", json={"subject_id": subj_few, "cards": []})
        assert create_few.status_code == 409
        assert create_few.json()["code"] == "NOT_ENOUGH_QUESTIONS"

        battle = c.post("/api/boss/battles", json={"subject_id": subj_eight, "cards": []}).json()
        assert len(battle["questions"]) == 8
        assert (battle["hp"], battle["hearts"]) == (53, 5)
        assert all(1 <= q["bloom_level"] <= 4 for q in battle["questions"])

        events = [
            _answer_event(q["id"], correct=True, local_date="2026-01-16", battle={"id": battle["id"], "turn": i + 1, "cards": []})
            for i, q in enumerate(battle["questions"])
        ]
        res = _push_answers(c, events)
        assert len(res["accepted"]) == 8

        after = c.get(f"/api/boss?subject_id={subj_eight}").json()
        assert after["battle"] is None
        assert after["passed"] == [{"number": 1, "kind": "minor", "stars": 4, "result": "won"}]


def test_minor_battle_won_exp_and_subject_delete_preserves_exp() -> None:
    uid, headers = _create_isolated_user(f"b_win_{uuid.uuid4().hex[:6]}")
    subj, _ = _seed_subject_and_questions(uid, count=14)
    days = _seed_study_days(uid, subj, 15, start="2026-01-01")
    today_str = date.today().isoformat()

    with TestClient(app, headers=headers) as c:
        not_yet_subj, _ = _seed_subject_and_questions(uid, count=14)
        _seed_study_days(uid, not_yet_subj, 13)
        st_ny = c.get(f"/api/boss?subject_id={not_yet_subj}").json()
        assert (st_ny["available"], st_ny["reason"], st_ny["days_left"]) == (False, "NOT_YET", 1)
        assert c.post("/api/boss/battles", json={"subject_id": not_yet_subj, "cards": []}).status_code == 409

        battle = c.post("/api/boss/battles", json={"subject_id": subj, "cards": []}).json()
        assert len(battle["questions"]) == 12

        events = [
            _answer_event(
                q["id"],
                correct=True,
                local_date=today_str,
                minute=i,
                battle={"id": battle["id"], "turn": i + 1, "cards": []},
            )
            for i, q in enumerate(battle["questions"])
        ]
        push = _push_answers(c, events)
        assert len(push["accepted"]) == 12

        # Replay same events -> duplicate, no double EXP
        dup = _push_answers(c, events)
        assert set(dup["duplicate"]) == {ev["event_id"] for ev in events}

        with database.db_session() as conn:
            modes = {
                r["mode"]
                for r in conn.execute(
                    "SELECT mode FROM review_log WHERE user_id = ? AND event_id IN ({})".format(
                        ",".join("?" for _ in events)
                    ),
                    [uid, *[e["event_id"] for e in events]],
                ).fetchall()
            }
            assert modes == {"boss"}
            b_row = conn.execute("SELECT * FROM boss_battles WHERE id = ?", (battle["id"],)).fetchone()
            assert (b_row["finished_on"], b_row["result"], b_row["stars"], b_row["score"], b_row["bonus_exp"]) == (
                today_str,
                "won",
                4,
                4000,
                100,
            )

        game_before = c.get("/api/game").json()
        # subj (15*5*10=750) + not_yet_subj (13*5*10=650) + 12 battle answers (120) + 100 boss bonus = 1620
        assert game_before["exp"] == 1620
        expected_level = game_before["level"]

        # Delete subject -> battles gone, EXP and level preserved via activity_log boss_bonus
        assert c.delete(f"/api/subjects/{subj}").status_code == 200
        game_after = c.get("/api/game").json()
        assert game_after["exp"] == 1620
        assert game_after["level"] == expected_level
        assert game_after["days"] == game_before["days"]  # the kept bonus is not an answer
        with database.db_session() as conn:
            assert conn.execute("SELECT COUNT(*) FROM boss_battles WHERE subject_id = ?", (subj,)).fetchone()[0] == 0
            bonus_rows = conn.execute(
                "SELECT kind, amount FROM activity_log WHERE user_id = ? AND kind = 'boss_bonus'",
                (uid,),
            ).fetchall()
            assert [(r["kind"], r["amount"]) for r in bonus_rows] == [("boss_bonus", 100)]
    assert len(days) == 15


def test_loss_rematch_half_exp_and_study_days() -> None:
    uid, headers = _create_isolated_user(f"b_rematch_{uuid.uuid4().hex[:6]}")
    subj, _ = _seed_subject_and_questions(uid, count=14)
    _seed_study_days(uid, subj, 15, start="2026-01-01")  # ends 2026-01-15

    with TestClient(app, headers=headers) as c:
        b1 = c.post("/api/boss/battles", json={"subject_id": subj, "cards": []}).json()
        q1_ids = [q["id"] for q in b1["questions"]]

        # Lose in 5 wrong answers on 2026-01-16
        loss_events = [
            _answer_event(
                q1_ids[i],
                correct=False,
                local_date="2026-01-16",
                minute=i,
                battle={"id": b1["id"], "turn": i + 1, "cards": []},
            )
            for i in range(5)
        ]
        # Extra 6th answer after loss -> battle is already lost, recorded as practice
        extra_event = _answer_event(
            q1_ids[5],
            correct=True,
            local_date="2026-01-16",
            minute=6,
            battle={"id": b1["id"], "turn": 6, "cards": []},
        )
        _push_answers(c, [*loss_events, extra_event])

        st = c.get(f"/api/boss?subject_id={subj}").json()
        assert (st["available"], st["reason"]) == (False, "REMATCH_LATER")
        assert c.post("/api/boss/battles", json={"subject_id": subj, "cards": []}).status_code == 409

        # Add one more study day (4 more answers on 2026-01-17 + 1 extra -> 5 answers on 2026-01-17)
        _seed_study_days(uid, subj, 1, start="2026-01-17", answers_per_day=5)
        st2 = c.get(f"/api/boss?subject_id={subj}").json()
        assert (st2["available"], st2["reason"], st2["number"]) == (True, None, 1)

        b2 = c.post("/api/boss/battles", json={"subject_id": subj, "cards": []}).json()
        assert b2["attempt"] == 2
        # Rematch starts with wrong questions from attempt 1
        assert [q["id"] for q in b2["questions"][:5]] == q1_ids[:5]

        # Win rematch on 2026-01-18 with 12/12 right -> max 3 stars, half bonus (40), answer_half EXP (5 each)
        # Note: 5 answers in rematch also form a study day!
        win_events = [
            _answer_event(
                q["id"],
                correct=True,
                local_date="2026-01-18",
                minute=i,
                battle={"id": b2["id"], "turn": i + 1, "cards": []},
            )
            for i, q in enumerate(b2["questions"])
        ]
        _push_answers(c, win_events)

        st3 = c.get(f"/api/boss?subject_id={subj}").json()
        assert st3["passed"] == [{"number": 1, "kind": "minor", "stars": 3, "result": "won"}]
        assert "2026-01-18" in st3["study_days"]
        assert st3["number"] == 2
        assert st3["kind"] == "main"

        with database.db_session() as conn:
            kinds = {
                r["kind"]
                for r in conn.execute(
                    "SELECT kind FROM activity_log WHERE user_id = ? AND local_date = '2026-01-18'",
                    (uid,),
                ).fetchall()
            }
            assert kinds == {"answer_half"}

        game = c.get("/api/game").json()
        # 15*5*10 (750) + 5*2 (10) + 1*10 (10) + 5*10 (50) + 12*5 (60 answer_half) + 40 (half bonus) = 920
        assert game["exp"] == 920


def test_cards_earned_from_due_reviews_hint_swap_and_bad_battle_ignored() -> None:
    uid, headers = _create_isolated_user(f"b_cards_{uuid.uuid4().hex[:6]}")
    other_uid, _ = _create_isolated_user(f"b_other_{uuid.uuid4().hex[:6]}")
    subj, q_ids = _seed_subject_and_questions(uid, count=26, answered=False)
    other_subj, _ = _seed_subject_and_questions(other_uid, count=12, answered=True)
    _seed_study_days(other_uid, other_subj, 15, start="2026-01-01")
    with database.db_session() as conn:
        other_bid = conn.execute(
            """
            INSERT INTO boss_battles (user_id, subject_id, number, attempt, kind, questions, spares, hp, hearts, cards, started_on)
            VALUES (?, ?, 1, 1, 'minor', '[1]', '[]', 80, 5, '[]', '2026-01-16')
            """,
            (other_uid, other_subj),
        ).lastrowid

    with TestClient(app, headers=headers) as c:
        # Day 1 (2026-01-01): first time answering all 26 questions -> not due reviews yet -> 0 cards
        day1 = [_answer_event(qid, correct=True, local_date="2026-01-01", minute=i) for i, qid in enumerate(q_ids)]
        _push_answers(c, day1)
        # Same day again: NOT due -> still 0 cards
        day1_again = [_answer_event(qid, correct=True, local_date="2026-01-01", hour=14, minute=i) for i, qid in enumerate(q_ids)]
        _push_answers(c, day1_again)
        # Note: day1 had 26 answers, so 2026-01-01 is 1 study day. Check cards = 0.
        st0 = c.get(f"/api/boss?subject_id={subj}").json()
        assert st0["cards"]["stock"] == 0

        # Day 2 (2026-01-02): interval=1 from first answer? Wait: day1_again pushed interval to 6!
        # Let's check Day 7 (2026-01-07): 2026-01-01 + 6 = 2026-01-07 -> DUE!
        day7 = [_answer_event(qid, correct=True, local_date="2026-01-07", minute=i) for i, qid in enumerate(q_ids[:25])]
        _push_answers(c, day7)

        _seed_study_days(uid, subj, 13, start="2026-01-08")  # total 15 study days (Jan 1, Jan 7, Jan 8..20)
        st1 = c.get(f"/api/boss?subject_id={subj}").json()
        assert st1["cards"]["stock"] == 1
        assert st1["cards"]["due_right"] == 25
        assert st1["cards"]["next_in"] == 25
        assert st1["available"] is True

        # Cannot bring 2 cards into minor boss (max 1)
        assert c.post("/api/boss/battles", json={"subject_id": subj, "cards": ["hint", "swap"]}).status_code == 422

        # Start with hint card
        battle = c.post("/api/boss/battles", json={"subject_id": subj, "cards": ["hint"]}).json()
        assert battle["cards"] == ["hint"]
        assert c.get(f"/api/boss?subject_id={subj}").json()["cards"]["stock"] == 0

        hint_qid = battle["questions"][0]["id"]
        with database.db_session() as conn:
            q_before = dict(conn.execute("SELECT * FROM questions WHERE id = ?", (hint_qid,)).fetchone())

        # Turn 1: answer right with hint -> schedule unchanged, still in review_log & activity_log
        push_hint = _push_answers(
            c,
            [
                _answer_event(
                    hint_qid,
                    correct=True,
                    local_date="2026-01-21",
                    battle={"id": battle["id"], "turn": 1, "cards": ["hint"]},
                )
            ],
        )
        assert len(push_hint["accepted"]) == 1
        with database.db_session() as conn:
            q_after = dict(conn.execute("SELECT * FROM questions WHERE id = ?", (hint_qid,)).fetchone())
            assert (
                q_after["repetitions"],
                q_after["interval_days"],
                q_after["ease_factor"],
                q_after["next_review_date"],
            ) == (
                q_before["repetitions"],
                q_before["interval_days"],
                q_before["ease_factor"],
                q_before["next_review_date"],
            )
            rl = conn.execute(
                "SELECT mode FROM review_log WHERE user_id = ? AND question_id = ? ORDER BY rowid DESC LIMIT 1",
                (uid, hint_qid),
            ).fetchone()
            assert rl["mode"] == "boss"

        # Wrong battle payloads: other user's battle, duplicate turn, unowned card -> answer still recorded as practice!
        outside_qid = next(qid for qid in q_ids if qid not in {q["id"] for q in battle["questions"]})
        bad_events = [
            _answer_event(hint_qid, correct=True, local_date="2026-01-21", hour=12, battle={"id": other_bid, "turn": 1, "cards": []}),
            _answer_event(battle["questions"][1]["id"], correct=True, local_date="2026-01-21", hour=13, battle={"id": battle["id"], "turn": 1, "cards": []}),
            _answer_event(battle["questions"][2]["id"], correct=True, local_date="2026-01-21", hour=14, battle={"id": battle["id"], "turn": 2, "cards": ["double"]}),
            _answer_event(outside_qid, correct=True, local_date="2026-01-21", hour=15, battle={"id": battle["id"], "turn": 3, "cards": []}),
        ]
        bad_res = _push_answers(c, bad_events)
        assert len(bad_res["accepted"]) == 4
        with database.db_session() as conn:
            assert conn.execute("SELECT COUNT(*) FROM boss_answers WHERE battle_id = ?", (battle["id"],)).fetchone()[0] == 1
            for ev in bad_events:
                m = conn.execute("SELECT mode FROM review_log WHERE event_id = ?", (ev["event_id"],)).fetchone()["mode"]
                assert m == "practice"


def test_shuffled_events_midnight_and_missing_questions() -> None:
    uid, headers = _create_isolated_user(f"b_shuf_{uuid.uuid4().hex[:6]}")
    subj_s, qs = _seed_subject_and_questions(uid, count=30, answered=False)
    _seed_study_days(uid, subj_s, 15, start="2026-01-01")

    with TestClient(app, headers=headers) as c:
        # Earn a shield card and a swap card via 50 due reviews (25 on Jan 2, 25 on Jan 9)
        _push_answers(c, [_answer_event(qid, correct=True, local_date="2026-01-01", minute=i) for i, qid in enumerate(qs[:25])])
        _push_answers(c, [_answer_event(qid, correct=True, local_date="2026-01-02", minute=i) for i, qid in enumerate(qs[:25])])

        battle = c.post("/api/boss/battles", json={"subject_id": subj_s, "cards": ["shield"]}).json()
        assert len(battle["questions"]) == 12

        # Midnight between answers: turns 1..6 on 2026-01-16, turns 7..12 on 2026-01-17
        # Turn 1 uses shield, turn 2 wrong (saved by shield), turns 3..12 right
        ordered_events = []
        for i, q in enumerate(battle["questions"]):
            turn = i + 1
            d_str = "2026-01-16" if turn <= 6 else "2026-01-17"
            cards = ["shield"] if turn == 1 else []
            correct = turn != 2
            ordered_events.append(
                _answer_event(
                    q["id"],
                    correct=correct,
                    local_date=d_str,
                    hour=23 if turn <= 6 else 0,
                    minute=turn,
                    battle={"id": battle["id"], "turn": turn, "cards": cards},
                )
            )

        shuffled = list(ordered_events)
        random.Random(42).shuffle(shuffled)
        res = _push_answers(c, shuffled)
        assert len(res["accepted"]) == 12

        with database.db_session() as conn:
            b_row = conn.execute("SELECT * FROM boss_battles WHERE id = ?", (battle["id"],)).fetchone()
            assert b_row["finished_on"] == "2026-01-17"
            assert b_row["result"] == "won"
            assert b_row["stars"] == 3  # 11/12 = 3666 -> 3 stars
            assert b_row["bonus_exp"] == 80

    # Test reported/deleted questions after battle creation
    uid2, headers2 = _create_isolated_user(f"b_miss_{uuid.uuid4().hex[:6]}")
    subj_m, _ = _seed_subject_and_questions(uid2, count=14)
    _seed_study_days(uid2, subj_m, 15, start="2026-01-01")
    with TestClient(app, headers=headers2) as c2:
        b_m = c2.post("/api/boss/battles", json={"subject_id": subj_m, "cards": []}).json()
        reported_qid = b_m["questions"][10]["id"]
        deleted_qid = b_m["questions"][11]["id"]

        assert c2.post(f"/api/questions/{reported_qid}/report", json={"reason": "wrong"}).status_code == 200
        with database.db_session() as conn:
            conn.execute("DELETE FROM questions WHERE id = ?", (deleted_qid,))

        refetched = c2.get(f"/api/boss?subject_id={subj_m}").json()
        returned_ids = [q["id"] for q in refetched["battle"]["questions"]]
        assert reported_qid not in returned_ids
        assert deleted_qid not in returned_ids
        assert len(returned_ids) == 10

        # Answering the 10 remaining questions finishes the battle cleanly
        finish_events = [
            _answer_event(
                qid,
                correct=True,
                local_date="2026-01-16",
                minute=i,
                battle={"id": b_m["id"], "turn": i + 1, "cards": []},
            )
            for i, qid in enumerate(returned_ids)
        ]
        _push_answers(c2, finish_events)
        done = c2.get(f"/api/boss?subject_id={subj_m}").json()
        assert done["battle"] is None
        assert done["passed"] == [{"number": 1, "kind": "minor", "stars": 4, "result": "won"}]


def test_swap_double_late_hint_and_reported_question_player_answer() -> None:
    uid, headers = _create_isolated_user(f"b_edge_{uuid.uuid4().hex[:6]}")
    subj, qs = _seed_subject_and_questions(uid, count=30, answered=False)

    with TestClient(app, headers=headers) as c:
        # Day 1 + Day 2 (25 due reviews) -> 1 card; Day 9 (25 more due reviews) -> 2 cards
        _push_answers(c, [_answer_event(qid, correct=True, local_date="2026-01-01", minute=i) for i, qid in enumerate(qs[:25])])
        _push_answers(c, [_answer_event(qid, correct=True, local_date="2026-01-02", minute=i) for i, qid in enumerate(qs[:25])])
        _push_answers(c, [_answer_event(qid, correct=True, local_date="2026-01-09", minute=i) for i, qid in enumerate(qs[:25])])
        _seed_study_days(uid, subj, 12, start="2026-01-10")  # total 15 study days

        # Win minor boss 1 first with swap card
        b1 = c.post("/api/boss/battles", json={"subject_id": subj, "cards": ["swap"]}).json()
        assert len(b1["spares"]) == 1
        spare_id = b1["spares"][0]["id"]

        b1_events = []
        for i, q in enumerate(b1["questions"]):
            turn = i + 1
            if turn == 1:
                b1_events.append(
                    _answer_event(spare_id, correct=True, local_date="2026-01-22", minute=turn, battle={"id": b1["id"], "turn": turn, "cards": ["swap"], "swapped": q["id"]})
                )
            else:
                b1_events.append(
                    _answer_event(q["id"], correct=True, local_date="2026-01-22", minute=turn, battle={"id": b1["id"], "turn": turn, "cards": []})
                )
        _push_answers(c, b1_events)
        st_after_minor = c.get(f"/api/boss?subject_id={subj}").json()
        assert st_after_minor["passed"][0]["result"] == "won"
        assert st_after_minor["number"] == 2
        assert st_after_minor["kind"] == "main"

        # Add 15 more study days (after 38d interval) to open main boss 2 and earn 1 more card in chapter 2 -> stock = 2
        _push_answers(c, [_answer_event(qid, correct=True, local_date="2026-03-05", minute=i) for i, qid in enumerate(qs[:25])])
        _seed_study_days(uid, subj, 14, start="2026-03-06")
        b2 = c.post("/api/boss/battles", json={"subject_id": subj, "cards": ["double", "hint"]}).json()
        assert b2["kind"] == "main" and len(b2["questions"]) == 20

        # Report question 19 after set was made; offline player still sends wrong answer for it
        rep_qid = b2["questions"][19]["id"]
        assert c.post(f"/api/questions/{rep_qid}/report", json={"reason": "wrong"}).status_code == 200

        # Also test late hint+right: answer q18 in practice at 12:00, then push boss turn with hint at 10:00
        hint_qid = b2["questions"][18]["id"]
        _push_answers(c, [_answer_event(hint_qid, correct=True, local_date="2026-03-25", hour=12)])
        with database.db_session() as conn:
            sched_before = conn.execute(
                "SELECT repetitions, interval_days, ease_factor, next_review_date FROM questions WHERE id = ?",
                (hint_qid,),
            ).fetchone()

        b2_events = []
        for i, q in enumerate(b2["questions"]):
            turn = i + 1
            if turn == 3:
                cards = ["double"]
                correct = True
                hour = 10
            elif turn == 19:
                cards = ["hint"]
                correct = True
                hour = 10
            elif turn == 20:
                cards = []
                correct = False  # player explicitly says wrong for the reported question
                hour = 10
            else:
                cards = []
                correct = True
                hour = 10
            b2_events.append(
                _answer_event(q["id"], correct=correct, local_date="2026-03-25", hour=hour, minute=turn, battle={"id": b2["id"], "turn": turn, "cards": cards})
            )
        _push_answers(c, b2_events)

        with database.db_session() as conn:
            sched_after = conn.execute(
                "SELECT repetitions, interval_days, ease_factor, next_review_date FROM questions WHERE id = ?",
                (hint_qid,),
            ).fetchone()
            assert tuple(sched_after) == tuple(sched_before)
            b2_row = conn.execute("SELECT result, score, bonus_exp FROM boss_battles WHERE id = ?", (b2["id"],)).fetchone()
            assert b2_row["result"] == "won"
            assert b2_row["score"] == (4000 * 19) // 20  # 3800 -> 4 stars -> 150 + 2*20 = 190
            assert b2_row["bonus_exp"] == 190

        # Passing main boss 2 resets card stock for chapter 3
        st_after_main = c.get(f"/api/boss?subject_id={subj}").json()
        assert st_after_main["cards"]["stock"] == 0
        assert st_after_main["cards"]["due_right"] == 0
        assert st_after_main["cards"]["next_in"] == 25


def _open_battle(c: TestClient, uid: str, *, cards: list[str] | None = None) -> tuple[int, dict]:
    """A subject with 15 study days (one card earned when asked for) and its first battle."""
    subj, qs = _seed_subject_and_questions(uid, count=30, answered=False)
    _push_answers(c, [_answer_event(q, correct=True, local_date="2026-01-01", minute=i) for i, q in enumerate(qs[:25])])
    _push_answers(c, [_answer_event(q, correct=True, local_date="2026-01-02", minute=i) for i, q in enumerate(qs[:25])])
    _seed_study_days(uid, subj, 13, start="2026-01-03")
    battle = c.post("/api/boss/battles", json={"subject_id": subj, "cards": cards or []})
    assert battle.status_code == 200, battle.text
    return subj, battle.json()


def _delete_questions(*question_ids: int) -> None:
    with database.db_session() as conn:
        for question_id in question_ids:
            conn.execute("DELETE FROM questions WHERE id = ?", (question_id,))


def _turns(battle: dict, question_ids: list[int], first_turn: int = 1) -> list[dict]:
    return [
        _answer_event(q, correct=True, local_date="2026-01-20", minute=turn, battle={"id": battle["id"], "turn": turn})
        for turn, q in enumerate(question_ids, first_turn)
    ]


def test_battle_ends_when_a_question_is_swapped_and_another_one_deleted() -> None:
    uid, headers = _create_isolated_user(f"b_swapdel_{uuid.uuid4().hex[:6]}")
    with TestClient(app, headers=headers) as c:
        subj, battle = _open_battle(c, uid, cards=["swap"])
        ids = [q["id"] for q in battle["questions"]]
        _delete_questions(ids[5])
        swap = _answer_event(
            battle["spares"][0]["id"], correct=True, local_date="2026-01-20",
            battle={"id": battle["id"], "turn": 1, "cards": ["swap"], "swapped": ids[0]},
        )
        _push_answers(c, [swap, *_turns(battle, ids[1:5] + ids[6:], first_turn=2)])
        state = c.get(f"/api/boss?subject_id={subj}").json()
        assert state["battle"] is None
        assert state["passed"] == [{"number": 1, "kind": "minor", "stars": 4, "result": "won"}]


def test_battle_with_a_refused_turn_goes_on_and_ends() -> None:
    uid, headers = _create_isolated_user(f"b_gap_{uuid.uuid4().hex[:6]}")
    with TestClient(app, headers=headers) as c:
        subj, battle = _open_battle(c, uid)
        ids = [q["id"] for q in battle["questions"]]
        _delete_questions(ids[3])
        events = _turns(battle, ids)
        assert [r["event_id"] for r in _push_answers(c, events[:6])["rejected"]] == [events[3]["event_id"]]
        open_battle = c.get(f"/api/boss?subject_id={subj}").json()["battle"]
        assert (open_battle["total"], [a["turn"] for a in open_battle["answers"]]) == (11, [1, 2, 3, 5, 6])
        _push_answers(c, events[6:])
        assert c.get(f"/api/boss?subject_id={subj}").json()["passed"][0]["result"] == "won"


def test_battle_without_questions_left_is_closed_when_it_is_opened_again() -> None:
    uid, headers = _create_isolated_user(f"b_gone_{uuid.uuid4().hex[:6]}")
    with TestClient(app, headers=headers) as c:
        subj, battle = _open_battle(c, uid)
        ids = [q["id"] for q in battle["questions"]]
        _push_answers(c, _turns(battle, ids[:10]))
        _delete_questions(*ids[10:])
        assert c.get(f"/api/boss?subject_id={subj}").json()["battle"]["total"] == 10
        assert c.post("/api/boss/battles", json={"subject_id": subj}).json()["code"] == "NOT_YET"
        assert c.get(f"/api/boss?subject_id={subj}").json()["passed"][0]["result"] == "won"

        subj, battle = _open_battle(c, uid)
        _delete_questions(*[q["id"] for q in battle["questions"]])
        again = c.post("/api/boss/battles", json={"subject_id": subj})
        assert again.status_code == 200
        assert (again.json()["number"], again.json()["attempt"], again.json()["total"]) == (1, 1, 12)
        assert again.json()["id"] != battle["id"]


def test_settle_writes_the_result_its_answers_decide() -> None:
    uid, headers = _create_isolated_user(f"b_settle_{uuid.uuid4().hex[:6]}")
    _, other = _create_isolated_user(f"b_settle2_{uuid.uuid4().hex[:6]}")
    with TestClient(app, headers=headers) as c:
        subj, battle = _open_battle(c, uid)
        ids = [q["id"] for q in battle["questions"]]
        settle = f"/api/boss/battles/{battle['id']}/settle"
        _push_answers(c, _turns(battle, ids[:11]))
        assert c.post(settle).json()["battle"]["total"] == 12  # one question is left: the battle goes on
        assert c.post(f"/api/questions/{ids[11]}/report", json={"reason": "wrong"}).status_code == 200
        assert c.get(f"/api/boss?subject_id={subj}").json()["battle"] is not None  # reading writes nothing
        exp = c.get("/api/game").json()["exp"]
        assert c.post(settle, headers=other).status_code == 404
        after = c.post(settle).json()
        assert (after["battle"], after["passed"]) == (None, [{"number": 1, "kind": "minor", "stars": 4, "result": "won"}])
        assert after == c.get(f"/api/boss?subject_id={subj}").json() == c.post(settle).json()
        assert c.get("/api/game").json()["exp"] == exp + 100


def test_settle_closes_a_battle_lost_with_a_refused_turn_in_it() -> None:
    uid, headers = _create_isolated_user(f"b_settlegap_{uuid.uuid4().hex[:6]}")
    with TestClient(app, headers=headers) as c:
        subj, battle = _open_battle(c, uid)
        ids = [q["id"] for q in battle["questions"]]
        _delete_questions(ids[1])
        _push_answers(c, [
            _answer_event(q, correct=False, local_date="2026-01-20", minute=turn, battle={"id": battle["id"], "turn": turn})
            for turn, q in enumerate(ids[:6], 1)
        ])
        assert c.get(f"/api/boss?subject_id={subj}").json()["battle"] is not None  # turn 2 could still come
        after = c.post(f"/api/boss/battles/{battle['id']}/settle").json()
        assert (after["battle"], after["reason"]) == (None, "REMATCH_LATER")


def test_a_battle_number_that_fits_no_database_does_not_refuse_the_answer() -> None:
    uid, headers = _create_isolated_user(f"b_hugeid_{uuid.uuid4().hex[:6]}")
    with TestClient(app, headers=headers) as c:
        _, battle = _open_battle(c, uid)
        for bad in ({"id": 10**20, "turn": 1}, {"id": battle["id"], "turn": 10**20}, {"id": -(10**20), "turn": 1}):
            event = _answer_event(battle["questions"][0]["id"], correct=True, local_date="2026-01-20", battle=bad)
            assert _push_answers(c, [event])["accepted"] == [event["event_id"]]


def _swap_turn(battle: dict, swapped: int, turn: int = 1) -> dict:
    return _answer_event(
        battle["spares"][0]["id"], correct=True, local_date="2026-01-20",
        battle={"id": battle["id"], "turn": turn, "cards": ["swap"], "swapped": swapped},
    )


def test_reporting_the_question_that_was_swapped_away_takes_no_turn_off_the_battle() -> None:
    uid, headers = _create_isolated_user(f"b_swaprep_{uuid.uuid4().hex[:6]}")
    with TestClient(app, headers=headers) as c:
        subj, battle = _open_battle(c, uid, cards=["swap"])
        ids = [q["id"] for q in battle["questions"]]
        _push_answers(c, [_swap_turn(battle, ids[0]), *_turns(battle, ids[1:11], first_turn=2)])
        assert c.post(f"/api/questions/{ids[0]}/report", json={"reason": "wrong"}).status_code == 200
        after = c.post(f"/api/boss/battles/{battle['id']}/settle").json()
        assert after["battle"]["total"] == 12
        assert after["battle"]["answers"][0]["swapped"] == ids[0]
        _push_answers(c, _turns(battle, ids[11:], first_turn=12))
        assert c.get(f"/api/boss?subject_id={subj}").json()["passed"] == [{"number": 1, "kind": "minor", "stars": 4, "result": "won"}]


def test_a_battle_ends_after_the_spare_question_of_a_turn_was_deleted() -> None:
    """The answer to the spare is refused, so the question it had replaced is asked after all, as a thirteenth turn."""
    uid, headers = _create_isolated_user(f"b_spare_{uuid.uuid4().hex[:6]}")
    with TestClient(app, headers=headers) as c:
        subj, battle = _open_battle(c, uid, cards=["swap"])
        ids = [q["id"] for q in battle["questions"]]
        swap = _swap_turn(battle, ids[0])
        _delete_questions(battle["spares"][0]["id"])
        events = _push_answers(c, [swap, *_turns(battle, ids[1:], first_turn=2)])
        assert [r["event_id"] for r in events["rejected"]] == [swap["event_id"]]
        assert c.post(f"/api/boss/battles/{battle['id']}/settle").json()["battle"]["total"] == 12
        _push_answers(c, _turns(battle, ids[:1], first_turn=13))
        assert c.get(f"/api/boss?subject_id={subj}").json()["passed"][0]["result"] == "won"


def test_a_swap_names_the_question_it_replaces() -> None:
    uid, headers = _create_isolated_user(f"b_swapbad_{uuid.uuid4().hex[:6]}")
    with TestClient(app, headers=headers) as c:
        subj, battle = _open_battle(c, uid, cards=["swap"])
        ids = [q["id"] for q in battle["questions"]]
        _push_answers(c, _turns(battle, ids[:1]))
        for bad in (None, ids[0], battle["spares"][0]["id"], 10**20, "x"):  # none, answered, a spare, no question
            event = _swap_turn(battle, bad, turn=2)
            assert _push_answers(c, [event])["accepted"] == [event["event_id"]]
            assert len(c.get(f"/api/boss?subject_id={subj}").json()["battle"]["answers"]) == 1
