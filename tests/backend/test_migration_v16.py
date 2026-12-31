"""C28, C30: v16 adds the table `phan`, questions.phan_id and questions.client_id and changes nothing else. Rows and helpers of the v15 test."""

import sqlite3
from contextlib import closing

import pytest
from test_migration_v15 import ALL_MIGRATIONS, _fill_the_empty_tables, _rows, _version, v14  # noqa: F401

from backend.app import database

TO_16 = [m for m in ALL_MIGRATIONS if m[0] <= 16]


@pytest.fixture
def v15(v14, monkeypatch):  # noqa: F811
    path, backups, headers = v14
    database.init_db()
    assert _version(path) == 15
    with closing(sqlite3.connect(path)) as conn, conn:
        _fill_the_empty_tables(conn)
    for old in backups.glob("*.db"):
        old.unlink()
    monkeypatch.setattr(database, "MIGRATIONS", TO_16)
    return path, backups, headers


def _without_new(rows):
    old = {table: found for table, found in rows.items() if table != "phan"}
    old["questions"] = [{k: v for k, v in row.items() if k not in ("phan_id", "client_id")} for row in rows["questions"]]
    return old


def test_every_row_and_every_old_value_stays(v15):
    path, backups, _ = v15
    before = _rows(path)
    assert all(before.values()) and "phan" not in before
    database.init_db()
    after = _rows(path)
    assert _version(path) == 16
    assert _without_new(after) == before
    assert after["phan"] == [] and {q["phan_id"] for q in after["questions"]} == {None}
    (saved,) = [p for p in backups.glob("*.db") if _version(p) == 15]
    assert _rows(saved) == before


def test_a_second_run_changes_nothing_and_no_tables_is_no_error(v15):
    path = v15[0]
    database.init_db()
    after = _rows(path)
    database.init_db()
    with database.db_session(mode="immediate") as conn:
        database._migration_v16_parts(conn)
    assert _rows(path) == after
    with closing(sqlite3.connect(":memory:")) as conn:
        database._migration_v16_parts(conn)
        assert conn.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0] == 0


def test_a_failure_in_the_middle_leaves_v15_and_the_next_start_works(v15, monkeypatch):
    path = v15[0]
    before = _rows(path)

    def broken(conn):
        database._migration_v16_parts(conn)
        raise RuntimeError("power cut")

    with monkeypatch.context() as patch:
        patch.setattr(database, "MIGRATIONS", [*TO_16[:-1], (16, "broken", broken)])
        with pytest.raises(RuntimeError):
            database.init_db()
    assert _version(path) == 15 and _rows(path) == before
    database.init_db()
    assert _version(path) == 16 and _without_new(_rows(path)) == before


def test_a_deleted_document_takes_its_parts_and_leaves_the_questions(v15):
    database.init_db()
    with database.db_session(mode="immediate") as conn:
        conn.execute("INSERT INTO phan (id, user_id, document_id, thu_tu, tieu_de, vi_tri_dau, vi_tri_cuoi, so_tu) VALUES (5, 'user-0', 1, 1, 'A', 0, 1, 1)")
        conn.execute("UPDATE questions SET phan_id = 5 WHERE id = 1")
        count = conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
    with database.db_session(mode="immediate") as conn:
        conn.execute("DELETE FROM documents WHERE id = 1")
    with database.db_session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM phan").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0] == count
        assert conn.execute("SELECT phan_id FROM questions WHERE id = 1").fetchone()[0] is None
