"""Tests and shared vector harness for concept ladder scaffolding (M6)."""

import copy
import json
from collections.abc import Mapping
from dataclasses import FrozenInstanceError
from pathlib import Path
from typing import Any

import pytest

from backend.app.learning_config import load_learning_config
from backend.app.logic import ladder
from backend.app.logic.ladder import AnswerEvent, LadderState, apply_answer, replay

VECTORS_PATH = Path(__file__).resolve().parents[1] / "vectors" / "ladder.json"
VECTORS_DOC = json.loads(VECTORS_PATH.read_text(encoding="utf-8"))
SINGLE_CASES: list[dict[str, Any]] = VECTORS_DOC["cases"]
SEQUENCE_CASES: list[dict[str, Any]] = VECTORS_DOC["sequence_cases"]


def _state_from_dict(raw: dict[str, Any] | None) -> LadderState | None:
    if raw is None:
        return None
    hits = tuple((int(pair[0]), str(pair[1])) for pair in raw["hits"])
    return LadderState(
        level=int(raw["level"]),
        hits=hits,
        wrong_streak=int(raw["wrong_streak"]),
        last_wrong_session=raw["last_wrong_session"],
        lapses=int(raw["lapses"]),
        is_leech=bool(raw["is_leech"]),
    )


def _event_from_dict(raw: dict[str, Any]) -> AnswerEvent:
    return AnswerEvent(
        event_id=str(raw["event_id"]),
        answered_at=str(raw["answered_at"]),
        local_date=str(raw["local_date"]),
        session_id=raw["session_id"],
        question_id=int(raw["question_id"]),
        question_level=int(raw["question_level"]),
        result=str(raw["result"]),
        confidence=raw["confidence"],
        speed_flag=raw["speed_flag"],
        mastered=bool(raw["mastered"]),
    )


def _merged_config(overrides: dict[str, Any] | None) -> dict[str, Any]:
    cfg = copy.deepcopy(load_learning_config())
    if overrides:
        for key, value in overrides.items():
            cfg[key] = value
    return cfg


def test_ladder_state_is_frozen_and_has_defaults() -> None:
    state = LadderState()
    assert state == LadderState(
        level=1,
        hits=(),
        wrong_streak=0,
        last_wrong_session=None,
        lapses=0,
        is_leech=False,
    )
    assert hash(state) is not None
    with pytest.raises(FrozenInstanceError):
        state.level = 2  # type: ignore[misc]


def test_answer_event_is_frozen_and_accepts_default_mastered() -> None:
    event = AnswerEvent(
        event_id="ev-1",
        answered_at="2026-12-01T08:00:00Z",
        local_date="2026-12-01",
        session_id=42,
        question_id=7,
        question_level=1,
        result="correct",
        confidence="sure",
        speed_flag="normal",
    )
    assert event.mastered is False
    with pytest.raises(FrozenInstanceError):
        event.result = "wrong"  # type: ignore[misc]


def test_replay_empty_events_returns_initial_or_default() -> None:
    cfg = load_learning_config()
    assert replay([], cfg) == LadderState()

    custom = LadderState(
        level=3,
        hits=((11, "2026-12-01"),),
        wrong_streak=1,
        last_wrong_session=5,
        lapses=2,
        is_leech=False,
    )
    assert replay([], cfg, initial=custom) == custom


def test_replay_sorts_by_answered_at_and_event_id_and_dedups(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = load_learning_config()
    applied: list[tuple[str, str]] = []

    def _recording_apply(
        state: LadderState,
        event: AnswerEvent,
        config: Mapping[str, Any],
    ) -> LadderState:
        assert config is cfg
        applied.append((event.event_id, event.answered_at))
        return LadderState(level=state.level + 1)

    monkeypatch.setattr(ladder, "apply_answer", _recording_apply)

    events = [
        AnswerEvent(
            "e-b", "2026-12-01T10:00:00Z", "2026-12-01", 1, 2, 1, "correct", "sure", "normal"
        ),
        AnswerEvent(
            "e-c", "2026-12-02T09:00:00Z", "2026-12-02", 2, 3, 1, "correct", "sure", "normal"
        ),
        AnswerEvent(
            "e-a", "2026-12-01T10:00:00Z", "2026-12-01", 1, 1, 1, "correct", "sure", "normal"
        ),
        AnswerEvent(
            "e-b", "2026-12-01T10:00:00Z", "2026-12-01", 1, 2, 1, "correct", "sure", "normal"
        ),
    ]
    final_state = replay(iter(events), cfg, initial=LadderState(level=0))
    assert applied == [
        ("e-a", "2026-12-01T10:00:00Z"),
        ("e-b", "2026-12-01T10:00:00Z"),
        ("e-c", "2026-12-02T09:00:00Z"),
    ]
    assert final_state == LadderState(level=3)


def test_ladder_vectors_file_has_unique_names_and_valid_thresholds() -> None:
    cfg = load_learning_config()
    for key, value in VECTORS_DOC["default_config"].items():
        assert cfg[key] == value

    single_names = [c["name"] for c in SINGLE_CASES]
    seq_names = [c["name"] for c in SEQUENCE_CASES]
    assert len(single_names) == len(set(single_names))
    assert len(seq_names) == len(set(seq_names))


@pytest.mark.xfail(raises=NotImplementedError, strict=False)
@pytest.mark.parametrize("case", SINGLE_CASES, ids=[c["name"] for c in SINGLE_CASES])
def test_apply_answer_matches_vectors(case: dict[str, Any]) -> None:
    cfg = _merged_config(case.get("config"))
    initial = _state_from_dict(case["initial"])
    assert initial is not None
    event = _event_from_dict(case["event"])
    expected = _state_from_dict(case["expected"])
    actual = apply_answer(initial, event, cfg)
    assert actual == expected


@pytest.mark.xfail(raises=NotImplementedError, strict=False)
@pytest.mark.parametrize("case", SEQUENCE_CASES, ids=[c["name"] for c in SEQUENCE_CASES])
def test_replay_matches_sequence_vectors(case: dict[str, Any]) -> None:
    cfg = _merged_config(case.get("config"))
    initial = _state_from_dict(case["initial"])
    events = [_event_from_dict(raw) for raw in case["events"]]
    expected = _state_from_dict(case["expected"])
    actual = replay(events, cfg, initial=initial)
    assert actual == expected
