from datetime import date, datetime, timedelta
from typing import Tuple

from backend.sim import sm2 as _core

from . import clock

MAX_INTERVAL_DAYS = 36500


def _resolve_base_date(today: date | str | None) -> date:
    if today is None:
        return clock.today()
    if isinstance(today, str):
        return date.fromisoformat(today)
    if isinstance(today, datetime):
        return today.date()
    if isinstance(today, date):
        return today
    raise TypeError(f"Unsupported today value: {today!r}")


def sm2_update(
    quality: int,
    repetitions: int,
    interval_days: int,
    ease_factor: float,
    today: date | str | None = None,
) -> Tuple[int, int, float, str]:
    new_reps, new_interval, ef = _core.sm2_update(
        quality, repetitions, interval_days, ease_factor
    )
    new_interval = min(new_interval, MAX_INTERVAL_DAYS)
    base_date = _resolve_base_date(today)
    next_date = (base_date + timedelta(days=new_interval)).isoformat()
    return new_reps, new_interval, ef, next_date
