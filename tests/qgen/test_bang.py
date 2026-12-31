"""Tests for reading tables from .docx and .pptx files in document order."""
import docx
import pptx
from pptx.util import Inches
from backend.qgen import doc_file, sinh_tai_lieu


def _cau_dn(kq, tu_khoa):
    tu = tu_khoa.lower()
    return [
        q for q in kq
        if q["dang"].split(",")[0] in ("định nghĩa", "thẻ nhớ")
        and (tu in q["dap_an"].lower() or tu in q["hoi"].lower())
    ]


def _make_docx(path, blocks):
    doc = docx.Document()
    for kind, data in blocks:
        if kind == "h1":
            doc.add_heading(data, level=1)
        elif kind == "p":
            doc.add_paragraph(data)
        elif kind == "p_runs":
            p = doc.add_paragraph()
            for text, is_bold in data:
                r = p.add_run(text)
                r.bold = is_bold
        elif kind == "table":
            rows = data["rows"]
            ncols = max(len(r) for r in rows)
            tbl = doc.add_table(rows=len(rows), cols=ncols)
            for ri, row in enumerate(rows):
                for ci, val in enumerate(row):
                    tbl.cell(ri, ci).text = val
            for (r1, c1), (r2, c2) in data.get("merges", ()):
                tbl.cell(r1, c1).merge(tbl.cell(r2, c2))
    doc.save(path)


def _make_pptx(path, slides_spec):
    prs = pptx.Presentation()
    for spec in slides_spec:
        sl = prs.slides.add_slide(prs.slide_layouts[1])
        sl.shapes.title.text = spec["title"]
        if len(sl.placeholders) > 1:
            sp = sl.placeholders[1]._element
            sp.getparent().remove(sp)
        top = Inches(1.4)
        for kind, data in spec["items"]:
            if kind == "text":
                tb = sl.shapes.add_textbox(Inches(0.5), top, Inches(8.5), Inches(0.8))
                tb.text_frame.text = data
            elif kind == "text_runs":
                tb = sl.shapes.add_textbox(Inches(0.5), top, Inches(8.5), Inches(0.8))
                p = tb.text_frame.paragraphs[0]
                for text, is_bold in data:
                    r = p.add_run()
                    r.text = text
                    r.font.bold = is_bold
            elif kind == "table":
                rows = data["rows"]
                ncols = max(len(r) for r in rows)
                tbl = sl.shapes.add_table(len(rows), ncols, Inches(0.5), top, Inches(8.5), Inches(1.8)).table
                for ri, row in enumerate(rows):
                    for ci, val in enumerate(row):
                        tbl.cell(ri, ci).text = val
                for (r1, c1), (r2, c2) in data.get("merges", ()):
                    tbl.cell(r1, c1).merge(tbl.cell(r2, c2))
            top += Inches(1.9)
    prs.save(path)


# --- 1. Document order, two-column "left: right", header skip, other tables row-by-row ---
def test_docx_two_col_table_document_order_and_header_skip(tmp_path):
    p = tmp_path / "net.docx"
    _make_docx(p, [
        ("h1", "Network Protocols"),
        ("p", "Introductory paragraph before table."),
        ("table", {"rows": [
            ["Term", "Definition"],
            ["Firewall", "A security system that monitors and filters incoming network traffic."],
            ["Router", "A forwarding device that directs data packets between interconnected networks."],
        ]}),
        ("p", "Closing paragraph after table."),
    ])
    txt = doc_file(p)
    assert "Term: Definition" not in txt
    assert "Firewall: A security system that monitors and filters incoming network traffic." in txt
    assert "Router: A forwarding device that directs data packets between interconnected networks." in txt
    i_intro = txt.index("Introductory paragraph before table.")
    i_fw = txt.index("Firewall: A security system")
    i_rt = txt.index("Router: A forwarding device")
    i_close = txt.index("Closing paragraph after table.")
    assert i_intro < i_fw < i_rt < i_close


def test_docx_two_col_table_without_header_keeps_first_row(tmp_path):
    p = tmp_path / "no_header.docx"
    _make_docx(p, [
        ("table", {"rows": [
            ["Latency", "Time taken for a packet to travel from source to destination."],
            ["Bandwidth", "Maximum rate at which data can be transmitted across a link."],
        ]}),
    ])
    txt = doc_file(p)
    assert "Latency: Time taken for a packet to travel from source to destination." in txt
    assert "Bandwidth: Maximum rate at which data can be transmitted across a link." in txt


