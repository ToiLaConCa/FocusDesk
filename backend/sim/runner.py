"""Core simulation runner for comparing spaced-repetition schedulers."""

from __future__ import annotations

import logging
import random
from collections.abc import Sequence

from backend.sim.learner import (
    ItemState,
    LearnerParams,
    recall_probability,
    review_item,
)
from backend.sim.metrics import RunResult, summarize_run
from backend.sim.schedulers import Scheduler

logger = logging.getLogger(__name__)


def simulate(
    scheduler: Scheduler,
    params: LearnerParams,
    n_items: int = 100,
    days: int = 60,
    seed: int = 0,
    reviews_per_day_cap: int | None = None,
) -> RunResult:
    """Simulate ``n_items`` over ``days`` days using ``scheduler`` and ``params``."""
    if n_items < 1:
        raise ValueError("n_items must be at least 1")
    if days < 1:
        raise ValueError("days must be at least 1")
    if reviews_per_day_cap is not None and reviews_per_day_cap < 0:
        raise ValueError("reviews_per_day_cap must be non-negative")

    rng = random.Random(seed)
    initial_due = scheduler.initial_due(0)
    items = [
        ItemState(
            item_id=idx, stability=params.s0, last_review_day=0, due_day=initial_due
        )
        for idx in range(n_items)
    ]

    def mean_recall(day: int) -> float:
        return (
            sum(
                recall_probability(item.stability, day - item.last_review_day)
                for item in items
            )
            / n_items
        )

    daily_before: list[float] = []
    daily_retention: list[float] = []
    daily_reviews: list[int] = []

    for day in range(1, days + 1):
        daily_before.append(mean_recall(day))
        due_items = [item for item in items if item.due_day <= day]
        due_items.sort(key=lambda item: (item.due_day, item.item_id))
        if reviews_per_day_cap is not None:
            due_items = due_items[:reviews_per_day_cap]

        for item in due_items:
            result = review_item(item, day, params, rng)
            item.due_day = scheduler.next_due(
                item, result.success, day, recall=result.recall
            )

        daily_retention.append(mean_recall(day))
        daily_reviews.append(len(due_items))

    return summarize_run(
        scheduler_name=scheduler.name,
        params=params,
        n_items=n_items,
        days=days,
        seed=seed,
        daily_retention=daily_retention,
        daily_reviews=daily_reviews,
        daily_before=daily_before,
    )


def run_schedulers(
    schedulers: Sequence[Scheduler],
    params: LearnerParams,
    n_items: int = 100,
    days: int = 60,
    seed: int = 0,
    reviews_per_day_cap: int | None = None,
) -> tuple[list[RunResult], list[str]]:
    """Run all ``schedulers``, gracefully skipping unimplemented stubs."""
    results: list[RunResult] = []
    messages: list[str] = []
    for scheduler in schedulers:
        try:
            results.append(
                simulate(
                    scheduler=scheduler,
                    params=params,
                    n_items=n_items,
                    days=days,
                    seed=seed,
                    reviews_per_day_cap=reviews_per_day_cap,
                )
            )
        except NotImplementedError:
            label = "SM-2" if scheduler.name == "sm2" else scheduler.name
            msg = f"{label} skipped: stub not implemented"
            logger.info(msg)
            messages.append(msg)
    return results, messages
