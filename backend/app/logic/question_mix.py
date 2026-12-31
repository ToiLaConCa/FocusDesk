"""Pure Bloom-level mapping, chapter-stage calculation, and round-robin question mix planning (C24)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from .organize import resolve_chapter

LEVELS: tuple[str, ...] = ("remember", "understand", "apply")
STAGES: tuple[str, ...] = ("new", "learning", "known")

BLOOM_TO_LEVEL: dict[str, str] = {
    "remember": "remember",
    "understand": "understand",
    "apply": "apply",
    "analyze": "apply",
    "evaluate": "apply",
    "create": "apply",
}

DEFAULT_KNOWN_CHAPTER_PCT = 60

DEFAULT_MIXES: dict[str, dict[str, int]] = {
    "new": {"remember": 2, "understand": 2, "apply": 1},
    "learning": {"remember": 1, "understand": 2, "apply": 2},
    "known": {"remember": 0, "understand": 2, "apply": 3},
}

_TIE_PRIORITY: dict[str, int] = {
    "understand": 0,
    "apply": 1,
    "remember": 2,
}


def level_of(bloom: str | None) -> str | None:
    """Map a Bloom taxonomy string to 'remember', 'understand', or 'apply'."""
    if not isinstance(bloom, str):
        return None
    return BLOOM_TO_LEVEL.get(bloom.strip().lower())


def known_percent(known: int, total: int) -> int:
    """Whole percent, half rounded up, matching progress_page.known_percent."""
    return (200 * known + total) // (2 * total) if total else 0


def stage_of_chapter(
    chapter_stats: Mapping[str, Any] | None,
    known_chapter_pct: int = DEFAULT_KNOWN_CHAPTER_PCT,
) -> str:
    """Return chapter stage ('new', 'learning', or 'known') from C21 chapter stats."""
    if not chapter_stats:
        return "new"
    known = int(chapter_stats.get("known") or 0)
    learning = int(chapter_stats.get("learning") or 0)
    total = int(chapter_stats.get("total") or 0)
    if known <= 0 and learning <= 0:
        return "new"
    if total > 0 and known_percent(known, total) >= int(known_chapter_pct):
        return "known"
    return "learning"


def chapter_stages_from_summary(
    chapters: Iterable[Mapping[str, Any]],
    known_chapter_pct: int = DEFAULT_KNOWN_CHAPTER_PCT,
) -> dict[str, str]:
    """Build {chapter_name: stage} from progress_page.chapters_by_subject output."""
    stages: dict[str, str] = {}
    for ch in chapters:
        raw_name = ch.get("name")
        name = resolve_chapter(raw_name if isinstance(raw_name, str) else None)
        stages[name] = stage_of_chapter(ch, known_chapter_pct=known_chapter_pct)
    return stages


def split_levels(count: int, mix: Mapping[str, int]) -> dict[str, int]:
    """Split count across remember/understand/apply by largest remainder (tie: understand, apply, remember)."""
    if count <= 0:
        return {lvl: 0 for lvl in LEVELS}

    weights = {lvl: int(mix[lvl]) for lvl in LEVELS}
    if any(w < 0 for w in weights.values()):
        raise ValueError("Question mix weights must be >= 0")
    total_w = sum(weights.values())
    if total_w <= 0:
        raise ValueError("Question mix weights must sum to at least 1")

    counts = {lvl: (count * weights[lvl]) // total_w for lvl in LEVELS}
    remainders = {lvl: (count * weights[lvl]) % total_w for lvl in LEVELS}
    leftover = count - sum(counts.values())

    ranked = sorted(LEVELS, key=lambda lvl: (-remainders[lvl], _TIE_PRIORITY[lvl]))
    for lvl in ranked[:leftover]:
        counts[lvl] += 1
    return counts


def mixes_from_config(cfg: Mapping[str, Any]) -> dict[str, dict[str, int]]:
    """Extract stage mixes from a validated learning_config dictionary."""
    return {
        "new": dict(cfg["question_mix_new"]),
        "learning": dict(cfg["question_mix_learning"]),
        "known": dict(cfg["question_mix_known"]),
    }


def plan(
    count: int,
    chapters_of_chunks: Sequence[str | None],
    stages: Mapping[str, str],
    mixes: Mapping[str, Mapping[str, int]] | None = None,
) -> dict[str, dict[str, int]]:
    """Distribute count round-robin across distinct chunk chapters, aggregate by stage, and split into levels."""
    if count <= 0 or not chapters_of_chunks:
        return {}

    distinct_chapters = list(
        dict.fromkeys(
            resolve_chapter(ch if isinstance(ch, str) else None)
            for ch in chapters_of_chunks
        )
    )
    if not distinct_chapters:
        return {}

    stage_totals: dict[str, int] = {st: 0 for st in STAGES}
    for idx in range(count):
        ch = distinct_chapters[idx % len(distinct_chapters)]
        stage = stages.get(ch, "new")
        if stage not in stage_totals:
            stage = "new"
        stage_totals[stage] += 1

    resolved_mixes = mixes if mixes is not None else DEFAULT_MIXES
    result: dict[str, dict[str, int]] = {}
    for st in STAGES:
        if stage_totals[st] > 0:
            result[st] = split_levels(stage_totals[st], resolved_mixes[st])
    return result
