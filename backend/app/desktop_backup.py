"""One file with everything of the account, and the way back (CONTRACT C35).

An import only gets ready here. The data in use is exchanged by the next start (desktop_home), so an answer that is being
stored meanwhile cannot end up half in one database and half in the other.
"""

import hashlib
import json
import re
import shutil
import sqlite3
import tempfile
import zipfile
import zlib
from contextlib import closing
from pathlib import Path
from typing import Any, BinaryIO

from . import clock, config, database
from .desktop_home import ACCOUNT, DB_NAME, NO_PASSWORD, announce_restore, check_database, copy_database, relocate
from .pin_lock import PinError

NOTE = "focusdesk.json"
FORMAT = 1
MAX_FILES = 20_000
MAX_NOTE = 20_000_000
MAX_BYTES = 4 * 1024**3
STORED = re.compile(rf"uploads/{ACCOUNT}/sao-luu/[0-9]{{5,}}(\.[a-z0-9]{{1,8}})?")  # The only names make_backup gives.


def _bad(why: str) -> PinError:
    return PinError(400, "BAD_BACKUP", f"Không dùng được file này: {why}. Dữ liệu đang có không đổi.")


def _stored_paths(database_file: Path) -> tuple[set[str], set[str]]:
    """The paths of the documents, and those of the jobs, where a plain number is no path."""
    with closing(sqlite3.connect(database_file)) as conn:
        documents, jobs = ({row[0] for row in conn.execute(f"SELECT stored_path FROM {table} WHERE stored_path IS NOT NULL")}  # noqa: S608
                           for table in ("documents", "jobs"))
    return documents, {path for path in jobs if not str(path).isdigit()}


def _ending(path: str) -> str:
    ending = Path(path).suffix.lower()
    return ending if re.fullmatch(r"\.[a-z0-9]{1,8}", ending) else ""


def _copy(source: BinaryIO, target: BinaryIO, left: int) -> tuple[str, int]:
    digest, size = hashlib.sha256(), 0
    while block := source.read(1024 * 1024):
        size += len(block)
        if size > left:
            raise _bad("nội dung lớn hơn mức cho phép")
        digest.update(block)
        target.write(block)
    return digest.hexdigest(), size


def make_backup() -> Path:
    """Returns a new .zip, alone in a folder for temporary files."""
    work = Path(tempfile.mkdtemp(prefix="xuat-"))
    try:
        return _make_backup(work)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise


def _make_backup(work: Path) -> Path:
    copy = work / DB_NAME
    copy_database(config.DB_PATH, copy)
    documents, jobs = _stored_paths(copy)
    # Names as people give them (accents, "?", 200 letters) do not fit on every machine. The rows keep them in `filename`.
    names = {path: f"uploads/{ACCOUNT}/sao-luu/{number:05d}{_ending(path)}" for number, path in enumerate(sorted(documents | jobs))}
    with closing(sqlite3.connect(copy, isolation_level=None)) as conn:
        for path, name in names.items():
            for table in ("documents", "jobs"):
                conn.execute(f"UPDATE {table} SET stored_path = ? WHERE stored_path = ?", (name, path))  # noqa: S608
        conn.execute("UPDATE ai_config SET encrypted_key = NULL")
        conn.execute("DELETE FROM auth_tokens")
        conn.execute("VACUUM")  # What was deleted is not left between the pages.
    files: dict[str, dict[str, Any]] = {}
    result = work / "sao-luu.zip"
    with zipfile.ZipFile(result, "w", zipfile.ZIP_DEFLATED) as archive:
        sources = {DB_NAME: copy}
        for path, name in names.items():
            if (file := Path(path)).is_file() and file.resolve().is_relative_to(config.UPLOAD_DIR.resolve()):
                sources[name] = file
        for name, source in sources.items():
            with source.open("rb") as reader, archive.open(name, "w", force_zip64=True) as writer:
                digest, size = _copy(reader, writer, MAX_BYTES)
            files[name] = {"sha256": digest, "size": size}
        archive.writestr(NOTE, json.dumps({"app": "FocusDesk", "format": FORMAT, "made": clock.now().isoformat(timespec="seconds"), "files": files}))
    copy.unlink()
    return result


