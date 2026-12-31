"""Ghi giấy phép của mọi thư viện nằm trong gói vào GIAY_PHEP của gói; màn Giới thiệu đọc thư mục đó.

  python giay_phep.py ra/dist/FocusDesk      THU_VIEN.txt: danh sách và những chỗ chưa chắc; TOAN_VAN.txt: toàn văn

Danh sách lấy từ chính gói vừa build, không gõ tay: thư viện Python theo mô-đun trong tệp chạy, thư viện hệ thống theo tệp .so.
"""
import json
import re
import subprocess
import sys
from importlib import metadata
from pathlib import Path

from kiem_goi import mo_dun_trong_exe

DAY = Path(__file__).resolve().parent
KHO = Path("/usr/share/licenses")
QT = "LGPL-3.0-only"                                                           # chọn LGPL trong ba giấy phép mà PySide6 cho chọn
CHUA_RO = "CHƯA RÕ"
# pacman ghi các giấy phép cạnh nhau mà không nói phải theo TẤT CẢ hay được CHỌN MỘT. Những gói này đã đọc lời ghi của chính tác giả: gói -> (giấy phép, đọc ở đâu).
DA_DOC = {
    "gmp": ("LGPL-3.0-or-later OR GPL-2.0-or-later", "gmp.h"), "libidn2": ("LGPL-3.0-or-later OR GPL-2.0-or-later", "idn2.h"),
    "krb5": ("MIT, kèm vài phần BSD; một tệp cho chọn BSD hoặc GPL-2.0-or-later", "LICENSE của gói"),
    "lame": ("LGPL-2.0-or-later", "lame.h; nhãn của pacman ghi -only"),
    "util-linux-libs": ("LGPL-2.1-or-later", "blkid.h, libmount.h; các nhãn khác của pacman là của phần không nằm trong gói này"),
    "zstd": ("BSD-3-Clause OR GPL-2.0-only", "zstd.h; FocusDesk chọn BSD-3-Clause"),
}
KE_RA = "; "                                                                   # nối các nhãn chưa rõ là "và" hay "hoặc"
# Thư viện C mà bánh xe Pillow mang theo ở pillow.libs/: đầu tên tệp -> (tên, giấy phép). Theo LICENSE và SBOM của Pillow 13.0.0.
TRONG_PILLOW = {
    "libXau": ("libXau", "MIT-open-group"), "libavif": ("libavif (kèm AOM, dav1d, libyuv)", "BSD-2-Clause, BSD-3-Clause"),
    "libbrotli": ("Brotli", "MIT"), "libfreetype": ("FreeType", "FTL"), "libharfbuzz": ("HarfBuzz", "MIT"),
    "libjpeg": ("libjpeg-turbo", "IJG, BSD-3-Clause"), "liblcms2": ("Little CMS 2", "MIT"), "liblzma": ("xz (liblzma)", "0BSD"),
    "libopenjp2": ("OpenJPEG", "BSD-2-Clause"), "libpng": ("libpng", "libpng-2.0"), "libsharpyuv": ("libwebp", "BSD-3-Clause"),
    "libtiff": ("libtiff", "libtiff (kiểu MIT)"), "libwebp": ("libwebp", "BSD-3-Clause"), "libxcb": ("libxcb", "X11"), "libzstd": ("Zstandard", "BSD-3-Clause"),
}
# Nằm hẳn trong một tệp khác nên không dò được bằng tên tệp.
NAM_SAN = {
    "pillow": "raqm: MIT; FriBiDi: LGPL-2.1-or-later; zlib-ng: Zlib; SBOM còn ghi libimagequant: GPL-3.0-or-later, không thấy tệp riêng",
    "lxml": "libxml2, libxslt, libexslt: MIT; zlib: Zlib; libiconv: LGPL-2.1",
    "argon2-cffi-bindings": "Argon2: CC0-1.0 OR Apache-2.0",
    "cryptography": "OpenSSL 4.0.3: Apache-2.0",
}


