"""CONTRACT C35, the PIN: the server refuses, not the page."""

import json
import os
import re
import shlex
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import pytest
from desktop_app import data_of, server
from starlette.testclient import TestClient

from backend.app import desktop_home, pin_lock
from backend.app.pin_lock import OPEN_FOLDERS, OPEN_PATHS, PinError, PinGuard, PinLock

FREE_API = {"/api/health", "/api/desktop", "/api/desktop/unlock", "/api/desktop/recover"}


@pytest.fixture
def home(tmp_path):
    return tmp_path / "du-lieu"


@pytest.fixture
def clock(monkeypatch):
    """The time on the wall and the time since the machine started, moved by hand."""
    class Clock:
        wall, since = 1_800_000_000.0, 5_000.0

        def go(self, seconds):
            self.wall += seconds
            self.since += seconds
    made = Clock()
    monkeypatch.setattr(pin_lock.time, "time", lambda: made.wall)
    monkeypatch.setattr(pin_lock.time, "monotonic", lambda: made.since)
    monkeypatch.setattr(pin_lock, "COST", {"n": 1024, "r": 8, "p": 1})
    return made


def _code(error) -> tuple:
    body = error.value.body
    return body["code"], body.get("left"), body.get("wait")


def _wrong(lock, pin="0000"):
    with pytest.raises(PinError) as error:
        lock.unlock(pin)
    return _code(error)


def test_every_route_is_refused_while_locked(home):
    """Asks for all routes the app has, so one that is added later is in here too."""
    with server(home) as call:
        call("POST", "/api/desktop/name", {"name": "Cá"})
        assert call("GET", "/api/desktop")[1]["pin"] == "new" and call("GET", "/api/subjects")[0] == 200
        status, body = call("POST", "/api/desktop/pin", {"pin": "1234"})
        assert status == 200 and re.fullmatch(r"([0-9A-HJKMNP-TV-Z]{4}-){3}[0-9A-HJKMNP-TV-Z]{4}", body["recovery"])
        assert call("GET", "/api/subjects")[0] == 200, "whoever sets the PIN is not thrown out"
        schema = call("GET", "/openapi.json")[1]["paths"]
        asked = [(method.upper(), re.sub(r"\{[^}]*\}", "1", path)) for path, methods in schema.items() for method in methods]
    with server(home) as call:
        state = call("GET", "/api/desktop")[1]
        assert (state["pin"], state["digits"], state["locked"], state["wait"], state["user"]["name"]) == ("on", 4, True, 0, "Cá")
        shut = [(method, path) for method, path in asked if path not in OPEN_PATHS]
        assert len(shut) > 55 and {path for _, path in asked} & OPEN_PATHS == (FREE_API | {"/", "/manifest.json", "/sw.js", "/icon.svg"})
        for method, path in [*shut, ("GET", "/openapi.json"), ("GET", "/docs"), ("GET", "/api//subjects"), ("GET", "/api/subjects/"), ("GET", "/x")]:
            status, body = call(method, path, {})
            assert (status, body["code"]) == (423, "LOCKED"), (method, path)
        page = call("GET", "/")[1].decode()
        assert '"locked": true' in re.search(r'id="desktopLock">(.*?)</script>', page)[1]
        needed = re.findall(r'"(/[^"]*)"', re.search(r"ASSETS = \[(.*?)\]", call("GET", "/sw.js")[1].decode(), re.S)[1])
        assert len(needed) > 40 and not [path for path in needed if call("GET", path)[0] != 200], "the lock screen has all its files"
        assert call("POST", "/api/desktop/unlock", {"pin": "1234"})[0] == 200
        assert call("GET", "/api/subjects") == (200, [])


def test_the_guard_does_not_know_any_api_by_name():
    """A route nobody told it about, and a socket."""
    from fastapi import FastAPI, WebSocket

    class Shut:
        locked, restart_needed = True, False
    app = FastAPI()

    @app.get("/api/added-later")
    def later():
        return "secret"

    @app.websocket("/api/live")
    async def live(ws: WebSocket):
        await ws.accept()
        await ws.send_text("secret")
    app.add_middleware(PinGuard, lock=Shut())
    client = TestClient(app)
    assert client.get("/api/added-later").status_code == 423
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/api/live"):
        pass
    assert not [path for path in (*OPEN_PATHS, *OPEN_FOLDERS) if path.startswith("/api/") and path not in FREE_API]


