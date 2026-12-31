import csv
import json
from dataclasses import replace
from pathlib import Path

import pytest

from backend.sim import run, sensitivity
from backend.sim.learner import LearnerParams
from backend.sim.metrics import RunResult, summarize_run
from backend.sim.runner import simulate


def test_seed_one_matches_daily_csv(tmp_path: Path) -> None:
    run.run_experiment(tmp_path, seed=1)
    reference = Path("docs/results/sim-v2/daily_retention.csv")
    assert (tmp_path / reference.name).read_bytes() == reference.read_bytes()
    params = json.loads((tmp_path / "params.json").read_text())
    assert all(case["params"]["lapse_model"] == "reset" for case in params["cases"])


def sample(seed: int, retention: float, reviews: int) -> RunResult:
    return summarize_run(
        "leitner", LearnerParams(), 10, 1, seed, [retention], [reviews]
    )


def test_sample_std_and_conditional_hold() -> None:
    stats = sensitivity.summarize(
        [sample(1, 0.8, 2), sample(2, 0.9, 4), sample(3, 1, 6)]
    )
    assert stats["mean_retention_mean"] == pytest.approx(0.9)
    assert stats["mean_retention_std"] == pytest.approx(0.1)
    assert stats["total_reviews_mean"] == 4
    assert stats["total_reviews_std"] == 2
    assert stats["days_above_0.9_mean"] == pytest.approx(2 / 3)
    assert stats["days_above_0.9_std"] == pytest.approx((1 / 3) ** 0.5)
    assert stats["reached_n"] == 2
    assert stats["reviews_to_hold_0.9_mean"] == 5
    assert stats["reviews_to_hold_0.9_std"] == pytest.approx(2**0.5)


def test_never_reached() -> None:
    stats = sensitivity.summarize([sample(1, 0.8, 2), sample(2, 0.7, 4)])
    assert stats["reached_n"] == 0
    assert stats["reviews_to_hold_0.9_mean"] is None
    assert stats["reviews_to_hold_0.9_std"] is None


def test_cli_matrix(tmp_path: Path) -> None:
    sensitivity.main(
        ["--out", str(tmp_path), "--seeds", "10", "--items", "5", "--days", "8"]
    )
    runs = list(
        csv.DictReader((tmp_path / "seeds10_runs.csv").read_text().splitlines())
    )
    rows = list(
        csv.DictReader((tmp_path / "seeds10_summary.csv").read_text().splitlines())
    )
    assert len(runs) == 240 and len(rows) == 24
    assert {
        (r["param_set"], r["lapse_model"], r["scheduler"], int(r["seed"])) for r in runs
    } == {
        (case.label, model, scheduler.name, seed)
        for case in run.DEFAULT_CASES
        for model in ("reset", "halve")
        for scheduler in run.default_schedulers()
        for seed in range(1, 11)
    }
    assert (
        (tmp_path / "sensitivity_mean_retention.png")
        .read_bytes()
        .startswith(b"\x89PNG")
    )
    for row in rows:
        group = [
            float(r["mean_retention"])
            for r in runs
            if all(r[k] == row[k] for k in ("param_set", "lapse_model", "scheduler"))
        ]
        assert len(group) == 10
        assert float(row["mean_retention_mean"]) == pytest.approx(sum(group) / 10)


def test_stored_seed_one_matches_each_lapse_model() -> None:
    path = Path("docs/results/sim-v2/seeds10_runs.csv")
    stored = [
        r for r in csv.DictReader(path.read_text().splitlines()) if r["seed"] == "1"
    ]
    expected = []
    for case in run.DEFAULT_CASES:
        for model in sensitivity.MODELS:
            params = replace(case.params, lapse_model=model)
            for scheduler in run.default_schedulers():
                result = simulate(scheduler, params, n_items=100, days=60, seed=1)
                hold = result.reviews_to_hold_0_9
                expected.append(
                    {
                        "param_set": case.label,
                        "lapse_model": params.lapse_model,
                        "scheduler": scheduler.name,
                        "n_items": "100",
                        "days": "60",
                        "seed": "1",
                        "mean_retention": str(result.mean_retention),
                        "total_reviews": str(result.total_reviews),
                        "days_above_0.9": str(result.days_above_0_9),
                        "reviews_to_hold_0.9": "" if hold is None else str(hold),
                    }
                )
    assert stored == expected
    reset = [r["mean_retention"] for r in stored if r["lapse_model"] == "reset"]
    halve = [r["mean_retention"] for r in stored if r["lapse_model"] == "halve"]
    assert reset and halve and reset != halve