def test_pptx_two_col_and_three_col_tables_in_slide_order(tmp_path):
    p = tmp_path / "slides.pptx"
    _make_pptx(p, [{
        "title": "Operating Systems",
        "items": [
            ("text", "First box before table."),
            ("table", {"rows": [
                ["Concept", "Description"],
                ["Kernel", "Core software component managing hardware resources and system calls."],
                ["Scheduler", "Subsystem deciding which runnable thread executes next on the CPU."],
            ]}),
            ("text", "Second box between tables."),
            ("table", {"rows": [
                ["Layer", "Unit", "Device"],
                ["Network", "Packet", "Router"],
                ["Data Link", "Frame", "Switch"],
            ]}),
            ("text", "Final box after tables."),
        ],
    }])
    txt = doc_file(p)
    assert "Concept: Description" not in txt
    assert "Kernel: Core software component managing hardware resources and system calls." in txt
    assert "Scheduler: Subsystem deciding which runnable thread executes next on the CPU." in txt
    positions = [
        txt.index("First box before table."),
        txt.index("Kernel: Core software component"),
        txt.index("Second box between tables."),
        txt.index("Layer"),
        txt.index("Unit"),
        txt.index("Device"),
        txt.index("Network"),
        txt.index("Packet"),
        txt.index("Router"),
        txt.index("Data Link"),
        txt.index("Frame"),
        txt.index("Switch"),
        txt.index("Final box after tables."),
    ]
    assert positions == sorted(positions), f"Not in document/row order: {positions}\n{txt}"


# --- 2. Definition tables in .docx and .pptx (English & Vietnamese) give definition questions ---
def test_docx_definition_table_gives_questions_en_and_vi(tmp_path):
    p_en = tmp_path / "defs_en.docx"
    _make_docx(p_en, [
        ("h1", "Computer Security"),
        ("p", "Modern networks rely on layered defenses to protect confidential data from unauthorized access. "
              "Engineers deploy security appliances and cryptographic mechanisms across distributed systems."),
        ("table", {"rows": [
            ["Term", "Definition"],
            ["Firewall", "A security system that monitors and controls incoming and outgoing network traffic."],
            ["Encryption", "A cryptographic process that converts readable plaintext into unreadable ciphertext."],
            ["Checksum", "A numeric digest used to detect accidental transmission errors in stored records."],
        ]}),
    ])
    kq_en, _ = sinh_tai_lieu(doc_file(p_en))
    assert _cau_dn(kq_en, "firewall")
    assert _cau_dn(kq_en, "encryption")
    assert _cau_dn(kq_en, "checksum")

    p_vi = tmp_path / "defs_vi.docx"
    _make_docx(p_vi, [
        ("h1", "An toàn mạng"),
        ("p", "Hệ thống mạng hiện đại cần các cơ chế bảo vệ nhiều lớp để đảm bảo an toàn thông tin. "
              "Quản trị viên triển khai nhiều thiết bị kiểm soát và kỹ thuật mã hóa trên hạ tầng truyền dẫn."),
        ("table", {"rows": [
            ["Thuật ngữ", "Định nghĩa"],
            ["Tường lửa", "Hệ thống bảo mật giám sát và kiểm soát lưu lượng mạng theo các quy tắc xác định."],
            ["Mã hóa", "Quá trình chuyển đổi dữ liệu rõ thành dạng mật mã không thể đọc nếu thiếu khóa."],
            ["Xác thực", "Quy trình kiểm tra danh tính người dùng hoặc thiết bị trước khi cấp quyền truy cập."],
        ]}),
    ])
    kq_vi, _ = sinh_tai_lieu(doc_file(p_vi))
    assert _cau_dn(kq_vi, "tường lửa")
    assert _cau_dn(kq_vi, "mã hóa")
    assert _cau_dn(kq_vi, "xác thực")


def test_pptx_definition_table_gives_questions_en_and_vi(tmp_path):
    p_en = tmp_path / "defs_en.pptx"
    _make_pptx(p_en, [{
        "title": "Database Indexing",
        "items": [
            ("text", "Databases organize stored records so queries retrieve matching tuples with minimal disk reads. "
                     "Engineers tune storage engines and auxiliary index structures for predictable latency."),
            ("table", {"rows": [
                ["Structure", "Purpose"],
                ["B-tree", "A balanced search tree that maintains sorted keys for fast range queries."],
                ["Hash index", "An index structure that maps search keys directly to bucket locations."],
                ["Write-ahead log", "An append-only log that records modifications before updating data pages."],
            ]}),
        ],
    }])
    kq_en, _ = sinh_tai_lieu(doc_file(p_en))
    assert _cau_dn(kq_en, "b-tree")
    assert _cau_dn(kq_en, "hash index")
    assert _cau_dn(kq_en, "write-ahead log")

    p_vi = tmp_path / "defs_vi.pptx"
    _make_pptx(p_vi, [{
        "title": "Cơ sở dữ liệu",
        "items": [
            ("text", "Hệ quản trị cơ sở dữ liệu tổ chức dữ liệu có cấu trúc để truy vấn nhanh và an toàn. "
                     "Các kỹ sư sử dụng nhiều cấu trúc chỉ mục và nhật ký giao dịch để tối ưu hiệu năng."),
            ("table", {"rows": [
                ["Khái niệm", "Mô tả"],
                ["Hàm băm", "Hàm toán học ánh xạ dữ liệu có kích thước bất kỳ sang chuỗi độ dài cố định."],
                ["Khóa ngoại", "Thuộc tính liên kết bản ghi của bảng hiện tại tới khóa chính của bảng khác."],
                ["Giao dịch", "Tập hợp các thao tác cơ sở dữ liệu thực hiện trọn vẹn hoặc hủy bỏ toàn bộ."],
            ]}),
        ],
    }])
    kq_vi, _ = sinh_tai_lieu(doc_file(p_vi))
    assert _cau_dn(kq_vi, "hàm băm")
    assert _cau_dn(kq_vi, "khóa ngoại")
    assert _cau_dn(kq_vi, "giao dịch")


