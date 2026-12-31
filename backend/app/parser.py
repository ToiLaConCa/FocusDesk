import inspect
import io
import re
import unicodedata
import uuid
import zipfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple

import docx
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph
from pptx import Presentation
from pypdf import PdfReader
from pypdf.errors import FileNotDecryptedError

from backend.qgen.khung_chu import mo_khung, smartart
from backend.qgen.sinh_cau_hoi import bo_dau_trang, cac_hinh, dat_tieu_de, noi_dong, sinh_tai_lieu

from .logic.textclean import (
    clean_pages,
    derive_chapter_from_filename,
    extract_chapter_title,
    extract_heading_title,
    is_chapter_line,
    is_heading_line,
)


class ParserError(Exception):
    def __init__(self, code: str, detail: str, status_code: int = 400):
        self.code = code
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


ZIP_MAGIC_BYTES = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
MAX_ZIP_UNCOMPRESSED_BYTES = 100 * 1024 * 1024  # 100MB
MAX_ZIP_ENTRIES = 5000


def stored_name(filename: str) -> str:
    """The name of an uploaded file on the disk: unique and plain ASCII. The name the student gave it is kept in the database."""
    given = Path(filename)
    plain = unicodedata.normalize("NFKD", given.stem.replace("đ", "d").replace("Đ", "D")).encode("ascii", "ignore").decode()
    stem = re.sub(r"[^A-Za-z0-9-]+", "_", plain).strip("_")[:60]
    return f"{uuid.uuid4().hex[:8]}_{stem or 'tai_lieu'}{given.suffix.lower()}"


async def stream_read_and_validate(
    file_obj: Any,
    max_bytes: int = 20 * 1024 * 1024,
    chunk_size: int = 64 * 1024,
) -> bytes:
    """
    Đọc file_obj theo chunks (mặc định 64KB), kiểm tra giới hạn kích thước dung lượng.
    Hỗ trợ cả async UploadFile và đối tượng file-like đồng bộ (BytesIO, SpooledTemporaryFile...).
    """
    read_fn = getattr(file_obj, "read", None)
    if read_fn is None:
        raise ValueError("file_obj must have a read method")

    is_async = inspect.iscoroutinefunction(read_fn)
    buffer = bytearray()
    total_read = 0

    while True:
        if is_async:
            chunk = await read_fn(chunk_size)
        else:
            chunk = read_fn(chunk_size)

        if not chunk:
            break

        total_read += len(chunk)
        if total_read > max_bytes:
            raise ParserError(
                code="FILE_TOO_LARGE",
                detail=f"Dung lượng file vượt quá giới hạn tối đa {max_bytes // (1024 * 1024)}MB.",
                status_code=413,
            )
        buffer.extend(chunk)

    data = bytes(buffer)
    if len(data) == 0:
        raise ParserError(
            code="EMPTY_CONTENT",
            detail="File rỗng (0 bytes).",
            status_code=400,
        )
    return data


def validate_zip_structure(file_bytes: bytes) -> None:
    """
    Kiểm tra magic bytes ZIP và phòng chống zip bomb trước khi giải nén / parse docx / pptx.
    """
    if len(file_bytes) < 4 or file_bytes[:4] not in ZIP_MAGIC_BYTES:
        raise ParserError(
            code="UNSUPPORTED_TYPE",
            detail="File không phải định dạng office/zip hợp lệ (magic bytes không khớp).",
            status_code=400,
        )

    try:
        with zipfile.ZipFile(io.BytesIO(file_bytes), "r") as zf:
            infolist = zf.infolist()
            if len(infolist) > MAX_ZIP_ENTRIES:
                raise ParserError(
                    code="PARSE_FAILED",
                    detail=f"Zip bomb detected: số lượng entry vượt giới hạn ({len(infolist)} > {MAX_ZIP_ENTRIES}).",
                    status_code=400,
                )
            total_uncompressed = sum(info.file_size for info in infolist)
            if total_uncompressed > MAX_ZIP_UNCOMPRESSED_BYTES:
                raise ParserError(
                    code="PARSE_FAILED",
                    detail=f"Zip bomb detected: kích thước giải nén vượt giới hạn ({total_uncompressed} > {MAX_ZIP_UNCOMPRESSED_BYTES}).",
                    status_code=400,
                )
    except ParserError:
        raise
    except Exception as e:
        raise ParserError(
            code="PARSE_FAILED",
            detail=f"File nén hỏng hoặc không đọc được: {e}",
            status_code=400,
        )


