import pytest
from fastapi.testclient import TestClient
import backend.app.database as database
from backend.app.main import app
from backend.app.auth import generate_token, hash_token, get_token_expiration


def _create_user_and_token(user_id: str, username: str) -> str:
    database.init_db()
    with database.db_session() as conn:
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
        token_hash_val = hash_token(token)
        conn.execute(
            """
            INSERT INTO auth_tokens (id, user_id, token_hash, device_name, created_at, expires_at, revoked)
            VALUES (?, ?, ?, 'Test Device', datetime('now'), ?, 0)
            """,
            (f"t_{user_id}_{token[:8]}", user_id, token_hash_val, get_token_expiration()),
        )
        return token


def _setup_subject_with_doc(client: TestClient) -> int:
    create_res = client.post(
        "/api/subjects",
        json={"name": "Môn Test Mood", "description": "Mô tả", "icon": "📘", "color": "#6366f1"},
    )
    assert create_res.status_code == 200
    subject_id = create_res.json()["id"]

    content = (
        "# Khái niệm AI\n"
        "Trí tuệ nhân tạo (AI) là một ngành của khoa học máy tính.\n"
        "AI giúp máy móc giải quyết các bài toán phức tạp một cách tự động.\n"
        "Machine Learning là một nhánh con của AI.\n"
        "Deep Learning sử dụng mạng nơ-ron nhân tạo nhiều tầng.\n"
    )
    doc_res = client.post(
        f"/api/subjects/{subject_id}/documents",
        files={"file": ("ai_note.txt", content.encode("utf-8"), "text/plain")},
    )
    assert doc_res.status_code == 200
    return subject_id


# ---------------------------------------------------------------------------
# B5 — Mood (C4) Tests
# ---------------------------------------------------------------------------

def test_post_mood_valid(client: TestClient):
    """Gửi mood hợp lệ tired, normal, hyped đều thành công."""
    for mood_val in ["tired", "normal", "hyped"]:
        res = client.post("/api/mood", json={"mood": mood_val})
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert data["mood"] == mood_val
        assert "date" in data


def test_post_mood_update_same_day(client: TestClient):
    """Gửi lại cập nhật trong ngày ghi đè mood cũ, không nhân bản dòng."""
    res1 = client.post("/api/mood", json={"mood": "tired"})
    assert res1.status_code == 200

    res2 = client.post("/api/mood", json={"mood": "hyped"})
    assert res2.status_code == 200
    assert res2.json()["mood"] == "hyped"

    boot = client.get("/api/bootstrap").json()
    assert boot["today_mood"] == "hyped"


def test_post_mood_invalid(client: TestClient):
    """Gửi mood sai nhận 422 Unprocessable Entity."""
    res = client.post("/api/mood", json={"mood": "angry"})
    assert res.status_code == 422

    res_empty = client.post("/api/mood", json={})
    assert res_empty.status_code == 422


def test_bootstrap_today_mood(client: TestClient):
    """GET /api/bootstrap trả đúng today_mood (None khi chưa set, có giá trị sau khi set)."""
    # Tạo user mới để đảm bảo chưa set mood
    token2 = _create_user_and_token("user-bootstrap-test", "user_boot_test")
    client2 = TestClient(app, headers={"Authorization": f"Bearer {token2}"})

    boot_before = client2.get("/api/bootstrap").json()
    assert boot_before["today_mood"] is None

    client2.post("/api/mood", json={"mood": "tired"})
    boot_after = client2.get("/api/bootstrap").json()
    assert boot_after["today_mood"] == "tired"


