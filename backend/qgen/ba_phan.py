"""Nơi duy nhất chọn nguồn của ba phần Fish tự viết. Đổi "tham_khao" thành "cua_fish" ở dòng của phần đã viết xong."""
from collections import namedtuple

NGUON_TACH_TU = "tham_khao"
NGUON_CHAM_TU_KHOA = "tham_khao"
NGUON_DAP_AN_NHIEU = "tham_khao"

# Mọi thứ phần chọn đáp án nhiễu cần biết về một thuật ngữ (đáp án đúng hoặc ứng viên):
#   ten           "bộ nhớ ảo", chữ thường, các từ cách nhau một dấu cách
#   am            ("bộ", "nhớ", "ảo"): các từ đã đưa về dạng gốc (tiếng Anh: số ít)
#   noi_dung      am trừ các hư từ ("của", "the"...)
#   diem          điểm từ khoá
#   co_dinh_nghia tài liệu có câu định nghĩa cho nó
#   loai          tối đa hai từ đầu của câu định nghĩa: ("vùng", "nhớ")
#   dong_nghia    tập các tên khác của nó, kể cả chữ viết tắt
#   lien_quan     tập các thuật ngữ là loại cha, loại con, hoặc được liệt kê cạnh nó
ThuatNgu = namedtuple("ThuatNgu", "ten am noi_dung diem co_dinh_nghia loai dong_nghia lien_quan")

if NGUON_TACH_TU == "cua_fish":
    from .cua_fish.tach_tu import Trie, tach
else:
    from .tham_khao.tach_tu import Trie, tach
if NGUON_CHAM_TU_KHOA == "cua_fish":
    from .cua_fish.cham_tu_khoa import diem_cum, diem_tu_khoa, do_hiem
else:
    from .tham_khao.cham_tu_khoa import diem_cum, diem_tu_khoa, do_hiem
if NGUON_DAP_AN_NHIEU == "cua_fish":
    from .cua_fish.dap_an_nhieu import chon
else:
    from .tham_khao.dap_an_nhieu import chon

__all__ = ["ThuatNgu", "Trie", "chon", "diem_cum", "diem_tu_khoa", "do_hiem", "tach"]