def parse_docx(file_bytes: bytes) -> tuple[str, list[str]]:
    """
    Trích xuất văn bản từ file DOCX:
    - Heading style -> '# <text>', '## <text>'
    - Paragraph thường -> giữ text
    - Bảng -> 'col1 | col2 | col3'
    """
    validate_zip_structure(file_bytes)
    try:
        doc = mo_khung(docx.Document(io.BytesIO(file_bytes)))
    except Exception as e:
        raise ParserError(
            code="PARSE_FAILED",
            detail=f"Không đọc được nội dung docx: {e}",
            status_code=400,
        )

    parts: list[str] = []
    warnings: list[str] = []

    for child in doc.element.body.iterchildren():
        if isinstance(child, CT_P):
            p = Paragraph(child, doc)
            text = p.text.strip()
            if not text:
                continue
            style_name = p.style.name if p.style else ""
            if "Heading" in style_name:
                m = re.search(r"Heading\s*(\d+)", style_name, re.IGNORECASE)
                level = int(m.group(1)) if m else 1
                level = min(max(level, 1), 6)
                parts.append(f"{'#' * level} {text}")
            else:
                parts.append(text)
        elif isinstance(child, CT_Tbl):
            tbl = Table(child, doc)
            table_lines: list[str] = []
            for row in tbl.rows:
                cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                if any(cells):
                    table_lines.append(" | ".join(cells))
            if table_lines:
                parts.append("\n".join(table_lines))

    full_text = "\n\n".join(parts).strip()
    if not full_text:
        raise ParserError(
            code="EMPTY_CONTENT",
            detail="Tài liệu docx không có nội dung chữ.",
            status_code=400,
        )
    return full_text, warnings


def parse_pptx(file_bytes: bytes) -> tuple[str, list[str]]:
    """
    Trích xuất văn bản từ file PPTX:
    - Duyệt từng slide (1-indexed): '[Slide {i}]'
    - Lấy tiêu đề, body text, tables
    - Lấy speaker notes nếu có: '[Ghi chú: <text>]'
    - Cảnh báo slide chỉ có ảnh hoặc không chứa text vào warnings
    """
    validate_zip_structure(file_bytes)
    try:
        prs = Presentation(io.BytesIO(file_bytes))
    except Exception as e:
        raise ParserError(
            code="PARSE_FAILED",
            detail=f"Không đọc được nội dung pptx: {e}",
            status_code=400,
        )

    slides_content: list[str] = []
    warnings: list[str] = []

    for idx, slide in enumerate(prs.slides, start=1):
        slide_texts: list[str] = []

        for shape in cac_hinh(slide.shapes):
            if shape.has_text_frame:
                txt = shape.text_frame.text.strip()
                if txt:
                    slide_texts.append(txt)
            elif shape.has_table:
                tbl_lines = []
                for row in shape.table.rows:
                    cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                    if any(cells):
                        tbl_lines.append(" | ".join(cells))
                if tbl_lines:
                    slide_texts.append("\n".join(tbl_lines))
            elif diagram := smartart(slide.part, shape._element):
                slide_texts.append("\n".join(diagram))

        notes_text = ""
        try:
            if slide.has_notes_slide and slide.notes_slide and slide.notes_slide.notes_text_frame:
                notes_text = slide.notes_slide.notes_text_frame.text.strip()
        except Exception:
            notes_text = ""

        has_text = bool(slide_texts) or bool(notes_text)
        if not has_text:
            warnings.append(f"Slide {idx} chỉ có ảnh, bỏ qua")
            continue

        slide_lines = [f"[Slide {idx}]"]
        if slide_texts:
            slide_lines.append("\n".join(slide_texts))
        if notes_text:
            slide_lines.append(f"[Ghi chú: {notes_text}]")

        slides_content.append("\n".join(slide_lines))

    full_text = "\n\n".join(slides_content).strip()
    if not full_text:
        raise ParserError(
            code="EMPTY_CONTENT",
            detail="Tài liệu pptx không có nội dung chữ.",
            status_code=400,
        )

    return full_text, warnings


