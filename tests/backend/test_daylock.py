"""Tests for pure day-lock logic, sessions/start, prefetch, and sync lock rules (P3-E)."""

import asyncio
import uuid

from fastapi.testclient import TestClient

from backend.app.auth import (
    generate_token,
    get_token_expiration,
    hash_password,
    hash_token,
)
from backend.app.database import db_session
from backend.app.jobs import execute_job
from backend.app.logic.daylock import (
    check_day_access,
    find_blocking_day,
    is_existing_session_locked,
    is_session_completed,
    resolve_target_day,
)


def _create_user_client(app, user_id: str, username: str) -> TestClient:
    token = generate_token()
    with db_session(mode="immediate") as conn:
        conn.execute(
            "INSERT OR IGNORE INTO users (id, username, password_hash) VALUES (?, ?, ?)",
            (user_id, username, hash_password("DayLockPass123!")),
        )
        conn.execute(
            "INSERT OR IGNORE INTO user_settings (user_id, daily_gen_limit, questions_per_session) VALUES (?, 50, 5)",
            (user_id,),
        )
        conn.execute(
            "INSERT OR IGNORE INTO ai_config (user_id, provider) VALUES (?, 'offline')",
            (user_id,),
        )
        conn.execute(
            """
            INSERT INTO auth_tokens (id, user_id, token_hash, device_name, expires_at, revoked)
            VALUES (?, ?, ?, 'DayLockTest', ?, 0)
            """,
            (str(uuid.uuid4()), user_id, hash_token(token), get_token_expiration()),
        )
    return TestClient(app, headers={"Authorization": f"Bearer {token}"})


def _seed_subject_with_doc(client: TestClient, user_id: str, name: str = "Môn Khóa Ngày") -> int:
    res = client.post("/api/subjects", json={"name": name, "icon": "📘", "color": "#2F6B46"})
    assert res.status_code == 200, res.text
    subj_id = int(res.json()["id"])

    with db_session(mode="immediate") as conn:
        doc_id = conn.execute(
            """
            INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count)
            VALUES (?, ?, 'daylock.md', '/tmp/daylock.md', 'md', 400, 2)
            """,
            (user_id, subj_id),
        ).lastrowid
        conn.execute(
            """
            INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, heading, content)
            VALUES (?, ?, ?, 0, 'Chương 1', 'Mở đầu', 'Hệ điều hành quản lý tiến trình, bộ nhớ và hệ thống tệp tin hiệu quả.')
            """,
            (user_id, subj_id, doc_id),
        )
        conn.execute(
            """
            INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, heading, content)
            VALUES (?, ?, ?, 1, 'Chương 2', 'Lập lịch', 'Thuật toán Round Robin chia sẻ thời gian CPU công bằng cho từng tiến trình.')
            """,
            (user_id, subj_id, doc_id),
        )
    return subj_id


def _complete_session(client: TestClient, questions: list[dict], session_id: int) -> None:
    for q in questions:
        ans = client.post(
            f"/api/questions/{q['id']}/answer",
            json={"mode": "quiz", "selected_index": q["correct_index"], "session_id": session_id},
        )
        assert ans.status_code == 200, ans.text


# ---------------------------------------------------------------------------
# 1. Pure logic unit tests
# ---------------------------------------------------------------------------


def test_daylock_pure_empty_and_day0():
    assert is_session_completed({"day_number": 0, "status": "completed"}) is True
    assert is_session_completed({"day_number": 0, "status": "active"}) is False
    assert resolve_target_day([], None) == 0
    assert resolve_target_day([{"day_number": 0, "status": "active"}], None) == 1

    r0 = check_day_access([], None)
    assert r0.allowed is True
    assert r0.target_day == 0
    assert r0.blocking_day is None

    r1 = check_day_access([], 1)
    assert r1.allowed is False
    assert r1.target_day == 1
    assert r1.blocking_day == 0


