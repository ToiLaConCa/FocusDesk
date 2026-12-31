"""Unit and API tests for daily session selection (P3-D)."""

from datetime import date

from fastapi.testclient import TestClient

from backend.app import database
from backend.app.auth import generate_token, get_token_expiration, hash_token
from backend.app.database import db_session
from backend.app.logic.daily import (
    select_chunks_round_robin,
    select_daily_questions,
    select_reopen_questions,
)
from backend.app.main import app


def _create_user_and_token(user_id: str, username: str) -> str:
    database.init_db()
    with db_session() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO users (id, username, password_hash, created_at)
            VALUES (?, ?, 'hash', datetime('now'))
            """,
            (user_id, username),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO user_settings (user_id, daily_gen_limit, questions_per_session)
            VALUES (?, 50, 10)
            """,
            (user_id,),
        )
        token = generate_token()
        conn.execute(
            """
            INSERT INTO auth_tokens (id, user_id, token_hash, device_name, created_at, expires_at, revoked)
            VALUES (?, ?, ?, 'DailyTest', datetime('now'), ?, 0)
            """,
            (f"t_{user_id}_{token[:8]}", user_id, hash_token(token), get_token_expiration()),
        )
        return token


def _q(
    qid: int,
    *,
    chapter: str | None = "Ch1",
    next_review_date: str = "2026-12-13",
    repetitions: int = 0,
    wrong_count: int = 0,
    last_result: str | None = None,
    has_study_log: bool = False,
    is_reported: int = 0,
    session_id: int | None = None,
    created_at: str = "2026-12-10 10:00:00",
) -> dict:
    return {
        "id": qid,
        "chapter": chapter,
        "next_review_date": next_review_date,
        "repetitions": repetitions,
        "wrong_count": wrong_count,
        "last_result": last_result,
        "has_study_log": has_study_log,
        "is_reported": is_reported,
        "session_id": session_id,
        "created_at": created_at,
    }


def test_daily_pure_order_due_then_wrong_then_new_round_robin():
    today = date(2026, 12, 13)
    pool = [
        # Due + answered (next_review_date <= today)
        _q(1, next_review_date="2026-12-12", repetitions=1, last_result="correct", wrong_count=0),
        _q(2, next_review_date="2026-12-13", repetitions=0, last_result="wrong", wrong_count=2),
        # Not due (future date) but wrong_count > 0 -> goes to wrong bucket
        _q(3, next_review_date="2026-12-20", repetitions=1, last_result="wrong", wrong_count=3),
        _q(4, next_review_date="2026-12-20", repetitions=2, last_result="correct", wrong_count=1),
        # Not due, never wrong, already answered -> neither due nor wrong nor new
        _q(5, next_review_date="2026-12-20", repetitions=2, last_result="correct", wrong_count=0),
        # Never answered with next_review_date <= today -> MUST be treated as NEW, NOT due!
        _q(10, chapter="Ch1"),
        _q(11, chapter="Ch1"),
        _q(12, chapter="Ch2"),
        _q(13, chapter="Ch2"),
        _q(14, chapter="Ch3"),
        _q(15, chapter="Ch3"),
        _q(16, chapter=""),  # fallback chapter "Khác" (last)
    ]

    sel = select_daily_questions(pool, mood="normal", today=today)

    # Order within due: higher wrong_count first (2 before 1)
    assert [q["id"] for q in sel.due] == [2, 1]
    # Order within wrong: higher wrong_count first (3 before 4)
    assert [q["id"] for q in sel.wrong] == [3, 4]
    # normal => 12 questions, 2 due: 10 new ones wanted, 7 in the bank, round-robin over Ch1, Ch2, Ch3, Khác
    assert (sel.size, sel.new_target, sel.shortfall) == (12, 10, 3)
    assert [q["id"] for q in sel.new] == [10, 12, 14, 16, 11, 13, 15]
    assert [q["id"] for q in sel.questions] == [2, 1, 3, 4, 10, 12, 14, 16, 11, 13, 15]


