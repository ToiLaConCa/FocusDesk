"""Tests for packaging/app/goi_store.py: Store package data folder and one-time copy (CONTRACT C40)."""

import ctypes
import json
import os
import shutil
import sqlite3
import types
from contextlib import closing
from pathlib import Path

import pytest

import goi_store
import khoi_dong
from backend.app import database, desktop_home


class PowerCut(BaseException):
    pass


def _make_wal_db(db_path: Path, version: int = 21, extra_in_wal: str | None = None) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if version == 21 and extra_in_wal is None:
        database.init_db(db_path)
        return
    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA wal_autocheckpoint = 0")
        conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT (datetime('now')))")
        conn.execute("CREATE TABLE IF NOT EXISTS t (v TEXT)")
        conn.execute("INSERT OR IGNORE INTO schema_version (version) VALUES (?)", (version,))
        conn.commit()
        if extra_in_wal:
            conn.execute(extra_in_wal)
            conn.commit()
            # Keep raw bytes of db + wal before close checkpoints them.
            raw_db = db_path.read_bytes()
            raw_wal = db_path.with_name(db_path.name + "-wal").read_bytes()
            db_path.with_name(db_path.name + ".tmpdb").write_bytes(raw_db)
            db_path.with_name(db_path.name + ".tmpwal").write_bytes(raw_wal)
    if extra_in_wal:
        db_path.with_name(db_path.name + ".tmpdb").replace(db_path)
        db_path.with_name(db_path.name + ".tmpwal").replace(db_path.with_name(db_path.name + "-wal"))
        db_path.with_name(db_path.name + "-shm").unlink(missing_ok=True)


def _snapshot(folder: Path) -> dict[Path, tuple[bytes, int]]:
    return {p.relative_to(folder): (p.read_bytes(), p.stat().st_mtime_ns) for p in sorted(folder.rglob("*")) if p.is_file()}


def test_ten_goi_reads_package_family_name_or_none(monkeypatch):
    if os.name != "nt":
        assert goi_store.ten_goi() is None

    def fake_win(pfn: str | None, code: int = 0):
        def get_pfn(length_ptr, buf):
            if pfn is None:
                return 15700  # APPMODEL_ERROR_NO_PACKAGE
            needed = len(pfn) + 1
            if buf is None:
                length_ptr._obj.value = needed
                return 122  # ERROR_INSUFFICIENT_BUFFER
            if code != 0:
                return code
            buf.value = pfn
            length_ptr._obj.value = needed
            return 0

        fake_ctypes = types.SimpleNamespace(
            c_uint32=ctypes.c_uint32,
            c_long=ctypes.c_long,
            POINTER=ctypes.POINTER,
            c_wchar_p=ctypes.c_wchar_p,
            byref=ctypes.byref,
            create_unicode_buffer=ctypes.create_unicode_buffer,
            windll=types.SimpleNamespace(kernel32=types.SimpleNamespace(GetCurrentPackageFamilyName=get_pfn)),
        )
        monkeypatch.setattr(goi_store, "os", types.SimpleNamespace(name="nt", environ=os.environ))
        monkeypatch.setattr(goi_store, "ctypes", fake_ctypes)

    fake_win("FocusDesk.App_12345abcde")
    assert goi_store.ten_goi() == "FocusDesk.App_12345abcde"

    fake_win(None)
    assert goi_store.ten_goi() is None

    fake_win("FocusDesk.App_12345abcde", code=5)
    assert goi_store.ten_goi() is None


def test_thu_muc_du_lieu_priority(monkeypatch, tmp_path):
    local = tmp_path / "Local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.delenv("FOCUSDESK_DATA", raising=False)
    monkeypatch.setattr(goi_store, "ten_goi", lambda: None)
    assert goi_store.thu_muc_du_lieu("FocusDesk-Thu") == goi_store.thu_muc_cu("FocusDesk-Thu")

    monkeypatch.setattr(goi_store, "ten_goi", lambda: "FocusDesk.Store_abc")
    expected = local / "Packages" / "FocusDesk.Store_abc" / "LocalState" / "FocusDesk"
    assert goi_store.thu_muc_du_lieu("FocusDesk") == expected

    override = tmp_path / "Override"
    monkeypatch.setenv("FOCUSDESK_DATA", str(override))
    assert goi_store.thu_muc_du_lieu("FocusDesk") == override
    assert override.is_dir()


