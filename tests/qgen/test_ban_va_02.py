"""The ten changes of BoSinhCauHoi 0.2 (THAY_DOI.txt), on top of the rules of B2. Each test names the change it guards."""

import sys
import time
import unicodedata

import docx
import pptx
import pypdf
import pytest

from backend.qgen import KhongDocDuoc, doc_file, sinh_cau_hoi, sinh_tai_lieu
from backend.qgen.sinh_cau_hoi import (
    _la_bien,
    _tach_cau_dinh,
    bo_dau_trang,
    dat_tieu_de,
    lam_sach,
    noi_dong,
)

NEN = (
    "Hệ điều hành là phần mềm quản lý phần cứng và cung cấp dịch vụ cho chương trình ứng dụng. "
    "Trình biên dịch là chương trình chuyển mã nguồn thành mã máy trước khi chạy.\n"
)
DONG = [
    "Kính hiển vi là dụng cụ phóng to ảnh của những vật rất nhỏ",
    "Nhiệt kế là dụng cụ đo nhiệt độ của vật hoặc của môi trường",
    "Áp kế là dụng cụ đo áp suất của khí quyển tại một nơi",
    "Lực kế là dụng cụ đo độ lớn của lực tác dụng lên vật",
]


def cau(vb):
    return sinh_tai_lieu(vb)[0]


def dap_an(vb):
    return {x["dap_an"].lower() for x in cau(vb)}


# 1 and 2: bullets of every kind, hidden characters, blanks
@pytest.mark.parametrize("dau", ["▪ ", "▸ ", "➢ ", "§ ", "✓ ", "\uf0a7 ", "\uf0d8 ", "Ø ", "ü ", "o ", "  ► "])
def test_1_a_bullet_never_costs_a_question(dau):
    tieu_de = "# Dụng cụ đo\n\n"
    assert len(cau(tieu_de + "\n".join(dau + d for d in DONG))) >= len(cau(tieu_de + "\n".join(DONG))) > 0


def test_1_lettered_items():
    assert lam_sach("a) mục đầu\nii. mục hai\nIV. mục ba") == "- mục đầu\n- mục hai\n- mục ba"


def test_1_one_line_that_begins_with_a_letter_is_no_bullet():
    assert lam_sach("o Romeo, wherefore art thou") == "o Romeo, wherefore art thou"
    assert lam_sach("Ô tô chạy.\nà Lan đến rồi") == "Ô tô chạy.\nà Lan đến rồi"


def test_2_hidden_characters_and_blanks_are_gone():
    assert lam_sach("Nhiệt\u200b kế\u00a0\u00a0 đo\u00ad\u2003nhiệt\ufeff độ\r\nxong") == "Nhiệt kế đo nhiệt độ\nxong"
    assert lam_sach(unicodedata.normalize("NFD", "Nhiệt kế")) == "Nhiệt kế"


@pytest.mark.parametrize("khoang", ["\u00a0", "\u2003", "\u3000", "\u00a0 "])
def test_2_a_long_run_of_any_blank_does_not_hang(khoang):
    assert dap_an(NEN * 2 + "Nhiệt kế" + khoang * 20000 + "là dụng cụ đo nhiệt độ của vật hoặc của môi trường.")


# 3: soft line breaks
def test_3_soft_break_in_word_and_powerpoint(tmp_path):
    w = docx.Document()
    w.add_paragraph("Nhiệt kế là dụng cụ đo nhiệt độ\ncủa vật hoặc của môi trường.")
    w.save(tmp_path / "a.docx")
    p = pptx.Presentation()
    s = p.slides.add_slide(p.slide_layouts[1])
    s.shapes.title.text = "Đo đạc"
    s.placeholders[1].text = "Nhiệt kế là dụng cụ đo nhiệt độ\vcủa vật hoặc của môi trường."
    p.save(tmp_path / "a.pptx")
    for f in ("a.docx", "a.pptx"):
        assert "nhiệt độ của vật" in doc_file(tmp_path / f)


# 4, 5, 6: PDF
def test_4_a_line_on_many_pages_is_dropped():
    trang = [f"Trường Mẫu\n{d}\nTrang {i}/4" for i, d in enumerate(DONG, 1)]
    assert bo_dau_trang(trang) == DONG
    assert bo_dau_trang(trang[:2]) == trang[:2]  # two pages say nothing about a repeated line


