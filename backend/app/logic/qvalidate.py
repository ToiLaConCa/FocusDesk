"""Strict schema validation, document-question rejection, why_wrong formatting, caps, and stem deduplication."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from .question_mix import level_of

BLOOM_LEVELS: frozenset[str] = frozenset(
    {"remember", "understand", "apply", "analyze", "evaluate", "create"}
)

QUESTION_KEYS: frozenset[str] = frozenset(
    {
        "chunk_id",
        "question",
        "options",
        "correct_index",
        "explanation",
        "why_wrong",
        "flashcard_front",
        "flashcard_back",
        "source_excerpt",
        "bloom",
    }
)

_DOC_VI = r"(?:tài\s+liệu|bài\s+(?:giảng|đọc|viết|học)|giáo\s+trình|slide)"
_DOC_EN = r"(?:document|text|passage|excerpt|article|author|lecture|slides?|reading)"
_DOC_REF_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Vietnamese meta-references to the source document/excerpt/author
    re.compile(
        r"\b(?:theo|dựa\s+(?:vào|trên|theo)|căn\s+cứ\s+(?:vào|theo))\s+(?:như\s+)?(?:nội\s+dung\s+)?(?:trong\s+|của\s+)?"
        r"(?:tài\s+liệu|bài\s+(?:đọc|viết|học|giảng)|giáo\s+trình|đoạn\s+(?:văn|trích))\b"
    ),
    re.compile(r"\btrong\s+(?:slide|giáo\s+trình|bài\s+(?:đọc|viết|học|giảng))\b"),
    re.compile(r"\b(?:nội\s+dung|phần)\s+tài\s+liệu\b"),
    re.compile(r"\btài\s+liệu\s+(?:này|đó|trên|ở\s+trên|đã\s+cho|nguồn|vừa\s+(?:đọc|nêu))\b"),
    re.compile(
        r"\btrong\s+tài\s+liệu(?:\s+(?:này|đó|kia|trên|ở\s+trên|dưới|đây|nguồn|đã\s+cho|vừa|nêu|viết|nói|cho\s+biết|trình\s+bày|có|được|nhắc|đề\s+cập|mô\s+tả|thì|ta)\b|\s*(?:[,.:;?!\)\"']|$))"
    ),
    re.compile(r"\bđoạn\s+trích\b"),
    re.compile(r"\bđoạn\s+văn\s+(?:này|trên|đó|đã\s+cho)\b"),
    re.compile(r"\bbài\s+(?:đọc|viết)\s+(?:này|trên|đã\s+cho)\b"),
    re.compile(r"\b(?:theo\s+văn\s+bản|văn\s+bản\s+(?:này|trên|đã\s+cho|nói\s+về))\b"),
    re.compile(r"\bđược\s+(?:nhắc\s+(?:đến|tới)|đề\s+cập)\b"),
    # "được mô tả bằng phương trình nào" asks about the subject, not about the document.
    re.compile(r"\bđược\s+mô\s+tả\b(?!\s+(?:bằng|bởi|dưới\s+dạng)\b)"),
    # The document as the one who speaks: "Tài liệu trình bày những thuật toán nào?", "Thuật toán nào được tài liệu giới thiệu?"
    re.compile(
        rf"(?:^|[.,:;?!(]\s*|\b(?:mà|nào|gì|được)\s+){_DOC_VI}\s+(?:(?:này|trên|đã|có|còn|cũng|chỉ|sẽ)\s+)*"
        r"(?:trình\s+bày|giới\s+thiệu|liệt\s+kê|phân\s+loại|định\s+nghĩa|giải\s+thích|đề\s+cập|nhắc|nêu|nói|đưa\s+ra"
        r"|cho\s+(?:biết|rằng|thấy)|lấy|(?:dùng|sử\s+dụng)(?!\s+(?:để|cho|chung)\b)"
        # A requirements document really describes things: "mô tả thuật toán nào" goes, "mô tả yêu cầu gồm phần nào" stays,
        # because there a second verb asks about the subject.
        r"|mô\s+tả\s+(?:(?:những|các|mấy|bao\s+nhiêu|gì|điều|cách)"
        r"|(?:(?!(?:gồm|có|là|dùng|cần|thuộc|được|phải|nên|chứa|gọi)\b)\w+\s+){1,5}(?:nào|gì)(?=\s*(?:[?.,;:!]|$)|\s+(?:sau|dưới|trong)\b)))\b"
    ),
    re.compile(rf"\b(?:mục\s+đích|nội\s+dung(?:\s+chính)?|chủ\s+đề|ý\s+chính|bố\s+cục)\s+của\s+{_DOC_VI}\s+(?:(?:này|trên)\s+)?(?:là|gồm)\b"),
    re.compile(r"\b(?:chương\s+này|bài\s+(?:học|giảng)\s+(?:này|trên))\b"),
    re.compile(
        r"\b(?:tác\s+giả|người\s+viết)\s+(?:nói|viết|cho\s+rằng|đề\s+cập|nhắc|nhận\s+định|trình\s+bày|nêu)\b"
    ),
    re.compile(r"\btheo\s+(?:tác\s+giả|người\s+viết)\b"),
    # "theo trang" without a number is memory paging, not a page of the document.
    re.compile(r"\b(?:chunk_id|theo\s+slide|slide\s+(?:này|trên)|theo\s+trang\s+\d+)\b"),
    # English meta-references
    re.compile(
        r"\baccording\s+to\s+(?:the\s+|this\s+|that\s+)?(?:provided\s+|given\s+)?(?:document|text|passage|excerpt|article|author|reading|slide|slides|notes|source)\b"
    ),
    re.compile(
        r"\b(?:in|from|based\s+on)\s+(?:the\s+)?(?:provided\s+|given\s+|above\s+)?(?:document|passage|excerpt|reading|article|source\s+text)\b"
    ),
    re.compile(
        r"\b(?:in|from|based\s+on)\s+this\s+(?:document|passage|excerpt|text|article|reading)\b"
    ),
    re.compile(
        r"\b(?:mentioned|stated|noted|explained|discussed|described|written|outlined|shown)\s+in\s+(?:the\s+|this\s+)?(?:document|text|passage|excerpt|article|reading|source)\b"
    ),
    re.compile(r"\bas\s+(?:mentioned|described|stated|noted|explained|discussed)\b"),
    re.compile(
        r"\b(?:the\s+)?author\s+(?:says|states|mentions|argues|claims|writes|notes|explains|describes)\b"
    ),
    re.compile(
        rf"\b(?:do|does|did|has|have|had|will|can|would)\s+(?:the|this|that)\s+{_DOC_EN}\s+"
        r"(?:say|said|state|mention|describe|mean|present|discuss|introduce|list|explain|cover|use|give|show)(?:s|d|ed)?\b"
    ),
    re.compile(rf"\b(?:main\s+(?:idea|point|topic)|purpose|topic|title|theme)\s+of\s+(?:the|this)\s+{_DOC_EN}\b"),
    re.compile(rf"\bwhat\s+(?:is|was)\s+(?:the|this)\s+{_DOC_EN}\s+about\b"),
    re.compile(r"\b(?:the\s+)?(?:text|passage|document)\s+above\b"),
    re.compile(
        r"^(?:the|this)\s+(?:document|passage|excerpt|text|article|lecture|slides?)\s+"
        r"(?:presents?|says?|states?|mentions?|describes?|discusses?|introduces?|lists?|explains?|covers?)\b"
    ),
)


def normalize_whitespace(text: str) -> str:
    """Collapse consecutive whitespace into single spaces and strip ends."""
    return re.sub(r"\s+", " ", text).strip()


def normalize_stem(stem: str) -> str:
    """Normalize a question stem for case/whitespace/quote-insensitive deduplication."""
    cleaned = (
        stem.replace("“", '"')
        .replace("”", '"')
        .replace("‘", "'")
        .replace("’", "'")
    )
    return normalize_whitespace(cleaned).casefold()


def asks_about_document(text: str) -> bool:
    """Return True if text asks about or references the source document/excerpt rather than domain knowledge."""
    if not isinstance(text, str) or not text.strip():
        return False
    normalized = normalize_whitespace(unicodedata.normalize("NFC", text)).casefold()
    return any(pattern.search(normalized) is not None for pattern in _DOC_REF_PATTERNS)


def _is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_question_item(
    item: Any,
    chunks_by_id: Mapping[int, str],
) -> dict[str, Any] | None:
    """Validate one AI-generated question dict against the strict schema.

    Returns a normalized question dict if valid, or None if invalid.
    """
    if not isinstance(item, dict):
        return None
    if set(item.keys()) != QUESTION_KEYS:
        return None

    chunk_id = item["chunk_id"]
    if not _is_strict_int(chunk_id) or chunk_id not in chunks_by_id:
        return None

    text_fields = (
        "question",
        "explanation",
        "flashcard_front",
        "flashcard_back",
        "source_excerpt",
        "bloom",
    )
    for key in text_fields:
        val = item[key]
        if not isinstance(val, str) or not val.strip():
            return None

    bloom = item["bloom"]
    if bloom not in BLOOM_LEVELS:
        return None

    options = item["options"]
    if not isinstance(options, list) or len(options) != 4:
        return None
    cleaned_options: list[str] = []
    for opt in options:
        if not isinstance(opt, str) or not opt.strip():
            return None
        cleaned_options.append(opt.strip())

    if len({opt.casefold() for opt in cleaned_options}) != 4:
        return None

    correct_index = item["correct_index"]
    if not _is_strict_int(correct_index) or not (0 <= correct_index < 4):
        return None

    why_wrong = item["why_wrong"]
    if not isinstance(why_wrong, list) or len(why_wrong) != 4:
        return None
    cleaned_why_wrong: list[str] = []
    for idx, reason in enumerate(why_wrong):
        if not isinstance(reason, str):
            return None
        stripped = reason.strip()
        if idx != correct_index and not stripped:
            return None
        cleaned_why_wrong.append(stripped)

    question_text = item["question"].strip()
    flashcard_front = item["flashcard_front"].strip()
    flashcard_back = item["flashcard_back"].strip()
    if (
        asks_about_document(question_text)
        or any(asks_about_document(opt) for opt in cleaned_options)
        or asks_about_document(flashcard_front)
        or asks_about_document(flashcard_back)
    ):
        return None

    excerpt_norm = normalize_whitespace(item["source_excerpt"])
    chunk_norm = normalize_whitespace(chunks_by_id[chunk_id])
    if not excerpt_norm or excerpt_norm not in chunk_norm:
        return None

    why_lines = [
        f"- {cleaned_options[idx]}: {cleaned_why_wrong[idx]}"
        for idx in range(4)
        if idx != correct_index
    ]
    formatted_explanation = (
        f"{item['explanation'].strip()}\n\n"
        "Vì sao các lựa chọn khác sai:\n"
        + "\n".join(why_lines)
    )

    return {
        "chunk_id": chunk_id,
        "question": question_text,
        "options": cleaned_options,
        "correct_index": correct_index,
        "explanation": formatted_explanation,
        "flashcard_front": flashcard_front,
        "flashcard_back": flashcard_back,
        "source_excerpt": excerpt_norm[:280],
        "bloom": bloom,
    }


def dedupe_questions(
    items: Iterable[dict[str, Any]],
    existing_stems: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    """Drop items whose normalized question stem matches existing stems or earlier items in the batch."""
    seen: set[str] = {
        normalize_stem(stem)
        for stem in (existing_stems or ())
        if isinstance(stem, str) and stem.strip()
    }
    unique: list[dict[str, Any]] = []
    for item in items:
        q_text = item.get("question")
        if not isinstance(q_text, str):
            continue
        norm = normalize_stem(q_text)
        if not norm or norm in seen:
            continue
        seen.add(norm)
        unique.append(item)
    return unique


def _apply_stage_level_caps(
    items: Sequence[dict[str, Any]],
    stage_level_caps: Mapping[str, Mapping[str, int]],
    chunk_stages: Mapping[int, str] | None,
) -> list[dict[str, Any]]:
    remaining: dict[str, dict[str, int]] = {
        stage: {lvl: int(cnt) for lvl, cnt in levels.items()}
        for stage, levels in stage_level_caps.items()
    }
    kept: list[dict[str, Any]] = []
    stages_map = chunk_stages or {}
    for item in items:
        stage = stages_map.get(item["chunk_id"], "new")
        level = level_of(item.get("bloom"))
        if level is None:
            continue
        stage_bucket = remaining.get(stage)
        if not stage_bucket:
            continue
        avail = stage_bucket.get(level, 0)
        if avail <= 0:
            continue
        stage_bucket[level] = avail - 1
        kept.append(item)
    return kept


def validate_ai_questions(
    items: Any,
    chunks: Sequence[Mapping[str, Any]],
    existing_stems: Iterable[str] | None = None,
    stage_level_caps: Mapping[str, Mapping[str, int]] | None = None,
    chunk_stages: Mapping[int, str] | None = None,
) -> list[dict[str, Any]]:
    """Validate an AI output list, drop invalid items, dedupe stems, and enforce stage/level caps."""
    if not isinstance(items, list):
        return []

    chunks_by_id: dict[int, str] = {}
    for ch in chunks:
        cid = ch.get("id")
        if isinstance(cid, int) and not isinstance(cid, bool):
            chunks_by_id[cid] = str(ch.get("content") or "")

    validated: list[dict[str, Any]] = []
    for raw_item in items:
        cleaned = validate_question_item(raw_item, chunks_by_id)
        if cleaned is not None:
            validated.append(cleaned)

    deduped = dedupe_questions(validated, existing_stems=existing_stems)
    if stage_level_caps is not None:
        return _apply_stage_level_caps(deduped, stage_level_caps, chunk_stages)
    return deduped
