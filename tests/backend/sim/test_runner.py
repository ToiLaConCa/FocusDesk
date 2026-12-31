"""Harness tests for simulation runner, CLI outputs, and benchmark baseline."""

from __future__ import annotations

import csv
import heapq
import json
from pathlib import Path
from typing import Any

import pytest

from backend.sim import benchmark, run
from backend.sim.learner import LearnerParams
from backend.sim.runner import run_schedulers, simulate
from backend.sim.schedulers import FixedScheduler, LeitnerScheduler, SM2Scheduler


def test_simulate_is_deterministic_by_seed() -> None:
    params = LearnerParams(s0=1.0, growth=2.0)
    res_a = simulate(LeitnerScheduler(), params, n_items=40, days=30, seed=42)
    res_b = simulate(LeitnerScheduler(), params, n_items=40, days=30, seed=42)
    res_diff = simulate(LeitnerScheduler(), params, n_items=40, days=30, seed=99)

    assert res_a.daily_retention == res_b.daily_retention
    assert res_a.daily_reviews == res_b.daily_reviews
    assert res_a.mean_retention == res_b.mean_retention
    assert res_a.total_reviews == res_b.total_reviews
    assert len(res_a.daily_retention) == 30
    assert res_a.daily_retention != res_diff.daily_retention


def test_simulate_respects_daily_review_cap() -> None:
    params = LearnerParams(s0=1.0, growth=2.0)
    res = simulate(
        LeitnerScheduler(),
        params,
        n_items=50,
        days=15,
        seed=0,
        reviews_per_day_cap=10,
    )
    assert all(count <= 10 for count in res.daily_reviews)
    assert sum(res.daily_reviews) > 0


def test_run_schedulers_runs_all_three_schedulers() -> None:
    params = LearnerParams(s0=1.0, growth=2.0)
    results, messages = run_schedulers(
        [LeitnerScheduler(), FixedScheduler(interval=3), SM2Scheduler()],
        params,
        n_items=20,
        days=20,
        seed=0,
    )
    assert [r.scheduler_name for r in results] == ["leitner", "fixed-3", "sm2"]
    assert not any("SM-2 skipped" in msg for msg in messages)


def test_cli_run_creates_csv_and_png_with_sm2(
    tmp_path: Path,
    capsys,
) -> None:
    exit_code = run.main(
        ["--out", str(tmp_path), "--seed", "7", "--items", "25", "--days", "15"]
    )
    assert exit_code == 0

    stdout = capsys.readouterr().out
    assert "SM-2 skipped" not in stdout
    assert "leitner" in stdout
    assert "fixed-3" in stdout
    assert "sm2" in stdout

    summary_csv = tmp_path / "summary.csv"
    daily_csv = tmp_path / "daily_retention.csv"
    ret_png = tmp_path / "retention_over_days.png"
    reviews_png = tmp_path / "retention_vs_reviews.png"

    for artifact in (summary_csv, daily_csv, ret_png, reviews_png):
        assert artifact.exists()
        assert artifact.stat().st_size > 0

    assert ret_png.read_bytes()[:4] == b"\x89PNG"
    assert reviews_png.read_bytes()[:4] == b"\x89PNG"
    assert not (tmp_path / "retention_per_review.png").exists()
    params = json.loads((tmp_path / "params.json").read_text())
    assert (params["items"], params["days"], params["seed"]) == (25, 15, 7)
    assert len(params["cases"]) == 3 and params["graded"] is True
    assert params["schedulers"] == [
        "leitner",
        "fixed-expanding",
        "sm2",
        "fixed-3 (extra)",
    ]
    assert all(label in stdout for label in params["schedulers"])
    rows = list(csv.DictReader(summary_csv.read_text().splitlines()))
    assert len(rows) == 12
    for metric in ("reviews_to_hold_0.9", "days_above_0.9"):
        assert metric in stdout and metric in rows[0]


