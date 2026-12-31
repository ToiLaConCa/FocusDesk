"""CONTRACT C35, the backup: one file out, checked on the way in, exchanged by the next start."""

import hashlib
import io
import json
import re
import sqlite3
import time
import zipfile
from contextlib import closing
from pathlib import Path

import pytest
from desktop_app import data_of, server

NAME = "Bài giảng \"cuối\"? (1).txt"
TEXT = "Tim người có bốn ngăn. " * 40


@pytest.fixture
def home(tmp_path):
    return tmp_path / "du-lieu"


def fill(home: Path, call, name: str) -> None:
    """A person, a subject, a document with its file, a question and a key that must not leave the machine."""
    call("POST", "/api/desktop/name", {"name": name})
    file = data_of(home) / "uploads" / "user-0" / "subject_1" / f"ab12_{NAME}"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(TEXT + name)
    with closing(sqlite3.connect(data_of(home) / "moodlearn.db")) as conn, conn:
        conn.execute("INSERT INTO subjects (id, user_id, name) VALUES (1, 'user-0', 'Sinh')")
        conn.execute("INSERT INTO documents (id, user_id, subject_id, filename, stored_path, file_type) VALUES (1, 'user-0', 1, ?, ?, 'txt')", (NAME, str(file)))
        conn.execute("INSERT INTO jobs (id, user_id, subject_id, type, status, stored_path) VALUES ('a', 'user-0', 1, 'upload', 'done', ?)", (str(file),))
        conn.execute("INSERT INTO ai_config (user_id, encrypted_key) VALUES ('user-0', 'KHOA-BI-MAT')")


def name_in(home: Path) -> str:
    with closing(sqlite3.connect(data_of(home) / "moodlearn.db")) as conn:
        return conn.execute("SELECT username FROM users").fetchone()[0]


def rebuilt(backup: bytes, change=None, note=None, extra=()) -> bytes:
    """The same backup with something else inside, and a list that fits it."""
    with zipfile.ZipFile(io.BytesIO(backup)) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    told = json.loads(files.pop("focusdesk.json"))
    if change:
        change(files)
    told["files"] = {name: {"sha256": hashlib.sha256(content).hexdigest(), "size": len(content)} for name, content in files.items()}
    told.update(note or {})
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("focusdesk.json", json.dumps(told))
        for name, content in [*files.items(), *extra]:
            archive.writestr(name, content)
    return out.getvalue()


def with_sql(tmp_path: Path, *statements: str):
    def change(files):
        path = tmp_path / "sua.db"
        path.write_bytes(files["moodlearn.db"])
        with closing(sqlite3.connect(path)) as conn, conn:
            for statement in statements:
                conn.execute(statement)
        files["moodlearn.db"] = path.read_bytes()
    return change


def test_a_backup_goes_to_another_machine_and_back_in(home, tmp_path):
    other = tmp_path / "may-khac"
    with server(home) as call:
        fill(home, call, "Cá")
        code = call("POST", "/api/desktop/pin", {"pin": "1234"})[1]["recovery"]
        status, backup = call("GET", "/api/desktop/backup")
        assert status == 200
        for _ in range(100):  # Removed once it is sent.
            if not (left := list((home / "accounts/user-0/tmp").iterdir())):
                break
            time.sleep(0.05)
        assert not left
    with zipfile.ZipFile(io.BytesIO(backup)) as archive:
        assert archive.namelist() == ["moodlearn.db", "uploads/user-0/sao-luu/00000.txt", "focusdesk.json"]
        content = b"".join(archive.read(name) for name in archive.namelist())
    for hidden in (b"KHOA-BI-MAT", b"recovery", b"scrypt", code.replace("-", "").encode(), str(tmp_path).encode()):
        assert hidden not in content, hidden

    with server(other) as call:
        fill(other, call, "Người khác")
        call("POST", "/api/desktop/pin", {"pin": "98765"})
        routes = [(method.upper(), path) for path, methods in call("GET", "/openapi.json")[1]["paths"].items() for method in methods]
        assert call("POST", "/api/desktop/restore", backup) == (200, {"restart": True, "documents": 1, "questions": 0})
        assert call("GET", "/api/desktop")[1]["restart"] and call("GET", "/")[0] == 200
        from backend.app.pin_lock import OPEN_PATHS
        asked = [(method, re.sub(r"\{[^}]*\}", "1", path)) for method, path in routes if path not in OPEN_PATHS]
        assert len(asked) > 55 and ("POST", "/sync/push") in asked
        for method, path in asked:
            status, body = call(method, path, {})
            assert (status, body["code"]) == (423, "RESTART_NEEDED"), (method, path)
        assert name_in(other) == "Người khác", "nothing is exchanged while the app runs"
    with server(other) as call:
        state = call("GET", "/api/desktop")[1]
        assert (state["user"]["name"], state["pin"], state["digits"], state["restart"]) == ("Cá", "on", 5, False)
        assert call("POST", "/api/desktop/unlock", {"pin": "1234"})[0] == 403 and call("POST", "/api/desktop/unlock", {"pin": "98765"})[0] == 200
        assert [subject["name"] for subject in call("GET", "/api/subjects")[1]] == ["Sinh"]
        status, parts = call("POST", "/api/documents/1/parts", {})
        assert status != 409, f"the file of the document came along: {parts}"
    with closing(sqlite3.connect(data_of(other) / "moodlearn.db")) as conn:
        stored, shown = conn.execute("SELECT stored_path, filename FROM documents").fetchone()
        assert Path(stored).read_text() == TEXT + "Cá" and shown == NAME and Path(stored).is_relative_to(data_of(other))
    kept = list((other / "accounts/user-0/backups").glob("truoc-khi-nhap-*"))
    assert len(kept) == 1 and (kept[0] / "uploads/user-0/subject_1" / f"ab12_{NAME}").read_text() == TEXT + "Người khác"


