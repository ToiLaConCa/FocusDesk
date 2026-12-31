"""The PIN of the installed app (CONTRACT C35). It locks the app, it does not encrypt the files.

The file keeps salted scrypt hashes and the number of wrong tries. That the app is open is known to this process only.
"""

import hashlib
import hmac
import json
import math
import re
import secrets
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from fastapi.responses import JSONResponse

from .desktop_home import write_whole

FREE_TRIES = 5
WAITS = (30, 60, 300, 900, 3600)  # seconds after the fifth wrong try, the sixth, ...
NO_TRIES = {"fails": 0, "until": 0, "wait": 0}
COST = {"n": 2**15, "r": 8, "p": 1}
LETTERS = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # without I, L, O, U
LOOKALIKES = str.maketrans("OIL", "011")

# What the window needs to show the lock. Everything else is refused while locked, also what is added later.
OPEN_PATHS = {"/", "/manifest.json", "/sw.js", "/icon.svg", "/api/health", "/api/desktop", "/api/desktop/unlock", "/api/desktop/recover"}
OPEN_FOLDERS = ("/css/", "/js/", "/fonts/", "/assets/")


class PinError(HTTPException):
    def __init__(self, status: int, code: str, detail: str, **more: Any):
        super().__init__(status_code=status, detail=detail)
        self.body = {"detail": detail, "code": code, **more}


def _hash(secret: str) -> dict[str, Any]:
    salt = secrets.token_bytes(16)
    return {"salt": salt.hex(), "hash": _derive(secret, salt, COST), **COST}


def _derive(secret: str, salt: bytes, cost: dict[str, int]) -> str:
    n, r, p = cost["n"], cost["r"], cost["p"]
    # Python allows 32 MB unless told otherwise, and these numbers need a little more than that.
    return hashlib.scrypt(secret.encode(), salt=salt, n=n, r=r, p=p, maxmem=256 * n * r, dklen=32).hex()


def _matches(secret: str, stored: dict[str, Any]) -> bool:
    return hmac.compare_digest(_derive(secret, bytes.fromhex(stored["salt"]), stored), stored["hash"])


def _checked_pin(pin: str) -> str:
    if not re.fullmatch(r"[0-9]{4,5}", pin):
        raise PinError(422, "PIN_FORMAT", "Mã PIN gồm 4 hoặc 5 chữ số.")
    return pin


def _plain(code: str) -> str:
    return re.sub(r"[\s-]", "", code).upper().translate(LOOKALIKES)


def _new_code() -> str:
    return "".join(secrets.choice(LETTERS) for _ in range(16))


def _shown(code: str) -> str:
    return "-".join(code[i:i + 4] for i in range(0, 16, 4))


