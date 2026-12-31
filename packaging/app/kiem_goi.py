"""Kiểm gói sau khi build: liệt kê mọi tệp và mọi mô-đun nằm trong tệp chạy, báo lỗi khi thấy thứ không được phát hành.

  python kiem_goi.py ra/dist/FocusDesk      ghi danh sách vào ra/danh_sach_goi.txt; thoát mã 1 nếu có lỗi
"""
import hashlib
import re
import sys
import zipfile
from pathlib import Path

AI = ("openai", "anthropic", "ollama", "httpx", "keyring", "google.generativeai", "google.genai", "google_genai", "google_generativeai",
      "backend.app.ai_service", "backend.app.ai_guard", "backend.app.ai_config", "backend.app.api_ai")
THU = ("pytest", "_pytest", "tests", "playwright")
TEP_CAM = (
    (re.compile(r"(^|/)\.env($|[./])"), "tệp cấu hình .env"),
    (re.compile(r"\.(db|sqlite3?)(-wal|-shm|-journal)?$"), "database"),
    (re.compile(r"(^|/)\.(git|worktrees|data-dir|focusdesk-vault)($|/)"), "tệp của repo"),
    (re.compile(r"\.(key|pfx|p12)$|(^|/)id_(rsa|ed25519)"), "khoá"),
    (re.compile(r"^(_internal/)?data/"), "dữ liệu"),
    (re.compile(r"(?<!/docx/templates/default)(?<!/pptx/templates/default)(?<!^privacy)(?<!^_internal/privacy)\.(pdf|docx?|pptx?|xlsx?|epub|odt|md|log)$"), "tài liệu hoặc nhật ký"),
    (re.compile(r"/views/(ai-settings|chatbot)\.|\.map$"), "giao diện không dùng tới"),
    (re.compile(r"(^|/)(tests|kiem_tra)/|(^|/)(test_[^/]*|conftest|cham)\.py$|(^|/)cau_(da_cham|moi)\.csv$"), "test"),
)

CUA_SO = ("/QtWebEngineCore.", "/QtWebEngineWidgets.", "/libQt6WebEngineCore.so", "/QtWebEngineProcess", "/icudtl.dat", "/platforms/libqxcb.so", "/platforms/libqwayland")      # bản Linux: thiếu một thứ là app không mở được cửa sổ


# Phần Qt mà cửa sổ cần, tất cả đều dùng được theo LGPL 3. Ngoài danh sách này là thừa, và Charts, Graphs, Quick3D, VirtualKeyboard... chỉ có GPL.
QT_DUOC_GIU = {"Core", "DBus", "Gui", "Network", "OpenGL", "OpenGLWidgets", "Positioning", "PrintSupport", "Qml", "QmlMeta", "QmlModels", "QmlWorkerScript", "Quick", "QuickWidgets",
               "Svg", "WebChannel", "WebEngineCore", "WebEngineWidgets", "Widgets", "XcbQpa", "WaylandClient", "WlShellIntegration", "EglFSDeviceIntegration", "EglFsKmsSupport", "EglFsKmsGbmSupport"}


def qt_thua(t: str) -> bool:
    """Phần Qt không nằm trong danh sách được giữ. focusdesk.spec bỏ nó ra, tim_loi kiểm lại."""
    ten = re.search(r"(?:^|/)(?:libQt6|PySide6/Qt)(\w+?)(?:\.abi3)?\.(?:so|pyd|dll)", t)
    return bool(ten and ten[1] not in QT_DUOC_GIU) or bool(re.search(r"PySide6/Qt/(qml|plugins/qmltooling)/|virtualkeyboard|qtposition_nmea", t))


def ucrt(t: str) -> bool:
    """Universal C Runtime: Windows 10 trở lên có sẵn và luôn dùng bản của máy, nên không phát kèm."""
    return bool(re.search(r"(?:^|[/\\])(?:api-ms-win-[\w-]+|ucrtbase)\.dll$", t, re.I))


def cach_viet(nha: str) -> set[bytes]:
    """Mọi cách viết thư mục nhà của người build: / hay \\, \\ viết đôi trong JSON, và UTF-16 trong tệp Windows."""
    return {k.encode(ma) for k in (nha, nha.replace("\\", "/"), nha.replace("\\", "\\\\")) for ma in ("utf-8", "utf-16-le")}


