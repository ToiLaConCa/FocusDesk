"""Simulation metrics and summary formatting."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from backend.sim.learner import LearnerParams


@dataclass(frozen=True)
class RunResult:
    """Aggregated outcome metrics for a single simulation run."""

    scheduler_name: str
    params: LearnerParams
    n_items: int
    days: int
    seed: int
    daily_retention: list[float]
    daily_reviews: list[int]
    mean_retention: float
    total_reviews: int
    retention_per_review: float
    reviews_to_hold_0_9: int | None
    days_above_0_9: float
    # The same mean over all items, taken each day before its reviews.
    daily_before: list[float] = field(default_factory=list)
    mean_before: float = 0.0


def compute_retention_per_review(mean_retention: float, total_reviews: int) -> float:
    """Compute efficiency metric ``mean_retention / total_reviews * 100``."""
    if total_reviews <= 0:
        return 0.0
    return (mean_retention / total_reviews) * 100.0


def summarize_run(
    scheduler_name: str,
    params: LearnerParams,
    n_items: int,
    days: int,
    seed: int,
    daily_retention: list[float],
    daily_reviews: list[int],
    daily_before: Sequence[float] = (),
) -> RunResult:
    """Build a ``RunResult`` from per-day retention and review traces."""
    mean_retention = (
        sum(daily_retention) / len(daily_retention) if daily_retention else 0.0
    )
    total_reviews = sum(daily_reviews)
    retention_per_review = compute_retention_per_review(mean_retention, total_reviews)
    # The qualifying suffix begins immediately after the last dip.
    start = 0
    above = 0
    for index, retention in enumerate(daily_retention):
        if retention >= 0.9:
            above += 1
        else:
            start = index + 1
    hold = sum(daily_reviews[: start + 1]) if start < len(daily_retention) else None
    return RunResult(
        scheduler_name=scheduler_name,
        params=params,
        n_items=n_items,
        days=days,
        seed=seed,
        daily_retention=daily_retention,
        daily_reviews=daily_reviews,
        mean_retention=mean_retention,
        total_reviews=total_reviews,
        retention_per_review=retention_per_review,
        reviews_to_hold_0_9=hold,
        days_above_0_9=above / len(daily_retention) if daily_retention else 0.0,
        daily_before=list(daily_before),
        mean_before=sum(daily_before) / len(daily_before) if daily_before else 0.0,
    )


def format_summary_table(results: Sequence[RunResult]) -> str:
    """Format simulation results as a fixed-width text table."""
    header = (
        f"{'Scheduler':<16} {'s0':>5} {'growth':>6} {'MeanR':>8} "
        f"{'Reviews':>8} reviews_to_hold_0.9 days_above_0.9"
    )
    lines = [header, "-" * len(header)]
    for res in results:
        hold = res.reviews_to_hold_0_9
        display = "not reached" if hold is None else str(hold)
        lines.append(
            f"{res.scheduler_name:<16} {res.params.s0:>5.2f} "
            f"{res.params.growth:>6.2f} {res.mean_retention:>8.4f} "
            f"{res.total_reviews:>8d} {display:>19} {res.days_above_0_9:>14.4f}"
        )
    return "\n".join(lines)
