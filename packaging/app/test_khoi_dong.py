"""python -m pytest packaging/app -q : the launcher of the installed app, without a window and without a build."""
import json
import os
import subprocess
import sys
import textwrap
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import khoi_dong
import pytest
import tu_kiem_tra

DAY = Path(khoi_dong.__file__).parent


def _run(code: str, data: Path, timeout=60, **env) -> subprocess.CompletedProcess:
    head = "import sys, time, json, os, threading\nfrom pathlib import Path\nimport khoi_dong, tu_kiem_tra\nd = Path(os.environ['FOCUSDESK_DATA'])\n"
    clean = {k: v for k, v in os.environ.items() if k not in ("DATA_DIR", "BACKUP_DIR", "AI_ENABLED", "AI_PROVIDER", "FOCUSDESK_DESKTOP")}
    return subprocess.run([sys.executable, "-B", "-c", head + textwrap.dedent(code)], cwd=DAY, env={**clean, "FOCUSDESK_DATA": str(data), **env},
                          capture_output=True, text=True, timeout=timeout)


def test_the_self_test_studies_a_whole_session_and_never_touches_data_that_is_there(tmp_path):
    def self_test():
        return subprocess.run([sys.executable, "-B", str(DAY / "khoi_dong.py"), "--self-test"], env={**os.environ, "FOCUSDESK_DATA": str(tmp_path)},
                              capture_output=True, text=True, timeout=120)
    first = self_test()
    assert first.returncode == 0, first.stderr
    before = (tmp_path / "accounts/user-0/data/moodlearn.db").read_bytes()
    second = self_test()
    assert second.returncode == 1 and "đang có dữ liệu" in second.stderr
    assert (tmp_path / "accounts/user-0/data/moodlearn.db").read_bytes() == before


def test_the_pin_can_be_taken_away_on_this_machine_only_when_the_app_is_closed(tmp_path):
    def command():
        return subprocess.run([sys.executable, "-B", str(DAY / "khoi_dong.py"), "--dat-lai-pin"], env={**os.environ, "FOCUSDESK_DATA": str(tmp_path), "PATH": ""},
                              capture_output=True, text=True, timeout=60)
    assert command().returncode == 1
    account = tmp_path / "accounts" / "user-0"
    (account / "data").mkdir(parents=True)
    (account / "data" / "moodlearn.db").write_text("x")
    (account / "pin.json").write_text("{}")
    held = khoi_dong.khoa_mot_ban(tmp_path / "dang_chay.lock")
    assert command().returncode == 3 and (account / "pin.json").exists()
    held.close()
    assert command().returncode == 0
    assert not (account / "pin.json").exists() and (account / "data" / "moodlearn.db").read_text() == "x"


def test_the_self_test_names_the_step_that_fails(tmp_path):
    out = _run("""
        app = khoi_dong.nap_app(d)
        from backend.app import srs
        srs._core.sm2_update = lambda q, r, i, e: (r + 1, 3, e)
        sv, t, cong = khoi_dong.chay_server(app, "k" * 43, lambda: None)
        try: tu_kiem_tra.chay(tu_kiem_tra.Goi(cong, "k" * 43), d, 1)
        except tu_kiem_tra.Sai as e: print(e, flush=True)
        khoi_dong.tat(sv, t); os._exit(0)
    """, tmp_path)
    assert "SM-2" in out.stdout, out.stderr


def test_the_mode_is_set_before_the_app_is_loaded_and_wins_over_the_shell(tmp_path):
    out = _run("""
        assert not [m for m in sys.modules if m.startswith("backend")]
        khoi_dong.nap_app(d)
        from backend.app import config
        print(json.dumps([config.DESKTOP, config.AI_ENABLED, str(config.DATA_DIR), str(config.BACKUP_DIR), sorted(m for m in sys.modules if m in ("httpx", "keyring", "dotenv") or m.startswith(("backend.app.ai_", "backend.app.api_ai")))]))
    """, tmp_path / "x", AI_ENABLED="1", AI_PROVIDER="ollama", DATA_DIR=str(tmp_path / "that"), BACKUP_DIR=str(tmp_path / "that2"))
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == [True, False, str(tmp_path / "x/accounts/user-0/data"), str(tmp_path / "x/accounts/user-0/backups"), []]
    assert not (tmp_path / "that").exists() and not (tmp_path / "that2").exists()


