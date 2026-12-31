"""Tests for p3-a-pipeline: logic/textclean, chapter chunking, and chunks.chapter migration."""

import io
import sqlite3
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.util import Inches

from backend.app import config, database
from backend.app.logic.textclean import clean_text
from backend.app.parser import chunk_text, parse_pptx


def _build_pipeline_pptx() -> bytes:
    prs = Presentation()
    blank = prs.slide_layouts[6]

    footer_text = "Khoa CNTT - Bai giang Cau truc du lieu"

    # Slide 1: title-only cover slide (+ repeated footer)
    s1 = prs.slides.add_slide(blank)
    s1.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1)).text_frame.text = (
        "Cau truc du lieu va Giai thuat"
    )
    s1.shapes.add_textbox(Inches(1), Inches(6), Inches(6), Inches(0.5)).text_frame.text = footer_text

    # Slide 2: chapter divider (title-only) -> sets chapter, yields no chunk
    s2 = prs.slides.add_slide(blank)
    s2.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1)).text_frame.text = (
        "Chuong 1: Ngan xep va Hang doi"
    )
    s2.shapes.add_textbox(Inches(1), Inches(6), Inches(6), Inches(0.5)).text_frame.text = footer_text

    # Slide 3: real content slide with path/code identifier, inline note, repeated footer, page num
    s3 = prs.slides.add_slide(blank)
    s3.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1)).text_frame.text = (
        "Ngan xep (Stack)"
    )
    s3.shapes.add_textbox(Inches(1), Inches(2), Inches(6), Inches(3)).text_frame.text = (
        "Ngan xep hoat dong theo nguyen tac LIFO va duoc cai dat trong backend/app/stack_impl.py "
        "bang ham push_item() va pop_item()."
    )
    s3.shapes.add_textbox(Inches(1), Inches(6), Inches(6), Inches(0.5)).text_frame.text = footer_text
    s3.shapes.add_textbox(Inches(7), Inches(6), Inches(1), Inches(0.5)).text_frame.text = "3"

    # Slide 4: second content slide (must NOT merge across slide boundary with slide 3)
    s4 = prs.slides.add_slide(blank)
    s4.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1)).text_frame.text = (
        "Hang doi (Queue)"
    )
    s4.shapes.add_textbox(Inches(1), Inches(2), Inches(6), Inches(3)).text_frame.text = (
        "Hang doi tuan theo nguyen tac FIFO, phan tu vao truoc se duoc xu ly truoc qua enqueue()."
    )
    s4.shapes.add_textbox(Inches(1), Inches(6), Inches(6), Inches(0.5)).text_frame.text = footer_text
    s4.shapes.add_textbox(Inches(7), Inches(6), Inches(1), Inches(0.5)).text_frame.text = "4"

    # Slide 5: link-list slide (should yield NO chunk)
    s5 = prs.slides.add_slide(blank)
    s5.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1)).text_frame.text = (
        "Tai lieu tham khao"
    )
    s5.shapes.add_textbox(Inches(1), Inches(2), Inches(6), Inches(3)).text_frame.text = (
        "- Video bai giang: https://www.youtube.com/watch?v=dQw4w9WgXcQ\n"
        "- Kenh YouTube: https://youtu.be/abc123xyz\n"
        "- Lien he tro giang: ta@university.edu.vn"
    )
    s5.shapes.add_textbox(Inches(1), Inches(6), Inches(6), Inches(0.5)).text_frame.text = footer_text

    bio = io.BytesIO()
    prs.save(bio)
    return bio.getvalue()