SCANNED_PDF_DETAIL = (
    "Tệp này là PDF dạng ảnh scan, không có lớp chữ. FocusDesk chạy offline nên "
    "chưa đọc được chữ trong ảnh. Hãy dùng bản PDF bôi đen được chữ, hoặc gõ lại "
    "ý chính thành ghi chú rồi nạp."
)
PDF_TOO_LITTLE_DETAIL = (
    "PDF này có quá ít chữ để tạo câu hỏi (hoặc tệp là ảnh chụp/scan chưa đọc được ở chế độ offline). "
    "Hãy bổ sung nội dung có chữ rồi nạp lại."
)
PDF_PASSWORD_DETAIL = (
    "PDF này cần mật khẩu để mở. Hãy mở bằng mật khẩu, lưu hoặc in ra một bản PDF không có mật khẩu rồi nạp lại."
)
_MAX_XOBJECT_DEPTH = 8
MIN_PAGE_LETTERS = 40  # one page of real text is enough to read the file
MIN_PDF_WORDS = 40  # with this many words the file is always read; under it the generator is asked


def _resolve_pdf_obj(obj: Any) -> Any:
    return obj.get_object() if hasattr(obj, "get_object") else obj


def _resources_have_image(resources: Any, depth: int, seen: set[int]) -> bool:
    """Inspect /Resources /XObject (/Subtype /Image, and /Form up to depth) without decoding."""
    try:
        res = _resolve_pdf_obj(resources)
        if not isinstance(res, Mapping):
            return False
        xobjects = _resolve_pdf_obj(res.get("/XObject"))
        if not isinstance(xobjects, Mapping):
            return False
        for raw_xobj in xobjects.values():
            try:
                xobj = _resolve_pdf_obj(raw_xobj)
                if not isinstance(xobj, Mapping):
                    continue
                subtype = str(_resolve_pdf_obj(xobj.get("/Subtype")) or "")
                if subtype == "/Image":
                    return True
                if subtype == "/Form" and depth < _MAX_XOBJECT_DEPTH:
                    obj_id = id(xobj)
                    if obj_id in seen:
                        continue
                    seen.add(obj_id)
                    if _resources_have_image(xobj.get("/Resources"), depth + 1, seen):
                        return True
            except Exception:
                continue
    except Exception:
        return False
    return False


def _page_has_image(page: Any) -> bool:
    """Return True if a PDF page references an image XObject; broken pages count as no image."""
    try:
        resources = page.get_inherited("/Resources") if hasattr(page, "get_inherited") else page.get("/Resources")
        return _resources_have_image(resources, depth=0, seen=set())
    except Exception:
        return False


def reject_if_scanned_pdf(
    raw_pages: Sequence[str],
    file_bytes: bytes,
    reader: PdfReader | None = None,
) -> None:
    """Refuse scanned PDFs (CONTRACT C39): no page reaches 40 letters, the whole file has under 40 words,
    the generator finds no question in it, and >= half of the pages have images."""
    if not raw_pages:
        return
    cleaned = bo_dau_trang(list(raw_pages))
    if sum(len(page.split()) for page in dat_tieu_de(cleaned)) >= MIN_PDF_WORDS or any(sum(ch.isalpha() for ch in page) >= MIN_PAGE_LETTERS for page in cleaned):
        return
    text = "\n\n".join(unicodedata.normalize("NFC", noi_dong(page)) for page in dat_tieu_de(cleaned) if page.strip())
    if text and sinh_tai_lieu(text)[0]:  # the generator itself says whether there is something to ask
        return
    pdf_reader = reader
    if pdf_reader is None:
        try:
            pdf_reader = PdfReader(io.BytesIO(file_bytes))
        except Exception:
            return
    try:
        pdf_pages = list(pdf_reader.pages)
    except Exception:
        return
    if not pdf_pages:
        return
    image_pages = sum(1 for page in pdf_pages if _page_has_image(page))
    if image_pages * 2 >= len(pdf_pages):
        if any(ch.isalpha() for ch in text):
            raise ParserError(code="PDF_TOO_LITTLE_TEXT", detail=PDF_TOO_LITTLE_DETAIL, status_code=400)
        raise ParserError(code="SCANNED_PDF", detail=SCANNED_PDF_DETAIL, status_code=400)


