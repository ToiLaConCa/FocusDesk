"""Tests for question-generation rule group 4: names and sentences cut in the wrong place."""
import pytest
from backend.qgen import en, sinh_tai_lieu

_EN_PAD_CHEM = (
    "Analytical chemistry studies quantitative composition across aqueous solutions and solid precipitates. "
    "Technicians calibrate spectrophotometers and analytical balances before recording molar absorbance. "
    "Reproducible titrations require standardized reagents and clean borosilicate glassware."
)
_EN_PAD_LAW = (
    "Civil courts evaluate pleadings, documentary evidence, and witness testimony before issuing orders. "
    "Appellate panels review legal questions raised by counsel in written briefs after judgment. "
    "Statutes and judicial opinions together shape how tribunals resolve commercial disputes."
)
_EN_PAD_COOK = (
    "Culinary technique depends on controlling heat transfer, moisture evaporation, and seasoning balance. "
    "Professional kitchens calibrate oven thermometers before baking pastries or roasting meat. "
    "Fresh herbs are normally added near the end of cooking to preserve volatile aromas."
)
_EN_PAD_NET = (
    "Computer networks rely on layered protocols to move datagrams reliably across physical links. "
    "Switches forward frames within a local segment using hardware addresses stored in memory. "
    "Network engineers inspect traffic logs when diagnosing latency spikes across routers."
)
_VI_PAD_CHEM = (
    "Hóa học phân tích xác định thành phần và nồng độ các chất trong dung dịch chuẩn. "
    "Kỹ thuật viên sử dụng máy đo quang phổ để kiểm tra độ tinh khiết của hóa chất trước khi thử nghiệm. "
    "Chuẩn độ thể tích đòi hỏi dung dịch chuẩn có nồng độ ổn định trong bình thủy tinh."
)
_VI_PAD_LAW = (
    "Pháp luật dân sự điều chỉnh các quan hệ tài sản và nhân thân trên cơ sở bình đẳng. "
    "Cơ quan xét xử áp dụng quy phạm hiện hành để giải quyết tranh chấp phát sinh trong thực tiễn. "
    "Mỗi bản án có hiệu lực đều phải nêu rõ căn cứ pháp lý và quyền kháng cáo."
)
_VI_PAD_COOK = (
    "Nghệ thuật ẩm thực chú trọng kiểm soát truyền nhiệt, độ ẩm và thời gian ủ gia vị. "
    "Đầu bếp kiểm tra nhiệt độ tâm của thực phẩm để đảm bảo độ chín đồng đều khi chế biến. "
    "Gia vị tươi thường được thêm vào cuối công đoạn nấu nhằm giữ trọn hương thơm tự nhiên."
)
_VI_PAD_NET = (
    "Mạng máy tính truyền tải dữ liệu qua nhiều tầng giao thức từ tầng vật lý đến tầng ứng dụng. "
    "Bộ định tuyến chuyển tiếp gói tin giữa các mạng con dựa vào bảng định tuyến hiện hành. "
    "Quản trị viên theo dõi lưu lượng truyền dẫn để phát hiện điểm nghẽn kịp thời."
)


def _cau_dn(kq, tu_khoa=None):
    res = [q for q in kq if q["dang"].split(",")[0] in ("định nghĩa", "thẻ nhớ")]
    if tu_khoa is None:
        return res
    tu = tu_khoa.lower()
    return [q for q in res if tu in q["dap_an"].lower() or tu in q["hoi"].lower()]


def _cau_dk(kq):
    return [q for q in kq if q["dang"].startswith("điền khuyết")]


