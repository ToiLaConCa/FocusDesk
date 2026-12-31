"""Luật: câu nêu nhiều tên của cùng một thứ thì không hỏi riêng một tên."""
import pytest

from mau_bai import EN, VI, cau_tu, loai


@pytest.mark.parametrize("dem,dong,ten", [
    (EN, "The curved staff of a bishop is called a crozier or pastoral staff in most church inventories.", "crozier"),
    (EN, "The dark stain that old iron ink leaves around letters is called haloing, ghosting or strike-through by conservators.", "haloing"),
    (EN, "The first page of a printed book is known as the frontispiece, title leaf or opening page among the dealers of Leipzig.", "frontispiece"),
    (VI, "Tấm gỗ khắc chữ ngược để in sách được gọi là mộc bản hoặc ván khắc.", "mộc bản"),
    (VI, "Tờ lụa vàng ghi việc nhà vua ban chức tước cho quan lại được gọi là sắc phong hay cáo mệnh.", "sắc phong"),
    (VI, "Bức tranh in từ ván gỗ ở làng Đông Hồ được gọi là tranh điệp, tranh Tết hoặc tranh ván.", "tranh điệp"),
])
def test_no_naming_question_for_one_of_several_names(dem, dong, ten):
    assert not [q for q in loai(cau_tu(dem, dong), "tên gọi") if q["dap_an"].lower() == ten]


@pytest.mark.parametrize("dem,dong,ten", [
    (EN, "The curved staff of a bishop is called a crozier, and it is carried in processions or placed beside the altar.", "crozier"),
    (EN, "The dark stain that old iron ink leaves around letters is called haloing by the conservators of Vienna.", "haloing"),
    (EN, "The page of parchment that was scraped and written again is called a palimpsest in every library or museum.", "palimpsest"),
    (VI, "Tấm gỗ khắc chữ ngược để in sách được gọi là mộc bản.", "mộc bản"),
    (VI, "Tờ lụa vàng ghi việc nhà vua ban chức tước cho quan lại được gọi là sắc phong.", "sắc phong"),
])
def test_the_only_name_is_still_asked(dem, dong, ten):
    assert [q for q in loai(cau_tu(dem, dong), "tên gọi") if q["dap_an"].lower() == ten]


@pytest.mark.parametrize("dem,dong,ten", [
    (EN, "The curved staff of a bishop is called a crozier, pastoral staff or crook. A crozier is heavy. Smiths forge each crozier slowly.", "crozier"),
    (EN, "The stain that iron ink leaves is known as haloing, ghosting or burn. Damp speeds up haloing. Paper with haloing breaks.", "haloing"),
    (VI, "Tấm gỗ khắc chữ ngược để in sách được gọi là mộc bản, ván khắc hoặc bản khắc. Mộc bản rất nặng. Thợ trổ mộc bản rất chậm.", "mộc bản"),
    (VI, "Tờ lụa vàng ghi việc nhà vua ban chức tước được gọi là sắc phong, cáo mệnh hay chế phong. Sắc phong rất quý. Làng nào cũng giữ sắc phong.", "sắc phong"),
])
def test_no_gap_for_one_of_several_names_either(dem, dong, ten):
    dau = dong.split(". ")[0][:30]
    assert not [q for q in cau_tu(dem, dong) if q["dap_an"].lower() == ten and "_____" in q["hoi"] and q["nguon"].startswith(dau)]
