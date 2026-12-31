import importlib
import os
import subprocess  # nosec B404
import sys
from pathlib import Path

import pytest

from backend.app import config


@pytest.fixture(autouse=True)
def _restore_config_state():
    """Restore module-level config paths so vault guard tests stay isolated."""
    saved = (
        config.DATA_DIR,
        config.UPLOAD_DIR,
        config.DB_PATH,
        config.BACKUP_DIR,
        config.AI_PROVIDER,
    )
    try:
        yield
    finally:
        (
            config.DATA_DIR,
            config.UPLOAD_DIR,
            config.DB_PATH,
            config.BACKUP_DIR,
            config.AI_PROVIDER,
        ) = saved


def test_gitignore_ignores_data_dir_file():
    repo_root = Path(__file__).resolve().parent.parent.parent
    entries = {
        line.strip()
        for line in (repo_root / ".gitignore").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    assert ".data-dir" in entries


def test_not_required_behaves_unchanged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    plain_dir = tmp_path / "plain_data"
    monkeypatch.delenv("FOCUSDESK_REQUIRE_VAULT", raising=False)
    monkeypatch.setenv("DATA_DIR", str(plain_dir))
    monkeypatch.delenv("BACKUP_DIR", raising=False)

    reloaded = importlib.reload(config)

    assert reloaded.DATA_DIR == plain_dir.resolve()
    assert reloaded.UPLOAD_DIR == reloaded.DATA_DIR / "uploads"
    assert reloaded.BACKUP_DIR == reloaded.DATA_DIR / "backups"
    assert reloaded.DATA_DIR.is_dir()
    assert reloaded.UPLOAD_DIR.is_dir()
    assert reloaded.BACKUP_DIR.is_dir()


def test_required_env_missing_path_fails_before_mkdir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    missing = tmp_path / "missing_vault"
    monkeypatch.setenv("FOCUSDESK_REQUIRE_VAULT", "1")
    monkeypatch.setenv("DATA_DIR", str(missing))

    with pytest.raises(RuntimeError) as exc_info:
        importlib.reload(config)

    assert str(missing.resolve()) in str(exc_info.value)
    assert not missing.exists()


def test_required_env_not_mount_point_fails_before_mkdir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    vault_dir = tmp_path / "unmounted_vault"
    vault_dir.mkdir()
    (vault_dir / ".focusdesk-vault").write_text("ok\n", encoding="utf-8")

    monkeypatch.setenv("FOCUSDESK_REQUIRE_VAULT", "1")
    monkeypatch.setenv("DATA_DIR", str(vault_dir))
    monkeypatch.setattr(os.path, "ismount", lambda _p: False)

    with pytest.raises(RuntimeError) as exc_info:
        importlib.reload(config)

    assert str(vault_dir.resolve()) in str(exc_info.value)
    assert not (vault_dir / "uploads").exists()
    assert not (vault_dir / "backups").exists()
    assert not (vault_dir / "moodlearn.db").exists()
    assert not (vault_dir / ".secret").exists()


def test_required_env_missing_sentinel_fails_before_mkdir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    vault_dir = tmp_path / "no_sentinel_vault"
    vault_dir.mkdir()

    monkeypatch.setenv("FOCUSDESK_REQUIRE_VAULT", "1")
    monkeypatch.setenv("DATA_DIR", str(vault_dir))
    monkeypatch.setattr(os.path, "ismount", lambda p: Path(p) == vault_dir.resolve())

    with pytest.raises(RuntimeError) as exc_info:
        importlib.reload(config)

    assert str(vault_dir.resolve()) in str(exc_info.value)
    assert not (vault_dir / "uploads").exists()
    assert not (vault_dir / "backups").exists()
    assert not (vault_dir / "moodlearn.db").exists()
    assert not (vault_dir / ".secret").exists()


def test_required_env_valid_vault_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    vault_dir = tmp_path / "valid_vault"
    vault_dir.mkdir()
    (vault_dir / ".focusdesk-vault").write_text("vault\n", encoding="utf-8")

    monkeypatch.setenv("FOCUSDESK_REQUIRE_VAULT", "1")
    monkeypatch.setenv("DATA_DIR", str(vault_dir))
    monkeypatch.delenv("BACKUP_DIR", raising=False)
    monkeypatch.setattr(os.path, "ismount", lambda p: Path(p) == vault_dir.resolve())

    reloaded = importlib.reload(config)

    assert reloaded.DATA_DIR == vault_dir.resolve()
    assert reloaded.UPLOAD_DIR == vault_dir.resolve() / "uploads"
    assert reloaded.BACKUP_DIR == vault_dir.resolve() / "backups"
    assert reloaded.UPLOAD_DIR.is_dir()
    assert reloaded.BACKUP_DIR.is_dir()


def test_data_dir_file_empty_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir_file = tmp_path / ".data-dir"
    data_dir_file.write_text("   \n", encoding="utf-8")

    monkeypatch.delenv("FOCUSDESK_REQUIRE_VAULT", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)

    with pytest.raises(RuntimeError) as exc_info:
        config.resolve_data_dir(tmp_path)

    assert str(data_dir_file) in str(exc_info.value)

    # Empty .data-dir must still fail even if DATA_DIR env var is present
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "override"))
    with pytest.raises(RuntimeError) as exc_info_override:
        config.resolve_data_dir(tmp_path)

    assert str(data_dir_file) in str(exc_info_override.value)