def test_waiting_gets_longer_and_starting_again_does_not_help(tmp_path, clock):
    file = tmp_path / "pin.json"
    PinLock(file).set_pin("12345", None)
    assert [_wrong(PinLock(file)) for _ in range(5)] == [("PIN_WRONG", left, 30 if left == 0 else 0) for left in (4, 3, 2, 1, 0)]
    lock = PinLock(file)
    assert _wrong(lock, "12345") == ("PIN_WAIT", None, 30), "also the right PIN has to wait"
    for wait in (60, 300, 900, 3600, 3600):
        clock.go(lock.state()["wait"] - 1)
        assert _wrong(lock)[0] == "PIN_WAIT"
        clock.go(1)
        lock = PinLock(file)
        assert _wrong(lock) == ("PIN_WRONG", 0, wait)
    clock.go(3600)
    lock.unlock("12345")
    assert not lock.locked and lock.state()["wait"] == 0
    assert _wrong(PinLock(file)) == ("PIN_WRONG", 4, 0), "the right PIN sets the count back"


def test_a_clock_that_is_moved(tmp_path, clock):
    file = tmp_path / "pin.json"
    lock = PinLock(file)
    lock.set_pin("1234", None)
    for _ in range(5):
        _wrong(lock)
    clock.wall += 86400  # set forward: the running app knows better
    assert lock.state()["wait"] == 30
    clock.wall -= 86400 * 400  # set back by more than a year: 30 seconds stay 30 seconds
    assert PinLock(file).state()["wait"] == 30
    clock.go(30)
    PinLock(file).unlock("1234")


def test_the_try_is_counted_before_the_pin_is_looked_at(tmp_path, clock, monkeypatch):
    file = tmp_path / "pin.json"
    PinLock(file).set_pin("1234", None)

    def killed(*_):
        raise KeyboardInterrupt
    for _ in range(5):
        with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
            patch.setattr(pin_lock, "_matches", killed)
            PinLock(file).unlock("0000")
    assert PinLock(file).state()["wait"] == 30


def test_changing_turning_off_and_the_recovery_code(tmp_path, clock):
    file = tmp_path / "pin.json"
    lock = PinLock(file)
    for bad in ("123", "123456", "12a4", "١٢٣٤", "1234\n", "", " 1234"):
        with pytest.raises(PinError) as error:
            lock.set_pin(bad, None)
        assert _code(error)[0] == "PIN_FORMAT"
    code = lock.set_pin("1234", None)
    for old in (None, "9999"):
        with pytest.raises(PinError) as error:
            lock.set_pin("5678", old)
        assert _code(error)[0] == "PIN_WRONG"
    assert lock.set_pin("56789", "1234") is None
    assert lock.state()["digits"] == 5 and _wrong(PinLock(file), "1234")[0] == "PIN_WRONG"

    with pytest.raises(PinError):
        PinLock(file).recover("AAAA-AAAA-AAAA-AAAA", "1111")
    locked = PinLock(file)
    second = locked.recover(f" {code.lower().replace('-', ' ').replace('0', 'o').replace('1', 'l')} ", "1111")
    assert not locked.locked and second != code
    PinLock(file).unlock("1111")
    with pytest.raises(PinError):
        PinLock(file).recover(code, "2222")  # used once, gone
    assert PinLock(file).recover(second, None) is None and PinLock(file).locked, "only asked whether the code is right"
    PinLock(file).unlock("1111")
    third = PinLock(file).recover(second, "2222")

    with pytest.raises(PinError):
        PinLock(file).turn_off("0000")
    lock = PinLock(file)
    lock.unlock("2222")
    lock.turn_off("2222")
    assert PinLock(file).state()["pin"] == "off" and not PinLock(file).locked
    assert json.loads(file.read_text())["recovery"] is None
    with pytest.raises(PinError) as error:
        PinLock(file).recover(third, "3333")
    assert _code(error)[0] == "PIN_OFF"
    assert PinLock(file).set_pin("3333", None)


