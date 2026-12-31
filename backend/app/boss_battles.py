"""Turns and the end of a boss battle, written in the transaction of the answer (docs/CONTRACT.md C22)."""

import json
import sqlite3
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from .answer_log import event_times
from .logic import boss as boss_logic
from .logic.exp import load_game_config


@dataclass(frozen=True)
class BattleTurn:
    """A `battle` part of an answer that was checked against its battle."""

    battle: sqlite3.Row
    turn: int
    cards: list[str]
    swapped: int | None  # the question that the card `swap` took out of the battle


def _is_id(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 < value < 2**63  # what SQLite can hold


def _ids(raw: str | None) -> list[int]:
    return [int(value) for value in json.loads(raw or "[]")]


def _answers(conn: sqlite3.Connection, battle_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT event_id, turn, question_id, correct, cards, swapped_id FROM boss_answers WHERE battle_id = ? ORDER BY turn",
        (battle_id,),
    ).fetchall()


def _gone(answers: list[sqlite3.Row]) -> set[int]:
    """The questions that are not asked any more: answered or swapped away."""
    return {row[column] for row in answers for column in ("question_id", "swapped_id")} - {None}


def check_turn(
    conn: sqlite3.Connection, user_id: str, subject_id: int, question_id: int, battle: Any
) -> BattleTurn | None:
    """The turn this answer is of, or None: then it is stored as an answer of a practice lesson."""
    if not isinstance(battle, dict) or not _is_id(battle.get("id")) or not _is_id(battle.get("turn")):
        return None
    cards = battle.get("cards") or []
    if not isinstance(cards, list) or not all(isinstance(card, str) for card in cards):
        return None
    row = conn.execute(
        "SELECT * FROM boss_battles WHERE id = ? AND user_id = ? AND subject_id = ? AND result IS NULL",
        (battle["id"], user_id, subject_id),
    ).fetchone()
    if row is None:
        return None
    questions, spares, answered = _ids(row["questions"]), _ids(row["spares"]), _answers(conn, row["id"])
    # One more turn for each spare: when its answer was refused, the question it had replaced is asked after all.
    if not 1 <= battle["turn"] <= len(questions) + len(spares):
        return None
    if any(battle["turn"] == old["turn"] for old in answered):
        return None
    gone = _gone(answered)
    swapped = battle.get("swapped") if "swap" in cards else None
    if "swap" in cards and (not _is_id(swapped) or swapped not in questions or swapped in gone):
        return None
    if question_id in gone or question_id not in (spares if "swap" in cards else questions):
        return None
    left = Counter(json.loads(row["cards"]))
    left.subtract(card for old in answered for card in json.loads(old["cards"]))
    if Counter(cards) - +left:
        return None
    return BattleTurn(row, battle["turn"], cards, swapped)


def record_turn(
    conn: sqlite3.Connection, user_id: str, turn: BattleTurn, question_id: int, event_id: str, is_correct: bool
) -> None:
    conn.execute(
        """
        INSERT INTO boss_answers (user_id, event_id, battle_id, turn, question_id, correct, cards, swapped_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id, event_id, turn.battle["id"], turn.turn, question_id, int(is_correct), json.dumps(turn.cards),
            turn.swapped,
        ),
    )


def battle_total(conn: sqlite3.Connection, battle: sqlite3.Row | dict[str, Any]) -> int:
    """How many turns the battle has: its answers and the questions still to ask.

    A question that was deleted, reported or swapped away before its turn is not asked any more.
    """
    answers = _answers(conn, battle["id"])
    still_there = conn.execute(
        """
        SELECT id FROM questions
        WHERE user_id = ? AND COALESCE(is_reported, 0) = 0 AND id IN (SELECT value FROM json_each(?))
        """,
        (battle["user_id"], battle["questions"]),
    )
    return len(answers) + len({row["id"] for row in still_there} - _gone(answers))


def finish_battles(conn: sqlite3.Connection, user_id: str, battle_ids: Iterable[int], *, settled: bool = False) -> None:
    """Write the result of each of these battles that its answers have decided.

    Called after all answers of a push (in the middle of it, a question reported meanwhile may still get its answer),
    and before a battle is opened again (its last questions may be gone). `settled`: the device has no more answers of
    these battles, so a missing turn was refused and will not come.
    """
    rules = load_game_config()["boss"]
    for battle_id in sorted(set(battle_ids)):
        battle = conn.execute(
            "SELECT * FROM boss_battles WHERE id = ? AND user_id = ? AND result IS NULL", (battle_id, user_id)
        ).fetchone()
        if battle is None:
            continue
        answers = _answers(conn, battle_id)
        total = battle_total(conn, battle)
        if not settled and len(answers) < total and [row["turn"] for row in answers] != list(range(1, len(answers) + 1)):
            continue  # An earlier turn is still on its way.
        if total == 0:  # Every question went before the first answer: nothing was fought.
            conn.execute("DELETE FROM boss_battles WHERE id = ?", (battle_id,))
            continue
        end = boss_logic.replay(
            rules,
            {**dict(battle), "total": total},
            [{"correct": bool(row["correct"]), "cards": json.loads(row["cards"])} for row in answers],
        )
        if end["result"] is None:
            continue
        last = answers[end["turn"] - 1]["event_id"]
        conn.execute(
            "UPDATE boss_battles SET finished_on = ?, result = ?, stars = ?, score = ?, bonus_exp = ? WHERE id = ?",
            (event_times(conn, user_id, [last])[last][1], end["result"], end["stars"], end["score"], end["bonus_exp"], battle_id),
        )
