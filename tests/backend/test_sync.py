"""Kiểm thử tính năng Đồng bộ hai chiều Sync pull/push (B9 - CONTRACT C9).

- GET /sync/pull: Kéo dữ liệu theo cursor, phân trang has_more, deleted items.
- POST /sync/push: Idempotent theo event_id (duplicate), Last-Write-Wins cho note_upsert,
  append-only cho answer/mood, ghi nhận xung đột vào sync_conflicts.
- Cô lập dữ liệu giữa 2 user.
"""
from datetime import datetime
import uuid
import pytest
from fastapi.testclient import TestClient

from backend.app.database import db_session


def _create_subject(client: TestClient, name: str = "Khoa học máy tính") -> int:
    res = client.post("/api/subjects", json={"name": name, "color": "#3b82f6", "icon": "💻"})
    assert res.status_code == 200, res.text
    return res.json()["id"]


def test_sync_pull_initial_cursor_zero(client):
    """GET /sync/pull?cursor=0 nạp và kéo toàn bộ thực thể hiện có của user."""
    subj_id = _create_subject(client, "Mạng nơ-ron")

    # Tạo 1 note
    note_res = client.post(
        "/api/notes",
        json={"subject_id": subj_id, "title": "Ghi chú Backpropagation", "content_md": "Gradient Descent"},
    )
    assert note_res.status_code == 200
    note_id = note_res.json()["id"]

    # Kéo toàn bộ từ cursor 0
    pull_res = client.get("/api/sync/pull?cursor=0")
    assert pull_res.status_code == 200
    data = pull_res.json()

    assert "cursor" in data
    assert data["cursor"] > 0
    assert data["has_more"] is False
    assert "changes" in data
    assert "deleted" in data

    subj_ids = [s["id"] for s in data["changes"]["subjects"]]
    assert subj_id in subj_ids

    note_ids = [n["id"] for n in data["changes"]["notes"]]
    assert note_id in note_ids

    # Kéo lại từ cursor mới -> không có thêm thay đổi nào
    next_pull = client.get(f"/api/sync/pull?cursor={data['cursor']}")
    assert next_pull.status_code == 200
    next_data = next_pull.json()
    assert next_data["cursor"] == data["cursor"]
    assert next_data["has_more"] is False
    assert len(next_data["changes"]["subjects"]) == 0
    assert len(next_data["changes"]["notes"]) == 0


def test_sync_pull_pagination_has_more(client):
    """GET /sync/pull?limit=2 phân trang chính xác và bật cờ has_more."""
    # Tạo 3 môn
    s1 = _create_subject(client, "Môn A")
    s2 = _create_subject(client, "Môn B")
    s3 = _create_subject(client, "Môn C")

    # Kéo trang 1 với limit=2
    res1 = client.get("/api/sync/pull?cursor=0&limit=2")
    assert res1.status_code == 200
    d1 = res1.json()
    assert d1["has_more"] is True
    assert d1["cursor"] > 0

    # Kéo trang 2 từ cursor trước
    res2 = client.get(f"/api/sync/pull?cursor={d1['cursor']}&limit=10")
    assert res2.status_code == 200
    d2 = res2.json()
    assert d2["cursor"] > d1["cursor"]


def test_sync_push_idempotent_event_id(client):
    """POST /sync/push cùng event_id 2 lần -> trả duplicate, không xử lý lần hai."""
    subj_id = _create_subject(client, "Vật lý lượng tử")
    ev_id = str(uuid.uuid4())

    payload = {
        "device_id": "device-mobile-01",
        "events": [
            {
                "event_id": ev_id,
                "type": "note_upsert",
                "payload": {
                    "subject_id": subj_id,
                    "title": "Nguyên lý bất định",
                    "content_md": "Heisenberg",
                },
                "client_ts": "2026-11-21T08:00:00Z",
            }
        ],
    }

    # Lần 1: Chấp nhận
    res1 = client.post("/api/sync/push", json=payload)
    assert res1.status_code == 200
    d1 = res1.json()
    assert ev_id in d1["accepted"]
    assert ev_id not in d1["duplicate"]

    # Lần 2: Gửi lại cùng event_id -> duplicate
    res2 = client.post("/api/sync/push", json=payload)
    assert res2.status_code == 200
    d2 = res2.json()
    assert ev_id not in d2["accepted"]
    assert ev_id in d2["duplicate"]


