import asyncio
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import uuid
import pytest
from fastapi.testclient import TestClient

from backend.app.ai_service import AIServiceError
from backend.app.cleanup import run_cleanup
from backend.app.config import MAX_QUESTIONS_PER_USER
from backend.app.database import db_session
from backend.app.jobs import (
    execute_job,
    get_job_by_id,
    get_jobs,
    process_next_job,
    recover_unfinished_jobs,
    set_retry_delays_for_test,
    reset_retry_delays,
)
from backend.app.main import app

from material import material


@pytest.fixture(autouse=True)
def cleanup_m6_test_data():
    yield
    with db_session(mode="immediate") as conn:
        conn.execute("DELETE FROM subjects WHERE user_id = 'user-0'")
        conn.execute("DELETE FROM jobs WHERE user_id = 'user-0'")


def _create_subject(client: TestClient, name: str = "Toán rời rạc") -> int:
    res = client.post("/api/subjects", json={"name": name, "color": "#6366f1", "icon": "📘"})
    assert res.status_code == 200, res.text
    return res.json()["id"]


def test_upload_async_returns_202_and_creates_job(client):
    """POST /uploads trả về 202 Accepted {job_id, status: 'received'} theo CONTRACT C10."""
    subj_id = _create_subject(client, "Cấu trúc dữ liệu")
    content = b"Bai giang ve Danh sach lien ket don, ngan xep Stack va hang doi Queue."
    sha256_hash = hashlib.sha256(content).hexdigest()
    upload_id = str(uuid.uuid4())

    res = client.post(
        "/api/uploads",
        files={"file": ("danh_sach.txt", content, "text/plain")},
        data={"subject_id": subj_id, "upload_id": upload_id, "sha256": sha256_hash},
    )
    assert res.status_code == 202, res.text
    data = res.json()
    assert "job_id" in data
    assert data["status"] == "received"
    job_id = data["job_id"]

    # Kiểm tra GET /jobs/{id}
    job_res = client.get(f"/api/jobs/{job_id}")
    assert job_res.status_code == 200
    job_data = job_res.json()
    assert job_data["id"] == job_id
    assert job_data["type"] == "upload"
    assert job_data["status"] == "received"
    assert job_data["progress"] == 0.0
    assert job_data["error"] is None


@pytest.mark.anyio
async def test_worker_processes_job_to_ready(client):
    """Worker xử lý job từ received -> parsing -> generating -> ready."""
    subj_id = _create_subject(client, "Mạng máy tính")
    content = material().read_bytes()  # long enough for the rule generator, which works when AI is off
    sha256_hash = hashlib.sha256(content).hexdigest()
    upload_id = str(uuid.uuid4())

    res = client.post(
        "/uploads",
        files={"file": ("mang_osi.txt", content, "text/plain")},
        data={"subject_id": subj_id, "upload_id": upload_id, "sha256": sha256_hash},
    )
    assert res.status_code == 202
    job_id = res.json()["job_id"]

    # Xử lý job qua execute_job
    handled = await execute_job(job_id)
    assert handled is True

    # Kiểm tra trạng thái ready
    job_res = client.get(f"/jobs/{job_id}")
    assert job_res.status_code == 200
    job_data = job_res.json()
    assert job_data["status"] == "ready"
    assert job_data["progress"] == 1.0
    assert job_data["error"] is None
    assert job_data["result"] is not None
    assert job_data["result"]["filename"] == "mang_osi.txt"
    assert job_data["result"]["chunk_count"] > 0
    assert job_data["result"]["questions_count"] > 0

    # Kiểm tra document và questions được lưu thật trong DB
    with db_session() as conn:
        doc = conn.execute("SELECT * FROM documents WHERE id = ?", (job_data["result"]["document_id"],)).fetchone()
        assert doc is not None
        assert doc["subject_id"] == subj_id

        q_count = conn.execute("SELECT COUNT(*) FROM questions WHERE subject_id = ?", (subj_id,)).fetchone()[0]
        assert q_count > 0