def test_daylock_pure_sequential_and_prefetched():
    sessions = [
        {"day_number": 0, "status": "active"},
        {"day_number": 1, "status": "active"},  # prefetched
        {"day_number": 2, "status": "active"},  # prefetched
    ]
    assert check_day_access(sessions, 0).allowed is True
    r_prefetched = check_day_access(sessions, 1)
    assert r_prefetched.allowed is False
    assert r_prefetched.blocking_day == 0

    r_missing = check_day_access(sessions, None)
    assert r_missing.allowed is False
    assert r_missing.target_day == 3
    assert r_missing.blocking_day == 0

    assert is_existing_session_locked(sessions, 0) is False
    assert is_existing_session_locked(sessions, 1) is True
    assert is_existing_session_locked(sessions, 2) is True


def test_daylock_pure_completed_days_stay_reviewable_and_unlock_next():
    sessions = [
        {"day_number": 0, "status": "completed"},
        {"day_number": 1, "status": "active"},
        {"day_number": 2, "status": "active"},
    ]
    assert check_day_access(sessions, 0).allowed is True
    assert check_day_access(sessions, 1).allowed is True
    assert check_day_access(sessions, 2).allowed is False
    assert check_day_access(sessions, 2).blocking_day == 1
    assert check_day_access(sessions, None).allowed is False
    assert check_day_access(sessions, None).blocking_day == 1
    assert find_blocking_day([{"day_number": 0, "status": "completed"}], 2) == 1
    assert is_existing_session_locked(sessions, 1) is False
    assert is_existing_session_locked(sessions, 2) is True


# ---------------------------------------------------------------------------
# 2. API tests: sessions/start, prefetch, sync/push, sync/pull
# ---------------------------------------------------------------------------


def test_sessions_start_locks_future_and_prefetched_days_and_missing_day_number(client: TestClient):
    c = _create_user_client(client.app, "user-daylock-api", "user_daylock_api")
    subj_id = _seed_subject_with_doc(c, "user-daylock-api")

    # Skipping Day 0 directly -> 409 DAY_LOCKED
    skip_res = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"day_number": 1, "count": 2})
    assert skip_res.status_code == 409
    assert skip_res.json()["code"] == "DAY_LOCKED"

    # Start Day 0 (missing day_number resolves to 0)
    day0_res = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"count": 2})
    assert day0_res.status_code == 200, day0_res.text
    day0 = day0_res.json()
    assert day0["session"]["day_number"] == 0
    assert day0["session"]["status"] == "active"

    # Prefetch Day 1 & Day 2 while Day 0 is still active
    pf_res = c.post(f"/api/subjects/{subj_id}/prefetch", json={"days_ahead": 2})
    assert pf_res.status_code == 202
    asyncio.run(execute_job(pf_res.json()["job_id"]))

    # Missing day_number while Day 0 is unfinished -> 409 DAY_LOCKED
    missing_res = c.post(f"/api/subjects/{subj_id}/sessions/start", json={})
    assert missing_res.status_code == 409
    assert missing_res.json()["code"] == "DAY_LOCKED"

    # Prefetched Day 1 & Day 2 must both return 409 DAY_LOCKED
    for locked_day in (1, 2):
        r = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"day_number": locked_day})
        assert r.status_code == 409, r.text
        assert r.json()["code"] == "DAY_LOCKED"

    # Day 0 itself can still be reopened
    reopen_day0 = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"day_number": 0})
    assert reopen_day0.status_code == 200
    assert reopen_day0.json()["ai_source"] == "cached"

    # Complete Day 0 -> Day 0 stays reviewable, Day 1 unlocks, Day 2 stays locked
    _complete_session(c, day0["questions"], day0["session"]["id"])

    review_day0 = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"day_number": 0})
    assert review_day0.status_code == 200
    assert review_day0.json()["ai_source"] == "cached"

    day1_res = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"day_number": 1})
    assert day1_res.status_code == 200, day1_res.text
    assert day1_res.json()["session"]["day_number"] == 1
    assert day1_res.json()["ai_source"] == "cached"

    day2_locked = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"day_number": 2})
    assert day2_locked.status_code == 409
    assert day2_locked.json()["code"] == "DAY_LOCKED"

    # Missing day_number while Day 1 (prefetched) is unfinished -> 409 DAY_LOCKED
    missing_while_day1 = c.post(f"/api/subjects/{subj_id}/sessions/start", json={})
    assert missing_while_day1.status_code == 409
    assert missing_while_day1.json()["code"] == "DAY_LOCKED"