def test_clean_text_removes_markers_urls_emails_and_keeps_paths_and_identifiers():
    raw = (
        "[[Slide 6]]\n"
        "[Slide 6]\n"
        "[Trang 12]\n"
        "- 12 -\n"
        "Page 12 / 20\n"
        "https://www.youtube.com/watch?v=xyz123\n"
        "Video: https://youtu.be/demo99\n"
        "Email: lecturer@school.edu.vn\n"
        "API endpoint /api/subjects nam trong backend/app/main.py va dung ham chunk_text() voi @app.get.\n"
        "Duong dan Windows C:\\repo\\app.py va std::vector hoat dong binh thuong."
    )
    cleaned = clean_text(raw)

    assert "[[Slide 6]]" not in cleaned
    assert "[Slide 6]" not in cleaned
    assert "[Trang 12]" not in cleaned
    assert "- 12 -" not in cleaned
    assert "Page 12" not in cleaned
    assert "youtube.com" not in cleaned
    assert "youtu.be" not in cleaned
    assert "lecturer@school.edu.vn" not in cleaned

    assert "/api/subjects" in cleaned
    assert "backend/app/main.py" in cleaned
    assert "chunk_text()" in cleaned
    assert "@app.get" in cleaned
    assert "C:\\repo\\app.py" in cleaned
    assert "std::vector" in cleaned


def test_clean_text_removes_repeated_headers_footers_on_most_pages_only():
    # Multi-page document: repeated header/footer on 3 of 4 pages must be removed
    multi_page = (
        "[Trang 1]\n"
        "CS101 - University Header\n"
        "Day la noi dung trang mot noi ve mang may tinh co ban.\n"
        "Copyright 2026 CS101\n\n"
        "[Trang 2]\n"
        "CS101 - University Header\n"
        "Day la noi dung trang hai noi ve tang giao van TCP va UDP.\n"
        "Copyright 2026 CS101\n\n"
        "[Trang 3]\n"
        "CS101 - University Header\n"
        "Day la noi dung trang ba noi ve dinh tuyen goi tin IP.\n"
        "Copyright 2026 CS101\n\n"
        "[Trang 4]\n"
        "Day la noi dung trang bon khong co footer nhung van co kien thuc HTTP."
    )
    cleaned_multi = clean_text(multi_page)
    assert "CS101 - University Header" not in cleaned_multi
    assert "Copyright 2026 CS101" not in cleaned_multi
    assert "tang giao van TCP va UDP" in cleaned_multi

    # Short file without page/slide markers: real repeated sentences must stay intact
    short_file = (
        "Ham de quy goi lai chinh no.\n\n"
        "Vi du: Ham de quy goi lai chinh no.\n\n"
        "Dieu kien dung giup ham de quy khong lap vo han."
    )
    cleaned_short = clean_text(short_file)
    assert cleaned_short.count("Ham de quy goi lai chinh no.") == 2


def test_chunk_text_splits_by_chapter_heading_and_slide_and_never_crosses_chapter():
    text = (
        "# Chương 1: Giới thiệu\n"
        "Đoạn mở đầu giải thích tổng quan về môn học thuật toán và cấu trúc dữ liệu.\n\n"
        "## 1.1 Độ phức tạp\n"
        "Ký hiệu Big-O dùng để đánh giá tốc độ tăng trưởng của thuật toán theo kích thước đầu vào.\n\n"
        "Chương 2: Đồ thị\n"
        "Đồ thị gồm tập đỉnh V và tập cạnh E biểu diễn quan hệ giữa các đối tượng.\n"
    )
    chunks = chunk_text(text, max_chars=850, overlap=100, filename="algo.md")
    assert len(chunks) == 3

    assert chunks[0].chapter == "Chương 1: Giới thiệu"
    assert chunks[0].heading == "Chương 1: Giới thiệu"
    assert "tổng quan" in chunks[0].content

    assert chunks[1].chapter == "Chương 1: Giới thiệu"
    assert "1.1 Độ phức tạp" in chunks[1].heading
    assert "Big-O" in chunks[1].content

    assert chunks[2].chapter == "Chương 2: Đồ thị"
    assert chunks[2].heading == "Chương 2: Đồ thị"
    assert "tập đỉnh V" in chunks[2].content