def test_sync_push_answer_event_updates_sm2_and_logs(client):
    """POST /sync/push với type='answer' cập nhật SM-2 và ghi study_logs."""
    subj_id = _create_subject(client, "Lập trình C++")

    # Tạo câu hỏi trực tiếp trong DB
    with db_session(mode="immediate") as conn:
        cur = conn.execute(
            """
            INSERT INTO questions (
                user_id, subject_id, question, options_json, correct_index, explanation,
                flashcard_front, flashcard_back, gen_source
            ) VALUES ('user-0', ?, 'Smart pointer nao quan ly doc quyen?', '["std::unique_ptr", "std::shared_ptr"]', 0, 'unique_ptr', 'Q', 'A', 'offline')
            """,
            (subj_id,),
        )
        q_id = cur.lastrowid

    ev_id = str(uuid.uuid4())
    push_payload = {
        "device_id": "laptop-01",
        "events": [
            {
                "event_id": ev_id,
                "type": "answer",
                "payload": {
                    "question_id": q_id,
                    "mode": "quiz",
                    "selected_index": 0,
                },
                "client_ts": "2026-11-21T08:30:00Z",
            }
        ],
    }

    res = client.post("/api/sync/push", json=push_payload)
    assert res.status_code == 200
    assert ev_id in res.json()["accepted"]

    with db_session() as conn:
        q = conn.execute("SELECT repetitions, interval_days, last_result FROM questions WHERE id = ?", (q_id,)).fetchone()
        assert q["repetitions"] == 1
        assert q["last_result"] in ("correct", 1, "1")

        log = conn.execute("SELECT is_correct FROM study_logs WHERE question_id = ?", (q_id,)).fetchone()
        assert log is not None
        assert log["is_correct"] == 1


def test_sync_push_note_lww_conflict_resolution(client):
    """POST /sync/push note_upsert tuân thủ Last-Write-Wins; sự kiện cũ hơn bị thua và ghi log xung đột."""
    subj_id = _create_subject(client, "Kiến trúc máy tính")
    note_client_id = f"note-{uuid.uuid4()}"

    # 1. Tạo note với timestamp T1 (10:00:00)
    ev1 = str(uuid.uuid4())
    client.post(
        "/api/sync/push",
        json={
            "device_id": "phone-01",
            "events": [
                {
                    "event_id": ev1,
                    "type": "note_upsert",
                    "payload": {
                        "client_id": note_client_id,
                        "subject_id": subj_id,
                        "title": "Bản V1 - 10:00",
                        "content_md": "Noi dung T1",
                    },
                    "client_ts": "2026-11-21T10:00:00Z",
                }
            ],
        },
    )

    with db_session() as conn:
        n1 = conn.execute("SELECT title, client_ts FROM notes WHERE client_id = ?", (note_client_id,)).fetchone()
        assert n1["title"] == "Bản V1 - 10:00"

    # 2. Thiết bị khác gửi bản sửa nhưng client_ts cũ hơn T0 (09:00:00) -> Thua, không đè
    ev_old = str(uuid.uuid4())
    res_old = client.post(
        "/api/sync/push",
        json={
            "device_id": "tablet-02",
            "events": [
                {
                    "event_id": ev_old,
                    "type": "note_upsert",
                    "payload": {
                        "client_id": note_client_id,
                        "subject_id": subj_id,
                        "title": "Bản V0 - 09:00 (Thua LWW)",
                        "content_md": "Noi dung cu",
                    },
                    "client_ts": "2026-11-21T09:00:00Z",
                }
            ],
        },
    )
    assert ev_old in res_old.json()["accepted"]

    with db_session() as conn:
        n_check = conn.execute("SELECT title FROM notes WHERE client_id = ?", (note_client_id,)).fetchone()
        assert n_check["title"] == "Bản V1 - 10:00"  # Không bị ghi đè!

        # Xung đột được ghi nhận vào sync_conflicts
        conflict = conn.execute("SELECT conflict_detail FROM sync_conflicts WHERE event_id = ?", (ev_old,)).fetchone()
        assert conflict is not None
        assert "LWW conflict" in conflict["conflict_detail"]

    # 3. Gửi bản mới hơn T2 (11:00:00) -> Thắng LWW, cập nhật thành công
    ev_new = str(uuid.uuid4())
    client.post(
        "/api/sync/push",
        json={
            "device_id": "phone-01",
            "events": [
                {
                    "event_id": ev_new,
                    "type": "note_upsert",
                    "payload": {
                        "client_id": note_client_id,
                        "subject_id": subj_id,
                        "title": "Bản V2 - 11:00 (Thắng LWW)",
                        "content_md": "Noi dung moi nhat",
                    },
                    "client_ts": "2026-11-21T11:00:00Z",
                }
            ],
        },
    )

    with db_session() as conn:
        n_win = conn.execute("SELECT title FROM notes WHERE client_id = ?", (note_client_id,)).fetchone()
        assert n_win["title"] == "Bản V2 - 11:00 (Thắng LWW)"


