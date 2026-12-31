"""Tests for question-generation rule group 3: vague fill-in questions and generic answers."""
import pytest
from backend.qgen import sinh_tai_lieu

_VI_PAD_CHEM = (
    "Hóa học phân tích xác định thành phần và nồng độ các chất trong dung dịch chuẩn. "
    "Quang phổ kế là thiết bị đo cường độ ánh sáng hấp thụ qua mẫu dung dịch trong phòng thí nghiệm. "
    "Kỹ thuật viên sử dụng quang phổ kế để kiểm tra độ tinh khiết của hóa chất trước khi phân tích. "
    "Mỗi quang phổ kế đều được kiểm định định kỳ nhằm đảm bảo độ nhạy của quang phổ kế luôn ổn định."
)
_VI_PAD_LAW = (
    "Pháp luật tố tụng dân sự quy định trình tự giải quyết tranh chấp tại tòa án nhân dân. "
    "Thẩm quyền xét xử là phạm vi quyền hạn theo lãnh thổ và cấp tòa án do luật định. "
    "Tòa án xem xét thẩm quyền xét xử trước khi thụ lý đơn khởi kiện của nguyên đơn. "
    "Quy định về thẩm quyền xét xử giúp phân định rõ trách nhiệm khi thẩm quyền xét xử phát sinh tranh chấp."
)
_VI_PAD_COOK = (
    "Nghệ thuật ẩm thực chú trọng kiểm soát truyền nhiệt, độ ẩm và thời gian ủ gia vị. "
    "Nhiệt kế thực phẩm là dụng cụ đo nhiệt độ tâm của khối thịt khi nướng trong lò. "
    "Đầu bếp sử dụng nhiệt kế thực phẩm để kiểm tra độ chín bên trong mà không làm mất nước ngọt. "
    "Nhờ nhiệt kế thực phẩm, nhà bếp kiểm soát an toàn vệ sinh khi dùng nhiệt kế thực phẩm hàng ngày."
)
_VI_PAD_NET = (
    "Mạng máy tính truyền tải dữ liệu qua nhiều tầng giao thức từ vật lý đến ứng dụng. "
    "Bộ định tuyến là thiết bị chuyển tiếp gói tin giữa các mạng con dựa vào bảng định tuyến. "
    "Quản trị viên cấu hình bộ định tuyến để tối ưu đường đi và ngăn vòng lặp định tuyến. "
    "Mỗi bộ định tuyến lưu giữ trạng thái liên kết khi bộ định tuyến trao đổi thông tin định kỳ."
)
_EN_PAD_CHEM = (
    "Analytical chemistry determines the composition and concentration of substances in laboratory samples. "
    "A spectrophotometer is an optical instrument that measures light absorbance across specific wavelengths. "
    "Technicians calibrate the spectrophotometer with blank cuvettes before analyzing molar solutions. "
    "Every spectrophotometer records transmittance curves, and the spectrophotometer stores baseline spectra."
)
_EN_PAD_LAW = (
    "Civil procedure governs how courts evaluate pleadings, motions, and documentary evidence at trial. "
    "Jurisdiction is the official authority of a tribunal to hear disputes and issue binding judgments. "
    "Counsel verify jurisdiction before filing complaints in federal or state courts. "
    "Appellate panels review jurisdiction whenever parties challenge jurisdiction on procedural grounds."
)
_EN_PAD_COOK = (
    "Culinary technique relies on controlling heat transfer, moisture evaporation, and aromatic infusion. "
    "A thermometer is a calibrated probe that measures internal food temperature during roasting. "
    "Bakers insert a thermometer into loaves to verify crumb doneness before cooling. "
    "Using a reliable thermometer prevents overcooking, and the thermometer ensures food safety."
)
_EN_PAD_NET = (
    "Computer networks rely on layered protocols to route datagrams across interconnected links. "
    "A datagram is a self-contained packet carrying source and destination addresses across networks. "
    "Gateways forward each datagram across autonomous paths while monitoring link congestion. "
    "Routers inspect the datagram header before queuing the datagram on outbound interfaces."
)


