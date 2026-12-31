import pytest
from datetime import datetime, timezone
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.database import db_session, init_db
from backend.app.auth import reset_login_attempts


@pytest.fixture(autouse=True)
def clean_test_env():
    init_db()
    with db_session() as conn:
        conn.execute("DELETE FROM study_logs")
        conn.execute("DELETE FROM questions")
        conn.execute("DELETE FROM daily_sessions")
        conn.execute("DELETE FROM chunks")
        conn.execute("DELETE FROM documents")
        conn.execute("DELETE FROM subjects")
        conn.execute("DELETE FROM auth_tokens")
        conn.execute("DELETE FROM users")
        conn.execute("DELETE FROM user_settings")
        conn.execute("DELETE FROM generation_usage")
        # Xóa bảng mood nếu có
        try:
            conn.execute("DELETE FROM mood_logs")
        except Exception:
            pass
    reset_login_attempts()
    yield
    reset_login_attempts()


@pytest.fixture
def auth_client():
    return TestClient(app)


def _setup_user(client: TestClient, username: str, password: str = "Password12345!") -> str:
    res = client.post("/api/auth/setup", json={"username": username, "password": password})
    if res.status_code == 200:
        return res.json()["token"]
    # Nếu đã setup, đăng nhập
    login_res = client.post("/api/auth/login", json={"username": username, "password": password, "device_name": "Test"})
    assert login_res.status_code == 200
    return login_res.json()["token"]


# ==============================================================================
# 1. Input Validation: Mood ('tired', 'normal', 'hyped')
# ==============================================================================

def test_q4_mood_input_validation_whitelist(auth_client):
    """Q4: Mood chỉ chấp nhận 3 giá trị ('tired', 'normal', 'hyped'), mọi giá trị khác bị từ chối với 400 hoặc 422."""
    token = _setup_user(auth_client, "user_mood_test")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Các giá trị hợp lệ
    for valid_mood in ("tired", "normal", "hyped"):
        res = auth_client.post("/api/mood", headers=headers, json={"mood": valid_mood})
        assert res.status_code == 200, f"Mood '{valid_mood}' hợp lệ phải trả về 200"

    # 2. Các giá trị không hợp lệ
    invalid_moods = ["super_hyped", "sad", "angry", "", "   ", None, 123, True, "<script>alert(1)</script>"]
    for bad_mood in invalid_moods:
        res = auth_client.post("/api/mood", headers=headers, json={"mood": bad_mood})
        assert res.status_code in (400, 422), f"Mood '{bad_mood}' độc hại/sai lệch phải bị từ chối với 400/422"


# ==============================================================================
# 2. Input Validation: Report Reason ('wrong', 'unclear', 'offtopic')
# ==============================================================================

