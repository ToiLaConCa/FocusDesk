"""Luật: câu gốc chỉ có mệnh đề phụ, hoặc dừng giữa chừng, thì không hỏi theo chiều nào."""
import pytest

from mau_bai import EN, VI, cau_tu


@pytest.mark.parametrize("dem,dong", [
    (EN, "Which is the reason that Gutenberg printed the Latin Bible with movable metal type in 1455."),
    (EN, "Because the parchment of the Domesday Book was expensive to prepare in the winter of 1086."),
    (EN, "Vellum is a writing surface that needs a dry storage room, clean hands, careful scribes, patience"),
    (EN, "Although the Rosetta Stone carries the same decree in Greek, Demotic and hieroglyphic script."),
    (VI, "Mà nhờ đó Mộc bản triều Nguyễn được công nhận là di sản tư liệu thế giới năm 2009."),
    (VI, "Vì Châu bản triều Nguyễn ghi lại lời phê của nhà vua trên từng văn bản hành chính năm 1802."),
    (VI, "Mộc bản là tấm gỗ khắc chữ ngược cần được giữ ở nơi khô ráo, sạch sẽ, thoáng, tối"),
    (VI, "Mặc dù Bia tiến sĩ Văn Miếu ghi tên những người đỗ trong các khoa thi từ năm 1442."),
])
def test_half_a_sentence_gives_no_question(dem, dong):
    assert cau_tu(dem, dong) == []


@pytest.mark.parametrize("dem,dong", [
    (EN, "Because parchment was expensive, Gutenberg printed most copies of the Latin Bible on paper in 1455."),
    (EN, "Vellum is a fine writing surface that is prepared from the skin of a young calf."),
    (EN, "Although it is broken, the Rosetta Stone was found by French soldiers in 1799 near the town of Rashid."),
    (VI, "Vì giấy da rất đắt nên Johannes Gutenberg in phần lớn sách của mình trên giấy vào năm 1455."),
    (VI, "Mộc bản là tấm gỗ khắc chữ ngược dùng để in sách trong các ngôi chùa cổ"),
    (VI, "Mặc dù đã vỡ, phiến đá Rosetta được Pierre Bouchard tìm thấy năm 1799 gần thị trấn Rashid của Ai Cập."),
])
def test_a_whole_sentence_is_still_asked(dem, dong):
    assert cau_tu(dem, dong)


def test_a_list_without_end_marks_is_no_broken_line():
    vb = ("# Vật mang chữ\n\n- Mộc bản là tấm gỗ khắc chữ ngược dùng để in sách, tranh, bùa\n"
          "- Giấy dó là loại giấy làm từ vỏ cây dó có độ bền rất cao\n- Bia đá là tấm đá khắc chữ dựng ở đình chùa để ghi công đức")
    assert cau_tu("", vb)
