"""So bộ sinh câu hỏi hiện tại với bản của một commit: cùng câu, cùng thứ tự, cùng lựa chọn, cùng lời nhắn.

Chạy ở gốc repo: python tests/qgen/bao_toan.py <commit>
"""
import importlib
import io
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

GOC = Path(__file__).resolve().parents[2]
TAI_LIEU = [*sorted((GOC / "tests/qgen/kiem_tra/tai_lieu").glob("*.txt")), *sorted((GOC / "tests/qgen/kiem_tra/dau_vao_la").glob("*.txt"))]


def _nap(thu_muc):
    for ten in [ten for ten in sys.modules if ten == "backend" or ten.startswith("backend.")]:
        del sys.modules[ten]
    sys.path.insert(0, str(thu_muc))
    try:
        return importlib.import_module("backend.qgen")
    finally:
        sys.path.pop(0)


def khac_nhau(cu, moi):
    """Từng câu thêm, mất, đổi giữa hai kết quả (câu hỏi, lời nhắn) của một tài liệu. Câu là "đổi" khi còn cùng dạng và lời hỏi."""
    a, b = ({(x["dang"], x["hoi"]): x for x in kq} for kq, _ in (cu, moi))
    dong = [f"  - mất  [{k[0]}] {k[1]} → {a[k]['dap_an']}" for k in a if k not in b]
    dong += [f"  + thêm [{k[0]}] {k[1]} → {b[k]['dap_an']}" for k in b if k not in a]
    for k in (k for k in a if k in b and a[k] != b[k]):
        dong.append(f"  ~ đổi  [{k[0]}] {k[1]}")
        dong += [f"      {t}: {a[k].get(t)!r} -> {b[k].get(t)!r}" for t in sorted({*a[k], *b[k]}) if a[k].get(t) != b[k].get(t)]
    if cu[1] != moi[1]:
        dong.append(f"  lời nhắn: {cu[1]!r} -> {moi[1]!r}")
    if not dong and cu != moi:
        dong.append("  cùng câu, khác thứ tự hoặc có câu trùng lời")
    return dong


def main(commit):
    if not TAI_LIEU:
        print("THIẾU TÀI LIỆU: không có tests/qgen/kiem_tra (bản mã nguồn công khai không kèm), nên chưa so được gì")
        return 2
    goi = subprocess.run(["git", "archive", commit, "backend/qgen"], cwd=GOC, capture_output=True, check=True).stdout
    khac = 0
    with tempfile.TemporaryDirectory() as tam:
        with tarfile.open(fileobj=io.BytesIO(goi)) as tep:
            tep.extractall(tam, filter="data")
        cu, moi = _nap(tam), _nap(GOC)
        assert Path(cu.__file__).is_relative_to(tam) and Path(moi.__file__).is_relative_to(GOC)
        for tep in TAI_LIEU:
            chu = tep.read_text(encoding="utf-8")
            truoc, sau = cu.sinh_tai_lieu(chu), moi.sinh_tai_lieu(chu)
            if truoc != sau:
                khac += 1
                print("KHÁC:", tep.name, *khac_nhau(truoc, sau), sep="\n")
    print(f"{len(TAI_LIEU) - khac}/{len(TAI_LIEU)} tài liệu giống hệt {commit}")
    return 1 if khac else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
