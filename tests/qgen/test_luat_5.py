"""Tests for question-generation rule group 5: symbols/code/examples, bad distractors, lists, exercises, closed lists, and class nouns."""
import pytest
from backend.qgen import sinh_tai_lieu

_EN_PAD_CHEM = (
    "Analytical chemistry determines quantitative composition across aqueous solutions and solid precipitates. "
    "Spectrophotometry is an analytical method that measures light absorbance across narrow wavelengths. "
    "Titration is a volumetric technique that determines molar concentration using a standard reagent. "
    "Technicians calibrate balances before recording molar absorbance."
)
_EN_PAD_LAW = (
    "Civil courts evaluate pleadings, documentary evidence, and witness testimony before issuing orders. "
    "Jurisdiction is the official authority of a tribunal to hear disputes and issue binding judgments. "
    "Discovery is a pretrial procedure that compels parties to exchange relevant documents and testimony. "
    "Statutes and judicial opinions together shape how tribunals resolve commercial disputes."
)
_EN_PAD_COOK = (
    "Culinary technique depends on controlling heat transfer, moisture evaporation, and seasoning balance. "
    "Braising is a cooking method that browns ingredients first and simmers them slowly in covered liquid. "
    "Emulsification is a culinary process that binds immiscible liquids into a stable smooth mixture. "
    "Professional kitchens calibrate oven thermometers before baking pastries or roasting meat."
)
_EN_PAD_NET = (
    "Computer networks rely on layered protocols to move datagrams reliably across physical links. "
    "Encapsulation is a protocol mechanism that wraps payload data inside successive layer headers. "
    "Congestion control is a transport mechanism that regulates packet transmission rates across busy links. "
    "Network engineers inspect traffic logs when diagnosing latency spikes across routers."
)
_VI_PAD_CHEM = (
    "Hóa học phân tích xác định thành phần và nồng độ các chất trong dung dịch chuẩn. "
    "Chuẩn độ là phương pháp xác định nồng độ dung dịch dựa trên phản ứng hóa học hoàn toàn. "
    "Quang phổ hấp thụ là kỹ thuật đo cường độ ánh sáng truyền qua mẫu dung dịch chuẩn. "
    "Kỹ thuật viên kiểm tra độ tinh khiết của hóa chất trước khi thử nghiệm."
)
_VI_PAD_LAW = (
    "Pháp luật dân sự điều chỉnh các quan hệ tài sản và nhân thân trên cơ sở bình đẳng. "
    "Thẩm quyền xét xử là phạm vi quyền hạn giải quyết tranh chấp của tòa án theo luật định. "
    "Hợp đồng dân sự là sự thỏa thuận giữa các bên về việc xác lập quyền và nghĩa vụ pháp lý. "
    "Mỗi bản án có hiệu lực đều phải nêu rõ căn cứ pháp lý và quyền kháng cáo."
)
_VI_PAD_COOK = (
    "Nghệ thuật ẩm thực chú trọng kiểm soát truyền nhiệt, độ ẩm và thời gian ủ gia vị. "
    "Nhiệt kế thực phẩm là dụng cụ đo nhiệt độ tâm của khối thịt khi nướng trong lò. "
    "Cô đặc nước sốt là kỹ thuật đun sôi nhẹ để bay hơi nước và tăng hương vị đậm đà. "
    "Đầu bếp kiểm tra độ chín đồng đều khi chế biến."
)
_VI_PAD_NET = (
    "Mạng máy tính truyền tải dữ liệu qua nhiều tầng giao thức từ tầng vật lý đến tầng ứng dụng. "
    "Bộ định tuyến là thiết bị chuyển tiếp gói tin giữa các mạng con dựa vào bảng định tuyến hiện hành. "
    "Tường lửa là hệ thống bảo mật kiểm soát lưu lượng mạng theo các quy tắc xác định trước. "
    "Quản trị viên theo dõi lưu lượng truyền dẫn để phát hiện điểm nghẽn kịp thời."
)


def _qs_for_term(kq, term):
    t = term.lower()
    return [q for q in kq if t in q["dap_an"].lower() or t in q["hoi"].lower()]


