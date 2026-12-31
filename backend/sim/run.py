"""CLI and sensitivity experiment runner for retention simulation."""

from __future__ import annotations

import argparse
import csv
import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from itertools import accumulate
from pathlib import Path

from backend.sim.learner import LearnerParams
from backend.sim.metrics import RunResult, format_summary_table
from backend.sim.runner import run_schedulers
from backend.sim.schedulers import (
    ExpandingFixedScheduler,
    FixedScheduler,
    LeitnerScheduler,
    Scheduler,
    SM2Scheduler,
)


@dataclass(frozen=True)
class SensitivityCase:
    """Named parameter configuration for sensitivity analysis."""

    label: str
    params: LearnerParams


DEFAULT_CASES: tuple[SensitivityCase, ...] = (
    SensitivityCase("fast-forget", LearnerParams(s0=0.5, growth=1.5)),
    SensitivityCase("medium", LearnerParams(s0=1.0, growth=2.0)),
    SensitivityCase("slow-forget", LearnerParams(s0=2.0, growth=2.5)),
)

# Added on 2026-12-26, after the results of the three cases above were known (docs/sim.md).
EXTRA_CASES: tuple[SensitivityCase, ...] = (
    SensitivityCase("slower-forget", LearnerParams(s0=4.0, growth=2.5)),
    SensitivityCase("slowest-forget", LearnerParams(s0=8.0, growth=2.5)),
)


def default_schedulers() -> list[Scheduler]:
    extra = FixedScheduler(3)
    extra.name += " (extra)"
    return [LeitnerScheduler(), ExpandingFixedScheduler(), SM2Scheduler(), extra]


def _write_summary_csv(
    path: Path,
    rows: Sequence[tuple[str, RunResult]],
) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(
            [
                "param_set",
                "s0",
                "growth",
                "s_reset",
                "lapse_model",
                "scheduler",
                "n_items",
                "days",
                "seed",
                "mean_retention",
                "total_reviews",
                "retention_per_review",
                "reviews_to_hold_0.9",
                "days_above_0.9",
            ]
        )
        for label, res in rows:
            writer.writerow(
                [
                    label,
                    f"{res.params.s0:.4f}",
                    f"{res.params.growth:.4f}",
                    f"{res.params.s_reset:.4f}",
                    res.params.lapse_model,
                    res.scheduler_name,
                    res.n_items,
                    res.days,
                    res.seed,
                    f"{res.mean_retention:.6f}",
                    res.total_reviews,
                    f"{res.retention_per_review:.6f}",
                    res.reviews_to_hold_0_9,
                    f"{res.days_above_0_9:.6f}",
                ]
            )


def _write_daily_csv(
    path: Path,
    rows: Sequence[tuple[str, RunResult]],
) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(
            [
                "param_set",
                "lapse_model",
                "scheduler",
                "day",
                "mean_retention",
                "reviews",
            ]
        )
        for label, res in rows:
            for day_idx, (ret, revs) in enumerate(
                zip(res.daily_retention, res.daily_reviews),
                start=1,
            ):
                writer.writerow(
                    [
                        label,
                        res.params.lapse_model,
                        res.scheduler_name,
                        day_idx,
                        f"{ret:.6f}",
                        revs,
                    ]
                )


def _write_charts(
    out_dir: Path,
    rows: Sequence[tuple[str, RunResult]],
    cases: Sequence[SensitivityCase],
) -> tuple[Path, Path]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    paths = out_dir / "retention_over_days.png", out_dir / "retention_vs_reviews.png"
    for path, xlabel in zip(paths, ("Day", "Cumulative reviews")):
        fig, axes = plt.subplots(
            1, len(cases), figsize=(5 * len(cases), 4.4), sharey=True, squeeze=False
        )
        for ax, case in zip(axes[0], cases):
            for label, res in rows:
                if label != case.label:
                    continue
                x = (
                    range(1, res.days + 1)
                    if path == paths[0]
                    else list(accumulate(res.daily_reviews))
                )
                extra = res.scheduler_name == "fixed-3 (extra)"
                ax.plot(
                    x,
                    res.daily_retention,
                    label=res.scheduler_name,
                    color="0.60" if extra else None,
                    linewidth=1 if extra else 1.5,
                    zorder=1 if extra else 2,
                )
            ax.set_title(f"{case.label} (s0={case.params.s0}, g={case.params.growth})")
            ax.set_xlabel(xlabel)
            ax.set_ylim(0.0, 1.05)
            ax.grid(alpha=0.3)
        axes[0, 0].set_ylabel("Mean retention")
        fig.legend(*axes[0, 0].get_legend_handles_labels(), loc="lower center", ncol=4)
        fig.tight_layout(rect=(0, 0.09, 1, 1))
        fig.savefig(path, dpi=150)
        plt.close(fig)
    return paths


def run_experiment(
    out_dir: Path,
    seed: int = 0,
    n_items: int = 100,
    days: int = 60,
    cases: Sequence[SensitivityCase] = DEFAULT_CASES,
    schedulers: Sequence[Scheduler] | None = None,
) -> tuple[list[tuple[str, RunResult]], list[str]]:
    """Run sensitivity suite and write CSV summaries and PNG charts to ``out_dir``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    sched_list = default_schedulers() if schedulers is None else list(schedulers)

    all_rows: list[tuple[str, RunResult]] = []
    seen_messages: list[str] = []

    for case in cases:
        results, messages = run_schedulers(
            schedulers=sched_list,
            params=case.params,
            n_items=n_items,
            days=days,
            seed=seed,
        )
        for res in results:
            all_rows.append((case.label, res))
        for msg in messages:
            if msg not in seen_messages:
                seen_messages.append(msg)

    params = {
        "seed": seed,
        "items": n_items,
        "days": days,
        "cases": [asdict(case) for case in cases],
        "schedulers": [scheduler.name for scheduler in sched_list],
        "graded": next(
            (s.graded for s in sched_list if isinstance(s, SM2Scheduler)), None
        ),
    }
    (out_dir / "params.json").write_text(
        json.dumps(params, indent=2) + "\n", encoding="utf-8"
    )
    _write_summary_csv(out_dir / "summary.csv", all_rows)
    _write_daily_csv(out_dir / "daily_retention.csv", all_rows)
    if all_rows:
        _write_charts(out_dir, all_rows, cases)
    return all_rows, seen_messages


def build_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser for ``backend.sim.run``."""
    parser = argparse.ArgumentParser(
        description="Run spaced-repetition retention simulation."
    )
    parser.add_argument(
        "--out", type=Path, required=True, help="Output directory for CSV/PNG."
    )
    parser.add_argument("--seed", type=int, default=0, help="PRNG seed.")
    parser.add_argument(
        "--items", type=int, default=100, help="Number of simulated items."
    )
    parser.add_argument(
        "--days", type=int, default=60, help="Simulation horizon in days."
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint."""
    args = build_parser().parse_args(argv)
    rows, messages = run_experiment(
        out_dir=args.out,
        seed=args.seed,
        n_items=args.items,
        days=args.days,
    )
    for msg in messages:
        print(msg)
    if rows:
        print(format_summary_table([res for _, res in rows]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
