"""CONTRACT C34: one clock for everything counted per day, and one greeting a day that the server remembers."""
import re
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from test_progress_page import _account, _answer, _question, _subject, client  # noqa: F401

from backend.app import clock
from backend.app.database import db_session

APP = Path(clock.__file__).parent
TONIGHT = datetime.combine(datetime.now().date(), datetime.min.time()).replace(hour=23, minute=59)


@pytest.fixture
def at(monkeypatch):
    def set_time(when):
        monkeypatch.setattr(clock, "now", lambda: when)
        return when.date().isoformat()
    return set_time


def _greet(client):
    res = client.post("/api/greeting")
    assert res.status_code == 200, res.text
    return res.json()


def test_only_the_first_asking_of_a_day_is_greeted(client, at):
    today = at(TONIGHT)
    assert [_greet(client) for _ in range(3)] == [{"show": True, "date": today}] + [{"show": False, "date": today}] * 2
    tomorrow = at(TONIGHT + timedelta(minutes=2))
    assert [_greet(client)["show"] for _ in range(2)] == [True, False]
    assert client.get("/api/bootstrap").json()["today"] == tomorrow
    at(TONIGHT + timedelta(days=5))
    assert _greet(client)["show"] is True


def test_every_number_of_the_day_turns_over_together(client, at):
    seen = {}
    for name, when in (("before", TONIGHT), ("after", TONIGHT + timedelta(minutes=2))):
        today = at(when)
        boot, progress, stats, game = (client.get(f"/api/{x}").json() for x in ("bootstrap", "progress", "stats", "game"))
        seen[name] = {boot["today"], progress["activity_14d"][-1]["date"], progress["due_7d"][0]["date"], stats["days"][-1]["date"],
                      stats["due"][0]["date"], game["days"][-1]["date"]}
        assert seen[name] == {today}
    assert not seen["before"] & seen["after"]


def test_a_mood_without_a_date_belongs_to_the_local_day(client):
    """02:00 in Vietnam is still yesterday in UTC."""
    early = datetime.combine(datetime.now().date(), datetime.min.time()).replace(minute=5).astimezone()
    event = {"event_id": "mood-1", "type": "mood", "client_ts": early.astimezone(tz=None).isoformat(), "payload": {"mood": "tired"}}
    utc = datetime.fromisoformat(event["client_ts"]).astimezone(tz=__import__("datetime").timezone.utc)
    event["client_ts"] = utc.isoformat()
    res = client.post("/api/sync/push", json={"device_id": "d", "events": [event]})
    assert res.json()["accepted"] == ["mood-1"], res.text
    with db_session() as conn:
        assert conn.execute("SELECT date FROM mood_logs").fetchall()[-1][0] == early.date().isoformat()


def test_nobody_else_asks_the_machine_for_the_day():
    asks = re.compile(r"date\.today\(|datetime\.now\(\)")
    found = [f"{p.relative_to(APP)}:{n}" for p in sorted(APP.rglob("*.py")) if p.name != "clock.py"
             for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if asks.search(line) and "timestamp = " not in line]
    assert found == []
    js = APP.parents[1] / "frontend" / "js"
    again = re.compile(r"formatLocalDate\(new Date\(\)\)|getMonth\(\) \+ 1")
    assert [p.name for p in sorted(js.rglob("*.js")) if p.name != "today.js" and again.search(p.read_text(encoding="utf-8"))] == []
