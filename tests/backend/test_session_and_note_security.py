"""Kiểm thử an ninh đa người dùng: Xác thực session_id khi nộp đáp án và quyền sở hữu môn/câu hỏi khi tạo note."""
import uuid
import pytest
from fastapi.testclient import TestClient

from backend.app.auth import generate_token, hash_token, hash_password, get_token_expiration
from backend.app.database import db_session, init_db
from backend.app.main import app


def _create_user(user_id: str, username: str) -> str:
    """Tạo user mới và trả về bearer token."""
    init_db()
    with db_session() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO users (id, username, password_hash, created_at)
            VALUES (?, ?, ?, datetime('now'))
            """,
            (user_id, username, hash_password("SecretPass12345!")),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO user_settings (user_id, daily_gen_limit, questions_per_session)
            VALUES (?, 25, 10)
            """,
            (user_id,),
        )
        token = generate_token()
        token_hash_val = hash_token(token)
        token_id = str(uuid.uuid4())
        expires_at = get_token_expiration()

        conn.execute(
            """
            INSERT INTO auth_tokens (id, user_id, token_hash, device_name, created_at, expires_at, revoked)
            VALUES (?, ?, ?, 'Security Test Client', datetime('now'), ?, 0)
            """,
            (token_id, user_id, token_hash_val, expires_at),
        )
        return token


@pytest.fixture
def user1_headers():
    token = _create_user("user-test-1", "alice_sec")
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def user2_headers():
    token = _create_user("user-test-2", "bob_sec")
    return {"Authorization": f"Bearer {token}"}


def test_answer_session_user_isolation(user1_headers, user2_headers):
    """Khi nộp đáp án, session_id phải thuộc đúng user và đúng môn; không được phép cập nhật phiên của người khác."""
    with TestClient(app) as client:
        # 1. User 1 tạo môn 1 và session 1
        res = client.post("/api/subjects", headers=user1_headers, json={"name": "Alice Math", "icon": "📐"})
        assert res.status_code == 200
        u1_subj_id = res.json()["id"]

        with db_session() as conn:
            cur_sess = conn.execute(
                """
                INSERT INTO daily_sessions (user_id, subject_id, day_number, session_date, total_questions, completed_questions, correct_count, status)
                VALUES ('user-test-1', ?, 1, '2026-11-20', 10, 0, 0, 'active')
                """,
                (u1_subj_id,),
            )
            u1_session_id = cur_sess.lastrowid

            cur_q1 = conn.execute(
                """
                INSERT INTO questions (user_id, subject_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back)
                VALUES ('user-test-1', ?, '1+1=?', '["1","2"]', 1, '1+1=2', '1+1', '2')
                """,
                (u1_subj_id,),
            )
            u1_question_id = cur_q1.lastrowid

        # 2. User 2 tạo môn 2 và câu hỏi 2
        res2 = client.post("/api/subjects", headers=user2_headers, json={"name": "Bob History", "icon": "🏛️"})
        assert res2.status_code == 200
        u2_subj_id = res2.json()["id"]

        with db_session() as conn:
            cur_q2 = conn.execute(
                """
                INSERT INTO questions (user_id, subject_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back)
                VALUES ('user-test-2', ?, 'Năm 1945 là năm gì?', '["A","B"]', 0, 'Giải thích', '1945', 'CM T8')
                """,
                (u2_subj_id,),
            )
            u2_question_id = cur_q2.lastrowid

        # 3. User 2 cố tình nộp đáp án cho câu hỏi của mình nhưng truyền session_id của User 1
        res_cross = client.post(
            f"/api/questions/{u2_question_id}/answer",
            headers=user2_headers,
            json={"mode": "quiz", "selected_index": 0, "session_id": u1_session_id},
        )
        assert res_cross.status_code == 404
        assert res_cross.json().get("code") == "SESSION_NOT_FOUND"

        # Đảm bảo session của User 1 KHÔNG hề bị thay đổi
        with db_session() as conn:
            u1_sess_db = conn.execute("SELECT * FROM daily_sessions WHERE id = ?", (u1_session_id,)).fetchone()
            assert u1_sess_db["completed_questions"] == 0
            assert u1_sess_db["correct_count"] == 0

        # 4. User 1 nộp đáp án nhưng dùng session thuộc một môn khác của chính User 1
        res3 = client.post("/api/subjects", headers=user1_headers, json={"name": "Alice Physics", "icon": "⚛️"})
        u1_subj2_id = res3.json()["id"]
        with db_session() as conn:
            cur_sess2 = conn.execute(
                """
                INSERT INTO daily_sessions (user_id, subject_id, day_number, session_date, total_questions, completed_questions, correct_count, status)
                VALUES ('user-test-1', ?, 1, '2026-11-20', 10, 0, 0, 'active')
                """,
                (u1_subj2_id,),
            )
            u1_session2_id = cur_sess2.lastrowid

        # Q1 thuộc subj 1, nhưng nộp kèm session của subj 2
        res_mismatch = client.post(
            f"/api/questions/{u1_question_id}/answer",
            headers=user1_headers,
            json={"mode": "quiz", "selected_index": 1, "session_id": u1_session2_id},
        )
        assert res_mismatch.status_code == 404
        assert res_mismatch.json().get("code") == "SESSION_NOT_FOUND"

        # 5. User 1 nộp đáp án đúng session của môn 1 -> Thành công
        res_valid = client.post(
            f"/api/questions/{u1_question_id}/answer",
            headers=user1_headers,
            json={"mode": "quiz", "selected_index": 1, "session_id": u1_session_id},
        )
        assert res_valid.status_code == 200
        assert res_valid.json()["is_correct"] is True

        with db_session() as conn:
            u1_sess_after = conn.execute("SELECT * FROM daily_sessions WHERE id = ?", (u1_session_id,)).fetchone()
            assert u1_sess_after["completed_questions"] == 1
            assert u1_sess_after["correct_count"] == 1


