"""Thư mục dữ liệu riêng trong gói Microsoft Store và chép dữ liệu một lần từ bản .exe cũ (CONTRACT C40)."""

import ctypes
import os
import shutil
import sqlite3
import sys
import time
from pathlib import Path
from typing import Callable

CHO_CHEP = 120  # giây: cửa sổ mở sau chờ cửa sổ đang chép


def ten_goi() -> str | None:
    """Trả về Package Family Name trong gói MSIX, hoặc None nếu ở ngoài gói hay ngoài Windows."""
    if os.name != "nt":
        return None
    try:
        fn = ctypes.windll.kernel32.GetCurrentPackageFamilyName
    except (AttributeError, OSError):
        return None
    length = ctypes.c_uint32(0)
    if fn(ctypes.byref(length), None) != 122 or not length.value:
        return None
    buf = ctypes.create_unicode_buffer(length.value)
    if fn(ctypes.byref(length), buf) != 0:
        return None
    return buf.value or None


def thu_muc_cu(ten: str | None = None) -> Path:
    """Thư mục dữ liệu của bản cài .exe / bản thử hiện tại."""
    from platformdirs import user_data_dir

    if ten is None:
        ten = "FocusDesk-Thu" if sys.platform == "linux" else "FocusDesk"
    return Path(user_data_dir(ten, appauthor=False))


def thu_muc_du_lieu(ten: str | None = None) -> Path:
    """FOCUSDESK_DATA luôn thắng, rồi LocalState/FocusDesk trong gói Store, rồi thư mục hiện tại."""
    if env := os.environ.get("FOCUSDESK_DATA"):
        d = Path(env)
    elif pfn := ten_goi():
        local = os.environ.get("LOCALAPPDATA")
        if local:
            base = Path(local)
        else:
            from platformdirs import user_data_dir

            base = Path(user_data_dir("", appauthor=False))
        return base / "Packages" / pfn / "LocalState" / "FocusDesk"  # Chưa tạo: Windows không đổi tên đè lên thư mục đã có (chep_mot_lan)
    else:
        d = thu_muc_cu(ten)
    d.mkdir(parents=True, exist_ok=True)
    return d


def hoi_co_khong(noi_dung: str, tieu_de: str = "FocusDesk") -> bool:
    if os.name == "nt":
        return ctypes.windll.user32.MessageBoxW(None, noi_dung, tieu_de, 0x24) == 6
    return False


def _lock_existing(path: Path):
    """Khoá file đang có ở chế độ chỉ đọc; không bao giờ tạo mới hay ghi vào nó."""
    if not path.exists():
        return None
    try:
        handle = open(path, "rb")
    except OSError:
        return False
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return handle
    except OSError:
        handle.close()
        return False


def _unlock(handle) -> None:
    if not handle:
        return
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_UN)
    except OSError:
        pass
    finally:
        handle.close()


def _load_desktop_home():
    if not getattr(sys, "frozen", False):
        root = str(Path(__file__).resolve().parents[2])
        if root not in sys.path:
            sys.path.insert(0, root)
    from backend.app import desktop_home

    return desktop_home


def _ignored_in_accounts(cu_accounts: Path, db_shm: str):
    def ignore(src: str, names: list[str]) -> set[str]:
        src_path = Path(src)
        skip = {name for name in names if name == db_shm}
        if src_path == cu_accounts or src_path.parent == cu_accounts:
            skip.update(
                name for name in names
                if name in ("logs", "webview", "tmp") or name.startswith(("dang_chay.", "truoc-khi-chuyen"))
            )
        return skip

    return ignore


def _tree_size(root: Path, ignore_fn: Callable[[str, list[str]], set[str]]) -> int:
    total = 0
    for dirpath, dirnames, filenames in os.walk(root):
        skipped = ignore_fn(dirpath, [*dirnames, *filenames])
        dirnames[:] = [d for d in dirnames if d not in skipped]
        for filename in filenames:
            if filename not in skipped:
                total += (Path(dirpath) / filename).stat().st_size
    return total


def _xoa_do(thu_muc: Path, bao: Callable[[str], None]) -> None:
    """Xoá bản chép dở, kể cả tệp mang dấu chỉ đọc chép theo. Không xoá được thì nói rõ nó nằm ở đâu."""
    def bo_chi_doc(ham, duong, _loi):
        for p in (Path(duong).parent, Path(duong)):
            p.chmod(0o700)
        ham(duong)

    if not thu_muc.exists():
        return
    try:
        shutil.rmtree(thu_muc, onexc=bo_chi_doc)
    except OSError:
        bao(f"Chưa xoá được bản chép dở của dữ liệu học ở:\n{thu_muc}\nHãy đóng các chương trình đang mở thư mục này rồi mở lại FocusDesk, hoặc tự xoá thư mục.")


