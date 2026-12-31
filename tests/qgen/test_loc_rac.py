"""Câu hỏng gặp trên slide thật (kiểm đêm 26/12): bộ lọc bỏ chúng, và không bỏ câu tốt trông giống."""
import docx
import pytest
from docx.oxml import parse_xml
from lxml import etree
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.util import Inches

from backend.app import parser
from backend.qgen import doc_file, sinh_tai_lieu
from backend.qgen.loc_rac import cau_rac

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
Y = "Quang hợp là quá trình thực vật dùng ánh sáng để tạo ra chất hữu cơ."


def dn(x, y, noi=" is "): return ("định nghĩa", f"Which term matches this description: “{y}”?", x, y, f"{x}{noi}{y}", f"{x}{noi}{y}")


@pytest.mark.parametrize("cau", [
    dn("asymptotic analysis", "an analysis of algorithms that focuses on"),
    dn("pseudocode", "an artificial and informal language that is very similar to everyday"),
    dn("C code", "BST Traversal void postorder(node *root)", ": "),
    dn("void nhapMang", "Nhập giá trị cho mảng ban đầu", ": "),
    dn("PS F", r"\ANTLR\project\Token> grun Tokens tokens -tokens", ":"),
    dn("Regex Pattern", r'\s+ (replaced with " ")', ": "),
    dn("student class", "pay attention to constructor and show method", ": "),
    dn("List ADT", "Using Linked ListList of four items < a1, a2, a3, a4>a1a2a3", ": "),
    ("điền khuyết", "_____ 1: Chuyển số - 5.75 sang dạng nhị phân", "problem", "", *["Problem 1: Chuyển số - 5.75 sang dạng nhị phân"] * 2),
    ("điền khuyết", "In _____, objects are allocated physical memory on the heap", "java", "", *["In Java, objects are allocated physical memory on the heap"] * 2),
    ("điền khuyết", "Mỗi _____ đều có một cách dùng riêng trong bài", "cơ chế", "", *["Mỗi cơ chế đều có một cách dùng riêng trong bài"] * 2),
    ("liệt kê", "1. Tạo lớp Vehicle với các thuộc tính", ["brand", "speed", "price"], "", *["1. Tạo lớp Vehicle với các thuộc tính brand; speed; price"] * 2),
    ("liệt kê", "In the real world, several objects", ["have common state", "can be grouped under a class", "example"], "", *["In the real world, several objects: ..."] * 2),
])
def test_a_broken_question_is_dropped(cau):
    assert cau_rac(*cau)


@pytest.mark.parametrize("cau", [
    dn("tổ hợp chập k", "một bộ không kể thứ tự gồm k thành phần lấy từ n phần tử đã cho", " là "),
    ("định nghĩa", "Which term matches this description: “a mental set where an object is only used for what it was designed for”?", "functional fixedness", *["a mental set where an object is only used for what it was designed for"] * 2, "Functional fixedness is a mental set where an object is only used for what it was designed for."),
    dn("TransactionLog", "ghi lại các giao dịch (private vector lưu log), cung cấp hàm public addEntry() và printLog()", ": "),
    dn("double fertilization", "an event unique to angiosperms"),
    dn("double helix", "the shape of a DNA molecule, two strands wound around each other"),
    ("tên gọi", "Magic methods are also called _____, since they start and end with double underscores (__)", "dunder method", "", *["Magic methods are also called dunder methods, since they start and end with double underscores (__)"] * 2),
    ("điền khuyết", "_____ was first released by Sun Microsystems in 1995", "java", "", *["Java was first released by Sun Microsystems in 1995"] * 2),
    ("điền khuyết", "In _____, water and nutrients circulate inside conducting cells", "bryophyte", "", *["In bryophytes, water and nutrients circulate inside conducting cells"] * 2),
])
def test_a_good_question_that_looks_alike_stays(cau):
    assert not cau_rac(*cau)


def test_a_document_of_code_says_so():
    ma = "\n".join(f"int[] mang{n} = new int[10]; for (int i = 0; i < 10; i++) mang{n}[i] = i;" for n in range(12))
    cau, loi = sinh_tai_lieu(ma)
    assert cau == [] and "chủ yếu là code" in loi and "Thêm câu" in loi
    assert "OCR" in sinh_tai_lieu("Trang 1\nTrang 2")[1]


def _hai_bo_doc(tep):
    return doc_file(tep), parser.parse_document(tep.read_bytes(), tep.suffix)[0]


