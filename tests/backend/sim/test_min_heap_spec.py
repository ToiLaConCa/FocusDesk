"""Specification tests for the MinHeap."""

from __future__ import annotations

import random

import pytest

from backend.sim.min_heap import MinHeap


def _assert_min_heap_invariant(heap: MinHeap) -> None:
    arr = heap._a
    for idx in range(1, len(arr)):
        parent = (idx - 1) // 2
        assert arr[parent] <= arr[idx]


class _CountingKey:
    """Comparable key wrapper that counts comparison operations."""

    comparisons = 0

    def __init__(self, value: int) -> None:
        self.value = value

    def __lt__(self, other: _CountingKey) -> bool:
        type(self).comparisons += 1
        return self.value < other.value

    def __le__(self, other: _CountingKey) -> bool:
        type(self).comparisons += 1
        return self.value <= other.value

    def __gt__(self, other: _CountingKey) -> bool:
        type(self).comparisons += 1
        return self.value > other.value

    def __ge__(self, other: _CountingKey) -> bool:
        type(self).comparisons += 1
        return self.value >= other.value

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, _CountingKey):
            return NotImplemented
        type(self).comparisons += 1
        return self.value == other.value


def test_min_heap_push_pop_ascending_and_invariant() -> None:
    heap = MinHeap()
    rng = random.Random(10)
    keys = list(range(1, 65))
    rng.shuffle(keys)

    for key in keys:
        heap.push(key, key)
        _assert_min_heap_invariant(heap)

    assert len(heap) == 64
    popped: list[int] = []
    while len(heap) > 0:
        popped.append(heap.pop())
        _assert_min_heap_invariant(heap)

    assert popped == list(range(1, 65))


def test_min_heap_peek_and_empty_errors() -> None:
    heap = MinHeap()
    with pytest.raises(IndexError):
        heap.pop()
    with pytest.raises(IndexError):
        heap.peek()

    heap.push("later", (5, 1))
    heap.push("sooner", (2, 2))
    assert len(heap) == 2
    assert heap.peek() == "sooner"
    assert len(heap) == 2
    assert heap.pop() == "sooner"
    assert heap.pop() == "later"
    assert len(heap) == 0


def test_min_heap_due_date_id_ordering() -> None:
    heap = MinHeap()
    entries = [(5, 3), (2, 9), (2, 1), (4, 0)]
    for due_day, item_id in entries:
        heap.push((due_day, item_id), (due_day, item_id))

    ordered = [heap.pop() for _ in range(len(entries))]
    assert ordered == [(2, 1), (2, 9), (4, 0), (5, 3)]


def test_min_heap_push_complexity_logarithmic() -> None:
    _CountingKey.comparisons = 0
    n = 1024
    heap = MinHeap()
    rng = random.Random(99)
    values = list(range(n))
    rng.shuffle(values)

    for val in values:
        key = _CountingKey(val)
        heap.push(val, key)

    assert _CountingKey.comparisons <= 12 * n