def test_chep_mot_lan_skips_when_not_needed(tmp_path):
    cu = tmp_path / "cu"
    local_state = tmp_path / "LocalState"
    moi = local_state / "FocusDesk"

    # No data in cu (only logs/webview/dang_chay.lock)
    (cu / "logs").mkdir(parents=True)
    (cu / "logs" / "a.log").write_text("log")
    (cu / "webview").mkdir()
    (cu / "dang_chay.lock").touch()
    assert goi_store.chep_mot_lan(cu, moi) == 0
    assert not (local_state / "da-chep.json").exists()

    # cu has real data, but xoa.json exists
    (cu / "accounts" / "user-0" / "data").mkdir(parents=True, exist_ok=True)
    _make_wal_db(cu / "accounts" / "user-0" / "data" / "moodlearn.db")
    (cu / "xoa.json").write_text("{}")
    assert goi_store.chep_mot_lan(cu, moi) == 0
    assert not (moi / "accounts").exists()
    (cu / "xoa.json").unlink()

    # moi already has accounts/
    (moi / "accounts").mkdir(parents=True)
    assert goi_store.chep_mot_lan(cu, moi) == 0
    shutil.rmtree(moi / "accounts")

    # moi already has moodlearn.db
    moi.mkdir(parents=True, exist_ok=True)
    (moi / "moodlearn.db").write_bytes(b"")
    assert goi_store.chep_mot_lan(cu, moi) == 0
    (moi / "moodlearn.db").unlink()

    # da-chep.json exists outside moi
    local_state.mkdir(parents=True, exist_ok=True)
    (local_state / "da-chep.json").write_text('{"bo_qua": false}')
    assert goi_store.chep_mot_lan(cu, moi) == 0
    assert not (moi / "accounts").exists()


def test_chep_mot_lan_locks_existing_without_creating_and_reports_if_taken(tmp_path, monkeypatch):
    cu = tmp_path / "cu"
    moi = tmp_path / "LocalState" / "FocusDesk"
    (cu / "accounts" / "user-0" / "data").mkdir(parents=True, exist_ok=True)
    _make_wal_db(cu / "accounts" / "user-0" / "data" / "moodlearn.db")

    # Without dang_chay.lock: never creates it
    assert goi_store.chep_mot_lan(cu, moi) == 0
    assert not (cu / "dang_chay.lock").exists()

    # With dang_chay.lock held: returns 3 with message
    shutil.rmtree(tmp_path / "LocalState")
    (cu / "dang_chay.lock").touch()
    held = khoi_dong.khoa_mot_ban(cu / "dang_chay.lock")
    msgs = []
    assert goi_store.chep_mot_lan(cu, moi, bao=msgs.append) == 3
    assert msgs == ["FocusDesk bản cài cũ đang mở. Hãy đóng nó rồi mở lại."]
    assert not (moi / "accounts").exists()
    held.close()

    # While copying: lock is held so another opener cannot acquire it
    saw_locked = []
    real_sync_tree = desktop_home.sync_tree

    def spy_sync_tree(folder):
        probe = khoi_dong.khoa_mot_ban(cu / "dang_chay.lock")
        saw_locked.append(probe is None)
        if probe:
            probe.close()
        return real_sync_tree(folder)

    monkeypatch.setattr(desktop_home, "sync_tree", spy_sync_tree)
    assert goi_store.chep_mot_lan(cu, moi) == 0
    assert saw_locked == [True]


