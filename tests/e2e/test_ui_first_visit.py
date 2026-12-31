"""First visit has no session to expire; CSS transitions stay compositor-only."""

import re
from pathlib import Path

from playwright.sync_api import sync_playwright

CSS = Path(__file__).resolve().parents[2] / "frontend" / "css" / "style.css"


def test_first_visit_has_no_expired_session_toast(live_server):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(service_workers="block")
            page.goto(live_server)
            page.wait_for_selector("#authModal:not(.hidden)")
            page.wait_for_timeout(500)
            assert "hết hạn" not in page.inner_text("body")
        finally:
            browser.close()


def test_transitions_only_animate_transform_and_opacity():
    css = CSS.read_text(encoding="utf-8")
    bad = []  # translate and rotate are transforms with a property of their own: no layout, no paint
    for value in re.findall(r"\btransition:\s*([^;}]+)", css):
        for part in re.split(r",(?![^()]*\))", value):
            prop = part.split()[0]
            if prop not in {"transform", "translate", "rotate", "opacity", "none"}:
                bad.append(prop)
    assert not bad, bad