def test_sync_answers_for_locked_days_do_not_unlock(client: TestClient):
    c = _create_user_client(client.app, "user-daylock-sync", "user_daylock_sync")
    subj_id = _seed_subject_with_doc(c, "user-daylock-sync", "Môn Sync Lock")

    day0_res = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"count": 2})
    assert day0_res.status_code == 200
    day0_data = day0_res.json()

    pf_res = c.post(f"/api/subjects/{subj_id}/prefetch", json={"days_ahead": 2})
    assert pf_res.status_code == 202
    asyncio.run(execute_job(pf_res.json()["job_id"]))

    with db_session() as conn:
        day1_sess = conn.execute(
            "SELECT * FROM daily_sessions WHERE user_id = 'user-daylock-sync' AND subject_id = ? AND day_number = 1",
            (subj_id,),
        ).fetchone()
        assert day1_sess is not None
        day1_qs = conn.execute(
            "SELECT id, correct_index FROM questions WHERE session_id = ? ORDER BY id ASC",
            (day1_sess["id"],),
        ).fetchall()
        assert len(day1_qs) > 0

    # Try to unlock Day 1 (and Day 2) via /sync/push answers on locked Day 1 (both explicit and omitted session_id)
    ev_explicit = str(uuid.uuid4())
    ev_omitted = str(uuid.uuid4())
    push_res = c.post(
        "/api/sync/push",
        json={
            "device_id": "dev-lock-test",
            "events": [
                {
                    "event_id": ev_explicit,
                    "type": "answer",
                    "payload": {
                        "question_id": day1_qs[0]["id"],
                        "mode": "quiz",
                        "selected_index": day1_qs[0]["correct_index"],
                        "session_id": day1_sess["id"],
                    },
                },
                {
                    "event_id": ev_omitted,
                    "type": "answer",
                    "payload": {
                        "question_id": day1_qs[-1]["id"],
                        "mode": "quiz",
                        "selected_index": day1_qs[-1]["correct_index"],
                    },
                },
            ],
        },
    )
    assert push_res.status_code == 200, push_res.text
    push_body = push_res.json()
    assert push_body["accepted"] == []
    assert {r["event_id"]: r["code"] for r in push_body["rejected"]} == {
        ev_explicit: "DAY_LOCKED",
        ev_omitted: "DAY_LOCKED",
    }

    with db_session() as conn:
        day1_after = conn.execute("SELECT completed_questions, status FROM daily_sessions WHERE id = ?", (day1_sess["id"],)).fetchone()
        assert day1_after["completed_questions"] == 0
        assert day1_after["status"] == "active"

    # Even after completing Day 0, Day 1 was NOT completed by locked-day sync answers, so Day 2 remains locked
    _complete_session(c, day0_data["questions"], day0_data["session"]["id"])
    day2_still_locked = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"day_number": 2})
    assert day2_still_locked.status_code == 409
    assert day2_still_locked.json()["code"] == "DAY_LOCKED"

    # sync/pull returns sessions so offline client knows lock status
    pull_res = c.get("/api/sync/pull?cursor=0")
    assert pull_res.status_code == 200
    pulled_sessions = pull_res.json()["changes"].get("sessions", [])
    subj_days = {s["day_number"]: s["status"] for s in pulled_sessions if s["subject_id"] == subj_id}
    assert subj_days[0] == "completed"
    assert subj_days[1] == "active"
    assert subj_days[2] == "active"


