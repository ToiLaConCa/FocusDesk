"""SM-2 spaced-repetition update stub (student/owner implementation target)."""

from __future__ import annotations


def sm2_update(
    quality: int,
    repetitions: int,
    interval: int,
    ef: float,
) -> tuple[int, int, float]:
    """Compute the next SM-2 scheduling state after a single review.

    Args:
        quality: Recall quality rating in ``0..5`` (``< 3`` counts as failure).
        repetitions: Consecutive successful review count before this review.
        interval: Current scheduled interval in days before this review.
        ef: Current easiness factor (typically starts at ``2.5``, floor ``1.3``).

    Returns:
        Tuple ``(new_repetitions, new_interval, new_ef)`` where:
        - If ``quality < 3`` (lapse / restart):
            ``new_repetitions = 0``, ``new_interval = 1``, ``new_ef = ef``
            (restart keeping the previous easiness factor).
        - If ``quality >= 3`` (success):
            ``new_repetitions = repetitions + 1``.
            Interval uses the ``ef`` value passed in (the previous step's EF,
            before applying this step's EF update), while ``new_ef`` is
            returned alongside:
            - ``I(1) = 1`` when ``new_repetitions == 1``
            - ``I(2) = 6`` when ``new_repetitions == 2``
            - ``I(n) = round(interval * ef)`` when ``new_repetitions > 2``
            Easiness factor update:
              ``ef_prime = ef + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))``
              ``new_ef = max(1.3, ef_prime)`` (floored at ``1.3``).

    Raises:
        ValueError: If ``quality`` is outside ``0..5``.
    """
    if not 0 <= quality <= 5:
        raise ValueError(f"quality must be in 0..5, got {quality}")

    if quality < 3:
        return (0, 1, ef)

    new_repetitions = repetitions + 1

    if new_repetitions == 1:
        new_interval = 1
    elif new_repetitions == 2:
        new_interval = 6
    else:
        new_interval = round(interval * ef)

    diff = 5 - quality
    ef_prime = ef + (0.1 - diff * (0.08 + diff * 0.02))
    new_ef = max(1.3, ef_prime)

    return (new_repetitions, new_interval, new_ef)
