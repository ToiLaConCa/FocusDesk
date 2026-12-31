import asyncio
import io
import zipfile
import pytest
from pptx import Presentation
from pptx.util import Inches
import docx

from backend.app.parser import (
    ParserError,
    parse_docx,
    parse_pdf,
    parse_pptx,
    parse_document,
    stream_read_and_validate,
    validate_zip_structure,
)


def create_sample_docx(include_content: bool = True) -> bytes:
    doc = docx.Document()
    if include_content:
        doc.add_heading("Chương 1: Mở đầu", level=1)
        doc.add_heading("Mục 1.1: Khái niệm", level=2)
        doc.add_paragraph("Đây là đoạn văn bản giải thích khái niệm học tập thích ứng.")
        table = doc.add_table(rows=2, cols=3)
        headers = ["Cột A", "Cột B", "Cột C"]
        row_0 = table.rows[0]
        for i, h in enumerate(headers):
            row_0.cells[i].text = h
        row_1 = table.rows[1]
        row_1.cells[0].text = "Dữ liệu 1"
        row_1.cells[1].text = "Dữ liệu 2"
        row_1.cells[2].text = "Dữ liệu 3"
    bio = io.BytesIO()
    doc.save(bio)
    return bio.getvalue()


def create_sample_pptx(include_content: bool = True) -> bytes:
    prs = Presentation()
    blank_layout = prs.slide_layouts[6]

    if include_content:
        # Slide 1: có text và speaker notes
        slide1 = prs.slides.add_slide(blank_layout)
        tx1 = slide1.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(1))
        tx1.text_frame.text = "Bài giảng: Trí tuệ nhân tạo"

        tx2 = slide1.shapes.add_textbox(Inches(1), Inches(2), Inches(5), Inches(2))
        tx2.text_frame.text = "Nội dung phần 1: Tìm kiếm theo chiều rộng và chiều sâu."

        notes_slide = slide1.notes_slide
        notes_slide.notes_text_frame.text = "Nhắc sinh viên chuẩn bị câu hỏi thảo luận."

        # Slide 2: chỉ có hình (không có text)
        slide2 = prs.slides.add_slide(blank_layout)
        # Thêm shape không có text
        slide2.shapes.add_shape(1, Inches(1), Inches(1), Inches(2), Inches(2))  # MSO_SHAPE.RECTANGLE = 1
    else:
        # Slide trắng hoàn toàn
        prs.slides.add_slide(blank_layout)

    bio = io.BytesIO()
    prs.save(bio)
    return bio.getvalue()


def create_zip_bomb_uncompressed(size_bytes: int = 105 * 1024 * 1024) -> bytes:
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("huge_file.txt", b"0" * size_bytes)
    return bio.getvalue()


def create_zip_bomb_many_entries(entry_count: int = 5001) -> bytes:
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w") as zf:
        for i in range(entry_count):
            zf.writestr(f"file_{i}.txt", b"x")
    return bio.getvalue()


# ---------------------------------------------------------
# Unit Tests for parser functions
# ---------------------------------------------------------

def test_stream_read_and_validate_ok():
    sample = b"Hello, this is a test content."
    bio = io.BytesIO(sample)
    result = asyncio.run(stream_read_and_validate(bio, max_bytes=1024))
    assert result == sample


def test_stream_read_and_validate_too_large():
    sample = b"A" * 1500
    bio = io.BytesIO(sample)
    with pytest.raises(ParserError) as exc_info:
        asyncio.run(stream_read_and_validate(bio, max_bytes=1000))
    assert exc_info.value.code == "FILE_TOO_LARGE"
    assert exc_info.value.status_code == 413


def test_stream_read_and_validate_empty():
    bio = io.BytesIO(b"")
    with pytest.raises(ParserError) as exc_info:
        asyncio.run(stream_read_and_validate(bio, max_bytes=1000))
    assert exc_info.value.code == "EMPTY_CONTENT"
    assert exc_info.value.status_code == 400