def test_sync_user_isolation(client):
    """User B không kéo được dữ liệu của User A; push của User B không sửa câu hỏi của User A."""
    from backend.app.auth import hash_token
    subj_a = _create_subject(client, "Môn của User A")

    # Tạo User B
    raw_token_b = "raw_token_for_user_b"
    token_hash_b = hash_token(raw_token_b)
    with db_session(mode="immediate") as conn:
        conn.execute("INSERT OR IGNORE INTO users (id, username, password_hash) VALUES ('user-b', 'user_b', 'hash')")
        conn.execute(
            "INSERT INTO auth_tokens (id, user_id, token_hash, expires_at) VALUES ('tok-b', 'user-b', ?, datetime('now', '+1 day'))",
            (token_hash_b,),
        )

    client_b = TestClient(client.app, headers={"Authorization": f"Bearer {raw_token_b}"})

    # User B pull -> không thấy môn của User A
    pull_b = client_b.get("/api/sync/pull?cursor=0")
    assert pull_b.status_code == 200
    b_subjects = [s["id"] for s in pull_b.json()["changes"]["subjects"]]
    assert subj_a not in b_subjects


def test_sync_prefetch_records_change_log(client):
    """1. Câu hỏi sinh bởi prefetch job được ghi change_log và kéo về được qua sync/pull."""
    subj_id = _create_subject(client, "Toán rời rạc")
    # Tạo document và chunk cho môn
    with db_session(mode="immediate") as conn:
        c_doc = conn.execute(
            "INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count) VALUES ('user-0', ?, 'math.txt', '/tmp/math.txt', 'txt', 100, 2)",
            (subj_id,),
        )
        doc_id = c_doc.lastrowid
        conn.execute(
            "INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, heading, content) VALUES ('user-0', ?, ?, 0, 'Đồ thị Euler', 'Đồ thị liên thông có mọi đỉnh bậc chẵn thì có chu trình Euler.')",
            (subj_id, doc_id),
        )

    # Kéo sync ban đầu để lấy cursor hiện tại
    init_pull = client.get("/api/sync/pull?cursor=0")
    assert init_pull.status_code == 200
    cursor_before = init_pull.json()["cursor"]

    # Gọi prefetch
    pf_res = client.post(f"/api/subjects/{subj_id}/prefetch", json={"days_ahead": 1})
    assert pf_res.status_code == 202
    job_id = pf_res.json()["job_id"]

    # Xử lý job prefetch qua worker execute_job
    import asyncio
    from backend.app.jobs import execute_job
    asyncio.run(execute_job(job_id))

    # Kéo delta từ cursor_before -> phải có questions và job update
    pull_after = client.get(f"/api/sync/pull?cursor={cursor_before}")
    assert pull_after.status_code == 200
    d = pull_after.json()
    assert len(d["changes"]["questions"]) > 0
    assert any(q["subject_id"] == subj_id for q in d["changes"]["questions"])


