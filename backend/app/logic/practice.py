"""Pure selection logic for practice sets from wrong answers and old material."""

from collections.abc import Iterable, Mapping
from typing import Any

from .question_kinds import BY_RULES

DEFAULT_PRACTICE_SIZE = 10
MAX_PRACTICE_SIZE = 20


def clamp_practice_size(size: int | None) -> int:
    """Clamp requested practice size into [1, MAX_PRACTICE_SIZE], defaulting to 10."""
    if size is None:
        return DEFAULT_PRACTICE_SIZE
    return max(1, min(int(size), MAX_PRACTICE_SIZE))


def is_reported_question(question: Mapping[str, Any]) -> bool:
    """Return True when the question was flagged/reported."""
    return bool(int(question.get("is_reported") or 0))


def is_answered_question(question: Mapping[str, Any]) -> bool:
    """Return True when the question has been answered at least once."""
    last_result = question.get("last_result")
    if last_result is not None and str(last_result).strip() != "":
        return True
    if int(question.get("wrong_count") or 0) > 0:
        return True
    if int(question.get("repetitions") or 0) > 0:
        return True
    return bool(question.get("has_study_log"))


def _oldest_key(question: Mapping[str, Any]) -> tuple[str, int]:
    raw_ts = question.get("created_at") or ""
    norm_ts = str(raw_ts).strip().replace("T", " ")
    q_id = int(question.get("id") or 0)
    return (norm_ts, q_id)


def one_per_idea(questions: Iterable[dict[str, Any]], taken: set[str]) -> list[dict[str, Any]]:
    """No two questions of the rule generator made from the same sentence. `taken`: sentences that are gone already; it grows."""
    kept = []
    for question in questions:
        idea = " ".join(str(question.get("source_excerpt") or "").split()).casefold() if question.get("origin") == BY_RULES else ""
        if idea and idea in taken:
            continue
        taken.add(idea)
        kept.append(question)
    return kept


def select_practice_questions(
    questions: Iterable[Mapping[str, Any]],
    size: int | None = DEFAULT_PRACTICE_SIZE,
) -> list[dict[str, Any]]:
    """Select up to `size` unique practice questions ordered by wrong_count>0 then oldest."""
    limit = clamp_practice_size(size)
    seen_ids: set[int] = set()
    wrong_bucket: list[dict[str, Any]] = []
    answered_bucket: list[dict[str, Any]] = []

    for raw in questions:
        raw_id = raw.get("id")
        if raw_id is None:
            continue
        q_id = int(raw_id)
        if q_id in seen_ids:
            continue
        if is_reported_question(raw) or not is_answered_question(raw):
            continue

        seen_ids.add(q_id)
        item = dict(raw)
        if int(item.get("wrong_count") or 0) > 0:
            wrong_bucket.append(item)
        else:
            answered_bucket.append(item)

    wrong_bucket.sort(key=lambda q: (-int(q.get("wrong_count") or 0), *_oldest_key(q)))
    answered_bucket.sort(key=_oldest_key)

    return one_per_idea(wrong_bucket + answered_bucket, set())[:limit]