def test_chunk_text_ignores_false_chapter_prose_and_uses_filename_when_no_chapter():
    text = (
        "Chương trình Python hỗ trợ lập trình hướng đối tượng rất linh hoạt.\n\n"
        "Phần lớn các hệ thống backend hiện đại đều sử dụng cơ sở dữ liệu quan hệ.\n"
    )
    chunks = chunk_text(text, max_chars=850, overlap=100, filename="python_basics.txt")
    assert len(chunks) == 1
    assert chunks[0].chapter == "python_basics"
    assert "Chương trình Python" in chunks[0].content
    assert "Phần lớn" in chunks[0].content


def test_chunk_text_slide_boundaries_and_skip_title_or_link_slides():
    pptx_bytes = _build_pipeline_pptx()
    extracted, _warnings = parse_pptx(pptx_bytes)
    chunks = chunk_text(extracted, max_chars=850, overlap=100, filename="dsa_slides.pptx")

    # Slide 1 (title-only), Slide 2 (chapter divider title-only), Slide 5 (link-list) yield NO chunks.
    # Slide 3 and Slide 4 are separate chunks (slide boundaries preserved) under Chapter 1.
    assert len(chunks) == 2
    for ch in chunks:
        assert ch.chapter == "Chuong 1: Ngan xep va Hang doi"
        assert "[Slide" not in ch.content
        assert "Khoa CNTT - Bai giang Cau truc du lieu" not in ch.content
        assert "youtube.com" not in ch.content
        assert "youtu.be" not in ch.content
        assert "ta@university.edu.vn" not in ch.content

    assert "Ngan xep" in chunks[0].content
    assert "backend/app/stack_impl.py" in chunks[0].content
    assert "push_item()" in chunks[0].content
    assert "Hang doi" in chunks[1].content
    assert "enqueue()" in chunks[1].content


def test_chunk_text_only_title_and_link_slides_returns_empty():
    raw = (
        "[[Slide 1]]\n"
        "Gioi thieu mon hoc\n\n"
        "[[Slide 2]]\n"
        "Link tham khao\n"
        "https://www.youtube.com/watch?v=abc\n"
        "https://youtu.be/def\n"
    )
    chunks = chunk_text(raw, filename="empty_deck.pptx")
    assert chunks == []


