"""The rules for a question a student types in or changes (CONTRACT C30). Pure."""

import json
import unicodedata
from typing import Any

from .grading import same_text

QUESTION_CHARS, CHOICE_CHARS, EXPLANATION_CHARS = 500, 200, 1000
LIST_JOINT = "; "  # How a list is kept as one answer, as the rule generator does.


class InvalidQuestionError(ValueError):
    """Its text is a Vietnamese sentence for the student."""


def _clean(text: str, name: str, most: int, *, needed: bool = True) -> str:
    text = unicodedata.normalize("NFC", text).replace("\0", "").strip()
    if needed and not text:
        raise InvalidQuestionError(f"{name} đang để trống.")
    if len(text) > most:
        raise InvalidQuestionError(f"{name} dài quá {most} ký tự.")
    return text


def shown_options(dang: str, options_json: str | None) -> list[str]:
    """The choices, the one answer, or the items of a list."""
    try:
        options = [str(option) for option in json.loads(options_json or "[]")]
    except (TypeError, ValueError):
        return []
    return options[0].split(LIST_JOINT) if dang == "liet_ke" and len(options) == 1 else options


def checked(
    dang: str, *, question: str, options: list[str], correct_index: int, explanation: str, source_excerpt: str,
) -> dict[str, Any]:
    """The columns of the questions table for this text."""
    name = {"trac_nghiem": "Lựa chọn", "liet_ke": "Ý"}.get(dang, "Đáp án")
    choices = [_clean(option, f"{name} {i}" if len(options) > 1 else name, CHOICE_CHARS) for i, option in enumerate(options, 1)]
    if dang == "trac_nghiem":
        if len(choices) != 4:
            raise InvalidQuestionError("Câu trắc nghiệm cần đúng 4 lựa chọn.")
        if len({same_text(choice) or choice for choice in choices}) != 4:
            raise InvalidQuestionError("Bốn lựa chọn phải khác nhau.")
        if not 0 <= correct_index <= 3:
            raise InvalidQuestionError("Hãy chọn một đáp án đúng.")
    elif dang == "liet_ke":
        if not 2 <= len(choices) <= 10:
            raise InvalidQuestionError("Câu liệt kê cần từ 2 đến 10 ý.")
        if any(";" in choice for choice in choices):
            raise InvalidQuestionError("Trong một ý không dùng dấu chấm phẩy.")
        choices, correct_index = [LIST_JOINT.join(choices)], 0
    else:
        if len(choices) != 1:
            raise InvalidQuestionError("Câu này cần đúng một đáp án.")
        correct_index = 0
    text = _clean(question, "Câu hỏi", QUESTION_CHARS)
    return {
        "question": text,
        "options_json": json.dumps(choices, ensure_ascii=False),
        "correct_index": correct_index,
        "explanation": _clean(explanation, "Giải thích", EXPLANATION_CHARS, needed=False),
        "source_excerpt": _clean(source_excerpt, "Đoạn nguồn", EXPLANATION_CHARS, needed=False),
        "flashcard_front": text,
        "flashcard_back": choices[correct_index],
    }
