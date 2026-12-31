"""GET /boss/shelf (CONTRACT C22): the trophies and what comes next, over all subjects."""

from test_boss_api import _create_isolated_user, _seed_study_days, _seed_subject_and_questions

from backend.app import clock, database


def _won(user_id, subject_id, number, day, stars=2, result="won", attempt=1):
    with database.db_session() as conn:
        conn.execute(
            """
            INSERT INTO boss_battles (user_id, subject_id, number, attempt, kind, questions, spares, hp, hearts, cards, started_on, finished_on, result, stars, score, bonus_exp)
            VALUES (?, ?, ?, ?, ?, '[]', '[]', 80, 5, '[]', ?, ?, ?, ?, 0, 0)
            """,
            (user_id, subject_id, number, attempt, "minor" if number % 2 else "main", day, day, result, stars))


def test_two_of_each_and_more_when_one_side_is_short(client, monkeypatch):
    monkeypatch.setattr(clock, "today_str", lambda: "2026-03-01")
    user_id, headers = _create_isolated_user("shelf")
    stranger, _ = _create_isolated_user("shelf_other")
    _won(stranger, _seed_subject_and_questions(stranger, 1)[0], 1, "2026-02-01")

    def shelf():
        return client.get("/api/boss/shelf", headers=headers).json()

    assert shelf() == {"won": 0, "items": []}
    subjects = [_seed_subject_and_questions(user_id, 1)[0] for _ in range(3)]
    assert [(b["days_left"], b["day"], b["kind"]) for b in shelf()["items"]] == [(14, 15, "minor")] * 3
    _seed_study_days(user_id, subjects[1], 10)
    _seed_study_days(user_id, subjects[2], 40)
    assert [(b["subject_id"], b["days_left"]) for b in shelf()["items"]] == [(subjects[2], 0), (subjects[1], 4), (subjects[0], 14)]

    _won(user_id, subjects[2], 1, "2026-01-16", stars=3)
    _won(user_id, subjects[2], 2, "2026-02-01", stars=0, result="lost")
    _won(user_id, subjects[2], 2, "2026-02-03", stars=1, attempt=2)
    _won(user_id, subjects[2], 3, "2026-02-09", stars=4)
    seen = shelf()
    assert seen["won"] == 3
    assert [(b["day"], b["kind"], b["stars"], b["date"]) for b in seen["items"][:2]] == [(45, "minor", 4, "2026-02-09"), (30, "main", 1, "2026-02-03")]
    assert [(b["subject_id"], b["day"], b["days_left"]) for b in seen["items"][2:]] == [(subjects[1], 15, 4), (subjects[0], 15, 14)]

    for gone in subjects[:2]:
        client.delete(f"/api/subjects/{gone}", headers=headers)
    assert [("date" in b, b["day"]) for b in shelf()["items"]] == [(True, 45), (True, 30), (True, 15), (False, 60)]
