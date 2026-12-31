"""Retention before and after the reviews of a day, for the three first learners and the two added later."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path
from statistics import mean, stdev

from backend.sim.run import DEFAULT_CASES, EXTRA_CASES
from backend.sim.runner import simulate
from backend.sim.schedulers import (
    ExpandingFixedScheduler,
    LeitnerScheduler,
    SM2Scheduler,
)
from backend.sim.sensitivity import write_csv

SCHEDULERS = (SM2Scheduler, LeitnerScheduler, ExpandingFixedScheduler)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seeds", type=int, default=10)
    args = parser.parse_args(argv)
    if args.seeds < 2:
        parser.error("seeds must be at least 2")

    rows = []
    for case in (*DEFAULT_CASES, *EXTRA_CASES):
        for scheduler in SCHEDULERS:
            runs = [
                simulate(scheduler(), case.params, 100, 60, seed)
                for seed in range(1, args.seeds + 1)
            ]
            row = {
                "param_set": case.label,
                "added_later": int(case in EXTRA_CASES),
                "s0": case.params.s0,
                "growth": case.params.growth,
                "s_reset": case.params.s_reset,
                "scheduler": runs[0].scheduler_name,
            }
            for name, values in (
                ("before", [r.mean_before for r in runs]),
                ("after", [r.mean_retention for r in runs]),
                ("reviews", [r.total_reviews for r in runs]),
            ):
                row[name + "_mean"] = mean(values)
                row[name + "_std"] = stdev(values)
            rows.append(row)
    args.out.mkdir(parents=True, exist_ok=True)
    write_csv(args.out / f"seeds{args.seeds}_before_after.csv", rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