def test_with_the_network_shut_only_this_machine_answers(tmp_path):
    out = _run("""
        import socket, urllib.request
        tu_kiem_tra.chan_mang()
        for dia_chi in ("http://192.0.2.1/", "http://example.com/"):
            try: urllib.request.urlopen(dia_chi, timeout=2); print("ra được")
            except OSError as e: print("ra ngoài" in str(e))
        s = socket.create_server(("127.0.0.1", 0)); socket.create_connection(s.getsockname()).close(); print("trong máy")
    """, tmp_path)
    assert out.stdout.split("\n")[:3] == ["True", "True", "trong máy"], out.stdout + out.stderr


def test_closing_does_not_wait_for_a_long_job_and_the_next_start_finishes_it(tmp_path):
    started = time.monotonic()
    first = _run("""
        app = khoi_dong.nap_app(d)
        from backend.app.logic import rule_questions
        dang_lam = threading.Event()
        def cham(*a): dang_lam.set(); time.sleep(40)
        rule_questions.make_questions = cham
        sv, t, cong = khoi_dong.chay_server(app, "k" * 43, lambda: None)
        goi = tu_kiem_tra.Goi(cong, "k" * 43)
        goi("POST", "/api/desktop/name", {"name": "A"}); mon = goi("POST", "/api/subjects", {"name": "M"})["id"]
        viec = goi.tai_len(mon, "bai.txt", "\\n\\n".join(tu_kiem_tra.BAI).encode())
        assert dang_lam.wait(20)
        dau = time.monotonic(); khoi_dong.tat(sv, t)
        print(json.dumps([viec, mon, time.monotonic() - dau]), flush=True); os._exit(0)
    """, tmp_path)
    assert first.returncode == 0, first.stderr
    job, subject, waited = json.loads(first.stdout)
    assert waited < khoi_dong.CHO_TAT + 1 and time.monotonic() - started < 25
    second = _run(f"""
        sv, t, cong = khoi_dong.chay_server(khoi_dong.nap_app(d), "k" * 43, lambda: None)
        goi = tu_kiem_tra.Goi(cong, "k" * 43)
        print(tu_kiem_tra._cho_xong(goi, {job!r}, "bai.txt")["status"], goi("GET", "/api/subjects/{subject}/review")["total"], flush=True)
        khoi_dong.tat(sv, t); os._exit(0)
    """, tmp_path)
    assert second.stdout.split() == ["ready", "11"], second.stdout + second.stderr


def test_only_its_own_window_comes_in_and_a_second_start_brings_it_forward():
    async def app(scope, receive, send):
        if scope["type"] == "http":
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": scope["path"].encode()})
        elif scope["type"] == "lifespan":
            while (await receive())["type"] != "lifespan.shutdown":
                await send({"type": "lifespan.startup.complete"})
            await send({"type": "lifespan.shutdown.complete"})

    shown, closed = threading.Event(), threading.Event()
    server, thread, port = khoi_dong.chay_server(app, "k" * 43, shown.set, closed.set)

    def get(path, **headers):
        try:
            with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers=headers), timeout=5) as reply:
                return reply.status
        except urllib.error.HTTPError as err:
            return err.code
    try:
        assert get("/__hien") == get("/__dong") == get("/", Cookie="fd=x") == get("/?fd=x") == get("/x?fd=" + "k" * 43) == 403
        assert get("/", Cookie="fd=" + "k" * 43, Host="evil.example") == 403
        assert not shown.is_set()
        assert khoi_dong.goi(port, "k" * 43, "/x") == b"/x"
        khoi_dong.goi(port, "k" * 43, "/__hien")
        assert shown.wait(5) and not closed.is_set()
        khoi_dong.goi(port, "k" * 43, "/__dong")
        assert closed.wait(5)
    finally:
        khoi_dong.tat(server, thread)
    assert not thread.is_alive()