def test_chep_mot_lan_copies_once_preserves_cu_and_skips_transient_dirs(tmp_path):
    cu = tmp_path / "cu"
    local_state = tmp_path / "LocalState"
    moi = local_state / "FocusDesk"
    acc = cu / "accounts" / "user-0"
    (acc / "data" / "uploads").mkdir(parents=True)
    (acc / "data" / "uploads" / "doc.txt").write_text("hello")
    (acc / "tmp").mkdir(parents=True)
    (acc / "tmp" / "junk.txt").write_text("skip")
    (acc / "pin.json").write_text('{"pin": "hash"}')
    _make_wal_db(acc / "data" / "moodlearn.db", version=21, extra_in_wal="INSERT INTO t VALUES ('from-wal')")
    (acc / "data" / "moodlearn.db-shm").write_bytes(b"shm-junk")
    (cu / "logs").mkdir(parents=True)
    (cu / "logs" / "focusdesk.log").write_text("log")
    (cu / "webview").mkdir()
    (cu / "webview" / "cache.bin").write_bytes(b"cache")
    (cu / "tmp").mkdir()
    (cu / "tmp" / "x").write_text("x")
    (cu / "dang_chay.lock").write_bytes(b"")
    (cu / "dang_chay.json").write_text("{}")
    (cu / "truoc-khi-chuyen").mkdir()
    (cu / "truoc-khi-chuyen" / "old.db").write_bytes(b"old")
    (cu / "truoc-khi-chuyen-2").mkdir()
    (cu / "truoc-khi-chuyen-2" / "old2.db").write_bytes(b"old2")
    (cu / ".secret").write_text("sec")

    before = _snapshot(cu)
    assert goi_store.chep_mot_lan(cu, moi) == 0
    assert _snapshot(cu) == before

    assert (local_state / "da-chep.json").is_file()
    assert not (local_state / ".dang-chep").exists()
    assert (moi / "accounts" / "user-0" / "data" / "uploads" / "doc.txt").read_text() == "hello"
    assert (moi / "accounts" / "user-0" / "pin.json").read_text() == '{"pin": "hash"}'
    assert (moi / ".secret").read_text() == "sec"
    assert not (moi / "accounts" / "user-0" / "tmp").exists()
    assert not (moi / "accounts" / "user-0" / "data" / "moodlearn.db-shm").exists()
    for skipped in ("logs", "webview", "tmp", "dang_chay.lock", "dang_chay.json", "truoc-khi-chuyen", "truoc-khi-chuyen-2"):
        assert not (moi / skipped).exists()

    with closing(sqlite3.connect(moi / "accounts" / "user-0" / "data" / "moodlearn.db")) as conn:
        assert conn.execute("SELECT v FROM t").fetchall() == [("from-wal",)]

    # Erasing all data in moi leaves LocalState/da-chep.json, so cu is never copied again
    desktop_home.announce_erase(moi)
    desktop_home.finish_erase(moi)
    assert (local_state / "da-chep.json").is_file()
    assert goi_store.chep_mot_lan(cu, moi) == 0
    assert not (moi / "accounts").exists()


def test_chep_mot_lan_copies_old_root_layout_with_wal_and_no_shm(tmp_path):
    cu = tmp_path / "cu"
    moi = tmp_path / "LocalState" / "FocusDesk"
    (cu / "uploads" / "user-0").mkdir(parents=True)
    (cu / "uploads" / "user-0" / "a.txt").write_text("file-a")
    (cu / "backups").mkdir()
    (cu / "backups" / "b.db").write_bytes(b"b")
    _make_wal_db(cu / "moodlearn.db", version=21, extra_in_wal="INSERT INTO t VALUES ('root-wal')")
    (cu / "moodlearn.db-shm").write_bytes(b"shm-junk")

    before = _snapshot(cu)
    assert goi_store.chep_mot_lan(cu, moi) == 0
    assert _snapshot(cu) == before
    assert not (moi / "moodlearn.db-shm").exists()
    with closing(sqlite3.connect(moi / "moodlearn.db")) as conn:
        assert conn.execute("SELECT v FROM t").fetchall() == [("root-wal",)]


def test_chep_mot_lan_failure_asks_yes_no_and_newer_db_refuses_without_question(tmp_path, monkeypatch):
    cu = tmp_path / "cu"
    local_state = tmp_path / "LocalState"
    moi = local_state / "FocusDesk"
    _make_wal_db(cu / "accounts" / "user-0" / "data" / "moodlearn.db", version=22)

    asked, msgs = [], []
    assert goi_store.chep_mot_lan(cu, moi, bao=msgs.append, hoi=lambda q: (asked.append(q), True)[1]) == 1
    assert asked == []
    assert msgs == [desktop_home.NEWER_DB_MSG]
    assert not (local_state / ".dang-chep").exists()
    assert not (local_state / "da-chep.json").exists()

    # Corrupt DB -> asks Yes/No; No = exit 1, asked again next time; Yes = {"bo_qua": true}
    db_file = cu / "accounts" / "user-0" / "data" / "moodlearn.db"
    db_file.write_bytes(b"not a sqlite database" * 50)
    asked.clear()
    assert goi_store.chep_mot_lan(cu, moi, hoi=lambda q: (asked.append(q), False)[1]) == 1
    assert len(asked) == 1
    assert not (local_state / ".dang-chep").exists()
    assert not (local_state / "da-chep.json").exists()

    # Next start asks again; Yes writes {"bo_qua": true}
    assert goi_store.chep_mot_lan(cu, moi, hoi=lambda q: (asked.append(q), True)[1]) == 0
    assert len(asked) == 2
    assert json.loads((local_state / "da-chep.json").read_text()) == {"bo_qua": True}

    # No space -> asks Yes/No
    (local_state / "da-chep.json").unlink()
    db_file.unlink()
    _make_wal_db(db_file, version=21)
    monkeypatch.setattr(shutil, "disk_usage", lambda _: shutil._ntuple_diskusage(10, 10, 0))
    assert goi_store.chep_mot_lan(cu, moi, hoi=lambda q: False) == 1
    assert not (local_state / ".dang-chep").exists()