def test_4_a_title_on_a_few_slides_in_a_row_stays():
    trang = [f"Trường Mẫu\n{d}" for d in DONG] + [f"Trường Mẫu\nNhiệt kế\nÝ thứ {i} của bài" for i in "abc"]
    assert all("Trường Mẫu" not in t for t in bo_dau_trang(trang))
    slide = [f"{t}\n{t} có ý {i}" for i, t in enumerate(["Nhiệt kế"] * 3 + ["Áp kế"] * 3 + ["Lực kế"] * 3)]
    assert [t.splitlines()[0] for t in bo_dau_trang(slide)] == ["Nhiệt kế"] * 3 + ["Áp kế"] * 3 + ["Lực kế"] * 3


def test_4_blank_lines_between_paragraphs_stay():
    trang = [f"{d}\n\nĐoạn sau {d}" for d in "abcd"]
    assert all("\n\n" in t for t in bo_dau_trang(trang))


def test_5_the_first_line_of_a_slide_page_is_its_title():
    trang = ["Nhiệt kế\nThermometer\nLà dụng cụ đo nhiệt độ của vật", "Áp kế\nLà dụng cụ đo áp suất", "Lực kế\nLà dụng cụ đo lực", "Cân\nLà dụng cụ đo khối lượng"]
    assert "# Nhiệt kế (Thermometer)" in dat_tieu_de(trang)[0]
    dai = [t + "\n" + "chữ " * 200 for t in trang]
    assert dat_tieu_de(dai) == dai  # pages of a book keep their lines


def test_6_a_word_cut_by_a_hyphen_is_whole_again():
    assert noi_dong("a device that filters net-\nwork traffic") == "a device that filters network traffic"


class _Trang:
    def __init__(self, chu):
        self.chu = chu

    def extract_text(self):
        if self.chu is None:
            raise ValueError("broken page")
        return self.chu


def test_6_one_broken_page_does_not_cost_the_file(tmp_path, monkeypatch):
    (tmp_path / "a.pdf").write_bytes(b"%PDF-1.4\n%%EOF")
    doc = type("R", (), {"pages": [_Trang(DONG[0] + "."), _Trang(None), _Trang(DONG[1] + ".")]})
    monkeypatch.setattr(pypdf, "PdfReader", lambda *a, **k: doc())
    chu = doc_file(tmp_path / "a.pdf")
    assert DONG[0] in chu and DONG[1] in chu
    doc.pages = [_Trang(None)]
    with pytest.raises(KhongDocDuoc, match="hỏng"):
        doc_file(tmp_path / "a.pdf")


def test_6_a_pdf_with_something_after_its_end_is_read(tmp_path):
    w = pypdf.PdfWriter()
    w.add_blank_page(300, 300)
    w.write(tmp_path / "a.pdf")
    (tmp_path / "b.pdf").write_bytes((tmp_path / "a.pdf").read_bytes() + b"\n-----BEGIN PGP SIGNATURE-----\r\n" + b"iQIzBAABCAAd" * 90)
    assert doc_file(tmp_path / "b.pdf") == doc_file(tmp_path / "a.pdf")


# 7: the message names the real reason (the 0.2 patch itself missed Word and PowerPoint files)
@pytest.mark.parametrize("duoi", ["docx", "pptx", "pdf", "txt"])
def test_7_missing_and_locked_files(tmp_path, monkeypatch, duoi):
    f = tmp_path / f"a.{duoi}"
    with pytest.raises(KhongDocDuoc, match="Không tìm thấy file"):
        doc_file(f)
    f.write_bytes(b"x")

    def khoa(*a, **k):  # chmod 0 would not stop root, and the test network runs as root
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(sinh_cau_hoi, "open", khoa, raising=False)
    with pytest.raises(KhongDocDuoc, match="Hãy đóng Word"):
        doc_file(f)


def test_7_a_missing_library_is_named(tmp_path, monkeypatch):
    pptx.Presentation().save(tmp_path / "a.pptx")
    monkeypatch.setitem(sys.modules, "pptx", None)
    with pytest.raises(KhongDocDuoc, match="python-pptx"):
        doc_file(tmp_path / "a.pptx")


