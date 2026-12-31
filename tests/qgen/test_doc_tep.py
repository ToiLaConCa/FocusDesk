"""Đọc tệp chữ theo mã của Notepad trên Windows, và giữ đúng k câu điểm cao nhất."""
import unicodedata

import pytest

from backend.qgen import doc_file
from backend.qgen import sinh_cau_hoi as S

CHU = unicodedata.normalize("NFC", "Trường đại học dạy cấu trúc dữ liệu.")


@pytest.mark.parametrize("du_lieu", [
    CHU.encode("utf-8-sig"),
    # cp1258 ghi dấu thanh thành ký tự riêng đứng sau nguyên âm
    "Trư\u01a1\u0300ng đa\u0323i ho\u0323c da\u0323y câ\u0301u tru\u0301c dư\u0303 liê\u0323u.".encode("cp1258"),
], ids=["utf-8 có BOM", "cp1258"])
def test_doc_txt(tmp_path, du_lieu):
    tep = tmp_path / "bai.txt"
    tep.write_bytes(du_lieu)
    assert doc_file(tep) == CHU


@pytest.mark.parametrize("k, chon", [(1, [5]), (3, [5, 1, 3]), (4, [5, 1, 3, 2]), (9, [5, 1, 3, 2, 4, 0])])
def test_giu_dung_k_cau_diem_cao_nhat_bang_diem_thi_cau_truoc(monkeypatch, k, chon):
    diem = [50, 70, 60, 70, 60, 90]
    monkeypatch.setattr(S, "gom", lambda *a, **kw: [S.Nhom("mục", f"câu số {n}", [f"câu số {n}"], "") for n in range(len(diem))])
    monkeypatch.setattr(S, "ap_mau", lambda nh, *a, **kw: [("liệt kê", f"ý {nh.cau[-1]}", ["a", "b"], diem[int(nh.cau[-1])])])
    kq = S.sinh("Một tài liệu ngắn.", nguong=42, k=k)[0]
    assert [int(x["nguon"][-1]) for x in kq] == chon


@pytest.mark.parametrize("sau, la_ten", [("in", False), ("a", False), ("is", True)])
def test_chi_mot_tu_tron_ven_moi_la_dong_tu_sau_ten_gach_noi(sau, la_ten):
    # "a", "in" là chuỗi con trong chữ của mẫu động từ, nhưng không phải động từ. Từ sau gạch nối dài hơn 12 chữ cái.
    w = f"the well - acknowledgement {sau} 1990 and 1991 and 1992".split()
    assert ((1, 4) in S._vung_ten_rieng(w)[0]) is la_ten
