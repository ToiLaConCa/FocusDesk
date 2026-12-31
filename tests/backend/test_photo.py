"""CONTRACT C37: the photo on the student card."""

import pytest
from desktop_app import server
from test_answering_rest import _create_other_user
from test_migration_v15 import ALL_MIGRATIONS, _rows, _version, v14  # noqa: F401
from test_migration_v16 import v15  # noqa: F401

from backend.app import database

URL = "/api/profile/photo"
JPEG = b"\xff\xd8\xff\xe0" + bytes(range(256)) * 40 + b"\xff\xd9"


def test_it_is_kept_replaced_and_taken_away(tmp_path):
    home = tmp_path / "du-lieu"
    with server(home) as call:
        call("POST", "/api/desktop/name", {"name": "Cá"})
        assert call("GET", URL) == (204, b"")
        assert call("PUT", URL, JPEG)[0] == 200
        for bad, status, code in (
            (JPEG + b"\0" * 300 * 1024 + b"\xff\xd9", 413, "PHOTO_TOO_LARGE"),
            (b"\x89PNG\r\n\x1a\n" + JPEG, 400, "BAD_PHOTO"),
            (JPEG[:-2], 400, "BAD_PHOTO"),
            (b"<svg onload=alert(1)>", 400, "BAD_PHOTO"),
            (b"", 400, "BAD_PHOTO"),
        ):
            answer = call("PUT", URL, bad)
            assert (answer[0], answer[1]["code"]) == (status, code)
        assert call("GET", URL) == (200, JPEG)
        backup = call("GET", "/api/desktop/backup")[1]
        call("POST", "/api/desktop/pin", {"pin": "4821"})
        call("POST", "/api/desktop/lock")
        assert [call(method, URL)[0] for method in ("GET", "PUT", "DELETE")] == [423, 423, 423]
    other = tmp_path / "may-khac"
    with server(other) as call:
        assert call("POST", "/api/desktop/restore", backup)[0] == 200
    with server(other) as call:
        assert call("GET", URL) == (200, JPEG)
        smaller = JPEG[:500] + b"\xff\xd9"
        assert call("PUT", URL, smaller)[0] == 200 and call("GET", URL) == (200, smaller)
        assert [call("DELETE", URL)[0] for _ in range(2)] == [200, 200] and call("GET", URL)[0] == 204


def test_it_is_seen_by_its_owner_only(client, unauth_client):
    other = _create_other_user("user-anh", "anh_b")
    assert client.put(URL, content=JPEG).status_code == 200
    mine = client.get(URL)
    assert mine.content == JPEG and mine.headers["x-content-type-options"] == "nosniff" and mine.headers["content-type"] == "image/jpeg"
    assert unauth_client.get(URL, headers=other).status_code == 204
    unauth_client.delete(URL, headers=other)
    assert client.get(URL).content == JPEG
    client.delete(URL)
    assert unauth_client.get(URL).status_code == 401


def test_every_row_stays_and_a_failure_in_the_middle_leaves_v18(v15, monkeypatch):  # noqa: F811
    path = v15[0]
    monkeypatch.setattr(database, "MIGRATIONS", ALL_MIGRATIONS[:18])
    database.init_db()
    before = _rows(path)

    def broken(conn):
        database._migration_v19_photo(conn)
        raise RuntimeError("power cut")
    monkeypatch.setattr(database, "MIGRATIONS", [*ALL_MIGRATIONS[:18], (19, "broken", broken)])
    with pytest.raises(RuntimeError):
        database.init_db()
    assert _version(path) == 18 and _rows(path) == before
    monkeypatch.setattr(database, "MIGRATIONS", ALL_MIGRATIONS[:19])
    for _ in range(2):
        database.init_db()
        assert _version(path) == 19 and _rows(path) == {**before, "user_photos": []}
