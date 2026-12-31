"""Loader and strict schema validator for backend/app/learning_config.json."""

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_LEARNING_CONFIG_PATH = Path(__file__).resolve().parent / "learning_config.json"


class LearningConfigError(ValueError):
    """Raised when learning_config.json is unreadable, malformed, or fails validation."""


@dataclass(frozen=True)
class _ScalarSpec:
    kind: str  # "int" | "number" | "bool"
    min_value: float | None = None
    min_inclusive: bool = True
    max_value: float | None = None


@dataclass(frozen=True)
class _DictSpec:
    keys: tuple[str, ...]
    value_spec: _ScalarSpec


_SCHEMA: dict[str, _ScalarSpec | _DictSpec] = {
    "reading_words_per_sec": _ScalarSpec("number", min_value=0.0, min_inclusive=False),
    "think_seconds": _DictSpec(
        ("1", "2", "3", "4"),
        _ScalarSpec("number", min_value=0.0, min_inclusive=True),
    ),
    "rushed_factor": _ScalarSpec("number", min_value=0.0, min_inclusive=True),
    "slow_factor": _ScalarSpec("number", min_value=0.0, min_inclusive=False),
    "median_min_samples": _ScalarSpec("int", min_value=1),
    "median_max_ms": _ScalarSpec("int", min_value=1),
    "rushed_streak_hint": _ScalarSpec("int", min_value=1),
    "ask_confidence": _ScalarSpec("bool"),
    "session_size": _DictSpec(
        ("tired", "normal", "hyped"),
        _ScalarSpec("int", min_value=1),
    ),
    "session_cap": _ScalarSpec("int", min_value=1),
    "new_per_session": _DictSpec(
        ("tired", "normal", "hyped"),
        _ScalarSpec("int", min_value=0),
    ),
    "max_new_per_chapter": _ScalarSpec("int", min_value=1),
    "reinsert_gap_first": _ScalarSpec("int", min_value=1),
    "reinsert_gap_second": _ScalarSpec("int", min_value=1),
    "max_wrong_per_session": _ScalarSpec("int", min_value=1),
    "leech_lapses": _ScalarSpec("int", min_value=1),
    "mastered_interval_days": _ScalarSpec("int", min_value=1),
    "level_up_distinct_questions": _ScalarSpec("int", min_value=1),
    "level_up_distinct_days": _ScalarSpec("int", min_value=1),
    "level_down_consecutive_wrong": _ScalarSpec("int", min_value=1),
    "recall_base": _ScalarSpec("number", min_value=0.0, min_inclusive=False, max_value=1.0),
    "p_base": _DictSpec(
        ("-1", "0", "1", "2", "3"),
        _ScalarSpec("number", min_value=0.0, min_inclusive=True, max_value=1.0),
    ),
    "p_target_min": _ScalarSpec("number", min_value=0.0, min_inclusive=True, max_value=1.0),
    "p_target_max": _ScalarSpec("number", min_value=0.0, min_inclusive=True, max_value=1.0),
    "p_clamp_min": _ScalarSpec("number", min_value=0.0, min_inclusive=True, max_value=1.0),
    "p_clamp_max": _ScalarSpec("number", min_value=0.0, min_inclusive=True, max_value=1.0),
    "token_cap_day": _ScalarSpec("int", min_value=0),
    "token_cap_file": _ScalarSpec("int", min_value=0),
    "ai_max_output_tokens": _DictSpec(
        ("generate_questions", "check_questions", "test_connection"),
        _ScalarSpec("int", min_value=1),
    ),
    "ai_chars_per_token": _ScalarSpec("int", min_value=1),
    "ai_reserve_safety_factor": _ScalarSpec("number", min_value=1.0, min_inclusive=True),
    "prefetch_failure_cooldown_hours": _ScalarSpec("number", min_value=0.0, min_inclusive=True),
    "known_chapter_pct": _ScalarSpec("int", min_value=0, max_value=100),
    "question_mix_new": _DictSpec(
        ("remember", "understand", "apply"),
        _ScalarSpec("int", min_value=0),
    ),
    "question_mix_learning": _DictSpec(
        ("remember", "understand", "apply"),
        _ScalarSpec("int", min_value=0),
    ),
    "question_mix_known": _DictSpec(
        ("remember", "understand", "apply"),
        _ScalarSpec("int", min_value=0),
    ),
}