def test_daily_pure_due_first_and_new_fill_the_size_of_the_mood():
    today = "2026-12-13"
    # 15 due, 10 wrong-only, 10 new across 3 chapters
    pool = []
    for i in range(1, 16):
        pool.append(_q(i, next_review_date="2026-12-10", repetitions=1, last_result="correct"))
    for i in range(101, 111):
        pool.append(_q(i, next_review_date="2026-12-20", repetitions=1, wrong_count=1, last_result="wrong"))
    for i in range(201, 211):
        pool.append(_q(i, chapter=f"Ch{(i % 3) + 1}"))

    def counts(mood, questions):
        s = select_daily_questions(questions, mood=mood, today=today)
        return s.size, len(s.due), len(s.new), len(s.wrong), s.shortfall

    # (size, due, new, once wrong: only for places left empty, still to generate)
    assert counts("tired", pool) == (8, 8, 0, 0, 0)
    assert counts("normal", pool) == (12, 12, 0, 0, 0)
    assert counts("hyped", pool) == (16, 15, 1, 1, 0)
    assert counts("hyped", pool[10:]) == (16, 5, 10, 10, 1)
    assert counts("normal", pool[-10:]) == (12, 0, 10, 0, 2)


def test_daily_pure_excludes_reported_and_dedupes_across_buckets():
    today = date(2026, 12, 13)
    q_due_and_wrong = _q(1, next_review_date="2026-12-13", repetitions=1, wrong_count=5, last_result="wrong")
    q_reported_due = _q(2, next_review_date="2026-12-10", repetitions=2, wrong_count=3, last_result="correct", is_reported=1)
    q_reported_new = _q(3, chapter="Ch1", is_reported=1)
    q_new = _q(4, chapter="Ch1")

    # Pass q_due_and_wrong twice in input to also test input deduplication
    sel = select_daily_questions(
        [q_due_and_wrong, q_due_and_wrong, q_reported_due, q_reported_new, q_new],
        mood="tired",
        today=today,
    )

    ids = [q["id"] for q in sel.questions]
    assert ids == [1, 4]
    assert [q["id"] for q in sel.due] == [1]
    assert sel.wrong == []  # id 1 already picked in due
    assert [q["id"] for q in sel.new] == [4]
    assert sel.shortfall == 6  # 8 - 1 due - 1 new


def test_daily_pure_bank_only_new_ignores_assigned_sessions():
    today = date(2026, 12, 13)
    pool = [
        _q(1, chapter="Ch1", session_id=10),  # old session unanswered, NOT in unassigned bank
        _q(2, chapter="Ch2", session_id=None),  # unassigned bank question
    ]
    sel = select_daily_questions(pool, mood="tired", today=today, bank_only_new=True)
    assert [q["id"] for q in sel.new] == [2]
    assert sel.shortfall == 7


def test_select_chunks_round_robin_spreads_across_chapters():
    chunks = [
        {"id": 1, "chapter": "Ch1", "times_used": 0},
        {"id": 2, "chapter": "Ch1", "times_used": 0},
        {"id": 3, "chapter": "Ch2", "times_used": 1},
        {"id": 4, "chapter": "Ch2", "times_used": 0},
        {"id": 5, "chapter": "Ch3", "times_used": 2},
    ]
    picked = select_chunks_round_robin(chunks, limit=4)
    # Least used within each chapter first: Ch1->1, Ch2->4, Ch3->5, then Ch1->2
    assert [c["id"] for c in picked] == [1, 4, 5, 2]