def test_data_dir_file_requires_vault_and_env_overrides_path_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    vault_a = tmp_path / "vault_a"
    vault_a.mkdir()
    (vault_a / ".focusdesk-vault").write_text("a\n", encoding="utf-8")

    vault_b = tmp_path / "vault_b"
    vault_b.mkdir()

    (tmp_path / ".data-dir").write_text(f"{vault_a}\n", encoding="utf-8")
    monkeypatch.delenv("FOCUSDESK_REQUIRE_VAULT", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)
    monkeypatch.setattr(os.path, "ismount", lambda p: Path(p) == vault_a.resolve())

    assert config.resolve_data_dir(tmp_path) == vault_a.resolve()

    # Overriding DATA_DIR changes path to vault_b, but vault is STILL required
    monkeypatch.setenv("DATA_DIR", str(vault_b))
    with pytest.raises(RuntimeError) as exc_info:
        config.resolve_data_dir(tmp_path)
    assert str(vault_b.resolve()) in str(exc_info.value)

    # Once vault_b is also a valid mounted vault, override succeeds
    (vault_b / ".focusdesk-vault").write_text("b\n", encoding="utf-8")
    monkeypatch.setattr(
        os.path,
        "ismount",
        lambda p: Path(p) in {vault_a.resolve(), vault_b.resolve()},
    )
    assert config.resolve_data_dir(tmp_path) == vault_b.resolve()