def test_sync_session_start_records_change_log(client):
    """2. Câu hỏi sinh on-demand khi bắt đầu session được ghi change_log và kéo được qua sync/pull."""
    subj_id = _create_subject(client, "Cấu trúc dữ liệu")
    with db_session(mode="immediate") as conn:
        c_doc = conn.execute(
            "INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count) VALUES ('user-0', ?, 'ds.txt', '/tmp/ds.txt', 'txt', 100, 2)",
            (subj_id,),
        )
        doc_id = c_doc.lastrowid
        conn.execute(
            "INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, heading, content) VALUES ('user-0', ?, ?, 0, 'Cây AVL', 'Cây AVL là cây nhị phân tìm kiếm tự cân bằng.')",
            (subj_id, doc_id),
        )

    init_pull = client.get("/api/sync/pull?cursor=0")
    cursor_before = init_pull.json()["cursor"]

    # Bắt đầu session tạo câu hỏi on-demand
    sess_res = client.post(f"/api/subjects/{subj_id}/sessions/start", json={})
    assert sess_res.status_code == 200
    sess_questions = sess_res.json()["questions"]
    assert len(sess_questions) > 0

    # Kéo delta từ cursor_before
    pull_after = client.get(f"/api/sync/pull?cursor={cursor_before}")
    assert pull_after.status_code == 200
    pulled_q_ids = {q["id"] for q in pull_after.json()["changes"]["questions"]}
    for sq in sess_questions:
        assert sq["id"] in pulled_q_ids


def test_sync_cleanup_reported_question_records_deleted(client):
    """3. Cleanup xóa câu hỏi đã report thì ghi change_log op='delete', client kéo được trong deleted list."""
    subj_id = _create_subject(client, "Sinh học")
    with db_session(mode="immediate") as conn:
        c_q = conn.execute(
            "INSERT INTO questions (user_id, subject_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back, gen_source, is_reported, report_reason) VALUES ('user-0', ?, 'Câu bị lỗi', '[\"A\", \"B\"]', 0, 'exp', 'f', 'b', 'offline', 1, 'wrong')",
            (subj_id,),
        )
        q_id = c_q.lastrowid

    init_pull = client.get("/api/sync/pull?cursor=0")
    cursor_before = init_pull.json()["cursor"]

    # Chạy cleanup
    from backend.app.cleanup import run_cleanup
    stats = run_cleanup()
    assert stats["deleted_reported_questions"] > 0

    # Kéo delta từ cursor_before -> phải thấy question trong deleted
    pull_after = client.get(f"/api/sync/pull?cursor={cursor_before}")
    assert pull_after.status_code == 200
    deleted_items = pull_after.json()["deleted"]
    assert any(item["entity"] == "question" and str(item["id"]) == str(q_id) for item in deleted_items)


def test_sync_job_failed_records_change_log(client):
    """4. Khi job chuyển sang failed, change_log được ghi nhận op='update' và client nhận được trạng thái failed."""
    subj_id = _create_subject(client, "Giải tích")
    # Tạo một upload job giả trỏ tới file không tồn tại để ép job bị lỗi FILE_NOT_FOUND
    with db_session(mode="immediate") as conn:
        job_id = str(uuid.uuid4())
        conn.execute(
            "INSERT INTO jobs (id, user_id, subject_id, type, status, filename, stored_path) VALUES (?, 'user-0', ?, 'upload', 'received', 'nonexistent.txt', '/tmp/nonexistent_file_12345.txt')",
            (job_id, subj_id),
        )

    init_pull = client.get("/api/sync/pull?cursor=0")
    cursor_before = init_pull.json()["cursor"]

    import asyncio
    from backend.app.jobs import execute_job
    asyncio.run(execute_job(job_id))

    # Kéo delta -> phải có job update với status 'failed'
    pull_after = client.get(f"/api/sync/pull?cursor={cursor_before}")
    assert pull_after.status_code == 200
    jobs_pulled = pull_after.json()["changes"]["jobs"]
    matching_job = next((j for j in jobs_pulled if j["id"] == job_id), None)
    assert matching_job is not None
    assert matching_job["status"] == "failed"


