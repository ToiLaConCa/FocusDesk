"""Chấm điểm từ khoá. Mỗi ví dụ có phép tính để dò lại trên giấy."""
import pytest
from conftest import ban_dang_kiem

phan = ban_dang_kiem("cham_tu_khoa")


@pytest.mark.parametrize(("muc", "ket_qua"), [
    (5.0, 0.0),    # đúng mốc: (5 - 5) / 2 = 0
    (4.0, 0.5),    # (5 - 4) / 2 = 0.5
    (3.5, 0.75),   # (5 - 3.5) / 2 = 0.75
    (3.0, 1.0),    # (5 - 3) / 2 = 1
    (7.7, 0.0),    # từ rất thông dụng như "the": (5 - 7.7) / 2 âm -> cắt ở 0
    (0.0, 1.0),    # từ chưa từng thấy: 5 / 2 = 2.5 -> cắt ở 1
])
def test_do_hiem(muc, ket_qua):
    assert phan.do_hiem(muc, 5.0, 2.0) == pytest.approx(ket_qua)


def test_tu_cang_thong_dung_cang_it_hiem():
    day = [phan.do_hiem(muc / 10, 6.0, 3.0) for muc in range(0, 80)]
    assert day == sorted(day, reverse=True) and min(day) == 0 and max(day) == 1


@pytest.mark.parametrize(("hiem_tu", "hiem_cap", "ket_qua"), [
    ([0.3], (), 0.3),                   # một từ: chính nó
    ([0.3], [], 0.3),
    ([0.2, 0.6], [1.0], 0.8),           # 0.5 x 1.0 + 0.5 x 0.6 = 0.5 + 0.3
    ([0.0, 0.0], [0.9], 0.45),          # hai từ thường ghép lại thành cặp hiếm: 0.45 + 0
    ([0.2, 0.4, 0.8], [0.1, 0.5], 0.65),  # cặp hiếm nhất 0.5, từ hiếm nhất 0.8: 0.25 + 0.4
    ([0.2, 0.6], (), 0.7),              # không có số liệu về cặp: 0.4 + 0.5 x 0.6
    ([1.0, 1.0], (), 0.9),              # 0.4 + 0.5
    ([0.0, 0.0], (), 0.4),
])
def test_diem_cum(hiem_tu, hiem_cap, ket_qua):
    assert phan.diem_cum(hiem_tu, hiem_cap) == pytest.approx(ket_qua)


@pytest.mark.parametrize(("dac_trung", "so_lan", "so_bang_chung", "ket_qua"), [
    (0.5, 3, 1, 43.0),    # 15 + 8 x log2(4) + 12 = 15 + 16 + 12
    (1.0, 1, 2, 62.0),    # 30 + 8 x log2(2) + 24 = 30 + 8 + 24
    (0.0, 7, 0, 24.0),    # 0 + 8 x log2(8) = 8 x 3
    (0.0, 1000, 0, 24.0),  # log2(1001) gần 10 nhưng chỉ tính 3: nhắc 1000 lần không hơn nhắc 7 lần
    (0.6, 1, 3, 62.0),    # 18 + 8 + 36
])
def test_diem_tu_khoa(dac_trung, so_lan, so_bang_chung, ket_qua):
    assert phan.diem_tu_khoa(dac_trung, so_lan, so_bang_chung) == pytest.approx(ket_qua)
