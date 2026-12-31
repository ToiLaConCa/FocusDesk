"""Tests for question-generation rule group 1: line-start labels mistaken for terms."""
import pytest
from backend.qgen import sinh_tai_lieu

_VI_PAD_CHEM = (
    "Hóa học hữu cơ nghiên cứu cấu trúc và tính chất của các hợp chất chứa cacbon. "
    "Trong phòng thí nghiệm, sinh viên thường đo nhiệt độ nóng chảy và độ tinh khiết của mẫu thử. "
    "Nhiệt kế thủy ngân giúp theo dõi biến thiên nhiệt độ qua từng giai đoạn phản ứng."
)
_VI_PAD_LAW = (
    "Pháp luật dân sự điều chỉnh các quan hệ tài sản và nhân thân trên cơ sở bình đẳng. "
    "Cơ quan xét xử áp dụng các quy phạm hiện hành để giải quyết tranh chấp phát sinh trong thực tiễn. "
    "Mỗi bản án có hiệu lực đều phải nêu rõ căn cứ pháp lý và quyền kháng cáo."
)
_VI_PAD_NET = (
    "Mạng máy tính kết nối nhiều thiết bị đầu cuối để trao đổi dữ liệu qua môi trường truyền dẫn. "
    "Bộ định tuyến kiểm tra bảng định tuyến nhằm chuyển tiếp gói tin tới đúng đích. "
    "Quản trị viên mạng thường giám sát lưu lượng để phát hiện tắc nghẽn kịp thời."
)
_EN_PAD_COOK = (
    "Culinary technique relies on controlling heat transfer, moisture, and seasoning across dishes. "
    "Professional kitchens calibrate oven thermometers before baking pastries or roasting meat. "
    "Fresh herbs are normally added near the end of cooking to preserve volatile aromas."
)
_EN_PAD_NET = (
    "Computer networks rely on layered protocols to move packets reliably across physical links. "
    "Switches forward frames within a local segment using hardware addresses stored in memory. "
    "Network engineers inspect traffic logs when diagnosing latency spikes across routers."
)
_EN_PAD_LAW = (
    "Civil courts evaluate pleadings, documentary evidence, and witness testimony before issuing orders. "
    "Appellate panels review legal questions raised by counsel in written briefs after judgment. "
    "Statutes and judicial opinions together shape how tribunals resolve commercial disputes."
)
_EN_PAD_CHEM = (
    "Analytical chemistry measures the composition and concentration of substances in laboratory samples. "
    "Technicians calibrate glassware and balances before preparing molar solutions for experiments. "
    "Spectrophotometers record light absorbance across specific wavelengths during quantitative assays."
)


def _cau_xau(kq, tu_khoa):
    tu = tu_khoa.lower()
    return [
        q for q in kq
        if q["dang"].split(",")[0] in ("định nghĩa", "thẻ nhớ")
        and (tu in q["dap_an"].lower() or tu in q["hoi"].lower())
    ]


# --- Rule 1a: X: Y where Y is a list of names ---
@pytest.mark.parametrize("doc,tu", [
    (f"{_VI_PAD_LAW}\n\nNguồn luật: Hiến pháp, Bộ luật, Nghị định, Thông tư.", "nguồn luật"),
    (f"{_VI_PAD_CHEM}\n\nHợp chất thơm: Benzen nguyên chất, Toluen, Stiren, Naphtalen.", "hợp chất thơm"),
    (f"{_EN_PAD_COOK}\n\nCulinary aromatics: fresh garlic, ginger, shallots, scallions.", "culinary aromatic"),
    (f"{_EN_PAD_NET}\n\nNetwork topologies: full mesh, dual star, hybrid bus, token ring.", "network topology"),
])
def test_rule1a_rejects_list_of_names(doc, tu):
    kq, _ = sinh_tai_lieu(doc)
    assert not _cau_xau(kq, tu), f"Unexpected definition/flashcard for list label {tu!r}: {kq}"


@pytest.mark.parametrize("doc,tu", [
    (
        f"{_VI_PAD_LAW}\n\nÁn lệ: bản án hoặc quyết định đã có hiệu lực pháp luật được lựa chọn làm khuôn mẫu giải quyết vụ việc tương tự.",
        "án lệ",
    ),
    (
        f"{_VI_PAD_CHEM}\n\nHợp chất thơm: các hợp chất hữu cơ chứa vòng benzen bền vững có tính chất hóa học đặc trưng.",
        "hợp chất thơm",
    ),
    (
        f"{_EN_PAD_COOK}\n\nCulinary aromatic: a plant ingredient that releases fragrant compounds when heated gently in oil.",
        "culinary aromatic",
    ),
    (
        f"{_EN_PAD_NET}\n\nNetwork topology: the physical or logical layout describing how nodes and links connect in a network.",
        "network topology",
    ),
])
def test_rule1a_keeps_real_definitions(doc, tu):
    kq, _ = sinh_tai_lieu(doc)
    assert _cau_xau(kq, tu), f"Lost valid definition/flashcard for {tu!r}: {kq}"


