"""Luật: câu hỏi phải đứng một mình được. Sự kiện chỉ gọi bằng số thứ tự hay danh từ chung thì không hỏi."""
import pytest

from mau_bai import EN, VI, cau_tu, loai


@pytest.mark.parametrize("dem,dong", [
    (VI, "Hội thảo lần thứ năm thông qua bản quy ước Lisbon về lưu trữ tư liệu số vào năm 1987."),
    (VI, "Vào năm 1994, cuộc họp lần thứ chín đã công nhận phép chiếu Mercator là chuẩn chung của các nước."),
    (VI, "Giai đoạn thứ ba kéo dài tới năm 1931 và đưa Bản đồ học vào trường đại học Leiden."),
    (EN, "The fourth conference adopted the Lisbon Charter on digital preservation in 1987 after a long debate."),
    (EN, "In 1994, the ninth meeting accepted the Mercator projection as the common standard of all member states."),
    (EN, "The third phase lasted until 1931 and brought Cartography into Leiden University as a subject."),
])
def test_an_event_known_only_by_its_number_is_not_asked(dem, dong):
    assert cau_tu(dem, dong) == []


@pytest.mark.parametrize("dem,dong,nam", [
    (VI, "Hội thảo Marie Tharp lần thứ năm thông qua bản quy ước Lisbon về tư liệu số vào năm 1987.", "1987"),
    (VI, "Chiến tranh thế giới lần thứ hai kết thúc năm 1945 sau khi Nhật Bản tuyên bố đầu hàng đồng minh.", "1945"),
    (VI, "Đại hội lần thứ bảy của Hội Địa lý Hoàng gia công nhận phép chiếu Mercator vào năm 1921.", "1921"),
    (EN, "The Fourth Lisbon Conference adopted a charter on digital preservation in 1987 after a long debate.", "1987"),
    (EN, "In 1921, the seventh congress of the Royal Geographical Society accepted the Mercator projection as a standard.", "1921"),
    (EN, "The Second World War ended in 1945 after Imperial Japan announced its surrender to the Allied Powers.", "1945"),
])
def test_an_event_with_its_name_is_still_asked(dem, dong, nam):
    assert [q["dap_an"] for q in loai(cau_tu(dem, dong), "mốc năm")] == [nam]


@pytest.mark.parametrize("dem,dong", [
    (VI, "Năm 1911, ông tìm thấy thành phố Machu Picchu trên dãy núi Andes của Peru."),
    (VI, "Năm 1932, được trao huy chương Vàng của Hội Địa lý Hoàng gia vì tấm bản đồ sông Mekong."),
    (VI, "Năm 1911, thành phố bị bỏ hoang trên dãy núi Andes sau một trận động đất ở Peru."),
    (VI, "Kể từ đó, số bản đồ in của Hội Địa lý Hoàng gia giảm còn một nửa vào năm 1911."),
    (VI, "Sau nhiều tháng leo núi, ông tìm thấy thành phố Machu Picchu trên dãy núi Andes vào năm 1911."),
    (EN, "After many months of climbing, he found the city of Machu Picchu in the Andes Mountains in 1911."),
    (EN, "In 1911, he found the ruined city of Machu Picchu high in the Andes Mountains of Peru."),
    (EN, "In 1932, the company moved its printing presses from Leiden to New York and sold every old atlas."),
    (EN, "Since then, the number of printed maps sold by the Royal Geographical Society fell by half in 1911."),
    (EN, "They were shown for the first time at the Royal Geographical Society in 1911 by Hiram Bingham."),
])
def test_a_year_question_needs_a_named_subject(dem, dong):
    assert loai(cau_tu(dem, dong), "mốc năm") == []


@pytest.mark.parametrize("dem,dong,nam", [
    (VI, "Năm 1911, Hiram Bingham tìm thấy thành phố Machu Picchu trên dãy núi Andes của Peru.", "1911"),
    (VI, "Năm 1932, bà Marie Tharp nhận huy chương Vàng của Hội Địa lý Hoàng gia tại Luân Đôn.", "1932"),
    (VI, "Phép chiếu Mercator được Gerardus Mercator công bố năm 1569 để giúp các đoàn tàu giữ đúng hướng.", "1569"),
    (EN, "In 1911, Hiram Bingham found the ruined city of Machu Picchu high in the Andes Mountains of Peru.", "1911"),
    (EN, "The Mercator projection was published in 1569 by Gerardus Mercator to help sailors keep a constant course.", "1569"),
    (EN, "In 1932, the Royal Geographical Society moved its printing presses from Leiden to New York.", "1932"),
])
def test_a_year_question_with_a_named_subject_stays(dem, dong, nam):
    assert [q["dap_an"] for q in loai(cau_tu(dem, dong), "mốc năm")] == [nam]
