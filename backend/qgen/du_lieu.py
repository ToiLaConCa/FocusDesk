"""Dữ liệu đi kèm: từ điển, bảng từ thông dụng, và cách cắt một câu thành âm tiết, số, dấu câu."""
import json, os, re, sys
from collections import Counter
from .ba_phan import Trie, tach as ghep_tu
GOC = os.path.dirname(os.path.abspath(__file__))
def doc_kem(ten):
    """Đọc file dữ liệu nằm cạnh code. Đúng cả khi đã đóng gói, miễn là file được đặt đúng thư mục của package này."""
    with open(os.path.join(GOC, ten), encoding="utf8") as f: return f.read()
TOKEN = re.compile(r"\d+(?:[.,]\d+)*%?|_*[^\W\d_0-9]+(?:_[^\W_]+)+_*|_[^\W_]+|[^\W\d_]+(?:[-–/][^\W\d_]+)*|_+|[^\w\s]", re.U)

def nap_tu_dien(ten="Viet74K.txt"):
    ds = [d.strip().lower() for d in doc_kem(ten).splitlines()]
    return Trie(d for d in ds if 2 <= len(d.split()) <= 4)

def tach(cau, td):
    """'Ngăn xếp là cấu trúc dữ liệu' -> ['Ngăn', 'xếp', 'là', 'cấu trúc', 'dữ liệu']; giữ dấu câu và chữ hoa."""
    return ghep_tu(TOKEN.findall(cau), td)

if __name__ == "__main__":     # dựng bảng từ thông dụng: python3 -m backend.qgen.du_lieu <thư mục .txt> <file ra>
    td = nap_tu_dien(); df1, df2, n = Counter(), Counter(), 0
    for f in sorted(os.listdir(sys.argv[1])):
        try: s = open(os.path.join(sys.argv[1], f), encoding="utf8").read(40000)
        except Exception: continue
        if len(s) < 800: continue
        n += 1; mot, hai = set(), set()
        for dong in s.splitlines():
            w = [t.lower() for t in tach(dong, td)]
            mot.update(t for t in w if t[0].isalpha())
            hai.update(a + " " + b for a, b in zip(w, w[1:]) if a[0].isalpha() and b[0].isalpha())
        df1.update(mot); df2.update(hai)
    nguong = max(5, n // 500)
    bang = {k: v for k, v in df1.items() if v >= nguong}
    bang.update({k: v for k, v in df2.items() if v >= nguong * 2 and k not in bang})
    json.dump({"n": n, "nguong": nguong, "df": bang}, open(sys.argv[2], "w", encoding="utf8"), ensure_ascii=False)
    print(n, "bài,", len(bang), "mục, ngưỡng", nguong)