def test_server_process_exits_nonzero_when_vault_unmounted(tmp_path: Path):
    repo_root = Path(__file__).resolve().parent.parent.parent
    unmounted = tmp_path / "unmounted_proc"
    unmounted.mkdir()

    env = os.environ.copy()
    env["FOCUSDESK_REQUIRE_VAULT"] = "1"
    env["DATA_DIR"] = str(unmounted)
    env["AI_PROVIDER"] = "offline"

    proc = subprocess.run(  # nosec B603
        [sys.executable, "-c", "import backend.app.main"],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert proc.returncode != 0
    assert str(unmounted.resolve()) in proc.stderr
    assert list(unmounted.iterdir()) == []

    missing = tmp_path / "missing_proc"
    env["DATA_DIR"] = str(missing)
    proc_missing = subprocess.run(  # nosec B603
        [sys.executable, "-c", "import backend.app.main"],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert proc_missing.returncode != 0
    assert str(missing.resolve()) in proc_missing.stderr
    assert not missing.exists()


def test_not_required_allows_external_backup_and_symlink_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    plain_dir = tmp_path / "plain_data"
    plain_dir.mkdir()
    outside_uploads = tmp_path / "outside_uploads"
    outside_uploads.mkdir()
    (plain_dir / "uploads").symlink_to(outside_uploads)
    outside_backup = tmp_path / "outside_backup"

    monkeypatch.delenv("FOCUSDESK_REQUIRE_VAULT", raising=False)
    monkeypatch.setenv("DATA_DIR", str(plain_dir))
    monkeypatch.setenv("BACKUP_DIR", str(outside_backup))

    reloaded = importlib.reload(config)

    assert reloaded.DATA_DIR == plain_dir.resolve()
    assert reloaded.BACKUP_DIR == outside_backup.resolve()
    assert outside_backup.is_dir()


def test_required_external_backup_dir_fails_before_mkdir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    vault_dir = tmp_path / "valid_vault"
    vault_dir.mkdir()
    (vault_dir / ".focusdesk-vault").write_text("vault\n", encoding="utf-8")

    outside_backup = tmp_path / "outside_backup"
    prefix_trap = tmp_path / "valid_vault_evil"

    monkeypatch.setenv("FOCUSDESK_REQUIRE_VAULT", "1")
    monkeypatch.setenv("DATA_DIR", str(vault_dir))
    monkeypatch.setattr(os.path, "ismount", lambda p: Path(p) == vault_dir.resolve())

    for bad_backup in (outside_backup, prefix_trap):
        monkeypatch.setenv("BACKUP_DIR", str(bad_backup))
        with pytest.raises(RuntimeError) as exc_info:
            importlib.reload(config)

        assert str(bad_backup.resolve()) in str(exc_info.value)
        assert not bad_backup.exists()
        assert not (vault_dir / "uploads").exists()
        assert not (vault_dir / "backups").exists()
        assert not (vault_dir / "moodlearn.db").exists()
        assert not (vault_dir / ".secret").exists()


def test_required_internal_backup_dir_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    vault_dir = tmp_path / "valid_vault_custom_backup"
    vault_dir.mkdir()
    (vault_dir / ".focusdesk-vault").write_text("vault\n", encoding="utf-8")
    custom_backup = vault_dir / "custom_backups"

    monkeypatch.setenv("FOCUSDESK_REQUIRE_VAULT", "1")
    monkeypatch.setenv("DATA_DIR", str(vault_dir))
    monkeypatch.setenv("BACKUP_DIR", str(custom_backup))
    monkeypatch.setattr(os.path, "ismount", lambda p: Path(p) == vault_dir.resolve())

    reloaded = importlib.reload(config)

    assert reloaded.BACKUP_DIR == custom_backup.resolve()
    assert custom_backup.is_dir()
    assert reloaded.UPLOAD_DIR.is_dir()


def test_required_symlink_uploads_outside_vault_fails_before_mkdir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    vault_dir = tmp_path / "vault_symlink_uploads"
    vault_dir.mkdir()
    (vault_dir / ".focusdesk-vault").write_text("vault\n", encoding="utf-8")
    outside_uploads = tmp_path / "outside_uploads"
    (vault_dir / "uploads").symlink_to(outside_uploads)

    monkeypatch.setenv("FOCUSDESK_REQUIRE_VAULT", "1")
    monkeypatch.setenv("DATA_DIR", str(vault_dir))
    monkeypatch.delenv("BACKUP_DIR", raising=False)
    monkeypatch.setattr(os.path, "ismount", lambda p: Path(p) == vault_dir.resolve())

    with pytest.raises(RuntimeError) as exc_info:
        importlib.reload(config)

    assert str(outside_uploads.resolve()) in str(exc_info.value)
    assert not outside_uploads.exists()
    assert not (vault_dir / "backups").exists()
    assert not (vault_dir / "moodlearn.db").exists()
    assert not (vault_dir / ".secret").exists()


def test_required_symlink_backups_outside_vault_fails_before_mkdir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    vault_dir = tmp_path / "vault_symlink_backups"
    vault_dir.mkdir()
    (vault_dir / ".focusdesk-vault").write_text("vault\n", encoding="utf-8")
    outside_backups = tmp_path / "outside_backups"
    outside_backups.mkdir()
    (vault_dir / "backups").symlink_to(outside_backups)

    monkeypatch.setenv("FOCUSDESK_REQUIRE_VAULT", "1")
    monkeypatch.setenv("DATA_DIR", str(vault_dir))
    monkeypatch.setattr(os.path, "ismount", lambda p: Path(p) == vault_dir.resolve())

    # Default BACKUP_DIR (<data>/backups) fails
    monkeypatch.delenv("BACKUP_DIR", raising=False)
    with pytest.raises(RuntimeError) as exc_info:
        importlib.reload(config)
    assert str(outside_backups.resolve()) in str(exc_info.value)
    assert not (vault_dir / "uploads").exists()
    assert not (vault_dir / "moodlearn.db").exists()
    assert not (vault_dir / ".secret").exists()

    # Even with BACKUP_DIR overridden inside vault, symlink <data>/backups still fails
    custom_backup = vault_dir / "custom_backups"
    monkeypatch.setenv("BACKUP_DIR", str(custom_backup))
    with pytest.raises(RuntimeError) as exc_info_override:
        importlib.reload(config)
    assert str(outside_backups.resolve()) in str(exc_info_override.value)
    assert not custom_backup.exists()
    assert not (vault_dir / "uploads").exists()


def test_required_symlink_inside_vault_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    vault_dir = tmp_path / "vault_internal_symlinks"
    vault_dir.mkdir()
    (vault_dir / ".focusdesk-vault").write_text("vault\n", encoding="utf-8")
    real_uploads = vault_dir / "real_uploads"
    real_uploads.mkdir()
    (vault_dir / "uploads").symlink_to(real_uploads)

    monkeypatch.setenv("FOCUSDESK_REQUIRE_VAULT", "1")
    monkeypatch.setenv("DATA_DIR", str(vault_dir))
    monkeypatch.delenv("BACKUP_DIR", raising=False)
    monkeypatch.setattr(os.path, "ismount", lambda p: Path(p) == vault_dir.resolve())

    reloaded = importlib.reload(config)

    assert reloaded.UPLOAD_DIR.resolve() == real_uploads.resolve()
    assert reloaded.BACKUP_DIR.is_dir()


def test_data_dir_file_multiple_non_blank_lines_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    vault_a = tmp_path / "vault_a"
    vault_a.mkdir()
    (vault_a / ".focusdesk-vault").write_text("a\n", encoding="utf-8")
    vault_b = tmp_path / "vault_b"
    vault_b.mkdir()

    data_dir_file = tmp_path / ".data-dir"
    data_dir_file.write_text(f"\n{vault_a}\n\n{vault_b}\n", encoding="utf-8")

    monkeypatch.delenv("FOCUSDESK_REQUIRE_VAULT", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)
    monkeypatch.setattr(os.path, "ismount", lambda p: Path(p) == vault_a.resolve())

    with pytest.raises(RuntimeError) as exc_info:
        config.resolve_data_dir(tmp_path)

    msg = str(exc_info.value)
    assert str(data_dir_file) in msg
    assert "1 dòng" in msg

    # DATA_DIR env override must not bypass invalid multi-line .data-dir
    monkeypatch.setenv("DATA_DIR", str(vault_a))
    with pytest.raises(RuntimeError) as exc_info_override:
        config.resolve_data_dir(tmp_path)
    assert str(data_dir_file) in str(exc_info_override.value)
    monkeypatch.delenv("DATA_DIR", raising=False)

    # Blank lines around a single valid path remain accepted
    data_dir_file.write_text(f"\n  {vault_a}  \n\n", encoding="utf-8")
    assert config.resolve_data_dir(tmp_path) == vault_a.resolve()


@pytest.mark.parametrize("rel_path", ["data", "./vault", "../vault", "a/b"])
def test_data_dir_file_relative_path_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rel_path: str
):
    data_dir_file = tmp_path / ".data-dir"
    data_dir_file.write_text(f"{rel_path}\n", encoding="utf-8")

    monkeypatch.delenv("FOCUSDESK_REQUIRE_VAULT", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)

    with pytest.raises(RuntimeError) as exc_info:
        config.resolve_data_dir(tmp_path)

    msg = str(exc_info.value)
    assert str(data_dir_file) in msg
    assert rel_path in msg
    assert "tuyệt đối" in msg

    # DATA_DIR env override must not bypass relative path in .data-dir
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "override"))
    with pytest.raises(RuntimeError) as exc_info_override:
        config.resolve_data_dir(tmp_path)
    assert str(data_dir_file) in str(exc_info_override.value)
