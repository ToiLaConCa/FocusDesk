import shutil
import string
import subprocess
from pathlib import Path
from zipfile import ZipFile

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/export-for-teacher.sh"
AI_CONFIG = "tests/backend/test_ai_config.py"
pytestmark = pytest.mark.skipif(shutil.which("gitleaks") is None, reason="requires gitleaks")


def git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=repo, text=True).strip()


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_CONFIG_GLOBAL"):
        monkeypatch.delenv(name, raising=False)
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q")
    git(root, "config", "user.name", "Export Test")
    git(root, "config", "user.email", "export@example.invalid")
    return root


def commit(repo: Path, files: dict[str, str]) -> str:
    for name, content in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    git(repo, "add", "-f", ".")
    git(repo, "commit", "-qm", "Export fixture")
    return git(repo, "rev-parse", "--short", "HEAD")


def export(repo: Path, revision: str = "HEAD", expected: int = 0) -> Path:
    out = repo.parent / "out"
    result = subprocess.run(
        [SCRIPT, revision, out], cwd=repo, capture_output=True, text=True, timeout=30, check=False
    )
    assert result.returncode == expected, result.stdout + result.stderr
    if expected:
        assert not list(out.rglob("*.zip"))
    if expected == 1:
        assert "gitleaks: FAIL" in result.stderr
    return out


def test_clean_commit(repo: Path) -> None:
    sha = commit(repo, {"README.md": "original", "src/main.py": "pass"})
    commit(repo, {"README.md": "later"})
    (repo / "untracked.txt").touch()
    out = export(repo, sha)
    prefix = f"focusdesk-{sha}/"
    with ZipFile(out / f"focusdesk-{sha}.zip") as archive:
        assert all(name.startswith(prefix) for name in archive.namelist())
        assert archive.read(prefix + "README.md") == b"original"
        assert archive.read(prefix + "src/main.py") == b"pass"
        assert prefix + "untracked.txt" not in archive.namelist()


def test_excluded_files(repo: Path) -> None:
    excluded = [
        ".env", "data/x.db", "assets-src/a.png", "notes.DOC",
        "s.xlsb", "p.PPSX", ".office/x", "tests/qgen/kiem_tra/tai_lieu/en_a.txt",
    ]
    sha = commit(repo, {"README.md": "keep", **dict.fromkeys(excluded, "exclude")})
    out = export(repo)
    with ZipFile(out / f"focusdesk-{sha}.zip") as archive:
        files = [item.filename for item in archive.infolist() if not item.is_dir()]
        assert files == [f"focusdesk-{sha}/README.md"]


@pytest.mark.parametrize("path", ["src/config.py", AI_CONFIG])
def test_secret_blocks_export(repo: Path, path: str) -> None:
    token = "ghp_" + string.ascii_uppercase + string.digits
    commit(repo, {path: f'github_token = "{token}"\n'})
    export(repo, expected=1)


def test_known_fake_keys_allowed(repo: Path) -> None:
    content = 'api_key = "AIzaSy' + 'SecretTestKey1234"\n' + 'api_key = "AIzaDummy' + 'Key1234"\n'
    sha = commit(repo, {AI_CONFIG: content})
    out = export(repo)
    with ZipFile(out / f"focusdesk-{sha}.zip") as archive:
        assert archive.read(f"focusdesk-{sha}/{AI_CONFIG}") == content.encode()


def test_bad_commit(repo: Path) -> None:
    commit(repo, {"README.md": "keep"})
    export(repo, "missing-revision", expected=2)