def test_a_close_that_comes_before_the_window_still_closes_it(tmp_path):
    run = _run("""
        import types
        dong = threading.Event()
        def create_window(*a, **k):
            i = json.loads((d / "dang_chay.json").read_text()); khoi_dong.goi(i["cong"], i["khoa"], "/__dong")
            time.sleep(1)                                            # the close has come, the window has not
            return types.SimpleNamespace(destroy=dong.set)
        def start(**k): print("closed" if dong.wait(10) else "still open", flush=True)
        sys.modules["webview"] = types.SimpleNamespace(settings={}, create_window=create_window, start=start)
        khoi_dong.sua_tai_tep = khoi_dong.sua_chon_tep = lambda: None
        khoi_dong.thieu_webview2 = lambda: False
        sys.argv = ["khoi_dong.py"]
        ma = khoi_dong.main(); sys.stdout.flush(); os._exit(ma)
    """, tmp_path)
    assert (run.returncode, run.stdout.strip()) == (0, "closed"), run.stdout + run.stderr


def test_the_sample_files_are_what_they_say(tmp_path):
    import io
    from pypdf import PdfReader
    from backend.qgen import doc_file
    for name, data in (("a.docx", tu_kiem_tra._docx()), ("a.pptx", tu_kiem_tra._pptx()), ("a.pdf", tu_kiem_tra._pdf()), ("a_aes.pdf", tu_kiem_tra._pdf_aes())):
        (tmp_path / name).write_bytes(data)
        assert "Mitosis" in doc_file(tmp_path / name) or "Hàng đợi" in doc_file(tmp_path / name)
    reader = PdfReader(io.BytesIO(tu_kiem_tra._pdf_aes()))
    assert reader.is_encrypted and reader.trailer["/Encrypt"]["/V"] == 5
    assert "PdfWriter" not in (DAY / "tu_kiem_tra.py").read_text(encoding="utf-8")


@pytest.mark.parametrize("name", ["webview.settings[\"ALLOW_DOWNLOADS\"] = True", "private_mode=True"])
def test_the_window_keeps_nothing_but_can_save_a_note(name):
    assert name in (DAY / "khoi_dong.py").read_text(encoding="utf-8")


def test_a_note_is_saved_under_its_own_name(monkeypatch, tmp_path):
    """pywebview calls download.setPath, which Qt 6 no longer has: the note was never saved."""
    import types
    hoi, viec = [], []

    class Nen:                                                      # what Qt 6 offers: no setPath
        def suggestedFileName(self): return "Ghi chú 1.md"
        def setDownloadDirectory(self, d): viec.append(("dir", d))
        def setDownloadFileName(self, n): viec.append(("name", n))
        def accept(self): viec.append("accept")
        def cancel(self): viec.append("cancel")
    tra_loi = [str(tmp_path / "của tôi.md"), ""]
    qt = types.ModuleType("webview.platforms.qt"); qt.BrowserView = type("BrowserView", (), {})
    qt.QFileDialog = types.SimpleNamespace(getSaveFileName=lambda cs, ten, goi_y: (hoi.append(goi_y), (tra_loi.pop(0), ""))[1])
    nen = types.ModuleType("webview.platforms"); nen.qt = qt
    loi = types.ModuleType("qtpy.QtCore")
    loi.QStandardPaths = types.SimpleNamespace(writableLocation=lambda x: str(tmp_path), StandardLocation=types.SimpleNamespace(DownloadLocation=1))
    for ten, m in {"webview": types.ModuleType("webview"), "webview.platforms": nen, "webview.platforms.qt": qt, "qtpy": types.ModuleType("qtpy"), "qtpy.QtCore": loi}.items():
        monkeypatch.setitem(sys.modules, ten, m)
    khoi_dong.sua_tai_tep()
    qt.BrowserView.on_download_requested(object(), Nen())
    assert hoi == [str(tmp_path / "Ghi chú 1.md")] and viec == [("dir", str(tmp_path)), ("name", "của tôi.md"), "accept"]
    viec.clear(); qt.BrowserView.on_download_requested(object(), Nen())      # the person closes the dialog
    assert viec == ["cancel"]