def test_idempotency_same_upload_id_and_sha256(client):
    """Cùng upload_id hoặc cùng sha256 trong cùng môn -> trả job cũ (idempotent), không tạo trùng."""
    subj_id = _create_subject(client, "Hệ điều hành")
    content = b"Khai niem Process, Thread, Mutex va Deadlock trong he dieu hanh Linux."
    sha256_hash = hashlib.sha256(content).hexdigest()
    upload_id = str(uuid.uuid4())

    # Gửi lần 1
    res1 = client.post(
        "/api/uploads",
        files={"file": ("os.txt", content, "text/plain")},
        data={"subject_id": subj_id, "upload_id": upload_id, "sha256": sha256_hash},
    )
    assert res1.status_code == 202
    job_id_1 = res1.json()["job_id"]

    # Gửi lần 2: cùng upload_id và sha256
    res2 = client.post(
        "/api/uploads",
        files={"file": ("os.txt", content, "text/plain")},
        data={"subject_id": subj_id, "upload_id": upload_id, "sha256": sha256_hash},
    )
    assert res2.status_code == 202
    assert res2.json()["job_id"] == job_id_1

    # Gửi lần 3: upload_id mới nhưng sha256 cũ trong cùng môn
    res3 = client.post(
        "/api/uploads",
        files={"file": ("os_copy.txt", content, "text/plain")},
        data={"subject_id": subj_id, "upload_id": str(uuid.uuid4()), "sha256": sha256_hash},
    )
    assert res3.status_code == 202
    assert res3.json()["job_id"] == job_id_1

    # Kiểm tra trong DB chỉ có đúng 1 job
    with db_session() as conn:
        job_rows = conn.execute("SELECT COUNT(*) FROM jobs WHERE subject_id = ?", (subj_id,)).fetchone()[0]
        assert job_rows == 1


@pytest.mark.anyio
async def test_job_recovery_after_restart(client):
    """Tự động khôi phục job dở dang sau khi restart server (parsing/generating về received)."""
    subj_id = _create_subject(client, "Cơ sở dữ liệu")
    content = b"Kien truc Relational Database va chuan hoa du lieu 1NF, 2NF, 3NF, BCNF."
    sha256_hash = hashlib.sha256(content).hexdigest()
    upload_id = str(uuid.uuid4())

    res = client.post(
        "/api/uploads",
        files={"file": ("db.txt", content, "text/plain")},
        data={"subject_id": subj_id, "upload_id": upload_id, "sha256": sha256_hash},
    )
    job_id = res.json()["job_id"]

    # Mô phỏng server bị crash/kill giữa lúc generating
    with db_session(mode="immediate") as conn:
        conn.execute(
            "UPDATE jobs SET status = 'generating', progress = 0.5 WHERE id = ?",
            (job_id,),
        )

    # Giả lập server khởi động lại và gọi recover_unfinished_jobs()
    recovered = recover_unfinished_jobs()
    assert recovered >= 1

    # Kiểm tra trạng thái đã quay về 'received'
    job_data = get_job_by_id(job_id, "user-0")
    assert job_data["status"] == "received"

    # Worker tiếp tục chạy và hoàn tất job
    await execute_job(job_id)
    job_finished = get_job_by_id(job_id, "user-0")
    assert job_finished["status"] == "ready"
    assert job_finished["progress"] == 1.0