def _cau_dk(kq, term=None):
    res = [q for q in kq if q["dang"].startswith("điền khuyết")]
    if term is None:
        return res
    t = term.lower()
    return [q for q in res if t in q["dap_an"].lower()]


# --- Rule 1: Variable names, code identifiers, and example/formula-only names are no terms ---
@pytest.mark.parametrize("doc,bad_term", [
    (
        f"{_VI_PAD_NET}\n\n"
        "TCk là chi phí băng thông tăng thêm của liên kết k trong mạng trục.",
        "tck",
    ),
    (
        f"{_EN_PAD_CHEM}\n\n"
        "RPi is the partial reaction pressure of component i inside the glass reactor.",
        "rpi",
    ),
    (
        f"{_EN_PAD_NET}\n\n"
        "class PacketFilter(BaseHandler):\n"
        "    def inspect(self, frame): return frame\n"
        "PacketFilter is a subclass that has the same behavior as BaseHandler, except for one method.",
        "packetfilter",
    ),
    (
        f"{_EN_PAD_COOK}\n\n"
        "Baking duration uses a numeric counter in the timer module.\n"
        "**timer_sec** is an integer counter storing remaining oven seconds during preheating.\n"
        "timer_sec: 45",
        "sec",
    ),
    (
        f"{_EN_PAD_LAW}\n\n"
        "# Example: Harborline Shipping\n"
        "Harborline Shipping is a coastal carrier that operates refrigerated barges under charter.",
        "harborline shipping",
    ),
    (
        f"{_VI_PAD_COOK}\n\n"
        "# Ví dụ: Bếp trưởng Minh\n"
        "Bếp trưởng Minh là đầu bếp sử dụng nồi gang tráng men để hầm xương ở lửa nhỏ.",
        "bếp trưởng minh",
    ),
])
def test_rule1_rejects_variables_code_and_example_names(doc, bad_term):
    kq, _ = sinh_tai_lieu(doc)
    assert not _qs_for_term(kq, bad_term), f"Expected no question for {bad_term!r}, got: {_qs_for_term(kq, bad_term)}"


@pytest.mark.parametrize("doc,good_term", [
    (
        f"{_EN_PAD_CHEM}\n\n"
        "Stoichiometry is the quantitative relationship between reactants and products in a balanced chemical equation.",
        "stoichiometry",
    ),
    (
        f"{_VI_PAD_COOK}\n\n"
        "Nhũ tương hóa là quá trình phân tán hai chất lỏng không hòa tan vào nhau nhờ chất ổn định.",
        "nhũ tương hóa",
    ),
    (
        f"{_EN_PAD_NET}\n\n"
        "A firewall is a network security system that filters inbound packets according to explicit rules.",
        "firewall",
    ),
    (
        f"{_VI_PAD_LAW}\n\n"
        "Án phí là khoản tiền mà đương sự phải nộp khi yêu cầu tòa án giải quyết vụ án dân sự.",
        "án phí",
    ),
])
def test_rule1_keeps_real_terms(doc, good_term):
    kq, _ = sinh_tai_lieu(doc)
    assert _qs_for_term(kq, good_term), f"Lost valid question for {good_term!r}: {kq}"


# --- Rule 2: Distractors (same abbr, parent/child, listed beside, same meaning) ---
def test_rule2_drops_shared_abbreviation_distractor():
    doc = (
        f"{_EN_PAD_NET}\n\n"
        "**Dynamic Host Configuration Protocol** (DHCP) is a network management protocol that assigns addresses automatically. "
        "**Dynamic Host Control Profile** (DHCP) is a legacy policy template that stores static lease timers. "
        "**Border Gateway Protocol** (BGP) is an interdomain routing protocol that exchanges reachability updates. "
        "**Address Resolution Protocol** (ARP) is a link protocol that maps network addresses to hardware addresses."
    )
    kq, _ = sinh_tai_lieu(doc)
    qs = [q for q in kq if q["dap_an"].lower() == "dynamic host configuration protocol"]
    assert qs
    for q in qs:
        assert "Dynamic Host Control Profile" not in q["chon"], f"Shared-abbr distractor kept: {q}"


