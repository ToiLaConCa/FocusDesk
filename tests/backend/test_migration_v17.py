"""C34: v17 adds user_settings.greeted_on and changes nothing else. Rows and helpers of the v15 and v16 tests."""

import pytest
from test_migration_v15 import ALL_MIGRATIONS, _rows, _version, v14  # noqa: F401
from test_migration_v16 import v15  # noqa: F401

from backend.app import database


def test_every_row_stays_and_a_failure_in_the_middle_leaves_v16(v15, monkeypatch):  # noqa: F811
    path = v15[0]
    upto_17 = ALL_MIGRATIONS[:17]
    monkeypatch.setattr(database, "MIGRATIONS", upto_17[:16])
    database.init_db()
    before = _rows(path)
    assert _version(path) == 16

    def broken(conn):
        database._migration_v17_greeted_on(conn)
        raise RuntimeError("power cut")

    monkeypatch.setattr(database, "MIGRATIONS", [*upto_17[:16], (17, "broken", broken)])
    with pytest.raises(RuntimeError):
        database.init_db()
    assert _version(path) == 16 and _rows(path) == before
    monkeypatch.setattr(database, "MIGRATIONS", upto_17)
    for _ in range(2):  # the second start finds nothing to do
        database.init_db()
        assert _version(path) == 17 and _rows(path, without=("greeted_on",)) == before
    assert {row["greeted_on"] for row in _rows(path)["user_settings"]} == {None}
