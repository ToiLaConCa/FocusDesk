import csv
import math
from pathlib import Path

import pytest

from backend.sim import benchmark


def test_counting_key_counts_tuple_equality_and_order() -> None:
    key = benchmark.CountingKey
    key.calls = 0
    assert (key(1), 1) < (key(2), 0)
    assert key.calls == 2
    assert (key(1), 1) < (key(1), 2)
    assert key.calls == 3


def test_scenarios(tmp_path: Path, capsys) -> None:
    benchmark.main(
        [
            "--sizes",
            "1000",
            "2000",
            "--days",
            "2",
            "--repeats",
            "1",
            "--out",
            str(tmp_path),
        ]
    )
    rows = list(csv.DictReader((tmp_path / "benchmark.csv").read_text().splitlines()))
    assert len(rows) == 4
    assert {row["scenario"] for row in rows} == {"A", "B"}
    for row in rows:
        for name in ("resort", "minheap", "heapq"):
            assert float(row[name + "_seconds"]) >= 0
            assert int(row[name + "_comparisons"]) > 0
        if row["scenario"] == "B":
            assert int(row["inserts_per_day"]) == int(row["n_items"]) // 50
            assert int(row["pops_per_day"]) == 20
    pops = list(
        csv.DictReader((tmp_path / "benchmark_pops.csv").read_text().splitlines())
    )
    assert len(pops) == 4
    assert {row["structure"] for row in pops} == {"MinHeap", "heapq"}
    assert "ratio" in capsys.readouterr().out
    for row in pops:
        assert int(row["pops"]) == 1000
        cost = int(row["comparisons"]) / 1000
        assert cost > 0
        eq = float(row["eq_per_pop"])
        lt = float(row["lt_per_pop"])
        assert eq > lt > 0
        assert eq + lt == pytest.approx(cost)
        assert float(row["comparisons_per_pop"]) == pytest.approx(cost)
        assert float(row["ratio"]) == pytest.approx(
            cost / math.log2(int(row["n_items"]))
        )


def test_continuous_inserts_and_prefilled_pop_cost(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    counts = [0, 0]

    class ObservedQueue(benchmark.HeapQueue):
        def push(self, item: tuple[int, int], key: benchmark.CountingKey) -> None:
            counts[0] += 1
            super().push(item, key)

        def pop(self) -> tuple[int, int]:
            counts[1] += 1
            return super().pop()

    monkeypatch.setattr(benchmark, "HeapQueue", ObservedQueue)
    benchmark._measure("heapq", "B", 2000, 3, 1)
    assert counts == [2120, 60]
    counts[:] = [0, 0]
    benchmark._measure("heapq", "C", 2000, 3, 1)
    assert counts == [2000, 1000]
