"""Retention before the reviews of a day (docs/sim.md)."""

from math import exp

import pytest

from backend.sim.learner import LearnerParams
from backend.sim.run import DEFAULT_CASES
from backend.sim.runner import simulate
from backend.sim.schedulers import FixedScheduler, SM2Scheduler


def test_before_is_taken_ahead_of_the_reviews():
    result = simulate(FixedScheduler(3), LearnerParams(s0=2.0), 5, 4, seed=1)
    # Nothing is due on days 1 and 2; on day 3 every item is reviewed, so only the number after it is 1.
    assert result.daily_before[:3] == pytest.approx([exp(-0.5), exp(-1), exp(-1.5)])
    assert result.daily_retention[:3] == pytest.approx([exp(-0.5), exp(-1), 1.0])
    assert result.mean_before == pytest.approx(sum(result.daily_before) / 4)


def test_a_forgotten_item_counts_as_known_only_after_the_review():
    fast = simulate(SM2Scheduler(), DEFAULT_CASES[0].params, 100, 60, seed=1)
    assert fast.mean_retention > 0.99 and fast.mean_before < 0.03
