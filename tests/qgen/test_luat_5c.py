"""Tests for qgen rule group 5c: give back ordinary course definitions dropped by overly broad group-5 rules."""
import pytest
from backend.qgen import en, sinh_tai_lieu, vi

_EN_PAD_ECON = (
    "Macroeconomics examines aggregate output, price stability, and employment across national economies. "
    "Central banks adjust policy interest rates to moderate inflationary pressures during rapid expansions. "
    "Fiscal authorities balance public infrastructure spending against long-term sovereign debt ratios."
)
_EN_PAD_GEO = (
    "Structural geology investigates rock deformation, fault geometry, and crustal plate kinematics. "
    "Field geologists record strike and dip angles along exposed sedimentary outcrops using compasses. "
    "Seismic reflection surveys image deep subsurface strata across continental margins."
)
_EN_PAD_BIO = (
    "Botanical physiology studies vascular transport, stomatal regulation, and floral development in angiosperms. "
    "Microscopy reveals specialized parenchyma tissues within stems and photosynthetic leaf mesophyll. "
    "Agronomists measure transpiration rates under controlled humidity and irradiance regimes."
)
_EN_PAD_ENG = (
    "Metallurgy investigates crystalline microstructures, phase diagrams, and heat treatments in alloys. "
    "Technicians polish steel specimens and inspect grain boundaries under reflected light microscopy. "
    "Controlled cooling rates govern hardness and ductility across structural components."
)
_EN_PAD_CS = (
    "Distributed systems coordinate independent machines communicating over asynchronous packet networks. "
    "Schedulers allocate processor cores and memory bandwidth across concurrent workloads efficiently. "
    "Telemetry pipelines monitor throughput and tail latency across regional server clusters."
)

_VI_PAD_GEO = (
    "Địa chất học nghiên cứu cấu trúc vỏ Trái Đất, quá trình tạo núi và sự biến đổi của các tầng đá. "
    "**Khoáng vật học** là ngành khoa học nghiên cứu thành phần hóa học và cấu trúc tinh thể của khoáng vật tự nhiên. "
    "**Cổ sinh học** là lĩnh vực khảo sát hóa thạch sinh vật cổ đại được bảo tồn trong các lớp đất đá."
)
_VI_PAD_ENG = (
    "Cơ học vật liệu khảo sát ứng suất, biến dạng và giới hạn bền của kết cấu kim loại khi chịu tải. "
    "**Độ dẻo** là khả năng vật liệu kim loại biến dạng vĩnh viễn dưới tác dụng của ngoại lực mà không bị gãy. "
    "**Giới hạn chảy** là mức ứng suất tại đó vật liệu bắt đầu biến dạng dẻo không hồi phục."
)
_VI_PAD_LING = (
    "Ngôn ngữ học mô tả hệ thống âm vị, cấu trúc từ vựng và quy tắc cú pháp trong giao tiếp tự nhiên. "
    "**Hình vị** là đơn vị ngôn ngữ nhỏ nhất có nghĩa dùng để cấu tạo từ và biến đổi hình thái từ. "
    "**Ngữ nghĩa học** là phân ngành nghiên cứu ý nghĩa của từ ngữ, cụm từ và câu trong giao tiếp."
)


def _cau_dn(kq, tu_khoa=None):
    res = [q for q in kq if q["dang"].split(",")[0] in ("định nghĩa", "thẻ nhớ")]
    if tu_khoa is None:
        return res
    tu = tu_khoa.lower()
    return [q for q in res if tu in q["dap_an"].lower() or tu in q["hoi"].lower()]


def _qs_for_term(kq, term):
    t = term.lower()
    return [q for q in kq if t in q["dap_an"].lower() or t in q["hoi"].lower()]


