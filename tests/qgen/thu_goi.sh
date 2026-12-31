#!/usr/bin/env bash
# Đóng backend/qgen thành wheel, cài vào một venv sạch khi đã cắt mạng, rồi sinh câu từ một file thật.
#   bash tests/qgen/thu_goi.sh          cần mạng ở bước tải thư viện; bước cài và chạy thì không có mạng
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/../.."
TAM="$(mktemp -d)"; trap 'rm -rf "$TAM"' EXIT
PY="${PYTHON:-python3}"
mkdir "$TAM/nguon"; git archive "${BAN:-HEAD}" backend/qgen | tar -x -C "$TAM/nguon"                    # bản sao: build không để lại gì trong repo
"$PY" -m venv "$TAM/build"; "$TAM/build/bin/pip" install -q --disable-pip-version-check "setuptools>=77" wheel
"$TAM/build/bin/pip" wheel -q --disable-pip-version-check --no-deps --no-build-isolation -w "$TAM/wheel" "$TAM/nguon/backend/qgen"
"$TAM/build/bin/pip" download -q --disable-pip-version-check -d "$TAM/wheel" "$TAM"/wheel/bo_sinh_cau_hoi-*.whl
"$PY" -m venv "$TAM/sach"
cp tests/qgen/kiem_tra/tai_lieu/en_bio_components_of_the_blood.txt "$TAM/bai.txt"
cp tests/qgen/kiem_tra/tai_lieu/vi_chung_khoan.txt "$TAM/bai_vi.txt"
cat > "$TAM/thu.py" <<'HET'
import socket, sys
try:
    socket.create_connection(("1.1.1.1", 53), 2); sys.exit("vẫn còn mạng")
except OSError:
    pass
import bo_sinh_cau_hoi as b
assert "site-packages" in b.__file__, b.__file__
for tep in ("bai.txt", "bai_vi.txt"):
    cau, loi_nhan = b.sinh_tai_lieu(b.doc_file(tep))
    assert cau, loi_nhan
    print(len(cau), "câu |", loi_nhan)
print("bo_sinh_cau_hoi", b.__version__, "đạt")
HET
cd "$TAM"
unshare -Urn sh -c './sach/bin/pip install -q --no-index --find-links wheel bo-sinh-cau-hoi && env -i PATH=/usr/bin ./sach/bin/python thu.py && ./sach/bin/python -m bo_sinh_cau_hoi bai.txt | head -5 && ./sach/bin/pip show -f bo-sinh-cau-hoi | grep -c GIAY_PHEP'
