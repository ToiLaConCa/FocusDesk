"""Pure text cleaning and page/slide segmentation for the document pipeline."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

_PAGE_MARKER_PATTERN = r"(?:\[\[\s*(?:Slide|Trang|Page)\s+\d+(?:\s*/\s*\d+)?\s*\]\]|\[\s*(?:Slide|Trang|Page)\s+\d+(?:\s*/\s*\d+)?\s*\])"
PAGE_MARKER_LINE_RE = re.compile(rf"^\s*{_PAGE_MARKER_PATTERN}\s*$", re.IGNORECASE)
PAGE_MARKER_PREFIX_RE = re.compile(rf"^\s*{_PAGE_MARKER_PATTERN}(?:\s*[:\-–—]\s*|\s+)(.+)$", re.IGNORECASE)
INLINE_MARKER_RE = re.compile(_PAGE_MARKER_PATTERN, re.IGNORECASE)

PAGE_NUMBER_LINE_RE = re.compile(
    r"^\s*(?:(?:[-–—|]\s*)?\d{1,4}(?:\s*/\s*\d{1,4})?(?:\s*[-–—|])?|(?:Page|Trang|Slide|pp?\.)\s+\d{1,4}(?:\s*(?:/|of|trên)\s*\d{1,4})?)\s*$",
    re.IGNORECASE,
)

MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((?:https?://|ftp://|mailto:)[^)]+\)", re.IGNORECASE)
URL_RE = re.compile(
    r"(?:https?://|ftp://|mailto:)[^\s<>)\"']+|(?<![A-Za-z0-9_./\\-])www\.[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+(?:/[^\s<>)\"']*)?",
    re.IGNORECASE,
)
EMAIL_RE = re.compile(
    r"(?<![A-Za-z0-9._%+-/@\\])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![A-Za-z0-9._%+-])"
)

_BULLET_PREFIX_RE = re.compile(r"^\s*(?:[-*•+]|\d+[.)])\s*")

_H1_RE = re.compile(r"^#\s+([^\s#].*)$")
_H2_PLUS_RE = re.compile(r"^#{2,6}\s+(.+)$")
_CHAPTER_WORD_RE = re.compile(
    r"^(?:chương|chuong|chapter|phần|phan)\s+(?:\d+(?:\.\d+)*|[IVXLCDM]+|i{1,3}|iv|vi{0,3}|ix|x)(?=$|\s|[:.\-–—])(?:\s*[:.\-–—]\s*(.*)|\s+(.*))?$",
    re.IGNORECASE,
)
_SECTION_WORD_RE = re.compile(
    r"^(?:mục|muc|bài|bai|section|chủ đề|chu de)\s+\d+(?:\.\d+)*(?=$|\s|[:.\-–—])(?:\s*[:.\-–—]\s*.*|\s+.*)?$",
    re.IGNORECASE,
)
_NUMBERED_HEADING_RE = re.compile(r"^\d+\.\d+(?:\.\d+)*[:.]?\s+[A-Za-zÀ-ỹ].{1,95}$")


@dataclass(frozen=True)
class CleanedPage:
    """Cleaned page/slide unit preserving paragraph breaks and slide/page boundaries."""

    paragraphs: list[str]
    has_boundary: bool
    skip_chunks: bool
    chapter_marker: str | None = None


def _strip_heading_decorations(line: str) -> str:
    cleaned = re.sub(r"^#{1,6}\s+", "", line.strip())
    if len(cleaned) >= 4 and cleaned.startswith("**") and cleaned.endswith("**"):
        cleaned = cleaned[2:-2].strip()
    return cleaned


def is_chapter_line(line: str) -> bool:
    """Return True if line is a chapter marker (Chương/Chapter/Phần/# H1)."""
    stripped = line.strip()
    if not stripped or len(stripped) > 120:
        return False
    if _H1_RE.match(stripped):
        return True

    inner = _strip_heading_decorations(stripped)
    if len(inner) > 120:
        return False
    m = _CHAPTER_WORD_RE.match(inner)
    if not m:
        return False

    words = inner.split()
    has_sep = any(ch in inner for ch in (":", "-", "–", "—")) or stripped.startswith("#")
    return has_sep or len(words) <= 10 or not inner.endswith(".")


def extract_chapter_title(line: str) -> str:
    """Extract normalized chapter title from a chapter line."""
    return _strip_heading_decorations(line)[:120]


def is_heading_line(line: str) -> bool:
    """Return True if line is a sub-chapter heading (## H2+, Mục/Bài/Section, 1.1 Title)."""
    stripped = line.strip()
    if not stripped or len(stripped) > 120 or is_chapter_line(stripped):
        return False
    if _H2_PLUS_RE.match(stripped):
        return True
    inner = _strip_heading_decorations(stripped)
    if _SECTION_WORD_RE.match(inner):
        words = inner.split()
        has_sep = any(ch in inner for ch in (":", "-", "–", "—"))
        return has_sep or len(words) <= 10 or not inner.endswith(".")
    if _NUMBERED_HEADING_RE.match(inner):
        return not inner.endswith(".") or (len(inner) <= 60 and len(inner.split()) <= 8)
    return False


def extract_heading_title(line: str) -> str:
    """Extract normalized heading title from a heading line."""
    return _strip_heading_decorations(line)[:120]


def derive_chapter_from_filename(filename: str | None) -> str:
    """Derive default chapter label from document filename when no chapter marker exists."""
    raw = (filename or "").strip()
    if not raw:
        return "Nội dung chung"
    stem = Path(raw).stem.strip()
    return stem or raw


def _clean_line_urls_and_emails(line: str) -> tuple[str | None, bool]:
    """Strip URLs/emails from a line; return (cleaned_line_or_None, was_link_line)."""
    has_md_link = bool(MD_LINK_RE.search(line))
    has_url = bool(URL_RE.search(line))
    has_email = bool(EMAIL_RE.search(line))

    if not (has_md_link or has_url or has_email):
        return line, False

    without_bullet = _BULLET_PREFIX_RE.sub("", line).strip()
    if MD_LINK_RE.fullmatch(without_bullet):
        return None, True

    # Inspect what remains if all URLs/emails/markdown-links are removed
    stripped_links = MD_LINK_RE.sub("", without_bullet)
    stripped_links = URL_RE.sub("", stripped_links)
    stripped_links = EMAIL_RE.sub("", stripped_links)
    rem = re.sub(r"[\s:;\-–—|,()\[\]<>]+", " ", stripped_links).strip()
    rem_raw = re.sub(r"\s+", " ", stripped_links).strip()

    if not rem:
        return None, True
    if rem_raw.endswith((":", "-", "–", "—")):
        return None, True
    if len(rem.split()) <= 5 and not re.search(r"[.!?]$", rem_raw):
        return None, True

    # Real prose line containing an inline URL/email: keep prose, strip URL/email tokens
    def _md_repl(match: re.Match[str]) -> str:
        label = match.group(1).strip()
        if URL_RE.fullmatch(label) or EMAIL_RE.fullmatch(label):
            return ""
        return label

    cleaned = MD_LINK_RE.sub(_md_repl, line)
    cleaned = URL_RE.sub("", cleaned)
    cleaned = EMAIL_RE.sub("", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    if not cleaned:
        return None, True
    return cleaned, False


def _split_raw_pages(text: str) -> tuple[list[list[str]], bool]:
    normalized = re.sub(r"\r\n?", "\n", text)
    if not normalized.strip():
        return [], False

    pages: list[list[str]] = []
    current: list[str] = []
    has_boundaries = False

    for raw_line in normalized.split("\n"):
        if "\f" in raw_line:
            parts = raw_line.split("\f")
            for idx, part in enumerate(parts):
                if idx > 0:
                    has_boundaries = True
                    pages.append(current)
                    current = []
                if part or idx == 0:
                    current.append(part)
            continue

        if PAGE_MARKER_LINE_RE.match(raw_line):
            has_boundaries = True
            if current:
                pages.append(current)
                current = []
            continue

        prefix_match = PAGE_MARKER_PREFIX_RE.match(raw_line)
        if prefix_match:
            has_boundaries = True
            if current:
                pages.append(current)
                current = []
            current.append(prefix_match.group(1))
            continue

        current.append(raw_line)

    if current or not pages:
        pages.append(current)

    return pages, has_boundaries


def _is_edge_candidate(line: str) -> bool:
    s = line.strip()
    if not s or len(s) > 120:
        return False
    if "|" in s or s.startswith("[Ghi chú:"):
        return False
    return not (is_chapter_line(s) or is_heading_line(s))


def _norm_key(line: str) -> str:
    return re.sub(r"\s+", " ", line).strip().casefold()


def _remove_repeated_headers_footers(page_lines_list: list[list[str]]) -> list[list[str]]:
    """Remove lines repeated at page/slide top/bottom edges across most pages (N >= 3)."""
    num_pages = len(page_lines_list)
    if num_pages < 3:
        return page_lines_list

    top_counts: dict[str, int] = {}
    bottom_counts: dict[str, int] = {}
    any_edge_counts: dict[str, int] = {}

    for lines in page_lines_list:
        nonempty = [ln.strip() for ln in lines if ln.strip()]
        if not nonempty:
            continue
        top_keys = {_norm_key(ln) for ln in nonempty[:2] if _is_edge_candidate(ln)}
        bottom_keys = {_norm_key(ln) for ln in nonempty[-2:] if _is_edge_candidate(ln)}
        for k in top_keys:
            top_counts[k] = top_counts.get(k, 0) + 1
        for k in bottom_keys:
            bottom_counts[k] = bottom_counts.get(k, 0) + 1
        for k in top_keys | bottom_keys:
            any_edge_counts[k] = any_edge_counts.get(k, 0) + 1

    threshold = 2 if num_pages == 3 else max(3, math.ceil(num_pages * 0.6))
    repeated_keys: set[str] = set()
    if num_pages == 3:
        for k, cnt in top_counts.items():
            if cnt >= threshold:
                repeated_keys.add(k)
        for k, cnt in bottom_counts.items():
            if cnt >= threshold:
                repeated_keys.add(k)
    else:
        for k, cnt in any_edge_counts.items():
            if cnt >= threshold:
                repeated_keys.add(k)

    if not repeated_keys:
        return page_lines_list

    result: list[list[str]] = []
    for lines in page_lines_list:
        nonempty_indices = [idx for idx, ln in enumerate(lines) if ln.strip()]
        edge_indices = set(nonempty_indices[:2]) | set(nonempty_indices[-2:])
        filtered = [
            ln
            for idx, ln in enumerate(lines)
            if not (idx in edge_indices and _norm_key(ln) in repeated_keys)
        ]
        result.append(filtered)
    return result


def _is_title_only_slide(nonempty: list[str]) -> bool:
    if not nonempty:
        return True
    if any("|" in ln or ln.strip().startswith("[Ghi chú:") for ln in nonempty):
        return False

    if len(nonempty) == 1:
        line = nonempty[0].strip()
        if is_chapter_line(line) or is_heading_line(line):
            return True
        words = line.split()
        return len(words) <= 12 and (not re.search(r"[.!?]$", line) or len(line) < 80)

    if len(nonempty) == 2:
        l0, l1 = nonempty[0].strip(), nonempty[1].strip()
        total_chars = len(l0) + len(l1)
        return (
            len(l0.split()) <= 12
            and len(l1.split()) <= 8
            and not re.search(r"[.!?]$", l1)
            and total_chars < 80
        )

    return False


def _is_link_list_slide(nonempty: list[str], link_lines_removed: int) -> bool:
    if link_lines_removed == 0:
        return False
    if not nonempty or len(nonempty) == 1:
        return True

    first = nonempty[0].strip()
    first_is_title = len(first.split()) <= 10 and not first.endswith((".", "!", "?"))
    body_lines = nonempty[1:] if first_is_title else nonempty
    if not body_lines:
        return True

    prose_chars = sum(len(ln.strip()) for ln in body_lines if len(ln.split()) >= 6)
    return link_lines_removed >= 2 and len(body_lines) <= link_lines_removed and prose_chars < 80


def _lines_to_paragraphs(lines: list[str]) -> list[str]:
    paragraphs: list[str] = []
    buf: list[str] = []
    for ln in lines:
        stripped = ln.strip()
        if not stripped:
            if buf:
                paragraphs.append("\n".join(buf))
                buf = []
        else:
            buf.append(stripped)
    if buf:
        paragraphs.append("\n".join(buf))
    return paragraphs


def clean_pages(text: str) -> list[CleanedPage]:
    """Clean raw extracted text into page/slide units while preserving boundaries."""
    raw_pages, has_boundaries = _split_raw_pages(text)
    if not raw_pages:
        return []

    first_pass_pages: list[list[str]] = []
    link_counts: list[int] = []

    for raw_lines in raw_pages:
        cleaned_lines: list[str] = []
        removed_links = 0
        for raw_ln in raw_lines:
            ln = INLINE_MARKER_RE.sub("", raw_ln).strip()
            if not ln:
                # Keep blank line separator only if previous line wasn't blank
                if cleaned_lines and cleaned_lines[-1] != "":
                    cleaned_lines.append("")
                continue
            if PAGE_NUMBER_LINE_RE.match(ln):
                continue
            cleaned_ln, was_link = _clean_line_urls_and_emails(ln)
            if was_link:
                removed_links += 1
                continue
            if cleaned_ln is not None:
                cleaned_lines.append(cleaned_ln)

        first_pass_pages.append(cleaned_lines)
        link_counts.append(removed_links)

    if has_boundaries:
        after_hf_pages = _remove_repeated_headers_footers(first_pass_pages)
    else:
        after_hf_pages = first_pass_pages

    result: list[CleanedPage] = []
    for lines, removed_links in zip(after_hf_pages, link_counts):
        nonempty = [ln for ln in lines if ln.strip()]
        chapter_marker: str | None = None
        for ln in nonempty:
            if is_chapter_line(ln):
                chapter_marker = extract_chapter_title(ln)
                break

        skip_chunks = False
        if has_boundaries:
            if _is_link_list_slide(nonempty, removed_links) or _is_title_only_slide(nonempty):
                skip_chunks = True
        elif not nonempty:
            skip_chunks = True

        paragraphs = [] if skip_chunks else _lines_to_paragraphs(lines)
        result.append(
            CleanedPage(
                paragraphs=paragraphs,
                has_boundary=has_boundaries,
                skip_chunks=skip_chunks,
                chapter_marker=chapter_marker,
            )
        )

    return result


def clean_text(text: str) -> str:
    """Return cleaned document text with markers, links, page numbers, and repeated headers/footers removed."""
    pages = clean_pages(text)
    sections: list[str] = []
    for page in pages:
        if page.skip_chunks or not page.paragraphs:
            continue
        sections.append("\n\n".join(page.paragraphs))
    return "\n\n".join(sections).strip()
