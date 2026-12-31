import sqlite3
import uuid
from datetime import UTC, datetime, timedelta, timezone

from backend.app.logic.backfill import BACKFILL_NAMESPACE, backfill_rows

EXPECTED_NAMESPACE = uuid.UUID("56c84437-652d-51df-a4e3-b4050563dd00")


def test_backfill_namespace_constant():
    assert BACKFILL_NAMESPACE == EXPECTED_NAMESPACE


def test_backfill_deterministic_unique_uuid5_and_fixed_ids():
    log_rows = [
        {
            "id": 42,
            "user_id": "user-0",
            "subject_id": 3,
            "question_id": 101,
            "mode": "quiz",
            "is_correct": 1,
            "quality": 5,
            "study_date": "2026-10-01",
            "created_at": "2026-10-01 08:30:00",
        },
        {
            "id": 43,
            "user_id": "user-0",
            "subject_id": 3,
            "question_id": 102,
            "mode": "quiz",
            "is_correct": 0,
            "quality": 1,
            "study_date": "2026-10-01",
            "created_at": "2026-10-01 09:00:00",
        },
    ]
    stat_rows = [
        {
            "user_id": "user-0",
            "subject_id": 3,
            "study_date": "2026-03-15",
            "total_attempts": 3,
            "correct_attempts": 2,
            "created_at": "2026-09-20 00:00:00",
        },
    ]

    first = backfill_rows(log_rows, stat_rows, tz=UTC)
    second = backfill_rows(log_rows, stat_rows, tz=UTC)

    assert first == second
    assert [r["event_id"] for r in first] == [r["event_id"] for r in second]
    assert len(first) == 5

    ids = [r["event_id"] for r in first]
    assert len(set(ids)) == len(ids)
    for event_id in ids:
        parsed = uuid.UUID(event_id)
        assert parsed.version == 5

    expected_log_id = str(uuid.uuid5(EXPECTED_NAMESPACE, "log:42"))
    expected_stat_id_1 = str(uuid.uuid5(EXPECTED_NAMESPACE, "stat:user-0:3:2026-03-15:1"))
    expected_stat_id_3 = str(uuid.uuid5(EXPECTED_NAMESPACE, "stat:user-0:3:2026-03-15:3"))

    assert first[0]["event_id"] == expected_log_id
    assert first[2]["event_id"] == expected_stat_id_1
    assert first[4]["event_id"] == expected_stat_id_3


def test_backfill_stat_row_expansion():
    stat_rows = [
        {
            "user_id": "user-1",
            "subject_id": 9,
            "study_date": "2026-02-10",
            "total_attempts": 4,
            "correct_attempts": 2,
            "created_at": "2026-08-15 12:00:00",
        },
        {
            "user_id": "user-1",
            "subject_id": 9,
            "study_date": "2026-02-11",
            "total_attempts": 0,
            "correct_attempts": 0,
            "created_at": "2026-08-15 12:00:00",
        },
    ]

    rows = backfill_rows([], stat_rows, tz=UTC)

    assert len(rows) == 4
    assert [r["is_correct"] for r in rows] == [1, 1, 0, 0]
    for row in rows:
        assert row["user_id"] == "user-1"
        assert row["subject_id"] == 9
        assert row["kind"] == "answer"
        assert row["local_date"] == "2026-02-10"
        assert row["local_hour"] is None
        assert row["created_at"] == "2026-08-15 12:00:00"


def test_backfill_log_utc_to_explicit_tz_and_default_tz():
    tz_plus_7 = timezone(timedelta(hours=7))
    log_rows = [
        {
            "id": 1,
            "user_id": "user-0",
            "subject_id": 2,
            "question_id": 10,
            "mode": "review",
            "is_correct": 1,
            "quality": 4,
            "study_date": "2026-12-12",
            "created_at": "2026-12-11 22:15:00",
        },
        {
            "id": 2,
            "user_id": "user-0",
            "subject_id": 2,
            "question_id": 11,
            "mode": "review",
            "is_correct": 0,
            "quality": 2,
            "study_date": "2026-12-11",
            "created_at": "2026-12-11T16:45:00Z",
        },
    ]

    rows = backfill_rows(log_rows, [], tz=tz_plus_7)

    assert len(rows) == 2
    assert rows[0]["kind"] == "answer"
    assert rows[0]["is_correct"] == 1
    assert rows[0]["local_date"] == "2026-12-12"
    assert rows[0]["local_hour"] == 5
    assert rows[0]["created_at"] == "2026-12-11 22:15:00"

    assert rows[1]["is_correct"] == 0
    assert rows[1]["local_date"] == "2026-12-11"
    assert rows[1]["local_hour"] == 23

    # Default tz=None uses server local time
    local_rows = backfill_rows([log_rows[0]], [])
    expected_local_hour = (
        datetime(2026, 12, 11, 22, 15, 0, tzinfo=UTC).astimezone(None).hour
    )
    assert local_rows[0]["local_hour"] == expected_local_hour

    # Missing or invalid created_at produces local_hour=None
    bad_ts_logs = [
        {**log_rows[0], "id": 3, "created_at": None},
        {**log_rows[0], "id": 4, "created_at": "not-a-timestamp"},
    ]
    bad_rows = backfill_rows(bad_ts_logs, [], tz=tz_plus_7)
    assert [r["local_hour"] for r in bad_rows] == [None, None]


def test_backfill_accepts_sqlite_row_mappings():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    log_row = conn.execute(
        """
        SELECT
            7 AS id,
            'user-0' AS user_id,
            4 AS subject_id,
            1 AS is_correct,
            '2026-12-01' AS study_date,
            '2026-12-01 10:00:00' AS created_at
        """
    ).fetchone()
    stat_row = conn.execute(
        """
        SELECT
            'user-0' AS user_id,
            4 AS subject_id,
            '2026-05-01' AS study_date,
            2 AS total_attempts,
            1 AS correct_attempts,
            '2026-11-01 00:00:00' AS created_at
        """
    ).fetchone()
    conn.close()

    rows = backfill_rows([log_row], [stat_row], tz=UTC)
    assert len(rows) == 3
    assert rows[0]["local_hour"] == 10
    assert [r["is_correct"] for r in rows[1:]] == [1, 0]
