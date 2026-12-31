"""Compare lapse rules over paired seeds for each regime and scheduler."""

import argparse
import csv
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from statistics import mean, stdev
from typing import Literal

from backend.sim.metrics import RunResult
from backend.sim.run import DEFAULT_CASES, default_schedulers
from backend.sim.runner import simulate

MODELS: tuple[Literal["reset", "halve"], ...] = ("reset", "halve")
Row = dict[str, str | float | None]


def summarize(results: Sequence[RunResult]) -> Row:
    """Summarize one group, leaving undefined estimates blank in the CSV."""
    reached = [
        r.reviews_to_hold_0_9 for r in results if r.reviews_to_hold_0_9 is not None
    ]
    stats: Row = {"reached_n": len(reached)}
    metrics: dict[str, Sequence[float]] = {
        "mean_retention": [r.mean_retention for r in results],
        "total_reviews": [r.total_reviews for r in results],
        "days_above_0.9": [r.days_above_0_9 for r in results],
        "reviews_to_hold_0.9": reached,
    }
    for name, values in metrics.items():
        stats[name + "_mean"] = mean(values) if values else None
        stats[name + "_std"] = stdev(values) if len(values) > 1 else None
    return stats


def write_csv(path: Path, rows: list[Row]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def chart(path: Path, rows: list[Row], seeds: int) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(2, 3, figsize=(13, 6), sharey=True, layout="constrained")
    for axis_row, model in zip(axes, MODELS):
        for ax, case in zip(axis_row, DEFAULT_CASES):
            group = [
                r
                for r in rows
                if r["param_set"] == case.label and r["lapse_model"] == model
            ]
            ax.bar(
                [r["scheduler"] for r in group],
                [r["mean_retention_mean"] for r in group],
                yerr=[r["mean_retention_std"] for r in group] if seeds > 1 else None,
                capsize=4,
                color=["#3376a8", "#e69f00", "#299578", "#999999"],
            )
            ax.set_title(f"{case.label} / {model}")
            ax.set_ylim(0, 1.05)
            ax.tick_params(axis="x", labelsize=9)
            ax.set_axisbelow(True)
            ax.grid(axis="y", alpha=0.25)
    fig.supylabel("Mean retention")
    fig.suptitle(
        f"Seeds 1–{seeds} · error bars show ±1 sample SD" if seeds > 1 else "Seed 1"
    )
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seeds", type=int, default=10)
    parser.add_argument("--items", type=int, default=100)
    parser.add_argument("--days", type=int, default=60)
    args = parser.parse_args(argv)
    if min(args.seeds, args.items, args.days) < 1:
        parser.error("seeds, items and days must be positive")

    runs: list[Row] = []
    summaries: list[Row] = []
    for case in DEFAULT_CASES:
        for model in MODELS:
            params = replace(case.params, lapse_model=model)
            for scheduler in default_schedulers():
                group: Row = {
                    "param_set": case.label,
                    "lapse_model": model,
                    "scheduler": scheduler.name,
                    "n_items": args.items,
                    "days": args.days,
                }
                results = [
                    simulate(scheduler, params, args.items, args.days, seed)
                    for seed in range(1, args.seeds + 1)
                ]
                for result in results:
                    runs.append(
                        {
                            **group,
                            "seed": result.seed,
                            "mean_retention": result.mean_retention,
                            "total_reviews": result.total_reviews,
                            "days_above_0.9": result.days_above_0_9,
                            "reviews_to_hold_0.9": result.reviews_to_hold_0_9,
                        }
                    )
                summaries.append({**group, **summarize(results)})

    args.out.mkdir(parents=True, exist_ok=True)
    write_csv(args.out / f"seeds{args.seeds}_runs.csv", runs)
    write_csv(args.out / f"seeds{args.seeds}_summary.csv", summaries)
    chart(args.out / "sensitivity_mean_retention.png", summaries, args.seeds)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
