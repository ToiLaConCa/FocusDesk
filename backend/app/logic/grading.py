"""The quality q of an answer (0-5), section 4.4 of the project outline. Pure: every number of the table is here only.

choice     right and "sure" 5 | right without being asked 4 | right and "guess" 3 | right but too fast to have read it 3
typed      right 5 | right but for accents or a small slip 4 | right after the hint 3
card, list graded by the student: forgot 1, hard 3, good 4, easy 5
any        wrong 1 | "don't know" 0
"""

import re
import unicodedata
from collections.abc import Iterable

DONT_KNOW, WRONG, HARD, GOOD, EASY = 0, 1, 3, 4, 5
SELF_GRADES = (WRONG, HARD, GOOD, EASY)
_CHOICE = {"sure": EASY, None: GOOD, "guess": HARD}

# Nobody reads faster than 10 words a second or answers in under 0.8 s: such an answer was tapped, not thought of.
# The outline gives no number; these two are the only place to change it (docs/HOI_FISH.md, question 3).
_MS_PER_WORD, _LEAST_MS = 100, 800

# Signs that say something stay: "-5", "50%", "C++", "C#".
_OUTER = " .,;:!?…\"'“”‘’()[]{}«»"


def least_reading_ms(texts: Iterable[str]) -> int:
    """The least time it takes to read the question and its choices."""
    return max(_LEAST_MS, _MS_PER_WORD * sum(len(text.split()) for text in texts))


def is_right(quality: int) -> bool:
    return quality >= HARD


def grade_choice(right: bool, confidence: str | None, response_ms: int | None, least_ms: int) -> int:
    if not right:
        return WRONG
    if response_ms is not None and response_ms < least_ms:
        return HARD
    return _CHOICE[confidence]


def grade_card(quality: int | None) -> int:
    return GOOD if quality is None else quality


def same_text(value: str) -> str:
    """How two typed answers are compared: letter case, spaces and the punctuation around them do not count."""
    text = " ".join(unicodedata.normalize("NFC", value).casefold().split())
    while text and text[-1] in _OUTER:
        text = text[:-1]
    while text and text[0] in _OUTER and not re.match(r"[.,]\d", text):
        text = text[1:]
    return text


def _without_accents(text: str) -> str:
    split = unicodedata.normalize("NFD", text.replace("đ", "d"))
    return "".join(ch for ch in split if not unicodedata.combining(ch))


def _is_within(a: str, b: str, most: int) -> bool:
    """Whether at most ``most`` letters have to be added, removed or changed."""
    if abs(len(a) - len(b)) > most:
        return False
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, row = row, [i]
        for j, y in enumerate(b, 1):
            row.append(min(last[j] + 1, row[-1] + 1, last[j - 1] + (x != y)))
        if min(row) > most:
            return False
    return row[-1] <= most


def is_small_slip(typed: str, answer: str) -> bool:
    """Not the answer, but the same letters without accents, or one slip in 5-9 letters, two in 10 and more."""
    a, b = same_text(typed), same_text(answer)
    if re.findall(r"\d+", a) != re.findall(r"\d+", b):
        return False
    letters = sum(ch.isalnum() for ch in b)
    return _without_accents(a) == _without_accents(b) or _is_within(a, b, 0 if letters < 5 else 1 if letters < 10 else 2)


def grade_typed(typed: str, answer: str, other_answers: Iterable[str], used_hint: bool) -> int:
    """``other_answers``: of the same subject. One of them is another word of the material, not a slip."""
    text = same_text(typed)
    if text and text == same_text(answer):
        return HARD if used_hint else EASY
    if not text or not is_small_slip(typed, answer) or any(text == same_text(other) for other in other_answers):
        return WRONG
    return HARD if used_hint else GOOD


def is_early(quality: int, due: str | None, local_date: str) -> bool:
    """A right answer before the due date is practice: it must not push the next review further away."""
    return bool(due and is_right(quality) and local_date < due)
