import asyncio
import io
import zipfile
from pathlib import Path
import pytest

from backend.app.database import db_session
from backend.app.main import app, UPLOAD_DIR
from backend.app.parser import (
    ParserError,
    validate_zip_structure,
    stream_read_and_validate,
    parse_document,
)


def _create_subject(client):
    res = client.post("/api/subjects", json={"name": "Môn Kiểm Thử Q2", "icon": "🛡️", "color": "#10b981"})
    assert res.status_code == 200
    return res.json()["id"]


def test_q2_zip_bomb_uncompressed_limit():
    """Q2: Kiểm tra zip bomb vượt quá 100MB giải nén bị chặn."""
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        # 105 MB uncompressed in memory
        zf.writestr("word/document.xml", b"0" * (105 * 1024 * 1024))
    bomb_data = bio.getvalue()

    with pytest.raises(ParserError) as exc_info:
        validate_zip_structure(bomb_data)
    assert exc_info.value.code == "PARSE_FAILED"
    assert "Zip bomb detected" in exc_info.value.detail
    assert "vượt giới hạn" in exc_info.value.detail


def test_q2_zip_bomb_entry_count_limit():
    """Q2: Kiểm tra zip bomb vượt quá 5000 entries bị chặn."""
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w") as zf:
        for i in range(5005):
            zf.writestr(f"entry_{i}.xml", b"x")
    bomb_data = bio.getvalue()

    with pytest.raises(ParserError) as exc_info:
        validate_zip_structure(bomb_data)
    assert exc_info.value.code == "PARSE_FAILED"
    assert "Zip bomb detected" in exc_info.value.detail
    assert "số lượng entry" in exc_info.value.detail


def test_q2_magic_bytes_check():
    """Q2: Kiểm tra magic bytes PK header trước khi xử lý docx/pptx."""
    fake_header = b"NOT_PK_HEADER_DOCX_DATA"
    with pytest.raises(ParserError) as exc_info:
        validate_zip_structure(fake_header)
    assert exc_info.value.code == "UNSUPPORTED_TYPE"
    assert "magic bytes không khớp" in exc_info.value.detail


def test_q2_path_traversal_filenames_confined(client):
    """Q2: Kiểm tra các tên file dạng path traversal (../../, ..\\\\, ....//) đều bị giam trong thư mục upload."""
    subject_id = _create_subject(client)
    traversal_filenames = [
        "../../etc/passwd.txt",
        "..\\..\\windows\\win.ini.txt",
        "....//....//shadow.txt",
        "/absolute/root/file.txt",
    ]
    valid_content = b"Day la noi dung kiem thu an ninh path traversal hop le tren 40 ky tu de tao chunk thanh cong."

    for evil_name in traversal_filenames:
        res = client.post(
            f"/api/subjects/{subject_id}/documents",
            files={"file": (evil_name, valid_content, "text/plain")},
        )
        assert res.status_code == 200, f"Upload thất bại với tên {evil_name}: {res.text}"
        data = res.json()
        assert "id" in data
        assert "stored_path" not in data

        # Kiểm tra stored_path trên đĩa qua DB (API không được trả về stored_path)
        with db_session() as conn:
            row = conn.execute("SELECT stored_path FROM documents WHERE id = ?", (data["id"],)).fetchone()
        assert row is not None
        stored_path = Path(row["stored_path"])
        assert stored_path.exists(), f"File {stored_path} không tồn tại trên đĩa"
        resolved_path = stored_path.resolve()
        upload_root = UPLOAD_DIR.resolve()

        # Đảm bảo tuyệt đối nằm bên trong UPLOAD_DIR
        assert upload_root in resolved_path.parents, f"Lỗ hổng Path Traversal: {resolved_path} nằm ngoài {upload_root}"