def test_daylock_gap_resolves_to_lowest_missing_day_pure_and_api(client: TestClient):
    sessions_gap = [
        {"day_number": 0, "status": "completed"},
        {"day_number": 2, "status": "completed"},
    ]
    assert resolve_target_day(sessions_gap, None) == 1
    res_gap = check_day_access(sessions_gap, None)
    assert res_gap.allowed is True
    assert res_gap.target_day == 1
    assert res_gap.blocking_day is None

    sessions_blocked_gap = [
        {"day_number": 0, "status": "active"},
        {"day_number": 2, "status": "completed"},
    ]
    assert resolve_target_day(sessions_blocked_gap, None) == 1
    res_blocked = check_day_access(sessions_blocked_gap, None)
    assert res_blocked.allowed is False
    assert res_blocked.target_day == 1
    assert res_blocked.blocking_day == 0

    c = _create_user_client(client.app, "user-daylock-gap", "user_daylock_gap")
    subj_id = _seed_subject_with_doc(c, "user-daylock-gap", "Môn Gap")

    with db_session(mode="immediate") as conn:
        conn.execute(
            """
            INSERT INTO daily_sessions (user_id, subject_id, day_number, session_date, total_questions, completed_questions, status)
            VALUES ('user-daylock-gap', ?, 0, '2026-12-01', 1, 1, 'completed'),
                   ('user-daylock-gap', ?, 2, '2026-12-03', 1, 1, 'completed')
            """,
            (subj_id, subj_id),
        )

    # Missing day_number must open Day 1 (the lowest missing day)
    open_gap = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"count": 2})
    assert open_gap.status_code == 200, open_gap.text
    assert open_gap.json()["session"]["day_number"] == 1

    # If Day 0 is unfinished while Day 2 is completed and Day 1 is missing -> 409 DAY_LOCKED
    c2 = _create_user_client(client.app, "user-daylock-gap2", "user_daylock_gap2")
    subj2_id = _seed_subject_with_doc(c2, "user-daylock-gap2", "Môn Gap Locked")
    with db_session(mode="immediate") as conn:
        conn.execute(
            """
            INSERT INTO daily_sessions (user_id, subject_id, day_number, session_date, total_questions, completed_questions, status)
            VALUES ('user-daylock-gap2', ?, 0, '2026-12-01', 1, 0, 'active'),
                   ('user-daylock-gap2', ?, 2, '2026-12-03', 1, 1, 'completed')
            """,
            (subj2_id, subj2_id),
        )
    blocked_gap = c2.post(f"/api/subjects/{subj2_id}/sessions/start", json={"count": 2})
    assert blocked_gap.status_code == 409
    assert blocked_gap.json()["code"] == "DAY_LOCKED"
    assert blocked_gap.json()["blocking_day"] == 0


