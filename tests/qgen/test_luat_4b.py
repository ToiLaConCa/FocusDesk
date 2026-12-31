"""Tests for question-generation rule group 4b: whole definitions, noun lists, capitals, telling/judgement drops, and answer forms."""
import pytest
from backend.qgen import en, sinh_tai_lieu, vi

_EN_PAD_NET = (
    "Computer networks rely on layered protocols to move datagrams reliably across physical links. "
    "Switches forward frames within a local segment using hardware addresses stored in memory. "
    "Network engineers inspect traffic logs when diagnosing latency spikes across routers."
)
_EN_PAD_BIO = (
    "Cellular biology examines the metabolic pathways across the organelles and the semi-permeable membranes of living cells. "
    "Microscopes resolve the stained structures inside eukaryotic tissues during routine laboratory assays. "
    "Biochemists measure reaction rates under a controlled temperature and with a buffered pH solution."
)
_EN_PAD_CHEM = (
    "Analytical chemistry determines quantitative composition across aqueous solutions and solid precipitates. "
    "Technicians calibrate spectrophotometers and analytical balances before recording molar absorbance. "
    "Reproducible titrations require standardized reagents and clean borosilicate glassware."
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
_VI_PAD_BIO = (
    "Sinh học tế bào nghiên cứu cấu trúc bào quan và quá trình trao đổi chất qua màng sinh chất. "
    "Kính hiển vi quang học giúp quan sát tiêu bản mô thực vật ở độ phóng đại lớn. "
    "Các nhà nghiên cứu đo tốc độ phản ứng sinh hóa trong điều kiện nhiệt độ và độ pH ổn định."
)


def _cau_dn(kq, tu_khoa=None):
    res = [q for q in kq if q["dang"].split(",")[0] in ("định nghĩa", "thẻ nhớ")]
    if tu_khoa is None:
        return res
    tu = tu_khoa.lower()
    return [q for q in res if tu in q["dap_an"].lower() or tu in q["hoi"].lower()]


def _cau_dk(kq):
    return [q for q in kq if q["dang"].startswith("điền khuyết")]


# --- 1. Sentences whose definition MUST STAY WHOLE (at least 6) ---
@pytest.mark.parametrize("pad,line,term,must_keep", [
    (
        _EN_PAD_NET,
        "Gross margin is the difference between net revenue from sales and direct cost of raw materials—the first indicator in accounting.",
        "gross margin",
        "direct cost of raw materials",
    ),
    (
        _EN_PAD_NET,
        "Binary routing is a selection between either the primary optical trunk or the backup microwave link.",
        "binary routing",
        "or the backup microwave link",
    ),
    (
        _EN_PAD_BIO,
        "Cytoplasmic gel is a jelly made up of water, salts, and other molecules that carry out cellular metabolism.",
        "cytoplasmic gel",
        "salts, and other molecules that carry out cellular metabolism",
    ),
    (
        _EN_PAD_BIO,
        "Pelagic tuna are a family of migratory marine fishes that, in the Pacific, includes several species harvested by commercial fleets.",
        "pelagic tuna",
        "includes several species harvested by commercial fleets",
    ),
    (
        _EN_PAD_CHEM,
        "A check valve is a mechanical device that permits forward fluid flow and prevents reverse backflow when pressure drops.",
        "check valve",
        "and prevents reverse backflow",
    ),
    (
        _VI_PAD_CHEM,
        "Hồ vữa là một hỗn hợp gồm cát, xi măng và các phụ gia khác giúp liên kết gạch bền vững.",
        "hồ vữa",
        "xi măng và các phụ gia khác giúp liên kết gạch bền vững",
    ),
    (
        _VI_PAD_CHEM,
        "Cân bằng nhiệt là trạng thái cân bằng giữa lượng nhiệt tỏa ra từ vật nóng và lượng nhiệt thu vào của vật lạnh.",
        "cân bằng nhiệt",
        "và lượng nhiệt thu vào của vật lạnh",
    ),
    (
        _VI_PAD_LAW,
        "Kho bảo lãnh là địa điểm lưu giữ hàng hóa chịu thuế, trong đó chủ hàng hoàn tất thủ tục và cơ quan hải quan kiểm tra chứng từ.",
        "kho bảo lãnh",
        "và cơ quan hải quan kiểm tra chứng từ",
    ),
])
def test_definitions_stay_whole(pad, line, term, must_keep):
    kq, _ = sinh_tai_lieu(f"{pad}\n\n{line}")
    qs = _cau_dn(kq, term)
    assert qs, f"Expected whole definition for {term!r}, got none: {kq}"
    for q in qs:
        text = (q["hoi"] + " " + q["dap_an"]).lower()
        assert must_keep in text, f"Definition for {term!r} was cut short: {q}"


# --- 2. Sentences that MUST GIVE NO definition/flashcard (at least 6) ---
@pytest.mark.parametrize("pad,line,term", [
    (
        _EN_PAD_CHEM,
        "Plasma is actually a term used to describe the ionized gas state inside high-temperature chambers.",
        "plasma",
    ),
    (
        _EN_PAD_BIO,
        "Enzyme synthesis is carefully regulated so that cellular production only occurs when substrate concentration rises.",
        "enzyme synthesis",
    ),
    (
        _EN_PAD_BIO,
        "Thermal runoff is a serious threat to many cold-water fish, but particularly to trout habitats downstream.",
        "thermal runoff",
    ),
    (
        _EN_PAD_BIO,
        "Silt accumulation is a threat particularly to cold-water trout habitats, while agricultural runoff smothers spawning beds downstream.",
        "silt accumulation",
    ),
    (
        _EN_PAD_CHEM,
        "Emulsion gel is a mixture made up of oil, vinegar, and other stabilizers thicken the savory dressing rapidly.",
        "emulsion gel",
    ),
    (
        _VI_PAD_CHEM,
        "Định luật bảo toàn khẳng định rằng tổng năng lượng trong một hệ cô lập luôn giữ nguyên không đổi.",
        "định luật bảo toàn",
    ),
    (
        _VI_PAD_BIO,
        "Xói mòn đất là một mối đe dọa đặc biệt đối với vùng canh tác dốc, trong khi hạn hán kéo dài làm giảm năng suất cây trồng.",
        "xói mòn đất",
    ),
    (
        _VI_PAD_CHEM,
        "Phương pháp thử thực chất là một thuật ngữ dùng để chỉ quy trình kiểm tra mẫu trong phòng thí nghiệm.",
        "phương pháp thử",
    ),
])
def test_telling_judgement_and_broken_lists_give_none(pad, line, term):
    kq, _ = sinh_tai_lieu(f"{pad}\n\n{line}")
    assert not _cau_dn(kq, term), f"Unexpected definition/flashcard for {term!r}: {kq}"


# --- 3. Sentences where CUTTING the trailing independent clause IS right (at least 4) ---
@pytest.mark.parametrize("pad,line,term,must_have,must_trim", [
    (
        _EN_PAD_BIO,
        "Coastal upwelling is the upward movement of cold water and warm surface currents drift away from the shore.",
        "coastal upwelling",
        "upward movement of cold water",
        "warm surface currents",
    ),
    (
        _EN_PAD_CHEM,
        "An isotope is an atomic variant with extra neutrons, whereas an ion carries a net electrical charge across chemical reactions.",
        "isotope",
        "atomic variant with extra neutrons",
        "carries a net electrical charge",
    ),
    (
        _EN_PAD_BIO,
        "Lymphocytes are white blood cells that recognize specific antigens; macrophages engulf foreign cellular debris inside infected tissues.",
        "lymphocyte",
        "white blood cells that recognize specific antigens",
        "macrophages engulf",
    ),
    (
        _VI_PAD_BIO,
        "Quang hợp là quá trình tổng hợp chất hữu cơ từ ánh sáng còn hô hấp tế bào phân giải đường để tạo năng lượng.",
        "quang hợp",
        "quá trình tổng hợp chất hữu cơ từ ánh sáng",
        "hô hấp tế bào",
    ),
    (
        _VI_PAD_LAW,
        "Biên bản là văn bản ghi nhận sự việc tại hiện trường và nghị quyết xác định quyết định chính thức của hội đồng.",
        "biên bản",
        "văn bản ghi nhận sự việc tại hiện trường",
        "nghị quyết xác định",
    ),
])
def test_independent_trailing_clause_is_trimmed(pad, line, term, must_have, must_trim):
    kq, _ = sinh_tai_lieu(f"{pad}\n\n{line}")
    qs = _cau_dn(kq, term)
    assert qs, f"Expected trimmed definition for {term!r}, got none: {kq}"
    for q in qs:
        text = (q["hoi"] + " " + q["dap_an"]).lower()
        assert must_have in text, f"Missing left part in {q}"
        assert must_trim not in text, f"Trailing clause not trimmed in {q}"


# --- 4. Brackets/quotes closed and open correlatives in _cat_menh_de_y directly ---
def test_cat_menh_de_y_respects_brackets_and_quotes():
    s_paren = "a mechanism (such as a valve, and a spring pushes it) that controls flow"
    y1, st1 = en._cat_menh_de_y(s_paren)
    assert st1 == "keep" and y1 == s_paren

    s_quote = "a term called “alpha, and beta follows it” in standard notation"
    y2, st2 = en._cat_menh_de_y(s_quote)
    assert st2 == "keep" and y2 == s_quote

    s_vi_quote = "một khái niệm gọi là “quy trình A, và quy trình B chạy sau” trong tài liệu"
    y3, st3 = vi._cat_menh_de_y(s_vi_quote)
    assert st3 == "keep" and y3 == s_vi_quote


# --- 5. Capitals preserved: Wi-Fi, cAMP, hyphenated names ---
def test_capitals_and_hyphenated_names_preserved():
    doc = (
        f"{_EN_PAD_NET}\n\n"
        "Wi-Fi is a wireless networking standard that connects local devices through radio frequencies. "
        "cAMP is an intracellular signaling molecule that activates protein kinases during hormonal cascades. "
        "Client-server architecture is a distributed model that separates resource providers from service consumers."
    )
    kq, _ = sinh_tai_lieu(doc)
    wifi_qs = _cau_dn(kq, "wi-fi")
    assert wifi_qs
    assert any(q["dap_an"] == "Wi-Fi" for q in wifi_qs), f"Expected exact 'Wi-Fi', got {wifi_qs}"
    assert any("“Wi-Fi”" in q["hoi"] for q in wifi_qs if q["dang"] == "thẻ nhớ"), f"Expected 'Wi-Fi' in flashcard: {wifi_qs}"

    camp_qs = _cau_dn(kq, "camp")
    assert camp_qs
    assert any(q["dap_an"] == "cAMP" for q in camp_qs), f"Expected exact 'cAMP', got {camp_qs}"
    assert any("“cAMP”" in q["hoi"] for q in camp_qs if q["dang"] == "thẻ nhớ"), f"Expected 'cAMP' in flashcard: {camp_qs}"

    cs_qs = _cau_dn(kq, "client-server architecture")
    assert cs_qs
    assert any(q["dap_an"] == "Client-server architecture" for q in cs_qs), f"Expected hyphenated capital match: {cs_qs}"


# --- 6. Answer forms: no Body’, no E. _____, no The _____ control ---
def test_answer_forms_body_possessive_abbreviated_name_and_modifier_gap():
    doc_body = (
        f"{_EN_PAD_BIO}\n\n"
        "Hemoglobin binds oxygen. Hemoglobin carries oxygen. Hemoglobin releases oxygen. Hemoglobin colors blood. "
        "Capillary flow adjusts depending on the body’s temperature during prolonged aerobic exercise."
    )
    kq_body, _ = sinh_tai_lieu(doc_body)
    for q in _cau_dk(kq_body):
        assert "’" not in q["dap_an"].rstrip("’") or not q["dap_an"].endswith("’"), f"Broken possessive answer: {q}"
        assert q["dap_an"].lower() != "body’", f"Broken 'Body’' answer: {q}"

    doc_ecoli = (
        f"{_EN_PAD_BIO}\n\n"
        "E. coli lives inside mammalian intestines where E. coli synthesizes essential vitamins for host absorption. "
        "E. coli divides rapidly in nutrient broth, and E. coli serves as a standard model organism in genetics."
    )
    kq_ecoli, _ = sinh_tai_lieu(doc_ecoli)
    for q in _cau_dk(kq_ecoli):
        assert "E. _____" not in q["hoi"], f"Split abbreviated name into 'E. _____': {q}"

    doc_ctrl = (
        f"{_EN_PAD_BIO}\n\n"
        "Activators bind promoters. Activators recruit polymerase. Activators boost transcription. Activators fold DNA. "
        "The activator control increases transcription efficiency when cellular glucose drops below threshold levels."
    )
    kq_ctrl, _ = sinh_tai_lieu(doc_ctrl)
    for q in _cau_dk(kq_ctrl):
        assert "_____ control" not in q["hoi"].lower(), f"Gapped modifier before head noun 'control': {q}"


# --- 7. Rule 4c: statement head nouns with states/holds/asserts/proposes that (and VI equivalents) ---
_EN_PAD_4C = (
    "Physical sciences describe how matter and energy behave in a closed system over time. "
    "The researchers in the laboratory can test a model by measuring what occurs when conditions change. "
    "Each result is recorded so that other teams can verify it with the same equipment."
)


@pytest.mark.parametrize("pad,line,term,must_have", [
    (
        _EN_PAD_4C,
        "Dalton's law states that the total pressure of a gas mixture equals the sum of its partial pressures.",
        "dalton's law",
        "sum of its partial pressures",
    ),
    (
        _EN_PAD_4C,
        "Avogadro's hypothesis proposes that equal volumes of gases contain equal numbers of molecules under identical conditions.",
        "avogadro's hypothesis",
        "equal numbers of molecules",
    ),
    (
        _EN_PAD_4C,
        "Cell theory holds that all living organisms consist of one or more specialized cells.",
        "cell theory",
        "consist of one or more specialized cells",
    ),
    (
        _EN_PAD_4C,
        "Shannon's theorem asserts that reliable transmission remains possible up to channel capacity.",
        "shannon's theorem",
        "remains possible up to channel capacity",
    ),
    (
        _EN_PAD_4C,
        "Le Chatelier's principle states that a chemical equilibrium shifts to counteract an applied disturbance.",
        "le chatelier's principle",
        "shifts to counteract an applied disturbance",
    ),
    (
        _EN_PAD_4C,
        "The parallel postulate holds that a unique parallel line passes through a given external point.",
        "parallel postulate",
        "passes through a given external point",
    ),
    (
        _EN_PAD_4C,
        "Hund's rule asserts that electrons occupy degenerate orbitals singly before pairing occurs.",
        "hund's rule",
        "occupy degenerate orbitals singly",
    ),
    (
        _VI_PAD_CHEM,
        "Định luật bảo toàn khối lượng phát biểu rằng tổng khối lượng các chất tham gia bằng tổng khối lượng sản phẩm.",
        "định luật bảo toàn khối lượng",
        "bằng tổng khối lượng sản phẩm",
    ),
    (
        _VI_PAD_BIO,
        "Thuyết tế bào cho rằng mọi cơ thể sống đều được cấu tạo từ các tế bào.",
        "thuyết tế bào",
        "cấu tạo từ các tế bào",
    ),
    (
        _VI_PAD_CHEM,
        "Nguyên lý Pascal nói rằng áp suất tác dụng lên chất lỏng truyền nguyên vẹn theo mọi hướng.",
        "nguyên lý pascal",
        "truyền nguyên vẹn theo mọi hướng",
    ),
    (
        _VI_PAD_LAW,
        "Quy tắc ưu tiên phát biểu rằng văn bản chuyên ngành được áp dụng trước quy định chung.",
        "quy tắc ưu tiên",
        "áp dụng trước quy định chung",
    ),
    (
        _VI_PAD_CHEM,
        "Giả thuyết Avogadro cho rằng những thể tích khí bằng nhau chứa số phân tử bằng nhau ở cùng điều kiện.",
        "giả thuyết avogadro",
        "chứa số phân tử bằng nhau",
    ),
    (
        _VI_PAD_LAW,
        "Định lý Pytago phát biểu rằng bình phương cạnh huyền bằng tổng bình phương hai cạnh góc vuông.",
        "định lý pytago",
        "bằng tổng bình phương hai cạnh góc vuông",
    ),
])
def test_statement_head_nouns_give_cards(pad, line, term, must_have):
    kq, _ = sinh_tai_lieu(f"{pad}\n\n{line}")
    qs = _cau_dn(kq, term)
    assert qs, f"Expected definition/flashcard for {term!r}, got: {kq}"
    assert any(q["dang"] == "thẻ nhớ" for q in qs), f"Expected flashcard for {term!r}, got: {qs}"
    for q in qs:
        text = (q["hoi"] + " " + q["dap_an"]).lower()
        assert must_have in text, f"Missing expected clause in {q}"


@pytest.mark.parametrize("pad,line,term", [
    (
        _EN_PAD_4C,
        "The quarterly report states that laboratory reagents exceeded normal quarterly budget limits.",
        "quarterly report",
    ),
    (
        _EN_PAD_4C,
        "A senior author holds that nocturnal mammals rely heavily on auditory cues.",
        "senior author",
    ),
    (
        _EN_PAD_4C,
        "A recent study proposes that packet reordering degrades real-time voice throughput.",
        "recent study",
    ),
    (
        _EN_PAD_4C,
        "A nocturnal animal asserts that territorial boundaries remain stable through acoustic calls.",
        "nocturnal animal",
    ),
    (
        _EN_PAD_4C,
        "A review of Dalton's law states that students confuse partial pressures during exams.",
        "dalton's law",
    ),
    (
        _VI_PAD_LAW,
        "Báo cáo tổng kết nói rằng cơ quan địa phương đã hoàn thành kiểm tra hồ sơ.",
        "báo cáo tổng kết",
    ),
    (
        _VI_PAD_BIO,
        "Tác giả chuyên khảo cho rằng màng tế bào thay đổi độ thấm theo nhiệt độ.",
        "tác giả chuyên khảo",
    ),
    (
        _VI_PAD_CHEM,
        "Một nghiên cứu mới phát biểu rằng dung môi hữu cơ làm tăng tốc độ hòa tan.",
        "nghiên cứu mới",
    ),
    (
        _VI_PAD_CHEM,
        "Loài chim di cư nói rằng tín hiệu từ trường dẫn đường cho đàn bay xa.",
        "loài chim di cư",
    ),
    (
        _EN_PAD_4C,
        "Hooke's law states that linear elastic deformation inside coiled steel springs.",
        "hooke's law",
    ),
    (
        _VI_PAD_CHEM,
        "Định luật Ôm phát biểu rằng cường độ dòng điện trong dây dẫn kim loại.",
        "định luật ôm",
    ),
])
def test_non_statement_subjects_and_non_clause_y_give_none(pad, line, term):
    kq, _ = sinh_tai_lieu(f"{pad}\n\n{line}")
    assert not _cau_dn(kq, term), f"Unexpected definition/flashcard for {term!r}: {kq}"


def test_statement_law_trims_trailing_independent_clause():
    doc = (
        f"{_EN_PAD_4C}\n\n"
        "Hooke's law states that the restoring force is proportional to spring displacement, "
        "and excessive tension permanently deforms coiled steel wire."
    )
    kq, _ = sinh_tai_lieu(doc)
    qs = _cau_dn(kq, "hooke's law")
    assert qs, f"Expected trimmed definition for hooke's law, got: {kq}"
    for q in qs:
        text = (q["hoi"] + " " + q["dap_an"]).lower()
        assert "proportional to spring displacement" in text
        assert "excessive tension" not in text