def test_sync_backfill_idempotent_no_duplicates(client):
    """5. Backfill nạp đủ thực thể theo từng loại, idempotent và không tạo bản ghi trùng."""
    subj_id = _create_subject(client, "Lịch sử")

    # Kéo lần 1 để nạp
    p1 = client.get("/api/sync/pull?cursor=0")
    assert p1.status_code == 200

    # Chèn thủ công một note trực tiếp vào DB mà không ghi change_log
    with db_session(mode="immediate") as conn:
        c_note = conn.execute(
            "INSERT INTO notes (user_id, subject_id, title, content_md) VALUES ('user-0', ?, 'Ghi chú độc lập', 'Nội dung')",
            (subj_id,),
        )
        manual_note_id = c_note.lastrowid

    # Gọi lại pull cursor=0 -> hàm backfill nạp bổ sung manual_note_id mà KHÔNG tạo duplicate cho subj_id
    notes, cursor, more = [], 0, True
    while more:  # The tests share one database, and a page holds 500 changes.
        p2 = client.get(f"/api/sync/pull?cursor={cursor}")
        assert p2.status_code == 200
        body = p2.json()
        notes += body["changes"]["notes"]
        cursor, more = body["cursor"], body["has_more"]
    assert any(n["id"] == manual_note_id for n in notes)

    with db_session() as conn:
        # Kiểm tra bảng change_log không có duplicate cho cùng (user_id, entity, entity_id) lúc backfill
        subj_entries = conn.execute(
            "SELECT COUNT(*) FROM change_log WHERE user_id = 'user-0' AND entity = 'subject' AND entity_id = ?",
            (str(subj_id),),
        ).fetchone()[0]
        assert subj_entries == 1


def test_sync_push_mood_event_success(client):
    """6. Push sự kiện mood thành công, thỏa mãn NOT NULL constraint created_at trong mood_logs."""
    ev_id = str(uuid.uuid4())
    payload = {
        "device_id": "phone-02",
        "events": [
            {
                "event_id": ev_id,
                "type": "mood",
                "payload": {"mood": "hyped"},
                "client_ts": "2026-11-21T10:30:00Z",
            }
        ],
    }
    res = client.post("/api/sync/push", json=payload)
    assert res.status_code == 200
    assert ev_id in res.json()["accepted"]
    assert len(res.json()["rejected"]) == 0

    with db_session() as conn:
        row = conn.execute("SELECT mood, created_at FROM mood_logs WHERE user_id = 'user-0'").fetchone()
        assert row is not None
        assert row["mood"] == "hyped"
        assert row["created_at"] is not None


def test_sync_note_delete_enforces_user_isolation(client):
    """7. Khi xóa note theo client_id, ràng buộc user_id ngăn cản User B xóa note của User A."""
    from backend.app.auth import hash_token
    subj_a = _create_subject(client, "Môn A")
    note_client_id = f"client-note-{uuid.uuid4()}"

    # User A tạo note với client_id
    with db_session(mode="immediate") as conn:
        conn.execute(
            "INSERT INTO notes (user_id, subject_id, title, content_md, client_id) VALUES ('user-0', ?, 'Bảo mật', 'Nội dung A', ?)",
            (subj_a, note_client_id),
        )

    # User B cố tình push sự kiện note_delete với client_id của User A
    raw_token_b = "token_user_b_del"
    with db_session(mode="immediate") as conn:
        conn.execute("INSERT OR IGNORE INTO users (id, username, password_hash) VALUES ('user-b', 'user_b_del', 'hash')")
        conn.execute(
            "INSERT INTO auth_tokens (id, user_id, token_hash, expires_at) VALUES ('tok-b-del', 'user-b', ?, datetime('now', '+1 day'))",
            (hash_token(raw_token_b),),
        )

    client_b = TestClient(client.app, headers={"Authorization": f"Bearer {raw_token_b}"})
    ev_id = str(uuid.uuid4())
    del_res = client_b.post(
        "/api/sync/push",
        json={
            "device_id": "phone-b",
            "events": [
                {
                    "event_id": ev_id,
                    "type": "note_delete",
                    "payload": {"client_id": note_client_id},
                    "client_ts": "2026-11-21T12:00:00Z",
                }
            ],
        },
    )
    assert del_res.status_code == 200

    # Note của User A vẫn tồn tại, không bị xóa
    with db_session() as conn:
        n = conn.execute("SELECT * FROM notes WHERE client_id = ?", (note_client_id,)).fetchone()
        assert n is not None
        assert n["user_id"] == "user-0"


