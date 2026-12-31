"""WCAG AA check for docs/wireframes/style/tokens.fixed.json (text/background pairs)."""
import json
import re
from pathlib import Path

import pytest

TOKENS = Path(__file__).resolve().parents[2] / "docs" / "wireframes" / "style" / "tokens.fixed.json"
AA = 4.5


HEX6 = re.compile(r"#[0-9A-Fa-f]{6}")


def _lum(hex_color: str) -> float:
    if not HEX6.fullmatch(hex_color):
        raise ValueError(f"unsupported colour {hex_color!r}: only opaque #RRGGBB is allowed")
    h = hex_color.lstrip("#")
    chans = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in chans]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def ratio(fg: str, bg: str) -> float:
    hi, lo = sorted((_lum(fg), _lum(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def over(fg_rgba: str, alpha: float, bg: str) -> str:
    f = [int(fg_rgba[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(bg[i:i + 2], 16) for i in (1, 3, 5)]
    mixed = [round(alpha * x + (1 - alpha) * y) for x, y in zip(f, b, strict=True)]
    return "#" + "".join(f"{v:02X}" for v in mixed)


def _rgba(value: str) -> tuple[str, float]:
    nums = [float(x) for x in value[value.index("(") + 1:value.index(")")].split(",")]
    return "#" + "".join(f"{int(v):02X}" for v in nums[:3]), nums[3]


def _pairs() -> list[tuple[str, str, str]]:
    t = json.loads(TOKENS.read_text(encoding="utf-8"))["colors"]
    base, text, brand, st, gr = t["base"], t["text"], t["brand"], t["status"], t["gradients"]
    sel, ans = t["selected"], t["answer"]
    bg, surf, elev = base["background"], base["surfaceDark"], base["surfaceElevated"]
    cards = []
    for key in ("cardFront", "cardTealBlur"):
        glow_color, glow_alpha = _rgba(gr[key]["glow"])
        for end in ("start", "end"):
            cards.append(gr[key][end])  # plain gradient stop
            cards.append(over(glow_color, glow_alpha, gr[key][end]))  # with the glow on top
    surfaces = {"background": bg, "surfaceDark": surf, "surfaceElevated": elev,
                **{f"card{i}": c for i, c in enumerate(cards)}}
    names_cards = [f"card{i}" for i in range(len(cards))]
    out: list[tuple[str, str, str]] = []
    for name, color in surfaces.items():
        out.append((f"primary on {name}", text["primary"], color))
    for name in ("background", "surfaceDark"):
        out.append((f"secondary on {name}", text["secondary"], surfaces[name]))
    for name in ("surfaceElevated", *names_cards):
        out.append((f"secondaryOnElevated on {name}", text["secondaryOnElevated"], surfaces[name]))
    for name in ("background", "surfaceDark", "surfaceElevated"):
        out.append((f"amber on {name}", brand["primaryAmber"], surfaces[name]))
    out.append(("onPrimaryAction on primaryAmber", text["onPrimaryAction"], brand["primaryAmber"]))
    out.append(("onPrimaryAction on pressedAmber", text["onPrimaryAction"], brand["pressedAmber"]))
    out.append(("success.text on success.solid", st["success"]["text"], st["success"]["solid"]))
    out.append(("danger.text on danger.solid", st["danger"]["text"], st["danger"]["solid"]))
    for name in ("background", "surfaceDark"):
        out.append((f"success.solid as text on {name}", st["success"]["solid"], surfaces[name]))
    for name in ("background", "surfaceDark", "surfaceElevated"):
        out.append((f"danger.textOnDark on {name}", st["danger"]["textOnDark"], surfaces[name]))
        d_col, d_a = _rgba(st["danger"]["bgMuted"])
        s_col, s_a = _rgba(st["success"]["bgMuted"])
        tint = over(d_col, d_a, surfaces[name])
        out.append((f"danger.textOnDark on danger tint over {name}", st["danger"]["textOnDark"], tint))
        out.append((f"primary on danger tint over {name}", text["primary"], tint))
        stint = over(s_col, s_a, surfaces[name])
        out.append((f"primary on success tint over {name}", text["primary"], stint))
    for name in ("background", "surfaceDark"):
        stint = over(*_rgba(st["success"]["bgMuted"]), surfaces[name])
        out.append((f"success.solid as text on success tint over {name}", st["success"]["solid"], stint))
    out.append(("selected.text on selected.bg", sel["text"], sel["bg"]))
    out.append(("answer.correct on answer.correctBg", ans["correct"], ans["correctBg"]))
    out.append(("primary on answer.correctBg", text["primary"], ans["correctBg"]))
    out.append(("answer.wrong on answer.wrongBg", ans["wrong"], ans["wrongBg"]))
    out.append(("primary on answer.wrongBg", text["primary"], ans["wrongBg"]))
    return out


@pytest.mark.parametrize("label,fg,bg", _pairs(), ids=[p[0] for p in _pairs()])
def test_text_pair_meets_aa(label: str, fg: str, bg: str):
    assert ratio(fg, bg) >= AA, f"{label}: {ratio(fg, bg):.2f}:1 < {AA}"


def test_muted_is_marked_not_for_text():
    muted = json.loads(TOKENS.read_text(encoding="utf-8"))["colors"]["text"]["muted"]
    assert isinstance(muted, dict) and "disabled" in muted["usage"]
    assert ratio(muted["value"], "#14161D") < AA  # proves why it must stay off readable text


def test_the_three_required_fixes_are_applied():
    st = json.loads(TOKENS.read_text(encoding="utf-8"))["colors"]["status"]
    assert st["success"]["text"] == "#14161D"
    assert st["danger"]["solid"] == "#D92D20"


def test_ratio_helper_known_values():
    assert round(ratio("#FFFFFF", "#000000"), 1) == 21.0
    assert ratio("#FFFFFF", "#10B981") < AA  # the original defect: white on green fails


def test_tints_come_from_bgmuted_tokens():
    st = json.loads(TOKENS.read_text(encoding="utf-8"))["colors"]["status"]
    assert _rgba(st["danger"]["bgMuted"])[0] == st["danger"]["solid"].upper()
    assert _rgba(st["success"]["bgMuted"])[0] == st["success"]["solid"].upper()


@pytest.mark.parametrize("bad", ["#A9B3C300", "#A9B3C380", "#FFF", "rgba(169,179,195,0.5)", "A9B3C3"])
def test_contrast_rejects_non_opaque_hex(bad: str):
    with pytest.raises(ValueError):
        ratio(bad, "#2A303D")


def test_every_token_colour_in_the_pairs_is_opaque_hex():
    for _label, fg, bg in _pairs():
        assert HEX6.fullmatch(fg) and HEX6.fullmatch(bg)