def test_sessions_start_uses_bank_generates_shortfall_and_preserves_old_days():
    token = _create_user_and_token("user-daily-api", "user_daily_api")
    c = TestClient(app, headers={"Authorization": f"Bearer {token}"})

    subj = c.post("/api/subjects", json={"name": "Mạng máy tính"}).json()
    subj_id = subj["id"]

    # Seed document with 3 chapters and chunks, plus 4 unassigned bank questions across chapters
    with db_session(mode="immediate") as conn:
        doc_cur = conn.execute(
            """
            INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count)
            VALUES ('user-daily-api', ?, 'net.md', '/tmp/net.md', 'md', 600, 3)
            """,
            (subj_id,),
        )
        doc_id = doc_cur.lastrowid
        chunk_ids = []
        chapters = [
            ("Chương 1", "Tầng vật lý truyền bit qua cáp đồng, cáp quang hoặc sóng vô tuyến với băng thông xác định."),
            ("Chương 2", "Tầng liên kết dữ liệu đóng khung frame và kiểm soát lỗi bằng CRC hoặc địa chỉ MAC."),
            ("Chương 3", "Tầng mạng định tuyến gói tin IP qua các router dựa trên bảng định tuyến OSPF và BGP."),
        ]
        for idx, (ch, text) in enumerate(chapters):
            cur = conn.execute(
                """
                INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, heading, content)
                VALUES ('user-daily-api', ?, ?, ?, ?, ?, ?)
                """,
                (subj_id, doc_id, idx, ch, ch, text),
            )
            chunk_ids.append(cur.lastrowid)

        # Seed Day 0 old session with 1 answered due question, 1 answered future-wrong question,
        # and 1 unanswered question belonging to Day 0
        day0_cur = conn.execute(
            """
            INSERT INTO daily_sessions (user_id, subject_id, day_number, session_date, total_questions, status)
            VALUES ('user-daily-api', ?, 0, '2026-12-01', 3, 'completed')
            """,
            (subj_id,),
        )
        day0_id = day0_cur.lastrowid

        def insert_q(chunk_id, session_id, q_text, *, next_rev="2026-12-13", reps=0, wrong=0, last_res=None, reported=0):
            cur = conn.execute(
                """
                INSERT INTO questions (
                    user_id, subject_id, chunk_id, session_id,
                    question, options_json, correct_index, explanation,
                    flashcard_front, flashcard_back,
                    repetitions, interval_days, ease_factor, next_review_date,
                    wrong_count, last_result, is_reported
                ) VALUES (
                    'user-daily-api', ?, ?, ?, ?, '["A","B","C","D"]', 0, 'Exp',
                    'Front', 'Back', ?, 1, 2.5, ?, ?, ?, ?
                )
                """,
                (subj_id, chunk_id, session_id, q_text, reps, next_rev, wrong, last_res, reported),
            )
            return cur.lastrowid

        due_id = insert_q(chunk_ids[0], day0_id, "Due Q", next_rev="2000-01-01", reps=1, wrong=0, last_res="correct")
        wrong_id = insert_q(chunk_ids[1], day0_id, "Wrong Q", next_rev="2099-01-01", reps=1, wrong=2, last_res="wrong")
        old_unanswered_id = insert_q(chunk_ids[2], day0_id, "Old Day0 Unanswered Q", next_rev="2000-01-01", reps=0, wrong=0, last_res=None)

        # Seed 4 unanswered bank questions (session_id IS NULL) across chapters + 1 reported bank question
        bank_ch1_a = insert_q(chunk_ids[0], None, "Bank Ch1 A")
        bank_ch1_b = insert_q(chunk_ids[0], None, "Bank Ch1 B")
        bank_ch2 = insert_q(chunk_ids[1], None, "Bank Ch2")
        bank_ch3 = insert_q(chunk_ids[2], None, "Bank Ch3")
        reported_bank = insert_q(chunk_ids[0], None, "Bank Reported", reported=1)

    # Start Day 1 with mood="normal" => 12 questions: 1 due + 4 bank + 7 generated. The once wrong one is not due and finds no free place.
    res = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"mood": "normal"})
    assert res.status_code == 200, res.text
    data = res.json()

    assert data["session"]["day_number"] == 1
    assert data["newly_generated"] == 7
    assert data["daily_gen_used"] == 7

    q_list = data["questions"]
    q_ids = [q["id"] for q in q_list]
    assert len(q_ids) == len(set(q_ids))  # no duplicates
    assert reported_bank not in q_ids
    assert old_unanswered_id not in q_ids

    # Order: due first, then 4 bank new (round-robin Ch1, Ch2, Ch3, Ch1), then 7 generated
    assert q_ids[0] == due_id
    assert q_list[0]["is_review"] is True
    assert wrong_id not in q_ids
    assert q_ids[1:5] == [bank_ch1_a, bank_ch2, bank_ch3, bank_ch1_b]
    assert all(q["is_review"] is False for q in q_list[1:])
    assert len(q_list) == 12

    # Old Day 0 must still return the exact same 3 questions and unchanged SM-2 history
    day0_res = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"day_number": 0})
    assert day0_res.status_code == 200
    assert day0_res.json()["ai_source"] == "cached"
    assert [q["id"] for q in day0_res.json()["questions"]] == [due_id, wrong_id, old_unanswered_id]

    with db_session() as conn:
        due_row = conn.execute("SELECT repetitions, next_review_date, session_id FROM questions WHERE id = ?", (due_id,)).fetchone()
        assert due_row["repetitions"] == 1
        assert due_row["next_review_date"] == "2000-01-01"
        assert due_row["session_id"] == day0_id

        # Bank questions are now attached to Day 1 so Day 2 won't re-pick them as new
        for bid in (bank_ch1_a, bank_ch1_b, bank_ch2, bank_ch3):
            b_row = conn.execute("SELECT session_id FROM questions WHERE id = ?", (bid,)).fetchone()
            assert b_row["session_id"] == data["session"]["id"]

    # Re-opening unfinished Day 1 returns own unanswered + due + wrong (no AI call)
    day1_again = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"day_number": 1})
    assert day1_again.status_code == 200
    assert day1_again.json()["ai_source"] == "cached"
    assert day1_again.json()["newly_generated"] == 0
    assert {q["id"] for q in day1_again.json()["questions"]} == set(q_ids)