# 8: the term stands in the heading, its definition below
@pytest.mark.parametrize(
    ("dau_de", "duoi", "ten"),
    [
        ("# Nhiệt kế (Thermometer)", "Là dụng cụ đo nhiệt độ của vật hoặc của môi trường", "nhiệt kế"),
        ("# 2.1 Khái niệm lực kế", "Định nghĩa: là dụng cụ đo độ lớn của lực tác dụng lên vật", "lực kế"),
        ("# Kính hiển vi", "Thiết bị phóng to ảnh của những vật nhỏ nhờ một hệ thấu kính", "kính hiển vi"),
    ],
)
def test_8_vietnamese_heading_and_definition(dau_de, duoi, ten):
    assert ten in dap_an(f"{NEN * 2}\n{dau_de}\n\n{duoi}\n")


def test_8_english_heading_and_definition():
    en = "An operating system is software that manages the hardware of a computer. A compiler is a program that turns source code into machine code.\n"
    assert "barometer" in dap_an(f"{en * 2}\n# What is a barometer?\n\nAn instrument that measures the pressure of the air at one place\n")


@pytest.mark.parametrize("dau_de", ["# Ví dụ", "# Bài tập 2", "# Ứng dụng", "# Mục lục"])
def test_8_a_heading_that_names_no_term_gives_none(dau_de):
    duoi = "Là dụng cụ đo nhiệt độ của vật hoặc của môi trường"
    assert not any(duoi[3:20] in x["hoi"] + x["dap_an"] for x in cau(f"{NEN * 2}\n{dau_de}\n\n{duoi}\n"))


# 9, 10
def test_9_a_year_at_the_start_of_a_sentence():
    kq = cau(NEN * 3 + "Năm 1714, Daniel Fahrenheit làm ra chiếc nhiệt kế thuỷ ngân đầu tiên tại thành phố Amsterdam.")
    assert [x["dap_an"] for x in kq if x["dang"].startswith("mốc năm")] == ["1714"]


def test_10_a_letter_used_as_a_variable_is_no_term():
    vb = "# Tập hợp\n\nU = {1, 2, 3} là tập vũ trụ của bài. Tập U là tập chứa mọi phần tử đang xét. Tập U là tập hợp lớn nhất. Tập U gồm ba phần tử.\n"
    assert not dap_an(vb + NEN) & {"u", "tập u"}


def test_10_input_and_output_lines_are_not_asked():
    vb = "# Sắp xếp\n\nInput: là dãy số nguyên có n phần tử cần sắp xếp theo thứ tự tăng.\nOutput: là dãy số đã được sắp xếp theo thứ tự tăng dần từ trái sang phải.\n"
    kq = cau(vb + NEN * 2)
    assert kq and not any(x["dap_an"].lower() in ("input", "output") or ": input" in x["hoi"].lower() or ": output" in x["hoi"].lower() for x in kq)


def test_10_a_longer_term_that_begins_with_such_a_label_stays():
    en = "An input device is a piece of hardware that sends data to a computer. A solution set is the set of all values that satisfy an equation. An input device is often a keyboard. The solution set can be empty.\n"
    assert {"input device", "solution set"} <= dap_an(en + "A keyboard is an input device that people use to type text into a computer.\n")


def test_a_long_line_of_names_is_split_in_time():
    dong = "được gọi là X, " * 15000
    bat_dau = time.perf_counter()
    assert _tach_cau_dinh(dong) == [dong]
    assert time.perf_counter() - bat_dau < 3  # 0.1 s; 15 s and more when every blank splits the whole line


def test_two_sentences_run_together_are_still_split():
    assert _tach_cau_dinh("Nhiệt kế là dụng cụ đo nhiệt độ Áp kế là dụng cụ đo áp suất") == ["Nhiệt kế là dụng cụ đo nhiệt độ", "Áp kế là dụng cụ đo áp suất"]


# From the review of 26/12: what 0.2 broke and neither gate saw
@pytest.mark.parametrize("dong", ["E. coli là vi khuẩn sống trong ruột người", "C. elegans is a small worm", "J. Smith wrote it", "A. Einstein sinh ở Đức\nN. Bohr sinh ở Đan Mạch"])
def test_1_an_initial_is_no_bullet(dong):
    assert lam_sach(dong) == dong


@pytest.mark.parametrize(
    ("vao", "ra"),
    [
        ("A. Mục đầu\nB. Mục hai\nC. Mục ba", "- Mục đầu\n- Mục hai\n- Mục ba"),
        ("a. mục đầu\nb. mục hai", "- mục đầu\n- mục hai"),
        ("i. mục đầu\nii. mục hai", "- mục đầu\n- mục hai"),
        ("A. thaliana is a plant\nB. subtilis is a microbe", "A. thaliana is a plant\nB. subtilis is a microbe"),
        ("c) mục ba", "- mục ba"),
    ],
)
def test_1_a_run_of_letters_is_a_list(vao, ra):
    assert lam_sach(vao) == ra


