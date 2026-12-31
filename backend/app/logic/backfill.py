"""Pure deterministic backfill and migration-v10 row builders."""

import uuid
from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, tzinfo
from typing import Any

from .practice import is_answered_question
from .signals import normalize_bloom_level

BACKFILL_NAMESPACE = uuid.UUID("56c84437-652d-51df-a4e3-b4050563dd00")
_VALID_REVIEW_MODES = frozenset({"daily", "practice", "exam", "boss"})


def _utc_to_local_hour(created_at: Any, tz: tzinfo | None) -> int | None:
    """Parse a UTC timestamp and return its hour (0-23) in tz (server local if None)."""
    if isinstance(created_at, datetime):
        dt = created_at
    elif isinstance(created_at, str):
        text = created_at.strip()
        if not text:
            return None
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            return None
    else:
        return None

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(tz).hour


def backfill_rows(
    log_rows: Iterable[Mapping[str, Any]],
    stat_rows: Iterable[Mapping[str, Any]],
    tz: tzinfo | None = None,
) -> list[dict[str, Any]]:
    """Convert study_logs and daily_study_stats mappings into activity_log dicts."""
    rows: list[dict[str, Any]] = []

    for row in log_rows:
        event_id = str(uuid.uuid5(BACKFILL_NAMESPACE, f"log:{row['id']}"))
        rows.append(
            {
                "event_id": event_id,
                "user_id": row["user_id"],
                "subject_id": row["subject_id"],
                "kind": "answer",
                "is_correct": 1 if row["is_correct"] else 0,
                "local_date": row["study_date"],
                "local_hour": _utc_to_local_hour(row["created_at"], tz),
                "created_at": row["created_at"],
            }
        )

    for row in stat_rows:
        total_attempts = int(row["total_attempts"])
        correct_attempts = int(row["correct_attempts"])
        user_id = row["user_id"]
        subject_id = row["subject_id"]
        study_date = row["study_date"]
        created_at = row["created_at"]

        for n in range(1, total_attempts + 1):
            event_id = str(
                uuid.uuid5(
                    BACKFILL_NAMESPACE,
                    f"stat:{user_id}:{subject_id}:{study_date}:{n}",
                )
            )
            rows.append(
                {
                    "event_id": event_id,
                    "user_id": user_id,
                    "subject_id": subject_id,
                    "kind": "answer",
                    "is_correct": 1 if n <= correct_attempts else 0,
                    "local_date": study_date,
                    "local_hour": None,
                    "created_at": created_at,
                }
            )

    return rows


def backfill_review_log_rows(
    log_rows: Iterable[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Convert study_logs rows (optionally joined with question metadata) into review_log dicts."""
    rows: list[dict[str, Any]] = []
    for row in log_rows:
        raw_mode = str(row.get("mode") or "").strip().lower()
        mode = raw_mode if raw_mode in _VALID_REVIEW_MODES else "daily"
        fmt = "flashcard" if raw_mode == "flashcard" else "quiz"
        chunk_id = row.get("chunk_id")
        session_id = row.get("session_id")
        quality = row.get("quality")
        rows.append(
            {
                "event_id": str(uuid.uuid5(BACKFILL_NAMESPACE, f"log:{row['id']}")),
                "user_id": str(row["user_id"]),
                "subject_id": int(row["subject_id"]),
                "question_id": int(row["question_id"]),
                "concept_id": int(chunk_id) if chunk_id is not None else None,
                "bloom_level": normalize_bloom_level(row.get("bloom")),
                "shown_at": None,
                "answered_at": None,
                "response_ms": None,
                "hidden_ms": None,
                "result": "correct" if row["is_correct"] else "wrong",
                "confidence": None,
                "speed_flag": None,
                "session_id": int(session_id) if session_id is not None else None,
                "mode": mode,
                "format": fmt,
                "quality": int(quality) if quality is not None else None,
                "local_date": str(row["study_date"]),
                "source": "backfill",
            }
        )
    return rows


def seed_concept_states(
    question_rows: Iterable[Mapping[str, Any]],
    seeded_at: str,
) -> list[dict[str, Any]]:
    """Aggregate answered questions per (user_id, chunk_id) into initial concept_state rows."""
    grouped: dict[tuple[str, int], list[Mapping[str, Any]]] = defaultdict(list)
    for row in question_rows:
        chunk_id = row.get("chunk_id")
        if chunk_id is None:
            continue
        if not is_answered_question(row):
            continue
        key = (str(row["user_id"]), int(chunk_id))
        grouped[key].append(row)

    results: list[dict[str, Any]] = []
    for (user_id, concept_id), group in sorted(grouped.items()):
        subject_id = int(group[0]["subject_id"])
        due_date = min(str(r.get("next_review_date") or seeded_at[:10]) for r in group)
        sm2_ef = min(
            float(r["ease_factor"]) if r.get("ease_factor") is not None else 2.5
            for r in group
        )
        sm2_interval = min(int(r.get("interval_days") or 0) for r in group)
        sm2_repetitions = min(int(r.get("repetitions") or 0) for r in group)
        results.append(
            {
                "user_id": user_id,
                "concept_id": concept_id,
                "subject_id": subject_id,
                "level": 1,
                "level_streak": 0,
                "last_correct_dates": "[]",
                "lapses": 0,
                "is_leech": 0,
                "sm2_ef": sm2_ef,
                "sm2_interval": sm2_interval,
                "sm2_repetitions": sm2_repetitions,
                "due_date": due_date,
                "seed_ef": sm2_ef,
                "seed_interval": sm2_interval,
                "seed_repetitions": sm2_repetitions,
                "seed_due_date": due_date,
                "seeded_at": seeded_at,
            }
        )
    return results


def build_session_item_rows(
    question_rows: Iterable[Mapping[str, Any]],
    first_answered_by_key: Mapping[tuple[str, int], str],
) -> list[dict[str, Any]]:
    """Build session_items rows (kind='new') from questions with a non-null session_id."""
    with_session = [r for r in question_rows if r.get("session_id") is not None]
    with_session.sort(key=lambda r: (int(r["session_id"]), int(r["id"])))

    positions: dict[int, int] = defaultdict(int)
    rows: list[dict[str, Any]] = []
    for row in with_session:
        session_id = int(row["session_id"])
        user_id = str(row["user_id"])
        question_id = int(row["question_id"]) if "question_id" in row else int(row["id"])
        pos = positions[session_id]
        positions[session_id] = pos + 1
        rows.append(
            {
                "session_id": session_id,
                "user_id": user_id,
                "question_id": question_id,
                "position": pos,
                "kind": "new",
                "answered_at": first_answered_by_key.get((user_id, question_id)),
            }
        )
    return rows
