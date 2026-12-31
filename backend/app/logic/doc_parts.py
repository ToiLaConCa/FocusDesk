"""Divide the text of a document into parts to learn one by one (CONTRACT C28). Pure: no file, no database.

A part is a slice of the text: the parts follow each other and hold every character once.
"""

import re
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

from .textclean import extract_chapter_title, extract_heading_title, is_chapter_line, is_heading_line

LONG_WORDS = 2500  # The size a part should not go much over.
SHORT_WORDS = 400  # Shorter than this joins its neighbour of the same chapter.
MOST_WORDS = LONG_WORDS + SHORT_WORDS  # Longer than this is cut again: room for a short neighbour.
_DEEP_HEADING = re.compile(r"^##+\s", re.M)
_TOP_HEADING = re.compile(r"^#\s")
_PARAGRAPH = re.compile(r"\n[ \t]*\n\s*")
_LINE = re.compile(r"\n")


@dataclass(frozen=True)
class Part:
    title: str
    start: int
    end: int
    words: int
    first_page: int | None = None
    last_page: int | None = None


@dataclass
class _Section:
    start: int
    title: str
    chapter: int
    end: int = 0
    words: int = 0


def _count(text: str, start: int, end: int) -> int:
    return len(text[start:end].split())


def _from_headings(text: str) -> list[_Section]:
    """A section starts at every heading. Word files and slides mark all their headings with one `#`: then only
    "Chương 2", "Chapter 2"… start a chapter. With `##` in the text, `#` does too.
    """
    tops_are_chapters = bool(_DEEP_HEADING.search(text))
    sections: list[_Section] = []
    chapter, position = 0, 0
    for line in text.splitlines(keepends=True):
        title = ""
        if is_chapter_line(line):
            title = extract_chapter_title(line)
            if tops_are_chapters or not _TOP_HEADING.match(line) or is_chapter_line(title):
                # What stands before the first chapter (cover, preface) belongs to it.
                chapter += bool(sections) and any(s.chapter == chapter and s.title for s in sections)
        elif is_heading_line(line):
            title = extract_heading_title(line)
        if title or not sections:
            sections.append(_Section(position, title, chapter))
        position += len(line)
    return sections


def _join_short(sections: list[_Section]) -> list[_Section]:
    joined: list[_Section] = []
    for section in sections:
        before = joined[-1] if joined else None
        if before and before.chapter == section.chapter and (before.words < SHORT_WORDS or section.words < SHORT_WORDS) \
                and before.words + section.words <= MOST_WORDS:
            before.end, before.words = section.end, before.words + section.words
            before.title = before.title or section.title
        else:
            joined.append(section)
    return joined


def _cut(text: str, section: _Section, stops: Sequence[int]) -> list[tuple[int, int]]:
    """Slices of about the same size of a long section, cut where a page, else a paragraph, else a line begins."""
    pieces = -(-section.words // LONG_WORDS) if section.words > MOST_WORDS else 1
    if pieces < 2:
        return [(section.start, section.end)]
    inside = [stop for stop in stops if section.start < stop < section.end]
    if len(inside) < pieces - 1:
        inside = [match.end() for match in _PARAGRAPH.finditer(text, section.start, section.end)]
    if len(inside) < pieces - 1 or max(
        _count(text, a, b) for a, b in pairwise([section.start, *inside, section.end])
    ) > MOST_WORDS:
        inside = sorted({*inside, *(match.end() for match in _LINE.finditer(text, section.start, section.end))})
    cuts, seen, last = [section.start], 0, section.start
    for stop in inside:
        if stop >= section.end:
            break
        seen += _count(text, last, stop)
        last = stop
        if len(cuts) < pieces and seen >= section.words * len(cuts) / pieces:
            cuts.append(stop)
    return list(pairwise([*cuts, section.end]))


def divide(
    text: str,
    default_title: str,
    pages: Sequence[int] = (),
    contents: Sequence[tuple[int, str]] = (),
) -> list[Part]:
    """`pages`: where each page begins in the text. `contents`: (page number from 1, title) of the file's own table of contents."""
    if not text.strip():
        return []
    if contents:
        first_on_page: dict[int, str] = {}
        for page, title in contents:
            if 1 <= page <= len(pages):
                first_on_page.setdefault(page, title.strip()[:120])
        sections = [_Section(pages[page - 1], first_on_page[page], 0) for page in sorted(first_on_page)]
        if sections:
            sections[0].start = 0  # The cover belongs to the first entry.
    elif pages:
        sections = [_Section(0, "", 0)]
    else:
        sections = _from_headings(text)
    sections = sections or [_Section(0, "", 0)]
    for section, end in zip(sections, [*(s.start for s in sections[1:]), len(text)], strict=True):
        section.end, section.words = end, _count(text, section.start, end)

    parts: list[Part] = []
    for section in _join_short(sections):
        slices = _cut(text, section, pages)
        for number, (start, end) in enumerate(slices, 1):
            first = bisect_right(pages, start) or None if pages else None
            last = bisect_right(pages, end - 1) or None if pages else None
            title = section.title or default_title
            if not section.title and first is not None:
                title = f"Trang {first}" if first == last else f"Trang {first}–{last}"
            elif len(slices) > 1:
                title = f"{title} ({number}/{len(slices)})"
            parts.append(Part(title, start, end, _count(text, start, end), first, last))
    return parts