def test_validate_zip_structure_magic_bytes():
    fake_zip = b"NOT_A_ZIP_HEADER"
    with pytest.raises(ParserError) as exc_info:
        validate_zip_structure(fake_zip)
    assert exc_info.value.code in ("UNSUPPORTED_TYPE", "PARSE_FAILED")


def test_validate_zip_structure_uncompressed_limit():
    bomb = create_zip_bomb_uncompressed()
    with pytest.raises(ParserError) as exc_info:
        validate_zip_structure(bomb)
    assert exc_info.value.code == "PARSE_FAILED"
    assert "Zip bomb" in exc_info.value.detail


def test_validate_zip_structure_entries_limit():
    bomb = create_zip_bomb_many_entries()
    with pytest.raises(ParserError) as exc_info:
        validate_zip_structure(bomb)
    assert exc_info.value.code == "PARSE_FAILED"
    assert "Zip bomb" in exc_info.value.detail


def test_parse_docx_success():
    docx_bytes = create_sample_docx(include_content=True)
    text, warnings = parse_docx(docx_bytes)
    assert "# Chương 1: Mở đầu" in text
    assert "## Mục 1.1: Khái niệm" in text
    assert "Đây là đoạn văn bản giải thích" in text
    assert "Cột A | Cột B | Cột C" in text
    assert "Dữ liệu 1 | Dữ liệu 2 | Dữ liệu 3" in text
    assert warnings == []


def test_parse_docx_empty():
    docx_bytes = create_sample_docx(include_content=False)
    with pytest.raises(ParserError) as exc_info:
        parse_docx(docx_bytes)
    assert exc_info.value.code == "EMPTY_CONTENT"


def test_parse_pptx_success_with_warnings():
    pptx_bytes = create_sample_pptx(include_content=True)
    text, warnings = parse_pptx(pptx_bytes)
    assert "[Slide 1]" in text
    assert "Bài giảng: Trí tuệ nhân tạo" in text
    assert "Nội dung phần 1" in text
    assert "Nhắc sinh viên chuẩn bị câu hỏi thảo luận" in text
    assert len(warnings) == 1
    assert "Slide 2 chỉ có ảnh, bỏ qua" in warnings[0]


def test_parse_pptx_empty():
    pptx_bytes = create_sample_pptx(include_content=False)
    with pytest.raises(ParserError) as exc_info:
        parse_pptx(pptx_bytes)
    assert exc_info.value.code == "EMPTY_CONTENT"


def test_parse_pdf_blank_without_images():
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    bio = io.BytesIO()
    writer.write(bio)
    with pytest.raises(ParserError) as exc_info:
        parse_pdf(bio.getvalue())
    assert exc_info.value.code == "EMPTY_CONTENT"


def test_parse_pdf_scanned_image_refused():
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject

    writer = PdfWriter()
    page = writer.add_blank_page(200, 200)
    img = DecodedStreamObject()
    img[NameObject("/Type")] = NameObject("/XObject")
    img[NameObject("/Subtype")] = NameObject("/Image")
    img[NameObject("/Width")] = NumberObject(1)
    img[NameObject("/Height")] = NumberObject(1)
    img[NameObject("/ColorSpace")] = NameObject("/DeviceGray")
    img[NameObject("/BitsPerComponent")] = NumberObject(8)
    img.set_data(b"\x00")
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/XObject"): DictionaryObject({NameObject("/Im1"): writer._add_object(img)})}
    )
    bio = io.BytesIO()
    writer.write(bio)
    with pytest.raises(ParserError) as exc_info:
        parse_pdf(bio.getvalue())
    assert exc_info.value.code == "SCANNED_PDF"
    assert exc_info.value.status_code == 400


def test_parse_pdf_corrupted_keeps_parse_failed():
    with pytest.raises(ParserError) as exc_info:
        parse_pdf(b"%PDF-1.5 corrupted incomplete stream without trailer or catalog")
    assert exc_info.value.code == "PARSE_FAILED"
    assert exc_info.value.status_code == 400