# --- 1. _la_dinh_danh_code_x applies ONLY when X occurs in code_ids of the same document ---
@pytest.mark.parametrize("pad,line,term", [
    (
        _EN_PAD_ENG,
        "Annealing is a method used to soften ductile metal alloys by heating and slowly cooling them.",
        "annealing",
    ),
    (
        _EN_PAD_CS,
        "Recursion is a method of solving computational problems by breaking them into smaller self-similar subproblems.",
        "recursion",
    ),
    (
        _EN_PAD_ECON,
        "Inflation is a variable that tracks the sustained percentage rise in aggregate consumer price levels.",
        "inflation",
    ),
    (
        _EN_PAD_BIO,
        "Bryophyta is a class of non-vascular land plants that reproduce via haploid spores in moist habitats.",
        "bryophyta",
    ),
    (
        _EN_PAD_GEO,
        "Batholith is an object formed when large volumes of molten magma cool slowly beneath continental crust.",
        "batholith",
    ),
    (
        _EN_PAD_CS,
        "Functor is a function that maps objects and morphisms between two mathematical categories cleanly.",
        "functor",
    ),
])
def test_code_entity_rule_keeps_ordinary_one_word_terms_without_code(pad, line, term):
    kq, _ = sinh_tai_lieu(f"{pad}\n\n{line}")
    assert _cau_dn(kq, term), f"Ordinary one-word term {term!r} dropped without code in doc: {kq}"


def test_code_entity_rule_keeps_ordinary_term_even_when_unrelated_code_exists():
    doc = (
        f"{_EN_PAD_CS}\n\n"
        "def compute_latency(samples):\n"
        "    return sum(samples)\n"
        "Annealing is a method used to escape local optima during probabilistic optimization."
    )
    kq, _ = sinh_tai_lieu(doc)
    assert _cau_dn(kq, "annealing"), f"Term not in code_ids was dropped: {kq}"


def test_code_entity_rule_still_rejects_identifier_occurring_in_code():
    doc = (
        f"{_EN_PAD_CS}\n\n"
        "class RetryPolicy(BasePolicy):\n"
        "    def backoff(self, attempt): return attempt\n"
        "RetryPolicy is a subclass that extends BasePolicy with exponential jitter."
    )
    kq, _ = sinh_tai_lieu(doc)
    assert not _qs_for_term(kq, "retrypolicy"), f"Code identifier in code_ids leaked question: {kq}"


# --- 2 & 3. Statements vs real exercises/objectives in EN (at least 6 each) ---
@pytest.mark.parametrize("pad,line,term", [
    (
        _EN_PAD_CS,
        "Compute cluster is a collection of interconnected servers that execute parallel workloads together.",
        "compute cluster",
    ),
    (
        _EN_PAD_BIO,
        "Complete flower is a botanical blossom that contains sepals, petals, stamens, and carpels.",
        "complete flower",
    ),
    (
        _EN_PAD_ECON,
        "Construct validity refers to the degree to which an empirical metric captures the underlying concept.",
        "construct validity",
    ),
    (
        _EN_PAD_ECON,
        "Fill factor is the percentage of storage page space reserved for future index insertions.",
        "fill factor",
    ),
    (
        _EN_PAD_CS,
        "Compute node is a physical or virtual host machine dedicated to executing distributed tasks.",
        "compute node",
    ),
    (
        _EN_PAD_CS,
        "Evaluate function is a deterministic mapping that assigns numeric utility scores to search states.",
        "evaluate function",
    ),
    (
        _EN_PAD_BIO,
        "Complete metamorphosis is an insect developmental cycle comprising egg, larva, pupa, and adult stages.",
        "complete metamorphosis",
    ),
])
def test_en_statements_starting_with_imp_verb_give_question(pad, line, term):
    assert not en.la_bai_tap(line), f"Declarative statement misclassified as exercise: {line!r}"
    kq, _ = sinh_tai_lieu(f"{pad}\n\n{line}")
    assert _cau_dn(kq, term), f"Statement starting with imp-verb lost its question for {term!r}: {kq}"


