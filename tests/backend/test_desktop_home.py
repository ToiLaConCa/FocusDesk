"""CONTRACT C35, the folder: old data moves into the folder of the account, whatever moment the power goes out."""

import os
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from backend.app import database, desktop_home
from backend.app.desktop_home import account_dir, announce_restore, prepare, tail_of

NAMES = ["1a2b_Bài giảng (1) \"cuối\".pdf", "3c4d_a\\b.txt"]


class PowerCut(BaseException):
    pass


@pytest.fixture(autouse=True)
def keep_umask():
    old = os.umask(0o022)
    yield
    os.umask(old)


def make_data(folder: Path, mark: str, password: str = "desktop") -> None:
    """A folder with a database and two documents, as the app of 26/12 left it: with a -wal that nobody merged."""
    folder.mkdir(parents=True, exist_ok=True)
    database.init_db(folder / "moodlearn.db")
    files = [folder / "uploads" / "user-0" / "subject_1" / name for name in NAMES]
    files[0].parent.mkdir(parents=True)
    with closing(database.get_connection(folder / "moodlearn.db")) as conn, conn:
        conn.execute("INSERT INTO users (id, username, password_hash) VALUES ('user-0', ?, ?)", (mark, password))
        conn.execute("INSERT INTO subjects (id, user_id, name) VALUES (1, 'user-0', 'Sinh')")
        for number, file in enumerate(files, 1):
            file.write_text(mark + file.name)
            conn.execute("INSERT INTO documents (id, user_id, subject_id, filename, stored_path, file_type) VALUES (?, 'user-0', 1, ?, ?, 'txt')",
                         (number, file.name, str(file)))
        conn.execute("INSERT INTO jobs (id, user_id, subject_id, type, stored_path) VALUES ('a', 'user-0', 1, 'upload', ?)", (str(files[0]),))
        conn.execute("INSERT INTO jobs (id, user_id, subject_id, type, stored_path) VALUES ('b', 'user-0', 1, 'pregen', '3')")


def assert_whole(data: Path, mark: str) -> None:
    with closing(sqlite3.connect(data / "moodlearn.db")) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert conn.execute("SELECT username FROM users").fetchall() == [(mark,)]
        paths = [Path(row[0]) for row in conn.execute("SELECT stored_path FROM documents ORDER BY id")]
        assert [row[0] for row in conn.execute("SELECT stored_path FROM jobs ORDER BY id")] == [str(paths[0]), "3"]
    assert paths == [data / "uploads" / "user-0" / "subject_1" / name for name in NAMES]
    assert [path.read_text() for path in paths] == [mark + name for name in NAMES]


def cut_at(monkeypatch, step: int, work) -> bool:
    """Runs `work` and ends it just before its `step`-th change on the disk. False when it had fewer."""
    done = 0
    with monkeypatch.context() as patch:
        for owner, name in ((Path, "rename"), (Path, "replace"), (Path, "unlink"), (Path, "mkdir"), (shutil, "copytree"), (shutil, "copy2"),
                            (shutil, "rmtree"), (desktop_home, "sync"), (desktop_home, "copy_database"), (desktop_home, "relocate")):
            real = getattr(owner, name)

            def counted(*args, _real=real, **more):
                nonlocal done
                done += 1
                if done == step:
                    raise PowerCut
                return _real(*args, **more)
            patch.setattr(owner, name, counted)
        try:
            work()
        except PowerCut:
            return True
    return False


def test_old_data_moves_and_the_old_copy_stays(tmp_path):
    make_data(tmp_path, "cũ")
    (tmp_path / "backups").mkdir()
    (tmp_path / "backups" / "a.db").write_text("x")
    account = prepare(tmp_path)
    assert account == account_dir(tmp_path)
    assert_whole(account / "data", "cũ")
    kept = tmp_path / "truoc-khi-chuyen"
    assert {path.name for path in kept.iterdir()} == {"moodlearn.db", "uploads", "backups"}
    assert (kept / "uploads/user-0/subject_1" / NAMES[0]).read_text() == "cũ" + NAMES[0]
    before = sorted(str(p) for p in tmp_path.rglob("*"))
    prepare(tmp_path)  # The next start has nothing to do.
    assert sorted(str(p) for p in tmp_path.rglob("*")) == before


def test_a_power_cut_at_any_step_of_the_move_loses_nothing(tmp_path, monkeypatch):
    step, cuts = 1, 0
    while True:
        root = tmp_path / str(step)
        make_data(root, "cũ")
        cut = cut_at(monkeypatch, step, lambda root=root: prepare(root))
        prepare(root)
        assert_whole(account_dir(root) / "data", "cũ")
        assert (root / "truoc-khi-chuyen" / "moodlearn.db").is_file() and (root / "truoc-khi-chuyen" / "uploads").is_dir()
        assert not (root / "moodlearn.db").exists() and not (root / "accounts" / ".dang-chuyen").exists()
        if not cut:
            break
        cuts, step = cuts + 1, step + 1
    assert cuts > 20


