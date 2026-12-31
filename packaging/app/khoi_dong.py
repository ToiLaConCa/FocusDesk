"""Trình khởi động của bản cài đặt: một tiến trình, một cửa sổ, server chỉ nghe trên 127.0.0.1.

  python khoi_dong.py               mở cửa sổ như app bình thường
  python khoi_dong.py --self-test   không mở cửa sổ; học thử một buổi trên dữ liệu tạm rồi thoát mã 0 nếu đạt (dùng sau mỗi lần build)
  python khoi_dong.py --dat-lai-pin   quên cả PIN lẫn mã khôi phục: bỏ PIN, dữ liệu học giữ nguyên
"""
import argparse, concurrent.futures, json, logging, multiprocessing, os, secrets, socket, subprocess, sys, tempfile, threading, time, urllib.request, webbrowser
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import parse_qs

import goi_store

TEN = "FocusDesk-Thu" if sys.platform == "linux" else "FocusDesk"      # tên thư mục dữ liệu. Linux giữ tên của bản thử, vì dữ liệu đang học nằm ở đó
CHO_TAT = 5                    # giây: chờ yêu cầu đang dở khi đóng cửa sổ. Việc tạo câu chưa xong thì lần mở sau làm tiếp

def thu_muc_du_lieu() -> Path:
    """Dữ liệu người học nằm trong thư mục riêng của người dùng, KHÔNG nằm trong thư mục cài đặt."""
    return goi_store.thu_muc_du_lieu(TEN)

def cho_phep_tieng() -> None:
    """Nhân trình duyệt chặn mọi tiếng cho tới lần bấm đầu tiên. Đặt trước khi cửa sổ được tạo."""
    co = "--autoplay-policy=no-user-gesture-required"
    for ten in ("QTWEBENGINE_CHROMIUM_FLAGS", "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"):
        os.environ[ten] = f"{os.environ.get(ten, '')} {co}".strip()

def nap_app(d: Path):
    """App thật ở chế độ máy tính (CONTRACT C31). Biến môi trường phải đặt trước lần import backend đầu tiên."""
    os.environ.update(FOCUSDESK_DESKTOP="1", AI_ENABLED="0", AI_PROVIDER="offline", DATA_DIR=str(d), QT_API="pyside6")
    os.environ.pop("BACKUP_DIR", None)
    if goi_store.ten_goi(): os.environ["FOCUSDESK_STORE"] = "1"
    else: os.environ.pop("FOCUSDESK_STORE", None)
    if not getattr(sys, "frozen", False): sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from backend.app.main import app
    return app

def thieu_webview2() -> bool:
    """Windows thiếu WebView2 thì pywebview âm thầm chuyển sang nhân Internet Explorer cũ, giao diện sẽ hỏng. Phải tự kiểm tra trước."""
    if os.name != "nt": return False
    import winreg
    k = "Microsoft\\EdgeUpdate\\Clients\\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    for goc, duong in ((winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\" + k), (winreg.HKEY_CURRENT_USER, "Software\\" + k)):
        try:
            with winreg.OpenKey(goc, duong) as h:
                if winreg.QueryValueEx(h, "pv")[0] not in (None, "", "0.0.0.0"): return False
        except OSError: pass
    return True

def bao_loi(noi_dung):
    """Bản đóng gói không có console, nên lỗi phải hiện thành hộp thoại chứ không được im lặng."""
    if os.name == "nt":
        import ctypes; ctypes.windll.user32.MessageBoxW(None, noi_dung, TEN, 0x10)
    else:
        import shutil, subprocess
        if sys.stderr: print(noi_dung, file=sys.stderr)
        if shutil.which("notify-send"): subprocess.run(["notify-send", "-a", TEN, TEN, noi_dung], check=False)

