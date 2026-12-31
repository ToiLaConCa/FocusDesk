"""The folder of the installed app: one folder per account, readable by its owner only (CONTRACT C35).

Runs before the database is opened, so nothing here may import the rest of the app. Each step can be cut off at any
moment: a rename is what makes it count, and the next start finishes it or begins again.
"""

import json
import os
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

ACCOUNT = "user-0"
DB_NAME = "moodlearn.db"
NO_PASSWORD = "desktop"  # The password hash of the one user: no password matches it.
ERASE = "xoa.json"
OLD_FILES = (DB_NAME, f"{DB_NAME}-wal", f"{DB_NAME}-shm", "uploads", "backups", ".secret")


def account_dir(root: Path) -> Path:
    return root / "accounts" / ACCOUNT


def pin_file(root: Path) -> Path:
    return account_dir(root) / "pin.json"


def prepare(root: Path) -> Path:
    """Brings the folder into the layout of today and returns the folder of the account."""
    os.umask(0o077)
    root.mkdir(parents=True, exist_ok=True)
    account = account_dir(root)
    try:
        finish_erase(root)
    except OSError as err:
        raise RuntimeError(f"Chưa xóa hết dữ liệu ở {root}. Hãy đóng các chương trình đang mở thư mục đó rồi mở lại FocusDesk.") from err
    _move_old_data(root, account)
    _finish_restore(account)
    shutil.rmtree(account / "tmp", ignore_errors=True)
    for folder in (account / "data" / "uploads", account / "backups", account / "tmp"):
        folder.mkdir(parents=True, exist_ok=True)
    if (account / "data" / DB_NAME).exists():
        relocate(account / "data" / DB_NAME, account / "data" / "uploads")  # The whole folder may come from elsewhere.
    _owner_only(root)
    return account


def sync(path: Path) -> None:
    """What was written is on the disk, not only in its cache. Windows cannot open a folder, and wants a file open for writing."""
    if path.is_dir() and os.name == "nt":
        return
    handle = os.open(path, os.O_RDWR if os.name == "nt" else os.O_RDONLY)
    try:
        os.fsync(handle)
    finally:
        os.close(handle)


def sync_tree(folder: Path) -> None:
    for path in folder.rglob("*"):
        sync(path)
    sync(folder)


def write_whole(path: Path, content: dict) -> None:
    """The file has the old content or the new one, never a part."""
    part = path.with_name(path.name + ".moi")
    part.write_text(json.dumps(content), encoding="utf-8")
    sync(part)
    part.replace(path)
    sync(path.parent)


def copy_database(source: Path, target: Path) -> None:
    """A copy with everything that was committed, also what is still in the -wal file. It is one closed file."""
    with closing(sqlite3.connect(source)) as old, closing(sqlite3.connect(target)) as new:
        old.backup(new)
        new.execute("PRAGMA journal_mode = DELETE")
    check_database(target)


def check_database(path: Path) -> None:
    with closing(sqlite3.connect(path)) as conn:
        if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise sqlite3.DatabaseError("integrity_check")


def tail_of(stored: str) -> str | None:
    """The part of a stored path below `uploads`, or None. The jobs table also keeps plain numbers in that column."""
    parts = (stored if "/" in stored else stored.replace("\\", "/")).split("/")  # On Linux a name may have a backslash.
    if "uploads" not in parts:
        return None
    tail = parts[len(parts) - 1 - parts[::-1].index("uploads") + 1:]
    return "/".join(tail) if tail and not {"", ".", ".."} & set(tail) else None


def relocate(database: Path, uploads: Path) -> None:
    """Points every document to its file below `uploads`.

    cleanup.py deletes files that no row points to: a move without this would lose the documents."""
    with closing(sqlite3.connect(database)) as conn, conn:
        for table in ("documents", "jobs"):
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone():
                continue
            rows = conn.execute(f"SELECT DISTINCT stored_path FROM {table} WHERE stored_path IS NOT NULL").fetchall()  # noqa: S608
            for (stored,) in rows:
                if (tail := tail_of(stored)) is None:
                    continue
                here = str(uploads.joinpath(*tail.split("/")))
                if here != stored:
                    conn.execute(f"UPDATE {table} SET stored_path = ? WHERE stored_path = ?", (here, stored))  # noqa: S608


def size_of(folder: Path) -> int:
    return sum(path.stat().st_size for path in folder.rglob("*") if path.is_file())