# --- Rule 1b: X: Y where Y is a chain with dashes or arrows ---
@pytest.mark.parametrize("doc,tu", [
    (f"{_VI_PAD_CHEM}\n\nChuỗi phản ứng: Ankan - Anken - Ancol - Anđehit - Axit cacboxylic.", "chuỗi phản ứng"),
    (f"{_VI_PAD_LAW}\n\nTrình tự tố tụng: Khởi tố - Điều tra - Truy tố - Xét xử - Thi hành án.", "trình tự tố tụng"),
    (f"{_EN_PAD_NET}\n\nEncapsulation path: Application -> Presentation -> Session -> Transport -> Network.", "encapsulation path"),
    (f"{_EN_PAD_COOK}\n\nBreading sequence: flour - beaten egg - seasoned breadcrumbs - hot oil.", "breading sequence"),
])
def test_rule1b_rejects_chain(doc, tu):
    kq, _ = sinh_tai_lieu(doc)
    assert not _cau_xau(kq, tu), f"Unexpected definition/flashcard for chain label {tu!r}: {kq}"


@pytest.mark.parametrize("doc,tu", [
    (
        f"{_VI_PAD_CHEM}\n\nXúc tác dị thể: chất làm tăng tốc độ phản ứng nhưng tồn tại ở pha khác với chất phản ứng trong bình kín.",
        "xúc tác dị thể",
    ),
    (
        f"{_EN_PAD_NET}\n\nPacket switching: a connectionless method that breaks data into fixed-size blocks for independent routing.",
        "packet switching",
    ),
    (
        f"{_EN_PAD_COOK}\n\nBlanching: a fast-heating technique that immerses vegetables in boiling water before shocking them in ice.",
        "blanching",
    ),
])
def test_rule1b_keeps_hyphenated_definition(doc, tu):
    kq, _ = sinh_tai_lieu(doc)
    assert _cau_xau(kq, tu), f"Lost valid definition/flashcard for {tu!r}: {kq}"


# --- Rule 2: X: Y or X - Y where Y is a sentence about something else ---
@pytest.mark.parametrize("doc,tu", [
    (
        f"{_EN_PAD_LAW}\n\nJurisdiction: The appellate court overturned three lower-court rulings during the autumn session.",
        "jurisdiction",
    ),
    (
        f"{_EN_PAD_COOK}\n\nMarinade: Chefs often brush the roasted meat with a sweet glaze before serving it warm.",
        "marinade",
    ),
    (
        f"{_VI_PAD_NET}\n\nGiao thức mạng - Quản trị viên thường cấu hình giao thức mạng trên từng bộ chuyển mạch lớp hai.",
        "giao thức mạng",
    ),
    (
        f"{_VI_PAD_CHEM}\n\nChất chỉ thị - Học sinh nhỏ vài giọt chất chỉ thị vào dung dịch bazơ để quan sát sự đổi màu.",
        "chất chỉ thị",
    ),
])
def test_rule2_rejects_sentence_about_other_subject(doc, tu):
    kq, _ = sinh_tai_lieu(doc)
    assert not _cau_xau(kq, tu), f"Unexpected definition/flashcard for non-definition {tu!r}: {kq}"


@pytest.mark.parametrize("doc,tu", [
    (
        f"{_EN_PAD_LAW}\n\nJurisdiction: the official legal authority of a court to hear cases and make binding decisions.",
        "jurisdiction",
    ),
    (
        f"{_EN_PAD_COOK}\n\nMarinade: a seasoned liquid mixture in which meat or vegetables are soaked to add flavor and tenderness.",
        "marinade",
    ),
    (
        f"{_VI_PAD_NET}\n\nGiao thức mạng: tập hợp quy tắc chuẩn quy định cách đóng gói và truyền nhận dữ liệu giữa các thiết bị.",
        "giao thức mạng",
    ),
])
def test_rule2_keeps_true_colon_definition(doc, tu):
    kq, _ = sinh_tai_lieu(doc)
    assert _cau_xau(kq, tu), f"Lost valid definition/flashcard for {tu!r}: {kq}"


