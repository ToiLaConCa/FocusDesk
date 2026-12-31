"""Pure boss battle rules backed by game_config.json (docs/CONTRACT.md C22)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from .practice import is_answered_question, is_reported_question

VALID_CARDS = frozenset({"shield", "double", "hint", "swap"})
_GROUP_ORDER = ("weak", "medium", "strong")


def replay(
    rules: Mapping[str, Any],
    battle: Mapping[str, Any],
    answers: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Compute the battle state purely from the battle header and ordered turn answers."""
    max_hp = max(0, int(battle["hp"]))
    hp = max_hp
    hearts = max(0, int(battle["hearts"]))
    total_raw = battle.get("total")
    if total_raw is None:
        total = len(battle.get("questions") or ())
    else:
        total = max(0, int(total_raw))

    damage = int(rules["damage"])
    crit_every = max(1, int(rules["crit_every"]))
    crit_damage = int(rules["crit_damage"])
    heal_amount = int(rules["heal"])
    max_heals = int(rules["max_heals"])
    score_max = int(rules["score_max"])
    star_scores = [int(s) for s in rules["star_scores"]]
    star_exp = int(rules["star_exp"])
    star_exp_above = int(rules["star_exp_above"])
    rematch_max_stars = int(rules["rematch_max_stars"])
    rematch_exp_percent = int(rules["rematch_exp_percent"])

    streak = 0
    heals = 0
    shield = False
    wrong_before = False
    down = hp == 0
    right = 0
    turn = 0
    result: str | None = None

    for ans in answers:
        if result is not None:
            break
        turn += 1
        used = ans.get("cards") or ()
        if "shield" in used:
            shield = True

        if ans.get("correct"):
            right += 1
            streak += 1
            wrong_before = False
            hit = crit_damage if streak % crit_every == 0 else damage
            if "double" in used:
                hit *= int(rules["double_factor"])
            hp = max(0, hp - hit)
            if hp == 0:
                down = True
        else:
            streak = 0
            wrong_before = True
            if not down:
                if shield:
                    shield = False
                else:
                    hearts = max(0, hearts - 1)
                    if hp < max_hp and heals < max_heals:
                        hp = min(max_hp, hp + heal_amount)
                        heals += 1

        if not down and hearts <= 0:
            result = "lost"
        elif total > 0 and turn >= total:
            result = "won" if down else "lost"

    score = (score_max * right) // total if total > 0 else 0

    if result != "won":
        stars = 0
        bonus_exp = 0
    else:
        stars = 1 + sum(1 for threshold in star_scores if score >= threshold)
        attempt = int(battle.get("attempt", 1))
        if attempt >= 2:
            stars = min(stars, rematch_max_stars)

        kind = str(battle["kind"])
        base_exp = int(rules[kind]["win_exp"])
        bonus_exp = base_exp + max(0, stars - star_exp_above) * star_exp
        if attempt >= 2:
            bonus_exp = (bonus_exp * rematch_exp_percent) // 100

    return {
        "hp": hp,
        "hearts": hearts,
        "streak": streak,
        "heals": heals,
        "shield": shield,
        "wrong_before": wrong_before,
        "down": down,
        "right": right,
        "turn": turn,
        "result": result,
        "score": score,
        "stars": stars,
        "bonus_exp": bonus_exp,
    }


def next_question(
    levels: Sequence[int],
    answered: Iterable[int],
    wrong_before: bool,
) -> int | None:
    """Return the index of the next question in the battle set, or None when finished."""
    done = set(answered)
    remaining = [idx for idx in range(len(levels)) if idx not in done]
    if not remaining:
        return None
    if not wrong_before:
        return remaining[0]
    return max(remaining, key=lambda idx: int(levels[idx]))


def _question_group(q: Mapping[str, Any], strong_repetitions: int) -> str:
    last = str(q.get("last_result") or "").strip().lower()
    reps = int(q.get("repetitions") or 0)
    wrong = int(q.get("wrong_count") or 0)
    if last != "correct" or (wrong > 0 and reps < strong_repetitions):
        return "weak"
    if reps >= strong_repetitions:
        return "strong"
    return "medium"