@pytest.mark.anyio
async def test_retry_temporary_error_quota_and_network(client, monkeypatch):
    """Lỗi tạm thời (QUOTA/NETWORK) thử lại theo lịch 1, 5, 15m; tôn trọng next_run_at; quota không trừ; thử lại hết thì failed."""
    subj_id = _create_subject(client, "Trí tuệ nhân tạo")
    content = b"Thuat toan tim kiem A* va Heuristic trong Khong gian trang thai."
    sha256_hash = hashlib.sha256(content).hexdigest()
    upload_id = str(uuid.uuid4())

    res = client.post(
        "/api/uploads",
        files={"file": ("ai.txt", content, "text/plain")},
        data={"subject_id": subj_id, "upload_id": upload_id, "sha256": sha256_hash},
    )
    job_id = res.json()["job_id"]

    # Đặt delay retry cực ngắn cho bài test: 1s, 2s, 3s
    set_retry_delays_for_test([1, 2, 3])

    current_error = {"code": "QUOTA", "detail": "Hạn mức gọi Gemini API đã hết (429)."}

    async def mock_generate_quota_error(*args, **kwargs):
        return [], "none", current_error

    monkeypatch.setattr("backend.app.jobs.generate_questions_from_chunks", mock_generate_quota_error)

    with db_session() as conn:
        usage_before_row = conn.execute("SELECT generated_count FROM generation_usage WHERE user_id = 'user-0'").fetchone()
        usage_before = usage_before_row[0] if usage_before_row else 0

    # Lần 1: Chạy thử -> lên attempts = 1, status về received kèm next_run_at trong tương lai
    await execute_job(job_id)
    with db_session() as conn:
        j1 = conn.execute("SELECT attempts, status, next_run_at, error_code FROM jobs WHERE id = ?", (job_id,)).fetchone()
        assert j1["attempts"] == 1
        assert j1["status"] == "received"
        assert j1["error_code"] == "QUOTA"
        assert j1["next_run_at"] is not None

        # Quota ngày không bị trừ (usage không tăng)
        usage_after_row = conn.execute("SELECT generated_count FROM generation_usage WHERE user_id = 'user-0'").fetchone()
        usage_after = usage_after_row[0] if usage_after_row else 0
        assert usage_after == usage_before

        # Không lưu câu hỏi fallback khi gặp lỗi cần retry
        q_count = conn.execute("SELECT COUNT(*) FROM questions WHERE subject_id = ?", (subj_id,)).fetchone()[0]
        assert q_count == 0

    # Kiểm tra job chưa đến hạn (next_run_at trong tương lai) KHÔNG chạy sớm
    with db_session(mode="immediate") as conn:
        conn.execute("UPDATE jobs SET next_run_at = datetime('now', '+600 seconds') WHERE id = ?", (job_id,))
    # process_next_job() tôn trọng next_run_at, không xử lý job này
    ran_early = await process_next_job()
    assert ran_early is False
    with db_session() as conn:
        j_check = conn.execute("SELECT attempts, status FROM jobs WHERE id = ?", (job_id,)).fetchone()
        assert j_check["attempts"] == 1
        assert j_check["status"] == "received"

    # Lần 2: Giả lập thời gian đến hạn (next_run_at <= now)
    with db_session(mode="immediate") as conn:
        conn.execute("UPDATE jobs SET next_run_at = datetime('now', '-5 seconds') WHERE id = ?", (job_id,))
    await process_next_job()
    with db_session() as conn:
        j2 = conn.execute("SELECT attempts, status FROM jobs WHERE id = ?", (job_id,)).fetchone()
        assert j2["attempts"] == 2
        assert j2["status"] == "received"

    # Đổi lỗi sang mã NETWORK thực tế của AI service
    current_error = {"code": "NETWORK", "detail": "Không thể kết nối đến máy chủ Google Gemini."}

    # Lần 3: Giả lập đến hạn retry thứ 3
    with db_session(mode="immediate") as conn:
        conn.execute("UPDATE jobs SET next_run_at = datetime('now', '-5 seconds') WHERE id = ?", (job_id,))
    await process_next_job()
    with db_session() as conn:
        j3 = conn.execute("SELECT attempts, status, error_code FROM jobs WHERE id = ?", (job_id,)).fetchone()
        assert j3["attempts"] == 3
        assert j3["status"] == "received"
        assert j3["error_code"] == "NETWORK"

    # Lần 4: Đã qua 3 lần retry theo lịch 1 -> 5 -> 15m, vượt max_attempts -> chuyển sang failed
    with db_session(mode="immediate") as conn:
        conn.execute("UPDATE jobs SET next_run_at = datetime('now', '-5 seconds') WHERE id = ?", (job_id,))
    await process_next_job()
    with db_session() as conn:
        j4 = conn.execute("SELECT attempts, status, error_code FROM jobs WHERE id = ?", (job_id,)).fetchone()
        assert j4["attempts"] == 4
        assert j4["status"] == "failed"
        assert j4["error_code"] == "NETWORK"

    reset_retry_delays()