def test_the_code_helps_whoever_has_to_wait_and_has_its_own_limit(tmp_path, clock):
    file = tmp_path / "pin.json"
    code = PinLock(file).set_pin("1234", None)
    for _ in range(5):
        _wrong(PinLock(file))
    answers = []
    for _ in range(6):
        with pytest.raises(PinError) as error:
            PinLock(file).recover("AAAA-AAAA-AAAA-AAAA", None)
        answers.append(_code(error))
    assert answers == [("PIN_WRONG", 4, 0), ("PIN_WRONG", 3, 0), ("PIN_WRONG", 2, 0), ("PIN_WRONG", 1, 0), ("PIN_WRONG", 0, 30), ("PIN_WAIT", None, 30)]
    clock.go(30)
    _wrong(PinLock(file))
    assert PinLock(file).state()["wait"] == 60
    lock = PinLock(file)
    lock.recover(code, "5678")
    assert not lock.locked and lock.state()["wait"] == 0


def test_the_command_for_the_worst_case_has_its_real_place(home):
    with server(home) as call:
        command = shlex.split(call("GET", "/api/desktop")[1]["reset_command"])
    assert command[-1] == "--dat-lai-pin" and all(Path(part).is_file() for part in command[:-1])


def test_skipping_is_remembered_and_only_possible_once(tmp_path):
    lock = PinLock(tmp_path / "pin.json")
    lock.skip()
    assert PinLock(tmp_path / "pin.json").state()["pin"] == "off"
    with pytest.raises(PinError):
        lock.skip()


@pytest.mark.parametrize("content", ["", "{", "[]", '{"pin": null}', "\x00" * 50])
def test_a_damaged_file_does_not_open_the_app(tmp_path, content):
    file = tmp_path / "pin.json"
    file.write_text(content)
    lock = PinLock(file)
    assert lock.locked and lock.state()["pin"] == "damaged"
    with pytest.raises(PinError) as error:
        lock.unlock("1234")
    assert _code(error)[0] == "PIN_DAMAGED"


def test_no_pin_and_no_code_is_written_anywhere(home, tmp_path):
    log = tmp_path / "server.log"
    with server(home, log=log) as call:
        call("POST", "/api/desktop/name", {"name": "Cá"})
        code = call("POST", "/api/desktop/pin", {"pin": "73951"})[1]["recovery"]
        replies = [call("POST", "/api/desktop/unlock", {"pin": pin})[1] for pin in ("73952", 73953, "73954" * 20)]
        replies += [call("POST", "/api/desktop/recover", {"code": code[:-1], "pin": "73955"})[1], call("POST", "/api/desktop/pin", {"pin": "739566"})[1]]
    hidden = [text.encode() for text in ("7395", code, code.replace("-", ""))]
    assert not [reply for reply in replies if "7395" in str(reply) or code[:9] in str(reply)]
    for file in [log, *(p for p in home.rglob("*") if p.is_file())]:
        content = file.read_bytes()
        assert not [text for text in hidden if text in content], file
    with closing(sqlite3.connect(data_of(home) / "moodlearn.db")) as conn:
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone() == (1,)


def test_an_open_app_can_be_locked_again(home):
    with server(home) as call:
        call("POST", "/api/desktop/name", {"name": "Cá"})
        assert call("POST", "/api/desktop/lock")[1]["code"] == "PIN_OFF"
        call("POST", "/api/desktop/pin", {"pin": "2468"})
        status, state = call("POST", "/api/desktop/lock")
        assert status == 200 and state["locked"]
        assert call("GET", "/api/subjects")[0] == 423
        assert call("POST", "/api/desktop/unlock", {"pin": "2468"})[0] == 200 and call("GET", "/api/subjects")[0] == 200


def test_many_guesses_at_once_and_a_kill(home):
    with server(home) as call:
        call("POST", "/api/desktop/name", {"name": "Cá"})
        call("POST", "/api/desktop/pin", {"pin": "2468"})
        call("POST", "/api/desktop/lock")
        with ThreadPoolExecutor(12) as pool:
            answers = list(pool.map(lambda n: call("POST", "/api/desktop/unlock", {"pin": f"{n:04d}"})[0], range(24)))
        assert (answers.count(403), answers.count(429)) == (5, 19)
        call.process.kill()
        call.process.wait()
    with server(home) as call:
        assert 0 < call("GET", "/api/desktop")[1]["wait"] <= 30
        assert call("POST", "/api/desktop/unlock", {"pin": "2468"})[0] == 429


