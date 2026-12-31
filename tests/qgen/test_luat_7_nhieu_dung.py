"""Luật: đáp án nhiễu mà mô tả cũng đúng với nó thì không được đưa vào."""
import pytest

from mau_bai import EN, VI, cau_tu, loai

_EN = """A monstrance is a container that shows the consecrated bread behind glass.

A chasuble is a wide robe without sleeves that a priest wears at the altar.

A crozier is a staff with a curved top that a bishop carries.

A thurible is a metal bowl on chains in which incense burns."""
_VI = """Chùa là nơi các nhà sư tu hành và thờ Phật.

Văn miếu là nơi thờ Khổng Tử và các bậc hiền triết.

Từ đường là ngôi nhà mà một dòng họ dựng lên để thờ tổ tiên.

Chuông là nhạc khí bằng đồng treo trên gác cao của ngôi chùa.

Khánh là phiến đá hoặc đồng được gõ để báo giờ lễ."""


def _chon(dem, vb, dap_an):
    return [q["chon"] for q in loai(cau_tu(dem, vb), "định nghĩa") if q["dap_an"].lower() == dap_an]


@pytest.mark.parametrize("dem,nen,chung,rieng,ten_chung,ten_rieng", [
    (EN, _EN, "A reliquary is a container that holds the remains of a saint.",
     "A phylactery is a container that holds the remains of a saint and hangs from the neck.", "reliquary", "Phylactery"),
    (EN, _EN, "A codex is a stack of leaves that is sewn along one side.",
     "A pamphlet is a thin stack of leaves that is sewn along one side without any boards or leather.", "codex", "Pamphlet"),
    (EN, _EN, "A cloister is a covered walk around the garden of an abbey.",
     "An ambulatory is a covered stone walk around the inner garden of an abbey with painted vaults overhead.", "cloister", "Ambulatory"),
    (VI, _VI, "Hòm sách là đồ gỗ đựng kinh sách của nhà chùa.",
     "Tráp sơn là đồ gỗ nhỏ có khoá đồng đựng kinh sách của nhà chùa khi đi đường xa.", "hòm sách", "Tráp sơn"),
    (VI, _VI, "Câu đối là hai vế chữ treo song song trên cột nhà.",
     "Liễn gỗ là hai vế chữ khắc nổi thếp vàng treo song song trên cột nhà vào dịp lễ lớn.", "câu đối", "Liễn gỗ"),
    (VI, _VI, "Ấn triện là con dấu khắc chữ dùng để đóng lên văn bản.",
     "Kim bảo là con dấu bằng vàng khắc chữ dùng để đóng lên văn bản của nhà vua.", "ấn triện", "Kim bảo"),
])
def test_a_choice_that_the_description_fits_too_is_refused(dem, nen, chung, rieng, ten_chung, ten_rieng):
    cac = _chon(dem, f"{nen}\n\n{chung}\n\n{rieng}", ten_chung)
    assert not [c for c in cac if ten_rieng in c]


@pytest.mark.parametrize("dem,nen,cha,con,ten_cha,ten_con", [
    (EN, _EN, "A manuscript is a text written by hand on parchment or paper.", "A palimpsest is a manuscript whose first text was scraped away.", "manuscript", "Palimpsest"),
    (EN, _EN, "A binding is the cover that holds the leaves of a book together.", "A girdle book is a small binding with a long leather tail for the belt.", "binding", "Girdle book"),
    (VI, _VI, "Bia ký là bài văn khắc trên đá để ghi lại sự việc.", "Mộ chí là bia ký chôn theo người chết trong lòng đất.", "bia ký", "Mộ chí"),
    (VI, _VI, "Tranh khắc là bức tranh in ra từ tấm ván gỗ.", "Tranh Đông Hồ là tranh khắc in trên giấy quét bột vỏ điệp.", "tranh khắc", "Tranh Đông Hồ"),
])
def test_a_kind_of_the_answer_is_no_wrong_choice(dem, nen, cha, con, ten_cha, ten_con):
    cac = _chon(dem, f"{nen}\n\n{cha}\n\n{con}", ten_cha)
    assert cac and not [c for c in cac if ten_con in c]


@pytest.mark.parametrize("dem,nen,ten", [(EN, _EN, "crozier"), (EN, _EN, "thurible"), (EN, _EN, "chasuble")])
def test_other_things_stay_as_choices(dem, nen, ten):
    assert [len(c) for c in _chon(dem, nen, ten)] == [4]