def test_chep_mot_lan_power_cut_at_any_step_recovers_on_next_start(tmp_path, monkeypatch):
    cu = tmp_path / "cu"
    _make_wal_db(cu / "accounts" / "user-0" / "data" / "moodlearn.db", version=21, extra_in_wal="INSERT INTO t VALUES ('safe')")
    before = _snapshot(cu)

    step, cuts = 1, 0
    while True:
        local_state = tmp_path / f"run-{step}" / "LocalState"
        moi = local_state / "FocusDesk"
        moi.mkdir(parents=True)
        done = 0
        cut = False
        with monkeypatch.context() as patch:
            for owner, name in ((Path, "mkdir"), (Path, "rename"), (shutil, "copytree"), (shutil, "copy2"),
                                (desktop_home, "check_database"), (desktop_home, "sync_tree"), (desktop_home, "write_whole")):
                real = getattr(owner, name)

                def counted(*args, _real=real, **more):
                    nonlocal done
                    done += 1
                    if done == step:
                        raise PowerCut
                    return _real(*args, **more)
                patch.setattr(owner, name, counted)
            try:
                goi_store.chep_mot_lan(cu, moi)
            except PowerCut:
                cut = True
        assert goi_store.chep_mot_lan(cu, moi) == 0
        with closing(sqlite3.connect(moi / "accounts" / "user-0" / "data" / "moodlearn.db")) as conn:
            assert conn.execute("SELECT v FROM t").fetchall() == [("safe",)]
        assert _snapshot(cu) == before
        if not cut:
            break
        cuts += 1
        step += 1
    assert cuts >= 5


def test_an_old_folder_still_opens_after_the_copy(tmp_path, monkeypatch):
    """The app refuses a database in the root without the marker of the desktop app, so the marker comes along; it is never made up."""
    from backend.app import config
    cu, moi = tmp_path / "cu", tmp_path / "LocalState" / "FocusDesk"
    cu.mkdir()
    database.init_db(cu / "moodlearn.db")
    (cu / config.DESKTOP_MARKER_NAME).touch()
    assert goi_store.chep_mot_lan(cu, moi) == 0
    monkeypatch.setenv("DATA_DIR", str(moi))
    config._check_desktop_dir(tmp_path)
    assert (desktop_home.prepare(moi) / "data" / "moodlearn.db").is_file()

    shutil.rmtree(tmp_path / "LocalState")
    (cu / config.DESKTOP_MARKER_NAME).unlink()
    assert goi_store.chep_mot_lan(cu, moi) == 0
    with pytest.raises(RuntimeError):
        config._check_desktop_dir(tmp_path)


def test_data_erased_in_the_store_app_stays_erased_also_after_a_cut_before_the_note(tmp_path, monkeypatch):
    cu, moi = tmp_path / "cu", tmp_path / "LocalState" / "FocusDesk"
    _make_wal_db(cu / "accounts" / "user-0" / "data" / "moodlearn.db")

    def cut(*_):
        raise PowerCut
    with monkeypatch.context() as patch:
        patch.setattr(desktop_home, "write_whole", cut)
        with pytest.raises(PowerCut):
            goi_store.chep_mot_lan(cu, moi)
    assert (moi / "accounts").is_dir()
    assert goi_store.chep_mot_lan(cu, moi) == 0          # the next start
    desktop_home.announce_erase(moi)
    desktop_home.finish_erase(moi)
    assert goi_store.chep_mot_lan(cu, moi) == 0
    assert not (moi / "accounts").exists()


def test_what_the_launcher_left_behind_does_not_stop_the_copy(tmp_path):
    """--dat-lai-pin before the first start leaves its lock file in the new folder."""
    cu, moi = tmp_path / "cu", tmp_path / "LocalState" / "FocusDesk"
    _make_wal_db(cu / "accounts" / "user-0" / "data" / "moodlearn.db")
    (moi / "logs").mkdir(parents=True)
    (moi / "logs" / "focusdesk.log").write_text("x")
    khoi_dong.khoa_mot_ban(moi / "dang_chay.lock").close()
    asked = []
    assert goi_store.chep_mot_lan(cu, moi, hoi=lambda q: asked.append(q)) == 0
    assert asked == [] and (moi / "accounts" / "user-0" / "data" / "moodlearn.db").is_file()


