"""Kiểm thử Milestone M5 theo CONTRACT C11:
- Cấu hình SQLite PRAGMA (WAL, foreign_keys=ON, synchronous=NORMAL, busy_timeout=5000)
- Bảng schema_version và cơ chế migration có version, tự sao lưu trước khi chạy
- Các Index bắt buộc theo C11 và bảng change_log
- Hạn mức Quota (409 QUOTA_EXCEEDED cho môn, file, dung lượng, câu hỏi)
- Endpoint GET /api/usage và GET /usage
"""
import io
import os
import sqlite3
import pytest
from fastapi.testclient import TestClient

import backend.app.config as config
from backend.app.database import db_session, init_db, get_connection
from backend.app.main import app


def test_sqlite_pragmas_and_wal():
    """Kiểm tra cấu hình SQLite PRAGMA theo chuẩn C11."""
    conn = get_connection()
    try:
        # WAL mode
        jm = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        assert jm.lower() in ("wal", "memory")

        # Foreign keys
        fk = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        assert fk == 1

        # Busy timeout >= 5000
        bt = conn.execute("PRAGMA busy_timeout;").fetchone()[0]
        assert bt >= 5000
    finally:
        conn.close()


def test_schema_version_and_c11_indexes():
    """Kiểm tra bảng schema_version và các Index bắt buộc theo C11."""
    init_db()
    with db_session() as conn:
        # 1. Bảng schema_version phải tồn tại và có dữ liệu version
        ver_rows = conn.execute("SELECT version, applied_at FROM schema_version ORDER BY version ASC").fetchall()
        assert len(ver_rows) >= 3
        applied_versions = [r["version"] for r in ver_rows]
        assert 1 in applied_versions
        assert 2 in applied_versions
        assert 3 in applied_versions

        # 2. Bảng change_log chuẩn bị cho đồng bộ C9/C11
        cl_table = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='change_log'").fetchone()
        assert cl_table is not None

        # 3. Các Index bắt buộc theo C11
        indexes = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()}
        required_indexes = [
            "idx_questions_user_subj_id",
            "idx_questions_user_next_review",
            "idx_study_logs_user_created",
            "idx_chunks_user_subj",
            "idx_documents_user_subj",
            "idx_notes_user_subj",
            "idx_change_log_user_seq",
        ]
        for idx in required_indexes:
            assert idx in indexes, f"Index bắt buộc {idx} chưa tồn tại trong cơ sở dữ liệu!"


def test_backup_before_migration(tmp_path, monkeypatch):
    """Kiểm tra cơ chế tự động sao lưu moodlearn.db sang data/backups/ khi có migration mới."""
    test_db = tmp_path / "test_backup_db.db"
    test_backup_dir = tmp_path / "backups"
    monkeypatch.setattr(config, "DB_PATH", test_db)
    monkeypatch.setattr(config, "BACKUP_DIR", test_backup_dir)

    import backend.app.database as db_mod
    monkeypatch.setattr(db_mod, "DB_PATH", test_db)
    monkeypatch.setattr(db_mod, "BACKUP_DIR", test_backup_dir)

    # 1. Khởi tạo DB ban đầu với version 1
    with sqlite3.connect(str(test_db)) as c:
        c.execute("CREATE TABLE schema_version (version INTEGER PRIMARY KEY, applied_at TEXT);")
        c.execute("INSERT INTO schema_version VALUES (1, '2026-01-01');")
        c.execute("CREATE TABLE dummy_user_data (id INT, name TEXT);")
        c.execute("INSERT INTO dummy_user_data VALUES (1, 'Initial');")
        c.commit()

    # 2. Chạy init_db() -> Sẽ phát hiện pending migration v2, v3 và tự sao lưu
    db_mod.init_db()

    # 3. Kiểm tra file sao lưu đã được tạo trong thư mục backups
    backup_files = list(test_backup_dir.glob("*.db"))
    assert len(backup_files) >= 1
    assert "moodlearn_backup_v1_" in backup_files[0].name


