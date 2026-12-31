"""Các luật 7 không được chậm đi theo bình phương độ dài: bảng nhiều nghìn dòng, câu dài cả trang."""
import time

import pytest

from backend.qgen import sinh_cau_hoi as g


def _giay(viec):
    t = time.process_time(); viec(); return time.process_time() - t


@pytest.mark.parametrize("n", [4000])
def test_a_table_with_thousands_of_rows_under_one_label(n):
    doan = [("", "cau", f"Tình trạng: hiện vật số {i} nằm ở tủ kính thứ {i % 97} của phòng trưng bày") for i in range(n)]
    assert _giay(lambda: g._bo_nhan_lap(doan)) < 1


@pytest.mark.parametrize("n", [3000])
def test_a_sentence_of_a_whole_page(n):
    assert _giay(lambda: g._cau_dut_giua("kho sách cổ " + "Thăng Long giữ mộc bản của " * n)) < 1