def test_two_windows_at_once_copy_one_after_the_other(tmp_path, monkeypatch):
    """The old folder has no lock file here: only the lock of the package itself stands between the two."""
    import threading
    cu, moi = tmp_path / "cu", tmp_path / "LocalState" / "FocusDesk"
    _make_wal_db(cu / "accounts" / "user-0" / "data" / "moodlearn.db")
    (cu / "accounts" / "user-0" / "pin.json").write_text("{}")
    inside, go, real, answers = threading.Event(), threading.Event(), desktop_home.sync_tree, []

    def slow(folder):
        inside.set()
        assert go.wait(10)
        return real(folder)
    monkeypatch.setattr(desktop_home, "sync_tree", slow)
    start = [threading.Thread(target=lambda: answers.append(goi_store.chep_mot_lan(cu, moi, hoi=lambda q: False))) for _ in range(2)]
    start[0].start()
    assert inside.wait(10)
    start[1].start()
    start[1].join(.8)
    assert start[1].is_alive() and (tmp_path / "LocalState/.dang-chep/accounts/user-0/pin.json").is_file()
    go.set()
    for each in start:
        each.join(10)
    assert answers == [0, 0]
    assert (moi / "accounts/user-0/pin.json").is_file() and (moi / "accounts/user-0/data/moodlearn.db").is_file()


@pytest.mark.parametrize("then", ["note", "accounts", "erased", "gone"])
def test_a_copy_cut_off_never_stays_behind(tmp_path, then):
    cu, state = tmp_path / "cu", tmp_path / "LocalState"
    moi = state / "FocusDesk"
    cu.mkdir()
    (state / ".dang-chep/accounts/user-0/data/uploads").mkdir(parents=True)
    (state / ".dang-chep/accounts/user-0/data/uploads/rieng-tu.pdf").write_bytes(b"x")
    if then == "note":
        (state / "da-chep.json").write_text("{}")
    elif then == "accounts":
        (moi / "accounts").mkdir(parents=True)
    elif then == "erased":
        (cu / "xoa.json").write_text("{}")
    assert goi_store.chep_mot_lan(cu, moi) == 0
    assert not (state / ".dang-chep").exists()


def test_the_second_window_does_not_wait_for_ever(tmp_path, monkeypatch):
    monkeypatch.setattr(goi_store, "CHO_CHEP", 0.3)
    state, said = tmp_path / "LocalState", []
    state.mkdir()
    held = khoi_dong.khoa_mot_ban(state / "chep.lock")
    assert goi_store.chep_mot_lan(tmp_path / "cu", state / "FocusDesk", bao=said.append) == 3
    assert len(said) == 1
    held.close()


def test_a_window_that_waits_makes_no_folder_in_the_way_of_the_first(tmp_path, monkeypatch):
    """Windows does not rename onto a folder that is there: nobody may create the new one before it is their turn."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("FOCUSDESK_DATA", raising=False)
    monkeypatch.setattr(goi_store, "ten_goi", lambda: "Goi_1")
    d = khoi_dong.thu_muc_du_lieu()
    assert not d.exists()
    said = []
    monkeypatch.setattr(khoi_dong, "bao_loi", said.append)
    assert khoi_dong.dat_lai_pin(d) == 1 and len(said) == 1        # also the PIN command, which has nothing to do there yet
    assert not d.exists()


def test_a_read_only_file_in_a_half_copy_is_removed_too(tmp_path):
    state = tmp_path / "LocalState"
    folder = state / ".dang-chep/accounts"
    folder.mkdir(parents=True)
    (folder / "a.pdf").write_bytes(b"x")
    (folder / "a.pdf").chmod(0o400)
    folder.chmod(0o500)
    said = []
    assert goi_store.chep_mot_lan(tmp_path / "cu", state / "FocusDesk", bao=said.append) == 0
    assert said == [] and not (state / ".dang-chep").exists()


@pytest.mark.parametrize("to_copy", [False, True])
def test_a_half_copy_that_cannot_be_removed_is_told(tmp_path, monkeypatch, to_copy):
    cu, state = tmp_path / "cu", tmp_path / "LocalState"
    (state / ".dang-chep/accounts").mkdir(parents=True)
    if to_copy:
        _make_wal_db(cu / "accounts" / "user-0" / "data" / "moodlearn.db")
    else:
        (state / "da-chep.json").write_text("{}")

    def held(*_, **__):
        raise PermissionError("held")
    monkeypatch.setattr(goi_store.shutil, "rmtree", held)
    said, asked = [], []
    code = goi_store.chep_mot_lan(cu, state / "FocusDesk", bao=said.append, hoi=lambda q: asked.append(q))
    assert code == (1 if to_copy else 0)                           # nothing left to copy: the app opens, after the warning
    assert len(said) == 1 and str(state / ".dang-chep") in said[0] and asked == []