# --- Rule 1: Names stay whole (hyphens/dashes, "of the", capitalized runs, bracketed abbr) ---
@pytest.mark.parametrize("doc,bad_answers", [
    (
        f"{_EN_PAD_LAW}\n\n"
        "In civil litigation, the Ministry of Maritime Adjudication (MMA) resolves admiralty disputes across coastal ports. "
        "Panels of the Ministry of Maritime Adjudication (MMA) review vessel liens each quarter. "
        "Adjudication governs maritime claims across federal circuits. "
        "Adjudication requires written briefs from both counsel. "
        "Adjudication binds carriers under international shipping rules. "
        "Adjudication preserves jurisdiction during vessel arrest proceedings.",
        {"ministry", "maritime", "adjudication", "maritime adjudication", "ministry of maritime adjudication"},
    ),
    (
        f"{_EN_PAD_NET}\n\n"
        "In backbone networks, the Bureau of the Datagram Engineering Council (BDEC) publishes routing specifications for autonomous domains. "
        "Engineers at the Bureau of the Datagram Engineering Council (BDEC) audit peering policies every autumn. "
        "Each datagram carries source addresses across interconnected routers. "
        "A datagram contains header checksums for transport verification. "
        "Gateways forward the datagram toward neighboring transit providers. "
        "Monitors inspect every datagram entering congested optical trunks.",
        {"bureau", "datagram", "engineering", "council", "datagram engineering council"},
    ),
    (
        f"{_EN_PAD_LAW}\n\n"
        "In commercial statutes, the Uniform Bailment and Warehouse Registry (UBWR) records negotiable storage receipts nationwide. "
        "Bailment protects goods held by bonded commercial carriers. "
        "Bailment defines liability for damaged maritime cargo. "
        "Bailment governs storage inside licensed coastal warehouses. "
        "Bailment standardizes contracts for international freight forwarders.",
        {"uniform", "bailment", "warehouse", "registry", "uniform bailment"},
    ),
    (
        f"{_VI_PAD_LAW}\n\n"
        "Tại Việt Nam, Hội đồng Trọng tài và Giám định Thương mại (HĐTTGM) giải quyết các tranh chấp vận tải biển quốc tế. "
        "Trọng tài xem xét chứng cứ hợp đồng trước khi ra phán quyết cuối cùng. "
        "Trọng tài bảo đảm tính bảo mật cho các bên tranh chấp thương mại. "
        "Trọng tài áp dụng tập quán hàng hải trong giao dịch xuyên biên giới. "
        "Trọng tài công bố phán quyết có giá trị thi hành bắt buộc.",
        {"hội đồng", "trọng tài", "giám định", "thương mại", "hội đồng trọng tài"},
    ),
])
def test_rule1_no_partial_answer_or_gap_inside_proper_name_with_abbr(doc, bad_answers):
    kq, _ = sinh_tai_lieu(doc)
    for q in kq:
        if any(tag in q["nguon"].lower() for tag in ("(mma)", "(bdec)", "(ubwr)", "(hđttgm)")):
            assert q["dap_an"].lower() not in bad_answers, f"Split proper name / leaked abbr: {q}"


@pytest.mark.parametrize("doc,frag,bad_pieces", [
    (
        f"{_VI_PAD_CHEM}\n\n"
        "Phản ứng oxi hóa - khử: quá trình trao đổi electron làm thay đổi số oxi hóa của nguyên tố. "
        "Pin điện hóa hoạt động nhờ phản ứng oxi hóa - khử diễn ra liên tục giữa hai điện cực. "
        "Kỹ thuật viên đo thế điện cực để theo dõi oxi hóa trong dung dịch.",
        "oxi hóa",
        {"phản ứng oxi hóa", "oxi hóa"},
    ),
    (
        f"{_EN_PAD_NET}\n\n"
        "Client - server architecture: distributed computing model that separates providers from service requesters. "
        "Web browsers rely on client - server communication over persistent transport connections. "
        "Each server listens on a designated port while every client opens a socket.",
        "client - server",
        {"client", "server"},
    ),
    (
        f"{_EN_PAD_CHEM}\n\n"
        "Acid - base titration: analytical procedure that determines unknown molarity using neutralization reactions. "
        "Indicators signal equivalence during acid - base titration in volumetric flasks. "
        "Strong acid solutions neutralize strong base analytes rapidly.",
        "acid - base",
        {"acid", "base"},
    ),
])
def test_rule1_spaced_hyphen_name_not_split(doc, frag, bad_pieces):
    kq, _ = sinh_tai_lieu(doc)
    for q in kq:
        if frag in q["nguon"].lower():
            assert q["dap_an"].lower() not in bad_pieces, f"Hyphenated name split in {q}"


