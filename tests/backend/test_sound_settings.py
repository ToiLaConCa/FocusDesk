"""CONTRACT C36: sound and music belong to the person and are kept by the server."""

import hashlib
import re
from pathlib import Path

import pytest
from desktop_app import server
from test_migration_v15 import ALL_MIGRATIONS, _rows, _version, v14  # noqa: F401
from test_migration_v16 import v15  # noqa: F401

from backend.app import database

NAMES = ("sound_on", "sound_volume", "music_on", "music_volume")
JS = Path(__file__).resolve().parents[2] / "frontend/js"


def test_they_are_kept_over_a_start_and_nothing_else_moves(tmp_path):
    home = tmp_path / "du-lieu"
    with server(home) as call:
        call("POST", "/api/desktop/name", {"name": "Cá"})
        boot = call("GET", "/api/bootstrap")[1]
        assert [boot[name] for name in NAMES] == [1, 0.6, 1, 0.5]
        assert call("PUT", "/api/settings", {"daily_gen_limit": 40})[0] == 200
        assert call("PUT", "/api/settings", {"music_on": False, "sound_volume": 0})[0] == 200
        for bad in ({"sound_volume": 1.01}, {"music_volume": -0.1}, {"sound_on": 7}, {"music_volume": "to"}):
            assert call("PUT", "/api/settings", bad)[0] == 422, bad
    with server(home) as call:
        boot = call("GET", "/api/bootstrap")[1]
        assert [boot[name] for name in NAMES] == [1, 0, 0, 0.5] and boot["daily_gen_limit"] == 40


def test_every_row_stays_and_a_failure_in_the_middle_leaves_v17(v15, monkeypatch):  # noqa: F811
    path = v15[0]
    monkeypatch.setattr(database, "MIGRATIONS", ALL_MIGRATIONS[:17])
    database.init_db()
    before = _rows(path)

    def broken(conn):
        database._migration_v18_sound(conn)
        raise RuntimeError("power cut")
    monkeypatch.setattr(database, "MIGRATIONS", [*ALL_MIGRATIONS[:17], (18, "broken", broken)])
    with pytest.raises(RuntimeError):
        database.init_db()
    assert _version(path) == 17 and _rows(path) == before
    monkeypatch.setattr(database, "MIGRATIONS", ALL_MIGRATIONS[:18])
    for _ in range(2):
        database.init_db()
        assert _version(path) == 18 and _rows(path, without=NAMES) == before


def test_the_approved_sounds_are_not_touched():
    """Fish approved notes, tempo and loudness by ear. A change here needs a new approval, not a new number."""
    assert hashlib.sha256((JS / "sounds.js").read_bytes()).hexdigest() == "8689b55c6199ed51f485d46bd5125105efaa90060866ea0bd4eb3c0db9685ebd"
    assert hashlib.sha256((JS / "flame-voice.js").read_bytes()).hexdigest() == "137572f8aa7ffd8cfc9c9559e4404479706b34dd319e7721f2f2b3104b3594c8"
    music = (JS / "music.js").read_text(encoding="utf-8")
    assert re.findall(r"^  (\w+):\{nhip", music, re.M) == ["dem", "cho"]