def test_quota_limits_and_usage_endpoint(client, auth_headers, monkeypatch):
    """Kiểm tra hạn mức 409 QUOTA_EXCEEDED cho môn, file, dung lượng và endpoint /usage."""
    # 1. Kiểm tra GET /api/usage và GET /usage
    res_usage = client.get("/api/usage", headers=auth_headers)
    assert res_usage.status_code == 200
    data = res_usage.json()
    assert "storage_bytes" in data
    assert "subjects" in data
    assert "documents" in data
    assert "questions" in data
    assert "limits" in data
    assert data["limits"]["max_subjects"] == config.MAX_SUBJECTS_PER_USER
    assert data["limits"]["max_files_per_subject"] == config.MAX_FILES_PER_SUBJECT

    # Kiểm tra alias /usage
    res_alias = client.get("/usage", headers=auth_headers)
    assert res_alias.status_code == 200
    assert res_alias.json()["limits"] == data["limits"]

    # 2. Test Quota môn học (MAX_SUBJECTS_PER_USER)
    monkeypatch.setattr(config, "MAX_SUBJECTS_PER_USER", 2)
    import backend.app.main as main_mod
    monkeypatch.setattr(main_mod, "MAX_SUBJECTS_PER_USER", 2)

    # Tạo 2 môn hợp lệ
    client.post("/api/subjects", headers=auth_headers, json={"name": "Subj 1"})
    client.post("/api/subjects", headers=auth_headers, json={"name": "Subj 2"})

    # Môn thứ 3 phải bị chặn 409 QUOTA_EXCEEDED
    res_subj_limit = client.post("/api/subjects", headers=auth_headers, json={"name": "Subj 3"})
    assert res_subj_limit.status_code == 409
    assert res_subj_limit.json()["code"] == "QUOTA_EXCEEDED"
    assert res_subj_limit.json()["limit"] == 2
    assert res_subj_limit.json()["used"] >= 2

    # 3. Test Quota số lượng file trong môn (MAX_FILES_PER_SUBJECT)
    monkeypatch.setattr(main_mod, "MAX_SUBJECTS_PER_USER", 30)
    monkeypatch.setattr(main_mod, "MAX_FILES_PER_SUBJECT", 1)
    res_sub = client.post("/api/subjects", headers=auth_headers, json={"name": "Subj For File Test"})
    assert res_sub.status_code == 200
    subj_id = res_sub.json()["id"]

    # Upload file 1
    file1 = ("test1.md", io.BytesIO(b"# Chuong 1\nNoi dung chuong 1 cua tai lieu."), "text/markdown")
    res_up1 = client.post(f"/api/subjects/{subj_id}/documents", headers=auth_headers, files={"file": file1})
    assert res_up1.status_code == 200

    # Upload file 2 -> Bị chặn 409 QUOTA_EXCEEDED
    file2 = ("test2.md", io.BytesIO(b"# Chuong 2\nNoi dung chuong 2 cua tai lieu."), "text/markdown")
    res_up2 = client.post(f"/api/subjects/{subj_id}/documents", headers=auth_headers, files={"file": file2})
    assert res_up2.status_code == 409
    assert res_up2.json()["code"] == "QUOTA_EXCEEDED"
    assert res_up2.json()["limit"] == 1


from backend.app.auth import generate_token, hash_token, get_token_expiration
import backend.app.main as main_mod


def _create_test_user_and_token(user_id: str, username: str) -> str:
    init_db()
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
        token_hash_val = hash_token(token)
        conn.execute(
            """
            INSERT INTO auth_tokens (id, user_id, token_hash, device_name, created_at, expires_at, revoked)
            VALUES (?, ?, ?, 'Test Device', datetime('now'), ?, 0)
            """,
            (f"t_{user_id}_{token[:8]}", user_id, token_hash_val, get_token_expiration()),
        )
        return token


