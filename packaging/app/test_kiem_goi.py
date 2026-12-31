"""python -m pytest packaging/app -q : the package check must notice what may never be shipped."""
import hashlib
import subprocess
import sys
import zipfile
from email.message import Message
from pathlib import Path

import gom_de_chep
import giay_phep
import kiem_goi
import pytest

SACH = ["FocusDesk.exe", "_internal/LICENSE", "_internal/NOTICE", "_internal/PRIVACY.md", "_internal/base_library.zip",
        "_internal/backend/qgen/Viet74K.txt", "_internal/backend/qgen/GIAY_PHEP/NGUON.txt",
        "_internal/backend/qgen/GIAY_PHEP/THU_VIEN.txt", "_internal/backend/qgen/GIAY_PHEP/TOAN_VAN.txt",
        "_internal/cryptography/hazmat/bindings/_rust.pyd",
        "_internal/docx/templates/default.docx", "_internal/frontend/index.html", "_internal/frontend/js/views/quiz.js",
        "_internal/docutils/data/x.txt", "_internal/certifi/cacert.pem"]


def test_a_clean_package_passes():
    assert kiem_goi.tim_loi(SACH, ["fastapi.applications", "backend.qgen.vi", "webview", "contest.data", "unittest"]) == []


@pytest.mark.parametrize("tep", [
    "_internal/.env", "_internal/.env.local", "_internal/data/moodlearn.db", "_internal/moodlearn.db-wal", "_internal/a.sqlite3",
    "_internal/.git/HEAD", "_internal/tests/qgen/kiem_tra/cham.py", "_internal/kiem_tra/cau_da_cham.csv", "_internal/x/test_sync.py", "_internal/conftest.py",
    "_internal/server.key", "_internal/.data-dir", "_internal/openai/__init__.py", "_internal/keyring-25.7.0.dist-info/METADATA",
    "_internal/Anthropic/x.pyd", "_internal/.worktrees/a.txt", "_internal\\data\\MoodLearn.DB",
    "_internal/data/uploads/a.pdf", "_internal/frontend/js/views/chatbot.js", "_internal/frontend/js/app.js.map",
])
def test_every_forbidden_file_is_named(tep):
    loi = kiem_goi.tim_loi([*SACH, tep], [])
    assert len(loi) == 1 and tep.replace("\\", "/") in loi[0]


@pytest.mark.parametrize("mo_dun", ["openai", "openai.types", "google.genai.client", "google.generativeai", "anthropic", "ollama", "httpx", "keyring.backends",
                                    "pytest", "_pytest.main", "tests.backend.conftest", "backend.app.ai_service"])
def test_every_forbidden_module_inside_the_exe_is_named(mo_dun):
    loi = kiem_goi.tim_loi(SACH, ["fastapi", mo_dun])
    assert len(loi) == 1 and mo_dun in loi[0]


PHEP = "_internal/backend/qgen/GIAY_PHEP/THU_VIEN.txt"
CUA_SO = ["_internal/PySide6/QtWebEngineCore.abi3.so", "_internal/PySide6/Qt/lib/libQt6WebEngineCore.so.6", "_internal/PySide6/Qt/libexec/QtWebEngineProcess",
          "_internal/PySide6/QtWebEngineWidgets.abi3.so", "_internal/PySide6/Qt/resources/icudtl.dat",
          "_internal/PySide6/Qt/plugins/platforms/libqxcb.so", "_internal/PySide6/Qt/plugins/platforms/libqwayland.so"]


def test_the_qt_window_of_linux_is_not_a_fault():
    assert kiem_goi.tim_loi([*SACH, *CUA_SO], ["PySide6.QtWebEngineCore", "webview.platforms.qt", "cryptography.hazmat.bindings._rust"]) == []


@pytest.mark.parametrize("thieu", CUA_SO)
def test_a_linux_package_without_its_window_is_a_fault(thieu):
    """The self-test opens no window, so a package without the web part of Qt would pass everything else."""
    loi = kiem_goi.tim_loi([*SACH, "_internal/libz.so.1", *(t for t in CUA_SO if t != thieu)], [])
    assert len(loi) == 1 and "cửa sổ" in loi[0]