def test_reopen_unfinished_review_only_day_and_unlock_next(client: TestClient):
    c = _create_user_client(client.app, "user-reopen-review", "user_reopen_review")
    subj_id = _seed_subject_with_doc(c, "user-reopen-review", "Môn Review Reopen")

    # Day 0 with 4 questions, complete them, then make 2 due + 2 wrong (not due)
    day0 = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"count": 4}).json()
    _complete_session(c, day0["questions"], day0["session"]["id"])
    q_ids = [q["id"] for q in day0["questions"]]

    with db_session(mode="immediate") as conn:
        conn.execute(
            "UPDATE questions SET next_review_date = '2000-01-01', wrong_count = 0 WHERE id IN (?, ?)",
            (q_ids[0], q_ids[1]),
        )
        conn.execute(
            "UPDATE questions SET next_review_date = '2099-01-01', wrong_count = 2 WHERE id IN (?, ?)",
            (q_ids[2], q_ids[3]),
        )
        conn.execute("UPDATE review_log SET local_date = date(local_date, '-1 day') WHERE user_id = 'user-reopen-review'")  # right today would wait (C15)
        # Force 0 AI generation so Day 1 is review-only (4 review + 0 new)
        conn.execute("UPDATE user_settings SET daily_gen_limit = 0 WHERE user_id = 'user-reopen-review'")

    day1_res = c.post(f"/api/subjects/{subj_id}/sessions/start", json={})
    assert day1_res.status_code == 200, day1_res.text
    day1 = day1_res.json()
    assert day1["session"]["day_number"] == 1
    assert day1["session"]["total_questions"] == 4
    assert len(day1["questions"]) == 4

    # Answer 1 question in Day 1, leaving 3 unanswered
    first_q = day1["questions"][0]
    ans1 = c.post(
        f"/api/questions/{first_q['id']}/answer",
        json={"mode": "quiz", "selected_index": first_q["correct_index"], "session_id": day1["session"]["id"]},
    )
    assert ans1.status_code == 200

    # Day 2 must still be locked
    assert c.post(f"/api/subjects/{subj_id}/sessions/start", json={"day_number": 2}).status_code == 409

    # Reopen unfinished Day 1 -> must return the 3 remaining review questions, 0 AI calls/quota
    reopen_res = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"day_number": 1})
    assert reopen_res.status_code == 200, reopen_res.text
    reopen = reopen_res.json()
    assert reopen["ai_source"] == "cached"
    assert reopen["newly_generated"] == 0
    assert [q["id"] for q in reopen["questions"]] != []
    assert len(reopen["questions"]) == 3
    assert first_q["id"] not in [q["id"] for q in reopen["questions"]]

    # Finish the remaining 3 questions -> Day 1 completes -> Day 2 opens
    _complete_session(c, reopen["questions"], reopen["session"]["id"])

    with db_session(mode="immediate") as conn:
        conn.execute("UPDATE user_settings SET daily_gen_limit = 50 WHERE user_id = 'user-reopen-review'")

    day2_res = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"count": 1})
    assert day2_res.status_code == 200, day2_res.text
    assert day2_res.json()["session"]["day_number"] == 2


def test_reopen_unfinished_mixed_day_own_then_due_then_wrong(client: TestClient):
    c = _create_user_client(client.app, "user-reopen-mixed", "user_reopen_mixed")
    subj_id = _seed_subject_with_doc(c, "user-reopen-mixed", "Môn Mixed Reopen")

    day0 = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"count": 4}).json()
    _complete_session(c, day0["questions"], day0["session"]["id"])
    rev_ids = [q["id"] for q in day0["questions"]]

    with db_session(mode="immediate") as conn:
        conn.execute("UPDATE review_log SET local_date = date(local_date, '-1 day') WHERE user_id = 'user-reopen-mixed'")  # right today would wait (C15)
        # 4 due, highest wrong_count on rev_ids[0]
        conn.execute(
            "UPDATE questions SET next_review_date = '2000-01-01', wrong_count = 3 WHERE id = ?",
            (rev_ids[0],),
        )
        conn.execute(
            "UPDATE questions SET next_review_date = '2000-01-02', wrong_count = 1 WHERE id = ?",
            (rev_ids[1],),
        )
        conn.execute(
            "UPDATE questions SET next_review_date = '2000-01-03', wrong_count = 2 WHERE id IN (?, ?)",
            (rev_ids[2], rev_ids[3]),
        )

    # Day 1 has 4 review + 3 new = 7 questions
    day1 = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"count": 3}).json()
    assert day1["session"]["day_number"] == 1
    assert day1["session"]["total_questions"] == 7
    assert len(day1["questions"]) == 7
    used_before_reopen = day1["daily_gen_used"]

    own_ids = [q["id"] for q in day1["questions"] if not q["is_review"]]
    assert len(own_ids) == 3

    with db_session(mode="immediate") as conn:  # No longer due, only once answered wrong
        conn.execute("UPDATE questions SET next_review_date = '2099-01-01' WHERE id IN (?, ?)", (rev_ids[2], rev_ids[3]))

    # Answer 1 own question and 1 due question (rev_ids[0])
    for q in [next(x for x in day1["questions"] if x["id"] == own_ids[0]), next(x for x in day1["questions"] if x["id"] == rev_ids[0])]:
        r = c.post(
            f"/api/questions/{q['id']}/answer",
            json={"mode": "quiz", "selected_index": q["correct_index"], "session_id": day1["session"]["id"]},
        )
        assert r.status_code == 200

    # Reopen Day 1 -> must return 5 questions: 2 own unanswered first, then remaining due (rev_ids[1]), then 2 wrong
    reopen = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"day_number": 1}).json()
    assert reopen["newly_generated"] == 0
    assert reopen["daily_gen_used"] == used_before_reopen
    reopen_ids = [q["id"] for q in reopen["questions"]]
    assert len(reopen_ids) == 5
    assert reopen_ids[:2] == own_ids[1:]
    assert reopen_ids[2] == rev_ids[1]
    assert set(reopen_ids[3:]) == {rev_ids[2], rev_ids[3]}

    # Finish all 5 -> Day 1 completes -> Day 2 opens
    _complete_session(c, reopen["questions"], reopen["session"]["id"])
    day2 = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"count": 1})
    assert day2.status_code == 200, day2.text
    assert day2.json()["session"]["day_number"] == 2


