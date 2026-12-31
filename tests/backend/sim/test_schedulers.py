"""Harness tests for Leitner, Fixed, and SM-2 adapter schedulers."""

from __future__ import annotations

from backend.sim.learner import ItemState
from backend.sim.schedulers import FixedScheduler, LeitnerScheduler, SM2Scheduler


def test_leitner_scheduler_boxes_and_reset() -> None:
    sched = LeitnerScheduler()
    item = ItemState(item_id=1, stability=1.0, due_day=sched.initial_due(0))
    assert item.due_day == 1
    assert item.box == 1

    # Success advances boxes: 1 -> 2 (2d) -> 3 (4d) -> 4 (8d) -> 5 (16d) -> 5 (16d)
    expected_intervals = (2, 4, 8, 16, 16)
    day = 1
    for expected_iv in expected_intervals:
        next_day = sched.next_due(item, success=True, day=day)
        assert next_day == day + expected_iv
        day = next_day
    assert item.box == 5

    # Failure resets back to box 1 (interval 1)
    reset_day = sched.next_due(item, success=False, day=day)
    assert item.box == 1
    assert reset_day == day + 1


def test_fixed_scheduler_constant_interval() -> None:
    sched = FixedScheduler(interval=3)
    item = ItemState(item_id=2, stability=1.0, due_day=sched.initial_due(0))
    assert item.due_day == 3
    assert sched.next_due(item, success=True, day=3) == 6
    assert sched.next_due(item, success=False, day=6) == 9


def test_sm2_scheduler_intervals_and_reset() -> None:
    sched = SM2Scheduler()
    item = ItemState(item_id=3, stability=1.0, due_day=sched.initial_due(0))
    assert item.due_day == 1

    # Successes follow SM-2 progression: I(1)=1, I(2)=6, I(3)=round(6*ef) > 6
    day1 = sched.next_due(item, success=True, day=1)
    assert day1 == 2

    day2 = sched.next_due(item, success=True, day=day1)
    assert day2 == 8

    day3 = sched.next_due(item, success=True, day=day2)
    assert day3 > day2 + 6

    # Failure resets interval back to 1 day
    reset_day = sched.next_due(item, success=False, day=day3)
    assert reset_day == day3 + 1


def test_expanding_is_per_item_and_advances_even_on_failure() -> None:
    from backend.sim.schedulers import ExpandingFixedScheduler

    scheduler = ExpandingFixedScheduler()
    item = ItemState(0, 1)
    day = scheduler.initial_due(4)
    assert day == 5
    for i, interval in enumerate((3, 7, 14, 30, 60, 60, 60)):
        due = scheduler.next_due(item, bool(i % 2), day, recall=0.6)
        assert due == day + interval
        day = due
    assert scheduler.next_due(ItemState(1, 1), True, 5) == 8


def test_graded_quality_thresholds() -> None:
    from backend.sim.schedulers import graded_quality

    for r, q in [(0.699, 3), (0.7, 4), (0.899, 4), (0.9, 5), (1, 5)]:
        assert graded_quality(True, r) == q
        assert graded_quality(False, r) == 1


def test_sm2_binary_and_graded_ef() -> None:
    for graded, expected in [(False, 2.5), (True, 2.6)]:
        scheduler = SM2Scheduler(graded=graded)
        item = ItemState(0, 1)
        scheduler.next_due(item, True, 1, 0.95)
        scheduler.next_due(item, False, 2, 0.95)
        assert item.ef == expected