def chep_mot_lan(
    cu: Path,
    moi: Path,
    *,
    bao: Callable[[str], None] = print,
    hoi: Callable[[str], bool] | None = None,
) -> int:
    """Chép dữ liệu cũ sang gói Store đúng một lần trước khi nạp app. Trả 0 nếu tiếp tục mở app, khác 0 là mã thoát.

    Mỗi lúc chỉ một cửa sổ làm: cửa sổ mở sau chờ, rồi thấy là đã chép xong."""
    moi.parent.mkdir(parents=True, exist_ok=True)
    khoa = moi.parent / "chep.lock"
    khoa.touch()
    het = time.monotonic() + CHO_CHEP
    while not (giu := _lock_existing(khoa)):
        if time.monotonic() > het:
            bao("Một cửa sổ FocusDesk khác đang chuyển dữ liệu. Hãy chờ nó xong rồi mở lại.")
            return 3
        time.sleep(0.2)
    try:
        _xoa_do(moi.parent / ".dang-chep", bao)  # Bản chép dở của lần bị ngắt là dữ liệu riêng tư: không để lại.
        return _chep(cu, moi, bao, hoi)
    finally:
        _unlock(giu)


def _chep(cu: Path, moi: Path, bao: Callable[[str], None], hoi: Callable[[str], bool] | None) -> int:
    desktop_home = _load_desktop_home()
    hoi_fn = hoi or hoi_co_khong
    note = moi.parent / "da-chep.json"
    db_name = desktop_home.DB_NAME
    db_shm = f"{db_name}-shm"
    old_items = [name for name in desktop_home.OLD_FILES if name != db_shm]

    if note.exists():
        return 0
    if (moi / "accounts").exists() or (moi / db_name).exists():
        desktop_home.write_whole(note, {"bo_qua": False})  # Also after a cut between the rename and the note: erased data must not come back.
        return 0
    if (cu / desktop_home.ERASE).exists():
        return 0
    has_accounts = (cu / "accounts").is_dir()
    has_old = any((cu / name).exists() for name in old_items)
    if not has_accounts and not has_old:
        return 0

    staging = moi.parent / ".dang-chep"
    if staging.exists():  # _xoa_do đã báo
        return 1

    lock_handle = _lock_existing(cu / "dang_chay.lock")
    if lock_handle is False:
        bao("FocusDesk bản cài cũ đang mở. Hãy đóng nó rồi mở lại.")
        return 3

    try:
        ignore_acc = _ignored_in_accounts(cu / "accounts", db_shm)
        ignore_shm = lambda _src, names: {name for name in names if name == db_shm}  # noqa: E731

        needed = _tree_size(cu / "accounts", ignore_acc) if has_accounts else 0
        for name in old_items:
            src = cu / name
            if src.is_dir():
                needed += _tree_size(src, ignore_shm)
            elif src.is_file():
                needed += src.stat().st_size

        if shutil.disk_usage(moi.parent).free < needed * 1.2 + 20_000_000:
            raise OSError("not enough space")

        staging.mkdir(parents=True, exist_ok=True)
        if has_accounts:
            shutil.copytree(cu / "accounts", staging / "accounts", ignore=ignore_acc)
        for name in (*old_items, ".focusdesk-desktop"):  # Without this mark the app refuses a database that lies in the folder itself.
            src, dst = cu / name, staging / name
            if src.is_dir():
                shutil.copytree(src, dst, ignore=ignore_shm)
            elif src.is_file():
                shutil.copy2(src, dst)

        dbs = [staging / db_name]
        if (staging / "accounts").is_dir():
            for acc_dir in sorted((staging / "accounts").iterdir()):
                if acc_dir.is_dir():
                    dbs.extend((acc_dir / "data" / db_name, acc_dir / "nhap" / db_name))
        for db_copy in dbs:
            desktop_home.check_not_newer(db_copy, desktop_home.NEWEST_DB)
        for db_copy in dbs:
            if db_copy.is_file():
                desktop_home.check_database(db_copy)

        desktop_home.sync_tree(staging)
        for left in ("logs", "dang_chay.lock", "dang_chay.json"):  # Of the launcher itself; there is no data here, see above.
            if (moi / left).is_dir():
                shutil.rmtree(moi / left)
            else:
                (moi / left).unlink(missing_ok=True)
        if moi.exists():
            moi.rmdir()
        staging.rename(moi)
        desktop_home.sync(moi.parent)
        desktop_home.write_whole(note, {"bo_qua": False})
        return 0
    except desktop_home.NewerDatabaseError as err:
        _xoa_do(staging, bao)
        bao(str(err))
        return 1
    except (OSError, sqlite3.Error, shutil.Error, RuntimeError):
        _xoa_do(staging, bao)
        if hoi_fn("Không sao chép được dữ liệu từ FocusDesk bản cài cũ. Mở FocusDesk với dữ liệu trống?"):
            desktop_home.write_whole(note, {"bo_qua": True})
            return 0
        return 1
    finally:
        _unlock(lock_handle)
