"""The installed app: one person on one machine, known by a name and without a login (CONTRACT C31).

Loaded only with FOCUSDESK_DESKTOP=1. The launcher keeps every other program out: a random port on 127.0.0.1 and a
random cookie for its own window. The PIN (pin_lock.py, CONTRACT C35) keeps other people at this machine out.
"""

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import unicodedata
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator
from starlette.background import BackgroundTask

from . import clock, config, desktop_backup
from .auth import NO_PASSWORD, desktop_user
from .database import db_session
from .desktop_home import announce_erase
from .pin_lock import PinError, PinLock

VERSION = "1.0.0"  # for the installers; the public numbering starts here, after the private builds up to 1.2.1
VERSION_NAME = "Beta 1.0.0"  # what people read
SOURCE_URL = "https://github.com/ToiLaConCa/FocusDesk"
LICENCES = config.BASE_DIR / "backend" / "qgen" / "GIAY_PHEP"

router = APIRouter(prefix="/api/desktop", tags=["desktop"])
lock = PinLock(config.ACCOUNT_DIR / "pin.json")
_restoring = threading.Lock()


class Name(BaseModel):
    name: str = Field(max_length=200)

    @field_validator("name")
    @classmethod
    def plain(cls, value: str) -> str:
        name = " ".join(unicodedata.normalize("NFC", value).split(" ")).strip()
        if not 1 <= len(name) <= 40 or any(unicodedata.category(ch) in ("Cc", "Cf", "Zl", "Zp") for ch in name):
            raise ValueError("Tên cần có từ 1 đến 40 ký tự.")
        return name


class Pin(BaseModel):
    pin: str = Field(max_length=64)


class NewPin(Pin):
    old: str | None = Field(None, max_length=64)


class Recovery(BaseModel):
    code: str = Field(max_length=64)
    pin: str | None = Field(None, max_length=64)


def refuse_accounts() -> None:
    """A second look, now into the database itself: see config._check_desktop_dir."""
    with db_session() as conn:
        if conn.execute("SELECT 1 FROM users WHERE password_hash != ?", (NO_PASSWORD,)).fetchone():
            raise RuntimeError("Dữ liệu này thuộc về một tài khoản có mật khẩu. Từ chối khởi động.")


def _shown(user: dict[str, Any] | None) -> dict[str, Any]:
    return {"desktop": True, "user": user and {"id": user["id"], "name": user["username"]}, **lock.state(), "reset_command": reset_command()}


def reset_command() -> str:
    """For whoever forgot PIN and code: this program is on no PATH, so the line has its real place."""
    if os.getenv("FOCUSDESK_STORE", "").strip() == "1":
        return "focusdesk.exe --dat-lai-pin"
    start = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, str(config.BASE_DIR / "packaging/app/khoi_dong.py")]
    return (subprocess.list2cmdline if os.name == "nt" else shlex.join)([*start, "--dat-lai-pin"])


@router.get("")
def get_desktop() -> dict[str, Any]:
    return _shown(desktop_user())


@router.get("/about")
def get_about() -> dict[str, Any]:
    """Where the word lists come from, first in plain words, then the full licences. The licence of the app itself stands before them."""
    files = [config.BASE_DIR / "LICENSE", config.BASE_DIR / "NOTICE", *sorted(LICENCES.glob("*.txt"), key=lambda path: (path.name != "NGUON.txt", path.name))]
    return {"name": "FocusDesk", "version": VERSION, "version_name": VERSION_NAME, "data_dir": str(config.DESKTOP_ROOT),
            "source_url": SOURCE_URL, "privacy": (config.BASE_DIR / "PRIVACY.md").read_text(encoding="utf-8"),
            "licences": [{"name": path.stem, "text": path.read_text(encoding="utf-8")} for path in files]}


@router.post("/name")
def set_name(payload: Name) -> dict[str, Any]:
    """Makes the one user, or gives them another name."""
    with db_session(mode="immediate") as conn:
        conn.execute(
            """INSERT INTO users (id, username, password_hash) VALUES (?, ?, ?)
               ON CONFLICT (id) DO UPDATE SET username = excluded.username""",
            (config.DEFAULT_USER_ID, payload.name, NO_PASSWORD),
        )
    return _shown(desktop_user())