def test_sessions_start_target_count_by_mood(client: TestClient):
    """
    POST /api/subjects/{id}/sessions/start:
    Theo C15, bài dài tired=8, normal=12, hyped=16 câu, câu đến hạn trước; response có field 'mood'.
    """
    token = _create_user_and_token("user-mood-session", "user_mood_sess")
    c = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    subject_id = _setup_subject_with_doc(c)
    with database.db_session(mode="immediate") as conn:  # Four lessons in one day.
        conn.execute("UPDATE user_settings SET daily_gen_limit = 100 WHERE user_id = 'user-mood-session'")

    # 1. Mặc định khi chưa set mood và không truyền mood -> normal (12 câu mới)
    sess_normal = c.post(f"/api/subjects/{subject_id}/sessions/start", json={}).json()
    assert sess_normal["mood"] == "normal"
    assert len(sess_normal["questions"]) == 12

    def _finish_days() -> None:
        with database.db_session(mode="immediate") as conn:
            conn.execute(
                "UPDATE daily_sessions SET status = 'completed' WHERE user_id = 'user-mood-session' AND subject_id = ?",
                (subject_id,),
            )

    with database.db_session(mode="immediate") as conn:  # The small note has too few sentences for four lessons.
        conn.executemany(
            """INSERT INTO questions (user_id, subject_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back)
               VALUES ('user-mood-session', ?, ?, '["A","B"]', 0, '', '', '')""",
            [(subject_id, f"Câu trong kho {i}?") for i in range(32)],
        )

    # 2. Truyền mood = tired -> 8 câu mới
    _finish_days()
    sess_tired = c.post(
        f"/api/subjects/{subject_id}/sessions/start",
        json={"mood": "tired"},
    ).json()
    assert sess_tired["mood"] == "tired"
    assert len(sess_tired["questions"]) == 8

    # 3. Truyền mood = hyped -> 16 câu mới
    _finish_days()
    sess_hyped = c.post(
        f"/api/subjects/{subject_id}/sessions/start",
        json={"mood": "hyped"},
    ).json()
    assert sess_hyped["mood"] == "hyped"
    assert len(sess_hyped["questions"]) == 16

    # 4. Đặt today_mood = tired qua /api/mood, gọi session start không truyền mood -> nhận 8 câu mới
    c.post("/api/mood", json={"mood": "tired"})
    _finish_days()
    sess_auto_tired = c.post(f"/api/subjects/{subject_id}/sessions/start", json={}).json()
    assert sess_auto_tired["mood"] == "tired"
    assert len(sess_auto_tired["questions"]) == 8

    # 5. Đặt count tùy biến (ví dụ count=7) với mood=hyped trên môn mới -> nhận 7 câu, mood là hyped
    subject_id_2 = _setup_subject_with_doc(c)
    sess_custom = c.post(
        f"/api/subjects/{subject_id_2}/sessions/start",
        json={"mood": "hyped", "count": 7},
    ).json()
    assert sess_custom["mood"] == "hyped"
    assert len(sess_custom["questions"]) == 7

    # 6. Khi có nhiều câu đến hạn đã trả lời (44 câu ở subject_id), số câu ôn bị giới hạn ở 8/12/16 theo mood
    with database.db_session(mode="immediate") as conn:
        conn.execute(
            "UPDATE questions SET repetitions = 1, last_result = 'correct', next_review_date = '2020-01-01' WHERE subject_id = ?",
            (subject_id,),
        )
    _finish_days()
    sess_due_tired = c.post(f"/api/subjects/{subject_id}/sessions/start", json={"mood": "tired", "count": 1}).json()
    assert sum(1 for q in sess_due_tired["questions"] if q["is_review"]) == 8

    _finish_days()
    sess_due_normal = c.post(f"/api/subjects/{subject_id}/sessions/start", json={"mood": "normal", "count": 1}).json()
    assert sum(1 for q in sess_due_normal["questions"] if q["is_review"]) == 12

    _finish_days()
    sess_due_hyped = c.post(f"/api/subjects/{subject_id}/sessions/start", json={"mood": "hyped", "count": 1}).json()
    assert sum(1 for q in sess_due_hyped["questions"] if q["is_review"]) == 16


# ---------------------------------------------------------------------------
# B6 — Report câu sai (C5) Tests
# ---------------------------------------------------------------------------

def test_question_report_success(client: TestClient):
    """POST /api/questions/{id}/report thành công với reason hợp lệ (wrong, unclear, offtopic)."""
    token = _create_user_and_token("user-report-1", "user_rep_1")
    c = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    subject_id = _setup_subject_with_doc(c)

    sess = c.post(f"/api/subjects/{subject_id}/sessions/start", json={"count": 3}).json()
    q = sess["questions"][0]
    q_id = q["id"]

    # Report reason="wrong"
    res = c.post(f"/api/questions/{q_id}/report", json={"reason": "wrong"})
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert data["question_id"] == q_id
    assert data["reported"] is True

    # Kiểm tra DB lưu đúng is_reported = 1 và report_reason
    with database.db_session() as conn:
        row = conn.execute("SELECT is_reported, report_reason FROM questions WHERE id = ?", (q_id,)).fetchone()
        assert row["is_reported"] == 1
        assert row["report_reason"] == "wrong"

    # Report lại với reason="unclear"
    res2 = c.post(f"/api/questions/{q_id}/report", json={"reason": "unclear"})
    assert res2.status_code == 200
    with database.db_session() as conn:
        row = conn.execute("SELECT report_reason FROM questions WHERE id = ?", (q_id,)).fetchone()
        assert row["report_reason"] == "unclear"


