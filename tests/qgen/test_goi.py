"""backend/qgen is a package of its own (thu_goi.sh installs it): it lists every folder and data file, and needs nothing of the app."""
import ast
import tomllib
from fnmatch import fnmatch
from pathlib import Path

GOI = Path(__file__).resolve().parents[2] / "backend/qgen"
CAU_HINH = tomllib.loads((GOI / "pyproject.toml").read_text(encoding="utf-8"))


def test_every_folder_with_code_and_every_data_file_is_listed():
    thu_muc = {"bo_sinh_cau_hoi", *(f"bo_sinh_cau_hoi.{p.parent.name}" for p in GOI.glob("*/__init__.py"))}
    assert set(CAU_HINH["tool"]["setuptools"]["packages"]) == thu_muc
    mau = CAU_HINH["tool"]["setuptools"]["package-data"]["bo_sinh_cau_hoi"]
    du_lieu = [p.relative_to(GOI).as_posix() for p in GOI.rglob("*") if p.is_file() and p.suffix not in (".py", ".pyc", ".toml")]
    assert du_lieu and [t for t in du_lieu if not any(fnmatch(t, m) for m in mau)] == []


def test_it_imports_only_itself_the_standard_library_and_its_dependencies():
    import sys
    duoc = {"docx", "pptx", "pypdf", *sys.stdlib_module_names}
    la = set()
    for tep in GOI.rglob("*.py"):
        for nut in ast.walk(ast.parse(tep.read_text(encoding="utf-8"))):
            if isinstance(nut, ast.Import):
                la |= {a.name.split(".")[0] for a in nut.names} - duoc
            elif isinstance(nut, ast.ImportFrom) and nut.level == 0:
                la |= {nut.module.split(".")[0]} - duoc
    assert la == set()