@pytest.fixture(scope="module")
def one_backup(tmp_path_factory):
    home = tmp_path_factory.mktemp("nguon") / "du-lieu"
    with server(home) as call:
        fill(home, call, "Cá")
        return call("GET", "/api/desktop/backup")[1]


def test_what_is_not_a_good_backup_changes_nothing(home, tmp_path, one_backup):
    def drop_file(files):
        del files["moodlearn.db"]

    def break_database(files):
        files["moodlearn.db"] = files["moodlearn.db"][:4096 * 3] + b"\xff" * 4096 * 3 + files["moodlearn.db"][4096 * 6:]

    def not_a_database(files):
        files["moodlearn.db"] = b"hello" * 1000

    def lie(files):
        files["uploads/user-0/sao-luu/00000.txt"] += b"!"
    flipped = rebuilt(one_backup, lie, note={"files": json.loads(zipfile.ZipFile(io.BytesIO(one_backup)).read("focusdesk.json"))["files"]})
    sql = lambda *statements: rebuilt(one_backup, with_sql(tmp_path, *statements))  # noqa: E731
    bad = {
        "nothing": b"", "not a zip": b"x" * 5000, "cut off": one_backup[:len(one_backup) // 2], "a list that lies": flipped,
        "another zip": rebuilt(one_backup, note={"app": "Khac"}), "no database": rebuilt(one_backup, drop_file),
        "broken database": rebuilt(one_backup, break_database), "no sqlite": rebuilt(one_backup, not_a_database),
        "a note that is a list": rebuilt(one_backup, note={"files": []}), "a format that is text": rebuilt(one_backup, note={"format": "1"}),
        "not listed": rebuilt(one_backup, extra=[("uploads/user-0/sao-luu/00009.txt", b"x")]),
        "twice": rebuilt(one_backup, extra=[("uploads/user-0/sao-luu/00000.txt", b"x")]),
        "path outside": rebuilt(one_backup, lambda files: files.update({"../../../ra-ngoai.txt": b"x"})),
        "full path": rebuilt(one_backup, lambda files: files.update({str(tmp_path / "ra-ngoai.txt"): b"x"})),
        "other place": rebuilt(one_backup, lambda files: files.update({"pin.json": b"{}"})),
        "row that points outside": sql(f"UPDATE documents SET stored_path = '{tmp_path}/quan-trong.txt'"),
        "row that climbs": sql("UPDATE documents SET stored_path = 'uploads/user-0/sao-luu/../../../../pin.json'"),
        "job that points outside": sql("UPDATE jobs SET stored_path = '/etc/hostname'"),
        "someone with a password": sql("UPDATE users SET password_hash = '$argon2id$x'"),
        "two people": sql("INSERT INTO users (id, username, password_hash) VALUES ('b', 'b', 'desktop')"),
        "a trigger": sql("CREATE TRIGGER t AFTER INSERT ON questions BEGIN DELETE FROM documents; END"),
        "a missing table": sql("DROP TABLE questions"), "lost subject": sql("PRAGMA foreign_keys = OFF", "UPDATE documents SET subject_id = 99"),
    }
    (tmp_path / "quan-trong.txt").write_text("x")
    with server(home) as call:
        fill(home, call, "Đang dùng")
        for why, content in bad.items():
            status, body = call("POST", "/api/desktop/restore", content)
            assert (status, body["code"]) == (400, "BAD_BACKUP"), (why, body)
            assert "không đổi" in body["detail"]
        for content in (sql("INSERT INTO schema_version (version) VALUES (999)"), rebuilt(one_backup, note={"format": 2})):
            assert call("POST", "/api/desktop/restore", content)[1]["code"] == "BACKUP_NEWER"
        assert call("GET", "/api/subjects")[0] == 200
    account = home / "accounts/user-0"
    assert not (account / "nhap").exists() and not (account / "nhap.json").exists() and not (tmp_path / "ra-ngoai.txt").exists()
    with server(home):
        assert name_in(home) == "Đang dùng"


def test_a_zip_that_unpacks_to_far_more_than_it_says(home, one_backup, monkeypatch, tmp_path):
    """The size in the list of a zip is only a claim. The unpacking counts, so a bomb stops at its own claim."""
    big = rebuilt(one_backup, lambda files: files.update({"uploads/user-0/sao-luu/00001.txt": b"\0" * 5_000_000}))
    entry = big.index(b"PK\x01\x02", big.rindex(b"uploads/user-0/sao-luu/00001.txt") - 60)
    lying = bytearray(big)
    lying[entry + 24:entry + 28] = (10).to_bytes(4, "little")
    with server(home) as call:
        call("POST", "/api/desktop/name", {"name": "Cá"})
        assert call("POST", "/api/desktop/restore", bytes(lying))[1]["code"] == "BAD_BACKUP"


def test_a_backup_from_an_older_app_is_brought_up_to_date(home, tmp_path, one_backup):
    older = rebuilt(one_backup, with_sql(tmp_path, "DELETE FROM schema_version WHERE version = 17", "ALTER TABLE user_settings DROP COLUMN greeted_on"))
    with server(home) as call:
        call("POST", "/api/desktop/name", {"name": "Đang dùng"})
        status, body = call("POST", "/api/desktop/restore", older)
        assert (status, body.get("restart")) == (200, True), body
    with server(home) as call:
        assert call("GET", "/api/desktop")[1]["user"]["name"] == "Cá" and call("GET", "/api/subjects")[0] == 200