DUONG_DAN = cach_viet(str(Path.home()))
# Tệp nguyên bản trên PyPI, tác giả của nó cũng build trên GitHub nên mang sẵn C:\\Users\\runneradmin. Chỉ miễn đúng những tệp này.
TEP_PYPI = {"238fe0ce24300b3aea17265ff65d2d83373a7bc2837f722d7d3ec66659b9b8f7",  # pydantic_core 2.27.1, cp313 win_amd64
            "1d4332a447cab13dec8e3a533ad579e0e562b79e40822c931f33769758fc7156"}  # cryptography 50.0.2, _rust.pyd, cp311-abi3 win_amd64
KHOA = re.compile(rb"AIza[0-9A-Za-z_-]{35}|sk-(?:proj-|ant-[a-z0-9]+-)?[A-Za-z0-9_]{32,}|gh[pousr]_[A-Za-z0-9]{36}")


def tim_trong_noi_dung(ten: str, noi_dung: bytes) -> list[str]:
    """Thứ lộ ra máy hoặc khoá của người build, dù tên tệp trông vô hại."""
    cua_ho = hashlib.sha256(noi_dung).hexdigest() in TEP_PYPI
    loi = [f"đường dẫn máy build: {ten}"] if not cua_ho and any(d in noi_dung for d in DUONG_DAN) else []
    return loi + ([f"API key: {ten}"] if KHOA.search(noi_dung) else [])


def doc_noi_dung(thu_muc: Path, tep: list[str]) -> list[str]:
    loi = []
    for t in tep:
        loi += tim_trong_noi_dung(t, (thu_muc / t).read_bytes())
        if zipfile.is_zipfile(thu_muc / t):                                 # nén rồi thì không thấy chữ bên trong: mở ra đọc
            with zipfile.ZipFile(thu_muc / t) as z:
                loi += [x for m in z.namelist() for x in tim_trong_noi_dung(f"{t}/{m}", z.read(m))]
    return loi


def _thuoc(ten: str, nhom: tuple[str, ...]) -> bool:
    return any(ten == g or ten.startswith(g + ".") for g in nhom)


def tim_loi(tep: list[str], mo_dun: list[str]) -> list[str]:
    """Mỗi tệp hoặc mô-đun bị cấm cho đúng một dòng lỗi."""
    loi = []
    for goc in tep:
        t = goc.replace("\\", "/")
        thap = t.lower()
        ly_do = next((ten for mau, ten in TEP_CAM if mau.search(thap)), None)
        phan = thap.removeprefix("_internal/").split("/")
        if not ly_do and (_thuoc(re.split(r"-\d", phan[0])[0], AI) or _thuoc(".".join(phan[:2]), AI)):
            ly_do = "thư viện AI"
        if not ly_do and qt_thua(t):
            ly_do = "phần Qt không dùng tới"
        if ucrt(t):
            ly_do = "Universal C Runtime, Windows đã có sẵn"
        if re.search(r"(^|/)PyQt\d", t.replace("\\", "/")):
            ly_do = "PyQt chỉ có GPL hoặc bản trả tiền"
        if ly_do:
            loi.append(f"{ly_do}: {t}")
    loi += [f"{'thư viện AI' if _thuoc(m, AI) else 'test'} (trong tệp chạy): {m}" for m in mo_dun if _thuoc(m, AI + THU)]
    if not any("/GIAY_PHEP/" in t.replace("\\", "/") for t in tep):
        loi.append("thiếu thư mục GIAY_PHEP của dữ liệu từ")
    for ten in ("LICENSE", "NOTICE", "PRIVACY.md"):
        if not any(t.replace("\\", "/") in (ten, f"_internal/{ten}") for t in tep):
            loi.append(f"thiếu {ten} của FocusDesk")
    if not any(t.replace("\\", "/").endswith("/GIAY_PHEP/NGUON.txt") for t in tep):
        loi.append("thiếu GIAY_PHEP/NGUON.txt của dữ liệu từ")
    for ten in ("THU_VIEN.txt", "TOAN_VAN.txt"):
        if not any(t.replace("\\", "/").endswith(f"/GIAY_PHEP/{ten}") for t in tep):
            loi.append(f"thiếu {ten} trong GIAY_PHEP: chạy giay_phep.py")
    if not any(re.search(r"/cryptography/hazmat/bindings/_rust(?:\.[^/]+)?\.(?:so|pyd)$", t.replace("\\", "/")) for t in tep):
        loi.append("thiếu phần nhị phân _rust của cryptography")
    if not any(t.replace("\\", "/").endswith("/frontend/index.html") for t in tep):
        loi.append("thiếu giao diện frontend/")
    if any(re.search(r"\.so($|\.)", t) for t in tep):
        loi += [f"thiếu phần cửa sổ: {c}" for c in CUA_SO if not any(c in t for t in tep)]
    return loi


