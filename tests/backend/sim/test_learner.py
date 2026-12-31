"""Harness tests for the exponential-forgetting learner model."""

from __future__ import annotations

import math
import random
from typing import Any, Literal

import pytest

from backend.sim.learner import (
    ItemState,
    LearnerParams,
    recall_probability,
    review_item,
)


def test_recall_probability_exponential_decay() -> None:
    assert recall_probability(2.0, 0.0) == pytest.approx(1.0)
    assert recall_probability(2.0, 2.0) == pytest.approx(math.exp(-1.0))
    assert recall_probability(4.0, 2.0) > recall_probability(2.0, 2.0)


def test_learner_params_reset_default_and_floor() -> None:
    default_params = LearnerParams()
    assert default_params.s0 == 1.0
    assert default_params.growth == 2.0
    assert default_params.s_reset == pytest.approx(0.5)

    floored_params = LearnerParams(s0=0.1, growth=2.0)
    assert floored_params.s_reset == pytest.approx(0.1)


def test_review_item_growth_on_success_and_reset_on_failure() -> None:
    params = LearnerParams(s0=2.0, growth=2.5, s_reset=0.4)
    rng = random.Random(123)

    # Elapsed t = 0 => R = 1.0 => u < 1.0 always succeeds.
    item_pass = ItemState(item_id=0, stability=2.0, last_review_day=5)
    assert review_item(item_pass, day=5, params=params, rng=rng).success is True
    assert item_pass.stability == pytest.approx(5.0)
    assert item_pass.last_review_day == 5

    # Huge elapsed t => R ~ 0.0 => review fails and resets stability.
    item_fail = ItemState(item_id=1, stability=2.0, last_review_day=0)
    assert review_item(item_fail, day=10_000, params=params, rng=rng).success is False
    assert item_fail.stability == pytest.approx(0.4)
    assert item_fail.last_review_day == 10_000


def test_review_item_deterministic_for_same_seed() -> None:
    params = LearnerParams(s0=1.0, growth=2.0)

    def run_seq(seed: int) -> list[tuple[bool, float]]:
        rng = random.Random(seed)
        item = ItemState(item_id=0, stability=params.s0, last_review_day=0)
        seq: list[tuple[bool, float]] = []
        for day in range(1, 20):
            ok = review_item(item, day=day, params=params, rng=rng)
            seq.append((ok.success, item.stability))
        return seq

    assert run_seq(77) == run_seq(77)


def test_review_returns_pre_review_probability_and_draws_once() -> None:
    rng = random.Random(7)
    reference = random.Random(7)
    result = review_item(ItemState(0, 2), 2, LearnerParams(), rng)
    assert result.recall == math.exp(-1)
    assert result.success == (reference.random() < result.recall)
    assert rng.getstate() == reference.getstate()


def test_halve_uses_current_stability_and_floor() -> None:
    params = LearnerParams(lapse_model="halve")
    for stability, expected in [(8.0, 4.0), (0.15, 0.1)]:
        item = ItemState(0, stability)
        assert not review_item(item, 10000, params, random.Random(1)).success
        assert item.stability == expected


@pytest.mark.parametrize("model", ["bogus", "Reset", None])
def test_invalid_lapse_model_rejected_at_construction(model: Any) -> None:
    with pytest.raises(ValueError, match="reset.*halve"):
        LearnerParams(lapse_model=model)


@pytest.mark.parametrize("model", ["reset", "halve"])
def test_valid_lapse_model(model: Literal["reset", "halve"]) -> None:
    assert LearnerParams(lapse_model=model).lapse_model == model
