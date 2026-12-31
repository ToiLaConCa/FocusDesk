"""Tests and shared vector harness for prediction, session selection, and ordering (M9)."""

import copy
import itertools
import json
from dataclasses import FrozenInstanceError, fields
from pathlib import Path
from typing import Any

import pytest

from backend.app.learning_config import load_learning_config
from backend.app.logic.daily import Candidate, order_session, select_session
from backend.app.logic.organize import resolve_chapter
from backend.app.logic.predict import probability, recall

VECTORS_PATH = Path(__file__).resolve().parents[1] / "vectors" / "selection.json"
VECTORS_DOC = json.loads(VECTORS_PATH.read_text(encoding="utf-8"))
RECALL_CASES: list[dict[str, Any]] = VECTORS_DOC["recall_cases"]
PROBABILITY_CASES: list[dict[str, Any]] = VECTORS_DOC["probability_cases"]
SELECT_CASES: list[dict[str, Any]] = VECTORS_DOC["select_session_cases"]
ORDER_CASES: list[dict[str, Any]] = VECTORS_DOC["order_session_cases"]


def _merged_config(overrides: dict[str, Any] | None) -> dict[str, Any]:
    cfg = copy.deepcopy(load_learning_config())
    if overrides:
        for key, value in overrides.items():
            cfg[key] = copy.deepcopy(value)
    return cfg


def _candidate_from_dict(raw: dict[str, Any]) -> Candidate:
    return Candidate(
        question_id=int(raw["question_id"]),
        concept_id=raw["concept_id"],
        chapter=raw["chapter"],
        p=float(raw["p"]),
        due=bool(raw["due"]),
        days_overdue=float(raw["days_overdue"]),
        misconception=bool(raw["misconception"]),
        recent_wrong=bool(raw["recent_wrong"]),
        guessed_correct=bool(raw["guessed_correct"]),
        is_new=bool(raw["is_new"]),
    )


def test_candidate_is_frozen_has_exact_fields_and_defaults() -> None:
    expected_fields = (
        "question_id",
        "concept_id",
        "chapter",
        "p",
        "due",
        "days_overdue",
        "misconception",
        "recent_wrong",
        "guessed_correct",
        "is_new",
    )
    assert tuple(f.name for f in fields(Candidate)) == expected_fields

    cand = Candidate(question_id=1, concept_id=10, chapter="Ch1", p=0.75)
    assert cand == Candidate(1, 10, "Ch1", 0.75, False, 0.0, False, False, False, False)
    assert hash(cand) is not None
    with pytest.raises(FrozenInstanceError):
        cand.p = 0.5  # type: ignore[misc]


def test_selection_vectors_file_has_unique_names_and_valid_thresholds() -> None:
    cfg = load_learning_config()
    for key, value in VECTORS_DOC["default_config"].items():
        assert cfg[key] == value

    for section in (RECALL_CASES, PROBABILITY_CASES, SELECT_CASES, ORDER_CASES):
        names = [case["name"] for case in section]
        assert len(names) == len(set(names))


@pytest.mark.xfail(raises=NotImplementedError, strict=False)
@pytest.mark.parametrize("case", RECALL_CASES, ids=[c["name"] for c in RECALL_CASES])
def test_recall_matches_vectors(case: dict[str, Any]) -> None:
    cfg = _merged_config(case.get("config"))
    actual = recall(
        float(case["days_since"]),
        float(case["interval_days"]),
        cfg,
    )
    assert actual == pytest.approx(float(case["expected"]), abs=1e-9)


@pytest.mark.xfail(raises=NotImplementedError, strict=False)
@pytest.mark.parametrize("case", PROBABILITY_CASES, ids=[c["name"] for c in PROBABILITY_CASES])
def test_probability_matches_vectors(case: dict[str, Any]) -> None:
    cfg = _merged_config(case.get("config"))
    actual = probability(
        int(case["level_gap"]),
        float(case["days_since"]),
        float(case["interval_days"]),
        cfg,
    )
    assert actual == pytest.approx(float(case["expected"]), abs=1e-9)


