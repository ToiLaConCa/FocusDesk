"""Luật 5: câu hỏi không được chứa gần nguyên đáp án (sai một chữ, thiếu dấu) hay một từ cùng gốc."""
import pytest

from backend.qgen import en, vi
from backend.qgen import sinh_cau_hoi as g
from mau_bai import EN, VI, cau_tu


@pytest.mark.parametrize("goi,dap_an,hoi", [
    (en, "execution", "the phase in which the processor executes each decoded instruction"),
    (en, "photosynthesis", "the way in which photosynthetic cells turn light into sugar"),
    (en, "parliament", "an elected body, the parlament of a country, that votes on its laws"),
    (en, "inflation", "a period in which money inflates and buys less every month"),
    (en, "colonization", "the settling of a land by colonists from another country"),
    (vi, "thạch nhũ", "khối đá vôi hình măng, còn viết là thạch nhủ, treo trên trần hang"),
    (vi, "quang hợp", "quá trình quang hơp của lá cây biến ánh sáng thành đường"),
    (vi, "phù sa", "lớp đất mịn mà dòng phu sa bồi đắp ven sông"),
])
def test_nearly_the_answer_or_the_same_root_leaks(goi, dap_an, hoi, monkeypatch):
    monkeypatch.setattr(g, "L", goi)
    assert g.lo(dap_an, hoi)


@pytest.mark.parametrize("goi,dap_an,hoi", [
    (en, "execution", "the phase in which the processor carries out each decoded instruction"),
    (en, "parchment", "a writing surface made from the skin of a calf in a part of the winter"),
    (en, "sulfate", "a salt with one more oxygen atom than the matching sulphite of the same metal"),
    (en, "stack", "a structure whose last element in is the first one out, unlike a queue"),
    (en, "cell", "the smallest unit of life that a cellar can never hold"),
    (vi, "thạch nhũ", "khối đá vôi hình măng treo trên trần hang, cứng như thạch cao"),
    (vi, "quang hợp", "quá trình lá cây dùng ánh sáng để kết hợp nước và khí cacbonic"),
    (vi, "phù sa", "lớp đất mịn do nước sông mang theo và bồi đắp ven bờ"),
    (vi, "quang phổ", "dải màu thu được khi tách một chùm sáng, thiết bị tách khá phổ biến trong trường học"),
])
def test_a_shared_syllable_or_a_shared_start_is_no_leak(goi, dap_an, hoi, monkeypatch):
    monkeypatch.setattr(g, "L", goi)
    assert not g.lo(dap_an, hoi)


@pytest.mark.parametrize("dem,dong", [
    (EN, "Illumination is the work in which a trained artist illuminates the first letter of a page with gold leaf."),
    (VI, "Thạch nhũ là khối đá vôi hình măng mà nhiều cuốn sách cũ ghi nhầm thành thạch nhủ."),
])
def test_a_leaking_definition_is_not_asked_backwards(dem, dong):
    assert [q for q in cau_tu(dem, dong) if q["dang"].startswith("định nghĩa")] == []