def parse_pdf(file_bytes: bytes) -> tuple[str, list[str]]:
    """Trích xuất văn bản từ file PDF."""
    try:
        reader = PdfReader(io.BytesIO(file_bytes))
        raw_pages = [page.extract_text() or "" for page in reader.pages]
        reject_if_scanned_pdf(raw_pages, file_bytes, reader=reader)
        pages = [
            f"[Trang {idx + 1}]\n{txt.strip()}"
            for idx, txt in enumerate(raw_pages)
            if txt.strip()
        ]
        full_text = "\n\n".join(pages).strip()
        if not full_text:
            raise ParserError(
                code="EMPTY_CONTENT",
                detail="File không có nội dung chữ để tạo câu hỏi.",
                status_code=400,
            )
        return full_text, []
    except ParserError:
        raise
    except FileNotDecryptedError:
        raise ParserError(
            code="PDF_PASSWORD",
            detail=PDF_PASSWORD_DETAIL,
            status_code=400,
        )
    except Exception as e:
        raise ParserError(
            code="PARSE_FAILED",
            detail=f"Không đọc được nội dung PDF: {e}",
            status_code=400,
        )


def parse_text(file_bytes: bytes) -> tuple[str, list[str]]:
    """Trích xuất văn bản từ file thuần văn bản (MD, TXT)."""
    try:
        txt = file_bytes.decode("utf-8", errors="ignore").strip()
    except Exception as e:
        raise ParserError(
            code="PARSE_FAILED",
            detail=f"Không đọc được nội dung text: {e}",
            status_code=400,
        )
    if not txt:
        raise ParserError(
            code="EMPTY_CONTENT",
            detail="File không có nội dung chữ.",
            status_code=400,
        )
    return txt, []


def parse_document(file_bytes: bytes, ext: str) -> tuple[str, list[str]]:
    """
    Router phân giải nội dung tài liệu theo đuôi mở rộng.
    """
    clean_ext = ext.lower().lstrip(".")
    if clean_ext == "docx":
        return parse_docx(file_bytes)
    elif clean_ext == "pptx":
        return parse_pptx(file_bytes)
    elif clean_ext == "pdf":
        return parse_pdf(file_bytes)
    elif clean_ext in ("md", "markdown", "txt"):
        return parse_text(file_bytes)
    else:
        raise ParserError(
            code="UNSUPPORTED_TYPE",
            detail=f"Định dạng .{clean_ext} không được hỗ trợ. Chỉ hỗ trợ pdf, md, markdown, txt, docx, pptx.",
            status_code=400,
        )


def extract_text_from_file(file_path: Path, file_ext: str) -> str:
    """Hàm tương thích ngược với code cũ."""
    content = file_path.read_bytes()
    text, _ = parse_document(content, file_ext)
    return text


class TextChunk(NamedTuple):
    chapter: str
    heading: str
    content: str


def _is_slide_title_line(line: str) -> bool:
    s = line.strip()
    if not s or len(s) > 100 or len(s.split()) > 12:
        return False
    if "|" in s or s.startswith(("-", "*", "•", "[Ghi chú:")):
        return False
    if re.match(r"^\d+[.)]\s+", s):
        return False
    if is_chapter_line(s) or is_heading_line(s):
        return False
    return not s.endswith((".", "!", "?"))