def _create_subject_with_doc(client: TestClient, name: str = "Môn Test Quota") -> int:
    res = client.post("/api/subjects", json={"name": name, "description": "Desc"})
    assert res.status_code == 200
    subj_id = res.json()["id"]

    content = (
        "# Khái niệm AI và Học máy\n"
        "AI là trí tuệ nhân tạo do con người tạo ra nhằm giúp máy tính tư duy.\n"
        "Machine learning huấn luyện mô hình dựa trên dữ liệu thu thập được.\n"
        "Deep learning sử dụng mạng thần kinh nhân tạo nhiều tầng để phân tích mẫu.\n"
        "Supervised learning là học có giám sát dựa trên nhãn dữ liệu có sẵn.\n"
        "Unsupervised learning là học không giám sát nhằm phát hiện quy luật ẩn.\n"
    )
    doc_file = ("doc.md", io.BytesIO(content.encode("utf-8")), "text/markdown")
    res_doc = client.post(f"/api/subjects/{subj_id}/documents", files={"file": doc_file})
    assert res_doc.status_code == 200
    return subj_id


def _mark_sessions_completed(user_id: str, subject_id: int) -> None:
    with db_session(mode="immediate") as conn:
        conn.execute(
            "UPDATE daily_sessions SET status = 'completed' WHERE user_id = ? AND subject_id = ?",
            (user_id, subject_id),
        )


def test_question_quota_near_limit_and_exceeded(monkeypatch):
    """Kiểm tra hạn mức 20.000 câu hỏi/user (CONTRACT C11):
    1. Sát giới hạn: User có 3 câu, limit = 5, request 4 câu -> chỉ sinh 2 câu để chạm đúng 5.
    2. Chạm / vượt giới hạn: User có 5 câu, request thêm -> trả 409 QUOTA_EXCEEDED kèm limit=5, used=5.
    """
    monkeypatch.setattr(config, "MAX_QUESTIONS_PER_USER", 5)
    monkeypatch.setattr(main_mod, "MAX_QUESTIONS_PER_USER", 5)

    token = _create_test_user_and_token("user-qquota-1", "user_qquota_1")
    user_client = TestClient(app, headers={"Authorization": f"Bearer {token}"})

    subj_id = _create_subject_with_doc(user_client, "Môn Quota 1")

    # Tạo 3 câu hỏi đầu tiên (count=3)
    res1 = user_client.post(f"/api/subjects/{subj_id}/sessions/start", json={"count": 3})
    assert res1.status_code == 200
    data1 = res1.json()
    assert data1["newly_generated"] == 3
    assert len(data1["questions"]) == 3

    # Kiểm tra DB hiện tại có đúng 3 câu
    with db_session() as conn:
        q_cnt = conn.execute("SELECT COUNT(*) FROM questions WHERE user_id = 'user-qquota-1'").fetchone()[0]
        assert q_cnt == 3

    # 1. Sát giới hạn: limit = 5, user có 3 câu (còn 2 chỗ). Request count = 4 -> chỉ sinh đúng 2 câu!
    _mark_sessions_completed("user-qquota-1", subj_id)
    res2 = user_client.post(f"/api/subjects/{subj_id}/sessions/start", json={"count": 4})
    assert res2.status_code == 200
    data2 = res2.json()
    assert data2["newly_generated"] == 2
    # Các câu ở session trước chưa trả lời nên chưa thành câu ôn đến hạn (P3-D) -> 2 câu mới sinh
    assert len(data2["questions"]) == 2

    # Tổng câu hỏi trong DB giờ đã chạm đúng 5
    with db_session() as conn:
        q_cnt2 = conn.execute("SELECT COUNT(*) FROM questions WHERE user_id = 'user-qquota-1'").fetchone()[0]
        assert q_cnt2 == 5

    # 2. Chạm / vượt giới hạn: user đã có 5 câu = limit. Request sinh thêm câu mới -> 409 QUOTA_EXCEEDED
    _mark_sessions_completed("user-qquota-1", subj_id)
    res3 = user_client.post(f"/api/subjects/{subj_id}/sessions/start", json={"count": 2})
    assert res3.status_code == 409
    err3 = res3.json()
    assert err3["code"] == "QUOTA_EXCEEDED"
    assert err3["limit"] == 5
    assert err3["used"] == 5
    assert "Đã đạt giới hạn tối đa" in err3["detail"]