def _cau_dk(kq, tu_khoa=None):
    res = [q for q in kq if q["dang"].startswith("điền khuyết")]
    if tu_khoa is None:
        return res
    tu = tu_khoa.lower()
    return [q for q in res if tu in q["dap_an"].lower()]


def _cau_tu_nguon(kq, frag):
    f = frag.strip(" .").lower()
    return [q for q in kq if q["dang"].startswith("điền khuyết") and f in q["nguon"].lower()]


# --- Rule 1: No verbs as an answer ---
@pytest.mark.parametrize("doc,verb", [
    (
        f"{_EN_PAD_NET}\n\n"
        "Ciphertext protects messages when endpoints encrypt payloads. "
        "Gateways encrypt tunnels, proxies encrypt traffic, and clients encrypt sessions. "
        "A cryptographic firewall can encrypt all outbound datagrams before crossing untrusted fiber links.",
        "encrypt",
    ),
    (
        f"{_EN_PAD_CHEM}\n\n"
        "Titration measures acidity while reagents neutralize solutions. "
        "Buffers neutralize acids, bases neutralize protons, and indicators neutralize drift. "
        "Titration stops with the reagent that neutralizes every alkaline analyte rapidly inside the flask.",
        "neutralize",
    ),
    (
        f"{_EN_PAD_LAW}\n\n"
        "Panels adjudicated disputes, courts adjudicated motions, boards adjudicated claims, and tribunals adjudicated appeals. "
        "Every interlocutory bankruptcy motion is adjudicated before appellate panels enter final judgment.",
        "adjudicated",
    ),
    (
        f"{_VI_PAD_CHEM}\n\n"
        "Kỹ thuật viên hiệu chuẩn cân, máy đo hiệu chuẩn cảm biến, quy trình hiệu chuẩn lặp lại, kỹ sư hiệu chuẩn pH. "
        "Mỗi sáng kỹ thuật viên phải hiệu chuẩn với dung dịch đệm pH tinh khiết trong bình thủy tinh.",
        "hiệu chuẩn",
    ),
    (
        f"{_VI_PAD_NET}\n\n"
        "Tường lửa kiểm soát lưu lượng khi hệ thống mã hóa gói tin. "
        "Máy chủ mã hóa phiên, cổng mạng mã hóa kênh, thiết bị mã hóa khóa. "
        "Cổng kết nối đã mã hóa toàn bộ lưu lượng truyền qua đường trục.",
        "mã hóa",
    ),
    (
        f"{_VI_PAD_LAW}\n\n"
        "Kiểm sát viên thẩm vấn nhân chứng, thẩm phán thẩm vấn bị cáo, hội đồng thẩm vấn đương sự, luật sư thẩm vấn chuyên gia. "
        "Tại phiên tòa sơ thẩm, thẩm phán sẽ thẩm vấn các nhân chứng theo đúng trình tự tố tụng.",
        "thẩm vấn",
    ),
])
def test_rule1_rejects_verbs_as_answer(doc, verb):
    kq, _ = sinh_tai_lieu(doc)
    assert not _cau_dk(kq, verb), f"Unexpected verb fill-in answer {verb!r}: {kq}"


