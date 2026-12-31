"""Luật: danh sách trần và lời khen chung chung không phải định nghĩa."""
import pytest

from mau_bai import EN, VI, cau_tu, loai


@pytest.mark.parametrize("dem,dong", [
    (EN, "The writing materials are papyrus, parchment, vellum and paper."),
    (EN, "Writing materials: papyrus, parchment, vellum, rag paper and wood pulp paper."),
    (EN, "Monastic scribes are Eadfrith of Lindisfarne, Bede of Jarrow, and Alcuin of York."),
    (EN, "The binding tools are a bone folder, a sewing frame, an iron knife, and a heavy press."),
    (VI, "Vật liệu viết là giấy dó, lụa tơ tằm, thẻ tre và phiến gỗ."),
    (VI, "Dụng cụ đóng sách: dùi gỗ, chỉ tơ, kéo sắt, bàn ép và dao xén."),
    (VI, "Các loại hình văn bia là bia đình, bia chùa, bia mộ và bia tiến sĩ."),
])
def test_a_bare_list_defines_nothing(dem, dong):
    assert loai(cau_tu(dem, dong), "định nghĩa", "thẻ nhớ") == []


@pytest.mark.parametrize("dem,dong", [
    (EN, "Papyrus is the oldest and most famous writing material."),
    (EN, "The Codex Gigas is the largest medieval manuscript."),
    (EN, "The scriptorium is the quietest room."),
    (VI, "Giấy dó là loại giấy bền nhất."),
    (VI, "Mộc bản triều Nguyễn là kho tư liệu quý giá nhất."),
    (VI, "Văn bia là nguồn sử liệu lớn nhất."),
])
def test_a_superlative_without_its_range_defines_nothing(dem, dong):
    assert loai(cau_tu(dem, dong), "định nghĩa", "thẻ nhớ") == []


@pytest.mark.parametrize("dem,dong,ten", [
    (EN, "A codex is a book made of folded sheets, sewn along one side, and protected by two wooden boards.", "codex"),
    (EN, "A palimpsest is a page of parchment, papyrus, or vellum whose first text was scraped away.", "palimpsest"),
    (EN, "Iron gall ink: a dark ink made of oak galls, iron salts and gum that bites into the parchment.", "iron gall ink"),
    (VI, "Văn bia là bài văn khắc trên đá, ghi lại công đức, tên người và ngày dựng.", "văn bia"),
    (VI, "Đỉnh Phan Xi Păng là ngọn núi cao nhất trong ba nước Đông Dương, nằm trên dãy Hoàng Liên Sơn.", "phan xi păng"),
    (VI, "Mực nho: loại mực đen làm từ muội đèn, keo da trâu và hương liệu, dùng để viết chữ Hán.", "mực nho"),
])
def test_a_definition_that_holds_a_list_or_a_range_stays(dem, dong, ten):
    assert any(ten in (q["dap_an"] + q["hoi"]).lower() for q in loai(cau_tu(dem, dong), "định nghĩa", "thẻ nhớ"))