def test_select_reopen_questions_order_skip_and_shrink():
    today = date(2026, 12, 13)
    pool = [
        _q(1, session_id=10, next_review_date="2026-12-10", repetitions=1, last_result="correct"),  # due
        _q(2, session_id=10, next_review_date="2026-12-11", repetitions=1, last_result="correct"),  # answered since
        _q(3, session_id=10, next_review_date="2026-12-20", repetitions=1, wrong_count=3, last_result="wrong"),  # wrong
        _q(4, session_id=11, next_review_date="2026-12-20", repetitions=0, last_result=None),  # own unanswered
        _q(5, session_id=11, next_review_date="2026-12-14", repetitions=1, last_result="correct"),  # own already answered
        _q(6, session_id=11, next_review_date="2026-12-20", repetitions=0, is_reported=1),  # reported
    ]
    sel = select_reopen_questions(
        pool,
        session_id=11,
        total_questions=5,
        completed_questions=1,
        answered_since_ids={2, 5},
        mood="normal",
        today=today,
    )
    # Remaining needed = 4, available = 3 (own=4, due=1, wrong=3) -> lowers total to 1 + 3 = 4
    assert [q["id"] for q in sel.questions] == [4, 1, 3]
    assert sel.adjusted_total == 4
    assert sel.should_complete is False

    empty_sel = select_reopen_questions(
        pool,
        session_id=11,
        total_questions=3,
        completed_questions=1,
        answered_since_ids={1, 2, 3, 4, 5},
        mood="normal",
        today=today,
    )
    assert empty_sel.questions == []
    assert empty_sel.adjusted_total == 1
    assert empty_sel.should_complete is True


def test_sessions_start_zero_shortfall_when_bank_covers_mood_target():
    token = _create_user_and_token("user-daily-bank-full", "user_daily_bank_full")
    c = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    subj_id = c.post("/api/subjects", json={"name": "Sinh học"}).json()["id"]

    with db_session(mode="immediate") as conn:
        doc_id = conn.execute(
            """
            INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count)
            VALUES ('user-daily-bank-full', ?, 'bio.md', '/tmp/bio.md', 'md', 200, 1)
            """,
            (subj_id,),
        ).lastrowid
        chunk_id = conn.execute(
            """
            INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, heading, content)
            VALUES ('user-daily-bank-full', ?, ?, 0, 'Chương 1', 'Tế bào', 'Tế bào là đơn vị cấu trúc cơ bản của cơ thể sống.')
            """,
            (subj_id, doc_id),
        ).lastrowid
        for idx in range(8):
            conn.execute(
                """
                INSERT INTO questions (
                    user_id, subject_id, chunk_id, session_id,
                    question, options_json, correct_index, explanation,
                    flashcard_front, flashcard_back
                ) VALUES (
                    'user-daily-bank-full', ?, ?, NULL, ?, '["A","B","C","D"]', 0, 'Exp', 'F', 'B'
                )
                """,
                (subj_id, chunk_id, f"Bank Q {idx}"),
            )
        # Set daily_gen_limit = 0 to prove no generation quota is required when bank covers shortfall
        conn.execute("UPDATE user_settings SET daily_gen_limit = 0 WHERE user_id = 'user-daily-bank-full'")

    res = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"mood": "tired"})
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["newly_generated"] == 0
    assert data["daily_gen_used"] == 0
    assert len(data["questions"]) == 8


def test_due_questions_sorted_by_all_three_keys():
    """More often wrong first, then the older day, then the smaller id."""
    pool = [
        _q(4, next_review_date="2026-12-11", repetitions=1, last_result="wrong", wrong_count=2),
        _q(3, next_review_date="2026-12-12", repetitions=1, last_result="wrong", wrong_count=2),
        _q(9, next_review_date="2026-12-10", repetitions=1, last_result="wrong", wrong_count=2),
        _q(8, next_review_date="2026-12-10", repetitions=1, last_result="wrong", wrong_count=2),
        _q(1, next_review_date="2026-12-09", repetitions=1, last_result="correct", wrong_count=1),
    ]
    sel = select_daily_questions(pool, mood="normal", today=date(2026, 12, 13))
    assert [q["id"] for q in sel.due] == [8, 9, 4, 3, 1]