def test_reopen_unfinished_lowers_total_or_completes_when_fewer_or_none_available(client: TestClient):
    c = _create_user_client(client.app, "user-reopen-shrink", "user_reopen_shrink")
    subj_id = _seed_subject_with_doc(c, "user-reopen-shrink", "Môn Shrink Reopen")

    day0 = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"count": 4}).json()
    assert day0["session"]["total_questions"] == 4
    q_ids = [q["id"] for q in day0["questions"]]

    # Answer 1 in Day 0, report 1 -> only 2 left (fewer than 4 - 1 = 3)
    ans0 = c.post(
        f"/api/questions/{q_ids[0]}/answer",
        json={"mode": "quiz", "selected_index": day0["questions"][0]["correct_index"], "session_id": day0["session"]["id"]},
    )
    assert ans0.status_code == 200
    rep = c.post(f"/api/questions/{q_ids[1]}/report", json={"reason": "wrong"})
    assert rep.status_code == 200

    cursor_before = c.get("/api/sync/pull?cursor=0").json()["cursor"]

    reopen = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"day_number": 0}).json()
    assert len(reopen["questions"]) == 2
    assert reopen["session"]["total_questions"] == 3  # 1 completed + 2 available
    assert reopen["session"]["status"] == "active"

    # Change was recorded for sync
    pull_after = c.get(f"/api/sync/pull?cursor={cursor_before}").json()
    pulled_sess = [s for s in pull_after["changes"].get("sessions", []) if s["id"] == day0["session"]["id"]]
    assert len(pulled_sess) == 1
    assert pulled_sess[0]["total_questions"] == 3

    # Report remaining 2 -> none available -> reopening marks session completed & records change
    cursor_mid = pull_after["cursor"]
    assert c.post(f"/api/questions/{q_ids[2]}/report", json={"reason": "wrong"}).status_code == 200
    assert c.post(f"/api/questions/{q_ids[3]}/report", json={"reason": "wrong"}).status_code == 200

    reopen_empty = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"day_number": 0})
    assert reopen_empty.status_code == 200, reopen_empty.text
    empty_body = reopen_empty.json()
    assert empty_body["questions"] == []
    assert empty_body["session"]["status"] == "completed"
    assert empty_body["session"]["total_questions"] == 1

    pull_done = c.get(f"/api/sync/pull?cursor={cursor_mid}").json()
    pulled_done = [s for s in pull_done["changes"].get("sessions", []) if s["id"] == day0["session"]["id"]]
    assert len(pulled_done) == 1
    assert pulled_done[0]["status"] == "completed"

    # Day 1 is now unlocked!
    day1 = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"count": 1})
    assert day1.status_code == 200, day1.text
    assert day1.json()["session"]["day_number"] == 1