def test_note_creation_subject_and_question_isolation(user1_headers, user2_headers):
    """Trước khi tạo note, hệ thống phải xác minh môn và source_question_id thuộc user gọi."""
    with TestClient(app) as client:
        # User 1 tạo môn 1 và câu hỏi 1
        res1 = client.post("/api/subjects", headers=user1_headers, json={"name": "U1 Subject", "icon": "📘"})
        u1_subj_id = res1.json()["id"]

        with db_session() as conn:
            cur_q1 = conn.execute(
                """
                INSERT INTO questions (user_id, subject_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back)
                VALUES ('user-test-1', ?, 'Q1?', '["A"]', 0, 'Exp1', 'F1', 'B1')
                """,
                (u1_subj_id,),
            )
            u1_q_id = cur_q1.lastrowid

        # User 2 tạo môn 2
        res2 = client.post("/api/subjects", headers=user2_headers, json={"name": "U2 Subject", "icon": "📙"})
        u2_subj_id = res2.json()["id"]

        # Kịch bản 1: User 2 cố gắng tạo note trên môn của User 1
        res_cross_subj = client.post(
            "/api/notes",
            headers=user2_headers,
            json={
                "subject_id": u1_subj_id,
                "title": "Hacking Alice Note",
                "content_md": "Attempt to create note in alice subject",
            },
        )
        assert res_cross_subj.status_code == 404
        assert res_cross_subj.json().get("code") == "SUBJECT_NOT_FOUND"

        # Kịch bản 2: User 2 tạo note trên môn của mình nhưng gán source_question_id của User 1
        res_cross_q = client.post(
            "/api/notes",
            headers=user2_headers,
            json={
                "subject_id": u2_subj_id,
                "title": "Bob Note referencing Alice Question",
                "content_md": "Stealing question reference",
                "source_question_id": u1_q_id,
            },
        )
        assert res_cross_q.status_code == 404
        assert res_cross_q.json().get("code") == "QUESTION_NOT_FOUND"

        # Kịch bản 3: User 2 tạo note hợp lệ trên môn của mình không kèm câu hỏi
        res_valid = client.post(
            "/api/notes",
            headers=user2_headers,
            json={
                "subject_id": u2_subj_id,
                "title": "Bob Valid Note",
                "content_md": "Valid content for Bob",
            },
        )
        assert res_valid.status_code == 200
        assert res_valid.json()["title"] == "Bob Valid Note"

        # Kịch bản 4: User 1 tạo note hợp lệ đính kèm câu hỏi của chính mình
        res_u1_valid = client.post(
            "/api/notes",
            headers=user1_headers,
            json={
                "subject_id": u1_subj_id,
                "title": "Alice Note with Question",
                "content_md": "Self referenced question",
                "source_question_id": u1_q_id,
            },
        )
        assert res_u1_valid.status_code == 200
        assert res_u1_valid.json()["source_question_id"] == u1_q_id
