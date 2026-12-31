from datetime import date, timedelta

from backend.app.logic.streak import compute_streak, summarize_activity


def test_empty_activity():
    today = date(2026, 5, 10)
    res = summarize_activity({}, today=today)
    assert res["streak"] == 0
    assert res["longest_streak"] == 0
    assert res["at_risk"] is False
    assert len(res["days"]) == 365
    assert res["days"][0] == {"date": (today - timedelta(days=364)).isoformat(), "count": 0}
    assert res["days"][-1] == {"date": today.isoformat(), "count": 0}
    assert compute_streak([], today=today) == 0


def test_streak_studied_today_only():
    today = date(2026, 5, 10)
    res = summarize_activity({today.isoformat(): 3}, today=today)
    assert res["streak"] == 1
    assert res["longest_streak"] == 1
    assert res["at_risk"] is False
    assert res["days"][-1] == {"date": today.isoformat(), "count": 3}


def test_streak_at_risk_when_studied_yesterday_not_today():
    today = date(2026, 5, 10)
    counts = {
        "2026-05-07": 2,
        "2026-05-08": 1,
        "2026-05-09": 5,
    }
    res = summarize_activity(counts, today=today)
    assert res["streak"] == 3
    assert res["longest_streak"] == 3
    assert res["at_risk"] is True
    assert compute_streak(counts.keys(), today=today) == 3


def test_streak_broken_keeps_longest_streak():
    today = date(2026, 5, 10)
    counts = {
        "2026-05-01": 1,
        "2026-05-02": 2,
        "2026-05-03": 3,
        "2026-05-04": 1,
        "2026-05-08": 2,  # gap on May 9
    }
    res = summarize_activity(counts, today=today)
    assert res["streak"] == 0
    assert res["longest_streak"] == 4
    assert res["at_risk"] is False


def test_streak_across_new_year_boundary():
    today = date(2026, 1, 2)
    counts = {
        "2025-12-30": 1,
        "2025-12-31": 4,
        "2026-01-01": 2,
        "2026-01-02": 3,
    }
    res = summarize_activity(counts, today=today)
    assert res["streak"] == 4
    assert res["longest_streak"] == 4
    assert res["at_risk"] is False

    # Check at_risk on Jan 1 when Dec 30-31 were active
    res_jan1 = summarize_activity({"2025-12-30": 1, "2025-12-31": 2}, today=date(2026, 1, 1))
    assert res_jan1["streak"] == 2
    assert res_jan1["longest_streak"] == 2
    assert res_jan1["at_risk"] is True


def test_days_365_window_and_old_longest_streak():
    today = date(2026, 5, 10)
    old_start = date(2024, 1, 1)
    counts = {
        (old_start + timedelta(days=i)).isoformat(): 1 for i in range(6)
    }
    counts[today.isoformat()] = 2

    res = summarize_activity(counts, today=today)
    assert len(res["days"]) == 365
    assert res["streak"] == 1
    assert res["longest_streak"] == 6
    assert res["days"][-1]["count"] == 2
    assert sum(d["count"] for d in res["days"]) == 2