def _kiem_tra_openssl(d: metadata.Distribution) -> None:
    """Báo lỗi ngay nếu OpenSSL trong wheel cryptography vừa cài khác với số phiên bản ghi ở NAM_SAN."""
    match = re.search(r"OpenSSL\s+([^\s:]+)", NAM_SAN["cryptography"])
    ban_ghi = match.group(1) if match else ""
    sbom = next((f for f in d.files or [] if str(f).replace("\\", "/").endswith("/sboms/sbom.json")), None)
    if sbom is None:
        raise RuntimeError(f"Thiếu sboms/sbom.json trong cryptography {d.version}, không đối chiếu được OpenSSL {ban_ghi}.")
    du_lieu = json.loads(Path(d.locate_file(sbom)).read_text(encoding="utf-8"))
    ban_thuc = next((c.get("version") for c in du_lieu.get("components", []) if str(c.get("name", "")).lower() == "openssl"), None)
    if ban_thuc != ban_ghi:
        raise RuntimeError(f"OpenSSL trong cryptography {d.version} là {ban_thuc!r}, khác với {ban_ghi!r} ghi trong NAM_SAN.")


# Thư viện Python không ghi giấy phép trong phần mô tả. Đã đọc tệp LICENSE trong gói của nó.
DOC_LICENSE = {"clr_loader": "MIT", "clr-loader": "MIT"}


def giay_phep_python(d: metadata.Distribution) -> str:
    m = d.metadata
    nhan = [c.split(" :: ")[-1] for c in m.get_all("Classifier") or [] if c.startswith("License :: ")]
    return m.get("License-Expression") or ", ".join(nhan) or (m.get("License") or DOC_LICENSE.get(m["Name"].lower(), CHUA_RO)).splitlines()[0]


def thu_vien_python(mo_dun: set[str], tep: list[str]) -> list[metadata.Distribution]:
    """Thư viện có ít nhất một mô-đun trong tệp chạy hoặc một tệp trong gói."""
    co = {m.split(".")[0] for m in mo_dun} | {t.removeprefix("_internal/").split("/")[0].split(".")[0] for t in tep}
    ra = {}
    for goi, cac_ten in metadata.packages_distributions().items():
        for ten in cac_ten if goi in co else ():
            ra[ten.lower()] = metadata.distribution(ten)
    return [ra[k] for k in sorted(ra)]


def pacman(*lenh: str) -> str:
    try:
        return subprocess.run(["pacman", *lenh], capture_output=True, text=True, env={"LC_ALL": "C", "PATH": "/usr/bin"}).stdout.strip()
    except OSError:
        return ""


def thu_vien_he_thong(goi: Path) -> dict[str, tuple[str, str, list[str]]]:
    """Tên gói của hệ điều hành -> (phiên bản, giấy phép, các tệp .so)."""
    ra: dict[str, tuple[str, str, list[str]]] = {}
    for f in sorted((goi / "_internal").glob("*.so*")):
        if f.is_symlink() or ".cpython-" in f.name or f.name.startswith("libpython"):
            continue
        ten = next((x for thu_muc in ("", "pulseaudio/") for x in pacman("-Qoq", f"/usr/lib/{thu_muc}{f.name}").splitlines()), f.name)
        if ten not in ra:
            tin = dict(x.split(":", 1) for x in pacman("-Qi", ten).splitlines() if ":" in x)
            tin = {k.strip(): v.strip() for k, v in tin.items()}
            phep = f"{DA_DOC[ten][0]} (theo {DA_DOC[ten][1]})" if ten in DA_DOC else KE_RA.join(tin.get("Licenses", CHUA_RO).split("  "))
            ra[ten] = (tin.get("Version", "?"), phep, [])
        ra[ten][2].append(f.name)
    return ra


def thu_vien_kem(goi: Path) -> dict[str, tuple[str, list[str]]]:
    """Thư viện C nằm trong thư mục .libs của một thư viện Python: tên -> (giấy phép, các tệp)."""
    ra: dict[str, tuple[str, list[str]]] = {}
    for f in sorted((goi / "_internal").glob("*.libs/*.so*")):
        ten, phep = next((v for k, v in TRONG_PILLOW.items() if f.parent.name == "pillow.libs" and f.name.startswith(k)), (f.name, CHUA_RO))
        ra.setdefault(ten, (phep, []))[1].append(f.name)
    return ra