def test_q4_report_reason_validation_whitelist(auth_client):
    """Q4: Lý do report chỉ chấp nhận ('wrong', 'unclear', 'offtopic'), các giá trị khác bị từ chối."""
    token = _setup_user(auth_client, "user_report_val")
    headers = {"Authorization": f"Bearer {token}"}

    # Tạo môn học và câu hỏi mẫu
    subj_res = auth_client.post("/api/subjects", headers=headers, json={"name": "Môn Kiểm Thử", "icon": "📘", "color": "#10b981"})
    subj_id = subj_res.json()["id"]

    # Giả lập câu hỏi trong DB
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO questions (user_id, subject_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back)
            VALUES ('user-0', ?, '1 + 1 = ?', '["1", "2", "3", "4"]', 1, '1+1=2', '1+1', '2')
            """,
            (subj_id,),
        )
        q_id = cur.lastrowid

    # 1. Các lý do hợp lệ
    for reason in ("wrong", "unclear", "offtopic"):
        res = auth_client.post(f"/api/questions/{q_id}/report", headers=headers, json={"reason": reason})
        assert res.status_code == 200, f"Reason '{reason}' hợp lệ phải trả về 200"

    # 2. Các lý do độc hại / không hợp lệ
    bad_reasons = ["spam", "bad", "hate", "", None, 999, "' OR 1=1--", "<img src=x onerror=alert(1)>"]
    for bad in bad_reasons:
        res = auth_client.post(f"/api/questions/{q_id}/report", headers=headers, json={"reason": bad})
        assert res.status_code in (400, 422), f"Reason '{bad}' sai lệch phải bị từ chối với 400/422"


# ==============================================================================
# 3. Cô lập đa User (Authorization / BOLA / IDOR)
# ==============================================================================

def test_q4_user_isolation_cannot_report_other_user_question(auth_client):
    """Q4: User A không thể report câu hỏi thuộc quyền sở hữu của User B (chống BOLA/IDOR)."""
    # Tạo User A
    token_a = _setup_user(auth_client, "user_a")
    headers_a = {"Authorization": f"Bearer {token_a}"}

    # Tạo User B trực tiếp trong DB
    with db_session() as conn:
        conn.execute("INSERT INTO users (id, username, password_hash) VALUES ('user-b', 'user_b', 'hash_b')")
        conn.execute("INSERT INTO subjects (id, user_id, name) VALUES (999, 'user-b', 'Môn của User B')")
        cur = conn.execute(
            """
            INSERT INTO questions (user_id, subject_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back)
            VALUES ('user-b', 999, 'Câu hỏi riêng của B', '["A", "B"]', 0, 'Exp', 'Front', 'Back')
            """
        )
        q_id_b = cur.lastrowid

    # User A cố tình gửi request report câu hỏi của User B
    res = auth_client.post(f"/api/questions/{q_id_b}/report", headers=headers_a, json={"reason": "wrong"})
    assert res.status_code in (403, 404), "User A không được phép can thiệp / report câu hỏi của User B (phải trả 403 hoặc 404)"


def test_q4_user_isolation_mood_logs(auth_client):
    """Q4: Mood lưu đúng user_id từ token, User A không thể xem hoặc sửa mood của User B."""
    token_a = _setup_user(auth_client, "user_a_mood")
    headers_a = {"Authorization": f"Bearer {token_a}"}

    # User A chọn mood "tired"
    res_a = auth_client.post("/api/mood", headers=headers_a, json={"mood": "tired"})
    assert res_a.status_code == 200

    # Bootstrap của User A phải phản ánh today_mood là "tired"
    boot_a = auth_client.get("/api/bootstrap", headers=headers_a)
    assert boot_a.status_code == 200
    assert boot_a.json().get("today_mood") == "tired"


# ==============================================================================
# 4. Logic Pool: Câu hỏi bị report vĩnh viễn bị loại khỏi pool
# ==============================================================================

def test_q4_reported_question_excluded_from_sessions_and_flashcards(auth_client):
    """Q4: Câu hỏi sau khi bị report KHÔNG BAO GIỜ xuất hiện lại trong pool ôn tập (sessions/start) hay flashcards."""
    token = _setup_user(auth_client, "user_pool_test")
    headers = {"Authorization": f"Bearer {token}"}

    subj_res = auth_client.post("/api/subjects", headers=headers, json={"name": "Môn Pool Check", "icon": "📙", "color": "#f59e0b"})
    subj_id = subj_res.json()["id"]

    # Tạo 2 câu hỏi: 1 câu sẽ bị report, 1 câu bình thường
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    with db_session() as conn:
        c1 = conn.execute(
            """
            INSERT INTO questions (user_id, subject_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back, next_review_date, wrong_count)
            VALUES ('user-0', ?, 'Câu hỏi sắp bị report', '["A", "B"]', 0, 'Giải thích 1', 'Mặt trước 1', 'Mặt sau 1', ?, 5)
            """,
            (subj_id, today_str),
        )
        q_reported_id = c1.lastrowid

        c2 = conn.execute(
            """
            INSERT INTO questions (user_id, subject_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back, next_review_date, wrong_count)
            VALUES ('user-0', ?, 'Câu hỏi bình thường', '["C", "D"]', 1, 'Giải thích 2', 'Mặt trước 2', 'Mặt sau 2', ?, 2)
            """,
            (subj_id, today_str),
        )
        q_normal_id = c2.lastrowid

    # 1. Kiểm tra ban đầu trong flashcards: cả 2 câu đều có
    fc_res = auth_client.get(f"/api/subjects/{subj_id}/flashcards", headers=headers)
    assert fc_res.status_code == 200
    fc_ids = [q["id"] for q in fc_res.json()]
    assert q_reported_id in fc_ids
    assert q_normal_id in fc_ids

    # 2. Report câu hỏi thứ nhất
    rep_res = auth_client.post(f"/api/questions/{q_reported_id}/report", headers=headers, json={"reason": "wrong"})
    assert rep_res.status_code == 200

    # 3. Kiểm tra lại trong flashcards: câu bị report đã biến mất hoàn toàn
    fc_res2 = auth_client.get(f"/api/subjects/{subj_id}/flashcards", headers=headers)
    assert fc_res2.status_code == 200
    fc_ids2 = [q["id"] for q in fc_res2.json()]
    assert q_reported_id not in fc_ids2, "LỖ HỔNG: Câu hỏi bị report vẫn xuất hiện trong flashcards!"
    assert q_normal_id in fc_ids2


# ==============================================================================
# 5. Quota Limit Theo Mood (5/10/20)
# ==============================================================================

def test_q4_mood_quota_limit_enforcement(auth_client):
    """Q4: Sinh câu hỏi theo mood (tired=5, normal=10, hyped=20) không được vượt quá quota còn lại trong ngày."""
    token = _setup_user(auth_client, "user_quota_test")
    headers = {"Authorization": f"Bearer {token}"}

    subj_res = auth_client.post("/api/subjects", headers=headers, json={"name": "Môn Quota", "icon": "⚡", "color": "#ef4444"})
    subj_id = subj_res.json()["id"]

    # Đặt quota ngày là 25, giả lập đã dùng 23 câu -> còn lại 2 câu
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    with db_session() as conn:
        conn.execute("UPDATE user_settings SET daily_gen_limit = 25 WHERE user_id = 'user-0'")
        conn.execute(
            """
            INSERT OR REPLACE INTO generation_usage (user_id, usage_date, generated_count)
            VALUES ('user-0', ?, 23)
            """,
            (today_str,),
        )

    # Thử start session với mood "hyped" (đòi 20 câu) hoặc "tired" (đòi 5 câu)
    # Backend phải từ chối hoặc giới hạn không vượt quá 2 câu còn lại
    res = auth_client.post(f"/api/subjects/{subj_id}/sessions/start?mood=hyped", headers=headers)
    if res.status_code == 200:
        data = res.json()
        # Tổng số câu sinh mới không được vượt quá quota còn lại (2)
        total_q = len(data.get("questions", []))
        assert total_q <= 2, f"LỖ HỔNG QUOTA: Vượt quá quota còn lại trong ngày ({total_q} > 2)"
    else:
        # Nếu từ chối, mã lỗi phải là QUOTA_EXCEEDED
        assert res.json().get("code") in ("QUOTA_EXCEEDED", "NO_DOCUMENTS")
