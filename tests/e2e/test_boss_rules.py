"""The browser works out a battle exactly like the server (docs/CONTRACT.md C22)."""

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
VECTORS = json.loads((ROOT / "tests/vectors/boss.json").read_text(encoding="utf-8"))
RULES = json.loads((ROOT / "backend/app/game_config.json").read_text(encoding="utf-8"))["boss"]


def test_the_shared_vectors_give_the_same_battle():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.add_script_tag(path=str(ROOT / "frontend/js/logic/boss.js"))
        replayed = page.evaluate(
            "([rules, cases]) => cases.map(c => FocusDeskBoss.replay(rules, c.battle, c.answers))",
            [RULES, VECTORS["replay"]],
        )
        chosen = page.evaluate(
            "cases => cases.map(c => FocusDeskBoss.nextQuestion(c.levels, c.answered, c.wrong_before))",
            VECTORS["next_question"],
        )
        browser.close()
    assert dict(zip([c["name"] for c in VECTORS["replay"]], replayed, strict=True)) == {
        c["name"]: c["expected"] for c in VECTORS["replay"]
    }
    assert chosen == [c["expected"] for c in VECTORS["next_question"]]