@pytest.mark.parametrize("doc,noun", [
    (
        f"{_EN_PAD_NET}\n\n"
        "Encryption protects confidential payloads from eavesdropping on public channels. "
        "Hardware chips accelerate encryption, TLS enforces encryption, and tunnels apply encryption. "
        "Symmetric encryption scrambles outbound payloads using shared cryptographic keys across untrusted links.",
        "encryption",
    ),
    (
        f"{_EN_PAD_CHEM}\n\n"
        "Phenolphthalein changes color when alkaline titration reaches equivalence inside glass flasks. "
        "Phenolphthalein marks endpoints, phenolphthalein detects bases, and chemists store phenolphthalein. "
        "Chemists add three drops of phenolphthalein into the Erlenmeyer flask before titration.",
        "phenolphthalein",
    ),
    (
        f"{_VI_PAD_LAW}\n\n"
        "Án lệ bổ sung quy phạm, án lệ thống nhất xét xử, án lệ bảo đảm công bằng, án lệ được công bố. "
        "Trong xét xử phúc thẩm, thẩm phán áp dụng án lệ để giải quyết tranh chấp hợp đồng phức tạp.",
        "án lệ",
    ),
    (
        f"{_VI_PAD_COOK}\n\n"
        "Phản ứng Maillard tạo màu nâu, phản ứng Maillard sinh mùi thơm, phản ứng Maillard cần nhiệt cao, phản ứng Maillard xảy ra nhanh. "
        "Đầu bếp làm khô bề mặt bít tết để tạo phản ứng Maillard trên chảo gang nóng.",
        "phản ứng maillard",
    ),
])
def test_rule1_keeps_specific_nouns(doc, noun):
    kq, _ = sinh_tai_lieu(doc)
    assert _cau_dk(kq, noun), f"Lost valid noun fill-in answer {noun!r}: {kq}"


# --- Rule 2: Typed fill-in specificity, rare words left, and other terms fitting ---
@pytest.mark.parametrize("doc,frag", [
    (
        f"{_EN_PAD_CHEM}\n\n"
        "# Catalysts\n\n"
        "Catalysts accelerate reactions, catalysts lower barriers, catalysts remain unchanged, and catalysts speed equilibrium. "
        "Catalysts can be acidic (not alkaline), or produce acidic residues.",
        "Catalysts can be acidic",
    ),
    (
        f"{_EN_PAD_CHEM}\n\n"
        "Solvents dissolve solutes in flasks. Solvents evaporate cleanly. Solvents vary in polarity. Solvents dilute buffers. "
        "Reagents dissolve quickly, reagents oxidize metals, reagents precipitate salts, and reagents mix evenly. "
        "The acidic reagent reacts immediately when transferred into another solvent inside the porcelain crucible.",
        "transferred into another solvent",
    ),
    (
        f"{_EN_PAD_COOK}\n\n"
        "# Dry heat method\n\n"
        "Dry heat method browns steaks. Dry heat method crisps skin. Dry heat method seals juices. Dry heat method roasts poultry. "
        "In attempting to master a system of dry heat method with speed and delicacy, culinary apprentices face tricky timing.",
        "system of dry heat method",
    ),
    (
        f"{_VI_PAD_NET}\n\n"
        "Kho dữ liệu chứa các máy chủ đã được kiểm tra và cập nhật tự động. "
        "Máy chủ truyền dữ liệu, máy chủ mở kết nối, máy chủ nhận tín hiệu, máy chủ lọc lưu lượng. "
        "Cổng mạng truyền dữ liệu, cổng mạng mở kết nối, cổng mạng nhận tín hiệu, cổng mạng lọc lưu lượng. "
        "Kho lưu trữ là nơi chứa các cổng mạng đã được kiểm tra và cấu hình tự động trên hệ thống.",
        "nơi chứa các cổng mạng",
    ),
    (
        f"{_VI_PAD_NET}\n\n"
        "Bộ định tuyến xử lý gói tin nhanh, bộ định tuyến tìm đường đi, bộ định tuyến phân tích tiêu đề, "
        "bộ định tuyến lọc lưu lượng, bộ định tuyến kết nối mạng, bộ định tuyến ghi nhật ký, "
        "bộ định tuyến kiểm tra gói tin, bộ định tuyến cân bằng tải. "
        "Kênh định tuyến hỗ trợ tốc độ cao, kênh định tuyến chống nhiễu tốt, kênh định tuyến ổn định, kênh định tuyến mở rộng dễ dàng. "
        "Thiết bị định tuyến tương thích với mạng định tuyến mới và hoạt động tốt với đầu cắm dành cho kênh định tuyến trước đó.",
        "Thiết bị định tuyến tương thích",
    ),
    (
        f"{_VI_PAD_CHEM}\n\n"
        "Dung dịch chứa hợp chất tinh khiết. Hợp chất phản ứng chậm, hợp chất tạo kết tủa, hợp chất đổi màu, hợp chất bay hơi. "
        "Xúc tác bạch kim giúp các hợp chất hoạt động như một chất khử mạnh và kích hoạt quá trình kết tinh.",
        "giúp các hợp chất hoạt động",
    ),
])
def test_rule2_rejects_vague_or_generic_typed_fill_in(doc, frag):
    kq, _ = sinh_tai_lieu(doc)
    bad = [q for q in _cau_tu_nguon(kq, frag) if "tự gõ" in q["dang"]]
    assert not bad, f"Unexpected vague typed fill-in from {frag!r}: {bad}"


