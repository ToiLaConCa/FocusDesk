"""Tests for learning_config loader/validation and pure answer-time signal classification."""

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from backend.app.learning_config import LearningConfigError, load_learning_config
from backend.app.logic.signals import (
    classify_answer_time,
    compute_effective_ms,
    compute_personal_median_ms,
    count_question_words,
    normalize_bloom_level,
)

VECTORS_PATH = Path(__file__).resolve().parents[1] / "vectors" / "signals.json"
VECTORS_DOC = json.loads(VECTORS_PATH.read_text(encoding="utf-8"))
VECTORS = VECTORS_DOC["cases"]


def _write_json(path: Path, data: Any) -> Path:
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


def test_default_learning_config_has_exact_start_values() -> None:
    cfg = load_learning_config()
    assert cfg == {
        "reading_words_per_sec": 4,
        "think_seconds": {"1": 3, "2": 8, "3": 20, "4": 35},
        "rushed_factor": 0.3,
        "slow_factor": 3,
        "median_min_samples": 20,
        "median_max_ms": 300000,
        "rushed_streak_hint": 3,
        "ask_confidence": True,
        "session_size": {"tired": 8, "normal": 12, "hyped": 16},
        "session_cap": 20,
        "new_per_session": {"tired": 5, "normal": 6, "hyped": 7},
        "max_new_per_chapter": 2,
        "reinsert_gap_first": 2,
        "reinsert_gap_second": 4,
        "max_wrong_per_session": 3,
        "leech_lapses": 6,
        "mastered_interval_days": 4,
        "level_up_distinct_questions": 2,
        "level_up_distinct_days": 2,
        "level_down_consecutive_wrong": 2,
        "recall_base": 0.9,
        "p_base": {"-1": 0.95, "0": 0.9, "1": 0.7, "2": 0.5, "3": 0.35},
        "p_target_min": 0.70,
        "p_target_max": 0.85,
        "p_clamp_min": 0.05,
        "p_clamp_max": 0.95,
        "token_cap_day": 200000,
        "token_cap_file": 60000,
        "ai_max_output_tokens": {
            "generate_questions": 6144,
            "check_questions": 2048,
            "test_connection": 2,
        },
        "ai_chars_per_token": 3,
        "ai_reserve_safety_factor": 1.5,
        "prefetch_failure_cooldown_hours": 24,
        "known_chapter_pct": 60,
        "question_mix_new": {"remember": 2, "understand": 2, "apply": 1},
        "question_mix_learning": {"remember": 1, "understand": 2, "apply": 2},
        "question_mix_known": {"remember": 0, "understand": 2, "apply": 3},
    }


def test_load_learning_config_rejects_missing_keys_with_dotted_name(tmp_path: Path) -> None:
    base = load_learning_config()

    missing_top = copy.deepcopy(base)
    del missing_top["token_cap_day"]
    with pytest.raises(LearningConfigError, match=r"token_cap_day"):
        load_learning_config(_write_json(tmp_path / "missing_top.json", missing_top))

    missing_nested = copy.deepcopy(base)
    del missing_nested["think_seconds"]["4"]
    with pytest.raises(LearningConfigError, match=r"think_seconds\.4"):
        load_learning_config(_write_json(tmp_path / "missing_nested.json", missing_nested))

    missing_p_base = copy.deepcopy(base)
    del missing_p_base["p_base"]["-1"]
    with pytest.raises(LearningConfigError, match=r"p_base\.-1"):
        load_learning_config(_write_json(tmp_path / "missing_pbase.json", missing_p_base))

    missing_out = copy.deepcopy(base)
    del missing_out["ai_max_output_tokens"]["test_connection"]
    with pytest.raises(LearningConfigError, match=r"ai_max_output_tokens\.test_connection"):
        load_learning_config(_write_json(tmp_path / "missing_out.json", missing_out))

    missing_cd = copy.deepcopy(base)
    del missing_cd["prefetch_failure_cooldown_hours"]
    with pytest.raises(LearningConfigError, match=r"prefetch_failure_cooldown_hours"):
        load_learning_config(_write_json(tmp_path / "missing_cd.json", missing_cd))


def test_load_learning_config_rejects_unknown_keys_with_dotted_name(tmp_path: Path) -> None:
    base = load_learning_config()

    unknown_top = copy.deepcopy(base)
    unknown_top["extra_knob"] = 1
    with pytest.raises(LearningConfigError, match=r"extra_knob"):
        load_learning_config(_write_json(tmp_path / "unknown_top.json", unknown_top))

    unknown_nested = copy.deepcopy(base)
    unknown_nested["session_size"]["caffeinated"] = 30
    with pytest.raises(LearningConfigError, match=r"session_size\.caffeinated"):
        load_learning_config(_write_json(tmp_path / "unknown_nested.json", unknown_nested))

    unknown_out = copy.deepcopy(base)
    unknown_out["ai_max_output_tokens"]["summarize"] = 512
    with pytest.raises(LearningConfigError, match=r"ai_max_output_tokens\.summarize"):
        load_learning_config(_write_json(tmp_path / "unknown_out.json", unknown_out))