@pytest.mark.parametrize("tep", ["_internal/PySide6/Qt/lib/libQt6Charts.so.6", "_internal/libQt6Quick3DUtils.so.6", "_internal/PySide6/QtDataVisualization.abi3.so",
                                 "_internal/PySide6/Qt/qml/QtGraphs/qmldir", "_internal/PySide6/Qt/plugins/platforminputcontexts/libqtvirtualkeyboardplugin.so",
                                 "_internal/PySide6/Qt/lib/libQt63DCore.so.6"])
def test_a_part_of_qt_the_window_does_not_need_is_named(tep):
    """Some of them are GPL only, which PySide6 was chosen to stay clear of."""
    loi = kiem_goi.tim_loi([*SACH, *CUA_SO, tep], [])
    assert len(loi) == 1 and tep in loi[0]


def test_licences_must_be_there():
    assert any("GIAY_PHEP" in x for x in kiem_goi.tim_loi([x for x in SACH if "GIAY_PHEP" not in x], []))


@pytest.mark.parametrize("ten", ["NGUON.txt", "THU_VIEN.txt", "TOAN_VAN.txt"])
def test_every_system_requires_the_licence_files(ten):
    loi = kiem_goi.tim_loi([x for x in SACH if not x.endswith(f"/GIAY_PHEP/{ten}")], [])
    assert len(loi) == 1 and ten in loi[0]


def test_cryptography_rust_binary_must_be_shipped():
    loi = kiem_goi.tim_loi([x for x in SACH if "_rust" not in x], [])
    assert len(loi) == 1 and "_rust" in loi[0]
    for khac in ("_rust_old.pyd", "_rust_old.abi3.so"):
        assert any("_rust" in x for x in kiem_goi.tim_loi([x.replace("_rust.pyd", khac) for x in SACH], []))
    linux = ["_internal/cryptography/hazmat/bindings/_rust.abi3.so" if "_rust" in x else x for x in SACH]
    assert kiem_goi.tim_loi([*linux, *CUA_SO], ["cryptography"]) == []


def test_the_licence_list_names_what_is_in_the_package_and_nothing_else(tmp_path, monkeypatch):
    ten = {d.metadata["Name"].lower() for d in giay_phep.thu_vien_python({"fastapi.applications", "backend.app"}, ["_internal/lxml/etree.so"])}
    assert ten == {"fastapi", "lxml"}
    monkeypatch.setattr(giay_phep, "pacman", lambda *lenh: "")
    (tmp_path / "_internal").mkdir()
    (tmp_path / "_internal" / "libla.so.1").touch()
    assert giay_phep.thu_vien_he_thong(tmp_path) == {"libla.so.1": ("?", giay_phep.CHUA_RO, ["libla.so.1"])}      # không biết thì nói là không biết


def test_libraries_inside_a_wheel_are_listed_too(tmp_path):
    (tmp_path / "_internal" / "pillow.libs").mkdir(parents=True)
    for ten in ("libwebp-51b0b3f7.so.7.2.0", "libsharpyuv-0066295b.so.0.1.2", "libmoi-1.so.1"):
        (tmp_path / "_internal" / "pillow.libs" / ten).touch()
    assert giay_phep.thu_vien_kem(tmp_path) == {
        "libwebp": ("BSD-3-Clause", ["libsharpyuv-0066295b.so.0.1.2", "libwebp-51b0b3f7.so.7.2.0"]),
        "libmoi-1.so.1": (giay_phep.CHUA_RO, ["libmoi-1.so.1"])}


def test_the_libraries_of_a_windows_package_are_named_and_an_unknown_one_is_said_to_be(tmp_path):
    trong = tmp_path / "_internal"
    (trong / "webview" / "lib").mkdir(parents=True)
    for ten in ("webview/lib/Microsoft.Web.WebView2.Core.dll", "VCRUNTIME140.dll", "python313.dll", "la.dll"):
        (trong / ten).touch()
    ra = giay_phep.thu_vien_windows(tmp_path)
    assert set(ra) == {"Microsoft WebView2 SDK (đi kèm pywebview)", "Microsoft Visual C++ Runtime", "la.dll"}
    assert ra["la.dll"] == (giay_phep.CHUA_RO, ["la.dll"])
    assert not any("Qt" in x for x in giay_phep.cua_so(tmp_path))
    (trong / "webview/lib/Microsoft.Web.WebView2.Core.dll").unlink()
    assert any("Qt WebEngine" in x for x in giay_phep.cua_so(tmp_path))


