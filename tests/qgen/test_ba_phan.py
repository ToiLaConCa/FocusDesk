"""Ranh giới của gói: không dính app, và mỗi phần chỉ được lấy qua ba_phan."""
import re
import subprocess
import sys
from pathlib import Path

GOI = Path(__file__).resolve().parents[2] / "backend/qgen"


def test_goi_khong_keo_theo_app():
    lenh = "import sys, backend.qgen; print([m for m in sys.modules if m.startswith('backend.') and not m.startswith('backend.qgen')])"
    ra = subprocess.run([sys.executable, "-c", lenh], cwd=GOI.parents[1], capture_output=True, text=True, check=True).stdout
    assert ra.strip() == "[]"


def test_ba_phan_chi_duoc_lay_qua_mot_cho():
    for tep in GOI.glob("*.py"):
        if tep.name != "ba_phan.py":
            assert not re.search(r"\b(tham_khao|cua_fish)\b", tep.read_text(encoding="utf-8")), tep.name
