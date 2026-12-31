"""Chấm điểm từ khoá: càng hiếm ngoài đời, càng hay gặp trong tài liệu, càng nhiều bằng chứng thì điểm càng cao."""
import math


def do_hiem(muc, moc, khoang):
    """Độ hiếm 0..1 của một từ. muc: mức thông dụng (thang log); từ moc trở lên là 0, từ moc - khoang trở xuống là 1."""
    return min(1.0, max(0.0, (moc - muc) / khoang))


def diem_cum(hiem_tu, hiem_cap=()):
    """Độ đặc trưng 0..1 của một cụm, tính từ độ hiếm của từng từ và của từng cặp từ đứng cạnh nhau (nếu có số liệu)."""
    if len(hiem_tu) == 1:
        return hiem_tu[0]
    if hiem_cap:
        return max(hiem_cap) * .5 + .5 * max(hiem_tu)
    return min(1.0, .4 + .5 * max(hiem_tu))


def diem_tu_khoa(dac_trung, so_lan, so_bang_chung):
    """Điểm cuối của một thuật ngữ: 30 x độ đặc trưng + 8 x log2(số lần + 1), tối đa 24 + 12 x số bằng chứng."""
    return 30 * dac_trung + 8 * min(3, math.log2(so_lan + 1)) + 12 * so_bang_chung
