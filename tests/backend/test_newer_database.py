"""CONTRACT C40: no version opens a database newer than itself."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from backend.app import database, desktop_home

MSG = "Dữ liệu này của một bản FocusDesk mới hơn. Hãy cập nhật app. Dữ liệu không đổi."


def _make_newer_db(db_path: Path, version: int = 22, in_wal: bool = False) -> tuple[bytes, bytes | None]:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA wal_autocheckpoint = 0")
        conn.execute("CREATE TABLE schema_version (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT (datetime('now')))")
        conn.execute("INSERT INTO schema_version (version) VALUES (?)", (21 if in_wal else version,))
        conn.commit()
        if in_wal:
            conn.execute("INSERT INTO schema_version (version) VALUES (?)", (version,))
            conn.commit()
            raw_db = db_path.read_bytes()
            raw_wal = db_path.with_name(db_path.name + "-wal").read_bytes()
            db_path.with_name(db_path.name + ".tmpdb").write_bytes(raw_db)
            db_path.with_name(db_path.name + ".tmpwal").write_bytes(raw_wal)
    if in_wal:
        db_path.with_name(db_path.name + ".tmpdb").replace(db_path)
        db_path.with_name(db_path.name + ".tmpwal").replace(db_path.with_name(db_path.name + "-wal"))
        db_path.with_name(db_path.name + "-shm").unlink(missing_ok=True)
    wal_path = db_path.with_name(db_path.name + "-wal")
    return db_path.read_bytes(), wal_path.read_bytes() if wal_path.exists() else None


def test_newest_db_matches_migrations():
    assert desktop_home.NEWEST_DB == max(ver for ver, _, _ in database.MIGRATIONS)


@pytest.mark.parametrize("where", ["account_data", "account_nhap", "root"])
@pytest.mark.parametrize("in_wal", [False, True])
def test_prepare_refuses_newer_db_before_any_change(tmp_path, where, in_wal):
    root = tmp_path / "root"
    account = desktop_home.account_dir(root)
    if where == "account_data":
        db_path = account / "data" / desktop_home.DB_NAME
    elif where == "account_nhap":
        db_path = account / "nhap" / desktop_home.DB_NAME
    else:
        db_path = root / desktop_home.DB_NAME

    db_bytes, wal_bytes = _make_newer_db(db_path, version=desktop_home.NEWEST_DB + 1, in_wal=in_wal)
    if where == "account_nhap":
        (account / "nhap.json").write_text('{"keep": "k"}')
        _make_newer_db(account / "data" / desktop_home.DB_NAME, version=desktop_home.NEWEST_DB, in_wal=False)
    (root / desktop_home.ERASE).write_text("{}")

    with pytest.raises(RuntimeError, match=MSG):
        desktop_home.prepare(root)

    assert db_path.read_bytes() == db_bytes
    wal_path = db_path.with_name(db_path.name + "-wal")
    if wal_bytes is not None:
        assert wal_path.read_bytes() == wal_bytes
    assert (root / desktop_home.ERASE).exists()
    if where == "account_nhap":
        assert (account / "nhap.json").exists()
    if where == "root":
        assert not account.exists()


@pytest.mark.parametrize("in_wal", [False, True])
def test_init_db_refuses_newer_db_before_any_write(tmp_path, monkeypatch, in_wal):
    db_path = tmp_path / "moodlearn.db"
    backups = tmp_path / "backups"
    backups.mkdir()
    db_bytes, wal_bytes = _make_newer_db(db_path, version=desktop_home.NEWEST_DB + 1, in_wal=in_wal)
    monkeypatch.setattr(database, "DB_PATH", db_path)
    monkeypatch.setattr(database, "BACKUP_DIR", backups)

    with pytest.raises(RuntimeError, match=MSG):
        database.init_db()
    with pytest.raises(RuntimeError, match=MSG):
        database.init_db(db_path)

    assert db_path.read_bytes() == db_bytes
    wal_path = db_path.with_name(db_path.name + "-wal")
    if wal_bytes is not None:
        assert wal_path.read_bytes() == wal_bytes
    assert list(backups.iterdir()) == []


def test_a_database_that_is_held_is_not_opened_unchecked(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop_home, "WAIT", 0.1, raising=False)
    root = tmp_path / "root"
    db_path = desktop_home.account_dir(root) / "data" / desktop_home.DB_NAME
    _make_newer_db(db_path)
    with closing(sqlite3.connect(db_path, isolation_level=None)) as other:
        other.execute("PRAGMA journal_mode = DELETE")
        before = db_path.read_bytes()
        other.execute("BEGIN EXCLUSIVE")
        with pytest.raises(RuntimeError, match="đang bị chương trình khác giữ"):
            desktop_home.prepare(root)
        with pytest.raises(RuntimeError, match="đang bị chương trình khác giữ"):
            database.init_db(db_path)
        other.execute("ROLLBACK")
    assert db_path.read_bytes() == before


def test_a_change_cut_off_in_the_middle_is_undone_and_the_version_read(tmp_path):
    """A hot journal: SQLite refuses it read-only, and it must not lock the learner out."""
    db_path, copy = tmp_path / "a.db", tmp_path / "b.db"
    _make_newer_db(db_path, version=desktop_home.NEWEST_DB)
    with closing(sqlite3.connect(db_path, isolation_level=None)) as conn:
        conn.execute("PRAGMA journal_mode = DELETE")
        conn.execute("PRAGMA cache_size = 1")
        conn.execute("CREATE TABLE t (v TEXT)")
        conn.execute("BEGIN")
        conn.executemany("INSERT INTO t VALUES (?)", [("x" * 4000,)] * 200)
        copy.write_bytes(db_path.read_bytes())
        copy.with_name("b.db-journal").write_bytes(db_path.with_name("a.db-journal").read_bytes())
        conn.execute("ROLLBACK")
    desktop_home.check_not_newer(copy, desktop_home.NEWEST_DB)
    with pytest.raises(desktop_home.NewerDatabaseError):
        desktop_home.check_not_newer(copy, desktop_home.NEWEST_DB - 1)


def test_a_folder_name_with_signs_of_an_address_is_read(tmp_path):
    db_path = tmp_path / "Ánh #1 100%" / "moodlearn.db"
    _make_newer_db(db_path)
    with pytest.raises(desktop_home.NewerDatabaseError):
        desktop_home.check_not_newer(db_path, desktop_home.NEWEST_DB)


def test_the_address_of_a_network_folder_keeps_its_two_slashes():
    from pathlib import PureWindowsPath
    assert desktop_home._address(PureWindowsPath(r"\\may\Ánh\a.db")) == "file:////may/%C3%81nh/a.db"
    assert desktop_home._address(PureWindowsPath(r"C:\Ánh\a.db")) == "file:///C%3A/%C3%81nh/a.db"


@pytest.mark.parametrize("opened_by", ["prepare", "init_db"])
def test_a_cut_off_change_in_a_read_only_file_is_explained(tmp_path, monkeypatch, opened_by):
    root = tmp_path / "root"
    db_path = desktop_home.account_dir(root) / "data" / desktop_home.DB_NAME
    source = tmp_path / "a.db"
    _make_newer_db(source, version=desktop_home.NEWEST_DB)
    db_path.parent.mkdir(parents=True)
    with closing(sqlite3.connect(source, isolation_level=None)) as conn:
        conn.execute("PRAGMA journal_mode = DELETE")
        conn.execute("PRAGMA cache_size = 1")
        conn.execute("CREATE TABLE t (v TEXT)")
        conn.execute("BEGIN")
        conn.executemany("INSERT INTO t VALUES (?)", [("x" * 4000,)] * 200)
        db_path.write_bytes(source.read_bytes())
        db_path.with_name(db_path.name + "-journal").write_bytes(source.with_name("a.db-journal").read_bytes())
        conn.execute("ROLLBACK")
    db_path.chmod(0o400)
    before = db_path.read_bytes()
    with pytest.raises(RuntimeError, match="chỉ đọc"):
        desktop_home.prepare(root) if opened_by == "prepare" else database.init_db(db_path)
    assert db_path.read_bytes() == before