@pytest.mark.parametrize("doc,ans", [
    (
        f"{_EN_PAD_CHEM}\n\n"
        "Chromatography separates chemical mixtures by differential partitioning across phases. "
        "Chromatography measures purity, chromatography isolates pigments, and chemists run chromatography. "
        "Mobile solvents carry dissolved analytes through stationary silica columns during chromatography.",
        "chromatography",
    ),
    (
        f"{_EN_PAD_LAW}\n\n"
        "Subpoenas command formal attendance at judicial proceedings across districts. "
        "Courts issue subpoenas, attorneys serve subpoenas, and clerks record subpoenas. "
        "Failure to honor a subpoena in federal bankruptcy proceedings triggers contempt sanctions.",
        "subpoena",
    ),
    (
        f"{_VI_PAD_COOK}\n\n"
        "Nhũ tương kết hợp dầu và giấm. Nhũ tương ổn định sốt, nhũ tương giữ kết cấu, nhũ tương tránh tách dầu. "
        "Lecithin trong lòng đỏ trứng giúp tạo nhũ tương trong nước sốt chanh dầu bền vững.",
        "nhũ tương",
    ),
    (
        f"{_VI_PAD_NET}\n\n"
        "Giao thức TCP tạo phiên, giao thức TCP kiểm soát luồng, giao thức TCP sửa lỗi, giao thức TCP truyền tin cậy. "
        "Ứng dụng mạng sử dụng giao thức TCP để truyền tải dữ liệu đa phương tiện qua cổng dịch vụ.",
        "giao thức tcp",
    ),
])
def test_rule2_keeps_specific_typed_fill_in(doc, ans):
    kq, _ = sinh_tai_lieu(doc)
    assert _cau_dk(kq, ans), f"Lost valid specific fill-in {ans!r}: {kq}"


# --- Rule 3: Several terms in one sentence -> most specific hidden; none if none good enough ---
@pytest.mark.parametrize("doc,frag,expected,forbidden", [
    (
        f"{_EN_PAD_CHEM}\n\n"
        "Substances mix in flasks. Substances react slowly. Substances form solutions. Substances change phase. "
        "Chemists handle substances carefully. "
        "Potassium permanganate (KMnO4) is a strong oxidizer. "
        "In acidimetry, chemists titrate aqueous substances using burettes with potassium permanganate.",
        "In acidimetry",
        "potassium permanganate",
        "substance",
    ),
    (
        f"{_EN_PAD_NET}\n\n"
        "Packets travel across links. Packets carry bytes. Packets reach hosts. Packets enter queues. "
        "Routers queue packets quickly. "
        "BGP manages inter-domain routing. BGP exchanges prefixes. BGP prevents loops. BGP checks paths. "
        "Autonomous border routers exchange reachability prefixes for packets with BGP across links.",
        "Autonomous border routers",
        "bgp",
        "packet",
    ),
    (
        f"{_VI_PAD_LAW}\n\n"
        "Hồ sơ lưu tại tòa. Hồ sơ được sao lục. Hồ sơ nộp đúng hạn. Hồ sơ cần xác thực. Đương sự nộp hồ sơ sớm. "
        "Chế tài (legal sanction) bảo đảm thi hành án. Chế tài răn đe vi phạm. Chế tài có hiệu lực. Chế tài áp dụng rộng. "
        "Hội đồng xét xử sử dụng chế tài cho hồ sơ tranh chấp nhằm bảo đảm án lệ phúc thẩm.",
        "Hội đồng xét xử sử dụng chế tài",
        "chế tài",
        "hồ sơ",
    ),
    (
        f"{_VI_PAD_COOK}\n\n"
        "Gia vị giữ ổn định. Gia vị kiểm soát độ chín. Gia vị quyết định kết cấu. Gia vị ảnh hưởng vị ngon. "
        "Đầu bếp chọn gia vị chính xác. "
        "Sous-vide (low-temperature cooking) giữ nước ngọt. Sous-vide dùng túi chân không. Sous-vide nấu chậm. Sous-vide giữ nhiệt đều. "
        "Đầu bếp dùng nồi gang tráng men nấu chín gia vị ở nhiệt độ thấp theo sous-vide hiện nay.",
        "nồi gang tráng men",
        "sous-vide",
        "gia vị",
    ),
])
def test_rule3_picks_most_specific_term_in_sentence(doc, frag, expected, forbidden):
    kq, _ = sinh_tai_lieu(doc)
    qs = _cau_tu_nguon(kq, frag)
    assert qs, f"Expected a question from {frag!r}, got none"
    assert any(expected in q["dap_an"].lower() for q in qs), f"Expected {expected!r}, got {qs}"
    assert not any(forbidden == q["dap_an"].lower() for q in qs), f"Picked generic term {forbidden!r}: {qs}"