def test_rule2_drops_parent_child_distractors():
    doc_en = (
        f"{_EN_PAD_CHEM}\n\n"
        "**Hydrocarbon** is an organic compound composed exclusively of carbon and hydrogen atoms. "
        "Hydrocarbon chains store chemical energy. Hydrocarbon fuels burn cleanly. Hydrocarbon isomers vary in boiling point. "
        "**Alkane** is a type of hydrocarbon containing only single covalent bonds between carbons. "
        "Alkanes remain saturated. Alkanes resist addition reactions. "
        "**Alkene** is a type of hydrocarbon containing at least one carbon double bond. "
        "Alkenes undergo polymerization. Alkenes decolorize bromine water."
    )
    kq_en, _ = sinh_tai_lieu(doc_en)
    for q in kq_en:
        if q["dap_an"].lower() == "hydrocarbon":
            chon_l = [c.lower() for c in q["chon"]]
            assert "alkane" not in chon_l and "alkene" not in chon_l, f"Child distractor kept for parent: {q}"
        if q["dap_an"].lower() in ("alkane", "alkene"):
            chon_l = [c.lower() for c in q["chon"]]
            assert "hydrocarbon" not in chon_l, f"Parent distractor kept for child: {q}"

    doc_vi = (
        f"{_VI_PAD_LAW}\n\n"
        "Tài sản bao gồm vật, tiền, giấy tờ có giá và quyền tài sản theo quy định dân sự. "
        "**Thị trường tài sản** là nơi trao đổi mọi loại tài sản hợp pháp giữa các chủ thể. "
        "**Thị trường giấy tờ có giá** là nơi mua bán trái phiếu và cổ phiếu dài hạn. "
        "**Chế tài dân sự** là biện pháp pháp lý buộc chủ thể vi phạm bồi thường thiệt hại. "
        "Ở các nước phát triển, giao dịch bảo đảm chiếm tỷ trọng áp đảo trên các thị trường tài sản hiện đại. "
        "Thị trường tài sản hoạt động dưới sự giám sát chặt chẽ của cơ quan nhà nước. "
        "Thị trường tài sản bảo vệ quyền sở hữu cho mọi nhà đầu tư tham gia."
    )
    kq_vi, _ = sinh_tai_lieu(doc_vi)
    for q in _cau_dk(kq_vi, "thị trường tài sản"):
        chon_l = [c.lower() for c in q["chon"]]
        assert "thị trường giấy tờ có giá" not in chon_l, f"Child market distractor kept: {q}"


def test_rule2_drops_listed_beside_and_synonym_distractors():
    doc_listed = (
        f"{_EN_PAD_COOK}\n\n"
        "**Convection oven** is an enclosed oven that circulates hot air evenly around baking sheets. "
        "Convection ovens bake pastries. Convection ovens regulate heat. "
        "**Salamander broiler** is an overhead grill that delivers intense radiant heat from upper burners. "
        "**Induction cooktop** is a flat stove that heats ferromagnetic pans using oscillating magnetic fields. "
        "**Combi steamer** is a kitchen appliance combining dry convection heat with injected steam. "
        "Commercial kitchens maintain convection ovens, salamander broilers, and induction cooktops at steady temperatures. "
        "Bakers prefer convection ovens for uniform browning across multi-rack pastry batches."
    )
    kq_l, _ = sinh_tai_lieu(doc_listed)
    for q in _cau_dk(kq_l, "convection oven"):
        chon_l = [c.lower() for c in q["chon"]]
        assert "salamander broiler" not in chon_l and "induction cooktop" not in chon_l, f"Listed-beside distractor kept: {q}"

    doc_syn = (
        f"{_VI_PAD_LAW}\n\n"
        "**Hợp đồng vô hiệu**, còn gọi là **giao dịch dân sự vô hiệu**, là thỏa thuận không làm phát sinh quyền và nghĩa vụ pháp lý. "
        "Hợp đồng vô hiệu không ràng buộc các bên. Giao dịch dân sự vô hiệu phải hoàn trả tài sản đã nhận. "
        "Giao dịch dân sự vô hiệu là thỏa thuận trái quy định pháp luật không có hiệu lực thi hành. "
        "**Chế tài hành chính** là biện pháp xử lý áp dụng đối với hành vi vi phạm hành chính. "
        "**Nghĩa vụ liên đới** là nghĩa vụ mà nhiều người cùng phải thực hiện toàn bộ cho bên có quyền."
    )
    kq_s, _ = sinh_tai_lieu(doc_syn)
    for q in kq_s:
        if q["dap_an"].lower() == "hợp đồng vô hiệu":
            assert all("giao dịch dân sự vô hiệu" not in c.lower() for c in q["chon"]), f"Synonym distractor kept: {q}"

    doc_plural = (
        f"{_EN_PAD_CHEM}\n\n"
        "**Specific heat capacities of water** are thermal constants indicating how much heat raises one gram by one degree. "
        "**Specific heat capacity of water** is a physical property stabilizing coastal temperatures. "
        "**Specific heat** is the thermal energy required per unit mass. "
        "**Molar enthalpy** is the heat change measured at constant pressure."
    )
    kq_p, _ = sinh_tai_lieu(doc_plural)
    for q in kq_p:
        if "specific heat" in q["dap_an"].lower():
            others = [c.lower() for c in q["chon"] if c.lower() != q["dap_an"].lower()]
            assert not any("specific heat" in o for o in others), f"Same-meaning/parent distractor kept: {q}"


