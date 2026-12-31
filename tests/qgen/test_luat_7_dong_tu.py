"""Luật: thuật ngữ không mang theo trạng từ hay động từ của câu."""
import pytest

from backend.qgen.sinh_cau_hoi import sinh
from mau_bai import EN, VI, cau_tu


def _nhac_toi(kq):
    return " | ".join(q["dap_an"] + " " + q["hoi"].split("“")[-1] if q["dang"].startswith("thẻ") else q["dap_an"] for q in kq).lower()


@pytest.mark.parametrize("dem,dong,sai", [
    (EN, "Palimpsest sometimes means a manuscript page whose older text was scraped away to reuse the parchment.", "sometime"),
    (EN, "Vellum often refers to a fine writing surface that is prepared from the skin of a young calf.", "often"),
    (EN, "Marginalia usually are the notes that readers wrote beside the main text of a manuscript.", "usual"),
    (VI, "Mộc bản đôi khi là tấm gỗ khắc chữ ngược dùng để in sách trong các ngôi chùa cổ.", "đôi khi"),
    (VI, "Sắc phong thường là văn bản của nhà vua dùng để phong chức tước cho một vị thần làng.", "thường"),
    (VI, "Gia phả thỉnh thoảng là cuốn sổ ghi lại tên tuổi và ngày mất của nhiều đời trong một dòng họ.", "thỉnh thoảng"),
])
def test_an_adverb_is_never_part_of_a_term(dem, dong, sai):
    assert sai not in _nhac_toi(cau_tu(dem, dong))


@pytest.mark.parametrize("dem,dong", [
    (EN, "The manuscript that survived is a parchment volume that holds the oldest copy of the poem."),
    (EN, "The empire which fell is a state that had ruled the northern coast for three hundred years."),
    (EN, "The guild that began is an association of printers that controlled the book trade in the city."),
    (VI, "Bản thảo mà nhà sư chép là cuốn sách ghi lại toàn bộ bài thơ cổ nhất của vùng này."),
    (VI, "Vương quốc sụp đổ là một nhà nước từng cai trị vùng ven biển phía bắc suốt ba trăm năm."),
    (VI, "Phường in ra đời là một hội nghề của thợ khắc chữ nắm toàn bộ việc bán sách trong thành."),
])
def test_what_holds_a_verb_of_its_own_is_no_term(dem, dong):
    assert [q for q in cau_tu(dem, dong) if q["dang"].split(",")[0] in ("định nghĩa", "thẻ nhớ")] == []


@pytest.mark.parametrize("dem,dong,ten", [
    (EN, "Palimpsest means a manuscript page whose older text was scraped away to reuse the parchment.", "palimpsest"),
    (EN, "Vellum is a fine writing surface that is prepared from the skin of a young calf.", "vellum"),
    (EN, "Rag paper is a durable writing surface that is made from the fibres of cotton cloth.", "rag paper"),
    (VI, "Mộc bản là tấm gỗ khắc chữ ngược dùng để in sách trong các ngôi chùa cổ.", "mộc bản"),
    (VI, "Sắc phong là văn bản của nhà vua dùng để phong chức tước cho một vị thần làng.", "sắc phong"),
    (VI, "Hiện tượng sụp đổ dây chuyền là việc một toà nhà đổ kéo theo các toà nhà ở sát bên cạnh.", "sụp đổ"),
])
def test_plain_terms_are_still_asked(dem, dong, ten):
    assert ten in _nhac_toi(cau_tu(dem, dong))


@pytest.mark.parametrize("dong,tu", [
    ("Resins coagulate on warm panels. In damp studios, oil resins (varnishes) coagulate into yellow drops on the panel. "
     "They coagulate slowly in Florence. Waxes do not coagulate in cold crypts.", "coagulate"),
    ("Glazes delaminate from old tiles. In wet winters, tin glazes (whites) delaminate from the clay of the tile. "
     "They delaminate slowly in Delft. Thin glazes do not delaminate in dry rooms.", "delaminate"),
])
def test_a_word_the_document_uses_as_a_verb_is_no_answer(dong, tu):
    assert not [q for q in cau_tu(EN, dong) if q["dap_an"].lower() == tu]


def test_a_noun_after_to_or_and_is_still_a_term():
    dong = ("Painters add glue to gypsum and gypsum hardens on the panel. In damp studios, gypsum cracks slowly. "
            "In Siena, craftsmen spread gypsum over poplar panels before the gold leaf is laid.")
    assert "gypsum" in {q["dap_an"].lower() for q in cau_tu(EN, dong)} | set(sinh(f"{EN}\n\n{dong}")[1])