def _group_quotas(total: int, mix_percent: Mapping[str, Any]) -> dict[str, int]:
    exact = {g: total * float(mix_percent[g]) / 100.0 for g in _GROUP_ORDER}
    quotas = {g: int(exact[g]) for g in _GROUP_ORDER}
    remainder = total - sum(quotas.values())
    if remainder > 0:
        ranked = sorted(
            _GROUP_ORDER,
            key=lambda g: (-(exact[g] - quotas[g]), _GROUP_ORDER.index(g)),
        )
        for g in ranked[:remainder]:
            quotas[g] += 1
    return quotas


def pick_questions(
    rules: Mapping[str, Any],
    kind: str,
    questions: Iterable[Mapping[str, Any]],
    spares: int = 0,
    first: Sequence[int] = (),
) -> dict[str, Any] | None:
    """Select the battle question IDs and spares, scaling HP when fewer than full size."""
    seen_ids: set[int] = set()
    eligible: dict[int, Mapping[str, Any]] = {}
    for q in questions:
        raw_id = q.get("id")
        if raw_id is None:
            continue
        qid = int(raw_id)
        if qid in seen_ids or is_reported_question(q) or not is_answered_question(q):
            continue
        seen_ids.add(qid)
        eligible[qid] = q

    min_questions = int(rules["min_questions"])
    strong = int(rules["strong_repetitions"])
    if len(eligible) < min_questions:
        return None

    kind_cfg = rules[kind]
    target_count = int(kind_cfg["questions"])
    base_hp = int(kind_cfg["hp"])
    hearts = int(kind_cfg["hearts"])

    actual_count = min(target_count, len(eligible))
    hp = base_hp if actual_count == target_count else round(base_hp * actual_count / target_count)

    buckets: dict[str, list[dict[str, Any]]] = {g: [] for g in _GROUP_ORDER}
    for q in eligible.values():
        buckets[_question_group(q, strong)].append(dict(q))
    for g in _GROUP_ORDER:
        buckets[g].sort(
            key=lambda q: (0 if q.get("in_chapter") else 1, -int(q.get("wrong_count") or 0), int(q["id"]))
        )

    head_ids: list[int] = []
    chosen_set: set[int] = set()
    first_counts = {g: 0 for g in _GROUP_ORDER}
    for raw_fid in first:
        fid = int(raw_fid)
        if fid in eligible and fid not in chosen_set and len(head_ids) < actual_count:
            head_ids.append(fid)
            chosen_set.add(fid)
            first_counts[_question_group(eligible[fid], strong)] += 1

    quotas = _group_quotas(actual_count, rules["mix_percent"])
    rem_slots = actual_count - len(head_ids)
    picked_by_group: dict[str, list[int]] = {g: [] for g in _GROUP_ORDER}

    if rem_slots > 0:
        for g in _GROUP_ORDER:
            need = min(max(0, quotas[g] - first_counts[g]), rem_slots)
            if need <= 0:
                continue
            for q in buckets[g]:
                qid = int(q["id"])
                if qid not in chosen_set:
                    picked_by_group[g].append(qid)
                    chosen_set.add(qid)
                    rem_slots -= 1
                    need -= 1
                    if need == 0 or rem_slots == 0:
                        break
            if rem_slots == 0:
                break

    if rem_slots > 0:
        for g in _GROUP_ORDER:
            for q in buckets[g]:
                qid = int(q["id"])
                if qid not in chosen_set:
                    picked_by_group[g].append(qid)
                    chosen_set.add(qid)
                    rem_slots -= 1
                    if rem_slots == 0:
                        break
            if rem_slots == 0:
                break

    selected_ids = head_ids + [qid for g in _GROUP_ORDER for qid in picked_by_group[g]]

    spare_ids: list[int] = []
    spare_limit = max(0, int(spares))
    if spare_limit > 0:
        for g in _GROUP_ORDER:
            for q in buckets[g]:
                qid = int(q["id"])
                if qid not in chosen_set:
                    spare_ids.append(qid)
                    chosen_set.add(qid)
                    if len(spare_ids) >= spare_limit:
                        break
            if len(spare_ids) >= spare_limit:
                break

    return {
        "questions": selected_ids,
        "spares": spare_ids,
        "hp": hp,
        "hearts": hearts,
    }