def test_q2_fake_extension_rejected(client):
    """Q2: File giả đuôi (vd văn bản thường hoặc executable đổi đuôi sang .docx / .pptx) bị chặn."""
    subject_id = _create_subject(client)
    fake_docx_content = b"This is a fake docx file disguised as text."

    res = client.post(
        f"/api/subjects/{subject_id}/documents",
        files={"file": ("fake.docx", fake_docx_content, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert res.status_code == 400
    data = res.json()
    assert data["code"] in ("UNSUPPORTED_TYPE", "PARSE_FAILED")


def test_q2_zero_byte_rejected(client):
    """Q2: File 0 byte bị từ chối với EMPTY_CONTENT."""
    subject_id = _create_subject(client)
    res = client.post(
        f"/api/subjects/{subject_id}/documents",
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    assert res.status_code == 400
    data = res.json()
    assert data["code"] == "EMPTY_CONTENT"


def test_q2_file_exceeds_20mb(client, monkeypatch):
    """Q2: File > 20MB bị ngắt stream ngay lập tức và trả về 413 FILE_TOO_LARGE."""
    from backend.app import main
    subject_id = _create_subject(client)

    orig_limit = main.MAX_FILE_BYTES
    try:
        main.MAX_FILE_BYTES = 1024  # Giả lập giới hạn 1KB để test stream cutoff
        huge_file = b"A" * 2048
        res = client.post(
            f"/api/subjects/{subject_id}/documents",
            files={"file": ("huge.txt", huge_file, "text/plain")},
        )
        assert res.status_code == 413
        data = res.json()
        assert data["code"] == "FILE_TOO_LARGE"
    finally:
        main.MAX_FILE_BYTES = orig_limit


def test_q2_corrupted_pdf_rejected(client):
    """Q2: PDF hỏng cấu trúc (thiếu EOF marker / corrupted bytes) bị từ chối với PARSE_FAILED."""
    subject_id = _create_subject(client)
    corrupted_pdf = b"%PDF-1.5 corrupted incomplete stream without trailer or catalog"

    res = client.post(
        f"/api/subjects/{subject_id}/documents",
        files={"file": ("corrupt.pdf", corrupted_pdf, "application/pdf")},
    )
    assert res.status_code == 400
    data = res.json()
    assert data["code"] == "PARSE_FAILED"


def test_q2_unicode_filenames_handled_safely(client):
    """Q2: Tên file chứa Unicode có dấu, emoji, khoảng trắng và ký tự đặc biệt được lưu an toàn."""
    subject_id = _create_subject(client)
    unicode_name = "Tài liệu Ôn Tập Kỳ 1 📚 & Bài Giảng (2026).txt"
    unicode_content = "Nội dung học tập chi tiết bằng tiếng Việt có dấu và các ký tự đặc biệt vượt quá 40 ký tự.".encode("utf-8")

    res = client.post(
        f"/api/subjects/{subject_id}/documents",
        files={"file": (unicode_name, unicode_content, "text/plain")},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["filename"] == unicode_name
    assert "stored_path" not in data
    with db_session() as conn:
        row = conn.execute("SELECT stored_path FROM documents WHERE id = ?", (data["id"],)).fetchone()
    assert row is not None
    assert Path(row["stored_path"]).exists()


def test_q2_xss_in_filename_sanitized(client):
    """Q2: Tên file chứa XSS payload được lưu nguyên bản an toàn và API trả về đúng dữ liệu chuỗi."""
    subject_id = _create_subject(client)
    xss_filename = "<script>alert('xss')</script>_test.txt"
    content = b"An toan thong tin chong Cross-Site Scripting vuot qua 40 ky tu de chunk text."

    res = client.post(
        f"/api/subjects/{subject_id}/documents",
        files={"file": (xss_filename, content, "text/plain")},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["filename"] == xss_filename
    # Kiểm tra endpoint list documents cũng trả về đúng
    res_list = client.get(f"/api/subjects/{subject_id}/documents")
    assert res_list.status_code == 200
    items = res_list.json()
    assert any(item["filename"] == xss_filename for item in items)


def test_upload_responses_exclude_stored_path(client):
    """Mọi response upload/documents/jobs không được trả về đường dẫn lưu file trên server (stored_path)."""
    import hashlib
    import uuid

    subject_id = _create_subject(client)
    content = b"Noi dung tai lieu kiem thu bao mat duong dan he thong tren server."

    # 1. Legacy endpoint POST /api/subjects/{id}/documents
    res_doc = client.post(
        f"/api/subjects/{subject_id}/documents",
        files={"file": ("doc1.txt", content, "text/plain")},
    )
    assert res_doc.status_code == 200
    doc_data = res_doc.json()
    assert "stored_path" not in doc_data

    # 2. List documents GET /api/subjects/{id}/documents
    res_list = client.get(f"/api/subjects/{subject_id}/documents")
    assert res_list.status_code == 200
    for item in res_list.json():
        assert "stored_path" not in item

    # 3. Async upload POST /api/uploads + GET /api/jobs/{id} + GET /api/jobs
    content2 = b"Noi dung tai lieu thu hai cho upload bat dong bo khong lo stored_path."
    sha = hashlib.sha256(content2).hexdigest()
    res_up = client.post(
        "/api/uploads",
        data={"subject_id": str(subject_id), "upload_id": str(uuid.uuid4()), "sha256": sha},
        files={"file": ("doc2.txt", content2, "text/plain")},
    )
    assert res_up.status_code == 202
    up_data = res_up.json()
    assert "stored_path" not in up_data

    job_id = up_data["job_id"]
    res_job = client.get(f"/api/jobs/{job_id}")
    assert res_job.status_code == 200
    assert "stored_path" not in res_job.json()

    res_jobs = client.get(f"/api/jobs?ids={job_id}")
    assert res_jobs.status_code == 200
    for job in res_jobs.json():
        assert "stored_path" not in job