class ChiCuaSoNay:
    """Chỉ cửa sổ của app gọi được server: đúng Host và có cookie sinh ngẫu nhiên mỗi lần mở."""
    def __init__(self, app, khoa, cong, viec):
        self.app, self.khoa, self.host, self.viec = app, khoa, {f"127.0.0.1:{cong}"}, viec
    def dung(self, x): return secrets.compare_digest(x.encode(), self.khoa.encode())
    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"): return await self.app(scope, receive, send)
        h = {k.decode().lower(): v.decode("latin-1") for k, v in scope["headers"]}
        ck = SimpleCookie(h.get("cookie", "")); co = ck["fd"].value if "fd" in ck else ""
        if h.get("host") in self.host:
            if self.dung(co) and scope["path"] in self.viec:                                # /__hien: bản mở sau nhờ hiện cửa sổ lên; /__dong: nút Đóng app
                threading.Thread(target=self.viec[scope["path"]], daemon=True).start()      # có thể phải chờ cửa sổ: không giữ server lại
                await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json")]})
                return await send({"type": "http.response.body", "body": b"{}"})
            if self.dung(co): return await self.app(scope, receive, send)
            q = parse_qs(scope["query_string"].decode("latin-1")).get("fd", [""])[0]
            if scope["type"] == "http" and scope["path"] == "/" and self.dung(q):          # lần mở đầu tiên: đổi khoá trên địa chỉ thành cookie
                await send({"type": "http.response.start", "status": 303, "headers": [
                    (b"location", b"/"), (b"set-cookie", f"fd={self.khoa}; Path=/; HttpOnly; SameSite=Strict".encode())]})
                return await send({"type": "http.response.body", "body": b""})
        if scope["type"] == "websocket": return await send({"type": "websocket.close", "code": 1008})
        await send({"type": "http.response.start", "status": 403, "headers": [(b"content-type", b"text/plain")]})
        await send({"type": "http.response.body", "body": b"forbidden"})

def khoa_mot_ban(tep: Path):
    """Giữ khoá để không mở hai bản cùng lúc. Trả về None nếu đã có bản đang chạy."""
    f = open(tep, "a+")
    try:
        if os.name == "nt":
            import msvcrt; f.seek(0); msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl; fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close(); return None

def chay_server(app, khoa, hien, dong=lambda: None):
    import uvicorn
    s = socket.socket(); s.bind(("127.0.0.1", 0)); cong = s.getsockname()[1]          # cổng trống bất kì
    # log_config=None: bản --windowed trên Windows có sys.stderr = None, cấu hình log mặc định của uvicorn sẽ làm app chết khi mở
    sv = uvicorn.Server(uvicorn.Config(ChiCuaSoNay(app, khoa, cong, {"/__hien": hien, "/__dong": dong}), log_config=None, access_log=False, timeout_graceful_shutdown=CHO_TAT - 1))
    t = threading.Thread(target=sv.run, kwargs={"sockets": [s]}, daemon=True); t.start()
    han = time.time() + 20
    while not sv.started:
        if time.time() > han or not t.is_alive(): raise RuntimeError("server không khởi động được")
        time.sleep(.05)
    return sv, t, cong

def goi(cong, khoa, duong):
    r = urllib.request.Request(f"http://127.0.0.1:{cong}{duong}", headers={"Cookie": f"fd={khoa}"})
    with urllib.request.urlopen(r, timeout=5) as p: return p.read()

def tu_kiem_tra() -> int:
    """Hai lượt, mỗi lượt một tiến trình với một cổng mới, trên một thư mục trống. Không bao giờ chạy trên dữ liệu đang có."""
    d = Path(os.environ.get("FOCUSDESK_DATA") or tempfile.mkdtemp(prefix="focusdesk-tu-kiem-"))
    if (d / "moodlearn.db").exists() or (d / "accounts").exists(): return ket_thuc_tu_kiem(1, f"{d} đang có dữ liệu, không tự kiểm tra ở đây")
    lenh = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, str(Path(__file__).resolve())]
    for luot in ("1", "2"):
        ma = subprocess.run([*lenh, "--luot", luot], env={**os.environ, "FOCUSDESK_DATA": str(d)}, timeout=300).returncode
        if ma: return ma
    return ket_thuc_tu_kiem(0, "đạt")

def dat_lai_pin(d: Path) -> int:
    """PIN chỉ khoá app, không mã hoá dữ liệu, nên bỏ file PIN đi là đủ. Lần mở sau app hỏi đặt PIN mới."""
    tep = d / "accounts" / "user-0" / "pin.json"
    if not tep.exists(): bao_loi(f"Không có mã PIN nào ở {d}."); return 1
    khoa_tep = khoa_mot_ban(d / "dang_chay.lock")
    if khoa_tep is None: bao_loi("FocusDesk đang mở. Hãy đóng app rồi chạy lại lệnh này."); return 3
    tep.unlink(); khoa_tep.close()
    bao_loi("Đã bỏ mã PIN. Dữ liệu học giữ nguyên. Mở FocusDesk để đặt mã PIN mới."); return 0