def test_word_text_in_controls_and_boxes_is_read_once(tmp_path):
    d = docx.Document(); d.add_paragraph("Đoạn thường."); b = d.element.body
    p = lambda chu: f"<w:p><w:r><w:t>{chu}</w:t></w:r></w:p>"
    hop = lambda chu: f"<w:txbxContent>{p(chu)}</w:txbxContent>"
    for i, x in enumerate([
        f"<w:sdt {W}><w:sdtContent>{p('Trong khung nội dung.')}</w:sdtContent></w:sdt>",
        f"<w:p {W}><w:r><w:t>Họ tên: </w:t></w:r><w:sdt><w:sdtContent><w:r><w:t>Nguyễn An</w:t></w:r></w:sdtContent></w:sdt></w:p>",
        f"<w:sdt {W}><w:sdtPr><w:showingPlcHdr/></w:sdtPr><w:sdtContent>{p('Bấm để nhập')}</w:sdtContent></w:sdt>",
        f'<w:sdt {W}><w:sdtPr><w:docPartObj><w:docPartGallery w:val="Table of Contents"/></w:docPartObj></w:sdtPr><w:sdtContent>{p("Chương 1 ..... 3")}</w:sdtContent></w:sdt>',
        f'<w:p {W} xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"><w:r><w:t>Cạnh hình.</w:t></w:r><w:r><mc:AlternateContent><mc:Choice Requires="wps">{hop("Trong khung chữ.")}</mc:Choice><mc:Fallback>{hop("Trong khung chữ.")}</mc:Fallback></mc:AlternateContent></w:r></w:p>',
    ]): b.insert(i, parse_xml(x))
    tep = tmp_path / "khung.docx"; d.save(tep)
    for chu in _hai_bo_doc(tep):
        for x in ("Đoạn thường.", "Trong khung nội dung.", "Họ tên: Nguyễn An", "Cạnh hình.", "Trong khung chữ."): assert chu.count(x) == 1, (x, chu)
        assert "Bấm để nhập" not in chu and "Chương 1" not in chu


def _so_do(phan, chu):
    d, a = ("http://schemas.openxmlformats.org/drawingml/2006/" + x for x in ("diagram", "main"))
    o = "".join(f'<d:pt modelId="{i}"><d:t><a:p><a:r><a:t>{c}</a:t></a:r></a:p></d:t></d:pt>' for i, c in enumerate(chu))
    blob = f'<d:dataModel xmlns:d="{d}" xmlns:a="{a}"><d:ptLst><d:pt modelId="9" type="pres"/>{o}</d:ptLst></d:dataModel>'.encode()
    r = phan.relate_to(Part(PackURI("/ppt/diagrams/data1.xml"), "application/vnd.openxmlformats-officedocument.drawingml.diagramData+xml", phan.package, blob), RT.DIAGRAM_DATA)
    return f'<d:relIds xmlns:d="{d}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" r:dm="{r}"/>'


def test_slide_text_in_groups_and_diagrams_is_read(tmp_path):
    p = Presentation(); s = p.slides.add_slide(p.slide_layouts[6])
    g = s.shapes.add_group_shape(); o = Inches(1)
    g.shapes.add_textbox(o, o, o, o).text_frame.text = Y
    g.shapes.add_group_shape().shapes.add_textbox(o, o, o, o).text_frame.text = "Nhóm trong nhóm."
    s2 = p.slides.add_slide(p.slide_layouts[6])
    khung = s2.shapes.add_table(1, 1, o, o, o, o)._element
    du_lieu = khung.find(".//{http://schemas.openxmlformats.org/drawingml/2006/main}graphicData")
    du_lieu.set("uri", "http://schemas.openxmlformats.org/drawingml/2006/diagram")
    for x in list(du_lieu): du_lieu.remove(x)
    du_lieu.append(etree.fromstring(_so_do(s2.part, ["Phân tích yêu cầu", "Thiết kế"])))
    tep = tmp_path / "nhom.pptx"; p.save(tep)
    for chu in _hai_bo_doc(tep):
        for x in (Y, "Nhóm trong nhóm.", "Phân tích yêu cầu", "Thiết kế"): assert chu.count(x) == 1, (x, chu)


def test_a_diagram_in_word_is_read(tmp_path):
    d = docx.Document(); d.add_paragraph("Trước sơ đồ.")
    from docx.opc.packuri import PackURI as U
    from docx.opc.part import Part as P
    ten = "http://schemas.openxmlformats.org/drawingml/2006/"
    blob = f'<d:dataModel xmlns:d="{ten}diagram" xmlns:a="{ten}main"><d:ptLst><d:pt modelId="1"><d:t><a:p><a:r><a:t>Phân tích</a:t></a:r></a:p></d:t></d:pt></d:ptLst></d:dataModel>'.encode()
    r = d.part.relate_to(P(U("/word/diagrams/data1.xml"), "application/xml", blob, d.part.package), RT.DIAGRAM_DATA)
    d.element.body.insert(1, parse_xml(f'<w:p {W}><w:r><w:drawing><d:relIds xmlns:d="{ten}diagram" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" r:dm="{r}"/></w:drawing></w:r></w:p>'))
    tep = tmp_path / "so_do.docx"; d.save(tep)
    for chu in _hai_bo_doc(tep): assert "Trước sơ đồ." in chu and chu.count("Phân tích") == 1


def test_a_table_that_compares_two_things_is_read_cell_by_cell(tmp_path):
    def bang(*dong):
        d = docx.Document(); t = d.add_table(len(dong), 2)
        for r, hang in zip(t.rows, dong):
            for c, chu in zip(r.cells, hang): c.text = chu
        tep = tmp_path / "bang.docx"; d.save(tep); return doc_file(tep)
    chu = bang(("Class", "Object"), ("Class is a conceptual model", "Object is a real thing"), ("Class describes an entity", "Object is the actual entity"))
    assert "Class is a conceptual model\nObject is a real thing" in chu
    assert "Stack: a list served last in, first out" in bang(("Name", "Meaning"), ("Stack", "a list served last in, first out"), ("Queue", "a list served first in, first out"))