@pytest.mark.parametrize("doc,frag", [
    (
        f"{_EN_PAD_COOK}\n\n"
        "Ingredients combine cleanly. Ingredients add taste. Ingredients vary seasonally. Ingredients cost money. "
        "Utensils heat pots. Utensils save time. Utensils require cleaning. Utensils hold liquids. "
        "Cooks combine ingredients inside utensils when preparing meals.",
        "Cooks combine ingredients",
    ),
    (
        f"{_VI_PAD_LAW}\n\n"
        "Hồ sơ lưu tại tòa. Hồ sơ có hiệu lực. Hồ sơ được ban hành. Hồ sơ nộp đúng hạn. "
        "Văn bản giữ nguyên. Văn bản tiếp nhận đơn. Văn bản giải quyết việc. Văn bản gửi đương sự. "
        "Cán bộ xem xét hồ sơ và văn bản theo quy định.",
        "Cán bộ xem xét hồ sơ",
    ),
    (
        f"{_EN_PAD_NET}\n\n"
        "Clients send messages. Clients check status. Clients open sessions. Clients close ports. "
        "Servers store files. Servers run tasks. Servers log events. Servers track quotas. "
        "Clients can send files when servers run.",
        "Clients can send files",
    ),
])
def test_rule3_drops_sentence_when_no_term_is_good_enough(doc, frag):
    kq, _ = sinh_tai_lieu(doc)
    assert not _cau_tu_nguon(kq, frag), f"Unexpected question when no term is specific enough: {_cau_tu_nguon(kq, frag)}"