class PinLock:
    def __init__(self, file: Path):
        self._file = file
        self._busy = threading.RLock()  # Two tries at once would both be counted as one.
        self._open = False
        self._quiet_until = {"pin": 0.0, "code": 0.0}  # time.monotonic(): a clock set forward does not end a wait of this process
        self.restart_needed = False
        self._damaged = False
        self._data: dict[str, Any] = {}
        if file.exists():
            try:
                self._data = json.loads(file.read_text(encoding="utf-8"))
                self._damaged = not (isinstance(self._data, dict) and {"pin", "recovery", "tries"} <= self._data.keys())
            except (OSError, ValueError):
                self._damaged = True

    @property
    def locked(self) -> bool:
        return self._damaged or bool(self._data.get("pin") and not self._open)

    def state(self) -> dict[str, Any]:
        with self._busy:
            pin = "damaged" if self._damaged else "on" if self._data.get("pin") else "off" if self._data else "new"
            return {"pin": pin, "digits": self._data.get("digits") if pin == "on" else None, "locked": self.locked,
                    "wait": self._wait("pin") if pin == "on" else 0, "restart": self.restart_needed}

    def _save(self, **changes: Any) -> None:
        data = {"pin": None, "digits": None, "recovery": None, "tries": {"pin": NO_TRIES, "code": NO_TRIES}, **self._data, **changes}
        try:
            write_whole(self._file, data)
        except OSError as err:  # A try that cannot be counted is not looked at.
            raise PinError(507, "NO_SPACE", "Không ghi được vào ổ đĩa, có thể ổ đĩa đã đầy. Hãy dọn bớt rồi thử lại.") from err
        self._data = data

    def _count(self, what: str, **numbers: Any) -> None:
        self._save(tries={**self._data["tries"], what: {**self._data["tries"][what], **numbers}})

    def _wait(self, what: str) -> int:
        tries = self._data["tries"][what]
        left = tries["until"] - time.time()
        if left > tries["wait"]:  # The clock was set back: one more turn, not for ever.
            self._count(what, until=time.time() + tries["wait"])
            left = tries["wait"]
        return max(0, math.ceil(max(left, self._quiet_until[what] - time.monotonic())))

    def _try(self, what: str, right: Callable[[], bool]) -> None:
        """Counts the try on the disk before it looks: ending the app does not take it back.

        PIN and recovery code are counted apart: whoever has to wait because they forgot the PIN is the one who needs the code."""
        if self._damaged:
            raise PinError(423, "PIN_DAMAGED", "Không đọc được file khoá. Hãy đóng app rồi chạy lệnh đặt lại PIN trên máy này.")
        if not self._data.get("pin"):
            raise PinError(409, "PIN_OFF", "Chưa đặt mã PIN.")
        if wait := self._wait(what):
            raise PinError(429, "PIN_WAIT", "Sai nhiều lần. Hãy chờ rồi thử lại.", wait=wait)
        fails = self._data["tries"][what]["fails"] + 1
        wait = WAITS[min(fails - FREE_TRIES, len(WAITS) - 1)] if fails >= FREE_TRIES else 0
        self._count(what, fails=fails, wait=wait, until=time.time() + wait if wait else 0)
        self._quiet_until[what] = time.monotonic() + wait
        if not right():
            raise PinError(403, "PIN_WRONG", "Mã chưa đúng.", left=max(0, FREE_TRIES - fails), wait=wait)
        self._count(what, **NO_TRIES)
        self._quiet_until[what] = 0.0

    def _try_pin(self, pin: str) -> None:
        self._try("pin", lambda: _matches(pin, self._data["pin"]))

    def unlock(self, pin: str) -> None:
        with self._busy:
            self._try_pin(pin)
            self._open = True

    def close(self) -> None:
        with self._busy:
            if not self._data.get("pin"):
                raise PinError(409, "PIN_OFF", "Chưa đặt mã PIN.")
            self._open = False

    def set_pin(self, pin: str, old: str | None) -> str | None:
        """Returns the recovery code when the PIN is turned on, None when it is changed."""
        with self._busy:
            _checked_pin(pin)
            if self._data.get("pin"):
                self._try_pin(old or "")
                self._save(pin=_hash(pin), digits=len(pin))
                return None
            return self._turn_on(pin)

    def _turn_on(self, pin: str) -> str:
        code = _new_code()
        self._save(pin=_hash(pin), digits=len(pin), recovery=_hash(code), tries={"pin": NO_TRIES, "code": NO_TRIES})
        self._quiet_until = {"pin": 0.0, "code": 0.0}
        self._open = True
        return _shown(code)

    def skip(self) -> None:
        with self._busy:
            if self._data or self._damaged:
                raise PinError(409, "PIN_CHOSEN", "Đã chọn rồi. Đổi trong Cài đặt.")
            self._save()

    def check(self, pin: str) -> None:
        """For what cannot be undone. Without a PIN there is nothing to ask for."""
        with self._busy:
            if self._data.get("pin"):
                self._try_pin(pin)

    def turn_off(self, pin: str) -> None:
        with self._busy:
            self._try_pin(pin)
            self._save(pin=None, digits=None, recovery=None)

    def recover(self, code: str, pin: str | None) -> str | None:
        """Without a new PIN it only tells whether the code is right."""
        with self._busy:
            if pin is not None:
                _checked_pin(pin)
            self._try("code", lambda: _matches(_plain(code), self._data["recovery"]))
            return None if pin is None else self._turn_on(pin)


class PinGuard:
    """Stands in front of every route. While locked it lets through a short list and refuses the rest."""

    def __init__(self, app: Any, lock: PinLock):
        self.app, self.lock = app, lock

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] in ("http", "websocket"):
            path = scope["path"]
            shut = self.lock.restart_needed  # Whatever is stored now would be put aside with the old data.
            if (shut or self.lock.locked) and path not in OPEN_PATHS and not path.startswith(OPEN_FOLDERS):
                if scope["type"] == "websocket":
                    return await send({"type": "websocket.close", "code": 1008})
                body = {"code": "RESTART_NEEDED", "detail": "Hãy đóng app rồi mở lại."} if shut else {
                    "code": "LOCKED", "detail": "App đang khoá. Hãy nhập mã PIN."}
                return await JSONResponse(body, status_code=423)(scope, receive, send)
        await self.app(scope, receive, send)