# Tệp .dll, .pyd không thuộc hệ điều hành mà gói Windows mang theo: đầu tên tệp (chữ thường) -> (tên, giấy phép).
TREN_WINDOWS = {
    "microsoft.web.webview2": ("Microsoft WebView2 SDK (đi kèm pywebview)", "BSD-3-Clause (Microsoft), toàn văn trong TOAN_VAN.txt"), "webview2loader": ("Microsoft WebView2 SDK (đi kèm pywebview)", "BSD-3-Clause (Microsoft), toàn văn trong TOAN_VAN.txt"),
    "webbrowserinterop": ("WebBrowserInterop (đi kèm pywebview)", "BSD-3-Clause, một phần của pywebview: dựng từ interop/mshtml trong kho mã của nó"),
    "python.runtime": ("Python.NET", "MIT"), "clrloader": ("clr-loader", "MIT"),
    "vcruntime": ("Microsoft Visual C++ Runtime", "Microsoft Distributable Code, đi kèm bản Python cho Windows; điều kiện ở cuối giấy phép Python trong TOAN_VAN.txt"), "msvcp": ("Microsoft Visual C++ Runtime", "Microsoft Distributable Code, đi kèm bản Python cho Windows; điều kiện ở cuối giấy phép Python trong TOAN_VAN.txt"),
    "libcrypto": ("OpenSSL", "Apache-2.0"), "libssl": ("OpenSSL", "Apache-2.0"), "sqlite3": ("SQLite", "phạm vi công cộng"), "libffi": ("libffi", "MIT"),
}


def thu_vien_windows(goi: Path) -> dict[str, tuple[str, list[str]]]:
    """Tên -> (giấy phép, các tệp .dll). Không nhận ra thì nói CHƯA RÕ. Tệp trong thư mục của một thư viện Python đã thuộc thư viện đó."""
    trong = goi / "_internal"
    ra: dict[str, tuple[str, list[str]]] = {}
    for f in sorted(trong.rglob("*.dll")):
        ten_tep = f.name.lower()
        if ten_tep.startswith("python3"):
            continue
        ten, phep = next((v for k, v in TREN_WINDOWS.items() if ten_tep.startswith(k)), (f.name, CHUA_RO))
        ra.setdefault(ten, (phep, []))[1].append(f.relative_to(trong).as_posix())
    return ra


def giay_phep_cua_python() -> str:
    """Bản của python.org trên Windows để LICENSE.txt ngay ở gốc."""
    goc = Path(sys.base_prefix)
    return next(p for p in (goc / f"lib/python3.{sys.version_info[1]}/LICENSE.txt", goc / "LICENSE.txt") if p.is_file()).read_text(encoding="utf-8", errors="replace")


def cua_so(goi: Path) -> list[str]:
    if any((goi / "_internal").rglob("*WebView2*.dll")):
        return ["Microsoft Edge WebView2 Runtime: của Microsoft, không nằm trong gói",
                "MicrosoftEdgeWebview2Setup.exe: của Microsoft, để nguyên bản, chỉ nằm trong bộ cài và chỉ chạy khi máy thiếu WebView2. Microsoft cho phép đóng nó kèm app (learn.microsoft.com, WebView2, mục Distribution)"]
    return [f"Qt 6 (Core, Gui, Widgets, Network, Qml, Quick, WebChannel, ...): {QT}", f"Qt WebEngine: {QT}; phần Chromium: nhiều giấy phép, chặt nhất LGPL-2.1", "ICU 73 (đi kèm Qt): Unicode-DFS-2016"]