def test_migration_v8_adds_chunks_chapter_auto_backups_and_backfills_idempotently(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    db_path = tmp_path / "legacy_v7.db"
    backup_dir = tmp_path / "backups"
    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setattr(config, "BACKUP_DIR", backup_dir)
    monkeypatch.setattr(database, "DB_PATH", db_path)
    monkeypatch.setattr(database, "BACKUP_DIR", backup_dir)

    # Create pre-v8 schema (v1..v7 without chunks.chapter)
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute(
            "CREATE TABLE schema_version (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT (datetime('now')))"
        )
        for ver, _desc, fn in database.MIGRATIONS:
            if ver <= 7:
                fn(conn)
                conn.execute("INSERT INTO schema_version (version) VALUES (?)", (ver,))

        # Simulate legacy chunks table without chapter column
        conn.execute("ALTER TABLE chunks RENAME TO chunks_new")
        conn.execute(
            """
            CREATE TABLE chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL DEFAULT 'user-0',
                subject_id INTEGER NOT NULL,
                document_id INTEGER NOT NULL,
                chunk_index INTEGER NOT NULL,
                heading TEXT DEFAULT '',
                content TEXT NOT NULL,
                times_used INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute("DROP TABLE chunks_new")

        conn.execute("INSERT INTO users (id, username, password_hash) VALUES ('user-0', 'u0', 'h')")
        conn.execute("INSERT INTO subjects (id, user_id, name) VALUES (1, 'user-0', 'Algo')")
        conn.execute(
            """
            INSERT INTO documents (id, user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count)
            VALUES (10, 'user-0', 1, 'lecture_notes.pdf', '/tmp/a.pdf', 'pdf', 200, 3)
            """
        )
        conn.execute(
            """
            INSERT INTO chunks (id, user_id, subject_id, document_id, chunk_index, heading, content)
            VALUES
                (1, 'user-0', 1, 10, 0, 'Chương 1: Mở đầu', 'Nội dung chương 1 rất chi tiết để kiểm thử.'),
                (2, 'user-0', 1, 10, 1, '[Slide 2]', 'Nội dung slide 2 cũ có heading là marker slide.'),
                (3, 'user-0', 1, 10, 2, 'Nội dung chung', 'Nội dung không có heading cụ thể.')
            """
        )
        conn.commit()

    # Run init_db() -> should backup, apply v8, backfill old rows
    database.init_db()

    backups = list(backup_dir.glob("moodlearn_backup_v7_*.db"))
    assert len(backups) == 1

    with database.db_session() as conn:
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(chunks)").fetchall()}
        assert "chapter" in cols

        rows = conn.execute("SELECT id, chapter FROM chunks ORDER BY id").fetchall()
        assert rows[0]["chapter"] == "Chương 1: Mở đầu"
        assert rows[1]["chapter"] == "lecture_notes"
        assert rows[2]["chapter"] == "lecture_notes"

        # Modify row 1 chapter to verify re-running v8 is idempotent and preserves existing chapter
        conn.execute("UPDATE chunks SET chapter = 'Custom Chapter' WHERE id = 1")

    v8_fn = next(fn for ver, _d, fn in database.MIGRATIONS if ver == 8)
    with database.db_session() as conn:
        v8_fn(conn)
        row1 = conn.execute("SELECT chapter FROM chunks WHERE id = 1").fetchone()
        assert row1["chapter"] == "Custom Chapter"


def test_upload_pipeline_pptx_and_text_fixture_store_clean_chunks_with_chapter(client):
    subj_res = client.post("/api/subjects", json={"name": "Pipeline Test", "icon": "📘", "color": "#6366f1"})
    assert subj_res.status_code == 200
    subj_id = subj_res.json()["id"]

    # 1. Upload generated PPTX
    pptx_bytes = _build_pipeline_pptx()
    res_pptx = client.post(
        f"/api/subjects/{subj_id}/documents",
        files={
            "file": (
                "dsa_slides.pptx",
                pptx_bytes,
                "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            )
        },
    )
    assert res_pptx.status_code == 200, res_pptx.text
    pptx_doc_id = res_pptx.json()["id"]

    # 2. Upload text fixture with [[Slide 6]] markers and youtube links
    txt_fixture = (
        b"[[Slide 6]]\n"
        b"https://www.youtube.com/watch?v=badlink123\n"
        b"Chapter 1: Network Basics\n"
        b"Giao thuc HTTP chay tren TCP va su dung endpoint /api/health trong module backend/app/main.py.\n\n"
        b"[[Slide 7]]\n"
        b"Tai lieu tham khao\n"
        b"https://youtu.be/onlylinks\n"
    )
    res_txt = client.post(
        f"/api/subjects/{subj_id}/documents",
        files={"file": ("network_notes.txt", txt_fixture, "text/plain")},
    )
    assert res_txt.status_code == 200, res_txt.text
    txt_doc_id = res_txt.json()["id"]

    with database.db_session() as conn:
        pptx_chunks = conn.execute(
            "SELECT chapter, heading, content FROM chunks WHERE document_id = ? ORDER BY chunk_index",
            (pptx_doc_id,),
        ).fetchall()
        txt_chunks = conn.execute(
            "SELECT chapter, heading, content FROM chunks WHERE document_id = ? ORDER BY chunk_index",
            (txt_doc_id,),
        ).fetchall()

    assert len(pptx_chunks) == 2
    assert all(r["chapter"] == "Chuong 1: Ngan xep va Hang doi" for r in pptx_chunks)
    assert all("youtube.com" not in r["content"] and "[Slide" not in r["content"] for r in pptx_chunks)

    assert len(txt_chunks) == 1
    assert txt_chunks[0]["chapter"] == "Chapter 1: Network Basics"
    assert "[[Slide 6]]" not in txt_chunks[0]["content"]
    assert "youtube.com" not in txt_chunks[0]["content"]
    assert "youtu.be" not in txt_chunks[0]["content"]
    assert "/api/health" in txt_chunks[0]["content"]
    assert "backend/app/main.py" in txt_chunks[0]["content"]
