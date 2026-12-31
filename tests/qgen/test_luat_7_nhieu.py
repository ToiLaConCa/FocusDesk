"""Luật: chỗ trống phải trả lời được từ chính câu hỏi: không dựa vào câu trước, không nằm trong danh sách mở, không là nửa một tên ghép."""
import pytest

from mau_bai import EN, VI, cau_tu, loai


_HAI_THUAT_NGU = (                                                  # hai thuật ngữ nhắc đều nhau, để không cái nào là chủ đề của bài
    "A palimpsest is a page of parchment whose first text was scraped away. Every palimpsest is fragile. Scholars photograph a palimpsest slowly. "
    "A codex is a book made of folded leaves that are sewn along one side. Every codex is heavy. Scribes fill a codex slowly. One codex may weigh ten kilograms.\n\n",
    "Mộc bản là tấm gỗ khắc chữ ngược dùng để in sách. Mỗi mộc bản rất nặng. Thợ khắc mộc bản rất chậm. "
    "Văn bia là bài văn khắc trên đá để ghi lại công đức. Mỗi văn bia rất dài. Thợ đá khắc văn bia rất chậm. Có văn bia dài cả nghìn chữ.\n\n",
)


def _trong(dem, dong):
    return {q["dap_an"].lower() for q in loai(cau_tu(dem, dong), "điền khuyết")}


@pytest.mark.parametrize("dem,dong", [
    (EN, "Medieval scribes copied psalters, bestiaries, herbals, etc. in the scriptorium of the abbey of Lindisfarne."),
    (EN, "Bestiaries describe animals such as griffins, basilisks and unicorns beside lions in Latin verses, etc."),
    (EN, "Illuminators ground lapis lazuli, malachite, cinnabar and so on into pigments for the psalter."),
    (VI, "Thợ khắc mộc bản dùng dao trổ, đục bạt, dùi, v.v. để tạo hình nét chữ Hán trên gỗ thị."),
    (VI, "Thư khố hoàng cung cất giữ châu bản, địa bạ, mộc bản, sắc phong... trong các hòm gỗ sơn son."),
    (VI, "Văn khắc cổ nằm trên nhiều vật liệu như bia đá, chuông đồng, khánh ngọc ở các ngôi chùa làng."),
])
def test_no_gap_inside_an_open_list(dem, dong):
    doan = (dong + "\n\n" + ("Psalters and bestiaries were bound in leather. Griffins and basilisks appear in bestiaries. Lapis lazuli and malachite are pigments. "
                             "Psalters were costly. Bestiaries were popular. Griffins were feared. Malachite is green." if dem is EN else
                             "Châu bản và địa bạ được chép tay. Dao trổ và đục bạt được rèn từ thép. Bia đá và chuông đồng rất nặng. "
                             "Châu bản rất quý. Địa bạ rất dày. Dao trổ rất sắc. Bia đá rất bền. Chuông đồng rất kêu."))
    ngoai = {"bestiary"}                                            # đứng ngoài danh sách thì vẫn hỏi được
    assert not {q["dap_an"].lower() for q in loai(cau_tu(dem, doan), "điền khuyết") if dong[:40] in q["nguon"]} - ngoai


@pytest.mark.parametrize("dem,dong,nua", [
    (EN, "Iron gall ink bites into parchment, and iron gall ink slowly eats the page away when the storage room is humid. "
         "Iron gall slowly turns black on the page of an old charter from Canterbury because oxygen reaches the ink.", "iron"),
    (VI, "Giấy dó Yên Thái bền hơn giấy tre. Nghề giấy dó cần nước vôi trong và vỏ cây dó ngâm nhiều ngày ở làng Yên Thái.", "giấy"),
])
def test_no_gap_for_the_first_part_of_a_longer_term(dem, dong, nua):
    assert nua not in _trong(dem, dong)


@pytest.mark.parametrize("dem,cau", [
    (EN, "Palimpsests also survive in the monastery of Saint Catherine below Mount Sinai in Egypt."),
    (EN, "Palimpsests are also studied with multispectral cameras at the library of Baltimore in Maryland."),
    (EN, "Rather, the palimpsest keeps traces of iron gall ink below the prayers of the Greek monks."),
    (EN, "At the same time, humidity bends each palimpsest from Constantinople inside the wooden cabinet."),
    (EN, "Two other palimpsests are the Codex Nitriensis and the Codex Ephraemi, which both hold Greek gospels."),
    (VI, "Mộc bản cũng được cất giữ ở chùa Vĩnh Nghiêm và chùa Bổ Đà tại tỉnh Bắc Giang."),
    (VI, "Thay vào đó, mộc bản được phết nhựa cây để chống mối mọt trong kho của chùa Vĩnh Nghiêm."),
    (VI, "Hai mộc bản khác khắc kinh Hoa Nghiêm và kinh Địa Tạng bằng chữ Nôm ở chùa Bổ Đà."),
])
def test_no_gap_in_a_sentence_that_leans_on_the_one_before(dem, cau):
    assert [q for q in loai(cau_tu(dem, _HAI_THUAT_NGU[dem is VI] + cau), "điền khuyết", "tên gọi") if q["nguon"].endswith(cau)] == []


@pytest.mark.parametrize("dem,cau", [
    (EN, "Near Mount Sinai, the monastery of Saint Catherine keeps the palimpsest of the oldest Syriac gospels."),
    (EN, "Multispectral cameras reveal the treatise of Archimedes under the prayers of a palimpsest from Constantinople."),
    (EN, "The library of Baltimore photographed a palimpsest under ultraviolet light and also under infrared light."),
    (VI, "Chùa Vĩnh Nghiêm ở Bắc Giang lưu hơn ba nghìn trang kinh Phật khắc trên mộc bản từ thời Trần."),
    (VI, "Thợ làng Hồng Lục khắc kinh Hoa Nghiêm lên mộc bản bằng dao trổ và đục bạt."),
    (VI, "Trong kho chùa Vĩnh Nghiêm, nhà sư phết nhựa cây sơn lên mộc bản để chống mối mọt."),
])
def test_a_gap_that_stands_alone_stays(dem, cau):
    assert [q for q in loai(cau_tu(dem, _HAI_THUAT_NGU[dem is VI] + cau), "điền khuyết") if q["nguon"].endswith(cau)]
