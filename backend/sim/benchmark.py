"""Queue benchmarks A (reschedule), B (continuous inserts), C (pop cost).

Count due-key calls only. Tuple ordering checks __eq__ first, then __lt__
for distinct due values. Equal due values fall through to the integer sequence.
Timings include instrumentation. B and C exclude initial queue construction.
"""

from __future__ import annotations

import argparse
import csv
import heapq
import math
import random
import time
from collections.abc import Sequence
from pathlib import Path

from backend.sim.min_heap import MinHeap

DEFAULT_SIZES = (1_000, 10_000, 100_000)


class CountingKey:
    __slots__ = ("due",)
    calls = 0
    eq_calls = 0

    def __init__(self, due: int) -> None:
        self.due = due

    def __eq__(self, other: object) -> bool:
        CountingKey.calls += 1
        CountingKey.eq_calls += 1
        return isinstance(other, CountingKey) and self.due == other.due

    def __lt__(self, other: CountingKey) -> bool:
        CountingKey.calls += 1
        return self.due < other.due


class HeapQueue:
    def __init__(self) -> None:
        self.entries: list[tuple[CountingKey, int, int]] = []
        self.seq = 0

    def push(self, item: tuple[int, int], key: CountingKey) -> None:
        heapq.heappush(self.entries, (key, self.seq, item[1]))
        self.seq += 1

    def pop(self) -> tuple[int, int]:
        key, _, item_id = heapq.heappop(self.entries)
        return key.due, item_id

    def peek(self) -> tuple[int, int]:
        key, _, item_id = self.entries[0]
        return key.due, item_id

    def __len__(self) -> int:
        return len(self.entries)


def _measure(
    structure: str, scenario: str, n: int, days: int, seed: int
) -> tuple[float, int, int]:
    rng = random.Random(seed)
    initial = [
        rng.randint(1, n if scenario == "C" else max(1, days // 2)) for _ in range(n)
    ]
    rng.seed(seed + 1)
    queue = MinHeap() if structure == "minheap" else HeapQueue()
    entries: list[tuple[CountingKey, int, int]] = []
    seq = 0

    def push(due: int, item_id: int) -> None:
        nonlocal seq
        key = CountingKey(due)
        if structure == "resort":
            entries.append((key, seq, item_id))
            seq += 1
        else:
            queue.push((due, item_id), key)

    CountingKey.calls = CountingKey.eq_calls = 0
    start = time.perf_counter()
    for item_id, due in enumerate(initial):
        push(due, item_id)
    if scenario != "A":
        CountingKey.calls = CountingKey.eq_calls = 0
        start = time.perf_counter()

    if scenario == "C":
        for _ in range(min(1000, n)):
            queue.pop()
    elif scenario == "B":
        batch = n // 50
        for day in range(days):
            for i in range(batch):
                push(rng.randint(day + 1, day + days), n + day * batch + i)
            if structure == "resort":
                entries.sort()
                del entries[:20]
            else:
                for _ in range(min(20, len(queue))):
                    queue.pop()
    else:
        for day in range(1, days + 1):
            pops = 0
            if structure == "resort":
                entries.sort()
                while pops < len(entries) and entries[pops][0].due <= day:
                    push(day + rng.randint(1, 7), entries[pops][2])
                    pops += 1
                del entries[:pops]
            else:
                while queue and queue.peek()[0] <= day:
                    if pops >= 10 * n:
                        raise RuntimeError(
                            f"MinHeap iteration guard triggered on day {day}"
                        )
                    _, item_id = queue.pop()
                    push(day + rng.randint(1, 7), item_id)
                    pops += 1
    return time.perf_counter() - start, CountingKey.calls, CountingKey.eq_calls


def benchmark_heap(n_items: int, days: int = 30, seed: int = 0) -> float:
    return _measure("minheap", "A", n_items, days, seed)[0]


def benchmark_resort(n_items: int, days: int = 30, seed: int = 0) -> float:
    return _measure("resort", "A", n_items, days, seed)[0]


Row = dict[str, str | int | float]


def run_benchmarks(
    sizes: Sequence[int] = DEFAULT_SIZES,
    days: int = 30,
    repeats: int = 3,
    seed: int = 0,
    out_dir: Path | None = None,
) -> tuple[list[Row], list[Row]]:
    rows: list[Row] = []
    pops: list[Row] = []
    for n in sizes:
        for scenario in ("A", "B"):
            row: Row = {
                "scenario": scenario,
                "n_items": n,
                "days": days,
                "inserts_per_day": n // 50 if scenario == "B" else "",
                "pops_per_day": 20 if scenario == "B" else "",
            }
            for name in ("resort", "heapq", "minheap"):
                seconds, calls, _ = min(
                    _measure(name, scenario, n, days, seed) for _ in range(repeats)
                )
                row[name + "_seconds"] = seconds
                row[name + "_comparisons"] = calls
            rows.append(row)
        for name in ("heapq", "MinHeap"):
            seconds, calls, eq = min(
                _measure(name.lower(), "C", n, days, seed) for _ in range(repeats)
            )
            count = min(1000, n)
            cost = calls / count
            pops.append(
                {
                    "n_items": n,
                    "structure": name,
                    "pops": count,
                    "seconds": seconds,
                    "comparisons": calls,
                    "comparisons_per_pop": cost,
                    "eq_per_pop": eq / count,
                    "lt_per_pop": (calls - eq) / count,
                    "log2_n": math.log2(n),
                    "ratio": cost / math.log2(n) if n > 1 else "",
                }
            )

    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        for filename, data in (("benchmark.csv", rows), ("benchmark_pops.csv", pops)):
            with (out_dir / filename).open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(
                    handle, fieldnames=list(data[0]), lineterminator="\n"
                )
                writer.writeheader()
                writer.writerows(data)
    return rows, pops


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", type=int, nargs="+", default=DEFAULT_SIZES)
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--repeats", type=int, default=3, help="Best-of-N repeats.")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    tables = run_benchmarks(args.sizes, args.days, args.repeats, args.seed, args.out)
    for table in tables:
        print("\t".join(table[0]).replace("minheap_seconds", "MinHeap (s)"))
        for row in table:
            print("\t".join(map(str, row.values())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