# ---------------------------------------------------------
# Integration Tests with Client
# ---------------------------------------------------------

def _create_subject(client):
    res = client.post("/api/subjects", json={"name": "Môn kiểm thử", "icon": "📚", "color": "#3b82f6"})
    assert res.status_code == 200
    return res.json()["id"]


def test_api_upload_docx(client):
    subject_id = _create_subject(client)
    docx_data = create_sample_docx(include_content=True)

    res = client.post(
        f"/api/subjects/{subject_id}/documents",
        files={"file": ("test_doc.docx", docx_data, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["filename"] == "test_doc.docx"
    assert data["file_type"] == "docx"
    assert data["chunk_count"] > 0
    assert "warnings" in data
    assert data["warnings"] == []


def test_api_upload_pptx_with_warning(client):
    subject_id = _create_subject(client)
    pptx_data = create_sample_pptx(include_content=True)

    res = client.post(
        f"/api/subjects/{subject_id}/documents",
        files={"file": ("test_slides.pptx", pptx_data, "application/vnd.openxmlformats-officedocument.presentationml.presentation")},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["filename"] == "test_slides.pptx"
    assert data["file_type"] == "pptx"
    assert len(data["warnings"]) >= 1
    assert any("Slide 2" in w for w in data["warnings"])


def test_api_upload_fake_extension(client):
    subject_id = _create_subject(client)
    fake_docx = b"This is plain text pretending to be a docx file."

    res = client.post(
        f"/api/subjects/{subject_id}/documents",
        files={"file": ("fake.docx", fake_docx, "application/octet-stream")},
    )
    assert res.status_code == 400
    data = res.json()
    assert data["code"] in ("UNSUPPORTED_TYPE", "PARSE_FAILED")
    assert "detail" in data


def test_api_upload_empty_file(client):
    subject_id = _create_subject(client)
    empty_bytes = b""

    res = client.post(
        f"/api/subjects/{subject_id}/documents",
        files={"file": ("empty.txt", empty_bytes, "text/plain")},
    )
    assert res.status_code == 400
    data = res.json()
    assert data["code"] == "EMPTY_CONTENT"
    assert "detail" in data


def test_api_upload_unsupported_extension(client):
    subject_id = _create_subject(client)
    content = b"Binary content"

    res = client.post(
        f"/api/subjects/{subject_id}/documents",
        files={"file": ("program.exe", content, "application/octet-stream")},
    )
    assert res.status_code == 400
    data = res.json()
    assert data["code"] == "UNSUPPORTED_TYPE"


def test_api_upload_zip_bomb(client):
    subject_id = _create_subject(client)
    bomb = create_zip_bomb_uncompressed()

    res = client.post(
        f"/api/subjects/{subject_id}/documents",
        files={"file": ("bomb.docx", bomb, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert res.status_code == 400
    data = res.json()
    assert data["code"] == "PARSE_FAILED"
    assert "Zip bomb" in data["detail"]


def test_api_upload_file_too_large(client, monkeypatch):
    subject_id = _create_subject(client)
    # Monkeypatch stream_read_and_validate default or test with a small limit
    # Để test thực tế mà không cần tạo file 21MB trong RAM, ta tạo 1 mock hoặc 1 file nhỏ với max_bytes test
    from backend.app import main

    orig_upload = main.MAX_FILE_BYTES
    try:
        main.MAX_FILE_BYTES = 500  # Giảm tạm xuống 500 bytes để test
        big_content = b"x" * 600
        res = client.post(
            f"/api/subjects/{subject_id}/documents",
            files={"file": ("large.txt", big_content, "text/plain")},
        )
        assert res.status_code == 413
        data = res.json()
        assert data["code"] == "FILE_TOO_LARGE"
        assert "detail" in data
    finally:
        main.MAX_FILE_BYTES = orig_upload