def test_question_quota_counts_reported_questions(monkeypatch):
    """Tính cả câu đã report khi đếm tổng câu hỏi của user (không bỏ qua is_reported = 1)."""
    monkeypatch.setattr(config, "MAX_QUESTIONS_PER_USER", 5)
    monkeypatch.setattr(main_mod, "MAX_QUESTIONS_PER_USER", 5)

    token = _create_test_user_and_token("user-qquota-rep", "user_qquota_rep")
    user_client = TestClient(app, headers={"Authorization": f"Bearer {token}"})

    subj_id = _create_subject_with_doc(user_client, "Môn Quota Report")

    # Sinh 5 câu
    res1 = user_client.post(f"/api/subjects/{subj_id}/sessions/start", json={"count": 5})
    assert res1.status_code == 200
    q_ids = [q["id"] for q in res1.json()["questions"]]
    assert len(q_ids) == 5

    # Report 2 câu hỏi
    rep_res1 = user_client.post(f"/api/questions/{q_ids[0]}/report", json={"reason": "wrong"})
    assert rep_res1.status_code == 200
    rep_res2 = user_client.post(f"/api/questions/{q_ids[1]}/report", json={"reason": "unclear"})
    assert rep_res2.status_code == 200

    # Dù 2 câu đã bị report, tổng câu hỏi vẫn tính là 5 -> request mới vẫn phải bị 409
    _mark_sessions_completed("user-qquota-rep", subj_id)
    res2 = user_client.post(f"/api/subjects/{subj_id}/sessions/start", json={"count": 2})
    assert res2.status_code == 409
    assert res2.json()["code"] == "QUOTA_EXCEEDED"
    assert res2.json()["limit"] == 5
    assert res2.json()["used"] == 5


def test_question_quota_user_isolation(monkeypatch):
    """Cô lập giữa 2 user: User A chạm hạn mức 5/5 không làm ảnh hưởng User B."""
    monkeypatch.setattr(config, "MAX_QUESTIONS_PER_USER", 5)
    monkeypatch.setattr(main_mod, "MAX_QUESTIONS_PER_USER", 5)

    token_a = _create_test_user_and_token("user-iso-a", "user_iso_a")
    token_b = _create_test_user_and_token("user-iso-b", "user_iso_b")

    client_a = TestClient(app, headers={"Authorization": f"Bearer {token_a}"})
    client_b = TestClient(app, headers={"Authorization": f"Bearer {token_b}"})

    subj_a = _create_subject_with_doc(client_a, "Môn User A")
    subj_b = _create_subject_with_doc(client_b, "Môn User B")

    # User A sinh 5 câu chạm hạn mức
    res_a1 = client_a.post(f"/api/subjects/{subj_a}/sessions/start", json={"count": 5})
    assert res_a1.status_code == 200
    assert res_a1.json()["newly_generated"] == 5

    # User A sinh tiếp -> 409 QUOTA_EXCEEDED
    _mark_sessions_completed("user-iso-a", subj_a)
    res_a2 = client_a.post(f"/api/subjects/{subj_a}/sessions/start", json={"count": 2})
    assert res_a2.status_code == 409
    assert res_a2.json()["code"] == "QUOTA_EXCEEDED"

    # User B hoàn toàn bình thường, sinh được câu hỏi mới
    res_b = client_b.post(f"/api/subjects/{subj_b}/sessions/start", json={"count": 3})
    assert res_b.status_code == 200
    assert res_b.json()["newly_generated"] == 3


