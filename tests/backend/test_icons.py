"""One set of icons, drawn for FocusDesk on a 64 grid (approved by Fish, 25/12): nothing of the former 24 grid is left."""
import re
from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
FILES = sorted(p for p in FRONTEND.rglob("*") if p.suffix in {".js", ".html", ".css"})


def test_no_icon_of_the_former_grid_is_left():
    left = {p.name: len(re.findall(r"0 0 24 24", p.read_text(encoding="utf-8"))) for p in FILES}
    assert {name: n for name, n in left.items() if n} == {}


def test_every_icon_asked_for_by_name_is_drawn():
    """An unknown name falls back to the book without a word."""
    source = (FRONTEND / "js/icons.js").read_text(encoding="utf-8")
    drawn = set(re.findall(r"^    \"([a-z-]+)\": '", source, re.MULTILINE))
    asked = {name for p in FILES for name in re.findall(r"(?:FocusDeckIcons\.svg\(|data-icon=)\"([a-z-]+)\"", p.read_text(encoding="utf-8"))}
    subjects = set(re.findall(r"^    \"[^\"]+\": \"([a-z-]+)\",$", source, re.MULTILINE))
    assert len(subjects) == 8
    assert (asked | subjects) - drawn == set()