@pytest.mark.parametrize("doc,term", [
    (
        f"{_EN_PAD_NET}\n\n"
        "**Packet switching** is a routing method that divides data into independent blocks sent across shared links. "
        "**Circuit switching** is a communication method that reserves a dedicated path for an entire session. "
        "**Frame relay** is a legacy protocol that encapsulates variable frames over wide links. "
        "**Token passing** is an arbitration scheme that circulates permission frames around a ring.",
        "packet switching",
    ),
    (
        f"{_VI_PAD_COOK}\n\n"
        "**Áp chảo** là kỹ thuật làm chín nhanh thực phẩm trên mặt chảo nóng với ít dầu. "
        "**Hấp cách thủy** là phương pháp làm chín thực phẩm bằng hơi nước sôi gián tiếp. "
        "**Nướng đối lưu** là kỹ thuật truyền nhiệt bằng dòng khí nóng tuần hoàn trong lò. "
        "**Kho tộ** là cách nấu chậm thực phẩm trong nồi đất với nước sốt đậm đặc.",
        "áp chảo",
    ),
    (
        f"{_EN_PAD_LAW}\n\n"
        "**Arbitration** is a private dispute process where neutral experts issue binding awards. "
        "**Mediation** is a facilitated negotiation where a mediator helps parties reach voluntary settlement. "
        "**Litigation** is a formal courtroom proceeding adjudicated by a public judge. "
        "**Deposition** is sworn out-of-court testimony recorded prior to trial.",
        "arbitration",
    ),
])
def test_rule2_keeps_four_valid_mcq_choices_for_distinct_concepts(doc, term):
    kq, _ = sinh_tai_lieu(doc)
    mcqs = [q for q in kq if q["dap_an"].lower() == term and q["dang"] == "định nghĩa"]
    assert mcqs and len(mcqs[0]["chon"]) == 4, f"Expected 4-choice MCQ for {term!r}, got: {kq}"


# --- Rule 3: Lists complete, same kind, no cut at and/và, no open bracket/preposition, no underscores ---
@pytest.mark.parametrize("doc", [
    (
        f"{_EN_PAD_LAW}\n\n"
        "**Maritime insurance** is a contract covering oceanic vessel losses. "
        "Maritime insurance includes hull damage, cargo loss, and freight moving into and out of ports."
    ),
    (
        f"{_EN_PAD_CHEM}\n\n"
        "**Titration equipment** is laboratory apparatus for volumetric assays.\n"
        "Titration equipment:\n"
        "glass burettes\n"
        "volumetric pipettes (graduated\n"
        "analytical flasks"
    ),
    (
        f"{_EN_PAD_NET}\n\n"
        "**Packet header** is metadata prepended to transport frames.\n"
        "Packet header:\n"
        "src_port: first\n"
        "dst_port: second\n"
        "seq_num: third\n"
        "ack_num: fourth"
    ),
    (
        f"{_VI_PAD_COOK}\n\n"
        "**Nước dùng truyền thống** là phần nước cốt ninh từ xương động vật. "
        "Nước dùng truyền thống gồm xương ống, thảo quả, và gia vị ninh kỹ trong nồi và chảo."
    ),
])
def test_rule3_rejects_broken_or_code_lists(doc):
    kq, _ = sinh_tai_lieu(doc)
    lists = [q for q in kq if q["dang"] == "liệt kê"]
    assert not lists, f"Unexpected broken/code list question: {lists}"


