"""Pure day-lock rules for sequential daily learning sessions (CONTRACT C16)."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class DayLockResult:
    """Outcome of checking whether a day or session is unlocked."""

    allowed: bool
    target_day: int
    blocking_day: int | None
    reason: str


def is_session_completed(session: Mapping[str, Any]) -> bool:
    """Return True when a daily session is completed."""
    return str(session.get("status") or "").strip().lower() == "completed"


def _session_by_day(sessions: Iterable[Mapping[str, Any]]) -> dict[int, Mapping[str, Any]]:
    by_day: dict[int, Mapping[str, Any]] = {}
    for sess in sessions:
        raw_day = sess.get("day_number")
        if isinstance(raw_day, bool) or not isinstance(raw_day, int) or raw_day < 0:
            continue
        existing = by_day.get(raw_day)
        if existing is None or (not is_session_completed(existing) and is_session_completed(sess)):
            by_day[raw_day] = sess
    return by_day


def resolve_target_day(
    sessions: Iterable[Mapping[str, Any]],
    requested_day: int | None = None,
) -> int:
    """Resolve target day_number; missing day_number resolves to the lowest missing day."""
    if requested_day is not None:
        return requested_day
    by_day = _session_by_day(sessions)
    day_num = 0
    while day_num in by_day:
        day_num += 1
    return day_num


def find_blocking_day(
    sessions: Iterable[Mapping[str, Any]],
    target_day: int,
    *,
    require_contiguous: bool = True,
) -> int | None:
    """Return the earliest incomplete/missing day before target_day, or None."""
    if target_day <= 0:
        return None
    by_day = _session_by_day(sessions)
    if require_contiguous:
        for day_num in range(target_day):
            sess = by_day.get(day_num)
            if sess is None or not is_session_completed(sess):
                return day_num
        return None
    for day_num in sorted(by_day):
        if day_num >= target_day:
            break
        if not is_session_completed(by_day[day_num]):
            return day_num
    return None


def check_day_access(
    sessions: Iterable[Mapping[str, Any]],
    requested_day: int | None = None,
) -> DayLockResult:
    """Check whether requested_day (or next day when None) can be started/opened."""
    if requested_day is not None and (isinstance(requested_day, bool) or requested_day < 0):
        return DayLockResult(
            allowed=False,
            target_day=-1,
            blocking_day=0,
            reason="Số ngày học không hợp lệ.",
        )
    target_day = resolve_target_day(sessions, requested_day)
    blocking_day = find_blocking_day(sessions, target_day, require_contiguous=True)
    if blocking_day is not None:
        return DayLockResult(
            allowed=False,
            target_day=target_day,
            blocking_day=blocking_day,
            reason=f"Hãy hoàn thành Day {blocking_day} trước khi mở Day {target_day}.",
        )
    return DayLockResult(
        allowed=True,
        target_day=target_day,
        blocking_day=None,
        reason="",
    )


def is_existing_session_locked(
    sessions: Iterable[Mapping[str, Any]],
    session_day: int,
) -> bool:
    """Return True if an existing session at session_day has an earlier incomplete session."""
    return find_blocking_day(sessions, session_day, require_contiguous=False) is not None


def check_session_id_unlocked(
    sessions: Iterable[Mapping[str, Any]],
    session_id: int,
) -> DayLockResult:
    """Check whether an existing session ID is unlocked given all subject sessions."""
    session_list = list(sessions)
    target = next((s for s in session_list if s.get("id") == session_id), None)
    if target is None:
        return DayLockResult(allowed=True, target_day=0, blocking_day=None, reason="")
    day_num = target.get("day_number")
    if isinstance(day_num, bool) or not isinstance(day_num, int):
        return DayLockResult(allowed=True, target_day=0, blocking_day=None, reason="")
    blocking_day = find_blocking_day(session_list, day_num, require_contiguous=False)
    if blocking_day is not None:
        return DayLockResult(
            allowed=False,
            target_day=day_num,
            blocking_day=blocking_day,
            reason=f"Hãy hoàn thành Day {blocking_day} trước khi mở Day {day_num}.",
        )
    return DayLockResult(allowed=True, target_day=day_num, blocking_day=None, reason="")
