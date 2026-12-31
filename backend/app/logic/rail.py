"""Pure rule of the practice rail (docs/CONTRACT.md C23)."""

from collections.abc import Iterable


def day_stars(star_percents: Iterable[int], correct: int, answers: int) -> int:
    """One star for a finished day, one more for each of these shares of right answers that was reached."""
    return 1 + sum(100 * correct >= percent * answers for percent in star_percents)
