"""Luật: mô tả hay đáp án còn dính vào câu khác ("another factor", "X xảy ra") thì không dùng."""
import pytest

from backend.qgen.sinh_cau_hoi import sinh
from mau_bai import EN, VI, cau_tu, loai


@pytest.mark.parametrize("dem,dong", [
    (EN, "Humidity is another factor that can damage the bindings of old books."),
    (EN, "Vellum is another writing surface that is made from the skin of calves."),
    (EN, "Woodworm is the other enemy that destroys the covers of medieval books."),
    (VI, "Mối mọt là một tác nhân khác phá huỷ bìa sách trong kho lưu trữ."),
    (VI, "Giấy điệp là loại giấy khác được quét bột vỏ sò lấp lánh."),
    (VI, "Độ ẩm là một nguyên nhân nữa làm cong các tấm ván khắc cổ."),
])
def test_a_description_that_counts_on_from_another_defines_nothing(dem, dong):
    assert loai(cau_tu(dem, dong), "định nghĩa", "thẻ nhớ") == []


@pytest.mark.parametrize("dem,dong", [
    (EN, "Vellum is a writing surface that is made from the skin of calves."),
    (EN, "A palimpsest is a page that was scraped so that another text could be written on it."),
    (EN, "Woodworm is a larva that digs tunnels through the covers of medieval books."),
    (VI, "Giấy điệp là loại giấy được quét bột vỏ sò lấp lánh."),
    (VI, "Mục lục là danh sách tên các chương giúp người đọc tìm chương khác nhanh hơn."),
    (VI, "Mộc bản là tấm gỗ khắc chữ ngược dùng để in sách."),
])
def test_a_description_of_its_own_stays(dem, dong):
    assert loai(cau_tu(dem, dong), "định nghĩa", "thẻ nhớ")


def test_a_term_does_not_take_the_verb_happen_along():
    dong = ("Sóng thần xảy ra sau trận rung ngoài khơi. Khi sóng thần xảy ra, cầu treo bị cuốn trôi. Sóng thần xảy ra nhanh ở Nhật Bản. Người dân sợ sóng thần. "
            "Hoả hoạn xảy ra trong kho giấy. Khi hoả hoạn xảy ra, thủ thư đóng cửa kho. Hoả hoạn xảy ra nhanh ở nhà gỗ. Kho giấy sợ hoả hoạn.")
    ten = set(sinh(f"{VI}\n\n{dong}")[1])
    assert not [t for t in ten if t.endswith("xảy ra")]
    assert {"sóng thần", "hoả hoạn"} <= ten