@router.post("/pin")
def set_pin(payload: NewPin) -> dict[str, Any]:
    return {"recovery": lock.set_pin(payload.pin, payload.old)}


@router.post("/pin/skip")
def skip_pin() -> dict[str, Any]:
    lock.skip()
    return lock.state()


@router.post("/pin/off")
def turn_pin_off(payload: Pin) -> dict[str, Any]:
    lock.turn_off(payload.pin)
    return lock.state()


@router.post("/unlock")
def unlock(payload: Pin) -> dict[str, Any]:
    lock.unlock(payload.pin)
    return _shown(desktop_user())


@router.post("/lock")
def lock_again() -> dict[str, Any]:
    lock.close()
    return lock.state()


@router.post("/recover")
def recover(payload: Recovery) -> dict[str, Any]:
    return {"recovery": lock.recover(payload.code, payload.pin)}


@router.get("/backup")
def get_backup() -> FileResponse:
    try:
        made = desktop_backup.make_backup()
    except OSError as err:
        raise PinError(507, "NO_SPACE", "Không ghi được vào ổ đĩa, có thể ổ đĩa đã đầy.") from err
    return FileResponse(made, media_type="application/zip", filename=f"FocusDesk-sao-luu-{clock.today_str()}.zip",
                        background=BackgroundTask(shutil.rmtree, made.parent, ignore_errors=True))


@router.post("/restore")
async def restore(request: Request) -> dict[str, Any]:
    """The body is the file itself: a form would be kept in memory or copied once more."""
    if not _restoring.acquire(blocking=False):
        raise PinError(409, "RESTORE_RUNNING", "Đang nhập một bản sao lưu.")
    work = None
    try:
        work = Path(tempfile.mkdtemp(prefix="nhan-"))
        received = 0
        with (work / "nhan.zip").open("wb") as target:
            async for block in request.stream():
                received += len(block)
                if received > desktop_backup.MAX_BYTES:
                    raise PinError(413, "BAD_BACKUP", "File quá lớn. Dữ liệu đang có không đổi.")
                await run_in_threadpool(target.write, block)
        counts = await run_in_threadpool(desktop_backup.prepare_restore, work / "nhan.zip")
        lock.restart_needed = True
        return {"restart": True, **counts}
    except OSError as err:
        raise PinError(507, "NO_SPACE", "Không ghi được vào ổ đĩa, có thể ổ đĩa đã đầy. Dữ liệu đang có không đổi.") from err
    finally:
        if work:
            shutil.rmtree(work, ignore_errors=True)
        _restoring.release()


class Erase(BaseModel):
    pin: str = Field("", max_length=64)


@router.post("/erase")
def erase(payload: Erase) -> dict[str, Any]:
    """Files in use cannot be deleted everywhere: from here on everything is refused, and closing the app deletes them."""
    if not _restoring.acquire(blocking=False):
        raise PinError(409, "RESTORE_RUNNING", "Đang nhập một bản sao lưu.")
    try:
        lock.check(payload.pin)
        announce_erase(config.DESKTOP_ROOT)
        lock.restart_needed = True
        return {"restart": True}
    except OSError as err:
        raise PinError(507, "NO_SPACE", "Không ghi được vào ổ đĩa. Chưa xóa gì.") from err
    finally:
        _restoring.release()


def _sound() -> dict[str, Any] | None:
    """The film plays before the settings may be asked for, and whoever turned the sound off hears nothing."""
    with db_session() as conn:
        row = conn.execute("SELECT sound_on, sound_volume, music_on, music_volume FROM user_settings WHERE user_id = ?",
                           (config.DEFAULT_USER_ID,)).fetchone()
    return dict(row) if row else None


def page(html: str) -> str:
    """index.html that knows from the start who sits there and whether it is locked. Dark until the film or the app is drawn (style.css)."""
    def script(name: str, content: Any) -> str:
        text = json.dumps(content, ensure_ascii=False).replace("<", "\\u003c")
        return f'\n  <script type="application/json" id="{name}">{text}</script>'

    return html.replace("<html ", '<html data-desktop class="starting" ', 1).replace(
        "<head>", "<head>" + script("desktopUser", _shown(desktop_user())["user"]) + script("desktopLock", {**lock.state(), "reset_command": reset_command(), "sound": _sound()}), 1)
