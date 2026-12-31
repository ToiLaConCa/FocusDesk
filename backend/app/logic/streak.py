"""Pure streak and 365-day activity summary calculations."""

from collections.abc import Iterable, Mapping
from datetime import date, timedelta
from typing import Any

from .. import clock


def _parse_iso_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def _normalize_counts(activity: Iterable[Any] | Mapping[Any, Any]) -> dict[date, int]:
    counts: dict[date, int] = {}
    if isinstance(activity, Mapping):
        for raw_date, raw_count in activity.items():
            parsed = _parse_iso_date(raw_date)
            if parsed is None:
                continue
            cnt = max(0, int(raw_count or 0))
            if cnt > 0:
                counts[parsed] = counts.get(parsed, 0) + cnt
        return counts

    for raw_date in activity:
        parsed = _parse_iso_date(raw_date)
        if parsed is not None:
            counts[parsed] = counts.get(parsed, 0) + 1
    return counts


def _current_streak_from_dates(active_dates: set[date], ref_today: date) -> tuple[int, bool]:
    if not active_dates:
        return 0, False

    studied_today = ref_today in active_dates
    cursor = ref_today if studied_today else ref_today - timedelta(days=1)
    if cursor not in active_dates:
        return 0, False

    streak = 0
    while cursor in active_dates:
        streak += 1
        cursor -= timedelta(days=1)

    return streak, not studied_today


def _longest_streak_from_dates(active_dates: set[date]) -> int:
    if not active_dates:
        return 0

    best = 0
    run = 0
    prev: date | None = None
    for d in sorted(active_dates):
        if prev is not None and d == prev + timedelta(days=1):
            run += 1
        else:
            run = 1
        best = max(best, run)
        prev = d
    return best


def compute_streak(
    activity: Iterable[Any] | Mapping[Any, Any],
    today: date | None = None,
) -> int:
    """Compute active streak ending today or yesterday."""
    ref_today = today or clock.today()
    counts = _normalize_counts(activity)
    streak, _ = _current_streak_from_dates(set(counts.keys()), ref_today)
    return streak


def summarize_activity(
    activity: Iterable[Any] | Mapping[Any, Any],
    today: date | None = None,
    window_days: int = 365,
) -> dict[str, Any]:
    """Compute streak, longest_streak, at_risk, and 365-day {date, count} series."""
    ref_today = today or clock.today()
    counts = _normalize_counts(activity)
    active_dates = set(counts.keys())

    streak, at_risk = _current_streak_from_dates(active_dates, ref_today)
    longest_streak = _longest_streak_from_dates(active_dates)

    days = []
    for offset in range(window_days - 1, -1, -1):
        d = ref_today - timedelta(days=offset)
        days.append({"date": d.isoformat(), "count": counts.get(d, 0)})

    return {
        "streak": streak,
        "longest_streak": longest_streak,
        "at_risk": at_risk,
        "days": days,
    }
