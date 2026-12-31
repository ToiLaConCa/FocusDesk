import json
from pathlib import Path

from backend.app.logic.exp import (
    compute_exp_from_counts,
    compute_exp_from_rows,
    compute_level,
    load_game_config,
)


def test_default_game_config_values():
    cfg = load_game_config()
    assert cfg["exp"]["correct"] == 10
    assert cfg["exp"]["wrong"] == 2
    assert cfg["exp"]["level_step"] == 100


def test_the_screen_shows_the_exp_the_server_gives():
    source = Path("frontend/js/logic/quiz-run.js").read_text(encoding="utf-8")
    exp = load_game_config()["exp"]
    assert f"XP_RIGHT = {exp['correct']};" in source and f"XP_WRONG = {exp['wrong']};" in source


def test_compute_exp_from_rows_and_counts():
    cfg = load_game_config()
    assert compute_exp_from_counts(0, 0, cfg) == 0
    assert compute_exp_from_counts(3, 2, cfg) == 34

    rows = [
        {"event_id": "e1", "kind": "answer", "is_correct": 1},
        {"event_id": "e2", "kind": "answer", "is_correct": 0},
        {"event_id": "e1", "kind": "answer", "is_correct": 1},  # duplicate event_id ignored
        {"event_id": "e3", "kind": "answer", "is_correct": 1},
    ]
    assert compute_exp_from_rows(rows, cfg) == 22


def test_compute_level_progression():
    cfg = load_game_config()

    assert compute_level(0, cfg) == {
        "exp": 0,
        "level": 1,
        "exp_into_level": 0,
        "exp_for_next": 100,
    }
    assert compute_level(99, cfg) == {
        "exp": 99,
        "level": 1,
        "exp_into_level": 99,
        "exp_for_next": 100,
    }
    # Level 1 -> Level 2 requires 100; Level 2 -> Level 3 requires 200 more (total 300)
    assert compute_level(100, cfg) == {
        "exp": 100,
        "level": 2,
        "exp_into_level": 0,
        "exp_for_next": 200,
    }
    assert compute_level(299, cfg) == {
        "exp": 299,
        "level": 2,
        "exp_into_level": 199,
        "exp_for_next": 200,
    }
    assert compute_level(300, cfg) == {
        "exp": 300,
        "level": 3,
        "exp_into_level": 0,
        "exp_for_next": 300,
    }
    assert compute_level(650, cfg) == {
        "exp": 650,
        "level": 4,
        "exp_into_level": 50,
        "exp_for_next": 400,
    }


def test_changing_json_config_changes_results(tmp_path: Path):
    cfg_path = tmp_path / "game_config.json"
    cfg_path.write_text(
        json.dumps({"exp": {"correct": 25, "wrong": 5, "level_step": 50}}),
        encoding="utf-8",
    )
    custom_cfg = load_game_config(cfg_path)
    total_exp = compute_exp_from_counts(2, 1, custom_cfg)
    assert total_exp == 55
    assert compute_level(total_exp, custom_cfg) == {
        "exp": 55,
        "level": 2,
        "exp_into_level": 5,
        "exp_for_next": 100,
    }
