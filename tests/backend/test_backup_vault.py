import os
import stat
import subprocess  # nosec B404
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPT_PATH = REPO_ROOT / "scripts" / "backup_vault.sh"


def _make_executable(path: Path, content: str) -> Path:
    path.write_text(content, encoding="utf-8")
    path.chmod(0o755)
    return path


def _create_fake_vault(vault_dir: Path) -> None:
    vault_dir.mkdir(parents=True, exist_ok=True)
    vault_dir.chmod(0o755)
    (vault_dir / "gocryptfs.conf").write_text('{"Version": 2}\n', encoding="utf-8")
    (vault_dir / "gocryptfs.diriv").write_bytes(b"\x01\x02\x03\x04" * 4)
    sub = vault_dir / "AA"
    sub.mkdir()
    (sub / "BB.cipher").write_bytes(b"encrypted-payload-bytes")


def _base_env(
    tmp_path: Path,
    vault_dir: Path,
    mnt_dir: Path,
    backup_dir: Path | None = None,
    extra_bin: Path | None = None,
) -> dict[str, str]:
    env = os.environ.copy()
    home_dir = tmp_path / "home"
    home_dir.mkdir(exist_ok=True)
    env["HOME"] = str(home_dir)
    env["FOCUSDESK_VAULT"] = str(vault_dir)
    env["FOCUSDESK_MNT"] = str(mnt_dir)
    if backup_dir is not None:
        env["FOCUSDESK_BACKUP_DIR"] = str(backup_dir)
    else:
        env.pop("FOCUSDESK_BACKUP_DIR", None)
    if extra_bin is not None:
        env["PATH"] = f"{extra_bin}{os.pathsep}{env.get('PATH', '')}"
    return env


