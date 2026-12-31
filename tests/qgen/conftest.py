"""Ba phần Fish tự viết được kiểm bằng cùng một bộ test: mặc định là bản tham khảo, QGEN_CUA_FISH=1 thì là bản của Fish."""
import importlib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def ban_dang_kiem(ten: str):
    nguon = "cua_fish" if os.environ.get("QGEN_CUA_FISH") == "1" else "tham_khao"
    return importlib.import_module(f"backend.qgen.{nguon}.{ten}")