@pytest.mark.anyio
async def test_retry_bad_output(client, monkeypatch):
    """BAD_OUTPUT thử lại <= 2 lần rồi mới failed."""
    subj_id = _create_subject(client, "Khoa học dữ liệu")
    content = b"K-means clustering va thuat toan giam chieu du lieu PCA."
    sha256_hash = hashlib.sha256(content).hexdigest()
    upload_id = str(uuid.uuid4())

    res = client.post(
        "/api/uploads",
        files={"file": ("ds.txt", content, "text/plain")},
        data={"subject_id": subj_id, "upload_id": upload_id, "sha256": sha256_hash},
    )
    job_id = res.json()["job_id"]

    async def mock_generate_bad_output(*args, **kwargs):
        return [], "none", {"code": "BAD_OUTPUT", "detail": "JSON syntax invalid"}

    monkeypatch.setattr("backend.app.jobs.generate_questions_from_chunks", mock_generate_bad_output)

    # Lần 1: attempts = 1, vẫn received
    await execute_job(job_id)
    with db_session() as conn:
        j1 = conn.execute("SELECT attempts, status FROM jobs WHERE id = ?", (job_id,)).fetchone()
        assert j1["attempts"] == 1
        assert j1["status"] == "received"

    # Lần 2: attempts = 2, vẫn received (retry lần 2)
    await execute_job(job_id)
    with db_session() as conn:
        j2 = conn.execute("SELECT attempts, status FROM jobs WHERE id = ?", (job_id,)).fetchone()
        assert j2["attempts"] == 2
        assert j2["status"] == "received"

    # Lần 3: attempts = 3 (> 2) -> failed
    await execute_job(job_id)
    with db_session() as conn:
        j3 = conn.execute("SELECT attempts, status, error_code FROM jobs WHERE id = ?", (job_id,)).fetchone()
        assert j3["attempts"] == 3
        assert j3["status"] == "failed"
        assert j3["error_code"] == "BAD_OUTPUT"


def test_sha256_server_validation_and_mismatch(client):
    """Máy chủ tự tính và xác thực SHA-256; từ chối khi client gửi hash giả."""
    subj_id = _create_subject(client, "An ninh thông tin")
    content = b"Noi dung goc dung de kiem tra SHA-256 server side validation."
    fake_hash = "0000000000000000000000000000000000000000000000000000000000000000"

    # Gửi kèm hash giả -> 400 SHA256_MISMATCH
    res = client.post(
        "/api/uploads",
        files={"file": ("test.txt", content, "text/plain")},
        data={"subject_id": subj_id, "upload_id": str(uuid.uuid4()), "sha256": fake_hash},
    )
    assert res.status_code == 400
    assert res.json()["code"] == "SHA256_MISMATCH"

    # Gửi kèm hash thật -> 202 thành công
    real_hash = hashlib.sha256(content).hexdigest()
    res2 = client.post(
        "/api/uploads",
        files={"file": ("test.txt", content, "text/plain")},
        data={"subject_id": subj_id, "upload_id": str(uuid.uuid4()), "sha256": real_hash},
    )
    assert res2.status_code == 202