def test_a_file_is_chosen_from_downloads_and_then_from_the_last_folder(monkeypatch, tmp_path):
    """The dialog of the system opened at "Recent", where a file just downloaded is not listed."""
    import enum
    import types
    Kieu = enum.Enum("Kieu", "FileSelectOpen FileSelectOpenMultiple")
    hoi, tra_loi = [], [["/a/b/x.pdf", "/a/b/y.pdf"], [], ["/c/z.png"]]

    def mo(cua_so, ten, o_dau, loc):
        hoi.append((o_dau, loc)); return tra_loi.pop(0), ""
    qt = types.ModuleType("webview.platforms.qt"); qt.BrowserView = type("BrowserView", (), {"WebPage": type("WebPage", (), {})})
    qt.QApplication = types.SimpleNamespace(activeWindow=lambda: None)
    qt.QFileDialog = types.SimpleNamespace(getOpenFileNames=mo, getOpenFileName=lambda *a: ("".join(mo(*a)[0]), ""))
    nen = types.ModuleType("webview.platforms"); nen.qt = qt
    loi = types.ModuleType("qtpy.QtCore")
    loi.QStandardPaths = types.SimpleNamespace(writableLocation=lambda x: str(tmp_path), StandardLocation=types.SimpleNamespace(DownloadLocation=1))
    loi.QMimeDatabase = lambda: types.SimpleNamespace(mimeTypeForName=lambda t: types.SimpleNamespace(globPatterns=lambda: ["*.png"]))
    for ten, m in {"webview": types.ModuleType("webview"), "webview.platforms": nen, "webview.platforms.qt": qt, "qtpy": types.ModuleType("qtpy"), "qtpy.QtCore": loi}.items():
        monkeypatch.setitem(sys.modules, ten, m)
    khoi_dong.sua_chon_tep()
    trang = qt.BrowserView.WebPage()
    assert trang.chooseFiles(Kieu.FileSelectOpenMultiple, [], [".pdf", ".pptx"]) == ["/a/b/x.pdf", "/a/b/y.pdf"]
    assert trang.chooseFiles(Kieu.FileSelectOpenMultiple, [], []) == []
    assert trang.chooseFiles(Kieu.FileSelectOpen, [], ["image/png"]) == ["/c/z.png"]
    assert [o for o, _ in hoi] == [str(tmp_path), "/a/b", "/a/b"]
    assert hoi[0][1] == "Tệp dùng được (*.pdf *.PDF *.pptx *.PPTX);;Mọi tệp (*)" and "*.png" in hoi[2][1]


@pytest.mark.parametrize("may, ten", [("linux", "FocusDesk-Thu"), ("win32", "FocusDesk")])
def test_the_data_folder_keeps_its_name_on_each_system(may, ten):
    """Renaming it would open the app without the subjects already studied."""
    ma = f"import sys; sys.platform = {may!r}; import re; print(eval(re.search(r'^TEN = (.*?) +#', open({str(DAY / 'khoi_dong.py')!r}, encoding='utf-8').read(), re.M)[1]))"
    assert subprocess.run([sys.executable, "-c", ma], capture_output=True, text=True, check=True).stdout.strip() == ten


