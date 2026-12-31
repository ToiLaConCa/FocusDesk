import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP_DIR = ROOT / "backend" / "app"
REQUIREMENTS_PATH = ROOT / "backend" / "requirements.txt"
REQUIREMENTS_AI_PATH = ROOT / "backend" / "requirements-ai.txt"
REQUIREMENTS_DEV_PATH = ROOT / "backend" / "requirements-dev.txt"
AI_ONLY_FILES = {"ai_config.py", "ai_guard.py", "ai_service.py", "api_ai.py"}
AI_ONLY_PACKAGES = {"httpx", "keyring", "cryptography"}

IMPORT_TO_PACKAGE: dict[str, str] = {
    "argon2": "argon2-cffi",
    "cryptography": "cryptography",
    "docx": "python-docx",
    "dotenv": "python-dotenv",
    "fastapi": "fastapi",
    "httpx": "httpx",
    "keyring": "keyring",
    "pptx": "python-pptx",
    "pydantic": "pydantic",
    "pypdf": "pypdf",
    "starlette": "fastapi",
}


def _normalize_package_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _parse_requirements(path: Path) -> set[str]:
    packages: set[str] = set()
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or line.startswith("-r "):
            continue
        pkg_name = re.split(r"[\s\[=<>!~;@]", line, maxsplit=1)[0]
        if pkg_name:
            packages.add(_normalize_package_name(pkg_name))
    return packages


def _collect_third_party_modules(app_dir: Path, exclude: set[str] | None = None) -> set[str]:
    modules: set[str] = set()
    for py_file in sorted(app_dir.glob("*.py")):
        if exclude and py_file.name in exclude:
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    if top not in sys.stdlib_module_names and top != "backend":
                        modules.add(top)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                top = node.module.split(".", 1)[0]
                if top not in sys.stdlib_module_names and top != "backend":
                    modules.add(top)
    return modules


def test_backend_imports_covered_by_requirements() -> None:
    core_declared = _parse_requirements(REQUIREMENTS_PATH)
    assert not (core_declared & AI_ONLY_PACKAGES), (
        f"AI packages must not be in backend/requirements.txt: {sorted(core_declared & AI_ONLY_PACKAGES)}"
    )
    assert REQUIREMENTS_AI_PATH.is_file(), "Missing backend/requirements-ai.txt"
    ai_declared = _parse_requirements(REQUIREMENTS_AI_PATH)
    assert AI_ONLY_PACKAGES <= ai_declared, (
        f"backend/requirements-ai.txt missing: {sorted(AI_ONLY_PACKAGES - ai_declared)}"
    )
    dev_lines = [
        line.split("#", 1)[0].strip()
        for line in REQUIREMENTS_DEV_PATH.read_text(encoding="utf-8").splitlines()
    ]
    assert "-r requirements.txt" in dev_lines
    assert "-r requirements-ai.txt" in dev_lines

    core_imported = _collect_third_party_modules(APP_DIR, exclude=AI_ONLY_FILES)
    unknown_core = sorted(mod for mod in core_imported if mod not in IMPORT_TO_PACKAGE)
    assert not unknown_core, f"Unknown third-party module(s) without package mapping: {unknown_core}"
    missing_core = sorted(
        f"{mod} -> {IMPORT_TO_PACKAGE[mod]}"
        for mod in core_imported
        if _normalize_package_name(IMPORT_TO_PACKAGE[mod]) not in core_declared
    )
    assert not missing_core, f"Non-AI third-party import(s) missing from backend/requirements.txt: {missing_core}"

    declared = core_declared | ai_declared
    imported = _collect_third_party_modules(APP_DIR)

    unknown = sorted(mod for mod in imported if mod not in IMPORT_TO_PACKAGE)
    assert not unknown, f"Unknown third-party module(s) without package mapping: {unknown}"

    missing = sorted(
        f"{mod} -> {IMPORT_TO_PACKAGE[mod]}"
        for mod in imported
        if _normalize_package_name(IMPORT_TO_PACKAGE[mod]) not in declared
    )
    assert not missing, f"Third-party import(s) missing from requirements: {missing}"