@pytest.mark.parametrize(
    ("dotted_path", "bad_value"),
    [
        (("reading_words_per_sec",), "4"),
        (("reading_words_per_sec",), True),
        (("reading_words_per_sec",), 0),
        (("think_seconds",), [3, 8, 20, 35]),
        (("think_seconds", "2"), "8"),
        (("think_seconds", "2"), False),
        (("median_min_samples",), 20.5),
        (("median_min_samples",), True),
        (("ask_confidence",), 1),
        (("ask_confidence",), "true"),
        (("session_size", "tired"), 8.5),
        (("new_per_session", "hyped"), "7"),
        (("p_base", "0"), "0.9"),
        (("p_clamp_max",), 1.5),
        (("token_cap_file",), 60000.0),
        (("ai_reserve_safety_factor",), "1.5"),
        (("ai_reserve_safety_factor",), True),
        (("ai_reserve_safety_factor",), 0.5),
        (("ai_reserve_safety_factor",), 0),
        (("ai_max_output_tokens",), 2048),
        (("ai_max_output_tokens", "generate_questions"), 0),
        (("ai_max_output_tokens", "test_connection"), True),
        (("ai_max_output_tokens", "test_connection"), 2.5),
        (("prefetch_failure_cooldown_hours",), "24"),
        (("prefetch_failure_cooldown_hours",), True),
        (("prefetch_failure_cooldown_hours",), -1),
    ],
)
def test_load_learning_config_rejects_wrong_types_with_dotted_name(
    tmp_path: Path,
    dotted_path: tuple[str, ...],
    bad_value: Any,
) -> None:
    cfg = copy.deepcopy(load_learning_config())
    target: dict[str, Any] = cfg
    for part in dotted_path[:-1]:
        target = target[part]
    target[dotted_path[-1]] = bad_value

    expected_dotted = ".".join(dotted_path)
    with pytest.raises(LearningConfigError) as exc_info:
        load_learning_config(_write_json(tmp_path / "bad_type.json", cfg))
    assert expected_dotted in str(exc_info.value)


def test_load_learning_config_rejects_non_object_root_and_missing_file(tmp_path: Path) -> None:
    with pytest.raises(LearningConfigError):
        load_learning_config(_write_json(tmp_path / "list.json", [1, 2, 3]))
    with pytest.raises(LearningConfigError):
        load_learning_config(tmp_path / "does_not_exist.json")


def test_changing_config_changes_signal_classification(tmp_path: Path) -> None:
    custom = copy.deepcopy(load_learning_config())
    custom["reading_words_per_sec"] = 2
    custom["rushed_factor"] = 0.5
    loaded = load_learning_config(_write_json(tmp_path / "custom.json", custom))

    res = classify_answer_time(
        response_ms=2999,
        hidden_ms=0,
        question="One two three four five six seven eight",
        options=["Alpha", "Beta", "Gamma", "Delta"],
        bloom_level=1,
        config=loaded,
    )
    assert res["t_read_ms"] == 6000.0
    assert res["speed_flag"] == "rushed"


@pytest.mark.parametrize("case", VECTORS, ids=[c["name"] for c in VECTORS])
def test_signals_match_shared_vectors(case: dict[str, Any]) -> None:
    cfg = copy.deepcopy(load_learning_config())
    if "config" in case:
        for k, v in case["config"].items():
            cfg[k] = v

    inp = case["input"]
    actual = classify_answer_time(
        response_ms=inp["response_ms"],
        hidden_ms=inp["hidden_ms"],
        question=inp["question"],
        options=inp["options"],
        bloom_level=inp["bloom_level"],
        config=cfg,
        samples=inp.get("samples"),
    )
    assert actual == case["expected"]


def test_helper_functions_and_bloom_normalization() -> None:
    assert compute_effective_ms(5000, 1200) == 3800
    assert compute_effective_ms(1000, 1500) == 0
    assert count_question_words("  Hello   world ", [" A ", " B C "]) == 5

    assert normalize_bloom_level(None) == 1
    assert normalize_bloom_level("remember") == 1
    assert normalize_bloom_level("understand") == 2
    assert normalize_bloom_level("apply") == 3
    assert normalize_bloom_level("analyze") == 4
    assert normalize_bloom_level("evaluate") == 4
    assert normalize_bloom_level("create") == 4
    assert normalize_bloom_level("3") == 3
    assert normalize_bloom_level(6) == 4

    cfg = load_learning_config()
    assert compute_personal_median_ms([1000] * 19, 1, cfg) is None
    assert compute_personal_median_ms([1000] * 10 + [2000] * 10, 1, cfg) == 1500.0
    assert compute_personal_median_ms([1000] * 19 + [300001], 1, cfg) is None
    assert compute_personal_median_ms([1000] * 19 + [300000], 1, cfg) == 1000.0
