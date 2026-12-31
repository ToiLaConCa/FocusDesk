"""Tests for packaging/desktop_spike.py (p1-b-desktop)."""

from __future__ import annotations

import importlib.util
import os
import socket
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest.mock import MagicMock

import platformdirs
import pytest
import uvicorn

ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = ROOT / "packaging" / "desktop_spike.py"


def _load_desktop_spike() -> ModuleType:
    spec = importlib.util.spec_from_file_location("desktop_spike", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["desktop_spike"] = module
    spec.loader.exec_module(module)
    return module


desktop_spike = _load_desktop_spike()


async def _dummy_asgi_app(scope: Any, receive: Any, send: Any) -> None:
    """Minimal ASGI app for testing start_server without loading backend.app."""
    if scope["type"] == "http":
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})


def _start_and_inspect_server(
    mod: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, Any]:
    """Run mod.start_server while spying on uvicorn.Config and uvicorn.Server.run."""
    recorded: dict[str, Any] = {}
    orig_config = uvicorn.Config
    orig_run = uvicorn.Server.run

    def spy_config(*args: Any, **kwargs: Any) -> uvicorn.Config:
        cfg = orig_config(*args, **kwargs)
        recorded["config_host"] = cfg.host
        recorded["config_port"] = cfg.port
        return cfg

    def spy_run(self: uvicorn.Server, sockets: list[socket.socket] | None = None) -> None:
        recorded["sockets"] = sockets
        if sockets:
            recorded["sock_names"] = [s.getsockname()[:2] for s in sockets]
            recorded["sock_open_at_run"] = [s.fileno() != -1 for s in sockets]
        orig_run(self, sockets=sockets)

    monkeypatch.setattr(uvicorn, "Config", spy_config)
    monkeypatch.setattr(uvicorn.Server, "run", spy_run)

    server, thread, port = mod.start_server(_dummy_asgi_app)
    try:
        recorded["returned_port"] = port
        assert recorded.get("config_host") == "127.0.0.1", (
            f"Expected uvicorn.Config host '127.0.0.1', got {recorded.get('config_host')!r}"
        )
        sockets = recorded.get("sockets")
        assert isinstance(sockets, list) and len(sockets) == 1, (
            f"Expected server.run(sockets=[sock]) with 1 open socket, got {sockets!r}"
        )
        assert recorded.get("sock_open_at_run") == [True]
        assert recorded.get("sock_names") == [("127.0.0.1", port)], (
            f"Expected bound socket ('127.0.0.1', {port}), got {recorded.get('sock_names')!r}"
        )
    finally:
        mod.stop_server(server, thread, timeout=5.0)

    sockets_after = recorded.get("sockets")
    if isinstance(sockets_after, list):
        assert all(s.fileno() == -1 for s in sockets_after), "Listening socket must be closed on shutdown"
    return recorded


def test_bind_loopback_socket_is_loopback_open_and_differs() -> None:
    sock1 = desktop_spike.bind_loopback_socket()
    sock2 = desktop_spike.bind_loopback_socket()
    try:
        host1, port1 = sock1.getsockname()[:2]
        host2, port2 = sock2.getsockname()[:2]
        assert sock1.fileno() != -1
        assert sock2.fileno() != -1
        assert host1 == "127.0.0.1"
        assert host2 == "127.0.0.1"
        assert 1 <= port1 <= 65535
        assert 1 <= port2 <= 65535
        assert port1 != port2
    finally:
        sock1.close()
        sock2.close()


def test_start_server_binds_loopback_socket_and_closes_on_shutdown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert desktop_spike.HOST == "127.0.0.1"
    _start_and_inspect_server(desktop_spike, monkeypatch)


def test_negative_control_fails_if_bind_host_is_0000(monkeypatch: pytest.MonkeyPatch) -> None:
    socket_factory = MagicMock()
    monkeypatch.setattr(socket, "socket", socket_factory)
    with pytest.raises(ValueError, match="non-loopback"):
        desktop_spike.bind_loopback_socket("0.0.0.0")
    with pytest.raises(ValueError, match="non-loopback"):
        desktop_spike.start_server(_dummy_asgi_app, host="0.0.0.0")

    socket_factory.assert_not_called()
    desktop_spike.bind_loopback_socket()
    socket_factory.return_value.bind.assert_called_once_with(("127.0.0.1", 0))


def test_negative_control_detects_wildcard_config(monkeypatch: pytest.MonkeyPatch) -> None:
    real_config = uvicorn.Config

    def _force_0000_config(app: Any, **kwargs: Any) -> uvicorn.Config:
        kwargs["host"] = "0.0.0.0"
        return real_config(app, **kwargs)

    monkeypatch.setattr(uvicorn, "Config", _force_0000_config)
    with pytest.raises(AssertionError, match="127.0.0.1"):
        _start_and_inspect_server(desktop_spike, monkeypatch)


def test_get_default_data_dir_uses_platformdirs(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    expected = tmp_path / "FocusDesk"
    mock_user_data_dir = MagicMock(return_value=str(expected))
    monkeypatch.setattr(platformdirs, "user_data_dir", mock_user_data_dir)

    result = desktop_spike.get_default_data_dir()

    mock_user_data_dir.assert_called_once_with("FocusDesk", appauthor=False, roaming=True)
    assert result == expected


def test_ensure_data_dir_creates_platformdirs_path_when_unset(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.delenv("DATA_DIR", raising=False)
    expected = tmp_path / "roaming" / "FocusDesk"
    mock_user_data_dir = MagicMock(return_value=str(expected))
    monkeypatch.setattr(platformdirs, "user_data_dir", mock_user_data_dir)

    resolved = desktop_spike.ensure_data_dir()

    mock_user_data_dir.assert_called_once_with("FocusDesk", appauthor=False, roaming=True)
    assert resolved == expected
    assert expected.is_dir()
    assert os.environ["DATA_DIR"] == str(expected)


def test_ensure_data_dir_respects_existing_env(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    custom_dir = tmp_path / "custom-data"
    monkeypatch.setenv("DATA_DIR", str(custom_dir))
    mock_user_data_dir = MagicMock(side_effect=AssertionError("platformdirs should not be called"))
    monkeypatch.setattr(platformdirs, "user_data_dir", mock_user_data_dir)

    resolved = desktop_spike.ensure_data_dir()

    assert resolved == custom_dir
    assert custom_dir.is_dir()
    assert os.environ["DATA_DIR"] == str(custom_dir)
    mock_user_data_dir.assert_not_called()


@pytest.mark.parametrize("unreachable_proxy", [False, True])
def test_selftest_returns_zero_and_respects_data_dir(tmp_path: Path, unreachable_proxy: bool) -> None:
    data_dir = tmp_path / "spike-data"
    env = os.environ.copy()
    env["DATA_DIR"] = str(data_dir)
    env["AI_PROVIDER"] = "offline"

    if unreachable_proxy:
        for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
            env.pop(name.lower(), None)
            env[name] = "http://127.0.0.1:1"
        env.pop("NO_PROXY", None)
        env.pop("no_proxy", None)
        env.pop("REQUEST_METHOD", None)

    proc = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--selftest"],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    assert proc.returncode == 0, f"stdout={proc.stdout!r}\nstderr={proc.stderr!r}"
    assert "short_name=FocusDesk" in proc.stdout
    assert (data_dir / "moodlearn.db").is_file()
    assert (data_dir / "uploads").is_dir()
