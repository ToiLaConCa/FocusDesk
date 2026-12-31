"""Luật: nhãn trở lại nhiều lần với nội dung khác nhau ("Tình trạng: ...") không phải thuật ngữ."""
import pytest

from backend.qgen.sinh_cau_hoi import _bo_nhan_lap, khop_dn_sach
from mau_bai import EN, VI, cau_tu, loai


@pytest.mark.parametrize("dem,bang", [
    (EN, "Material: a sheet of parchment that is scraped thin on both sides\nCondition: a leaf that is torn along the fold and stained by water\n"
         "Material: a strip of papyrus that is glued to the next one\nCondition: a cover that is broken in the middle and eaten by worms"),
    (VI, "Chất liệu: một tấm gỗ thị được bào nhẵn cả hai mặt\nTình trạng: một phiến gỗ bị mối ăn thủng ở góc trái phía dưới\n"
         "Chất liệu: một tờ giấy dó được quét nhựa cậy để chống ẩm\nTình trạng: một tờ bìa bị rách ở mép và ố vàng vì nước mưa"),
    (EN, "# Folio 12\n\nHand: a rounded script that was written by a left-handed monk\n\n# Folio 40\n\nHand: a pointed script that was written by a hurried clerk"),
])
def test_a_label_that_comes_back_with_other_contents_is_no_term(dem, bang):
    assert loai(cau_tu(dem, bang), "định nghĩa", "thẻ nhớ", "tên gọi") == []


@pytest.mark.parametrize("dem,bang,so", [
    (EN, "Folio: a sheet of parchment that is folded once to make two leaves\nQuire: a small stack of folded sheets that is sewn through the fold\n"
         "Colophon: a note at the end of a book that names its scribe", 3),
    (VI, "Mộc bản: tấm gỗ khắc chữ ngược dùng để in sách trong chùa\nVăn bia: bài văn khắc trên đá để ghi lại công đức của một người\n"
         "Sắc phong: văn bản của nhà vua dùng để phong chức tước cho thần làng", 3),
])
def test_lines_with_labels_of_their_own_are_definitions(dem, bang, so):
    assert len(loai(cau_tu(dem, bang), "thẻ nhớ")) == so


def test_a_term_that_is_explained_twice_stays():
    vb = ("Quire: a small stack of folded sheets that is sewn through the fold\n\n# Summary\n\n"
          "Quire: the stack of folded sheets from which a bound book is built up")
    assert loai(cau_tu(EN, vb), "thẻ nhớ")


LOP = ("# Anatomy of a codex\n\nFolios – Are sheets that carry the text of a codex.\nClasps – Are fittings that hold the covers of a codex together\n\n")


def test_a_term_defined_once_stays_when_its_label_only_lists_things_later():
    """Slide OOP: "Fields – Are variables that ..." rồi "Fields: color, ink_level" ở các ví dụ sau."""
    vb = LOP + ("# Example 1\n\nFolios: vellum (calf), paper (rag), margin (wide)\nClasps: brass hook, leather strap, silver pin\n\n"
                "# Example 2\n\nFolios: papyrus (reed), gutter (narrow), ruling (ink)\nClasps: iron plate, woven ribbon, bone peg")
    kq = loai(cau_tu(EN, vb), "định nghĩa", "thẻ nhớ")
    assert {q["nguon"].split(" ")[0] for q in kq} == {"Folios", "Clasps"}
    assert all("Are " in q["nguon"] for q in kq)


def test_a_later_line_that_happens_to_look_like_a_definition_is_no_definition():
    """Slide PPL: ba dòng "Thao tác: ..." dưới ba mục, chỉ dòng cuối khớp mẫu định nghĩa."""
    bang = ("Thao tác: Xử lý các bản khắc (gỗ, đá, đồng), bản in (lụa, giấy), và lời đề tựa (thơ, văn).\n"
            "Thao tác: Xử lý các kệ sách (cao, thấp), hộp tranh (lớn, nhỏ), và tủ bản đồ (cũ, mới).\n"
            "Thao tác: Cấp phát giấy khi tạo bản in mới; thu hồi giấy tự động hoặc thu hồi khi ván khắc thoát khỏi xưởng in.")
    assert [bool(khop_dn_sach(d.rstrip("."))) for d in bang.splitlines()] == [False, False, True]
    assert _bo_nhan_lap([("", "cau", d) for d in bang.splitlines()]) == []


@pytest.mark.parametrize("dem,bang", [
    (EN, "Material: a sheet of parchment that is scraped thin on both sides\nCondition: torn along the fold and stained by river water\n"
         "Material: a strip of papyrus that is glued to the next one\nCondition: broken in the middle and eaten by hungry worms\n"
         "Material: vellum (calf), paper (rag), linen (old)"),
    (VI, "Chất liệu: một tấm gỗ thị được bào nhẵn cả hai mặt\nTình trạng: rách ở mép và ố vàng vì nước mưa\n"
         "Chất liệu: một tờ giấy dó được quét nhựa cậy để chống ẩm\nTình trạng: thủng ở góc trái phía dưới vì mối ăn"),
])
def test_two_different_definitions_under_one_label_are_a_table_of_prose(dem, bang):
    assert loai(cau_tu(dem, bang), "định nghĩa", "thẻ nhớ", "tên gọi") == []


def test_two_definitions_that_differ_in_one_word_are_two_definitions():
    vb = ("# Galvanic cells\n\nAnodes – Are electrodes that carry a negative charge during operation.\n\n"
          "# Electrolytic cells\n\nAnodes – Are electrodes that carry a positive charge during operation.\n\n"
          "# Materials\n\nAnodes: zinc, graphite, platinum, copper")
    assert loai(cau_tu(EN, vb), "định nghĩa", "thẻ nhớ", "tên gọi") == []


def test_two_definitions_that_differ_only_in_the_case_of_a_unit_are_two_definitions():
    vb = ("# Small sensors\n\nSensors – Are devices that measure currents expressed in mA during operation.\n\n"
          "# Large sensors\n\nSensors – Are devices that measure currents expressed in MA during operation.\n\n"
          "# Materials\n\nSensors: zinc, graphite, platinum, copper")
    assert loai(cau_tu(EN, vb), "định nghĩa", "thẻ nhớ", "tên gọi") == []
