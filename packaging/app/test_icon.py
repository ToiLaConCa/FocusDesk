"""Icon của app: đủ cỡ, vào đúng gói, menu dùng đúng bản vẽ cho từng cỡ (dưới 64 là bản không chữ)."""
import re
import struct
import sys
from pathlib import Path

DAY = Path(__file__).resolve().parent
GOC = DAY.parents[1]
sys.path.insert(0, str(DAY))
import khoi_dong  # noqa: E402
CO = (16, 22, 24, 32, 48, 64, 128, 192, 256, 512)


def test_each_png_has_the_size_in_its_name():
    for n in CO:
        d = (DAY / "icon" / f"focusdesk-{n}.png").read_bytes()
        assert d[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", d[16:24]) == (n, n)


def test_the_ico_holds_every_windows_size():
    d = (DAY / "icon" / "focusdesk.ico").read_bytes()
    so = struct.unpack("<HHH", d[:6])
    assert so[:2] == (0, 1) and {d[6 + 16 * i] or 256 for i in range(so[2])} >= {16, 32, 48, 256}


def test_the_menu_takes_the_icon_by_name_so_each_size_has_its_own_drawing():
    s = (DAY / "build_linux.sh").read_text(encoding="utf-8")
    assert "Icon=focusdesk-thu\n" in s and "hicolor" in s and "focusdesk.svg" not in s


def test_both_installers_get_the_icon():
    spec = (DAY / "focusdesk.spec").read_text(encoding="utf-8")
    assert "icon/focusdesk-256.png" in spec and "icon/focusdesk.ico" in spec
    assert r"SetupIconFile=icon\focusdesk.ico" in (DAY / "focusdesk.iss").read_text(encoding="utf-8")


def test_the_pictures_hold_no_script_and_load_nothing():
    for p in (GOC / "frontend/icon.svg", DAY / "icon/focusdesk.svg"):
        s = p.read_text(encoding="utf-8")
        assert not re.search(r"<script|\son\w+=|<image|(?:href|src)=[\"'](?!#)|url\((?!#)", s), p.name


def test_the_window_gets_a_png_on_linux_only(monkeypatch):
    monkeypatch.setattr(khoi_dong.sys, "platform", "linux")
    assert Path(khoi_dong.icon_cua_so()).is_file()
    monkeypatch.setattr(khoi_dong.sys, "platform", "win32")           # pywebview trên Windows chỉ đọc .ico; None thì nó lấy icon của FocusDesk.exe
    assert khoi_dong.icon_cua_so() is None