@pytest.mark.parametrize("doc,expected_items", [
    (
        f"{_EN_PAD_COOK}\n\n"
        "**Mirepoix** is an aromatic vegetable base used in stocks and sauces. "
        "Classic mirepoix consists of diced onions, fresh carrots, and green celery.",
        {"diced onions", "fresh carrots", "green celery"},
    ),
    (
        f"{_EN_PAD_NET}\n\n"
        "**Transport header** is a binary control block prepended to segment payloads. "
        "The transport header includes source port, destination port, sequence number, and header checksum.",
        {"source port", "destination port", "sequence number", "header checksum"},
    ),
    (
        f"{_VI_PAD_CHEM}\n\n"
        "**Phân loại dung dịch** là cách chia hỗn hợp đồng nhất theo mức độ hòa tan chất tan. "
        "Phân loại dung dịch gồm dung dịch bão hòa, dung dịch chưa bão hòa và dung dịch quá bão hòa.",
        {"dung dịch bão hòa", "dung dịch chưa bão hòa", "dung dịch quá bão hòa"},
    ),
])
def test_rule3_keeps_complete_parallel_lists(doc, expected_items):
    kq, _ = sinh_tai_lieu(doc)
    lists = [q for q in kq if q["dang"] == "liệt kê"]
    assert lists, f"Lost valid list question: {kq}"
    got = {x.strip().lower() for x in lists[0]["dap_an"].split(";")}
    assert got == expected_items, f"Expected {expected_items}, got {got}"


# --- Rule 4: Teacher notes, learning objectives, and imperative exercises make no question ---
@pytest.mark.parametrize("doc,frag", [
    (
        f"{_EN_PAD_CHEM}\n\n"
        "**Redox titration** is an analytical procedure measuring electron transfer across aqueous solutions. "
        "Students will balance **redox titration** equations across acidic permanganate solutions during advanced laboratory practicums.",
        "Students will balance",
    ),
    (
        f"{_EN_PAD_CHEM}\n\n"
        "**Acid Titration activity** is an application of Learning Objectives 2.4 and 2.5 because students are evaluating molar stoichiometry.",
        "Learning Objectives",
    ),
    (
        f"{_EN_PAD_NET}\n\n"
        "**Static routing** is a deterministic forwarding configuration using fixed gateway tables. "
        "Verify **static routing** tables across perimeter border routers after reconfiguring autonomous subnet interfaces.",
        "Verify static routing",
    ),
    (
        f"{_VI_PAD_LAW}\n\n"
        "**Hợp đồng thương mại** là thỏa thuận kinh doanh giữa các thương nhân nhằm sinh lợi. "
        "Sinh viên sẽ phân tích điều kiện hiệu lực của hợp đồng thương mại quốc tế trong bài kiểm tra cuối kỳ.",
        "Sinh viên sẽ phân tích",
    ),
    (
        f"{_VI_PAD_COOK}\n\n"
        "**Thực đơn công nghiệp** là bảng kế hoạch khẩu phần ăn cho bếp tập thể. "
        "Thiết kế thực đơn công nghiệp cân bằng vi chất dinh dưỡng cho bếp ăn tập thể quy mô lớn.",
        "Thiết kế thực đơn",
    ),
])
def test_rule4_rejects_objectives_and_exercises(doc, frag):
    kq, _ = sinh_tai_lieu(doc)
    leaked = [q for q in kq if frag.lower() in q["nguon"].lower()]
    assert not leaked, f"Objective/exercise leaked question: {leaked}"