@pytest.mark.xfail(raises=NotImplementedError, strict=False)
@pytest.mark.parametrize("case", SELECT_CASES, ids=[c["name"] for c in SELECT_CASES])
def test_select_session_matches_vectors(case: dict[str, Any]) -> None:
    cfg = _merged_config(case.get("config"))
    mood = str(case["mood"])
    candidates = [_candidate_from_dict(raw) for raw in case["candidates"]]
    expected_ids: list[int] = [int(qid) for qid in case["expected_question_ids"]]

    selected = select_session(candidates, mood, cfg)
    selected_ids = [item.question_id for item in selected]

    assert len(selected_ids) == len(expected_ids)
    assert len(selected_ids) == len(set(selected_ids))
    assert set(selected_ids) == set(expected_ids)

    non_none_concepts = [item.concept_id for item in selected if item.concept_id is not None]
    assert len(non_none_concepts) == len(set(non_none_concepts))

    max_allowed = min(int(cfg["session_size"][mood]), int(cfg["session_cap"]))
    assert len(selected) <= max_allowed
    assert sum(1 for item in selected if item.is_new) <= int(cfg["new_per_session"][mood])

    expected_p_by_qid = case.get("expected_p_by_qid")
    if expected_p_by_qid:
        by_qid = {str(item.question_id): item.p for item in selected}
        for qid_str, expected_p in expected_p_by_qid.items():
            assert by_qid[qid_str] == pytest.approx(float(expected_p), abs=1e-9)

    reversed_selected = select_session(list(reversed(candidates)), mood, cfg)
    assert [item.question_id for item in reversed_selected] == selected_ids


@pytest.mark.xfail(raises=NotImplementedError, strict=False)
def test_select_session_mood_sizes_and_new_caps() -> None:
    cfg = load_learning_config()
    due_pool = [
        Candidate(
            question_id=i,
            concept_id=i,
            chapter="Ch1",
            p=0.75,
            due=True,
            days_overdue=float(i),
        )
        for i in range(1, 21)
    ]

    normal_sel = select_session(due_pool, "normal", cfg)
    hyped_sel = select_session(due_pool, "hyped", cfg)
    assert {c.question_id for c in normal_sel} == set(range(9, 21))
    assert {c.question_id for c in hyped_sel} == set(range(5, 21))

    new_pool = [
        Candidate(
            question_id=i,
            concept_id=i,
            chapter=f"Ch{((i - 1) // 2) + 1}",
            p=0.75,
            is_new=True,
        )
        for i in range(1, 13)
    ]
    assert len(select_session(new_pool, "tired", cfg)) == 5
    assert len(select_session(new_pool, "normal", cfg)) == 6
    assert len(select_session(new_pool, "hyped", cfg)) == 7


@pytest.mark.xfail(raises=NotImplementedError, strict=False)
def test_select_session_chapter_cap_and_config_sensitivity() -> None:
    base_cfg = load_learning_config()
    candidates = [
        Candidate(question_id=1, concept_id=1, chapter="Ch1", p=0.75, is_new=True),
        Candidate(question_id=2, concept_id=2, chapter="Ch1", p=0.75, is_new=True),
        Candidate(question_id=3, concept_id=3, chapter="Ch1", p=0.75, is_new=True),
        Candidate(question_id=4, concept_id=4, chapter="Ch2", p=0.40, is_new=True),
        Candidate(question_id=5, concept_id=5, chapter="Ch2", p=0.40, is_new=True),
        Candidate(question_id=6, concept_id=6, chapter="Ch3", p=0.40, is_new=True),
        Candidate(question_id=7, concept_id=7, chapter="Ch3", p=0.40, is_new=True),
    ]
    selected = select_session(candidates, "normal", base_cfg)
    counts: dict[str, int] = {}
    for item in selected:
        ch = resolve_chapter(item.chapter)
        counts[ch] = counts.get(ch, 0) + 1
    assert len(selected) == 6
    assert all(count <= int(base_cfg["max_new_per_chapter"]) for count in counts.values())

    tight_cfg = copy.deepcopy(base_cfg)
    tight_cfg["p_target_min"] = 0.80
    tight_cfg["p_target_max"] = 0.90
    dup_concept = [
        Candidate(question_id=10, concept_id=99, chapter="Ch1", p=0.75, due=True),
        Candidate(question_id=11, concept_id=99, chapter="Ch1", p=0.84, due=True),
    ]
    assert [c.question_id for c in select_session(dup_concept, "normal", base_cfg)] == [10]
    assert [c.question_id for c in select_session(dup_concept, "normal", tight_cfg)] == [11]


@pytest.mark.xfail(raises=NotImplementedError, strict=False)
@pytest.mark.parametrize("case", ORDER_CASES, ids=[c["name"] for c in ORDER_CASES])
def test_order_session_matches_vectors(case: dict[str, Any]) -> None:
    items = [_candidate_from_dict(raw) for raw in case["items"]]
    ordered = order_session(items)
    ordered_ids = [item.question_id for item in ordered]

    assert sorted(ordered_ids) == sorted(item.question_id for item in items)

    if "exact_question_ids" in case:
        assert ordered_ids == [int(qid) for qid in case["exact_question_ids"]]

    if items:
        min_p = min(item.p for item in items)
        assert ordered[-1].p == pytest.approx(min_p, abs=1e-9)

    if case["require_no_adjacent_same_concept"]:
        for prev, curr in itertools.pairwise(ordered):
            if prev.concept_id is not None and curr.concept_id is not None:
                assert prev.concept_id != curr.concept_id

    assert [item.question_id for item in order_session(list(reversed(items)))] == ordered_ids