def test_the_licence_of_the_app_must_be_there():
    assert kiem_goi.tim_loi([x for x in SACH if "LICENSE" not in x], []) == ["thiếu LICENSE của FocusDesk"]


def test_the_screens_must_be_there():
    assert kiem_goi.tim_loi([x for x in SACH if "frontend" not in x], []) == ["thiếu giao diện frontend/"]


def test_the_check_ends_with_an_error_code_and_survives_a_windows_console(tmp_path):
    (tmp_path / "_internal").mkdir()
    (tmp_path / "_internal" / ".env").write_text("X=1")
    r = subprocess.run([sys.executable, str(Path(kiem_goi.__file__)), str(tmp_path)], capture_output=True, env={"PYTHONIOENCODING": "cp1252", "PATH": ""})
    assert r.returncode == 1, r.stderr.decode()
    assert ".env" in r.stdout.decode("utf-8")


def test_the_zip_for_windows_holds_only_the_app(tmp_path):
    z = zipfile.ZipFile(gom_de_chep.gom(tmp_path / "x.zip"))
    ten = z.namelist()
    assert {"packaging/app/build_windows.ps1", "packaging/app/khoi_dong.py", "packaging/app/HUONG_DAN.md", "backend/qgen/sinh_cau_hoi.py", "backend/app/main.py", "frontend/index.html", "backend/qgen/GIAY_PHEP/NGUON.txt"} <= set(ten)
    assert all(t in ("LICENSE", "NOTICE", "PRIVACY.md") or t.startswith(("packaging/app/", "backend/", "frontend/")) for t in ten) and {"LICENSE", "NOTICE", "PRIVACY.md"} <= set(ten)
    assert not [t for t in ten if "/ra/" in t or ".venv" in t or "__pycache__" in t or t.endswith((".db", ".env"))]


def test_powershell_and_inno_files_stay_plain_ascii():
    """PowerShell 5.1 reads a file without BOM in the local code page: one Vietnamese letter breaks the script."""
    for ten in ("build_windows.ps1", "focusdesk.iss"):
        (Path(kiem_goi.__file__).parent / ten).read_bytes().decode("ascii")


@pytest.mark.parametrize("tep", ["_internal/bai-giang.pdf", "_internal/x/Chuong 1.docx", "_internal/slide.pptx", "_internal/ghi chu.md", "_internal/logs/focusdesk.log"])
def test_a_document_of_a_learner_is_named(tep):
    loi = kiem_goi.tim_loi([*SACH, "_internal/pptx/templates/default.pptx", tep], [])
    assert len(loi) == 1 and tep in loi[0]


def test_the_home_of_the_builder_and_keys_are_found_in_the_content():
    nha = str(Path.home())
    assert kiem_goi.tim_trong_noi_dung("a.pyc", b"BINDIR\0" + nha.encode() + b"/.local/bin") == ["đường dẫn máy build: a.pyc"]
    assert kiem_goi.tim_trong_noi_dung("b.dll", nha.encode("utf-16-le")) == ["đường dẫn máy build: b.dll"]
    assert {b"C:\\Users\\An", b"C:/Users/An", b"C:\\\\Users\\\\An"} < kiem_goi.cach_viet("C:\\Users\\An")
    assert kiem_goi.tim_trong_noi_dung("d.js", b"k = 'AIza" + b"x" * 35 + b"'") == ["API key: d.js"]
    assert kiem_goi.tim_trong_noi_dung("e.py", b"sk-" + b"a1B2" * 10) == ["API key: e.py"]
    assert kiem_goi.tim_trong_noi_dung("f.so", b"/home/someone/x https://a.b/sk-improvement-to-gtao-ssao-real-time-ambient-occlusion") == []