def test_question_report_not_found(client: TestClient):
    """Question không tồn tại trả 404 QUESTION_NOT_FOUND."""
    res = client.post("/api/questions/9999999/report", json={"reason": "wrong"})
    assert res.status_code == 404
    data = res.json()
    assert data["code"] == "QUESTION_NOT_FOUND"


def test_question_report_invalid_reason(client: TestClient):
    """Reason sai không thuộc wrong|unclear|offtopic -> 422."""
    token = _create_user_and_token("user-report-invalid", "user_rep_inv")
    c = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    subject_id = _setup_subject_with_doc(c)
    sess = c.post(f"/api/subjects/{subject_id}/sessions/start", json={"count": 1}).json()
    q_id = sess["questions"][0]["id"]

    res = c.post(f"/api/questions/{q_id}/report", json={"reason": "bad_quality"})
    assert res.status_code == 422


def test_reported_question_excluded_from_pool(client: TestClient):
    """
    Sau khi report, câu hỏi bị report KHÔNG BAO GIỜ xuất hiện lại trong:
    - GET /api/subjects/{id}/flashcards
    - POST /api/subjects/{id}/sessions/start (cả review lần sau)
    - GET /api/subjects/{id}/path (không tính vào total_questions hay due_review_count)
    """
    token = _create_user_and_token("user-report-exclude", "user_rep_ex")
    c = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    subject_id = _setup_subject_with_doc(c)

    # Sinh 3 câu hỏi
    sess = c.post(f"/api/subjects/{subject_id}/sessions/start", json={"count": 3}).json()
    questions = sess["questions"]
    assert len(questions) == 3

    target_q = questions[0]
    target_id = target_q["id"]
    remain_ids = {questions[1]["id"], questions[2]["id"]}

    # Kiểm tra flashcards trước khi report có cả 3 câu
    fc_before = c.get(f"/api/subjects/{subject_id}/flashcards").json()
    fc_before_ids = {q["id"] for q in fc_before}
    assert target_id in fc_before_ids

    # Path trước khi report
    path_before = c.get(f"/api/subjects/{subject_id}/path").json()
    assert path_before["total_questions"] == 3

    # REPORT câu target_id
    rep_res = c.post(f"/api/questions/{target_id}/report", json={"reason": "wrong"})
    assert rep_res.status_code == 200

    # 1. Kiểm tra flashcards sau khi report: target_id biến mất hoàn toàn
    fc_after = c.get(f"/api/subjects/{subject_id}/flashcards").json()
    fc_after_ids = {q["id"] for q in fc_after}
    assert target_id not in fc_after_ids
    assert remain_ids.issubset(fc_after_ids)

    # 2. Kiểm tra flashcards?only_due=true
    fc_due = c.get(f"/api/subjects/{subject_id}/flashcards?only_due=true").json()
    fc_due_ids = {q["id"] for q in fc_due}
    assert target_id not in fc_due_ids

    # 3. Kiểm tra path stats: total_questions giảm đi 1
    path_after = c.get(f"/api/subjects/{subject_id}/path").json()
    assert path_after["total_questions"] == 2

    # 4. Khi sinh session mới (kể cả fallback review), target_id không bao giờ được bốc lại
    # Đặt quota thật thấp để ép hệ thống chỉ lấy câu review
    with database.db_session() as conn:
        conn.execute("UPDATE user_settings SET daily_gen_limit = 0 WHERE user_id = 'user-report-exclude'")
        conn.execute("UPDATE daily_sessions SET status = 'completed' WHERE user_id = 'user-report-exclude' AND subject_id = ?", (subject_id,))

    sess_review = c.post(f"/api/subjects/{subject_id}/sessions/start", json={"count": 2, "again": True}).json()
    review_q_ids = {q["id"] for q in sess_review["questions"]}
    assert target_id not in review_q_ids


def test_question_report_user_isolation(client: TestClient):
    """User A không thể report câu hỏi của User B (404 QUESTION_NOT_FOUND)."""
    token_a = _create_user_and_token("user-rep-a", "user_rep_a")
    token_b = _create_user_and_token("user-rep-b", "user_rep_b")

    client_a = TestClient(app, headers={"Authorization": f"Bearer {token_a}"})
    client_b = TestClient(app, headers={"Authorization": f"Bearer {token_b}"})

    subj_a = _setup_subject_with_doc(client_a)
    sess_a = client_a.post(f"/api/subjects/{subj_a}/sessions/start", json={"count": 2}).json()
    q_a_id = sess_a["questions"][0]["id"]

    # User B cố report câu hỏi của User A
    res = client_b.post(f"/api/questions/{q_a_id}/report", json={"reason": "wrong"})
    assert res.status_code == 404
    assert res.json()["code"] == "QUESTION_NOT_FOUND"