@pytest.mark.parametrize("pad,exercise", [
    (
        _EN_PAD_GEO,
        "Calculate the apparent dip angle of sedimentary strata along an oblique geological cross section.",
    ),
    (
        _EN_PAD_ECON,
        "Analyze the welfare effects of an import tariff on domestic steel producers and consumers.",
    ),
    (
        _EN_PAD_ENG,
        "Evaluate the flexural stiffness of a reinforced concrete beam under cyclic bending loads.",
    ),
    (
        _EN_PAD_CS,
        "Prove that every deterministic finite automaton accepts a regular language over a finite alphabet.",
    ),
    (
        _EN_PAD_BIO,
        "Determine the net transpiration rate of broadleaf seedlings under elevated vapor pressure deficit.",
    ),
    (
        _EN_PAD_GEO,
        "By the end of this unit, students will classify igneous rocks by silica content and crystal texture.",
    ),
])
def test_en_real_exercises_and_objectives_give_no_question(pad, exercise):
    assert en.la_bai_tap(exercise), f"Real exercise missed by en.la_bai_tap: {exercise!r}"
    kq, _ = sinh_tai_lieu(f"{pad}\n\n{exercise}")
    frag = exercise[:28].lower()
    leaked = [q for q in kq if frag in q["nguon"].lower()]
    assert not leaked, f"Exercise leaked question: {leaked}"


# --- 2. Statements vs real exercises/objectives in VI (at least 6 each) ---
@pytest.mark.parametrize("pad,setup,line,term", [
    (
        _VI_PAD_GEO,
        "**Đá trầm tích** là loại đá hình thành từ sự tích tụ và nén chặt các hạt vật liệu qua hàng triệu năm.",
        "Phân tích địa tầng cho biết trình tự lắng đọng của các đá trầm tích qua nhiều kỷ địa chất cổ đại.",
        "đá trầm tích",
    ),
    (
        _VI_PAD_ENG,
        "**Kiểm tra siêu âm** là phương pháp đánh giá vật liệu bằng sóng âm tần số cao không làm hỏng chi tiết.",
        "Kiểm tra siêu âm được thực hiện trên kết cấu hợp kim titan nhằm phát hiện khuyết tật rạn nứt ngầm.",
        "kiểm tra siêu âm",
    ),
    (
        _VI_PAD_ENG,
        "**Lực cản khí động** là lực tác động ngược chiều chuyển động khi vật thể di chuyển qua không khí.",
        "Thiết kế khí động học chia vỏ tàu thành nhiều khoang thuôn gọn để làm giảm các lực cản khí động ở vận tốc siêu thanh.",
        "lực cản khí động",
    ),
    (
        _VI_PAD_LING,
        "**Phụ âm xát** là phụ âm phát ra khi luồng hơi thoát qua khe hẹp giữa hai cơ quan cấu âm.",
        "Mô tả ngữ âm nêu rõ đặc trưng cộng hưởng thanh quản của các phụ âm xát trong khoang miệng.",
        "phụ âm xát",
    ),
    (
        _VI_PAD_LING,
        "**Thanh điệu** là sự biến đổi cao độ của giọng nói có chức năng khu biệt nghĩa của âm tiết.",
        "So sánh đối chiếu phản ánh mức độ tương đồng về thanh điệu và nguyên âm giữa các phương ngữ vùng ven biển.",
        "thanh điệu",
    ),
    (
        _VI_PAD_GEO,
        "**Chứng minh quy nạp** là phép suy luận toán học khẳng định tính đúng cho mọi số tự nhiên.",
        "Chứng minh quy nạp gồm hai bước cơ bản để khẳng định chân lý của mệnh đề số học bất kỳ.",
        "chứng minh quy nạp",
    ),
    (
        _VI_PAD_ENG,
        "**Hợp kim titan** là vật liệu kim loại nhẹ có độ bền kéo và khả năng chống ăn mòn vượt trội.",
        "Xây dựng lò phản ứng sử dụng hợp kim titan trong buồng áp suất để chống ăn mòn axit ở nhiệt độ cao.",
        "hợp kim titan",
    ),
])
def test_vi_statements_starting_with_imp_verb_give_question(pad, setup, line, term):
    clean_line = line.replace("**", "")
    assert not vi.la_bai_tap(clean_line), f"Vietnamese statement misclassified as exercise: {clean_line!r}"
    doc = f"{pad}\n\n{setup}\n{line}" if setup else f"{pad}\n\n{line}"
    kq, _ = sinh_tai_lieu(doc)
    assert _qs_for_term(kq, term), f"Vietnamese statement lost its question for {term!r}: {kq}"
    assert any(clean_line.rstrip(".").lower() in q["nguon"].lower() for q in kq), f"Question did not come from statement {clean_line!r}: {kq}"