def ket_thuc_tu_kiem(ma: int, loi_nhan: str) -> int:
    logging.info("self-test: %s", loi_nhan)
    if sys.stderr: print("Self-test:", loi_nhan, file=sys.stderr)
    return ma

def tat(sv, t) -> None:
    sv.should_exit = True; t.join(CHO_TAT)

def sua_tai_tep() -> None:
    """Hộp "Lưu tệp" của pywebview gọi download.setPath, hàm đã bị bỏ ở Qt 6: bấm lưu mà không có tệp nào. Tên gợi ý cũng sai, vì nó lấy từ địa chỉ blob."""
    from qtpy.QtCore import QStandardPaths
    from webview.platforms import qt as nen

    def luu(cua_so, tai):
        thu_muc = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation) or Path.home())
        duong, _ = nen.QFileDialog.getSaveFileName(cua_so, "Lưu tệp", str(thu_muc / (tai.suggestedFileName() or "ghi-chu.md")))
        if not duong: return tai.cancel()
        tai.setDownloadDirectory(str(Path(duong).parent)); tai.setDownloadFileName(Path(duong).name); tai.accept()
    nen.BrowserView.on_download_requested = luu

def sua_chon_tep() -> None:
    """Hộp chọn tệp của máy có thể mở ở mục "Gần đây", nơi tệp vừa tải về không có mặt. Mở ở Downloads, sau đó ở thư mục chọn lần trước."""
    from qtpy.QtCore import QMimeDatabase, QStandardPaths
    from webview.platforms import qt as nen
    noi = {"o": QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation) or str(Path.home())}

    def duoi(loai):                                                  # accept của ô chọn: ".pdf" hoặc "image/png"
        return ["*" + loai] if loai.startswith(".") else list(QMimeDatabase().mimeTypeForName(loai).globPatterns())

    def chon(trang, kieu, cu, nhan):
        mau = [m for loai in nhan for m in duoi(loai)]
        loc = f"Tệp dùng được ({' '.join(dict.fromkeys(x for m in mau for x in (m, m.upper())))});;Mọi tệp (*)" if mau else "Mọi tệp (*)"
        cua_so = nen.QApplication.activeWindow()
        if kieu == type(kieu).FileSelectOpenMultiple: tep, _ = nen.QFileDialog.getOpenFileNames(cua_so, "Chọn tệp", noi["o"], loc)
        else: tep = [t for t in nen.QFileDialog.getOpenFileName(cua_so, "Chọn tệp", noi["o"], loc)[:1] if t]
        if tep: noi["o"] = str(Path(tep[0]).parent)
        return list(tep)                                             # bấm Cancel: danh sách rỗng
    nen.BrowserView.WebPage.chooseFiles = chon

def icon_cua_so():
    """Chỉ Linux cần đưa hình vào. Trên Windows cửa sổ tự lấy icon của FocusDesk.exe, và đưa PNG vào thì pywebview hỏng lúc mở cửa sổ."""
    return str(Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "icon" / "focusdesk-256.png") if sys.platform == "linux" else None

