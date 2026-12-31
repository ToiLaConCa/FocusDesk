"""Luật: lời khen chê, lời kể không phải định nghĩa."""
import pytest

from mau_bai import EN, VI, cau_tu, loai


@pytest.mark.parametrize("dem,dong", [
    (EN, "Humidity is a major determinant, along with light, of the age of a book."),
    (EN, "Provenance is a critical tool for successfully understanding old collections."),
    (EN, "Marbling is a popular craft among the bookbinders of Florence and Venice."),
    (EN, "Parchment is a durable sheet of skin for writing, but we rarely see it in shops."),
    (VI, "Độ ẩm là yếu tố quan trọng quyết định tuổi thọ của một cuốn sách cổ."),
    (VI, "Gia phả là tư liệu quý giá đối với các dòng họ lớn ở Bắc Bộ."),
    (VI, "Mộc bản là kho báu vô giá của nền văn hoá dân tộc Việt Nam."),
    (VI, "Phục chế là một nghề lâu đời trong bảo tàng, nhưng chúng ta ít khi nhắc tới nó."),
])
def test_a_verdict_or_a_story_defines_nothing(dem, dong):
    assert loai(cau_tu(dem, dong), "định nghĩa", "thẻ nhớ") == []


@pytest.mark.parametrize("dem,dong", [
    (EN, "Glazing is a useful trick in which you brush a thin layer of oil over dry paint."),
    (EN, "Gesso is a common ground that is made from chalk and rabbit skin glue."),
    (EN, "A thurible is a metal bowl on chains in which incense burns."),
    (EN, "Sizing is a crucial coating keeping the ink on the surface of the paper."),
    (VI, "Luật tam nguyên là một nguyên lý quan trọng khẳng định rằng mọi bức tranh dựng từ ba màu gốc."),
    (EN, "Buckram is a stiff cloth of cotton, but not of silk, that covers the boards of a book."),
    (VI, "Gia phả là quyển sổ ghi tên tuổi các đời của một dòng họ."),
    (VI, "Sơn mài là chất liệu phổ biến được làm từ nhựa cây sơn và mài nhẵn nhiều lớp."),
    (VI, "Thư khố là nơi cất giữ sách vở và giấy tờ quan trọng của triều đình."),
])
def test_a_definition_with_a_feature_stays(dem, dong):
    assert loai(cau_tu(dem, dong), "định nghĩa", "thẻ nhớ")