def _run_backup(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # nosec B603
        ["bash", str(SCRIPT_PATH)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_backup_copies_ciphertext_vault_with_mode_700(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    mnt_dir = tmp_path / "mnt"
    backup_root = tmp_path / "backups"
    _create_fake_vault(vault_dir)
    mnt_dir.mkdir()
    (mnt_dir / "should_not_be_copied.txt").write_text("plaintext", encoding="utf-8")

    proc = _run_backup(_base_env(tmp_path, vault_dir, mnt_dir, backup_root))

    assert proc.returncode == 0, proc.stderr
    assert backup_root.is_dir()
    assert stat.S_IMODE(backup_root.stat().st_mode) == 0o700

    entries = list(backup_root.iterdir())
    assert len(entries) == 1
    dest = entries[0]
    assert dest.is_dir()
    assert stat.S_IMODE(dest.stat().st_mode) == 0o700
    assert (dest / "gocryptfs.conf").read_text(encoding="utf-8") == '{"Version": 2}\n'
    assert (dest / "gocryptfs.diriv").read_bytes() == b"\x01\x02\x03\x04" * 4
    assert (dest / "AA" / "BB.cipher").read_bytes() == b"encrypted-payload-bytes"
    assert not (dest / "should_not_be_copied.txt").exists()


def test_backup_defaults_to_home_backups_and_allows_prefix_sibling(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    mnt_dir = tmp_path / "mnt"
    _create_fake_vault(vault_dir)
    mnt_dir.mkdir()

    env_default = _base_env(tmp_path, vault_dir, mnt_dir, backup_dir=None)
    proc_default = _run_backup(env_default)
    assert proc_default.returncode == 0, proc_default.stderr
    default_root = Path(env_default["HOME"]) / "backups"
    assert default_root.is_dir()
    assert len(list(default_root.iterdir())) == 1

    sibling_backup = tmp_path / "vault_backups"
    proc_sibling = _run_backup(_base_env(tmp_path, vault_dir, mnt_dir, sibling_backup))
    assert proc_sibling.returncode == 0, proc_sibling.stderr
    assert len(list(sibling_backup.iterdir())) == 1


def test_refuses_missing_gocryptfs_conf_or_missing_vault(tmp_path: Path) -> None:
    mnt_dir = tmp_path / "mnt"
    mnt_dir.mkdir()
    backup_root = tmp_path / "backups"

    empty_vault = tmp_path / "empty_vault"
    empty_vault.mkdir()
    (empty_vault / "random.bin").write_bytes(b"abc")

    proc_no_conf = _run_backup(_base_env(tmp_path, empty_vault, mnt_dir, backup_root))
    assert proc_no_conf.returncode != 0
    assert "gocryptfs.conf" in (proc_no_conf.stderr + proc_no_conf.stdout)
    assert not backup_root.exists()

    missing_vault = tmp_path / "does_not_exist"
    proc_missing = _run_backup(_base_env(tmp_path, missing_vault, mnt_dir, backup_root))
    assert proc_missing.returncode != 0
    assert not backup_root.exists()


def test_refuses_when_mount_is_currently_mounted(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    mnt_dir = tmp_path / "mnt"
    backup_root = tmp_path / "backups"
    _create_fake_vault(vault_dir)
    mnt_dir.mkdir()

    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    _make_executable(
        fake_bin / "mountpoint",
        "#!/usr/bin/env bash\nexit 0\n",
    )

    proc = _run_backup(_base_env(tmp_path, vault_dir, mnt_dir, backup_root, extra_bin=fake_bin))

    assert proc.returncode != 0
    output = (proc.stderr + proc.stdout).lower()
    assert "focusdesk" in output
    assert "stop" in output or "dừng" in output
    assert not backup_root.exists()


@pytest.mark.parametrize("subpath", ["vault", "vault/sub", "mnt", "mnt/sub", "vault_link/sub"])
def test_refuses_destination_inside_vault_or_mount(tmp_path: Path, subpath: str) -> None:
    vault_dir = tmp_path / "vault"
    mnt_dir = tmp_path / "mnt"
    _create_fake_vault(vault_dir)
    mnt_dir.mkdir()
    (tmp_path / "vault_link").symlink_to(vault_dir)

    target_backup = tmp_path / subpath
    proc = _run_backup(_base_env(tmp_path, vault_dir, mnt_dir, target_backup))

    assert proc.returncode != 0
    output = (proc.stderr + proc.stdout).lower()
    assert "nằm trong" in output or "inside" in output
    assert not (vault_dir / "sub").exists()
    assert not (mnt_dir / "sub").exists()


def test_script_is_executable() -> None:
    assert os.access(SCRIPT_PATH, os.X_OK)


def test_refuses_existing_destination_and_never_deletes(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    mnt_dir = tmp_path / "mnt"
    backup_root = tmp_path / "backups"
    _create_fake_vault(vault_dir)
    mnt_dir.mkdir()

    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    _make_executable(
        fake_bin / "date",
        "#!/usr/bin/env bash\necho 20261213_120000\n",
    )

    env = _base_env(tmp_path, vault_dir, mnt_dir, backup_root, extra_bin=fake_bin)
    first = _run_backup(env)
    assert first.returncode == 0, first.stderr

    entries = list(backup_root.iterdir())
    assert len(entries) == 1
    dest = entries[0]
    assert "20261213_120000" in dest.name
    marker = dest / "keep_me.txt"
    marker.write_text("do not delete", encoding="utf-8")

    second = _run_backup(env)
    assert second.returncode != 0
    assert marker.read_text(encoding="utf-8") == "do not delete"
    assert (vault_dir / "gocryptfs.conf").exists()


def test_never_reads_mount_dir(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    mnt_dir = tmp_path / "mnt"
    backup_root = tmp_path / "backups"
    _create_fake_vault(vault_dir)
    mnt_dir.mkdir()
    (mnt_dir / "secret.db").write_text("sensitive", encoding="utf-8")
    mnt_dir.chmod(0o000)

    try:
        proc = _run_backup(_base_env(tmp_path, vault_dir, mnt_dir, backup_root))
        assert proc.returncode == 0, proc.stderr
        entries = list(backup_root.iterdir())
        assert len(entries) == 1
        assert not (entries[0] / "secret.db").exists()
    finally:
        mnt_dir.chmod(0o700)