# --- Rule 3: Remark/step/summary/example openers & heading + remark flashcards ---
@pytest.mark.parametrize("doc,tu", [
    (f"{_EN_PAD_COOK}\n\n# Tempering chocolate\n\nNote: Moisture causes melted chocolate to seize immediately inside the bowl.", "note"),
    (f"{_EN_PAD_LAW}\n\n# Contract formation\n\nSummary: Written agreements remain easier to enforce when commercial disputes arise later.", "summary"),
    (f"{_EN_PAD_CHEM}\n\n# Titration procedure\n\nWarning: Adding excess indicator darkens the endpoint color inside the flask.", "warning"),
    (f"{_VI_PAD_NET}\n\n# Định tuyến tĩnh\n\nLưu ý: Quản trị viên cần cập nhật bảng định tuyến thủ công khi cấu trúc mạng thay đổi.", "lưu ý"),
    (f"{_VI_PAD_LAW}\n\n# Hiệu lực hợp đồng\n\nTóm tắt: Văn bản thỏa thuận phải có đầy đủ chữ ký của các bên tham gia giao kết.", "tóm tắt"),
])
def test_rule3_rejects_remark_and_heading_flashcard(doc, tu):
    kq, _ = sinh_tai_lieu(doc)
    assert not _cau_xau(kq, tu), f"Unexpected flashcard for remark/step {tu!r}: {kq}"


@pytest.mark.parametrize("doc,tu", [
    (
        f"{_EN_PAD_COOK}\n\n# Tempering chocolate\n\nPurpose: Controlled cooling aligns cocoa butter crystals for a glossy snap.",
        "purpose",
    ),
    (
        f"{_EN_PAD_CHEM}\n\n# Titration procedure\n\nTitration: a quantitative analytical method that determines concentration by reacting with a standard solution.",
        "titration",
    ),
    (
        f"{_VI_PAD_NET}\n\n# Định tuyến tĩnh\n\nƯu điểm: Không tiêu tốn băng thông mạng cho việc trao đổi thông tin định tuyến giữa các bộ định tuyến.",
        "ưu điểm",
    ),
])
def test_rule3_keeps_aspect_and_heading_term(doc, tu):
    kq, _ = sinh_tai_lieu(doc)
    assert _cau_xau(kq, tu), f"Lost valid heading aspect/term {tu!r}: {kq}"


# --- Rule 4: Order/sequence openers & meta-aspect prefix on defined term ---
@pytest.mark.parametrize("doc,tu", [
    (f"{_EN_PAD_COOK}\n\nThe first layer is the crust, and the second layer is the fruit filling.", "first layer"),
    (f"{_EN_PAD_NET}\n\nThe third octet is the network identifier, and the fourth octet is the host identifier.", "third octet"),
    (f"{_VI_PAD_CHEM}\n\nTrước hết là quá trình hòa tan chất rắn vào dung môi tinh khiết trong bình tam giác.", "trước hết"),
    (f"{_VI_PAD_NET}\n\nKế tiếp là quá trình đóng gói dữ liệu thành khung tin tại tầng liên kết dữ liệu.", "kế tiếp"),
    (f"{_VI_PAD_LAW}\n\nTổng kết là việc xác minh toàn bộ chứng cứ trước khi hội đồng xét xử tuyên án.", "tổng kết"),
    (
        f"{_VI_PAD_LAW}\n\n"
        "Hợp đồng là sự thỏa thuận giữa các bên về việc xác lập, thay đổi hoặc chấm dứt quyền và nghĩa vụ dân sự. "
        "Hợp đồng có thể được giao kết bằng lời nói hoặc bằng văn bản pháp lý. "
        "Hợp đồng vô hiệu không làm phát sinh quyền và nghĩa vụ của các bên. "
        "Bản chất hợp đồng là sự thống nhất ý chí tự nguyện giữa các bên tham gia giao dịch.",
        "bản chất hợp đồng",
    ),
])
def test_rule4_rejects_order_and_meta_prefix(doc, tu):
    kq, _ = sinh_tai_lieu(doc)
    assert not _cau_xau(kq, tu), f"Unexpected term for order/meta opener {tu!r}: {kq}"


@pytest.mark.parametrize("doc,tu", [
    (f"{_EN_PAD_COOK}\n\nRoux is a cooked mixture of equal parts flour and fat used to thicken sauces.", "roux"),
    (f"{_EN_PAD_NET}\n\nA subnet mask is a bitmask that separates the network prefix from the host identifier.", "subnet mask"),
    (f"{_VI_PAD_CHEM}\n\nKết tinh phân đoạn là phương pháp tách các chất tan dựa trên độ tan khác nhau theo nhiệt độ.", "kết tinh phân đoạn"),
    (f"{_VI_PAD_LAW}\n\nHợp đồng dân sự là sự thỏa thuận giữa các bên về việc xác lập, thay đổi hoặc chấm dứt quyền và nghĩa vụ dân sự.", "hợp đồng dân sự"),
])
def test_rule4_keeps_real_terms(doc, tu):
    kq, _ = sinh_tai_lieu(doc)
    assert _cau_xau(kq, tu), f"Lost valid term {tu!r}: {kq}"
