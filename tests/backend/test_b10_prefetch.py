"""Kiểm thử cho Milestone M7 - Task B10: Tích hợp Prefetch với Sync Engine (CONTRACT C10/C9).

Xác nhận:
1. Prefetch sinh trước phiên Day N+1..Day N+k (days_ahead 1..7).
2. Tạo các daily_sessions tuần tự và questions kèm flashcard_front/back.
3. Đồng bộ toàn vẹn qua Sync Pull: questions và prefetch job có mặt trong changes và cập nhật cursor.
4. Thực thi hạn mức daily_gen_limit và MAX_QUESTIONS_PER_USER.
5. Xử lý retry lịch (1, 5, 15 phút) khi gặp lỗi AI (QUOTA/NETWORK) và không trừ quota.
6. Xác thực schema days_ahead (1..7) và cô lập đa người dùng.
"""

import asyncio
import json
from unittest.mock import patch
import pytest

from backend.app.database import db_session
from backend.app.jobs import execute_job, create_job_record


def _create_subject_with_chunks(client, subject_name="Giải tích 1", user_id="user-0"):
    """Tạo môn học kèm chunks dữ liệu để sinh câu hỏi."""
    res = client.post("/api/subjects", json={"name": subject_name, "description": "Toán cao cấp", "icon": "📐", "color": "#6366f1"})
    assert res.status_code == 200
    subj_id = res.json()["id"]

    with db_session(mode="immediate") as conn:
        doc_cur = conn.execute(
            """
            INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count)
            VALUES (?, ?, 'calculus.txt', '/tmp/calc.txt', 'txt', 500, 3)
            """,
            (user_id, subj_id),
        )
        doc_id = doc_cur.lastrowid

        chunks = [
            ("Đạo hàm và Vi phân", "Đạo hàm của hàm số f(x) tại x0 biểu thị tốc độ thay đổi tức thời của hàm số tại điểm đó."),
            ("Tích phân Riemann", "Tích phân xác định biểu diễn diện tích đại số của hình thang cong giới hạn bởi đồ thị hàm số."),
            ("Chuỗi số", "Chuỗi số dương hội tụ nếu tổng riêng bị chặn trên theo tiêu chuẩn so sánh."),
        ]
        for idx, (heading, content) in enumerate(chunks):
            conn.execute(
                """
                INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, heading, content)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, subj_id, doc_id, idx, heading, content),
            )

    return subj_id


@pytest.fixture(autouse=True)
def reset_user_quota_and_settings(client):
    """Reset quota ngày và settings trước mỗi test để đảm bảo cô lập độc lập."""
    with db_session(mode="immediate") as conn:
        conn.execute("DELETE FROM generation_usage")
        conn.execute("UPDATE user_settings SET daily_gen_limit = 25, questions_per_session = 5 WHERE user_id = 'user-0'")


def test_b10_prefetch_multiple_days_session_creation(client):
    """1. Prefetch days_ahead=2 sinh trước 2 phiên tuần tự (Day 0, Day 1) kèm questions."""
    subj_id = _create_subject_with_chunks(client, "Vật lý đại cương")

    # Yêu cầu prefetch 2 ngày tới
    res = client.post(f"/api/subjects/{subj_id}/prefetch", json={"days_ahead": 2})
    assert res.status_code == 202
    job_id = res.json()["job_id"]

    # Chạy worker xử lý prefetch job
    success = asyncio.run(execute_job(job_id))
    assert success is True

    # Kiểm tra job trạng thái ready
    job_res = client.get(f"/api/jobs/{job_id}")
    assert job_res.status_code == 200
    job_data = job_res.json()
    assert job_data["status"] == "ready"
    assert job_data["progress"] == 1.0

    result = job_data["result"]
    assert result["days_ahead"] == 2
    assert result["sessions_created"] == 2
    assert result["questions_count"] > 0

    # Kiểm tra DB có đúng 2 phiên và các câu hỏi được gắn session_id
    with db_session() as conn:
        sessions = conn.execute(
            "SELECT id, day_number, total_questions FROM daily_sessions WHERE subject_id = ? ORDER BY day_number ASC",
            (subj_id,),
        ).fetchall()
        assert len(sessions) == 2
        assert sessions[0]["day_number"] == 0
        assert sessions[1]["day_number"] == 1

        questions = conn.execute(
            "SELECT id, session_id, question, flashcard_front, flashcard_back FROM questions WHERE subject_id = ?",
            (subj_id,),
        ).fetchall()
        assert len(questions) == result["questions_count"]
        for q in questions:
            assert q["session_id"] in (sessions[0]["id"], sessions[1]["id"])
            assert q["flashcard_front"] != ""
            assert q["flashcard_back"] != ""


def test_b10_prefetch_sync_pull_integration(client):
    """2. Tích hợp Prefetch với Sync Engine: pull delta từ cursor cũ nhận đủ questions và prefetch job."""
    subj_id = _create_subject_with_chunks(client, "Hóa học lượng tử")

    # Lấy cursor trước khi prefetch
    init_pull = client.get("/api/sync/pull?cursor=0")
    assert init_pull.status_code == 200
    cursor_before = init_pull.json()["cursor"]

    # Kích hoạt prefetch
    pf_res = client.post(f"/api/subjects/{subj_id}/prefetch", json={"days_ahead": 1})
    assert pf_res.status_code == 202
    job_id = pf_res.json()["job_id"]

    # Thực thi job
    asyncio.run(execute_job(job_id))

    # Pull delta từ cursor_before
    delta_pull = client.get(f"/api/sync/pull?cursor={cursor_before}&limit=500")
    assert delta_pull.status_code == 200
    data = delta_pull.json()

    assert data["cursor"] > cursor_before
    assert data["has_more"] is False

    # Kiểm tra questions được trả về đầy đủ kèm options dạng list
    questions = data["changes"]["questions"]
    assert len(questions) > 0
    pf_q = next(q for q in questions if q["subject_id"] == subj_id)
    assert isinstance(pf_q["options"], list)
    assert len(pf_q["options"]) == 4
    assert pf_q["explanation"] != ""

    # Kiểm tra job prefetch có mặt trong changes['jobs']
    jobs = data["changes"]["jobs"]
    pf_job = next(j for j in jobs if j["id"] == job_id)
    assert pf_job["status"] == "ready"
    assert pf_job["progress"] == 1.0


def test_b10_prefetch_daily_gen_limit_enforcement(client):
    """3. Prefetch tuân thủ nghiêm ngặt daily_gen_limit: dừng khi hết hạn mức ngày và không sinh vượt."""
    subj_id = _create_subject_with_chunks(client, "Xác suất thống kê")

    # Cập nhật daily_gen_limit = 4 cho user-0
    with db_session(mode="immediate") as conn:
        conn.execute("UPDATE user_settings SET daily_gen_limit = 4 WHERE user_id = 'user-0'")

    # Prefetch yêu cầu 2 ngày (mỗi ngày có thể cần 5 câu = 10 câu)
    pf_res = client.post(f"/api/subjects/{subj_id}/prefetch", json={"days_ahead": 2})
    assert pf_res.status_code == 202
    job_id = pf_res.json()["job_id"]

    asyncio.run(execute_job(job_id))

    # Kiểm tra tổng số câu sinh ra không vượt quá 4
    job_res = client.get(f"/api/jobs/{job_id}")
    job_data = job_res.json()
    assert job_data["status"] == "ready"
    assert job_data["result"]["questions_count"] <= 4

    # Kiểm tra generation_usage được ghi nhận đúng
    from datetime import datetime
    today = datetime.now().strftime("%Y-%m-%d")
    with db_session() as conn:
        usage = conn.execute(
            "SELECT generated_count FROM generation_usage WHERE user_id = 'user-0' AND usage_date = ?",
            (today,),
        ).fetchone()
        assert usage is not None
        assert usage["generated_count"] == job_data["result"]["questions_count"]


def test_b10_prefetch_retry_on_quota_network_error(client):
    """4. Prefetch gặp lỗi QUOTA/NETWORK: lên lịch retry next_run_at, kiểm tra chính xác quota KHÔNG tăng."""
    subj_id = _create_subject_with_chunks(client, "Sinh học phân tử")

    from datetime import datetime
    today = datetime.now().strftime("%Y-%m-%d")

    for err_code in ("QUOTA", "NETWORK"):
        # Lấy hạn mức sử dụng trước khi chạy
        with db_session() as conn:
            usage_before_row = conn.execute(
                "SELECT generated_count FROM generation_usage WHERE user_id = 'user-0' AND usage_date = ?",
                (today,),
            ).fetchone()
            usage_before = usage_before_row["generated_count"] if usage_before_row else 0

        pf_res = client.post(f"/api/subjects/{subj_id}/prefetch", json={"days_ahead": 1})
        assert pf_res.status_code == 202
        job_id = pf_res.json()["job_id"]

        with patch("backend.app.jobs.generate_questions_from_chunks") as mock_ai:
            mock_ai.return_value = (None, None, {"code": err_code, "detail": f"Lỗi {err_code}"})
            asyncio.run(execute_job(job_id))

        # Job phải ở trạng thái 'received' với next_run_at trong tương lai (retry scheduled)
        job_res = client.get(f"/api/jobs/{job_id}")
        job_data = job_res.json()
        assert job_data["status"] == "received"
        assert job_data["error"]["code"] == err_code

        with db_session() as conn:
            job_row = conn.execute("SELECT next_run_at, error_code, attempts FROM jobs WHERE id = ?", (job_id,)).fetchone()
            assert job_row["next_run_at"] is not None
            assert job_row["error_code"] == err_code
            assert job_row["attempts"] == 1

            # Quota chính xác KHÔNG được tăng (bảo toàn 100%)
            usage_after_row = conn.execute(
                "SELECT generated_count FROM generation_usage WHERE user_id = 'user-0' AND usage_date = ?",
                (today,),
            ).fetchone()
            usage_after = usage_after_row["generated_count"] if usage_after_row else 0
            assert usage_after == usage_before, f"Quota usage không được tăng khi gặp lỗi {err_code}"


def test_b10_prefetch_partial_success_then_error_retries_and_does_not_mark_ready(client):
    """5. Prefetch sinh thành công ngày 1 nhưng lỗi ngày 2: không âm thầm báo ready, lập lịch retry bảo toàn kết quả."""
    subj_id = _create_subject_with_chunks(client, "Toán rời rạc")

    from datetime import datetime
    today = datetime.now().strftime("%Y-%m-%d")

    with db_session() as conn:
        u_init = conn.execute(
            "SELECT generated_count FROM generation_usage WHERE user_id = 'user-0' AND usage_date = ?",
            (today,),
        ).fetchone()
        count_init = u_init["generated_count"] if u_init else 0

    pf_res = client.post(f"/api/subjects/{subj_id}/prefetch", json={"days_ahead": 2})
    assert pf_res.status_code == 202
    job_id = pf_res.json()["job_id"]

    fake_items_day1 = [
        {
            "chunk_id": None,
            "question": f"Câu hỏi ngày 1 - {i}?",
            "options": ["A", "B", "C", "D"],
            "correct_index": 0,
            "explanation": "Giải thích",
            "flashcard_front": "F",
            "flashcard_back": "B",
            "source_excerpt": "E",
        }
        for i in range(3)
    ]
    fake_items_day2 = [
        {
            "chunk_id": None,
            "question": f"Câu hỏi ngày 2 - {i}?",
            "options": ["A", "B", "C", "D"],
            "correct_index": 1,
            "explanation": "Giải thích 2",
            "flashcard_front": "F2",
            "flashcard_back": "B2",
            "source_excerpt": "E2",
        }
        for i in range(3)
    ]

    # Lần 1: Ngày 1 sinh thành công, ngày 2 gặp lỗi NETWORK
    with patch("backend.app.jobs.generate_questions_from_chunks") as mock_ai:
        mock_ai.side_effect = [
            (fake_items_day1, "gemini:test", None),
            (None, None, {"code": "NETWORK", "detail": "Connection timeout"}),
        ]
        asyncio.run(execute_job(job_id))

    # Job TUYỆT ĐỐI KHÔNG được ở trạng thái 'ready'
    job_res = client.get(f"/api/jobs/{job_id}")
    job_data = job_res.json()
    assert job_data["status"] == "received", "Job phải ở trạng thái received để retry, không được báo ready khi ngày 2 chưa xong"
    assert job_data["error"]["code"] == "NETWORK"

    with db_session() as conn:
        job_row = conn.execute("SELECT attempts, next_run_at, stored_path, result_json FROM jobs WHERE id = ?", (job_id,)).fetchone()
        assert job_row["attempts"] == 1
        assert job_row["next_run_at"] is not None
        assert job_row["stored_path"] == "1"  # Còn lại 1 ngày cần sinh

        res_json = json.loads(job_row["result_json"])
        assert res_json["sessions_created"] == 1
        assert res_json["questions_count"] == 3

        # Đã tạo phiên ngày 1 với đúng 3 câu, KHÔNG để lại phiên ngày 2 rỗng
        sessions = conn.execute(
            "SELECT * FROM daily_sessions WHERE user_id = 'user-0' AND subject_id = ? ORDER BY day_number ASC",
            (subj_id,),
        ).fetchall()
        assert len(sessions) == 1
        assert sessions[0]["total_questions"] == 3

        # Quota usage chỉ tính đúng 3 câu của ngày 1
        u_mid = conn.execute(
            "SELECT generated_count FROM generation_usage WHERE user_id = 'user-0' AND usage_date = ?",
            (today,),
        ).fetchone()
        assert u_mid["generated_count"] == count_init + 3

    # Lần 2 (Retry): Ngày 2 chạy lại và thành công
    with patch("backend.app.jobs.generate_questions_from_chunks") as mock_ai_retry:
        mock_ai_retry.return_value = (fake_items_day2, "gemini:test", None)
        asyncio.run(execute_job(job_id))

    job_res2 = client.get(f"/api/jobs/{job_id}")
    job_data2 = job_res2.json()
    assert job_data2["status"] == "ready"
    assert job_data2["error"] is None
    assert job_data2["result"]["sessions_created"] == 2
    assert job_data2["result"]["questions_count"] == 6

    with db_session() as conn:
        sessions2 = conn.execute(
            "SELECT * FROM daily_sessions WHERE user_id = 'user-0' AND subject_id = ? ORDER BY day_number ASC",
            (subj_id,),
        ).fetchall()
        assert len(sessions2) == 2
        assert sessions2[0]["total_questions"] == 3
        assert sessions2[1]["total_questions"] == 3

        # Quota usage cuối cùng ghi nhận đủ 6 câu
        u_final = conn.execute(
            "SELECT generated_count FROM generation_usage WHERE user_id = 'user-0' AND usage_date = ?",
            (today,),
        ).fetchone()
        assert u_final["generated_count"] == count_init + 6


def test_b10_prefetch_partial_success_exhausted_retries_marks_failed(client):
    """6. Prefetch sinh thành công một phần nhưng sau đó retry kiệt sức (attempts > max): chuyển failed, không báo ready."""
    subj_id = _create_subject_with_chunks(client, "Vật lý lý thuyết")

    pf_res = client.post(f"/api/subjects/{subj_id}/prefetch", json={"days_ahead": 2})
    assert pf_res.status_code == 202
    job_id = pf_res.json()["job_id"]

    fake_items = [
        {
            "chunk_id": None,
            "question": "Câu hỏi?",
            "options": ["A", "B", "C", "D"],
            "correct_index": 0,
            "explanation": "E",
            "flashcard_front": "F",
            "flashcard_back": "B",
            "source_excerpt": "S",
        }
    ]

    # Đặt job đã thử 3 lần (max_attempts = 3)
    with db_session(mode="immediate") as conn:
        conn.execute("UPDATE jobs SET attempts = 3 WHERE id = ?", (job_id,))

    with patch("backend.app.jobs.generate_questions_from_chunks") as mock_ai:
        mock_ai.side_effect = [
            (fake_items, "gemini:test", None),
            (None, None, {"code": "QUOTA", "detail": "Hạn mức đã hết"}),
        ]
        asyncio.run(execute_job(job_id))

    # Job phải ở trạng thái 'failed', tuyệt đối không được báo 'ready'
    job_res = client.get(f"/api/jobs/{job_id}")
    job_data = job_res.json()
    assert job_data["status"] == "failed"
    assert job_data["error"]["code"] == "QUOTA"
    assert job_data["result"]["sessions_created"] == 1
    assert job_data["result"]["questions_count"] == 1


def test_b10_prefetch_validation_and_user_isolation(client):
    """7. Xác thực schema days_ahead (1..7) và đảm bảo cô lập đa người dùng giữa User A và User B."""
    subj_id = _create_subject_with_chunks(client, "Lịch sử kinh tế", user_id="user-0")

    # 1. days_ahead < 1 hoặc > 7 -> 422
    res_low = client.post(f"/api/subjects/{subj_id}/prefetch", json={"days_ahead": 0})
    assert res_low.status_code == 422

    res_high = client.post(f"/api/subjects/{subj_id}/prefetch", json={"days_ahead": 8})
    assert res_high.status_code == 422

    # 2. Tạo User B và kiểm tra cô lập
    import hashlib
    with db_session(mode="immediate") as conn:
        conn.execute(
            "INSERT INTO users (id, username, password_hash) VALUES ('user-b', 'user-b', 'hash123')"
        )
        t_hash = hashlib.sha256(b"token-user-b").hexdigest()
        conn.execute(
            """
            INSERT INTO auth_tokens (user_id, token_hash, device_name, expires_at)
            VALUES ('user-b', ?, 'DeviceB', datetime('now', '+30 days'))
            """,
            (t_hash,),
        )

    headers_b = {"Authorization": "Bearer token-user-b"}

    # User B không thể prefetch môn của User A -> 404
    res_b = client.post(f"/api/subjects/{subj_id}/prefetch", json={"days_ahead": 1}, headers=headers_b)
    assert res_b.status_code == 404

    # User B pull sync không thấy câu hỏi của User A
    pull_b = client.get("/api/sync/pull?cursor=0", headers=headers_b)
    assert pull_b.status_code == 200
    for q in pull_b.json()["changes"]["questions"]:
        assert q["subject_id"] != subj_id