def test_store_package_copies_once_sets_env_and_prompts_for_webview2(monkeypatch, tmp_path):
    import webbrowser
    import goi_store

    cu = tmp_path / "cu"
    local = tmp_path / "Local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.delenv("FOCUSDESK_DATA", raising=False)
    monkeypatch.setattr(goi_store, "ten_goi", lambda: "FocusDesk.Store_abc")
    monkeypatch.setattr(goi_store, "thu_muc_cu", lambda ten=None: cu)

    # 1. Missing WebView2 in a package: Yes/No + open browser + exit 2
    opened, asked = [], []
    monkeypatch.setattr(khoi_dong, "thieu_webview2", lambda: True)
    monkeypatch.setattr(goi_store, "hoi_co_khong", lambda q, *a: (asked.append(q), True)[1])
    monkeypatch.setattr(webbrowser, "open", lambda url: opened.append(url))
    monkeypatch.setattr(sys, "argv", ["khoi_dong.py"])
    assert khoi_dong.main() == 2
    assert asked == ["Máy này thiếu Microsoft Edge WebView2 Runtime, phần FocusDesk cần để hiện cửa sổ. Mở trang tải của Microsoft?"]
    assert opened == ["https://developer.microsoft.com/microsoft-edge/webview2/"]

    opened.clear()
    monkeypatch.setattr(goi_store, "hoi_co_khong", lambda q, *a: False)
    assert khoi_dong.main() == 2
    assert opened == []

    # Outside a package: .exe keeps its old error text
    shown = []
    monkeypatch.setattr(goi_store, "ten_goi", lambda: None)
    monkeypatch.setattr(khoi_dong, "bao_loi", shown.append)
    assert khoi_dong.main() == 2
    assert len(shown) == 1 and "chạy lại bộ cài FocusDesk" in shown[0]

    # 2. In a package: chep_mot_lan runs before nap_app, and nap_app sets FOCUSDESK_STORE=1
    from backend.app import database
    (cu / "accounts" / "user-0" / "data").mkdir(parents=True, exist_ok=True)
    database.init_db(cu / "accounts" / "user-0" / "data" / "moodlearn.db")
    monkeypatch.setattr(goi_store, "ten_goi", lambda: "FocusDesk.Store_abc")
    monkeypatch.setattr(khoi_dong, "thieu_webview2", lambda: False)
    order = []
    real_chep = goi_store.chep_mot_lan
    monkeypatch.setattr(goi_store, "chep_mot_lan", lambda *a, **k: (order.append("chep"), real_chep(*a, **k))[1])
    monkeypatch.setattr(khoi_dong, "nap_app", lambda d: (order.append(("nap", os.environ.get("FOCUSDESK_STORE"))), None)[1])
    monkeypatch.setattr(khoi_dong, "chay_server", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("stop")))
    assert khoi_dong.main() == 1
    assert order == ["chep", ("nap", None)] and (local / "Packages/FocusDesk.Store_abc/LocalState/da-chep.json").is_file()

    # FOCUSDESK_DATA bypasses chep_mot_lan
    order.clear()
    monkeypatch.setenv("FOCUSDESK_DATA", str(tmp_path / "override"))
    assert khoi_dong.main() == 1
    assert order == [("nap", None)]

    # nap_app sets FOCUSDESK_STORE=1 in a package and pops it outside
    out_in = _run("""
        import goi_store
        goi_store.ten_goi = lambda: "FocusDesk.Store_abc"
        khoi_dong.nap_app(d)
        print(os.environ.get("FOCUSDESK_STORE", ""))
    """, tmp_path / "pkg")
    assert out_in.returncode == 0 and out_in.stdout.strip() == "1", out_in.stderr

    out_out = _run("""
        import goi_store
        goi_store.ten_goi = lambda: None
        khoi_dong.nap_app(d)
        print(os.environ.get("FOCUSDESK_STORE", "NONE"))
    """, tmp_path / "exe", FOCUSDESK_STORE="1")
    assert out_out.returncode == 0 and out_out.stdout.strip() == "NONE", out_out.stderr


def test_one_version_in_the_app_and_in_the_installer():
    """Windows and Linux are one release: the number is written in api_desktop.py and may not drift anywhere else."""
    import re
    goc = DAY.parents[1]
    so = lambda p, mau: re.search(mau, (goc / p).read_text(encoding="utf-8"), re.M)[1]
    ban = so("backend/app/api_desktop.py", r'^VERSION = "([\d.]+)"')
    assert so("packaging/app/focusdesk.iss", r'^#define PhienBan "([\d.]+)"') == ban
    assert so("backend/app/main.py", r'"ok": True, "version": "([\d.]+)"') == ban
    assert so("packaging/app/focusdesk.iss", r'^#define TenBan "(.+)"') == so("backend/app/api_desktop.py", r'^VERSION_NAME = "(.+?)"')
    assert tuple(map(int, ban.split("."))) >= (1, 0, 0)  # the public numbering starts at 1.0.0

