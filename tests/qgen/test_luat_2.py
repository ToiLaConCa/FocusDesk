"""Tests for question-generation rule group 2: sentences that are not definitions."""
import pytest
from backend.qgen import sinh_tai_lieu

_VI_PAD_CHEM = (
    "Hóa học phân tích xác định thành phần và hàm lượng các chất trong mẫu thử nghiệm. "
    "Trong phòng thí nghiệm, kỹ thuật viên hiệu chuẩn cân phân tích trước khi pha dung dịch chuẩn. "
    "Quá trình chuẩn độ giúp theo dõi điểm tương đương qua sự đổi màu của dung dịch."
)
_VI_PAD_LAW = (
    "Pháp luật dân sự điều chỉnh các quan hệ tài sản và nhân thân giữa các chủ thể bình đẳng. "
    "Tòa án xem xét chứng cứ và lời khai tại phiên tòa trước khi ban hành phán quyết. "
    "Mỗi bản án có hiệu lực đều phải ghi rõ căn cứ pháp lý và quyền kháng cáo."
)
_VI_PAD_COOK = (
    "Kỹ thuật chế biến món ăn dựa trên việc kiểm soát nhiệt độ, độ ẩm và gia vị phù hợp. "
    "Đầu bếp thường làm nóng chảo gang trước khi áp chảo thịt để tạo lớp vỏ vàng giòn. "
    "Thảo mộc tươi được cho vào cuối quá trình nấu nhằm giữ trọn hương thơm tự nhiên."
)
_VI_PAD_NET = (
    "Mạng máy tính kết nối các thiết bị đầu cuối để truyền nhận dữ liệu qua nhiều tầng giao thức. "
    "Bộ định tuyến kiểm tra bảng định tuyến nhằm chuyển tiếp gói tin đến đúng địa chỉ đích. "
    "Quản trị viên theo dõi lưu lượng truyền dẫn để phát hiện điểm nghẽn kịp thời."
)
_EN_PAD_COOK = (
    "Culinary technique depends on controlling heat transfer, moisture, and seasoning across dishes. "
    "Kitchens calibrate oven thermometers before baking pastries or roasting cuts of meat. "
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


def _cau_dn(kq, tu_khoa):
    tu = tu_khoa.lower()
    return [
        q for q in kq
        if q["dang"].split(",")[0] in ("định nghĩa", "thẻ nhớ")
        and (tu in q["dap_an"].lower() or tu in q["hoi"].lower())
    ]


# --- Rule 1: Common adjective, degree judgement, or "one way to" without distinguishing feature ---
@pytest.mark.parametrize("doc,tu", [
    (f"{_VI_PAD_COOK}\n\nƯớp gia vị là một phương pháp nấu nướng rất ngon.", "ướp gia vị"),
    (f"{_VI_PAD_LAW}\n\nHòa giải thương mại là một cách để giải quyết mâu thuẫn giữa các doanh nghiệp.", "hòa giải thương mại"),
    (f"{_EN_PAD_NET}\n\nQuic is a very fast transport protocol.", "quic"),
    (f"{_EN_PAD_COOK}\n\nBrining is a simple way to add extra moisture to lean poultry.", "brining"),
])
def test_rule1_rejects_judgement_and_common_adjective(doc, tu):
    kq, _ = sinh_tai_lieu(doc)
    assert not _cau_dn(kq, tu), f"Unexpected definition/flashcard for judgement {tu!r}: {kq}"


@pytest.mark.parametrize("doc,tu", [
    (
        f"{_VI_PAD_NET}\n\nNgăn xếp là cấu trúc dữ liệu hoạt động theo nguyên tắc vào sau ra trước.",
        "ngăn xếp",
    ),
    (
        f"{_VI_PAD_CHEM}\n\nChưng cất là phương pháp tách hai chất lỏng dựa trên sự khác biệt về nhiệt độ sôi.",
        "chưng cất",
    ),
    (
        f"{_EN_PAD_NET}\n\nPacket switching is a routing method that divides data into blocks transmitted independently.",
        "packet switching",
    ),
    (
        f"{_EN_PAD_COOK}\n\nEmulsification is a culinary process that binds oil and water into a stable mixture.",
        "emulsification",
    ),
])
def test_rule1_keeps_kind_plus_distinguishing_clause(doc, tu):
    kq, _ = sinh_tai_lieu(doc)
    assert _cau_dn(kq, tu), f"Lost valid short definition for {tu!r}: {kq}"


# --- Rule 2: Superlative or ordinal without defining content ---
@pytest.mark.parametrize("doc,tu", [
    (f"{_VI_PAD_NET}\n\nTầng phiên là tầng thứ năm trong mô hình tham chiếu mạng máy tính.", "tầng phiên"),
    (f"{_VI_PAD_CHEM}\n\nHydro là nguyên tố nhẹ nhất trong bảng tuần hoàn các nguyên tố hóa học.", "hydro"),
    (f"{_EN_PAD_COOK}\n\nCaramelization is the third stage of sugar heating inside a dry pan.", "caramelization"),
    (f"{_EN_PAD_LAW}\n\nArbitration is the only dispute procedure that excludes public courtroom hearings.", "arbitration"),
])
def test_rule2_rejects_ordinal_and_superlative(doc, tu):
    kq, _ = sinh_tai_lieu(doc)
    assert not _cau_dn(kq, tu), f"Unexpected definition/flashcard for ordinal/superlative {tu!r}: {kq}"


@pytest.mark.parametrize("doc,tu", [
    (
        f"{_VI_PAD_NET}\n\nTầng giao vận là tầng đảm bảo truyền dữ liệu tin cậy giữa hai tiến trình đầu cuối.",
        "tầng giao vận",
    ),
    (
        f"{_VI_PAD_CHEM}\n\nChất xúc tác là chất làm thay đổi tốc độ phản ứng nhưng không bị tiêu hao sau phản ứng.",
        "chất xúc tác",
    ),
    (
        f"{_EN_PAD_COOK}\n\nCaramelization is a browning reaction that occurs when sugars oxidize under dry heat.",
        "caramelization",
    ),
    (
        f"{_EN_PAD_LAW}\n\nArbitration is a private adjudication process in which neutral arbitrators issue binding awards.",
        "arbitration",
    ),
])
def test_rule2_keeps_substantive_definitions(doc, tu):
    kq, _ = sinh_tai_lieu(doc)
    assert _cau_dn(kq, tu), f"Lost valid definition for {tu!r}: {kq}"


# --- Rule 3: Place or condition instead of a definition ---
@pytest.mark.parametrize("doc,tu", [
    (f"{_VI_PAD_COOK}\n\nNgăn mát: giữa ngăn đá và ngăn rau có bộ phận điều chỉnh luồng khí lạnh.", "ngăn mát"),
    (f"{_VI_PAD_LAW}\n\nVô hiệu tương đối: nếu một bên bị lừa dối khi ký kết, hợp đồng có thể bị hủy.", "vô hiệu tương đối"),
    (f"{_EN_PAD_NET}\n\nDemilitarized zone: between the internal LAN and external internet sits a screened subnet.", "demilitarized zone"),
    (f"{_EN_PAD_CHEM}\n\nEndothermic equilibrium: whenever the flask absorbs thermal energy, the catalyst precipitates.", "endothermic equilibrium"),
])
def test_rule3_rejects_place_and_condition(doc, tu):
    kq, _ = sinh_tai_lieu(doc)
    assert not _cau_dn(kq, tu), f"Unexpected definition/flashcard for place/condition {tu!r}: {kq}"


@pytest.mark.parametrize("doc,tu", [
    (
        f"{_VI_PAD_COOK}\n\nKho lạnh là nơi nhà hàng bảo quản thực phẩm tươi sống ở nhiệt độ dưới không độ.",
        "kho lạnh",
    ),
    (
        f"{_VI_PAD_CHEM}\n\nỐng nghiệm là dụng cụ thủy tinh dùng để chứa và đun nóng dung dịch hóa chất.",
        "ống nghiệm",
    ),
    (
        f"{_EN_PAD_NET}\n\nA demilitarized zone is a perimeter network where public servers operate isolated from internal hosts.",
        "demilitarized zone",
    ),
    (
        f"{_EN_PAD_COOK}\n\nA pantry is a cool storage space where dry ingredients and preserves are kept away from light.",
        "pantry",
    ),
])
def test_rule3_keeps_true_location_definitions(doc, tu):
    kq, _ = sinh_tai_lieu(doc)
    assert _cau_dn(kq, tu), f"Lost valid location definition for {tu!r}: {kq}"


# --- Rule 4: Comma list of clauses ---
@pytest.mark.parametrize("doc,tu", [
    (
        f"{_VI_PAD_NET}\n\nGiao thức bắt tay: máy khách gửi gói đồng bộ, máy chủ phản hồi xác nhận, máy khách hoàn tất kết nối.",
        "giao thức bắt tay",
    ),
    (
        f"{_VI_PAD_CHEM}\n\nPhản ứng xà phòng hóa là chất béo bị thủy phân, muối kiềm tách ra, dung dịch tạo bọt trắng.",
        "phản ứng xà phòng hóa",
    ),
    (
        f"{_EN_PAD_COOK}\n\nBraising sequence: the cook sears the meat first, the vegetables soften in broth, and the pot simmers covered.",
        "braising sequence",
    ),
    (
        f"{_EN_PAD_NET}\n\nAddress resolution: a host broadcasts an inquiry, the target replies with its hardware identifier, and the cache updates.",
        "address resolution",
    ),
])
def test_rule4_rejects_comma_list_of_clauses(doc, tu):
    kq, _ = sinh_tai_lieu(doc)
    assert not _cau_dn(kq, tu), f"Unexpected definition/flashcard for comma clause list {tu!r}: {kq}"


@pytest.mark.parametrize("doc,tu", [
    (
        f"{_VI_PAD_LAW}\n\nHợp đồng dân sự là sự thỏa thuận giữa các bên, trong đó bên bán chuyển giao tài sản và bên mua trả tiền.",
        "hợp đồng dân sự",
    ),
    (
        f"{_VI_PAD_CHEM}\n\nDung dịch đệm là hỗn hợp gồm axit yếu và bazơ liên hợp, giúp duy trì độ pH ổn định khi thêm axit hoặc bazơ.",
        "dung dịch đệm",
    ),
    (
        f"{_EN_PAD_COOK}\n\nMirepoix is an aromatic base consisting of diced onions, carrots, and celery cooked gently in fat.",
        "mirepoix",
    ),
    (
        f"{_EN_PAD_NET}\n\nA firewall is a security device that filters incoming traffic, blocks unauthorized packets, and logs network events.",
        "firewall",
    ),
])
def test_rule4_keeps_definitions_with_commas(doc, tu):
    kq, _ = sinh_tai_lieu(doc)
    assert _cau_dn(kq, tu), f"Lost valid comma-containing definition for {tu!r}: {kq}"


# --- Rule 5: Book title or bibliographic reference ---
@pytest.mark.parametrize("doc,tu", [
    (
        f"{_VI_PAD_LAW}\n\nLuật thương mại: Các Quy định Chung về Hợp đồng, NXB Tư pháp, trang 88.",
        "luật thương mại",
    ),
    (
        f"{_VI_PAD_CHEM}\n\nHóa hữu cơ: Các Hợp chất Vòng Thơm và Phản ứng Thế Thân Điện tử.",
        "hóa hữu cơ",
    ),
    (
        f"{_EN_PAD_COOK}\n\nFrench sauces: the complete culinary compendium of stocks, (Lyon: Culinary Monographs, 1998).",
        "french sauce",
    ),
    (
        f"{_EN_PAD_NET}\n\nRouting Protocols: The Complete Guide to Packet Networks, vol. 2, pp. 44-59.",
        "routing protocol",
    ),
])
def test_rule5_rejects_book_title_and_reference(doc, tu):
    kq, _ = sinh_tai_lieu(doc)
    assert not _cau_dn(kq, tu), f"Unexpected definition/flashcard for book/reference {tu!r}: {kq}"


@pytest.mark.parametrize("doc,tu", [
    (
        f"{_VI_PAD_LAW}\n\nNghĩa vụ liên đới là nghĩa vụ do nhiều người cùng phải thực hiện và bên có quyền có thể yêu cầu bất kỳ ai.",
        "nghĩa vụ liên đới",
    ),
    (
        f"{_EN_PAD_CHEM}\n\nStoichiometry is the quantitative relationship between reactants and products in a balanced chemical equation (Lavoisier, 1789).",
        "stoichiometry",
    ),
    (
        f"{_EN_PAD_NET}\n\nCongestion control is a network mechanism that regulates transmission rates to prevent buffer overflow across routers.",
        "congestion control",
    ),
])
def test_rule5_keeps_definitions_and_inline_year_citation(doc, tu):
    kq, _ = sinh_tai_lieu(doc)
    assert _cau_dn(kq, tu), f"Lost valid definition for {tu!r}: {kq}"