def main(goi: Path) -> int:
    sys.stdout.reconfigure(encoding="utf-8")                                   # cửa sổ lệnh của Windows không in được tiếng Việt theo mặc định
    tep = [p.relative_to(goi).as_posix() for p in goi.rglob("*") if p.is_file()]
    mo_dun = set(mo_dun_trong_exe(goi)[0])
    python, he_thong = thu_vien_python(mo_dun, tep), thu_vien_he_thong(goi)
    dong = ["FocusDesk, Copyright (C) 2026 ToiLaConCa: GPL-3.0, kèm mã nguồn, không có bảo hành", "", "Thư viện nằm trong gói FocusDesk", "", "== Python =="]
    van = {}
    for d in python:
        ten = d.metadata["Name"]
        phep = QT if ten.lower().startswith(("pyside6", "shiboken6")) else giay_phep_python(d)
        dong.append(f"{ten} {d.version}: {phep}")
        chu = [Path(d.locate_file(f)) for f in d.files or [] if ".dist-info/" in str(f) and any(k in f.name.upper() for k in ("LICEN", "COPYING", "NOTICE"))]
        van[f"{ten} {d.version}"] = "\n\n".join(p.read_text(encoding="utf-8", errors="replace") for p in chu if p.is_file())
        if not van[f"{ten} {d.version}"] and phep != QT:
            dong[-1] += " (thư viện không kèm toàn văn)"
        if ten.lower() in NAM_SAN:
            if ten.lower() == "cryptography":
                _kiem_tra_openssl(d)
            dong.append(f"  nằm sẵn trong {ten}: {NAM_SAN[ten.lower()]}")
    van[f"Python {sys.version.split()[0]}"] = giay_phep_cua_python()
    dong += [f"Python {sys.version.split()[0]}: PSF-2.0", "  nằm sẵn trong Python: OpenSSL 3.5: Apache-2.0; SQLite: phạm vi công cộng; libedit: BSD-3-Clause; zlib: Zlib; libffi: MIT; ...",
             "PyInstaller (phần mở đầu của tệp chạy): GPL-2.0-or-later, có ngoại lệ cho phép đóng gói mọi chương trình",
             "", "== Thư viện C đi kèm Pillow (toàn văn nằm trong phần Pillow) ==", *(f"{ten}: {phep} [{', '.join(cac_tep)}]" for ten, (phep, cac_tep) in sorted(thu_vien_kem(goi).items())),
             "", "== Cửa sổ ==", *cua_so(goi),
             "", "== Phông chữ và hình ==", "Be Vietnam Pro: OFL-1.1", "Playpen Sans: OFL-1.1", "Potta One: OFL-1.1", "Biểu tượng: vẽ riêng cho FocusDesk"]
    if windows := thu_vien_windows(goi):
        dong += ["", "== Thư viện .dll ==", *(f"{ten}: {phep} [{', '.join(cac_tep)}]" for ten, (phep, cac_tep) in sorted(windows.items()))]
    if he_thong:
        dong += ["", "== Thư viện của hệ điều hành (.so) ==",
             "Dấu chấm phẩy: hệ điều hành liệt kê các giấy phép đó, không nói phải theo tất cả hay được chọn một. Có ghi \"theo ...\" là đã đọc lời ghi của tác giả."]
    ma = set()
    for ten, (ban, phep, cac_tep) in sorted(he_thong.items()):
        dong.append(f"{ten} {ban}: {phep} [{', '.join(cac_tep)}]")
        ma |= {x.strip("(),;") for x in phep.replace(" OR ", " ").replace(" AND ", " ").replace(" WITH ", " ").split()}
        chu = [p for p in sorted((KHO / ten).rglob("*")) if p.is_file()] if (KHO / ten).is_dir() else []
        if chu:
            van[f"{ten} {ban}"] = "\n\n".join(p.read_text(encoding="utf-8", errors="replace") for p in chu)
    dong += ["", (DAY / "giay_phep" / "CHUA_CHAC.txt").read_text(encoding="utf-8")]
    for ten, tep in (("Playpen Sans", "OFL-playpensans.txt"), ("Potta One", "OFL-pottaone.txt")):
        van[ten] = (DAY.parents[1] / "frontend" / "fonts" / "boss" / tep).read_text(encoding="utf-8")
    van["Be Vietnam Pro"] = (DAY / "giay_phep" / "BeVietnamPro-OFL.txt").read_text(encoding="utf-8")
    van["OpenSSL (trong cryptography)"] = (DAY / "giay_phep" / "OpenSSL-LICENSE.txt").read_text(encoding="utf-8")
    if any((goi / "_internal").rglob("*WebView2*.dll")):
        van["Microsoft WebView2 SDK"] = (DAY / "giay_phep" / "WebView2-SDK.txt").read_text(encoding="utf-8")
    if (p := DAY.parents[1] / "LICENSE").is_file():
        van["FocusDesk"] = p.read_text(encoding="utf-8")
    for m in sorted(ma | {QT, "GPL-3.0-only", "LGPL-2.1-only"}):                # LGPL 3 dẫn sang GPL 3 nên phải kèm cả hai
        if (p := KHO / "spdx" / f"{m}.txt").is_file():
            van[m] = p.read_text(encoding="utf-8")
    dich = goi / "_internal" / "backend" / "qgen" / "GIAY_PHEP"
    (dich / "THU_VIEN.txt").write_text("\n".join(dong), encoding="utf-8")
    (dich / "TOAN_VAN.txt").write_text("\n\n".join(f"{'=' * 20} {ten} {'=' * 20}\n\n{chu.strip()}" for ten, chu in van.items() if chu.strip()) + "\n", encoding="utf-8")
    chua_ro = [x for x in dong if CHUA_RO in x]
    print(f"Giấy phép: {len(python)} thư viện Python, {len(he_thong)} gói hệ thống, {len(chua_ro)} chưa rõ")
    for x in chua_ro:
        print("  ", x)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]).resolve()))
