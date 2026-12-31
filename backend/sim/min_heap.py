"""Min-heap priority queue stub (student/owner implementation target)."""

from __future__ import annotations

from typing import Any


class MinHeap:
    """Binary min-heap priority queue keyed for due-date scheduling.

    Attributes:
        _a: Backing list storing heap entries so tests can verify the heap
            invariant ``parent <= children`` (for every index ``i > 0``,
            ``_a[(i - 1) // 2] <= _a[i]``). Fish's ``__init__`` must create
            ``self._a: list``. Entries are ordered by key, e.g.
            ``(key, item)`` or ``((due_day, item_id), item)``.

    Complexity targets:
        - ``push(item, key)``: ``O(log n)`` time via sift-up.
        - ``pop()``: ``O(log n)`` time via sift-down; raises ``IndexError``
          when empty.
        - ``peek()``: ``O(1)`` time returning the minimum item without
          removing it; raises ``IndexError`` when empty.
        - ``__len__()``: ``O(1)`` time returning current item count.
        - Space: ``O(n)``.
    """

    def __init__(self) -> None:
        self._a: list[tuple[Any, int, Any]] = []
        self._seq: int = 0

    def push(self, item: Any, key: Any | None = None) -> None:
        """Insert ``item`` ordered by ``key`` while maintaining min-heap invariant."""
        sort_key = item if key is None else key
        self._a.append((sort_key, self._seq, item))
        self._seq += 1
        self._sift_up(len(self._a) - 1)

    def pop(self) -> Any:
        """Remove and return the item with the smallest key, or raise IndexError."""
        if not self._a:
            raise IndexError("pop from empty MinHeap")
        top_item = self._a[0][2]
        last = self._a.pop()
        if self._a:
            self._a[0] = last
            self._sift_down(0)
        return top_item

    def peek(self) -> Any:
        """Return the item with the smallest key without removing it, or raise IndexError."""
        if not self._a:
            raise IndexError("peek from empty MinHeap")
        return self._a[0][2]

    def __len__(self) -> int:
        """Return the number of items currently stored in the heap."""
        return len(self._a)

    def _sift_up(self, idx: int) -> None:
        a = self._a
        while idx > 0:
            parent = (idx - 1) // 2
            if a[idx] < a[parent]:
                a[idx], a[parent] = a[parent], a[idx]
                idx = parent
            else:
                break

    def _sift_down(self, idx: int) -> None:
        a = self._a
        n = len(a)
        while True:
            left = 2 * idx + 1
            right = 2 * idx + 2
            smallest = idx

            if left < n and a[left] < a[smallest]:
                smallest = left
            if right < n and a[right] < a[smallest]:
                smallest = right

            if smallest == idx:
                break

            a[idx], a[smallest] = a[smallest], a[idx]
            idx = smallest