def test_the_whole_folder_is_read(tmp_path):
    (tmp_path / "sau" / "hon").mkdir(parents=True)
    (tmp_path / "sau" / "hon" / "x.bin").write_bytes(b"\0" * 3_000_000 + str(Path.home()).encode() + b"\0")
    assert kiem_goi.doc_noi_dung(tmp_path, ["sau/hon/x.bin"]) == ["đường dẫn máy build: sau/hon/x.bin"]


def test_zips_inside_the_package_are_opened(tmp_path):
    with zipfile.ZipFile(tmp_path / "base_library.zip", "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("a.pyc", b"x" * 500 + str(Path.home()).encode())
    assert kiem_goi.doc_noi_dung(tmp_path, ["base_library.zip"]) == ["đường dẫn máy build: base_library.zip/a.pyc"]


def test_the_zip_for_windows_takes_only_files_of_the_repo(tmp_path, monkeypatch):
    app = tmp_path / "packaging" / "app"
    app.mkdir(parents=True)
    (app / "khoi_dong.py").write_text("1")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "."], check=True)
    for la in (".env", ".env.local", "ghi chu.pdf", "moodlearn.db"):
        (app / la).write_text("x")
    monkeypatch.setattr(gom_de_chep, "DAY", app)
    monkeypatch.setattr(gom_de_chep, "GOC", tmp_path)
    assert zipfile.ZipFile(gom_de_chep.gom(tmp_path / "x.zip")).namelist() == ["packaging/app/khoi_dong.py"]


def test_pyqt_in_the_package_is_named():
    loi = kiem_goi.tim_loi([*SACH, *CUA_SO, "_internal/PyQt6/QtCore.abi3.so"], [])
    assert any("PyQt" in x for x in loi)


def test_licences_side_by_side_are_not_joined_as_all_required(monkeypatch, tmp_path):
    """pacman lists them without saying "all" or "one of": zstd is BSD or GPL 2, and GPL 2 alone would not fit GPL 3."""
    (tmp_path / "_internal").mkdir(); [(tmp_path / "_internal" / t).write_bytes(b"") for t in ("libzstd.so.1", "libla.so.1")]
    chu = {"libzstd.so.1": "zstd", "libla.so.1": "la"}
    monkeypatch.setattr(giay_phep, "pacman", lambda lenh, ten: chu.get(ten.rsplit("/", 1)[-1], "") if lenh == "-Qoq" else "Version : 1\nLicenses : BSD-3-Clause  GPL-2.0-only")
    ra = giay_phep.thu_vien_he_thong(tmp_path)
    assert ra["zstd"][1].startswith("BSD-3-Clause OR GPL-2.0-only (theo ") and ra["la"][1] == "BSD-3-Clause; GPL-2.0-only"


def test_only_the_very_file_of_the_publisher_may_name_a_build_machine(monkeypatch):
    path = next(iter(kiem_goi.DUONG_DAN))
    assert kiem_goi.tim_trong_noi_dung("x.pyd", path) == ["đường dẫn máy build: x.pyd"]
    monkeypatch.setattr(kiem_goi, "TEP_PYPI", {hashlib.sha256(path).hexdigest()})
    assert kiem_goi.tim_trong_noi_dung("x.pyd", path) == []
    assert kiem_goi.tim_trong_noi_dung("x.pyd", path + b"!") == ["đường dẫn máy build: x.pyd"]


def test_a_library_without_a_licence_label_is_named_from_its_file():
    class D:
        metadata = Message()
    D.metadata["Name"] = "clr_loader"
    assert giay_phep.giay_phep_python(D) == "MIT"
    del D.metadata["Name"]
    D.metadata["Name"] = "la"
    assert giay_phep.giay_phep_python(D) == giay_phep.CHUA_RO


def test_the_c_runtime_of_windows_is_left_to_windows():
    for ten in ("_internal/ucrtbase.dll", "_internal\\api-ms-win-crt-heap-l1-1-0.dll", "api-ms-win-core-file-l1-2-0.dll"):
        assert kiem_goi.ucrt(ten) and len(kiem_goi.tim_loi([*SACH, ten], [])) == 1
    assert not kiem_goi.ucrt("_internal/VCRUNTIME140.dll") and not kiem_goi.ucrt("_internal/python313.dll")