# --- 3. Merged cells once, empty cells nothing, table of numbers no question, outside text unchanged ---
def test_merged_and_empty_cells_docx_and_pptx(tmp_path):
    p_docx = tmp_path / "merged.docx"
    _make_docx(p_docx, [
        ("table", {
            "rows": [
                ["Merged Section", ""],
                ["Firewall", "A security system that monitors incoming network traffic."],
                ["", ""],
                ["Only Left", ""],
                ["", "   "],
            ],
            "merges": [((0, 0), (0, 1)), ((1, 0), (2, 0))],
        }),
    ])
    txt_d = doc_file(p_docx)
    assert txt_d.count("Merged Section") == 1
    assert txt_d.count("Firewall") == 1
    assert [line for line in txt_d.splitlines() if line.strip()] == [
        "Merged Section",
        "Firewall: A security system that monitors incoming network traffic.",
        "Only Left",
    ]

    p_pptx = tmp_path / "merged.pptx"
    _make_pptx(p_pptx, [{
        "title": "Merged Cells",
        "items": [("table", {
            "rows": [
                ["Shared Header", ""],
                ["Protocol", "A formal set of rules governing message syntax between peers."],
                ["", ""],
                ["", ""],
                ["", "Only Right"],
            ],
            "merges": [((0, 0), (0, 1)), ((1, 0), (2, 0))],
        })],
    }])
    txt_p = doc_file(p_pptx)
    assert txt_p.count("Shared Header") == 1
    assert txt_p.count("Protocol") == 1
    assert ": Only Right" not in txt_p
    assert "Only Right" in txt_p


def test_table_of_numbers_makes_no_question(tmp_path):
    p_docx = tmp_path / "numbers.docx"
    _make_docx(p_docx, [
        ("h1", "Network Telemetry"),
        ("p", "Computer networks rely on layered protocols to move datagrams reliably across physical links. "
              "A router is a forwarding device that directs data packets between interconnected networks. "
              "Engineers measure throughput and latency across backbone trunks under peak traffic."),
        ("table", {"rows": [
            ["Year", "Throughput", "Latency"],
            ["2021", "1200", "14.5"],
            ["2022", "1850", "11.2"],
            ["2023", "2400", "9.8"],
        ]}),
        ("table", {"rows": [
            ["Sample:", "Value"],
            ["1", "42.5"],
            ["2", "58.0"],
            ["3", "71.3"],
        ]}),
    ])
    kq_d, _ = sinh_tai_lieu(doc_file(p_docx))
    assert not any(
        tok in (q["hoi"] + " " + q["dap_an"] + " " + q["nguon"]).lower()
        for q in kq_d
        for tok in ("1200", "1850", "2400", "14.5", "42.5", "58.0", "71.3", "2021", "2022", "2023")
    ), f"Numeric table produced question: {kq_d}"

    p_pptx = tmp_path / "numbers.pptx"
    _make_pptx(p_pptx, [{
        "title": "Measurements",
        "items": [
            ("text", "Analytical chemistry determines quantitative composition across aqueous solutions. "
                     "Titration is a volumetric technique that determines molar concentration using a reagent."),
            ("table", {"rows": [
                ["2020", "100", "200"],
                ["2021", "300", "400"],
                ["2022", "500", "600"],
            ]}),
        ],
    }])
    kq_p, _ = sinh_tai_lieu(doc_file(p_pptx))
    assert not any(
        tok in (q["hoi"] + " " + q["dap_an"] + " " + q["nguon"]).lower()
        for q in kq_p
        for tok in ("100", "200", "300", "400", "500", "600", "2020", "2021", "2022")
    ), f"Numeric table in pptx produced question: {kq_p}"


def test_text_outside_tables_comes_out_as_before(tmp_path):
    p_docx = tmp_path / "plain.docx"
    _make_docx(p_docx, [
        ("h1", "Introduction"),
        ("p_runs", [("A ", False), ("protocol", True), (" defines message format.", False)]),
        ("p", "Plain body paragraph."),
    ])
    assert doc_file(p_docx) == "\n# Introduction\n\nA **protocol**  defines message format.\nPlain body paragraph."

    p_pptx = tmp_path / "plain.pptx"
    _make_pptx(p_pptx, [{
        "title": "Slide Title",
        "items": [("text_runs", [("A ", False), ("router", True), (" forwards packets.", False)])],
    }])
    assert doc_file(p_pptx) == "\n# Slide Title\n\nA **router**  forwards packets.\n"