def chunk_text(
    text: str,
    max_chars: int = 850,
    overlap: int = 100,
    filename: str = "",
) -> list[TextChunk]:
    """
    Làm sạch văn bản và tách thành các chunk theo thứ tự: chương -> tiêu đề -> slide/trang.
    Không gộp vượt quá ranh giới chương hoặc ranh giới slide/trang.
    """
    pages = clean_pages(text)
    if not pages:
        return []

    default_chapter = derive_chapter_from_filename(filename)
    current_chapter = default_chapter
    current_heading = default_chapter
    chunks: list[TextChunk] = []

    buffer = ""
    buffer_has_body = False

    def _flush() -> None:
        nonlocal buffer, buffer_has_body
        if buffer_has_body and buffer.strip():
            chunks.append(TextChunk(current_chapter, current_heading, buffer.strip()))
        buffer = ""
        buffer_has_body = False

    def _append_body(body_text: str) -> None:
        nonlocal buffer, buffer_has_body
        body = body_text.strip()
        if not body:
            return
        sep = "\n" if (buffer and not buffer_has_body) else "\n\n"
        candidate = f"{buffer}{sep}{body}".strip() if buffer else body
        if len(candidate) <= max_chars:
            buffer = candidate
            buffer_has_body = True
            return

        if buffer and buffer_has_body:
            _flush()
            tail = chunks[-1].content[-overlap:] if overlap > 0 and len(chunks[-1].content) > overlap else ""
            with_tail = f"{tail}\n\n{body}".strip() if tail else body
            if len(with_tail) <= max_chars:
                buffer = with_tail
                buffer_has_body = True
                return

        # Either buffer only held a heading or body itself exceeds max_chars
        heading_prefix = f"{buffer}\n" if (buffer and not buffer_has_body) else ""
        full_body = f"{heading_prefix}{body}".strip()
        buffer = ""
        buffer_has_body = False

        if len(full_body) <= max_chars:
            buffer = full_body
            buffer_has_body = True
            return

        step = max(1, max_chars - max(0, overlap))
        for i in range(0, len(full_body), step):
            piece = full_body[i : i + max_chars].strip()
            if piece and (len(piece) > 40 or i == 0):
                chunks.append(TextChunk(current_chapter, current_heading, piece))

    for page in pages:
        if page.skip_chunks:
            _flush()
            if page.chapter_marker:
                current_chapter = page.chapter_marker
                current_heading = current_chapter
            continue

        all_page_lines = [ln for para in page.paragraphs for ln in para.splitlines() if ln.strip()]
        slide_title_consumed = False

        for para_idx, para in enumerate(page.paragraphs):
            lines = [ln.strip() for ln in para.splitlines() if ln.strip()]
            body_acc: list[str] = []

            for line_idx, line in enumerate(lines):
                if is_chapter_line(line):
                    if body_acc:
                        _append_body("\n".join(body_acc))
                        body_acc = []
                    _flush()
                    current_chapter = extract_chapter_title(line)
                    current_heading = current_chapter
                    buffer = line
                    buffer_has_body = False
                elif is_heading_line(line):
                    if body_acc:
                        _append_body("\n".join(body_acc))
                        body_acc = []
                    _flush()
                    current_heading = extract_heading_title(line)
                    buffer = line
                    buffer_has_body = False
                elif (
                    page.has_boundary
                    and not slide_title_consumed
                    and para_idx == 0
                    and line_idx == 0
                    and len(all_page_lines) >= 2
                    and _is_slide_title_line(line)
                ):
                    slide_title_consumed = True
                    _flush()
                    current_heading = line[:120]
                    buffer = line
                    buffer_has_body = False
                else:
                    body_acc.append(line)

            if body_acc:
                _append_body("\n".join(body_acc))

        if page.has_boundary:
            _flush()

    _flush()

    filtered = [c for c in chunks if len(c.content) >= 40]
    return filtered if filtered else chunks
