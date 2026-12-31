"""Spaced-repetition scheduler interfaces and baseline implementations.

SM-2 uses pre-draw recall R: failures score 1, successes score 5 for
R >= 0.9, 4 for 0.7 <= R < 0.9 and 3 otherwise. The old binary 4/1
never changed EF: 4 adds zero and failures preserve EF.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from backend.sim.learner import ItemState
from backend.sim.sm2 import sm2_update


class Scheduler(ABC):
    """Abstract interface for review due-date schedulers."""

    name: str

    @abstractmethod
    def initial_due(self, start_day: int = 0) -> int:
        """Return the initial due day for an item introduced at ``start_day``."""

    @abstractmethod
    def next_due(
        self,
        item_state: ItemState,
        success: bool,
        day: int,
        recall: float | None = None,
    ) -> int:
        """Update scheduler fields on ``item_state`` and return next due day."""


class LeitnerScheduler(Scheduler):
    """Five-box Leitner scheduler with intervals (1, 2, 4, 8, 16) days."""

    BOX_INTERVALS: tuple[int, ...] = (1, 2, 4, 8, 16)

    def __init__(self) -> None:
        self.name = "leitner"

    def initial_due(self, start_day: int = 0) -> int:
        return start_day + self.BOX_INTERVALS[0]

    def next_due(
        self,
        item_state: ItemState,
        success: bool,
        day: int,
        recall: float | None = None,
    ) -> int:
        if success:
            item_state.box = min(len(self.BOX_INTERVALS), item_state.box + 1)
        else:
            item_state.box = 1
        interval = self.BOX_INTERVALS[item_state.box - 1]
        return day + interval


class FixedScheduler(Scheduler):
    """Fixed-interval scheduler that always schedules ``day + interval``."""

    def __init__(self, interval: int = 3) -> None:
        if interval < 1:
            raise ValueError("interval must be at least 1")
        self.interval = interval
        self.name = f"fixed-{interval}"

    def initial_due(self, start_day: int = 0) -> int:
        return start_day + self.interval

    def next_due(
        self,
        item_state: ItemState,
        success: bool,
        day: int,
        recall: float | None = None,
    ) -> int:
        _ = (item_state, success)
        return day + self.interval


class ExpandingFixedScheduler(Scheduler):
    """Advance one interval per review, independently of the outcome."""

    name = "fixed-expanding"
    intervals = (1, 3, 7, 14, 30, 60)

    def initial_due(self, start_day: int = 0) -> int:
        return start_day + self.intervals[0]

    def next_due(
        self,
        item_state: ItemState,
        success: bool,
        day: int,
        recall: float | None = None,
    ) -> int:
        item_state.repetitions = min(
            item_state.repetitions + 1, len(self.intervals) - 1
        )
        return day + self.intervals[item_state.repetitions]


def graded_quality(success: bool, recall: float) -> int:
    if not success:
        return 1
    if recall >= 0.9:
        return 5
    return 4 if recall >= 0.7 else 3


class SM2Scheduler(Scheduler):
    """Thin adapter delegating scheduling calculations to ``sm2_update``."""

    def __init__(
        self, pass_quality: int = 4, fail_quality: int = 1, *, graded: bool = True
    ) -> None:
        self.graded = graded
        self.pass_quality = pass_quality
        self.fail_quality = fail_quality
        self.name = "sm2"

    def initial_due(self, start_day: int = 0) -> int:
        return start_day + 1

    def next_due(
        self,
        item_state: ItemState,
        success: bool,
        day: int,
        recall: float | None = None,
    ) -> int:
        if self.graded and recall is not None:
            quality = graded_quality(success, recall)
        else:
            quality = self.pass_quality if success else self.fail_quality
        new_rep, new_interval, new_ef = sm2_update(
            quality,
            item_state.repetitions,
            item_state.interval,
            item_state.ef,
        )
        item_state.repetitions = new_rep
        item_state.interval = new_interval
        item_state.ef = new_ef
        return day + new_interval