def test_10_a_defined_term_that_holds_the_letter_of_a_variable_stays():
    vi = "Ngôn ngữ C là ngôn ngữ lập trình cấp trung dùng để viết hệ điều hành và phần mềm nhúng. Cho C = 5 và x = 3 trong ví dụ sau đây của bài. Ngôn ngữ C ra đời tại Bell Labs.\n"
    assert any("gôn ngữ C" in x["hoi"] + x["dap_an"] for x in cau(vi + NEN))
    en = "Vitamin C is a nutrient that helps the body repair its tissue. Let C = 5 in the next exercise of this chapter. Vitamin C is found in oranges and lemons.\n"
    assert any("itamin c" in (x["hoi"] + x["dap_an"]).lower() for x in cau(en + "A mineral is a solid that forms in nature without the help of living things.\n"))


@pytest.mark.parametrize(
    ("vao", "ra"),
    [
        ("a peer-\nto-peer network", "a peer-to-peer network"),
        ("mô hình khách-\nchủ", "mô hình khách-chủ"),
        ("a well-known law. It is well-\nknown", "a well-known law. It is well-known"),
        ("a func-\ntion of x", "a function of x"),
    ],
)
def test_6_the_hyphen_of_a_compound_stays(vao, ra):
    assert noi_dong(vao) == ra


# From agy's review of 26/12
def _slide(*trang):
    return "\n\n".join(dat_tieu_de(bo_dau_trang(list(trang))))


def test_5_a_sentence_broken_over_two_lines_is_no_title():
    trang = ["Nhiệt kế là dụng cụ đo\nnhiệt độ của vật hoặc của môi trường.", "Áp kế\nLà dụng cụ đo áp suất", "Lực kế\nlà dụng cụ đo độ lớn của lực", "Cân\nLà dụng cụ đo khối lượng"]
    ra = dat_tieu_de(trang)
    assert ra[0].strip() == trang[0]
    assert "# Áp kế" in ra[1] and "# Lực kế" in ra[2]


def test_5_the_first_item_of_a_list_is_no_translation_of_the_title():
    trang = ["Dụng cụ đo\nCALIPER\nLà các vật dùng để đo", "Dụng cụ đo điện\nVoltmeter\nAmmeter\nOhmmeter", "Áp kế\nBarometer\nLà dụng cụ đo áp suất", "Cân\nLà dụng cụ đo khối lượng"]
    ra = dat_tieu_de(trang)
    assert "(" not in ra[0] + ra[1]
    assert "# Áp kế (Barometer)" in ra[2]


def test_4_the_label_of_an_example_stays():
    trang = [f"Dụng cụ đo số {c}\nVí dụ {i}\nMột dòng {c}" for i, c in enumerate("abcde", 1)]
    assert all(f"Ví dụ {i}" in t for i, t in enumerate(bo_dau_trang(trang), 1))


def test_10_a_name_that_ends_in_a_letter_stays_without_a_definition():
    en = "Vitamin C protects the cells of the body from damage. Vitamin C is found in oranges and lemons. Vitamin C helps the body repair its tissue. Let C = 5 in the next exercise.\n"
    assert not _la_bien("vitamin c", {"c"})
    assert _la_bien("c", {"c"}) and _la_bien("tập c", {"c"})
    assert sinh_tai_lieu(en + "A mineral is a solid that forms in nature without the help of living things.\n")[0]


def test_3_soft_break_beside_bold_words(tmp_path):
    w = docx.Document()
    p = w.add_paragraph()
    p.add_run("Nhiệt kế").bold = True
    p.add_run(" là dụng cụ đo nhiệt độ\ncủa vật hoặc của môi trường.")
    w.save(tmp_path / "a.docx")
    assert "nhiệt độ của vật" in doc_file(tmp_path / "a.docx")


@pytest.mark.parametrize("muc", ["a) nhiệt kế", "▪ nhiệt kế", "o nhiệt kế"])
def test_6_an_item_is_not_joined_to_the_line_before(muc):
    assert noi_dong(f"Các dụng cụ đo hay dùng,\n{muc}") == f"Các dụng cụ đo hay dùng,\n{muc}"
