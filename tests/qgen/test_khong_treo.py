"""Tests ensuring ordinary slides with long lists or blank runs never hang the generator."""
import signal
import time
import pytest
from backend.qgen import sinh_tai_lieu

_PAD_EN = (
    "A stack is a linear data structure that stores elements and removes them in reverse order of arrival. "
    "Computer systems organize memory into layers so programs can access instructions and data quickly. "
    "Each layer balances capacity against latency when a processor requests values from storage. "
) * 11  # > 3000 chars

_PAD_VI = (
    "Ngăn xếp là một cấu trúc dữ liệu tuyến tính dùng để lưu trữ và xử lý các phần tử theo thứ tự. "
    "Hệ thống máy tính tổ chức bộ nhớ thành nhiều tầng để chương trình truy cập dữ liệu nhanh chóng. "
    "Mỗi tầng bộ nhớ cân bằng giữa dung lượng lưu trữ và tốc độ truy xuất của bộ xử lý. "
) * 11  # > 3000 chars

_SYLLABLES_EN = [
    "ba", "be", "bi", "bo", "bu", "ca", "ce", "ci", "co", "cu",
    "da", "de", "di", "do", "du", "fa", "fe", "fi", "fo", "fu",
    "ga", "ge", "gi", "go", "gu", "ha", "he", "hi", "ho", "hu",
]
_SYLLABLES_VI = [
    "bà", "bé", "bì", "bò", "bù", "cà", "cé", "cì", "cò", "cù",
    "đà", "đé", "đì", "đò", "đù", "gà", "ghé", "gì", "gò", "gù",
    "hà", "hé", "hì", "hò", "hù", "là", "lé", "lì", "lò", "lù",
]


def _make_word(syllables, idx):
    a = syllables[idx % len(syllables)]
    b = syllables[(idx // len(syllables)) % len(syllables)]
    c = syllables[(idx // (len(syllables) * len(syllables))) % len(syllables)]
    return f"{a}{b}{c}"


def _make_items_line(lang, count, words_per_item, with_dot):
    syllables = _SYLLABLES_EN if lang == "en" else _SYLLABLES_VI
    items = []
    for i in range(count):
        w1 = _make_word(syllables, i)
        if words_per_item == 1:
            items.append(w1)
        else:
            w2 = _make_word(syllables, i + count)
            items.append(f"{w1} {w2}")
    prefix = "Keywords: " if lang == "en" else "Từ khóa: "
    return prefix + ", ".join(items) + ("." if with_dot else "")


def _run_within_limit(doc, limit_seconds=3):
    def _on_timeout(signum, frame):
        raise TimeoutError(f"sinh_tai_lieu exceeded {limit_seconds}s")

    old_handler = signal.signal(signal.SIGALRM, _on_timeout)
    signal.alarm(limit_seconds)
    t0 = time.monotonic()
    try:
        kq, msg = sinh_tai_lieu(doc)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old_handler)
    elapsed = time.monotonic() - t0
    assert elapsed < limit_seconds, f"Took {elapsed:.2f}s (limit {limit_seconds}s)"
    assert isinstance(kq, list)
    assert isinstance(msg, str)
    return kq, msg


@pytest.mark.parametrize("lang", ["en", "vi"])
@pytest.mark.parametrize("count", [25, 100, 300])
@pytest.mark.parametrize("words_per_item", [1, 2])
@pytest.mark.parametrize("with_dot", [False, True])
def test_comma_list_without_conjunction_does_not_hang(lang, count, words_per_item, with_dot):
    pad = _PAD_EN if lang == "en" else _PAD_VI
    assert len(pad) >= 3000
    line = _make_items_line(lang, count, words_per_item, with_dot)
    _run_within_limit(f"{pad}\n\n{line}")


@pytest.mark.parametrize("count", [25, 100, 300])
@pytest.mark.parametrize("with_dot", [False, True])
def test_repeated_which_is_a_clauses_do_not_hang(count, with_dot):
    assert len(_PAD_EN) >= 3000
    line = "Alpha" + ", which is a beta" * count + ("." if with_dot else "")
    _run_within_limit(f"{_PAD_EN}\n\n{line}")


@pytest.mark.parametrize("blank", [" ", "\t"])
@pytest.mark.parametrize("count", [600, 2000, 6000])
def test_long_blank_runs_do_not_hang(blank, count):
    assert len(_PAD_EN) >= 3000
    line = f"The box{blank * count}is a thing."
    _run_within_limit(f"{_PAD_EN}\n\n{line}")
