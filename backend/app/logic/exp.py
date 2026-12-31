"""Pure EXP and level calculations backed by game_config.json."""

import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "game_config.json"


def load_game_config(config_path: Path | None = None) -> dict[str, Any]:
    """Load game configuration from JSON."""
    path = config_path or DEFAULT_CONFIG_PATH
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _exp_section(config: Mapping[str, Any]) -> Mapping[str, Any]:
    section = config.get("exp")
    return section if isinstance(section, Mapping) else config


def _rematch_exp_percent(config: Mapping[str, Any]) -> int:
    boss_section = config.get("boss")
    if isinstance(boss_section, Mapping) and boss_section.get("rematch_exp_percent") is not None:
        return max(0, int(boss_section["rematch_exp_percent"]))
    return 50


def compute_exp_from_counts(
    correct_count: int,
    wrong_count: int,
    config: Mapping[str, Any],
) -> int:
    """Compute total EXP from correct and wrong answer counts."""
    exp_cfg = _exp_section(config)
    per_correct = int(exp_cfg.get("correct", 10))
    per_wrong = int(exp_cfg.get("wrong", 2))
    return max(0, int(correct_count)) * per_correct + max(0, int(wrong_count)) * per_wrong


def compute_half_exp_from_counts(
    correct_count: int,
    wrong_count: int,
    config: Mapping[str, Any],
) -> int:
    """Compute rematch EXP (rematch_exp_percent of normal answer EXP)."""
    exp_cfg = _exp_section(config)
    pct = _rematch_exp_percent(config)
    per_correct = (int(exp_cfg.get("correct", 10)) * pct) // 100
    per_wrong = (int(exp_cfg.get("wrong", 2)) * pct) // 100
    return max(0, int(correct_count)) * per_correct + max(0, int(wrong_count)) * per_wrong


def compute_exp_from_rows(
    rows: Iterable[Mapping[str, Any]],
    config: Mapping[str, Any],
) -> int:
    """Compute total EXP from activity_log-like rows, deduplicating event_id when present."""
    seen_ids: set[str] = set()
    correct_count = 0
    wrong_count = 0
    half_correct = 0
    half_wrong = 0
    boss_bonus = 0

    for row in rows:
        kind = row.get("kind", "answer")
        if kind not in ("answer", "answer_half", "boss_bonus"):
            continue
        event_id = row.get("event_id")
        if event_id is not None:
            key = str(event_id)
            if key in seen_ids:
                continue
            seen_ids.add(key)

        if kind == "boss_bonus":
            boss_bonus += max(0, int(row.get("amount") or 0))
        elif kind == "answer_half":
            if int(row.get("is_correct") or 0):
                half_correct += 1
            else:
                half_wrong += 1
        elif int(row.get("is_correct") or 0):
            correct_count += 1
        else:
            wrong_count += 1

    return (
        compute_exp_from_counts(correct_count, wrong_count, config)
        + compute_half_exp_from_counts(half_correct, half_wrong, config)
        + boss_bonus
    )


def compute_level(exp: int, config: Mapping[str, Any]) -> dict[str, int]:
    """Compute current level and progress from total EXP (level n needs step*n EXP more)."""
    exp_cfg = _exp_section(config)
    level_step = max(1, int(exp_cfg.get("level_step", 100)))
    total_exp = max(0, int(exp))

    level = 1
    remaining = total_exp
    while remaining >= level_step * level:
        remaining -= level_step * level
        level += 1

    return {
        "exp": total_exp,
        "level": level,
        "exp_into_level": remaining,
        "exp_for_next": level_step * level,
    }