@pytest.mark.anyio
async def test_deduplication_against_documents_after_cleanup(client):
    """Dedupe với documents đã lưu kể cả sau khi job cũ đã bị cleanup sau 30 ngày."""
    subj_id = _create_subject(client, "Lưu trữ phân tán")
    content = b"Du lieu phan tan HDFS va co che sao chep Replication Block."
    real_hash = hashlib.sha256(content).hexdigest()

    # 1. Upload lần 1 và chạy job hoàn tất
    res = client.post(
        "/api/uploads",
        files={"file": ("hdfs.txt", content, "text/plain")},
        data={"subject_id": subj_id, "upload_id": str(uuid.uuid4()), "sha256": real_hash},
    )
    assert res.status_code == 202
    job_id_1 = res.json()["job_id"]
    await execute_job(job_id_1)

    with db_session() as conn:
        doc = conn.execute("SELECT id FROM documents WHERE subject_id = ? AND sha256 = ?", (subj_id, real_hash)).fetchone()
        assert doc is not None
        doc_id = doc["id"]

        # 2. Giả lập tác vụ cleanup xóa job cũ sau 30 ngày
        conn.execute("DELETE FROM jobs WHERE id = ?", (job_id_1,))

    # 3. Upload lại cùng file (hoặc cùng hash) trong cùng môn
    res2 = client.post(
        "/api/uploads",
        files={"file": ("hdfs_copy.txt", content, "text/plain")},
        data={"subject_id": subj_id, "upload_id": str(uuid.uuid4()), "sha256": real_hash},
    )
    assert res2.status_code == 202
    data2 = res2.json()
    assert data2["status"] == "ready"
    assert data2["job_id"] == f"doc-job-{doc_id}"

    # Kiểm tra GET /jobs/doc-job-{doc_id}
    job_res = client.get(f"/api/jobs/{data2['job_id']}")
    assert job_res.status_code == 200
    job_info = job_res.json()
    assert job_info["status"] == "ready"
    assert job_info["progress"] == 1.0
    assert job_info["result"]["document_id"] == doc_id
    assert job_info["result"]["deduped_from_document"] is True

    # Xác nhận không tạo trùng bản ghi trong documents
    with db_session() as conn:
        doc_count = conn.execute("SELECT COUNT(*) FROM documents WHERE subject_id = ? AND sha256 = ?", (subj_id, real_hash)).fetchone()[0]
        assert doc_count == 1


@pytest.mark.anyio
async def test_daily_gen_limit_enforced_in_upload_and_prefetch(client):
    """Enforce daily_gen_limit trong upload và prefetch; chỉ ghi generation_usage khi sinh thành công."""
    subj_id = _create_subject(client, "Khoa học vũ trụ")
    content = b"Thien ha Andromeda va cac ngoi sao sieu tan tinh trong vu tru rong lon."
    real_hash = hashlib.sha256(content).hexdigest()

    with db_session(mode="immediate") as conn:
        # Đặt daily_gen_limit = 5 và đã dùng hết 5 câu hôm nay
        today_str = datetime.now().strftime("%Y-%m-%d")
        conn.execute("UPDATE user_settings SET daily_gen_limit = 5 WHERE user_id = 'user-0'")
        conn.execute(
            """
            INSERT INTO generation_usage (user_id, usage_date, generated_count)
            VALUES ('user-0', ?, 5)
            ON CONFLICT(user_id, usage_date) DO UPDATE SET generated_count = 5
            """,
            (today_str,),
        )

    # 1. Upload khi hết quota ngày: tài liệu vẫn được lưu, nhưng sinh 0 câu và không cộng usage
    res = client.post(
        "/api/uploads",
        files={"file": ("galaxy.txt", content, "text/plain")},
        data={"subject_id": subj_id, "upload_id": str(uuid.uuid4()), "sha256": real_hash},
    )
    assert res.status_code == 202
    job_id = res.json()["job_id"]
    await execute_job(job_id)

    job_info = client.get(f"/api/jobs/{job_id}").json()
    assert job_info["status"] == "ready"
    assert job_info["result"]["questions_count"] == 0

    with db_session() as conn:
        usage = conn.execute("SELECT generated_count FROM generation_usage WHERE user_id = 'user-0'").fetchone()[0]
        assert usage == 5  # Không tăng

    # 2. Prefetch khi hết quota ngày: tạo 0 session, 0 câu, usage không tăng
    pref_res = client.post(f"/api/subjects/{subj_id}/prefetch", json={"days_ahead": 3})
    assert pref_res.status_code == 202
    pref_job_id = pref_res.json()["job_id"]
    await execute_job(pref_job_id)

    pref_info = client.get(f"/api/jobs/{pref_job_id}").json()
    assert pref_info["status"] == "ready"
    assert pref_info["result"]["questions_count"] == 0

    # Khôi phục quota mặc định cho các test tiếp theo
    with db_session(mode="immediate") as conn:
        conn.execute("UPDATE user_settings SET daily_gen_limit = 25 WHERE user_id = 'user-0'")
        conn.execute("DELETE FROM generation_usage WHERE user_id = 'user-0'")