@pytest.mark.parametrize("doc,term", [
    (
        f"{_EN_PAD_NET}\n\n"
        "**Static routing** is a deterministic forwarding configuration using fixed gateway tables. "
        "Static routing forwards subnet traffic along manually configured gateway paths across local routers.",
        "static routing",
    ),
    (
        f"{_EN_PAD_CHEM}\n\n"
        "**Solvent selection** is an experimental choice based on reagent polarity and boiling point. "
        "Solvent selection affects yield. Solvent selection determines purity. "
        "Design principles govern how chemists apply solvent selection for organic synthesis.",
        "solvent selection",
    ),
    (
        f"{_VI_PAD_COOK}\n\n"
        "**Đông tụ protein** là hiện tượng biến tính làm đặc cấu trúc thực phẩm khi gặp axit hoặc nhiệt. "
        "Đông tụ protein xảy ra khi đun nóng sữa. Đông tụ protein phụ thuộc độ pH. "
        "Tính axit của nước cốt chanh gây đông tụ protein sữa trong quá trình làm phô mai tươi.",
        "đông tụ protein",
    ),
])
def test_rule4_keeps_declarative_sentences_with_similar_openers(doc, term):
    kq, _ = sinh_tai_lieu(doc)
    assert _qs_for_term(kq, term), f"Lost valid declarative question for {term!r}: {kq}"


# --- Rule 5: Closed complete lists keep gap; open lists of examples do not ---
@pytest.mark.parametrize("doc,term,frag", [
    (
        f"{_VI_PAD_LAW}\n\n"
        "**Văn bản sửa đổi** là quyết định tố tụng điều chỉnh sai sót trong bản án trước đó. "
        "Bản án phúc thẩm được ban hành bằng hình thức quyết định, bản án hoặc văn bản sửa đổi.",
        "văn bản sửa đổi",
        "hình thức",
    ),
    (
        f"{_EN_PAD_NET}\n\n"
        "**Datagram** is a self-contained packet carrying source and destination fields across routers. "
        "Encrypted payload traverses backbone routers in the form of Ethernet frames, TCP segments, or datagrams.",
        "datagram",
        "in the form of",
    ),
    (
        f"{_EN_PAD_CHEM}\n\n"
        "**Cathode** is the electrochemical electrode where reduction reactions occur during discharge. "
        "Every voltaic galvanic cell consists of an oxidizing anode and a reducing cathode.",
        "cathode",
        "consists of",
    ),
])
def test_rule5_keeps_gap_in_closed_complete_list(doc, term, frag):
    kq, _ = sinh_tai_lieu(doc)
    hits = [q for q in _cau_dk(kq, term) if frag.lower() in q["nguon"].lower()]
    assert hits, f"Expected fill-in gap inside closed list for {term!r}, got: {kq}"


@pytest.mark.parametrize("doc,bad_term", [
    (
        f"{_EN_PAD_COOK}\n\n"
        "**Lemongrass** is a fragrant tropical stalk adding bright citrus aroma to Southeast Asian broths. "
        "Lemongrass stalks are bruised before simmering. Lemongrass infuses coconut soups cleanly. "
        "Culinary aromatics, such as shallots, lemongrass, and galangal, infuse savory broths with delicate fragrance.",
        "lemongrass",
    ),
    (
        f"{_EN_PAD_CHEM}\n\n"
        "**Bromine** is a halogen element existing as a reddish-brown liquid at room temperature. "
        "Bromine forms bromide salts with alkali metals. Bromine reacts rapidly with alkenes. "
        "Reactive halogens, including chlorine, bromine, and iodine, readily accept one valence electron.",
        "bromine",
    ),
    (
        f"{_VI_PAD_NET}\n\n"
        "**Giao thức SMTP** là chuẩn truyền thư điện tử giữa các máy chủ thư trên mạng. "
        "Giao thức SMTP hoạt động trên cổng chuẩn. Giao thức SMTP dùng lệnh văn bản thuần. "
        "Các giao thức ứng dụng như HTTP, giao thức SMTP và DNS chạy trên tầng vận chuyển.",
        "giao thức smtp",
    ),
])
def test_rule5_rejects_gap_in_open_example_list(doc, bad_term):
    kq, _ = sinh_tai_lieu(doc)
    bad = [q for q in _cau_dk(kq, bad_term) if "such as" in q["nguon"].lower() or "including" in q["nguon"].lower() or "như " in q["nguon"].lower()]
    assert not bad, f"Unexpected fill-in gap inside open example list for {bad_term!r}: {bad}"