def _move_old_data(root: Path, account: Path) -> None:
    """Until 26/12/2026 the data lay in the folder itself."""
    if (root / DB_NAME).exists() and not account.exists():
        _refuse_passwords(root / DB_NAME)
        new = root / "accounts" / ".dang-chuyen"
        shutil.rmtree(new, ignore_errors=True)
        try:
            uploads = root / "uploads"
            needed = (root / DB_NAME).stat().st_size + (size_of(uploads) if uploads.exists() else 0)
            if shutil.disk_usage(root).free < needed * 1.2 + 20_000_000:
                raise OSError("not enough space")
            (new / "data").mkdir(parents=True)
            copy_database(root / DB_NAME, new / "data" / DB_NAME)
            if uploads.exists():
                shutil.copytree(uploads, new / "data" / "uploads")
            if (root / ".secret").exists():
                shutil.copy2(root / ".secret", new / "data" / ".secret")
            relocate(new / "data" / DB_NAME, account / "data" / "uploads")
            sync_tree(new)
        except (OSError, sqlite3.Error, shutil.Error) as err:
            shutil.rmtree(new, ignore_errors=True)
            raise RuntimeError("Chưa chuyển được dữ liệu sang chỗ mới (có thể ổ đĩa gần đầy). Dữ liệu cũ còn nguyên, hãy dọn ổ đĩa rồi mở lại.") from err
        new.rename(account)
        sync(account.parent)
    left = [root / name for name in OLD_FILES if (root / name).exists()]
    if left and account.exists():
        number = 1
        while any((_kept(root, number) / path.name).exists() for path in left):
            number += 1
        _kept(root, number).mkdir(exist_ok=True)
        for path in left:
            path.rename(_kept(root, number) / path.name)


def _kept(root: Path, number: int) -> Path:
    return root / ("truoc-khi-chuyen" if number == 1 else f"truoc-khi-chuyen-{number}")


def _refuse_passwords(database: Path) -> None:
    with closing(sqlite3.connect(database)) as conn:
        try:
            other = conn.execute("SELECT 1 FROM users WHERE password_hash != ?", (NO_PASSWORD,)).fetchone()
        except sqlite3.OperationalError:  # An empty file: there is no table yet.
            return
    if other:
        raise RuntimeError("Dữ liệu này thuộc về một tài khoản có mật khẩu. Từ chối khởi động.")


def announce_restore(account: Path, keep: str) -> None:
    """The backup in `nhap/` is complete and checked: the next start puts it in place."""
    sync_tree(account / "nhap")
    write_whole(account / "nhap.json", {"keep": keep})


def _finish_restore(account: Path) -> None:
    note, staged, data = account / "nhap.json", account / "nhap", account / "data"
    if not note.exists():
        shutil.rmtree(staged, ignore_errors=True)  # An import that was cut off before it was complete.
        return
    kept = account / "backups" / json.loads(note.read_text(encoding="utf-8"))["keep"]
    if staged.exists():
        if data.exists():
            kept.parent.mkdir(parents=True, exist_ok=True)
            data.rename(kept)
        staged.rename(data)
        sync(account)
    note.unlink()


def announce_erase(root: Path) -> None:
    """Everything the app keeps here goes away when it closes, or at the next start if that was cut off."""
    write_whole(root / ERASE, {})


def finish_erase(root: Path) -> None:
    """Only what the app made: someone may have chosen a folder with other things in it. The note goes last."""
    if not (root / ERASE).exists():
        return
    for own in list(root.iterdir()):
        if own.name in ("accounts", "webview", *OLD_FILES) or own.name.startswith("truoc-khi-chuyen"):
            if own.is_dir() and not own.is_symlink():
                shutil.rmtree(own)
            else:
                own.unlink()
    for log in (root / "logs").glob("*"):
        log.write_bytes(b"")  # The launcher has it open: Windows would not let it be deleted.
    (root / ERASE).unlink()
    sync(root)


def _owner_only(root: Path) -> None:
    if os.name == "nt":  # %LOCALAPPDATA% belongs to its user alone already.
        return
    root.chmod(0o700)
    for own in root.iterdir():  # Only what the app made: someone may have chosen a folder with other things in it.
        if own.name in ("accounts", "logs", ".focusdesk-desktop") or own.name.startswith(("truoc-khi-chuyen", "dang_chay.")):
            for path in (own, *own.rglob("*")):
                if not path.is_symlink():
                    path.chmod(0o700 if path.is_dir() else 0o600)
