"""Questions of the rule generator for one document (CONTRACT C27, C28). The only module that imports backend.qgen, but for the file readers parser.py shares with it."""

import io
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pypdf
from pypdf.errors import FileNotDecryptedError

from backend.qgen import KhongDocDuoc, doc_file, sinh_tai_lieu
from backend.qgen.sinh_cau_hoi import bo_dau_trang, dat_tieu_de, noi_dong, trang_pdf

from ..parser import PDF_PASSWORD_DETAIL, ParserError, reject_if_scanned_pdf, validate_zip_structure
from .doc_parts import LONG_WORDS, Part, divide
from .textclean import derive_chapter_from_filename

UnreadableDocument = KhongDocDuoc  # Its text is a Vietnamese sentence for the student.

GEN_SOURCE = "offline-fallback"  # What the older columns and devices know: made without AI.


@dataclass(frozen=True)
class DocumentText:
    text: str
    pages: Sequence[int] = ()  # where each page of a PDF begins in the text
    contents: Sequence[tuple[int, str]] = ()  # (page from 1, title): the PDF's own table of contents
    marked: str = ""  # a PDF as parser.parse_pdf returns it, so nobody reads it twice

    def parts(self, filename: str) -> list[Part]:
        return divide(self.text, derive_chapter_from_filename(filename), self.pages, self.contents)


def read_document(path: Path, content: bytes, ext: str) -> DocumentText:
    """The text of a stored file. Packed formats are checked for zip bombs before anything unpacks them."""
    if ext in ("docx", "pptx"):
        validate_zip_structure(content)
    if ext == "pdf":
        return _read_pdf(path, content)
    if ext == "markdown":  # The generator knows it only as .md.
        return DocumentText(unicodedata.normalize("NFC", content.decode("utf-8-sig", "replace")))
    return DocumentText(doc_file(path))


def _read_pdf(path: Path, content: bytes) -> DocumentText:
    try:
        raw = trang_pdf(content)
    except FileNotDecryptedError as error:
        raise ParserError(code="PDF_PASSWORD", detail=PDF_PASSWORD_DETAIL, status_code=400) from error
    except Exception:
        doc_file(path)  # Fails for the same reason, with the sentence for the student.
        raise
    reject_if_scanned_pdf(raw, content)
    if not any(page.strip() for page in raw):
        raise ParserError(
            code="EMPTY_CONTENT",
            detail="File không có nội dung chữ để tạo câu hỏi.",
            status_code=400,
        )
    text, pages = "", []
    for page in dat_tieu_de(bo_dau_trang(raw)):
        pages.append(len(text))
        if page.strip():
            text += unicodedata.normalize("NFC", noi_dong(page)) + "\n\n"
    marked = "\n\n".join(f"[Trang {number}]\n{page.strip()}" for number, page in enumerate(raw, 1) if page.strip())
    return DocumentText(text, pages, _contents(content), marked)


def _contents(content: bytes) -> list[tuple[int, str]]:
    """The highest level of the table of contents that has two entries or more; [] when the file has none that can be used."""
    try:
        reader = pypdf.PdfReader(io.BytesIO(content))
        level = reader.outline
        while level:
            entries = [entry for entry in level if not isinstance(entry, list)]
            if len(entries) >= 2:
                found = [(reader.get_destination_page_number(entry), str(entry.title or "").strip()) for entry in entries]
                return [(page + 1, title) for page, title in found if page is not None and page >= 0 and title]
            level = next((entry for entry in level if isinstance(entry, list)), None)
    except Exception:  # noqa: BLE001 - a broken table of contents is the same as none: pages are used instead
        return []
    return []


def windows(parts: Sequence[Mapping[str, Any]]) -> list[list[Mapping[str, Any]]]:
    """Neighbouring parts read together, up to the size the generator reads at once: its terms and wrong choices come
    from the whole window, so a short part alone would get fewer and worse questions.
    """
    found: list[list[Mapping[str, Any]]] = []
    size = 0
    for part in parts:
        if not found or size + part["so_tu"] > LONG_WORDS:
            found.append([])
            size = 0
        found[-1].append(part)
        size += part["so_tu"]
    return found


def _kind(item: Mapping[str, Any]) -> str:
    if item["dang"] == "thẻ nhớ":
        return "lat_the"
    if item["dang"] == "liệt kê":
        return "liet_ke"
    return "trac_nghiem" if len(item["chon"]) == 4 else "tu_go"


def _shingles(text: str) -> set[tuple[str, ...]]:
    """The runs of three words of a text (all its words when it is shorter)."""
    words = unicodedata.normalize("NFC", text).replace("*", "").lower().split()
    return {tuple(words[i:i + 3]) for i in range(max(1, len(words) - 2))}


Places = Sequence[tuple[int, set[tuple[str, ...]]]]


def places(texts: Iterable[tuple[int, str]]) -> Places:
    return [(place_id, _shingles(text)) for place_id, text in texts]


def nearest(sentence: str, found: Places) -> int:
    """The place that shares most with the sentence: the one that holds it, if there is one. The first of equals."""
    wanted = _shingles(sentence)
    return max(found, key=lambda place: len(wanted & place[1]))[0]


def make_questions(text: str, chunks: Places, parts: Places) -> tuple[list[dict[str, Any]], str]:
    """(rows for the questions table, best first; the generator's message). Slow: a second or two for a window."""
    items, message = sinh_tai_lieu(text)
    return [
        {
            "chunk_id": nearest(item["nguon"], chunks),
            "phan_id": nearest(item["nguon"], parts),
            "question": item["hoi"],
            "options": item["chon"],
            "correct_index": item["chon"].index(item["dap_an"]),
            "answer": item["dap_an"],
            "source_excerpt": item["nguon"],
            "dang": _kind(item),
        }
        for item in items
    ], message