@pytest.mark.parametrize("pad,exercise", [
    (
        _VI_PAD_GEO,
        "Phân tích nguyên nhân gây sạt lở bờ sông tại các vùng đất phù sa ven biển.",
    ),
    (
        _VI_PAD_ENG,
        "Kiểm tra độ bền uốn của dầm thép chữ I dưới tải trọng tĩnh tập trung.",
    ),
    (
        _VI_PAD_ENG,
        "Thiết kế hệ thống lọc nước tuần hoàn cho ao nuôi thủy sản quy mô trang trại.",
    ),
    (
        _VI_PAD_LING,
        "Mô tả cấu tạo giải phẫu của lá cây hai lá mầm dưới kính hiển vi quang học.",
    ),
    (
        _VI_PAD_GEO,
        "Xác định hàm lượng khoáng vật thạch anh trong mẫu cát trắng lấy từ cồn ven biển.",
    ),
    (
        _VI_PAD_ENG,
        "Sinh viên sẽ vận dụng phương pháp phần tử hữu hạn để tính ứng suất trên khung giàn.",
    ),
])
def test_vi_real_exercises_and_objectives_give_no_question(pad, exercise):
    assert vi.la_bai_tap(exercise), f"Real Vietnamese exercise missed by vi.la_bai_tap: {exercise!r}"
    kq, _ = sinh_tai_lieu(f"{pad}\n\n{exercise}")
    frag = exercise[:24].lower()
    leaked = [q for q in kq if frag in q["nguon"].lower()]
    assert not leaked, f"Vietnamese exercise leaked question: {leaked}"


# --- 4. Heading "Ví dụ"/"Examples"/"Objectives" hides ONLY its own section ---
@pytest.mark.parametrize("pad,skip_heading,hidden_line,hidden_term,next_heading,kept_line,kept_term", [
    (
        _EN_PAD_GEO,
        "# Examples",
        "Cascadia Rift is a coastal fault zone used to demonstrate sudden vertical displacement.",
        "cascadia rift",
        "# Plate Kinematics",
        "**Subduction** is a geological process where one tectonic plate sinks beneath another into the mantle.",
        "subduction",
    ),
    (
        _EN_PAD_ECON,
        "# Objectives",
        "Elasticity calculations practice measuring demand sensitivity across agricultural staples.",
        "elasticity calculations",
        "# Market Equilibrium",
        "**Arbitrage** is the simultaneous purchase and sale of an asset to profit from a price discrepancy.",
        "arbitrage",
    ),
    (
        _EN_PAD_BIO,
        "Examples",
        "Desert agave is a succulent plant demonstrating crassulacean acid metabolism in arid dunes.",
        "desert agave",
        "Vascular Physiology:",
        "**Transpiration** is the evaporative loss of water vapor from plant leaves through stomatal pores.",
        "transpiration",
    ),
    (
        _VI_PAD_GEO,
        "# Ví dụ",
        "Đồi cát Mũi Né là địa điểm minh họa sự dịch chuyển cồn cát theo gió mùa.",
        "đồi cát mũi né",
        "# Quá trình ngoại sinh",
        "**Phong hóa** là quá trình phá hủy và biến đổi đá dưới tác động của nhiệt độ, nước và sinh vật.",
        "phong hóa",
    ),
    (
        _VI_PAD_LING,
        "Ví dụ",
        "Tiếng địa phương vùng Nghệ Tĩnh minh họa sự biến đổi thanh điệu trong giao tiếp thường nhật.",
        "tiếng địa phương",
        "Đơn vị âm thanh:",
        "**Âm vị** là đơn vị âm thanh nhỏ nhất có chức năng khu biệt nghĩa của từ trong ngôn ngữ.",
        "âm vị",
    ),
])
def test_skipped_heading_hides_only_its_own_section(
    pad, skip_heading, hidden_line, hidden_term, next_heading, kept_line, kept_term
):
    doc = f"{pad}\n\n{skip_heading}\n{hidden_line}\n\n{next_heading}\n{kept_line}"
    kq, _ = sinh_tai_lieu(doc)
    assert not _qs_for_term(kq, hidden_term), f"Skipped section {skip_heading!r} leaked {hidden_term!r}: {kq}"
    assert _cau_dn(kq, kept_term), f"Definition under {next_heading!r} after {skip_heading!r} was hidden: {kq}"