def standing(
    rules: Mapping[str, Any],
    study_days: Mapping[str, int],
    battles: Sequence[Mapping[str, Any]],
    today: str,
) -> dict[str, Any]:
    """Determine study days, passed bosses, current boss, and unlock availability."""
    min_answers = int(rules["min_answers_per_day"])
    days_per_boss = int(rules["days_per_boss"])

    valid_days = sorted(
        day
        for day, cnt in study_days.items()
        if isinstance(day, str) and int(cnt or 0) >= min_answers
    )

    by_num: dict[int, list[Mapping[str, Any]]] = {}
    for b in battles:
        num = int(b["number"])
        by_num.setdefault(num, []).append(b)

    passed: list[dict[str, Any]] = []
    number = 1
    while True:
        kind = "minor" if number % 2 == 1 else "main"
        rows = sorted(by_num.get(number, ()), key=lambda r: int(r.get("attempt", 1)))
        won_row = next((r for r in rows if r.get("result") == "won"), None)
        lost2_row = next(
            (r for r in rows if int(r.get("attempt", 1)) >= 2 and r.get("result") == "lost"),
            None,
        )
        if won_row is not None:
            passed.append(
                {
                    "number": number,
                    "kind": kind,
                    "stars": int(won_row.get("stars") or 0),
                    "result": "won",
                }
            )
            number += 1
            continue
        if lost2_row is not None:
            passed.append(
                {
                    "number": number,
                    "kind": kind,
                    "stars": int(lost2_row.get("stars") or 0),
                    "result": "lost",
                }
            )
            number += 1
            continue
        break

    kind = "minor" if number % 2 == 1 else "main"
    needed_days = days_per_boss * number
    # Day 15 itself is the day of the boss: the fifteenth day has begun once fourteen earlier ones are done.
    todays_number = sum(day < today for day in valid_days) + 1
    days_left = max(0, needed_days - todays_number)

    current_rows = sorted(by_num.get(number, ()), key=lambda r: int(r.get("attempt", 1)))
    lost1 = next(
        (r for r in current_rows if int(r.get("attempt", 1)) == 1 and r.get("result") == "lost"),
        None,
    )

    if lost1 is None:
        attempt = 1
        if days_left > 0:
            available = False
            reason: str | None = "NOT_YET"
        else:
            available = True
            reason = None
    else:
        attempt = 2
        if days_left > 0:
            available = False
            reason = "NOT_YET"
        else:
            finished_on = str(lost1.get("finished_on") or "")
            has_later_study_day = any(day > finished_on for day in valid_days) if finished_on else bool(valid_days)
            if has_later_study_day:
                available = True
                reason = None
            else:
                available = False
                reason = "REMATCH_LATER"

    return {
        "study_days": valid_days,
        "number": number,
        "kind": kind,
        "passed": passed,
        "days_left": days_left,
        "available": available,
        "reason": reason,
        "attempt": attempt,
    }


def card_stock(
    rules: Mapping[str, Any],
    due_right: Sequence[int],
    used: int,
) -> dict[str, int | None]:
    """Compute remaining card stock and due-right answers needed for the next card."""
    card_every = int(rules["card_every"])
    cards_per_chapter = int(rules["cards_per_chapter"])
    max_stock = int(rules["card_stock"])

    counts = [max(0, int(c)) for c in due_right] if due_right else [0]
    earned = sum(min(cards_per_chapter, c // card_every) for c in counts)
    stock = max(0, min(max_stock, earned - max(0, int(used))))

    current_due_right = counts[-1]
    earned_this_chapter = current_due_right // card_every
    if stock >= max_stock or earned_this_chapter >= cards_per_chapter:
        next_in: int | None = None
    else:
        next_in = card_every - (current_due_right % card_every)

    return {
        "stock": stock,
        "due_right": current_due_right,
        "next_in": next_in,
    }