def test_question_quota_does_not_block_review(monkeypatch):
    """Không chặn việc ôn câu hỏi đã có khi chạm giới hạn:
    1. Ôn lại phiên học cũ bằng day_number (cached session)
    2. Ôn qua flashcards (/flashcards)
    3. Ôn phiên luyện tập khi toàn bộ câu hỏi là câu đến hạn ôn (needed_new == 0)
    """
    monkeypatch.setattr(config, "MAX_QUESTIONS_PER_USER", 5)
    monkeypatch.setattr(main_mod, "MAX_QUESTIONS_PER_USER", 5)

    token = _create_test_user_and_token("user-review-ok", "user_review_ok")
    user_client = TestClient(app, headers={"Authorization": f"Bearer {token}"})

    subj_id = _create_subject_with_doc(user_client, "Môn Review OK")

    # Sinh 5 câu cho Day 0 (chạm hạn mức 5/5)
    res_init = user_client.post(f"/api/subjects/{subj_id}/sessions/start", json={"count": 5})
    assert res_init.status_code == 200
    assert res_init.json()["newly_generated"] == 5

    # 1. Ôn lại phiên Day 0 đã học -> không bị chặn, trả 200 OK
    res_day0 = user_client.post(f"/api/subjects/{subj_id}/sessions/start", json={"day_number": 0})
    assert res_day0.status_code == 200
    assert res_day0.json()["ai_source"] == "cached"
    assert res_day0.json()["newly_generated"] == 0
    assert len(res_day0.json()["questions"]) == 5

    # 2. Ôn qua Flashcards -> không bị chặn, trả 200 OK
    res_fc = user_client.get(f"/api/subjects/{subj_id}/flashcards")
    assert res_fc.status_code == 200
    assert len(res_fc.json()) == 5

    # 3. Ôn khi câu hỏi đã làm đến hạn (due = next_review_date <= today và đã trả lời):
    with db_session() as conn:
        conn.execute(
            "UPDATE questions SET next_review_date = '2020-01-01', repetitions = 1, last_result = 'correct' WHERE user_id = 'user-review-ok'"
        )

    # Bắt đầu session với count=1 -> needed_new = max(0, 1 - len(due_rows)) = 0
    _mark_sessions_completed("user-review-ok", subj_id)
    res_due = user_client.post(f"/api/subjects/{subj_id}/sessions/start", json={"count": 1})
    assert res_due.status_code == 200
    assert res_due.json()["newly_generated"] == 0
    assert len(res_due.json()["questions"]) >= 1


