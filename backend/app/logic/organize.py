"""Pure functions for organizing questions by chapter and Bloom-based difficulty."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

DIFFICULTY_LEVELS: tuple[str, ...] = ("easy", "medium", "hard")
DEFAULT_DIFFICULTY = "medium"
DEFAULT_CHAPTER = "Khác"

BLOOM_TO_DIFFICULTY: dict[str, str] = {
    "remember": "easy",
    "understand": "easy",
    "apply": "medium",
    "analyze": "medium",
    "evaluate": "hard",
    "create": "hard",
}


def difficulty_from_bloom(bloom: str | None) -> str:
    """Map a Bloom taxonomy level to 'easy', 'medium', or 'hard'."""
    if not isinstance(bloom, str):
        return DEFAULT_DIFFICULTY
    normalized = bloom.strip().lower()
    if not normalized:
        return DEFAULT_DIFFICULTY
    return BLOOM_TO_DIFFICULTY.get(normalized, DEFAULT_DIFFICULTY)


def resolve_chapter(chapter: str | None) -> str:
    """Resolve a question's chapter name, falling back to 'Khác' when missing."""
    if not isinstance(chapter, str):
        return DEFAULT_CHAPTER
    cleaned = chapter.strip()
    return cleaned if cleaned else DEFAULT_CHAPTER


def _empty_buckets() -> dict[str, list[dict[str, Any]]]:
    return {diff: [] for diff in DIFFICULTY_LEVELS}


def _counts_from_buckets(buckets: Mapping[str, list[dict[str, Any]]]) -> dict[str, int]:
    return {diff: len(buckets[diff]) for diff in DIFFICULTY_LEVELS}


def organize_questions(
    questions: Iterable[Mapping[str, Any]],
    chapter: str | None = None,
) -> dict[str, Any]:
    """Group unreported questions by chapter then difficulty, with optional chapter filter."""
    chapter_filter = chapter.strip() if isinstance(chapter, str) and chapter.strip() else None

    buckets_by_chapter: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for raw in questions:
        if int(raw.get("is_reported") or 0) != 0:
            continue

        raw_chapter = raw["chapter"] if "chapter" in raw else raw.get("chunk_chapter")
        ch = resolve_chapter(raw_chapter)
        diff = difficulty_from_bloom(raw.get("bloom"))

        item = dict(raw)
        item["chapter"] = ch
        item["difficulty"] = diff

        if ch not in buckets_by_chapter:
            buckets_by_chapter[ch] = _empty_buckets()
        buckets_by_chapter[ch][diff].append(item)

    ordered_chapters = [ch for ch in buckets_by_chapter if ch != DEFAULT_CHAPTER]
    if DEFAULT_CHAPTER in buckets_by_chapter:
        ordered_chapters.append(DEFAULT_CHAPTER)

    chapters_summary: list[dict[str, Any]] = []
    groups: list[dict[str, Any]] = []
    total_counts = {diff: 0 for diff in DIFFICULTY_LEVELS}

    for ch in ordered_chapters:
        buckets = buckets_by_chapter[ch]
        ch_counts = _counts_from_buckets(buckets)
        ch_total = sum(ch_counts.values())
        chapters_summary.append(
            {
                "chapter": ch,
                "total": ch_total,
                "counts": ch_counts,
            }
        )

        if chapter_filter is not None and ch != chapter_filter:
            continue

        for diff in DIFFICULTY_LEVELS:
            total_counts[diff] += ch_counts[diff]

        groups.append(
            {
                "chapter": ch,
                "total": ch_total,
                "counts": ch_counts,
                "by_difficulty": buckets,
            }
        )

    return {
        "chapter_filter": chapter_filter,
        "total": sum(total_counts.values()),
        "counts": total_counts,
        "chapters": chapters_summary,
        "groups": groups,
    }