@pytest.mark.skipif(os.name == "nt", reason="Windows has no such modes")
@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root writes everywhere, whatever the modes say")
def test_a_disk_that_takes_nothing_is_told_and_blocks_nothing_later(home):
    with server(home) as call:
        call("POST", "/api/desktop/name", {"name": "Cá"})
        call("POST", "/api/desktop/pin", {"pin": "2468"})
        call("POST", "/api/desktop/lock")
        account = home / "accounts/user-0"
        account.chmod(0o500)
        status, body = call("POST", "/api/desktop/unlock", {"pin": "2468"})
        assert (status, body["code"]) == (507, "NO_SPACE") and call("GET", "/api/subjects")[0] == 423
        account.chmod(0o700)
        assert call("POST", "/api/desktop/unlock", {"pin": "2468"})[0] == 200
        (account / "tmp").chmod(0o500)
        assert call("POST", "/api/desktop/restore", b"x")[0] == 507 and call("GET", "/api/desktop/backup")[0] == 507
        (account / "tmp").chmod(0o700)
        assert call("POST", "/api/desktop/restore", b"x")[0] == 400, "the next import is not held up by the failed one"


def test_one_look_at_a_pin_takes_real_work(tmp_path):
    lock = PinLock(tmp_path / "pin.json")
    lock.set_pin("1234", None)
    began = time.perf_counter()
    lock.unlock("1234")
    assert 0.02 < time.perf_counter() - began < 3


def test_everything_can_be_erased_and_only_what_the_app_made(home):
    with server(home) as call:
        call("POST", "/api/desktop/name", {"name": "Cá"})
        call("POST", "/api/subjects", {"name": "Sinh học"})
        call("POST", "/api/desktop/pin", {"pin": "2468"})
        assert call("POST", "/api/desktop/erase", {"pin": "1111"})[0] == 403
        assert len(call("GET", "/api/subjects")[1]) == 1 and not (home / "xoa.json").exists(), "a wrong PIN erases nothing"
        for name in ("truoc-khi-chuyen", "truoc-khi-chuyen-2", "logs", "webview", "cua-toi"):
            (home / name).mkdir(exist_ok=True)
            (home / name / "x.log").write_text("Sinh học")
        assert call("POST", "/api/desktop/erase", {"pin": "2468"}) == (200, {"restart": True})
        assert call("GET", "/api/subjects")[1]["code"] == "RESTART_NEEDED"
    with server(home) as call:
        shown = call("GET", "/api/desktop")[1]
        assert (shown["user"], shown["pin"], shown["restart"]) == (None, "new", False)
        call("POST", "/api/desktop/name", {"name": "Mới"})
        assert call("GET", "/api/subjects")[1] == []
    assert not [path for path in home.glob("truoc-khi-chuyen*")] and not (home / "webview").exists() and not (home / "xoa.json").exists()
    assert (home / "logs" / "x.log").read_bytes() == b""
    assert (home / "cua-toi" / "x.log").read_text() == "Sinh học", "a folder of the person"


def test_an_erase_that_was_cut_off_goes_on_at_the_next_start(tmp_path, monkeypatch):
    for name in ("accounts", "truoc-khi-chuyen"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "a").write_text("x")
    desktop_home.finish_erase(tmp_path)
    assert (tmp_path / "accounts" / "a").exists(), "nobody asked for it"
    desktop_home.announce_erase(tmp_path)
    real = desktop_home.shutil.rmtree

    def held(path, *args, **kwargs):
        if path.name == "truoc-khi-chuyen":
            raise PermissionError(path)
        real(path, *args, **kwargs)
    monkeypatch.setattr(desktop_home.shutil, "rmtree", held)
    with pytest.raises(PermissionError):
        desktop_home.finish_erase(tmp_path)
    assert (tmp_path / "xoa.json").exists()
    monkeypatch.undo()
    desktop_home.finish_erase(tmp_path)
    assert list(tmp_path.iterdir()) == []
