"""Pure answer-time signal classification backed by learning_config.json."""

import math
from collections.abc import Mapping, Sequence
from typing import Any

_BLOOM_LABEL_TO_LEVEL: dict[str, int] = {
    "remember": 1,
    "understand": 2,
    "apply": 3,
    "analyze": 4,
    "evaluate": 4,
    "create": 4,
}


def count_words(text: str) -> int:
    """Count whitespace-delimited words in a string."""
    if not text:
        return 0
    return len(text.split())


def count_question_words(question: str, options: Sequence[str] | None = None) -> int:
    """Count total words across the question stem and all answer options."""
    total = count_words(question)
    if options:
        for opt in options:
            total += count_words(opt)
    return total


def normalize_bloom_level(bloom: int | str | None) -> int:
    """Normalize a Bloom level (int 1..6 or label string) into 1..4 (default 1)."""
    if bloom is None or isinstance(bloom, bool):
        return 1
    if isinstance(bloom, int):
        return max(1, min(4, bloom))
    label = bloom.strip().lower()
    if not label:
        return 1
    if label in _BLOOM_LABEL_TO_LEVEL:
        return _BLOOM_LABEL_TO_LEVEL[label]
    if label.lstrip("-").isdigit():
        return max(1, min(4, int(label)))
    return 1


def compute_effective_ms(response_ms: float, hidden_ms: float = 0) -> float:
    """Return active response duration in ms after subtracting hidden tab time."""
    return max(0, response_ms - hidden_ms)


def _extract_sample_effective_ms(
    item: float | Mapping[str, Any],
    target_level: int,
) -> float | None:
    if isinstance(item, Mapping):
        if "bloom_level" in item or "level" in item:
            raw_level = item.get("bloom_level", item.get("level"))
            if normalize_bloom_level(raw_level) != target_level:
                return None
        if "result" in item:
            if item["result"] != "correct":
                return None
        elif "is_correct" in item and not item["is_correct"]:
            return None
        if "confidence" in item and item["confidence"] != "sure":
            return None

        if item.get("effective_ms") is not None:
            raw_eff = item["effective_ms"]
            if isinstance(raw_eff, bool) or not isinstance(raw_eff, (int, float)):
                return None
            return max(0.0, float(raw_eff))

        resp = item.get("response_ms")
        hid = item.get("hidden_ms", 0)
        if isinstance(resp, bool) or not isinstance(resp, (int, float)):
            return None
        if isinstance(hid, bool) or not isinstance(hid, (int, float)):
            hid = 0
        return max(0.0, float(resp) - float(hid))

    if isinstance(item, bool) or not isinstance(item, (int, float)):
        return None
    return float(item)


def compute_personal_median_ms(
    samples: Sequence[int | float | Mapping[str, Any]] | None,
    bloom_level: int | str | None,
    config: Mapping[str, Any],
) -> float | None:
    """Compute personal median effective_ms at bloom_level if enough valid samples exist."""
    if not samples:
        return None

    target_level = normalize_bloom_level(bloom_level)
    min_samples = int(config["median_min_samples"])
    max_ms = float(config["median_max_ms"])

    valid: list[float] = []
    for item in samples:
        eff = _extract_sample_effective_ms(item, target_level)
        if eff is None or not math.isfinite(eff) or eff < 0.0 or eff > max_ms:
            continue
        valid.append(eff)

    if not valid or len(valid) < min_samples:
        return None

    valid.sort()
    mid = len(valid) // 2
    if len(valid) % 2 == 1:
        return float(valid[mid])
    return (valid[mid - 1] + valid[mid]) / 2.0


def _config_think_ms(bloom_level: int, config: Mapping[str, Any]) -> float:
    think_map = config["think_seconds"]
    key = str(bloom_level)
    if key in think_map:
        return float(think_map[key]) * 1000.0
    return float(think_map[bloom_level]) * 1000.0


def classify_answer_time(
    response_ms: float,
    hidden_ms: float,
    question: str,
    options: Sequence[str] | None,
    bloom_level: int | str | None,
    config: Mapping[str, Any],
    samples: Sequence[int | float | Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Classify an answer response time as 'rushed', 'normal', or 'slow'."""
    effective_ms = compute_effective_ms(response_ms, hidden_ms)
    word_count = count_question_words(question, options)
    reading_speed = float(config["reading_words_per_sec"])
    t_read_ms = (word_count / reading_speed) * 1000.0

    level = normalize_bloom_level(bloom_level)
    personal_median = compute_personal_median_ms(samples, level, config)
    if personal_median is not None:
        think_ms = personal_median
        used_personal_median = True
    else:
        think_ms = _config_think_ms(level, config)
        used_personal_median = False

    t_expected_ms = t_read_ms + think_ms
    rushed_factor = float(config["rushed_factor"])
    slow_factor = float(config["slow_factor"])

    if effective_ms < rushed_factor * t_read_ms:
        speed_flag = "rushed"
    elif effective_ms > slow_factor * t_expected_ms:
        speed_flag = "slow"
    else:
        speed_flag = "normal"

    return {
        "effective_ms": effective_ms,
        "word_count": word_count,
        "t_read_ms": t_read_ms,
        "think_ms": think_ms,
        "t_expected_ms": t_expected_ms,
        "used_personal_median": used_personal_median,
        "speed_flag": speed_flag,
    }