def prepare_restore(archive_file: Path) -> dict[str, Any]:
    """Checks the file and lays its content ready for the next start. Raises PinError and changes nothing otherwise."""
    staged = config.ACCOUNT_DIR / "nhap"
    shutil.rmtree(staged, ignore_errors=True)
    try:
        staged.mkdir()
        try:
            _unpack(archive_file, staged)
            counts = _check(staged)
        except (zipfile.BadZipFile, zlib.error, sqlite3.Error, ValueError, LookupError, TypeError, AttributeError, RuntimeError, EOFError) as err:
            raise _bad("file hỏng hoặc không phải bản sao lưu của FocusDesk") from err
        announce_restore(config.ACCOUNT_DIR, f"truoc-khi-nhap-{clock.now():%Y%m%d-%H%M%S}")
    except BaseException:
        (config.ACCOUNT_DIR / "nhap.json").unlink(missing_ok=True)
        shutil.rmtree(staged, ignore_errors=True)
        raise
    return counts


def _unpack(archive_file: Path, staged: Path) -> None:
    with zipfile.ZipFile(archive_file) as archive:
        entries = {info.filename: info for info in archive.infolist()}
        odd = any(info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) for info in entries.values())
        if odd or len(entries) != len(archive.infolist()) or len(entries) > MAX_FILES:
            raise _bad("danh sách file bên trong không đúng")
        if NOTE not in entries or DB_NAME not in entries or entries[NOTE].file_size > MAX_NOTE:
            raise _bad("đây không phải bản sao lưu của FocusDesk")
        with archive.open(NOTE) as reader:
            note = json.loads(reader.read(MAX_NOTE + 1)[:MAX_NOTE])
        if note["app"] != "FocusDesk" or type(note["format"]) is not int:
            raise _bad("đây không phải bản sao lưu của FocusDesk")
        if note["format"] > FORMAT:
            raise PinError(409, "BACKUP_NEWER", "Bản sao lưu này của một bản FocusDesk mới hơn. Hãy cập nhật app trước. Dữ liệu đang có không đổi.")
        names = set(entries) - {NOTE}
        if names != set(note["files"]) or any(name != DB_NAME and not STORED.fullmatch(name) for name in names):
            raise _bad("danh sách file bên trong không đúng")
        needed = sum(entries[name].file_size for name in names)
        if needed > MAX_BYTES:
            raise _bad("nội dung lớn hơn mức cho phép")
        if shutil.disk_usage(staged).free < needed * 1.2 + 50_000_000:
            raise PinError(507, "NO_SPACE", "Ổ đĩa không đủ chỗ để nhập. Dữ liệu đang có không đổi.")
        left = needed  # The sizes in the list are only what the file says: count what really comes out.
        for name in sorted(names):
            target = staged.joinpath(*name.split("/"))
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(name) as reader, target.open("xb") as writer:
                digest, size = _copy(reader, writer, left)
            left -= size
            if (digest, size) != (note["files"][name]["sha256"], note["files"][name]["size"]):
                raise _bad("nội dung không khớp với danh sách bên trong")


def _columns(database_file: Path) -> dict[str, set[str]]:
    with closing(sqlite3.connect(database_file)) as conn:
        tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        return {table: {row[1] for row in conn.execute("SELECT * FROM pragma_table_info(?)", (table,))} for table in tables}


def _check(staged: Path) -> dict[str, Any]:
    file = staged / DB_NAME
    check_database(file)
    with closing(sqlite3.connect(file)) as conn:
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type NOT IN ('table', 'index')").fetchone():
            raise _bad("database có phần lạ")
        version = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0]
        if not version or conn.execute("SELECT id, password_hash FROM users").fetchall() != [(ACCOUNT, NO_PASSWORD)]:
            raise _bad("đây không phải dữ liệu của app cài trên máy")
    if version > max(number for number, _, _ in database.MIGRATIONS):
        raise PinError(409, "BACKUP_NEWER", "Bản sao lưu này của một bản FocusDesk mới hơn. Hãy cập nhật app trước. Dữ liệu đang có không đổi.")
    database.init_db(file)
    with tempfile.TemporaryDirectory(prefix="moi-", ignore_cleanup_errors=True) as fresh:
        database.init_db(Path(fresh) / DB_NAME)
        needed = _columns(Path(fresh) / DB_NAME)
    found = _columns(file)
    if any(not columns <= found.get(table, set()) for table, columns in needed.items()):
        raise _bad("database thiếu bảng hoặc cột")
    documents, jobs = _stored_paths(file)
    # The app opens and deletes what these paths name: none of them may lead out of its folder.
    if any(not STORED.fullmatch(str(path)) for path in documents | jobs):
        raise _bad("có đường dẫn tài liệu lạ")
    relocate(file, config.DATA_DIR / "uploads")
    with closing(sqlite3.connect(file)) as conn:
        if conn.execute("PRAGMA foreign_key_check").fetchone():
            raise _bad("database thiếu dữ liệu liên quan")
        counts = {name: conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0] for name in ("documents", "questions")}  # noqa: S608
    (staged / "uploads").mkdir(exist_ok=True)
    return counts