@pytest.mark.anyio
async def test_prefetch_days_ahead_validation_and_processing(client):
    """Validate days_ahead 1..7 và prefetch đúng số ngày yêu cầu."""
    subj_id = _create_subject(client, "Vật lý lượng tử")
    content = b"Hieu ung quang dien va luong tinh song hat cua photon anh sang."

    # Upload tài liệu trước để có chunk
    client.post(
        f"/api/subjects/{subj_id}/documents",
        files={"file": ("quantum.txt", content, "text/plain")},
    )

    # Validate days_ahead < 1 -> 422
    res_invalid_0 = client.post(f"/api/subjects/{subj_id}/prefetch", json={"days_ahead": 0})
    assert res_invalid_0.status_code == 422

    # Validate days_ahead > 7 -> 422
    res_invalid_8 = client.post(f"/api/subjects/{subj_id}/prefetch", json={"days_ahead": 8})
    assert res_invalid_8.status_code == 422

    # Hợp lệ days_ahead = 3
    res_valid = client.post(f"/api/subjects/{subj_id}/prefetch", json={"days_ahead": 3})
    assert res_valid.status_code == 202
    job_id = res_valid.json()["job_id"]

    await execute_job(job_id)
    job_info = client.get(f"/api/jobs/{job_id}").json()
    assert job_info["status"] == "ready"
    assert job_info["result"]["days_ahead"] == 3
    assert job_info["result"]["sessions_created"] == 3
    assert job_info["result"]["questions_count"] > 0


def test_legacy_upload_endpoint_backward_compatibility(client):
    """Endpoint cũ POST /subjects/{id}/documents chạy qua job pipeline và giữ tương thích 100%."""
    subj_id = _create_subject(client, "Sinh học phân tử")
    content = b"Cau truc chuoi xoan kep ADN va co che sao chep phan tu RNA."

    res = client.post(
        f"/api/subjects/{subj_id}/documents",
        files={"file": ("adn.txt", content, "text/plain")},
    )
    assert res.status_code == 200
    doc = res.json()
    assert "id" in doc
    assert doc["filename"] == "adn.txt"
    assert doc["chunk_count"] > 0
    assert "warnings" in doc

    # Kiểm tra job tương ứng được tạo và ở trạng thái ready
    with db_session() as conn:
        job = conn.execute("SELECT * FROM jobs WHERE subject_id = ? AND filename = 'adn.txt'", (subj_id,)).fetchone()
        assert job is not None
        assert job["status"] == "ready"