def test_sync_note_upsert_looks_up_by_client_id_before_temp_id(client):
    """Upsert hai lần cùng id tạm (Date.now) và client_id -> chỉ còn 1 note với nội dung mới nhất."""
    subj_id = _create_subject(client, "Mạng máy tính")
    temp_id = 1734971980000
    cid = f"cid-{uuid.uuid4()}"

    res1 = client.post(
        "/api/sync/push",
        json={
            "device_id": "phone-01",
            "events": [
                {
                    "event_id": str(uuid.uuid4()),
                    "type": "note_upsert",
                    "payload": {
                        "id": temp_id,
                        "client_id": cid,
                        "subject_id": subj_id,
                        "title": "Bản nháp offline",
                        "content_md": "Nội dung v1",
                    },
                    "client_ts": "2026-12-23T10:00:00Z",
                }
            ],
        },
    )
    assert res1.status_code == 200

    res2 = client.post(
        "/api/sync/push",
        json={
            "device_id": "phone-01",
            "events": [
                {
                    "event_id": str(uuid.uuid4()),
                    "type": "note_upsert",
                    "payload": {
                        "id": temp_id,
                        "client_id": cid,
                        "subject_id": subj_id,
                        "title": "Bản sửa offline",
                        "content_md": "Nội dung v2",
                    },
                    "client_ts": "2026-12-23T10:05:00Z",
                }
            ],
        },
    )
    assert res2.status_code == 200

    with db_session() as conn:
        rows = conn.execute(
            "SELECT id, title, content_md FROM notes WHERE user_id = 'user-0' AND client_id = ?",
            (cid,),
        ).fetchall()
        assert len(rows) == 1
        assert rows[0]["id"] != temp_id
        assert rows[0]["title"] == "Bản sửa offline"
        assert rows[0]["content_md"] == "Nội dung v2"


def test_sync_note_upsert_then_delete_with_temp_id_leaves_none(client):
    """Upsert rồi delete với cùng id tạm và client_id -> không còn note nào."""
    subj_id = _create_subject(client, "Hệ điều hành")
    temp_id = 1734971981111
    cid = f"cid-{uuid.uuid4()}"

    res = client.post(
        "/api/sync/push",
        json={
            "device_id": "phone-01",
            "events": [
                {
                    "event_id": str(uuid.uuid4()),
                    "type": "note_upsert",
                    "payload": {
                        "id": temp_id,
                        "client_id": cid,
                        "subject_id": subj_id,
                        "title": "Note tạm",
                        "content_md": "Sẽ bị xóa",
                    },
                    "client_ts": "2026-12-23T10:00:00Z",
                },
                {
                    "event_id": str(uuid.uuid4()),
                    "type": "note_delete",
                    "payload": {"id": temp_id, "client_id": cid},
                    "client_ts": "2026-12-23T10:01:00Z",
                },
            ],
        },
    )
    assert res.status_code == 200
    assert len(res.json()["accepted"]) == 2

    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM notes WHERE user_id = 'user-0' AND client_id = ?",
            (cid,),
        ).fetchall()
        assert rows == []


def test_sync_note_online_without_client_id_still_found_by_id(client):
    """Note tạo online (client_id NULL) vẫn được tìm theo id khi upsert và delete."""
    subj_id = _create_subject(client, "Trí tuệ nhân tạo")
    create_res = client.post(
        "/api/notes",
        json={"subject_id": subj_id, "title": "Online ban đầu", "content_md": "Gốc"},
    )
    assert create_res.status_code == 200
    note_id = create_res.json()["id"]

    up_res = client.post(
        "/api/sync/push",
        json={
            "device_id": "laptop-01",
            "events": [
                {
                    "event_id": str(uuid.uuid4()),
                    "type": "note_upsert",
                    "payload": {
                        "id": note_id,
                        "client_id": f"local-{uuid.uuid4()}",
                        "subject_id": subj_id,
                        "title": "Online đã sửa",
                        "content_md": "Mới",
                    },
                    "client_ts": "2099-01-01T00:00:00Z",
                }
            ],
        },
    )
    assert up_res.status_code == 200

    with db_session() as conn:
        rows = conn.execute("SELECT id, title FROM notes WHERE user_id = 'user-0' AND subject_id = ?", (subj_id,)).fetchall()
        assert len(rows) == 1
        assert rows[0]["id"] == note_id
        assert rows[0]["title"] == "Online đã sửa"

    del_res = client.post(
        "/api/sync/push",
        json={
            "device_id": "laptop-01",
            "events": [
                {
                    "event_id": str(uuid.uuid4()),
                    "type": "note_delete",
                    "payload": {"id": note_id, "client_id": f"local-{uuid.uuid4()}"},
                    "client_ts": "2099-01-01T00:05:00Z",
                }
            ],
        },
    )
    assert del_res.status_code == 200

    with db_session() as conn:
        assert conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone() is None


