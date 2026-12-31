"""CONTRACT C28: how a document is divided. Every word stays, once, in its order."""

from itertools import pairwise

import pytest
from material import material

from backend.app.logic.doc_parts import MOST_WORDS, divide


def _words(count: int, name: str = "từ", per_paragraph: int = 100) -> str:
    words = [f"{name}{i}" for i in range(count)]
    return "\n\n".join(" ".join(words[i:i + per_paragraph]) for i in range(0, count, per_paragraph))


def _check(text: str, parts) -> None:
    assert parts[0].start == 0 and parts[-1].end == len(text)
    assert all(a.end == b.start for a, b in pairwise(parts))
    assert [w for p in parts for w in text[p.start:p.end].split()] == text.split()
    assert sum(p.words for p in parts) == len(text.split())
    assert all(p.title for p in parts)


@pytest.mark.parametrize("name", ["en_bio_meiosis", "en_bio_the_soil", "en_eco_bank_regulation", "vi_gdp", "vi_tim"])
def test_real_documents_keep_every_word(name):
    text = material(name).read_text(encoding="utf-8")
    parts = divide(text, name)
    _check(text, parts)
    assert max(p.words for p in parts) <= MOST_WORDS


def test_headings_open_parts_and_short_ones_join_inside_their_chapter():
    text = "\n\n".join([
        "Bìa sách", "# Chương 1: Mảng", _words(50, "a"), "## Truy cập", _words(500, "b"), "## Chèn", _words(600, "c"),
        "# Chương 2: Cây", _words(120, "d"), "# Chương 3: Đồ thị", _words(800, "e"), "## Duyệt", _words(90, "f"),
    ])
    parts = divide(text, "sach")
    _check(text, parts)
    assert [p.title for p in parts] == ["Chương 1: Mảng", "Chèn", "Chương 2: Cây", "Chương 3: Đồ thị"]
    # cover + heading + text + heading + text …
    assert [p.words for p in parts] == [2 + 4 + 50 + 3 + 500, 2 + 600, 4 + 120, 5 + 800 + 2 + 90]


def test_slides_and_word_files_have_one_level_of_headings():
    text = "\n\n".join(f"# Trang chiếu {i}\n\n{_words(60, f's{i}_')}" for i in range(30))
    parts = divide(text, "slide")
    _check(text, parts)
    assert parts[0].title == "Trang chiếu 0" and len(parts) < 6
    assert all(400 <= p.words <= MOST_WORDS for p in parts[:-1])


def test_a_long_part_is_cut_at_paragraphs_into_equal_pieces():
    text = "# Chương 1\n\n" + _words(6000)
    parts = divide(text, "dai")
    _check(text, parts)
    assert [p.title for p in parts] == ["Chương 1 (1/3)", "Chương 1 (2/3)", "Chương 1 (3/3)"]
    assert all(1900 <= p.words <= 2100 for p in parts)
    assert all(text[:p.start].endswith("\n\n") for p in parts[1:])


def test_one_endless_paragraph_is_cut_at_a_line_and_one_endless_line_stays_whole():
    lines = "\n".join(" ".join(f"w{i}_{j}" for j in range(20)) for i in range(300))
    parts = divide(lines, "dai")
    _check(lines, parts)
    assert len(parts) == 3 and all(text.endswith("\n") for text in (lines[:p.start] for p in parts[1:]))
    line = " ".join(f"w{i}" for i in range(6000))
    assert [p.words for p in divide(line, "dai")] == [6000]


def _pdf(sizes: list[int]) -> tuple[str, list[int]]:
    pages, starts, text = [_words(size, f"p{i}_", 40) for i, size in enumerate(sizes, 1)], [], ""
    for page in pages:
        starts.append(len(text))
        text += page + "\n\n"
    return text, starts


def test_a_pdf_with_contents_uses_them():
    text, pages = _pdf([100, 500, 500, 700, 60, 800])
    parts = divide(text, "x", pages, [(2, "Mở đầu"), (4, "Tim"), (4, "Buồng tim"), (5, "Mạch"), (6, "Máu"), (99, "Không có")])
    _check(text, parts)
    assert [(p.title, p.first_page, p.last_page) for p in parts] == [("Mở đầu", 1, 3), ("Tim", 4, 5), ("Máu", 6, 6)]


def test_a_pdf_without_contents_is_divided_by_pages():
    text, pages = _pdf([300] * 20)
    parts = divide(text, "x", pages)
    _check(text, parts)
    assert [(p.title, p.first_page, p.last_page) for p in parts] == [("Trang 1–7", 1, 7), ("Trang 8–14", 8, 14), ("Trang 15–20", 15, 20)]
    text, pages = _pdf([300])
    assert [p.title for p in divide(text, "x", pages)] == ["Trang 1"]


def test_text_without_headings_and_no_text():
    assert [p.title for p in divide("Một đoạn ngắn.", "bai-1")] == ["bai-1"]
    assert divide(" \n ", "x") == []