@pytest.mark.parametrize("doc,expected_term", [
    (
        f"{_EN_PAD_LAW}\n\n"
        "Freedom of the press: constitutional guarantee protecting independent journalism from prior government censorship.",
        "freedom of the press",
    ),
    (
        f"{_EN_PAD_NET}\n\n"
        "Client-server model is a network architecture that partitions tasks between resource providers and service requesters.",
        "client-server model",
    ),
    (
        f"{_VI_PAD_LAW}\n\n"
        "Hợp đồng mua - bán: thỏa thuận pháp lý chuyển giao quyền sở hữu tài sản giữa các bên theo luật định.",
        "hợp đồng mua - bán",
    ),
])
def test_rule1_keeps_whole_names_as_definitions(doc, expected_term):
    kq, _ = sinh_tai_lieu(doc)
    assert _cau_dn(kq, expected_term), f"Lost whole-name definition {expected_term!r}: {kq}"


def test_rule1_keeps_whole_capitalized_name_fill_in_without_abbr():
    doc = (
        f"{_EN_PAD_LAW}\n\n"
        "Jurisdiction is the authority of a tribunal to hear disputes. "
        "Courts verify jurisdiction, preserve jurisdiction, review jurisdiction, and invoke jurisdiction. "
        "The Maritime Commission is the federal agency that adjudicates admiralty shipping disputes. "
        "Inspectors of the Maritime Commission audit cargo manifests after coastal voyages. "
        "Port authorities enforce harbor tariffs and customs duties published by the Maritime Commission across coastal ports. "
        "Shipping carriers petition the Maritime Commission whenever freight regulations conflict."
    )
    kq, _ = sinh_tai_lieu(doc)
    dk = [q for q in _cau_dk(kq) if "maritime commission" in q["dap_an"].lower()]
    assert dk, f"Expected whole capitalized name 'Maritime Commission' fill-in, got: {kq}"


# --- Rule 2: Glued sentences, comma/"and" clause splits, and clause subjects ---
@pytest.mark.parametrize("doc,first_part,second_part", [
    (
        f"{_VI_PAD_LAW}\n\n"
        "Hợp đồng thương mại là thỏa thuận bằng văn bản và chặt Tòa án là cơ quan xét xử tranh chấp phát sinh.",
        "hợp đồng thương mại",
        "tòa án là",
    ),
    (
        f"{_EN_PAD_CHEM}\n\n"
        "Catalysts are chemical substances that lower barriers Equilibrium is the balanced state where forward and reverse rates match.",
        "catalysts",
        "equilibrium is",
    ),
    (
        f"{_EN_PAD_COOK}\n\n"
        "Simmering is a gentle technique for moist cooking Caramelization is the browning reaction of heated sugars.",
        "simmering",
        "caramelization is",
    ),
])
def test_rule2a_glued_sentences_split_or_dropped(doc, first_part, second_part):
    kq, _ = sinh_tai_lieu(doc)
    for q in _cau_dn(kq):
        if first_part in q["nguon"].lower():
            assert second_part not in q["hoi"].lower() and second_part not in q["dap_an"].lower(), f"Glued sentence leaked: {q}"


@pytest.mark.parametrize("doc,term,bad_tail", [
    (
        f"{_EN_PAD_LAW}\n\n"
        "In maritime law, the territorial sea is the coastal belt and the contiguous zone extends beyond that limit.",
        "territorial sea",
        "contiguous zone",
    ),
    (
        f"{_EN_PAD_CHEM}\n\n"
        "In organic chemistry, an ester is the fragrant product and hydrolysis splits the bond in hot alkali.",
        "ester",
        "hydrolysis splits",
    ),
    (
        f"{_VI_PAD_CHEM}\n\n"
        "Trong hóa học, dung môi là chất hòa tan chất tan còn chất chỉ thị đổi màu theo độ pH của dung dịch.",
        "dung môi",
        "chất chỉ thị",
    ),
    (
        f"{_VI_PAD_COOK}\n\n"
        "Trong nấu ăn, chảo gang là dụng cụ giữ nhiệt và lò nướng duy trì nhiệt độ ổn định quanh món ăn.",
        "chảo gang",
        "lò nướng",
    ),
])
def test_rule2b_clause_cut_at_comma_or_and_dropped_or_split(doc, term, bad_tail):
    kq, _ = sinh_tai_lieu(doc)
    for q in _cau_dn(kq, term):
        assert bad_tail not in q["dap_an"].lower() and bad_tail not in q["hoi"].lower(), f"Swallowed second clause: {q}"