def test_multi_user_job_isolation(client):
    """Cô lập job giữa các user: User B không thể xem job của User A."""
    from backend.app.auth import generate_token, hash_password, hash_token, get_token_expiration

    # Tạo User B
    with db_session() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO users (id, username, password_hash, created_at)
            VALUES ('user-b', 'user_b_test', ?, datetime('now'))
            """,
            (hash_password("password_user_b_123"),),
        )
        token_b = generate_token()
        conn.execute(
            """
            INSERT INTO auth_tokens (id, user_id, token_hash, device_name, created_at, expires_at, revoked)
            VALUES (?, 'user-b', ?, 'Device B', datetime('now'), ?, 0)
            """,
            (str(uuid.uuid4()), hash_token(token_b), get_token_expiration()),
        )

    user_b_headers = {"Authorization": f"Bearer {token_b}"}

    # User A (user-0) tạo job
    subj_a = _create_subject(client, "Môn của User A")
    content = b"Du lieu rieng tu cua User A."
    res = client.post(
        "/api/uploads",
        files={"file": ("user_a.txt", content, "text/plain")},
        data={"subject_id": subj_a, "upload_id": str(uuid.uuid4()), "sha256": hashlib.sha256(content).hexdigest()},
    )
    job_id_a = res.json()["job_id"]

    # User B truy vấn job của User A -> 404 JOB_NOT_FOUND
    res_b = client.get(f"/api/jobs/{job_id_a}", headers=user_b_headers)
    assert res_b.status_code == 404

    # User B liệt kê jobs -> không thấy job của A
    res_b_list = client.get("/api/jobs", headers=user_b_headers)
    assert res_b_list.status_code == 200
    b_job_ids = [j["id"] for j in res_b_list.json()]
    assert job_id_a not in b_job_ids


def test_prefetch_endpoint_returns_202(client):
    """POST /subjects/{id}/prefetch trả về 202 và tạo job prefetch."""
    subj_id = _create_subject(client, "Lịch sử công nghệ")
    res = client.post(f"/api/subjects/{subj_id}/prefetch", json={"days_ahead": 2})
    assert res.status_code == 202
    data = res.json()
    assert "job_id" in data
    assert data["status"] == "received"

    job_detail = client.get(f"/api/jobs/{data['job_id']}").json()
    assert job_detail["type"] == "prefetch"
    assert job_detail["status"] == "received"


def test_list_jobs_with_ids_filter(client):
    """GET /jobs?ids=a,b lọc chính xác các ID được yêu cầu, bao gồm cả synthetic doc-job."""
    subj_id = _create_subject(client, "Toán cao cấp")
    res1 = client.post(
        "/api/uploads",
        files={"file": ("toan1.txt", b"Giai tich 1", "text/plain")},
        data={"subject_id": subj_id, "upload_id": str(uuid.uuid4()), "sha256": hashlib.sha256(b"Giai tich 1").hexdigest()},
    )
    res2 = client.post(
        "/api/uploads",
        files={"file": ("toan2.txt", b"Giai tich 2", "text/plain")},
        data={"subject_id": subj_id, "upload_id": str(uuid.uuid4()), "sha256": hashlib.sha256(b"Giai tich 2").hexdigest()},
    )
    j1 = res1.json()["job_id"]
    j2 = res2.json()["job_id"]

    filter_res = client.get(f"/api/jobs?ids={j1},{j2}")
    assert filter_res.status_code == 200
    returned_ids = {j["id"] for j in filter_res.json()}
    assert j1 in returned_ids
    assert j2 in returned_ids


def test_list_jobs_with_synthetic_doc_job_id(client):
    """GET /jobs?ids=doc-job-X trả về đúng kết quả synthetic job khi dedupe với documents cũ."""
    subj_id = _create_subject(client, "Mạng máy tính")
    content = b"Giao thuc TCP IP va mo hinh OSI 7 tang trong truyen thong mang."
    real_hash = hashlib.sha256(content).hexdigest()

    res = client.post(
        f"/api/subjects/{subj_id}/documents",
        files={"file": ("tcp.txt", content, "text/plain")},
    )
    doc_id = res.json()["id"]

    # Xóa jobs liên quan để mô phỏng sau khi dọn dẹp 30 ngày
    with db_session(mode="immediate") as conn:
        conn.execute("DELETE FROM jobs WHERE user_id = 'user-0'")

    # Upload lại cùng nội dung -> nhận doc-job-{doc_id}
    res_upload = client.post(
        "/api/uploads",
        files={"file": ("tcp.txt", content, "text/plain")},
        data={"subject_id": subj_id, "upload_id": str(uuid.uuid4()), "sha256": real_hash},
    )
    assert res_upload.status_code == 202
    synthetic_id = res_upload.json()["job_id"]
    assert synthetic_id == f"doc-job-{doc_id}"

    # Lọc danh sách qua GET /api/jobs?ids=doc-job-{doc_id}
    filter_res = client.get(f"/api/jobs?ids={synthetic_id}")
    assert filter_res.status_code == 200
    jobs_list = filter_res.json()
    assert len(jobs_list) == 1
    assert jobs_list[0]["id"] == synthetic_id
    assert jobs_list[0]["status"] == "ready"
    assert jobs_list[0]["result"]["deduped_from_document"] is True


def test_deduplication_cleans_up_orphaned_file_on_disk(client):
    """Khi dedupe tài liệu/job đã tồn tại, file upload tạm mới được dọn dẹp an toàn khỏi disk."""
    subj_id = _create_subject(client, "Cấu trúc dữ liệu")
    content = b"Cay nhi phan tim kiem AVL va do phuc tap thuat toan O(log N)."
    real_hash = hashlib.sha256(content).hexdigest()
    upl_id = str(uuid.uuid4())

    # Lần 1: Upload tạo file và job
    res1 = client.post(
        "/api/uploads",
        files={"file": ("tree.txt", content, "text/plain")},
        data={"subject_id": subj_id, "upload_id": upl_id, "sha256": real_hash},
    )
    assert res1.status_code == 202

    from backend.app.config import UPLOAD_DIR
    user_upload_dir = UPLOAD_DIR / "user-0" / f"subject_{subj_id}"
    files_after_1 = list(user_upload_dir.glob("*"))
    assert len(files_after_1) == 1

    # Lần 2: Upload lại cùng upload_id/sha256 -> dedupe, không để lại file rác
    res2 = client.post(
        "/api/uploads",
        files={"file": ("tree.txt", content, "text/plain")},
        data={"subject_id": subj_id, "upload_id": upl_id, "sha256": real_hash},
    )
    assert res2.status_code == 202

    files_after_2 = list(user_upload_dir.glob("*"))
    # Số file trên disk vẫn là 1, không tăng thành 2
    assert len(files_after_2) == 1


@pytest.mark.anyio
async def test_parse_error_cleans_up_file_on_disk(client):
    """File rỗng không có chữ khi gặp EMPTY_CONTENT sẽ tự dọn khỏi disk sau khi job failed."""
    subj_id = _create_subject(client, "Ngôn ngữ học")
    empty_content = b"   \n\t  "
    real_hash = hashlib.sha256(empty_content).hexdigest()

    from backend.app.config import UPLOAD_DIR
    user_upload_dir = UPLOAD_DIR / "user-0" / f"subject_{subj_id}"

    res = client.post(
        "/api/uploads",
        files={"file": ("empty.txt", empty_content, "text/plain")},
        data={"subject_id": subj_id, "upload_id": str(uuid.uuid4()), "sha256": real_hash},
    )
    assert res.status_code == 202
    job_id = res.json()["job_id"]

    await execute_job(job_id)

    job_info = client.get(f"/api/jobs/{job_id}").json()
    assert job_info["status"] == "failed"
    assert job_info["error"]["code"] == "EMPTY_CONTENT"

    # File không tồn tại trên disk
    files_remaining = list(user_upload_dir.glob("*")) if user_upload_dir.exists() else []
    assert len(files_remaining) == 0