def con_cho_trong(goc: Path) -> list[str]:
    """Chỗ [CẦN ĐIỀN] mà người dùng sẽ đọc thấy trong app."""
    return [f"còn chỗ [CẦN ĐIỀN]: {t}" for t in ("PRIVACY.md", "backend/app/api_desktop.py") if "[CẦN ĐIỀN" in (goc / t).read_text(encoding="utf-8")]


def mo_dun_trong_exe(thu_muc: Path) -> tuple[list[str], list[str]]:
    """Mã Python thuần không nằm thành tệp mà nằm trong tệp chạy, nên phải mở nó ra xem: tên mô-đun, và lỗi trong nội dung."""
    from PyInstaller.archive.readers import PKG_ITEM_PYZ, CArchiveReader
    exe = next((thu_muc / t for t in ("FocusDesk.exe", "FocusDesk") if (thu_muc / t).is_file()), None)
    if exe is None:
        raise FileNotFoundError(f"không thấy tệp chạy FocusDesk trong {thu_muc}")
    goi = CArchiveReader(str(exe))
    ten, loi = [], []
    for muc, (*_, loai) in goi.toc.items():
        ten.append(muc)
        if loai != PKG_ITEM_PYZ:
            loi += tim_trong_noi_dung(f"{muc} (trong tệp chạy)", goi.extract(muc) or b"")
            continue
        pyz = goi.open_embedded_archive(muc)
        for m in pyz.toc:
            ten.append(m)
            loi += tim_trong_noi_dung(f"{m} (trong tệp chạy)", pyz.extract(m, raw=True) or b"")
    return ten, loi


def main(thu_muc: Path) -> int:
    for luong in (sys.stdout, sys.stderr):
        luong.reconfigure(encoding="utf-8", errors="replace")               # console Windows không in được tiếng Việt
    tep = sorted(p.relative_to(thu_muc).as_posix() for p in thu_muc.rglob("*") if p.is_file())
    loi = tim_loi(tep, [])
    try:
        mo_dun, lo = mo_dun_trong_exe(thu_muc)
        mo_dun.sort()
    except Exception as e:
        mo_dun, lo = [], []
        loi.append(f"không đọc được tệp chạy: {e}")
    loi = tim_loi(tep, mo_dun) + [x for x in loi if x.startswith("không đọc được")] + lo + doc_noi_dung(thu_muc, tep) + con_cho_trong(Path(__file__).resolve().parents[2])
    mb = sum((thu_muc / t).lstat().st_size for t in tep) / 1e6
    ds = thu_muc.parent.parent / "danh_sach_goi.txt"
    ds.write_text("\n".join([*tep, "", "== mô-đun trong tệp chạy ==", *mo_dun]) + "\n", encoding="utf-8")
    print(f"{len(tep)} tệp, {len(mo_dun)} mô-đun, {mb:.0f} MB. Danh sách: {ds}")
    for x in loi:
        print("KHÔNG ĐƯỢC PHÁT HÀNH:", x)
    print("Kiểm gói:", "HỎNG" if loi else "đạt")
    return 1 if loi else 0


if __name__ == "__main__":
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_dir():
        sys.exit("Cách dùng: python kiem_goi.py <thư mục FocusDesk đã build>")
    sys.exit(main(Path(sys.argv[1]).resolve()))