@pytest.mark.parametrize("doc,bad_term", [
    (
        f"{_EN_PAD_CHEM}\n\n"
        "Titration measures solution acidity: gradual addition of standard reagent until a color indicator signals equivalence.",
        "titration measures",
    ),
    (
        f"{_EN_PAD_NET}\n\n"
        "Routers inspect packet headers: forwarding tables match destination prefixes to outbound network interfaces.",
        "routers inspect",
    ),
    (
        f"{_VI_PAD_COOK}\n\n"
        "Nhiệt kế đo nhiệt độ: dụng cụ xác định mức độ chín bên trong khối thịt khi nướng trong lò.",
        "nhiệt kế đo",
    ),
    (
        f"{_VI_PAD_COOK}\n\n"
        "Chảo gang truyền nhiệt: dụng cụ nấu ăn duy trì nhiệt lượng ổn định suốt thời gian áp chảo.",
        "chảo gang truyền",
    ),
])
def test_rule2c_clause_subject_with_verb_is_no_term(doc, bad_term):
    kq, _ = sinh_tai_lieu(doc)
    assert not _cau_dn(kq, bad_term), f"Clause subject extracted as term: {kq}"


@pytest.mark.parametrize("doc,term", [
    (
        f"{_EN_PAD_CHEM}\n\n"
        "A buffer solution is an aqueous mixture that resists pH changes and maintains stability when small amounts of acid are added.",
        "buffer solution",
    ),
    (
        f"{_EN_PAD_COOK}\n\n"
        "Roux is a cooked mixture of equal parts wheat flour and melted fat used to thicken savory sauces.",
        "roux",
    ),
    (
        f"{_VI_PAD_LAW}\n\n"
        "Công chứng là việc chứng nhận tính xác thực của hợp đồng và bảo đảm giá trị pháp lý cho các bên tham gia.",
        "công chứng",
    ),
])
def test_rule2_keeps_valid_definitions_with_and_or_proper_nouns(doc, term):
    kq, _ = sinh_tai_lieu(doc)
    assert _cau_dn(kq, term), f"Lost valid definition {term!r}: {kq}"


# --- Rule 3: Reduced relative clauses in slide definitions (en._co_menh_de_chinh) ---
@pytest.mark.parametrize("y", [
    "time it takes a router to process the packet header",
    "time the packet spends in routing queues",
    "energy a reactant needs to reach the transition state during a chemical reaction",
    "period a claimant has to file a formal complaint under civil law",
    "temperature an oil reaches before visible smoke rises from the pan",
    "time it takes a signal to travel across a physical transmission medium",
])
def test_rule3_reduced_relative_clause_not_main_clause(y):
    assert not en._co_menh_de_chinh(y), f"Reduced relative clause misclassified as main clause: {y!r}"


@pytest.mark.parametrize("line,term", [
    ("Processing delay: time it takes a router to process the packet header.", "processing delay"),
    ("Queuing delay: time the packet spends in routing queues.", "queuing delay"),
    ("Activation energy: energy a reactant needs to reach the transition state during a chemical reaction.", "activation energy"),
    ("Statutory deadline: period a claimant has to file a formal complaint under civil law.", "statutory deadline"),
    ("Smoke threshold: temperature an oil reaches before visible smoke rises from the pan.", "smoke threshold"),
    ("Propagation delay: time it takes a signal to travel across a physical transmission medium.", "propagation delay"),
])
def test_rule3_slide_definitions_with_reduced_relative_clause_stay_definitions(line, term):
    kq, _ = sinh_tai_lieu(f"{_EN_PAD_NET}\n\n{line}")
    assert _cau_dn(kq, term), f"Lost reduced-relative slide definition for {term!r}: {kq}"


@pytest.mark.parametrize("y", [
    "The appellate court overturned the ruling in March.",
    "The student it affects must register before Friday.",
    "Today the committee approved the amended statute.",
])
def test_rule3_real_main_clauses_remain_detected(y):
    assert en._co_menh_de_chinh(y), f"Main clause missed by _co_menh_de_chinh: {y!r}"