def test_sync_note_upsert_client_id_isolated_by_user(client):
    """Cùng client_id giữa 2 user không bao giờ đụng nhau."""
    from backend.app.auth import hash_token

    subj_a = _create_subject(client, "Môn User A")
    shared_cid = f"shared-{uuid.uuid4()}"

    with db_session(mode="immediate") as conn:
        conn.execute("INSERT OR IGNORE INTO users (id, username, password_hash) VALUES ('user-b2', 'user_b2', 'hash')")
        conn.execute(
            "INSERT OR IGNORE INTO auth_tokens (id, user_id, token_hash, expires_at) VALUES ('tok-b2', 'user-b2', ?, datetime('now', '+1 day'))",
            (hash_token("token_user_b2"),),
        )

    client_b = TestClient(client.app, headers={"Authorization": "Bearer token_user_b2"})
    subj_b = _create_subject(client_b, "Môn User B")

    client.post(
        "/api/sync/push",
        json={
            "device_id": "dev-a",
            "events": [
                {
                    "event_id": str(uuid.uuid4()),
                    "type": "note_upsert",
                    "payload": {
                        "id": 1734971982222,
                        "client_id": shared_cid,
                        "subject_id": subj_a,
                        "title": "Note A",
                        "content_md": "Nội dung A",
                    },
                    "client_ts": "2026-12-23T10:00:00Z",
                }
            ],
        },
    )
    client_b.post(
        "/api/sync/push",
        json={
            "device_id": "dev-b",
            "events": [
                {
                    "event_id": str(uuid.uuid4()),
                    "type": "note_upsert",
                    "payload": {
                        "id": 1734971982222,
                        "client_id": shared_cid,
                        "subject_id": subj_b,
                        "title": "Note B",
                        "content_md": "Nội dung B",
                    },
                    "client_ts": "2026-12-23T10:05:00Z",
                }
            ],
        },
    )

    with db_session() as conn:
        a_note = conn.execute(
            "SELECT title FROM notes WHERE user_id = 'user-0' AND client_id = ?", (shared_cid,)
        ).fetchone()
        b_note = conn.execute(
            "SELECT title FROM notes WHERE user_id = 'user-b2' AND client_id = ?", (shared_cid,)
        ).fetchone()
        assert a_note["title"] == "Note A"
        assert b_note["title"] == "Note B"


def _push_note_event(client, kind: str, payload: dict, client_ts: str = "2099-01-01T00:00:00Z") -> None:
    event = {"event_id": str(uuid.uuid4()), "type": kind, "payload": payload, "client_ts": client_ts}
    res = client.post("/api/sync/push", json={"device_id": "laptop-01", "events": [event]})
    assert res.json()["accepted"] == [event["event_id"]], res.text


@pytest.mark.parametrize("deleted_before", [True, False])
def test_deleting_one_of_two_old_notes_with_the_same_client_id_keeps_the_other(client, deleted_before):
    """Before this fix a note written and edited offline became two rows with one client_id: they are two notes."""
    subj_id = _create_subject(client, f"Bản cũ {deleted_before}")
    cid = f"cid-{uuid.uuid4()}"
    with db_session(mode="immediate") as conn:
        draft, edited = (
            conn.execute(
                "INSERT INTO notes (user_id, subject_id, title, content_md, client_id) VALUES ('user-0', ?, ?, 'x', ?)",
                (subj_id, title, cid),
            ).lastrowid
            for title in ("Bản nháp", "Bản đã sửa")
        )
    if deleted_before:  # The app calls DELETE first and queues the event as well.
        assert client.delete(f"/api/notes/{draft}").status_code == 200
    _push_note_event(client, "note_delete", {"id": draft, "client_id": cid})
    _push_note_event(client, "note_upsert", {"id": 1734971980000, "client_id": cid, "subject_id": subj_id, "title": "Mới nhất"})
    with db_session() as conn:
        rows = conn.execute("SELECT id, title FROM notes WHERE client_id = ?", (cid,)).fetchall()
    assert [tuple(row) for row in rows] == [(edited, "Mới nhất")]