# --- Rule 6: One-word class noun after these/of/high/decreased makes no typed question ---
@pytest.mark.parametrize("doc,bad_term,frag", [
    (
        f"{_EN_PAD_CHEM}\n\n"
        "Copper catalysts and platinum catalysts lower activation energy inside industrial reactors. "
        "Catalysts speed reactions. Catalysts remain unchanged. Catalysts bind reactants. Catalysts lower barriers. "
        "Transition metals act as specialized chemical catalysts in industrial synthesis. "
        "These catalysts accelerate catalytic hydrogenation reactions across porous nickel beds.",
        "catalyst",
        "These",
    ),
    (
        f"{_EN_PAD_COOK}\n\n"
        "Saturated droplets and unsaturated droplets behave differently during prolonged chilling. "
        "Droplets scatter light. Droplets coalesce slowly. Droplets carry flavor. Droplets trap aroma. "
        "Each whisked emulsion suspends billions of droplets of triglycerides across the mayonnaise.",
        "droplet",
        "billions of",
    ),
    (
        f"{_EN_PAD_NET}\n\n"
        "Optical links sustain high throughput and lower throughput depending on queue depth. "
        "Throughput measures payload delivery. Throughput limits streaming. Throughput fluctuates under load. "
        "The congested backbone exhibits a decreased throughput during peak multicast bursts.",
        "throughput",
        "decreased",
    ),
    (
        f"{_VI_PAD_CHEM}\n\n"
        "Dung môi phân cực và dung môi hữu cơ hòa tan nhiều chất rắn khác nhau. "
        "Dung môi bay hơi nhanh. Dung môi dễ cháy. Dung môi có độ tinh khiết cao. Dung môi hòa tan muối. "
        "Các dung môi dễ bay hơi nhanh ở nhiệt độ phòng khi mở nắp bình chưng cất.",
        "dung môi",
        "Các",
    ),
])
def test_rule6_rejects_typed_question_for_class_noun(doc, bad_term, frag):
    kq, _ = sinh_tai_lieu(doc)
    typed_bad = [
        q for q in kq
        if q["dang"] == "điền khuyết, tự gõ"
        and q["dap_an"].lower() == bad_term
        and frag.lower() in q["nguon"].lower()
    ]
    assert not typed_bad, f"Unexpected typed question for class noun {bad_term!r}: {typed_bad}"


@pytest.mark.parametrize("doc,good_term", [
    (
        f"{_EN_PAD_CHEM}\n\n"
        "Saponification breaks ester bonds. Saponification yields glycerol. Saponification forms soap. "
        "Saponification requires alkali. "
        "Alkaline hydrolysis drives the process of saponification when triglycerides react with hydroxide.",
        "saponification",
    ),
    (
        f"{_EN_PAD_LAW}\n\n"
        "A **subpoena** is a judicial writ compelling witness testimony and document production. "
        "Federal prosecutors issued a subpoena requiring recalcitrant executives to surrender encrypted financial ledgers.",
        "subpoena",
    ),
    (
        f"{_VI_PAD_COOK}\n\n"
        "**Gluten** là mạng lưới protein đàn hồi hình thành khi nhào bột mì với nước. "
        "Khi nhào bột mì kỹ, gluten giữ bọt khí cacbonic giúp bánh nở xốp trong lò nướng.",
        "gluten",
    ),
])
def test_rule6_keeps_typed_question_for_specific_one_word_term(doc, good_term):
    kq, _ = sinh_tai_lieu(doc)
    assert _cau_dk(kq, good_term), f"Lost valid typed question for {good_term!r}: {kq}"