def test_a_power_cut_at_any_step_of_an_import_leaves_the_old_or_the_new(tmp_path, monkeypatch):
    step, cuts = 1, 0
    while True:
        root = tmp_path / str(step)
        account = prepare(root)
        shutil.rmtree(account / "data")
        make_data(account / "data", "đang dùng")
        make_data(account / "nhap", "bản sao")
        announce_restore(account, "truoc-khi-nhap-1")
        cut = cut_at(monkeypatch, step, lambda root=root: prepare(root))
        prepare(root)
        assert_whole(account / "data", "bản sao")
        with closing(sqlite3.connect(account / "backups/truoc-khi-nhap-1/moodlearn.db")) as conn:
            assert conn.execute("SELECT username FROM users").fetchall() == [("đang dùng",)]
        assert not (account / "nhap").exists() and not (account / "nhap.json").exists()
        if not cut:
            break
        cuts, step = cuts + 1, step + 1
    assert cuts > 5


def test_an_import_that_was_not_complete_is_thrown_away(tmp_path):
    account = prepare(tmp_path)
    make_data(account / "nhap", "dở")
    shutil.rmtree(account / "data")
    make_data(account / "data", "đang dùng")
    prepare(tmp_path)
    assert_whole(account / "data", "đang dùng")
    assert not (account / "nhap").exists()


@pytest.mark.parametrize("why", ["no space", "broken database"])
def test_when_it_cannot_move_the_old_data_is_untouched(tmp_path, monkeypatch, why):
    make_data(tmp_path, "cũ")
    if why == "no space":
        monkeypatch.setattr(shutil, "disk_usage", lambda _: shutil._ntuple_diskusage(10, 10, 0))
    else:
        file = tmp_path / "moodlearn.db"
        content = bytearray(file.read_bytes())
        content[4096 * 5:4096 * 9] = b"\xff" * 4096 * 4
        file.write_bytes(content)
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    with pytest.raises((RuntimeError, sqlite3.DatabaseError)):
        prepare(tmp_path)
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before
    assert not account_dir(tmp_path).exists()


def test_data_of_an_older_app_that_ran_again_is_kept_apart(tmp_path):
    make_data(tmp_path, "cũ")
    prepare(tmp_path)
    make_data(tmp_path, "bản app cũ chạy lại")
    prepare(tmp_path)
    assert_whole(account_dir(tmp_path) / "data", "cũ")
    with closing(sqlite3.connect(tmp_path / "truoc-khi-chuyen-2" / "moodlearn.db")) as conn:
        assert conn.execute("SELECT username FROM users").fetchall() == [("bản app cũ chạy lại",)]


def test_an_account_with_a_password_is_not_moved(tmp_path):
    make_data(tmp_path, "a", password="$argon2id$...")
    with pytest.raises(RuntimeError, match="có mật khẩu"):
        prepare(tmp_path)
    assert (tmp_path / "moodlearn.db").exists() and not (tmp_path / "accounts").exists()


def test_the_whole_folder_can_be_carried_to_another_place(tmp_path):
    make_data(tmp_path / "a", "cũ")
    prepare(tmp_path / "a")
    (tmp_path / "a").rename(tmp_path / "b")
    prepare(tmp_path / "b")
    assert_whole(account_dir(tmp_path / "b") / "data", "cũ")


@pytest.mark.skipif(os.name == "nt", reason="Windows has no such modes")
def test_only_the_owner_can_read_it(tmp_path):
    make_data(tmp_path, "cũ")
    tmp_path.chmod(0o755)
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "focusdesk.log").write_text("x")
    prepare(tmp_path)
    other = tmp_path / "của người dùng"
    other.mkdir(mode=0o755)
    other.chmod(0o755)
    prepare(tmp_path)
    assert other.stat().st_mode & 0o777 == 0o755, "not the app's"
    other.rmdir()
    for path in [tmp_path, *tmp_path.rglob("*")]:
        assert path.stat().st_mode & 0o777 == (0o700 if path.is_dir() else 0o600), path
    new = tmp_path / "new"
    new.write_text("x")
    assert new.stat().st_mode & 0o077 == 0


@pytest.mark.parametrize(("stored", "tail"), [
    ("/home/a/data/uploads/user-0/subject_1/x.pdf", "user-0/subject_1/x.pdf"),
    ("/srv/uploads/fd/uploads/user-0/x y.pdf", "user-0/x y.pdf"),
    ("C:\\Users\\a\\uploads\\user-0\\x.pdf", "user-0/x.pdf"),
    ("/a/uploads/user-0/a\\b.txt", "user-0/a\\b.txt"),
    ("3", None), ("/etc/passwd", None), ("/a/uploads/../../x", None), ("/a/uploads", None),
])
def test_the_part_of_a_path_that_moves(stored, tail):
    assert tail_of(stored) == tail