def main():
    multiprocessing.freeze_support()
    p = argparse.ArgumentParser(); p.add_argument("--self-test", action="store_true"); p.add_argument("--dat-lai-pin", action="store_true"); p.add_argument("--luot", type=int, choices=(1, 2), help=argparse.SUPPRESS); a = p.parse_args()
    if a.self_test: return tu_kiem_tra()
    if a.dat_lai_pin: return dat_lai_pin(thu_muc_du_lieu())
    if not a.luot and thieu_webview2():
        if goi_store.ten_goi():
            if goi_store.hoi_co_khong("Máy này thiếu Microsoft Edge WebView2 Runtime, phần FocusDesk cần để hiện cửa sổ. Mở trang tải của Microsoft?", TEN):
                webbrowser.open("https://developer.microsoft.com/microsoft-edge/webview2/")
            return 2
        bao_loi("Máy này thiếu Microsoft Edge WebView2 Runtime. Hãy chạy lại bộ cài FocusDesk khi có mạng, hoặc tải WebView2 từ trang của Microsoft."); return 2
    d = thu_muc_du_lieu()
    if not a.luot and goi_store.ten_goi() and not os.environ.get("FOCUSDESK_DATA"):
        if (ma := goi_store.chep_mot_lan(goi_store.thu_muc_cu(TEN), d, bao=bao_loi)): return ma
        d.mkdir(parents=True, exist_ok=True)
    (d / "logs").mkdir(exist_ok=True)
    logging.basicConfig(filename=d / "logs" / "focusdesk.log", level=logging.INFO, encoding="utf-8", format="%(asctime)s %(levelname)s %(message)s")
    khoa_tep = khoa_mot_ban(d / "dang_chay.lock")
    if khoa_tep is None:                                             # đã mở rồi: nhờ bản kia hiện cửa sổ lên
        try: i = json.loads((d / "dang_chay.json").read_text()); goi(i["cong"], i["khoa"], "/__hien")
        except Exception: logging.exception("không gọi được bản đang chạy")
        return 3
    try:
        if a.luot:
            import tu_kiem_tra as tk; tk.chan_mang()
        cua_so = concurrent.futures.Future(); khoa = secrets.token_urlsafe(32)
        sv, t, cong = chay_server(nap_app(d), khoa, lambda: cua_so.done() and (cua_so.result().restore(), cua_so.result().show()),
                                  lambda: cua_so.result().destroy())       # server có trước cửa sổ: lệnh đóng tới sớm thì chờ cửa sổ
        if a.luot:
            try: kq = tk.chay(tk.Goi(cong, khoa), d, a.luot)
            except tk.Sai as e: return ket_thuc_tu_kiem(1, f"KHÔNG đạt ở lượt {a.luot}: {e}")
            finally: tat(sv, t)
            logging.info("self-test lượt %s: %s", a.luot, kq); return 0
        tep = d / "dang_chay.json"; tep.write_text(json.dumps({"cong": cong, "khoa": khoa}))
        if os.name != "nt": tep.chmod(0o600)
        cho_phep_tieng()
        import webview
        if sys.platform == "linux": sua_tai_tep(); sua_chon_tep()        # Windows dùng hộp chọn của WebView2
        webview.settings["ALLOW_DOWNLOADS"] = True                   # xuất ghi chú ra file .md
        cua_so.set_result(webview.create_window("FocusDesk Thử" if sys.platform == "linux" else "FocusDesk", f"http://127.0.0.1:{cong}/?fd={khoa}", width=1280, height=780, min_size=(900, 600),
                                             background_color="#03060d"))   # màu đầu phim (--film-dark): không chớp trắng trước khi trang hiện
        # Mỗi lần mở là một cổng khác nên trình duyệt coi là trang khác: không để nó giữ gì lại, nếu không bản sao cũ chất đống.
        webview.start(gui="qt" if sys.platform == "linux" else None, private_mode=True, icon=icon_cua_so())
        tep.unlink(missing_ok=True); tat(sv, t)
        from backend.app.desktop_home import finish_erase
        try: finish_erase(d)                                         # bấm "Xóa toàn bộ dữ liệu" thì xóa ngay lúc đóng
        except OSError: logging.exception("chưa xóa hết, lần mở sau xóa tiếp")
        return 0
    except Exception as e:
        logging.exception("lỗi khi khởi động")
        if a.luot: return ket_thuc_tu_kiem(1, f"KHÔNG đạt ở lượt {a.luot}, xem {d / 'logs' / 'focusdesk.log'}")
        bao_loi(f"FocusDesk không mở được. {e if isinstance(e, RuntimeError) else ''}\nChi tiết nằm trong file:\n{d / 'logs' / 'focusdesk.log'}")
        return 1

if __name__ == "__main__":
    ma = main()
    logging.shutdown()
    for luong in (sys.stdout, sys.stderr): luong and luong.flush()
    os._exit(ma)                                                     # luồng đang tạo câu không được giữ tiến trình lại sau khi cửa sổ đã đóng
