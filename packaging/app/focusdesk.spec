# Chạy bằng build_linux.sh (Linux) hoặc build_windows.ps1 (Windows)
import os
from PyInstaller.utils.hooks import collect_data_files, collect_submodules
GOC = os.path.abspath(os.path.join(SPECPATH, "..", ".."))                     # gốc repo, chứa package backend.qgen
import sys; sys.path[:0] = [GOC, SPECPATH]
from kiem_goi import qt_thua, ucrt
LINUX = sys.platform == "linux"                                         # Linux: cửa sổ dùng Qt đóng kèm, máy không phải cài thêm gì
CUA_SO = ["webview.platforms.qt", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineCore", "PySide6.QtWebChannel"] if LINUX else []
BO_QUA = ["httpx", "keyring", "dotenv", "_pytest", "tkinter", "PyQt5", "PyQt6", "gi", "pytest", "google.generativeai", "google.genai", "openai", "anthropic",
          "backend.app.ai_service", "backend.app.ai_guard", "backend.app.ai_config", "backend.app.api_ai"] + ([] if LINUX else ["PySide6"])
KHONG_DUNG = {"chatbot.js", "ai-settings.js", "ai-settings.html"}               # màn của bản có AI, không được tải khi AI tắt
GIAO_DIEN = [(os.path.join(g, t), os.path.relpath(g, GOC)) for g, _, cac_tep in os.walk(os.path.join(GOC, "frontend"))
             for t in cac_tep if t not in KHONG_DUNG and not t.endswith(".map")]
a = Analysis(["khoi_dong.py"], pathex=[SPECPATH, GOC],
    datas=collect_data_files("backend.qgen", includes=["*.json", "*.txt", "GIAY_PHEP/*"])         # từ điển và giấy phép: PyInstaller không tự thấy
        + collect_data_files("backend.app", includes=["*.json"]) + GIAO_DIEN + [("icon/focusdesk-256.png", "icon"), (os.path.join(GOC, "LICENSE"), "."), (os.path.join(GOC, "NOTICE"), "."), (os.path.join(GOC, "PRIVACY.md"), ".")],
    hiddenimports=["backend.app.main", "tu_kiem_tra", "docx", "pptx", "pypdf"] + collect_submodules("backend.qgen") + collect_submodules("uvicorn") + CUA_SO,
    excludes=BO_QUA)     # không mang thư viện AI vào bản cài; kiem_goi.py kiểm lại

a.binaries, a.datas = ([t for t in ds if not (qt_thua(t[0]) or ucrt(t[0]))] for ds in (a.binaries, a.datas))   # PyInstaller kéo cả Qt theo, kể cả phần chỉ có GPL

def sach(ten, nguon):
    """_sysconfigdata của Python ghi lại nơi Python được cài trên máy build: thay bằng /usr để không mang tên người build theo."""
    if not ten.startswith("_sysconfigdata"): return nguon
    dich = os.path.join(workpath, ten + ".py")
    with open(nguon, encoding="utf-8") as v, open(dich, "w", encoding="utf-8") as r: r.write(v.read().replace(sys.base_prefix, "/usr").replace(os.path.expanduser("~"), "/usr"))
    return dich
pyz = PYZ([(ten, sach(ten, nguon), loai) for ten, nguon, loai in a.pure])          # danh sách mới: PyInstaller dịch lại từ tệp đã sửa
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="FocusDesk", console=False, icon=None if LINUX else "icon/focusdesk.ico",
          manifest=None if LINUX else "focusdesk.manifest")      # khai báo PerMonitorV2: WACK đòi, và chữ không nhoè khi màn hình phóng 125-150%
coll = COLLECT(exe, a.binaries, a.datas, name="FocusDesk")