def test_the_text_of_the_webview2_licence_is_shipped():
    chu = (Path(giay_phep.__file__).parent / "giay_phep" / "WebView2-SDK.txt").read_text(encoding="utf-8")
    assert "Copyright (C) Microsoft Corporation" in chu and "Redistributions in binary form" in chu


@pytest.mark.parametrize("ten", ["LICENSE", "NOTICE", "PRIVACY.md"])
def test_the_legal_texts_must_be_in_the_package(ten):
    assert kiem_goi.tim_loi([t for t in SACH if t != f"_internal/{ten}"], []) == [f"thiếu {ten} của FocusDesk"]
    if ten == "PRIVACY.md":
        assert any("tài liệu" in x for x in kiem_goi.tim_loi([*SACH, "_internal/x/PRIVACY.md"], []))


def test_cryptography_pinned_and_unblocked_in_package_config():
    day = Path(kiem_goi.__file__).parent
    goc = day.parents[1]
    assert "cryptography==50.0.2" in (day / "requirements-build.txt").read_text(encoding="utf-8").splitlines()
    assert "cryptography==50.0.2" in (goc / "backend/requirements.txt").read_text(encoding="utf-8").splitlines()
    assert "cryptography" not in (goc / "backend/requirements-ai.txt").read_text(encoding="utf-8")
    spec = (day / "focusdesk.spec").read_text(encoding="utf-8")
    assert '"cryptography"' not in spec and '"NOTICE"' in spec


def test_giay_phep_checks_openssl_sbom_and_writes_full_text(tmp_path, monkeypatch):
    import json
    from importlib import metadata

    assert giay_phep.NAM_SAN["cryptography"] == "OpenSSL 4.0.3: Apache-2.0"

    goi = tmp_path / "FocusDesk"
    (goi / "_internal/backend/qgen/GIAY_PHEP").mkdir(parents=True)
    monkeypatch.setattr(giay_phep, "mo_dun_trong_exe", lambda _: (["cryptography"], []))
    monkeypatch.setattr(giay_phep, "thu_vien_he_thong", lambda _: {})
    monkeypatch.setattr(giay_phep, "thu_vien_windows", lambda _: {})
    monkeypatch.setattr(giay_phep, "thu_vien_kem", lambda _: {})

    giay_phep.main(goi)
    thu_vien = (goi / "_internal/backend/qgen/GIAY_PHEP/THU_VIEN.txt").read_text(encoding="utf-8")
    toan_van = (goi / "_internal/backend/qgen/GIAY_PHEP/TOAN_VAN.txt").read_text(encoding="utf-8")
    assert "OpenSSL 4.0.3: Apache-2.0" in thu_vien
    assert "Apache License" in toan_van and "Version 2.0, January 2004" in toan_van

    sbom_dir = tmp_path / "fake.dist-info/sboms"
    sbom_dir.mkdir(parents=True)
    (sbom_dir / "sbom.json").write_text(json.dumps({"components": [{"name": "openssl", "version": "9.9.9"}]}), encoding="utf-8")

    class FakeDist:
        version = "50.0.2"
        metadata = Message()
        files = [Path("fake.dist-info/sboms/sbom.json")]

        def __init__(self):
            self.metadata["Name"] = "cryptography"
            self.metadata["License-Expression"] = "Apache-2.0 OR BSD-3-Clause"

        def locate_file(self, p):
            return tmp_path / p

    monkeypatch.setattr(giay_phep, "thu_vien_python", lambda *_: [FakeDist()])
    with pytest.raises(RuntimeError, match="4.0.3"):
        giay_phep.main(goi)


def test_a_blank_the_reader_would_see_stops_the_release(tmp_path):
    (tmp_path / "backend/app").mkdir(parents=True)
    (tmp_path / "PRIVACY.md").write_text("[CẦN ĐIỀN: ngày]", encoding="utf-8")
    (tmp_path / "backend/app/api_desktop.py").write_text("SOURCE_URL = 'https://x'", encoding="utf-8")
    assert kiem_goi.con_cho_trong(tmp_path) == ["còn chỗ [CẦN ĐIỀN]: PRIVACY.md"]
