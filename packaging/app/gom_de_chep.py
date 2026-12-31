"""Gom đúng những gì máy Windows cần để build vào một tệp zip: python gom_de_chep.py -> ra/FocusDesk-build-thu.zip"""
import subprocess
import zipfile
from pathlib import Path

DAY = Path(__file__).resolve().parent
GOC = DAY.parents[1]


def gom(dich: Path) -> Path:
    dich.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dich, "w", zipfile.ZIP_DEFLATED) as z:
        # Chỉ tệp có trong git: .env, database hay tài liệu nằm lạc trong thư mục không bao giờ lọt vào.
        ds = subprocess.run(["git", "-C", str(GOC), "ls-files", "-z", "LICENSE", "NOTICE", "PRIVACY.md", "packaging/app", "backend", "frontend"], capture_output=True, check=True).stdout
        for ten in sorted(filter(None, ds.decode().split("\0"))):
            f = GOC / ten
            if f.is_file() and not f.is_symlink():
                z.write(f, ten)
    return dich


if __name__ == "__main__":
    print(gom(DAY / "ra" / "FocusDesk-build-thu.zip"))