def _validate_scalar(dotted_key: str, value: Any, spec: _ScalarSpec) -> None:
    if spec.kind == "bool":
        if not isinstance(value, bool):
            raise LearningConfigError(
                f"Wrong type for learning config key '{dotted_key}': expected bool"
            )
        return

    if spec.kind == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            raise LearningConfigError(
                f"Wrong type for learning config key '{dotted_key}': expected int"
            )
        num = float(value)
    else:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise LearningConfigError(
                f"Wrong type for learning config key '{dotted_key}': expected number"
            )
        num = float(value)
        if not math.isfinite(num):
            raise LearningConfigError(
                f"Invalid value for learning config key '{dotted_key}': must be finite"
            )

    if spec.min_value is not None:
        too_small = num < spec.min_value if spec.min_inclusive else num <= spec.min_value
        if too_small:
            op = ">=" if spec.min_inclusive else ">"
            raise LearningConfigError(
                f"Out-of-range value for learning config key '{dotted_key}': "
                f"expected {op} {spec.min_value}"
            )
    if spec.max_value is not None and num > spec.max_value:
        raise LearningConfigError(
            f"Out-of-range value for learning config key '{dotted_key}': "
            f"expected <= {spec.max_value}"
        )


def _validate_dict(dotted_key: str, value: Any, spec: _DictSpec) -> None:
    if not isinstance(value, dict):
        raise LearningConfigError(
            f"Wrong type for learning config key '{dotted_key}': expected object"
        )
    expected_keys = set(spec.keys)
    actual_keys = set(value.keys())

    for subkey in spec.keys:
        if subkey not in actual_keys:
            raise LearningConfigError(f"Missing learning config key: '{dotted_key}.{subkey}'")
    for subkey in sorted(actual_keys - expected_keys):
        raise LearningConfigError(f"Unknown learning config key: '{dotted_key}.{subkey}'")
    for subkey in spec.keys:
        _validate_scalar(f"{dotted_key}.{subkey}", value[subkey], spec.value_spec)


def validate_learning_config(raw: Any) -> dict[str, Any]:
    """Validate a parsed learning config dictionary and return it if valid."""
    if not isinstance(raw, dict):
        raise LearningConfigError("Learning config root must be a JSON object")

    expected_keys = set(_SCHEMA.keys())
    actual_keys = set(raw.keys())

    for key in _SCHEMA:
        if key not in actual_keys:
            raise LearningConfigError(f"Missing learning config key: '{key}'")
    for key in sorted(actual_keys - expected_keys):
        raise LearningConfigError(f"Unknown learning config key: '{key}'")

    for key, spec in _SCHEMA.items():
        if isinstance(spec, _DictSpec):
            _validate_dict(key, raw[key], spec)
        else:
            _validate_scalar(key, raw[key], spec)

    for mix_key in ("question_mix_new", "question_mix_learning", "question_mix_known"):
        if sum(raw[mix_key].values()) < 1:
            raise LearningConfigError(
                f"Out-of-range value for learning config key '{mix_key}': sum must be >= 1"
            )

    return raw


def load_learning_config(path: Path | str | None = None) -> dict[str, Any]:
    """Load and validate learning configuration from JSON."""
    resolved = Path(path) if path is not None else DEFAULT_LEARNING_CONFIG_PATH
    try:
        text = resolved.read_text(encoding="utf-8")
    except OSError as exc:
        raise LearningConfigError(f"Cannot read learning config at {resolved}: {exc}") from exc

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise LearningConfigError(f"Invalid JSON in learning config at {resolved}: {exc}") from exc

    return validate_learning_config(parsed)
