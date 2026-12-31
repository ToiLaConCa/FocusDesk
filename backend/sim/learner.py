"""Exponential-forgetting learner model for spaced-repetition simulation."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Literal

MIN_STABILITY_RESET = 0.1


@dataclass
class LearnerParams:
    """Parameters governing item memory stability and review outcomes."""

    s0: float = 1.0
    growth: float = 2.0
    s_reset: float | None = None
    lapse_model: Literal["reset", "halve"] = "reset"

    def __post_init__(self) -> None:
        if self.lapse_model not in ("reset", "halve"):
            raise ValueError("lapse_model must be reset or halve")
        if self.s0 <= 0.0:
            raise ValueError("s0 must be positive")
        if self.growth <= 0.0:
            raise ValueError("growth must be positive")
        raw_reset = 0.5 * self.s0 if self.s_reset is None else float(self.s_reset)
        self.s_reset = max(MIN_STABILITY_RESET, raw_reset)


@dataclass
class ItemState:
    """Mutable simulation state for a single flashcard/item."""

    item_id: int
    stability: float
    last_review_day: int = 0
    due_day: int = 1
    box: int = 1
    repetitions: int = 0
    interval: int = 0
    ef: float = 2.5


def recall_probability(stability: float, days_elapsed: float) -> float:
    """Return recall probability R = exp(-t / S) for elapsed time t >= 0."""
    if stability <= 0.0:
        raise ValueError("stability must be positive")
    t = max(0.0, float(days_elapsed))
    return math.exp(-t / stability)


@dataclass(frozen=True)
class ReviewResult:
    success: bool
    recall: float


def review_item(
    item: ItemState,
    day: int,
    params: LearnerParams,
    rng: random.Random,
) -> ReviewResult:
    """Simulate reviewing `item` on `day`, updating stability and review day."""
    t = max(0, day - item.last_review_day)
    r = recall_probability(item.stability, t)
    u = rng.random()
    success = u < r
    if success:
        item.stability *= params.growth
    elif params.lapse_model == "halve":
        item.stability = max(MIN_STABILITY_RESET, 0.5 * item.stability)
    else:
        reset_val = MIN_STABILITY_RESET if params.s_reset is None else params.s_reset
        item.stability = max(MIN_STABILITY_RESET, reset_val)
    item.last_review_day = day
    return ReviewResult(success, r)