# --- Rule 4: Open list of examples or equal things ---
@pytest.mark.parametrize("doc,frag", [
    (
        f"{_EN_PAD_CHEM}\n\n"
        "Molarity measures solute moles. Salinity tracks dissolved ions. Turbidity gauges cloudiness. "
        "Salinity shifts conductivity, salinity affects density, and salinity changes calibration. "
        "Laboratory sensors monitor temperature, salinity, or turbidity levels inside bioreactors.",
        "temperature, salinity, or turbidity",
    ),
    (
        f"{_EN_PAD_COOK}\n\n"
        "Collagen softens slowly. Collagen strengthens tendons. Collagen melts in stock. Collagen yields broth. "
        "Gelatin thickens stocks, gelatin sets aspics, gelatin clarifies broths, and gelatin melts smoothly. "
        "Simmering stock extracts collagen and gelatin from roasted marrow bones.",
        "extracts collagen and gelatin",
    ),
    (
        f"{_EN_PAD_NET}\n\n"
        "Firewalls inspect packets while switches bridge frames and gateways translate protocols. "
        "Firewalls block ports, firewalls enforce rules, and firewalls log alerts. "
        "Enterprise topologies deploy devices including firewalls, switches, and gateways across campuses.",
        "including firewalls, switches, and gateways",
    ),
    (
        f"{_VI_PAD_CHEM}\n\n"
        "Áp suất nén khí, áp suất đẩy piston, áp suất làm sôi lỏng, áp suất tăng tốc độ. "
        "Kỹ thuật viên điều chỉnh nhiệt độ, áp suất hoặc nồng độ trong bình thủy tinh chân không.",
        "nhiệt độ, áp suất hoặc nồng độ",
    ),
    (
        f"{_VI_PAD_COOK}\n\n"
        "Thảo quả tạo mùi ấm. Hoa hồi mang vị ngọt. Quế chi khử mùi tanh. "
        "Hoa hồi thơm nồng, hoa hồi ngâm rượu, hoa hồi ướp thịt, hoa hồi khử mùi. "
        "Nồi nước dùng phở sử dụng thảo quả và hoa hồi trên bếp than hồng.",
        "sử dụng thảo quả và hoa hồi",
    ),
    (
        f"{_VI_PAD_NET}\n\n"
        "Tường lửa lọc gói tin. Bộ chuyển mạch chia VLAN. Bộ định tuyến tìm đường đi. "
        "Bộ chuyển mạch nối trạm, bộ chuyển mạch học địa chỉ, bộ chuyển mạch giảm xung đột, bộ chuyển mạch truyền khung. "
        "Hạ tầng mạng bao gồm tường lửa, bộ chuyển mạch và bộ định tuyến chuyên dụng.",
        "bao gồm tường lửa, bộ chuyển mạch",
    ),
])
def test_rule4_rejects_open_list_item(doc, frag):
    kq, _ = sinh_tai_lieu(doc)
    assert not _cau_tu_nguon(kq, frag), f"Unexpected gap inside open list {frag!r}: {_cau_tu_nguon(kq, frag)}"


@pytest.mark.parametrize("doc,frag,ans", [
    (
        f"{_EN_PAD_CHEM}\n\n"
        "Voltammetry is an electroanalytical technique that measures current as applied potential varies over time. "
        "Voltammetry scans voltage, voltammetry logs peaks, voltammetry tracks kinetics, and voltammetry aids assays. "
        "Anode electrodes and cathode electrodes use voltammetry and amperometry, respectively, in electrochemical cells.",
        "respectively",
        "voltammetry",
    ),
    (
        f"{_EN_PAD_NET}\n\n"
        "BGP peering is an inter-domain routing mechanism that exchanges reachability prefixes across autonomous providers. "
        "Between OSPF and BGP peering, the autonomous protocol exchanges path attributes across backbone providers.",
        "autonomous protocol",
        "bgp peering",
    ),
    (
        f"{_VI_PAD_LAW}\n\n"
        "Trọng tài thương mại là phương thức giải quyết tranh chấp do các bên thỏa thuận lựa chọn ngoài hệ thống tòa án. "
        "Trọng tài thương mại bảo mật thông tin, trọng tài thương mại linh hoạt thủ tục, trọng tài thương mại giữ uy tín. "
        "Giữa hòa giải và trọng tài thương mại được tòa án công nhận hiệu lực cưỡng chế thi hành phán quyết phúc thẩm.",
        "cưỡng chế thi hành",
        "trọng tài thương mại",
    ),
    (
        f"{_EN_PAD_COOK}\n\n"
        "Gelatinization is the irreversible swelling of starch granules when heated in excess water above sixty degrees Celsius. "
        "Gelatinization thickens gravies, gelatinization sets puddings, and gelatinization stabilizes custards. "
        "Sauces use butter and gelatinization, which uniquely swells starch granules in boiling liquid to thicken gravies.",
        "uniquely swells starch",
        "gelatinization",
    ),
])
def test_rule4_keeps_unique_or_contrasted_defined_terms(doc, frag, ans):
    kq, _ = sinh_tai_lieu(doc)
    qs = _cau_tu_nguon(kq, frag)
    assert any(ans in q["dap_an"].lower() for q in qs), f"Lost valid defined/contrasted question for {ans!r}: {qs or kq}"