def test_question_quota_concurrency_protection(monkeypatch):
    """Mô phỏng 2 request đồng thời:
    Khi Request 2 vào pha lưu DB, Request 1 đã chiếm slot cuối cùng.
    Request 2 bị clamp số câu được lưu về 0 và trả 409 QUOTA_EXCEEDED, không vượt quá hạn mức.
    """
    monkeypatch.setattr(config, "MAX_QUESTIONS_PER_USER", 5)
    monkeypatch.setattr(main_mod, "MAX_QUESTIONS_PER_USER", 5)

    token = _create_test_user_and_token("user-race", "user_race")
    user_client = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    subj_id = _create_subject_with_doc(user_client, "Môn Race Condition")

    # Tạo 4 câu trước (còn đúng 1 slot), đẩy next_review_date về tương lai để không có câu ôn tập
    res_init = user_client.post(f"/api/subjects/{subj_id}/sessions/start", json={"count": 4})
    assert res_init.status_code == 200
    assert res_init.json()["newly_generated"] == 4
    with db_session() as conn:
        conn.execute("UPDATE questions SET next_review_date = '2099-01-01' WHERE user_id = 'user-race'")
    _mark_sessions_completed("user-race", subj_id)

    original_gen = main_mod.generate_questions_from_chunks

    # Mock generate_questions_from_chunks để xen vào giữa pha AI và pha DB commit
    async def mock_gen(*args, **kwargs):
        # Giả lập 1 request khác đã nhanh tay chèn thêm câu hỏi vào DB trong lúc AI đang chạy
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO questions (
                    user_id, subject_id, question, options_json, correct_index,
                    explanation, flashcard_front, flashcard_back, gen_source
                ) VALUES (
                    'user-race', ?, 'Câu hỏi chèn trước', '["A","B"]', 0,
                    'Giải thích', 'Front', 'Back', 'offline-fallback'
                )
                """,
                (subj_id,),
            )
        return await original_gen(*args, **kwargs)

    monkeypatch.setattr(main_mod, "generate_questions_from_chunks", mock_gen)

    # Request này lúc bắt đầu thấy 4/5 câu, nhưng trong lúc AI chạy thì slot đã bị chiếm (thành 5/5).
    # Pha lưu DB kiểm tra lại và chặn, trả 409 QUOTA_EXCEEDED.
    res_race = user_client.post(f"/api/subjects/{subj_id}/sessions/start", json={"count": 2})
    assert res_race.status_code == 409
    err = res_race.json()
    assert err["code"] == "QUOTA_EXCEEDED"
    assert err["limit"] == 5
    assert err["used"] == 5

    # Tổng câu hỏi trong DB chắc chắn vẫn là 5, không bị vượt quá 5
    with db_session() as conn:
        final_count = conn.execute("SELECT COUNT(*) FROM questions WHERE user_id = 'user-race'").fetchone()[0]
        assert final_count == 5


import threading
from concurrent.futures import ThreadPoolExecutor
from backend.app.cleanup import run_cleanup


def test_question_quota_concurrent_threads_race_last_slot(monkeypatch):
    """Kiểm tra concurrency-safe thật sự với hai request đồng thời:
    - User có 4 câu, hạn mức là 5 (còn đúng 1 slot cuối).
    - Hai thread đồng thời gửi request sessions/start yêu cầu sinh câu hỏi mới.
    - Dùng Barrier để hai request đồng bộ hoàn thành pha AI và cùng tranh chấp ghi DB.
    - Nhờ transaction BEGIN IMMEDIATE (nguyên tử/tuần tự hóa pha lưu DB):
      + Đúng 1 request chiếm được slot cuối (200 OK, sinh 1 câu).
      + Request còn lại bị từ chối 409 QUOTA_EXCEEDED.
      + Tổng số câu trong DB sau cùng tuyệt đối không vượt quá 5.
    """
    monkeypatch.setattr(config, "MAX_QUESTIONS_PER_USER", 5)
    monkeypatch.setattr(main_mod, "MAX_QUESTIONS_PER_USER", 5)

    token = _create_test_user_and_token("user-race-threads", "user_race_threads")
    client_1 = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    client_2 = TestClient(app, headers={"Authorization": f"Bearer {token}"})

    subj_id = _create_subject_with_doc(client_1, "Môn Concurrency Threads")

    # Tạo 4 câu trước, đưa next_review_date về tương lai để không có câu ôn tập
    res_init = client_1.post(f"/api/subjects/{subj_id}/sessions/start", json={"count": 4})
    assert res_init.status_code == 200
    assert res_init.json()["newly_generated"] == 4
    with db_session() as conn:
        conn.execute("UPDATE questions SET next_review_date = '2099-01-01' WHERE user_id = 'user-race-threads'")
    _mark_sessions_completed("user-race-threads", subj_id)

    barrier = threading.Barrier(2)
    original_gen = main_mod.generate_questions_from_chunks

    async def synchronized_gen(*args, **kwargs):
        res = await original_gen(*args, **kwargs)
        # Chờ cả hai thread hoàn thành sinh câu hỏi ngoài DB lock trước khi cùng đua ghi DB
        barrier.wait(timeout=5)
        return res

    monkeypatch.setattr(main_mod, "generate_questions_from_chunks", synchronized_gen)

    results = []

    def send_request(c):
        r = c.post(f"/api/subjects/{subj_id}/sessions/start", json={"count": 2})
        results.append(r)

    with ThreadPoolExecutor(max_workers=2) as executor:
        f1 = executor.submit(send_request, client_1)
        f2 = executor.submit(send_request, client_2)
        f1.result()
        f2.result()

    status_codes = [r.status_code for r in results]
    assert 200 in status_codes, f"Phải có 1 request thành công 200, kết quả: {status_codes}"
    assert 409 in status_codes, f"Request thứ hai phải bị chặn 409 QUOTA_EXCEEDED, kết quả: {status_codes}"

    # Kiểm tra request 409 trả đúng schema CONTRACT C11
    err_res = [r for r in results if r.status_code == 409][0].json()
    assert err_res["code"] == "QUOTA_EXCEEDED"
    assert err_res["limit"] == 5
    assert err_res["used"] == 5

    # Tổng câu hỏi trong DB chắc chắn bằng đúng 5, không bị vượt quá
    with db_session() as conn:
        total_questions = conn.execute(
            "SELECT COUNT(*) FROM questions WHERE user_id = 'user-race-threads'"
        ).fetchone()[0]
        assert total_questions == 5


def test_c11_cleanup_tasks():
    """Kiểm tra chức năng dọn dẹp theo CONTRACT C11:
    1. Xóa câu đã bị report (is_reported = 1)
    2. Gộp study_logs cũ hơn 180 ngày thành thống kê theo ngày (daily_study_stats)
    3. Xóa file upload mồ côi ngoài disk
    """
    token = _create_test_user_and_token("user-cleanup", "user_cleanup")
    user_client = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    subj_id = _create_subject_with_doc(user_client, "Môn Cleanup Test")

    # 1. Tạo 2 câu hỏi, trong đó 1 câu bị report
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO questions (user_id, subject_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back, is_reported)
            VALUES ('user-cleanup', ?, 'Câu bị report', '["A"]', 0, 'Exp', 'F', 'B', 1)
            """,
            (subj_id,),
        )
        conn.execute(
            """
            INSERT INTO questions (user_id, subject_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back, is_reported)
            VALUES ('user-cleanup', ?, 'Câu bình thường', '["A"]', 0, 'Exp', 'F', 'B', 0)
            """,
            (subj_id,),
        )
        q_normal_id = conn.execute("SELECT id FROM questions WHERE user_id = 'user-cleanup' AND is_reported = 0").fetchone()[0]

        # 2. Tạo study_logs cũ hơn 180 ngày và log mới
        conn.execute(
            """
            INSERT INTO study_logs (user_id, subject_id, question_id, mode, is_correct, quality, study_date, created_at)
            VALUES ('user-cleanup', ?, ?, 'quiz', 1, 4, '2024-01-01', '2024-01-01 10:00:00')
            """,
            (subj_id, q_normal_id),
        )
        conn.execute(
            """
            INSERT INTO study_logs (user_id, subject_id, question_id, mode, is_correct, quality, study_date, created_at)
            VALUES ('user-cleanup', ?, ?, 'quiz', 0, 1, '2024-01-01', '2024-01-01 10:05:00')
            """,
            (subj_id, q_normal_id),
        )
        conn.execute(
            """
            INSERT INTO study_logs (user_id, subject_id, question_id, mode, is_correct, quality, study_date, created_at)
            VALUES ('user-cleanup', ?, ?, 'quiz', 1, 5, '2026-11-20', datetime('now'))
            """,
            (subj_id, q_normal_id),
        )

    # 3. Tạo file mồ côi trong UPLOAD_DIR
    orphan_file = config.UPLOAD_DIR / "user-cleanup" / "orphan_test_file.txt"
    orphan_file.parent.mkdir(parents=True, exist_ok=True)
    orphan_file.write_text("Dữ liệu file mồ côi không có trong DB documents", encoding="utf-8")
    assert orphan_file.exists()

    # Thực thi dọn dẹp
    stats = run_cleanup()
    assert stats["deleted_reported_questions"] >= 1
    assert stats["aggregated_study_logs"] >= 2
    assert stats["deleted_old_study_logs"] >= 2
    assert stats["deleted_orphan_files"] >= 1

    # Kiểm tra kết quả trong DB và File system:
    # 1. Câu hỏi bị report đã bị xóa
    with db_session() as conn:
        rep_cnt = conn.execute("SELECT COUNT(*) FROM questions WHERE user_id = 'user-cleanup' AND is_reported = 1").fetchone()[0]
        assert rep_cnt == 0
        norm_cnt = conn.execute("SELECT COUNT(*) FROM questions WHERE user_id = 'user-cleanup' AND is_reported = 0").fetchone()[0]
        assert norm_cnt >= 1

        # 2. Log cũ hơn 180 ngày đã chuyển sang daily_study_stats
        agg_row = conn.execute(
            "SELECT total_attempts, correct_attempts FROM daily_study_stats WHERE user_id = 'user-cleanup' AND study_date = '2024-01-01'"
        ).fetchone()
        assert agg_row is not None
        assert agg_row["total_attempts"] == 2
        assert agg_row["correct_attempts"] == 1

        # Log mới vẫn còn trong study_logs
        remaining_logs = conn.execute("SELECT COUNT(*) FROM study_logs WHERE user_id = 'user-cleanup'").fetchone()[0]
        assert remaining_logs == 1

    # 3. File mồ côi đã bị xóa khỏi disk
    assert not orphan_file.exists()