def test_benchmark_runs_resort_and_min_heap(
    tmp_path: Path,
    capsys,
) -> None:
    exit_code = benchmark.main(
        [
            "--sizes",
            "100",
            "300",
            "--days",
            "5",
            "--repeats",
            "2",
            "--out",
            str(tmp_path),
        ]
    )
    assert exit_code == 0

    stdout = capsys.readouterr().out
    assert "heap skipped: stub" not in stdout
    assert "MinHeap (s)" in stdout

    bench_csv = tmp_path / "benchmark.csv"
    assert bench_csv.exists()
    content = bench_csv.read_text(encoding="utf-8")
    assert "100" in content
    assert "300" in content
    assert "skipped" not in content


def test_benchmark_heap_accepts_conforming_min_heap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _ConformingHeap:
        def __init__(self) -> None:
            self._q: list[tuple[Any, int, Any]] = []
            self._seq = 0

        def push(self, item: Any, key: Any | None = None) -> None:
            heapq.heappush(self._q, (key, self._seq, item))
            self._seq += 1

        def pop(self) -> Any:
            return heapq.heappop(self._q)[2]

        def peek(self) -> Any:
            return self._q[0][2]

        def __len__(self) -> int:
            return len(self._q)

    monkeypatch.setattr(benchmark, "MinHeap", _ConformingHeap)
    elapsed = benchmark.benchmark_heap(n_items=25, days=15, seed=0)
    assert isinstance(elapsed, float)
    assert elapsed >= 0.0


def test_benchmark_heap_iteration_guard_raises_runtime_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _StuckHeap:
        def __init__(self) -> None:
            self.pops = 0

        def push(self, item: Any, key: Any | None = None) -> None:
            return None

        def pop(self) -> Any:
            self.pops += 1
            return (1, 0)

        def peek(self) -> Any:
            return (1, 0)

        def __len__(self) -> int:
            return 1

    holder: list[_StuckHeap] = []

    def _make_stuck() -> _StuckHeap:
        inst = _StuckHeap()
        holder.append(inst)
        return inst

    monkeypatch.setattr(benchmark, "MinHeap", _make_stuck)
    with pytest.raises(RuntimeError, match="iteration guard"):
        benchmark.benchmark_heap(n_items=3, days=5, seed=0)
    assert holder[0].pops == 30


def test_runner_passes_pre_review_recall(monkeypatch: pytest.MonkeyPatch) -> None:
    import math

    seen = []

    def record(item, success, day, recall=None):
        seen.append(recall)
        return day + 1

    scheduler = SM2Scheduler()
    monkeypatch.setattr(scheduler, "next_due", record)
    simulate(scheduler, LearnerParams(), n_items=1, days=1)
    assert seen == [math.exp(-1)]


def test_chart_plots_daily_retention_against_cumulative_reviews(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from itertools import accumulate

    from matplotlib.figure import Figure

    figures = []

    def capture(fig: Figure, *args: Any, **kwargs: Any) -> None:
        figures.append(fig)

    monkeypatch.setattr(Figure, "savefig", capture)
    rows, _ = run.run_experiment(tmp_path, n_items=5, days=8)
    assert len(figures[1].axes) == 3
    for axis, case in zip(figures[1].axes, run.DEFAULT_CASES):
        assert len(axis.lines) == 4
        for line, result in zip(
            axis.lines, [r for name, r in rows if name == case.label]
        ):
            assert line.get_label() == result.scheduler_name
            assert line.get_xdata() == pytest.approx(
                list(accumulate(result.daily_reviews))
            )
            assert line.get_ydata() == pytest.approx(result.daily_retention)
        assert axis.lines[-1].get_zorder() < axis.lines[1].get_zorder()


def test_result_csvs_record_each_lapse_model(tmp_path: Path) -> None:
    cases = [
        run.SensitivityCase("first", LearnerParams(lapse_model="halve")),
        run.SensitivityCase("second", LearnerParams(lapse_model="reset")),
    ]
    run.run_experiment(tmp_path, n_items=5, days=3, cases=cases)
    expected = {case.label: case.params.lapse_model for case in cases}
    for filename in ("summary.csv", "daily_retention.csv"):
        rows = list(csv.DictReader((tmp_path / filename).read_text().splitlines()))
        assert {row["param_set"] for row in rows} == set(expected)
        for row in rows:
            assert row["lapse_model"] == expected[row["param_set"]]
