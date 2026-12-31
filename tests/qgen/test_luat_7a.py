"""Tests for qgen rule group 7a: whole sentences, whole definitions, whole names, proper-name plurals, self-contained answers."""
import pytest
from backend.qgen import sinh_tai_lieu

_EN_PAD_PHYS = (
    "In classical mechanics, the motion of a macroscopic object is determined by the forces that act on it over time. "
    "The physicists in a laboratory can measure the displacement, the velocity, and the momentum of a body with calibrated instruments. "
    "The conservation laws of physics relate the energy and the work of an isolated mechanical system."
)
_EN_PAD_CS = (
    "In computer science, the operating systems of modern machines manage the memory and storage across a network of layered components. "
    "The kernel of an operating system schedules the concurrent tasks that are running on the hardware and isolates each process from the others. "
    "A compiler is a program that translates the source code of an application into the machine instructions that the processor can execute."
)
_EN_PAD_BIO = (
    "Molecular biology investigates how nucleic acids and proteins coordinate cellular metabolism. "
    "Membrane channels regulate ion gradients across lipid bilayers during signaling events. "
    "Enzymes lower activation barriers so biochemical pathways proceed at physiological temperatures."
)
_VI_PAD_PHYS = (
    "Vật lý học nghiên cứu quy luật chuyển động của vật chất và sự biến đổi năng lượng trong tự nhiên. "
    "Các thí nghiệm hiện đại đo chính xác điện áp, cường độ dòng điện và nhiệt độ của hệ kín. "
    "Định luật bảo toàn giúp liên kết các đại lượng cơ học trước và sau tương tác."
)
_VI_PAD_CS = (
    "Khoa học máy tính thiết kế cấu trúc dữ liệu và thuật toán để xử lý thông tin hiệu quả. "
    "Hệ điều hành phân bổ bộ nhớ và điều phối tiến trình chạy trên bộ xử lý trung tâm. "
    "Giao thức mạng đảm bảo các gói tin được truyền đúng địa chỉ qua nhiều nút trung gian."
)
_VI_PAD_BIO = (
    "Sinh học tế bào khảo sát cấu trúc các bào quan và quá trình trao đổi chất ở sinh vật sống. "
    "Màng sinh chất kiểm soát sự vận chuyển nước và các ion qua lớp kép photpholipit. "
    "Các phản ứng sinh hóa trong tế bào được xúc tác bởi nhiều loại phân tử đặc hiệu."
)


def _cau_dn(kq, tu_khoa=None):
    res = [q for q in kq if q["dang"].split(",")[0] in ("định nghĩa", "thẻ nhớ")]
    if tu_khoa is None:
        return res
    tu = tu_khoa.lower()
    return [q for q in res if tu in q["dap_an"].lower() or tu in q["hoi"].lower()]


def _cau_tu_dong(kq, doan_van):
    frag = doan_van.strip(" .").lower()
    return [q for q in kq if frag in q["nguon"].lower()]


def _cau_loai(kq, loai_prefix):
    return [q for q in kq if q["dang"].startswith(loai_prefix)]


# =============================================================================
# 1. BROKEN SENTENCE
# =============================================================================
@pytest.mark.parametrize("pad,broken", [
    (
        _VI_PAD_PHYS,
        "Trong mạch điện xoay chiều năm 1925, nhà vật lý Michael Faraday đo cường độ dòng điện hiệu dụng được tính bằng",
    ),
    (
        _VI_PAD_BIO,
        "Năm 1953, cấu trúc xoắn kép của phân tử di truyền được James Watson mô tả ra.",
    ),
    (
        _VI_PAD_PHYS,
        "Vào năm 1911, nhà vật lý Heike Kamerlingh đo điện trở suất của thủy ngân bằng Các nhà vật lý quan sát thấy hiện tượng siêu dẫn.",
    ),
    (
        _VI_PAD_PHYS,
        "Năm 1905, nhà vật lý Albert Einstein phân tích thấu kính hội tụ làm chùm tia sáng hội tụ tại tiêu điểm",
    ),
    (
        _EN_PAD_PHYS,
        "In 1905, physicist Albert Einstein showed that the kinetic energy of an emitted photoelectron is",
    ),
    (
        _EN_PAD_PHYS,
        "In 1687, physicist Isaac Newton observed that the gravitational acceleration depends on the ratio of",
    ),
    (
        _EN_PAD_PHYS,
        "In 1887, physicist Heinrich Hertz measured that the speed of electromagnetic waves equals Maxwell predicted this constant earlier.",
    ),
    (
        _EN_PAD_PHYS,
        "In 1643, scientist Evangelista Torricelli found that atmospheric pressure decreases steadily with altitude",
    ),
])
def test_broken_sentence_gives_no_fill_year_or_naming(pad, broken):
    after = (
        "Mọi phép đo thực nghiệm đều phải ghi kèm sai số dụng cụ."
        if pad.startswith("Vật lý") or pad.startswith("Sinh học")
        else "Experimental measurements always include instrument uncertainty estimates."
    )
    doc = f"{pad}\n\n{broken}\n\n{after}"
    kq, _ = sinh_tai_lieu(doc)
    leaked = [
        q for q in _cau_tu_dong(kq, broken[:24])
        if q["dang"].split(",")[0] in ("điền khuyết", "mốc năm", "tên gọi")
    ]
    assert not leaked, f"Broken sentence leaked question(s): {broken!r} -> {leaked}"


def test_broken_sentence_keeps_slides_and_lists_without_full_stop():
    vi_slide = (
        "# Dụng cụ quang học\n\n"
        "- Kính lúp là thấu kính hội tụ dùng để quan sát vật nhỏ\n"
        "- Kính hiển vi là thiết bị phóng đại ảnh của các tế bào vi sinh\n"
        "- Kính thiên văn là dụng cụ dùng để quan sát các thiên thể ở xa\n"
        "- Lăng kính là khối chất trong suốt dùng để tán sắc ánh sáng"
    )
    kq_vi, _ = sinh_tai_lieu(vi_slide)
    assert kq_vi, "Slide/list lines without full stops should still produce questions in VI"

    en_slide = (
        "# Optical Instruments\n\n"
        "A microscope is an optical instrument that magnifies tiny biological specimens\n"
        "A telescope is an optical device that gathers light from distant celestial stars\n"
        "A spectrometer is a scientific instrument that separates light into spectral bands\n"
        "A prism is a transparent glass block that refracts white light into colors"
    )
    kq_en, _ = sinh_tai_lieu(en_slide)
    assert kq_en, "Slide lines without full stops should still produce questions in EN"


@pytest.mark.parametrize("pad,good,loai_prefix", [
    (
        _VI_PAD_PHYS,
        "Năm 1938, phản ứng phân hạch hạt nhân tại phòng thí nghiệm Otto Hahn lần đầu tiên xảy ra.",
        "mốc năm",
    ),
    (
        _VI_PAD_BIO,
        "Năm 1928, hợp chất kháng sinh được phát hiện bởi Alexander Fleming tại bệnh viện London.",
        "mốc năm",
    ),
    (
        _EN_PAD_PHYS,
        "In 1929, Edwin Hubble observed distant galaxies moving rapidly away from Earth.",
        "mốc năm",
    ),
    (
        _EN_PAD_PHYS,
        "In 1869, Dmitri Mendeleev arranged known chemical elements in St. Petersburg.",
        "mốc năm",
    ),
])
def test_complete_sentences_with_ra_or_proper_names_keep_questions(pad, good, loai_prefix):
    kq, _ = sinh_tai_lieu(f"{pad}\n\n{good}")
    matched = [q for q in _cau_tu_dong(kq, good[:24]) if q["dang"].startswith(loai_prefix)]
    assert matched, f"Valid complete sentence lost question: {good!r} -> {kq}"


# =============================================================================
# 2. DEFINITION AT "và" / "and"
# =============================================================================
@pytest.mark.parametrize("pad,line,term,must_keep", [
    (
        _VI_PAD_PHYS,
        "Nội năng là tổng động năng và thế năng của các phân tử cấu tạo nên vật.",
        "nội năng",
        "và thế năng của các phân tử",
    ),
    (
        _VI_PAD_BIO,
        "Tế bào bạch cầu là tế bào miễn dịch nhận diện tác nhân lạ và tiêu diệt vi khuẩn xâm nhập cơ thể.",
        "tế bào bạch cầu",
        "và tiêu diệt vi khuẩn xâm nhập cơ thể",
    ),
    (
        _VI_PAD_CS,
        "Thiết bị chuyển mạch là thiết bị mạng tiếp nhận gói tin và chuyển tiếp chúng đến đúng địa chỉ đích.",
        "thiết bị chuyển mạch",
        "và chuyển tiếp chúng đến đúng địa chỉ đích",
    ),
    (
        _VI_PAD_BIO,
        "Mô liên kết là tập hợp các tế bào chuyên hóa và chất nền ngoại bào có cùng nguồn gốc.",
        "mô liên kết",
        "và chất nền ngoại bào",
    ),
    (
        _EN_PAD_PHYS,
        "Mechanical energy is the sum of the kinetic energy and the potential energy of a physical system.",
        "mechanical energy",
        "and the potential energy of a physical system",
    ),
    (
        _EN_PAD_BIO,
        "A ribosome is a cellular organelle that reads messenger RNA and assembles amino acids into polypeptide chains.",
        "ribosome",
        "and assembles amino acids into polypeptide chains",
    ),
    (
        _EN_PAD_CS,
        "A thermostat is a control device that senses ambient temperature, regulates heating output, and also maintains a steady setpoint.",
        "thermostat",
        "and also maintains a steady setpoint",
    ),
    (
        _EN_PAD_BIO,
        "A photoreceptor is a sensory neuron that absorbs incident photons and then triggers an electrical nerve impulse.",
        "photoreceptor",
        "and then triggers an electrical nerve impulse",
    ),
])
def test_definition_at_va_and_keeps_joint_parts_whole(pad, line, term, must_keep):
    kq, _ = sinh_tai_lieu(f"{pad}\n\n{line}")
    qs = _cau_dn(kq, term)
    assert qs, f"Expected whole definition for {term!r}, got none: {kq}"
    for q in qs:
        text = (q["hoi"] + " " + q["dap_an"]).lower()
        assert must_keep in text, f"Definition for {term!r} was wrongly cut at 'và'/'and': {q}"


@pytest.mark.parametrize("pad,line,term,must_have,must_trim", [
    (
        _VI_PAD_PHYS,
        "Biên độ là độ lệch cực đại khỏi vị trí cân bằng và chu kỳ đo thời gian vật thực hiện một dao động toàn phần.",
        "biên độ",
        "độ lệch cực đại khỏi vị trí cân bằng",
        "chu kỳ đo thời gian",
    ),
    (
        _VI_PAD_PHYS,
        "Quang năng là năng lượng của bức xạ ánh sáng còn nhiệt năng phản ánh chuyển động hỗn loạn của phân tử.",
        "quang năng",
        "năng lượng của bức xạ ánh sáng",
        "nhiệt năng phản ánh",
    ),
    (
        _VI_PAD_BIO,
        "Màng nhân là lớp vỏ kép bảo vệ cho vật chất di truyền và lục lạp thực hiện chức năng quang hợp.",
        "màng nhân",
        "lớp vỏ kép bảo vệ cho vật chất di truyền",
        "lục lạp thực hiện",
    ),
    (
        _EN_PAD_PHYS,
        "Viscosity is a fluid's internal resistance to flow and turbulence emerges at high Reynolds numbers.",
        "viscosity",
        "internal resistance to flow",
        "turbulence emerges",
    ),
    (
        _EN_PAD_PHYS,
        "Refraction is the bending of light at an interface, and diffraction occurs when waves pass through narrow slits.",
        "refraction",
        "bending of light at an interface",
        "diffraction occurs",
    ),
    (
        _EN_PAD_BIO,
        "Osmosis is the diffusion of solvent molecules across a membrane; solutes move independently down concentration gradients.",
        "osmosis",
        "diffusion of solvent molecules across a membrane",
        "solutes move independently",
    ),
])
def test_definition_at_va_and_still_cuts_clause_with_own_subject(pad, line, term, must_have, must_trim):
    kq, _ = sinh_tai_lieu(f"{pad}\n\n{line}")
    qs = _cau_dn(kq, term)
    assert qs, f"Expected trimmed definition for {term!r}, got none: {kq}"
    for q in qs:
        text = (q["hoi"] + " " + q["dap_an"]).lower()
        assert must_have in text, f"Missing main definition in {q}"
        assert must_trim not in text, f"Independent clause with own subject was not trimmed in {q}"


# =============================================================================
# 3. TERM: no number words / counts; hyphens (-, –, ‑) kept whole
# =============================================================================
@pytest.mark.parametrize("pad,line,bad_term", [
    (
        _VI_PAD_CS,
        "Tám bước cơ bản là quy trình chuẩn bị dữ liệu đầu vào trước khi huấn luyện mô hình.",
        "tám bước cơ bản",
    ),
    (
        _VI_PAD_PHYS,
        "Mười nguyên tắc vàng là tập hợp quy định bắt buộc để đảm bảo an toàn phòng thí nghiệm.",
        "mười nguyên tắc vàng",
    ),
    (
        _VI_PAD_CS,
        "Cặp tham số là bộ giá trị cấu hình điều chỉnh tốc độ học của mô hình.",
        "cặp tham số",
    ),
    (
        _EN_PAD_CS,
        "Two main components are the functional units that execute arithmetic instructions inside a processor.",
        "two main component",
    ),
    (
        _EN_PAD_BIO,
        "Three basic layers are the protective envelopes that surround a mature plant seed.",
        "three basic layer",
    ),
    (
        _EN_PAD_PHYS,
        "A pair of electrodes is the sensing assembly placed inside the electrochemical cell.",
        "pair of electrode",
    ),
])
def test_term_does_not_begin_with_number_or_count(pad, line, bad_term):
    kq, _ = sinh_tai_lieu(f"{pad}\n\n{line}")
    bad = [q for q in kq if bad_term in q["dap_an"].lower() or f"“{bad_term}”" in q["hoi"].lower()]
    assert not bad, f"Count/number phrase accepted as term {bad_term!r}: {bad}"


@pytest.mark.parametrize("pad,line,expected_hyphen_term,forbidden_parts", [
    (
        _EN_PAD_CS,
        "End\u2011to\u2011end encryption is a security protocol that protects messages directly between endpoints. "
        "End\u2011to\u2011end encryption prevents intermediary relays from inspecting message payloads.",
        "end\u2011to\u2011end",
        ("end", "to"),
    ),
    (
        _EN_PAD_CS,
        "Client\u2013server architecture is a distributed computing model that divides work between providers and requesters. "
        "Client\u2013server architecture relies on explicit request and response messages over sockets.",
        "client\u2013server",
        ("client", "server"),
    ),
    (
        _VI_PAD_CS,
        "Mô hình client\u2013server là kiến trúc phân tán tách biệt máy khách gửi yêu cầu và máy chủ xử lý. "
        "Trong mô hình client\u2013server, máy chủ luôn lắng nghe kết nối đến từ mạng.",
        "client\u2013server",
        ("client", "server"),
    ),
    (
        _VI_PAD_CS,
        "Mã hóa end\u2011to\u2011end là cơ chế bảo mật giữ nguyên bí mật thông điệp giữa hai thiết bị đầu cuối. "
        "Các ứng dụng nhắn tin dùng mã hóa end\u2011to\u2011end để bảo vệ quyền riêng tư.",
        "end\u2011to\u2011end",
        ("end", "to"),
    ),
])
def test_hyphenated_names_keep_all_hyphens_and_never_split(pad, line, expected_hyphen_term, forbidden_parts):
    kq, _ = sinh_tai_lieu(f"{pad}\n\n{line}")
    assert _cau_dn(kq, expected_hyphen_term), f"Expected whole hyphenated term {expected_hyphen_term!r}, got: {kq}"
    for q in kq:
        ans = q["dap_an"].lower()
        assert ans not in forbidden_parts, f"Hyphenated name split into {ans!r}: {q}"
        for part in forbidden_parts:
            assert f"“{part}”" not in q["hoi"].lower(), f"Hyphenated name split in flashcard {part!r}: {q}"


def test_valid_non_count_terms_still_kept():
    vi_doc = (
        f"{_VI_PAD_PHYS}\n\n"
        "Tam giác vuông là hình học phẳng có một góc trong bằng chín mươi độ. "
        "Khung hình truyền tải là đơn vị dữ liệu ở tầng liên kết mạng."
    )
    kq_vi, _ = sinh_tai_lieu(vi_doc)
    assert _cau_dn(kq_vi, "tam giác vuông")

    en_doc = (
        f"{_EN_PAD_CS}\n\n"
        "Two-phase commit is a distributed atomic protocol that coordinates transaction durability across nodes. "
        "Binary heap is a balanced tree structure that maintains parent-child ordering."
    )
    kq_en, _ = sinh_tai_lieu(en_doc)
    assert _cau_dn(kq_en, "two-phase commit")
    assert _cau_dn(kq_en, "binary heap")


# =============================================================================
# 4. PROPER NAME NOT MADE SINGULAR
# =============================================================================
@pytest.mark.parametrize("pad,doc_lines,expected_name,wrong_singular", [
    (
        _EN_PAD_CS,
        "Windows is a commercial operating system built for desktop hardware. "
        "Enterprise networks often deploy Windows across office workstations. "
        "System administrators configure Windows policies centrally.",
        "Windows",
        "Window",
    ),
    (
        _EN_PAD_CS,
        "Kubernetes is an open-source orchestration system that automates container scaling. "
        "Cloud teams run Kubernetes across distributed server clusters. "
        "Schedulers inside Kubernetes balance workload replicas automatically.",
        "Kubernetes",
        "Kubernete",
    ),
    (
        _EN_PAD_PHYS,
        "Athens is an ancient Mediterranean city famous for classical philosophy. "
        "Philosophers gathered in Athens to debate logic and geometry. "
        "Scholars visited Athens from across the Aegean basin.",
        "Athens",
        "Athen",
    ),
    (
        _EN_PAD_CS,
        "The United States is a federal republic spanning fifty constituent regions. "
        "International fiber cables connect the United States with European hubs. "
        "Regulatory agencies in the United States oversee spectrum allocation.",
        "United States",
        "United State",
    ),
])
def test_proper_name_with_s_is_not_made_singular(pad, doc_lines, expected_name, wrong_singular):
    kq, _ = sinh_tai_lieu(f"{pad}\n\n{doc_lines}")
    qs = [q for q in kq if expected_name.lower() in (q["hoi"] + " " + q["dap_an"]).lower()
          or wrong_singular.lower() in (q["hoi"] + " " + q["dap_an"]).lower()]
    assert qs, f"Expected questions about {expected_name!r}, got: {kq}"
    for q in qs:
        if q["dang"] == "thẻ nhớ":
            assert f"“{expected_name}”" in q["hoi"], f"Proper name singularized/lowercased in flashcard: {q}"
        else:
            assert q["dap_an"] != wrong_singular, f"Proper name singularized to {wrong_singular!r}: {q}"


@pytest.mark.parametrize("pad,doc_lines,singular_expected", [
    (
        _EN_PAD_BIO,
        "Ribosomes are molecular machines that synthesize cellular proteins from messenger transcripts. "
        "Living cells contain thousands of ribosomes inside the cytoplasm.",
        "Ribosome",
    ),
    (
        _EN_PAD_PHYS,
        "Photons are the massless packets that carry electromagnetic energy during atomic transitions. "
        "Detectors count incoming photons with high quantum efficiency.",
        "Photon",
    ),
    (
        _EN_PAD_BIO,
        "Antibodies are Y-shaped immune proteins that neutralize foreign pathogens in blood plasma. "
        "Antibodies bind specific surface antigens with high affinity.",
        "Antibody",
    ),
])
def test_ordinary_plurals_are_still_made_singular(pad, doc_lines, singular_expected):
    kq, _ = sinh_tai_lieu(f"{pad}\n\n{doc_lines}")
    dn_qs = _cau_dn(kq, singular_expected)
    assert dn_qs, f"Expected ordinary plural to be singularized to {singular_expected!r}: {kq}"
    assert any(q["dap_an"] == singular_expected for q in dn_qs if q["dang"].split(",")[0] == "định nghĩa")


# =============================================================================
# 5. ANSWER THAT NEEDS ANOTHER PLACE
# =============================================================================
@pytest.mark.parametrize("pad,bad_line,term", [
    (
        _VI_PAD_CS,
        "Bộ nhớ đệm: giống như một ngăn kéo nhỏ đặt ngay trên bàn làm việc của người dùng.",
        "bộ nhớ đệm",
    ),
    (
        _VI_PAD_CS,
        "Hàm ẩn danh là một khái niệm tương tự như biểu thức rút gọn có tham số.",
        "hàm ẩn danh",
    ),
    (
        _VI_PAD_CS,
        "Kiểm thử đơn vị: Viết các hàm kiểm tra từng mô-đun nhỏ trong chương trình.",
        "kiểm thử đơn vị",
    ),
    (
        _VI_PAD_CS,
        "Bài tập nhóm: Nhiệm vụ của sinh viên trong buổi thực hành cuối tuần.",
        "bài tập nhóm",
    ),
    (
        _EN_PAD_CS,
        "A tuple: the same as a mutable list without dynamic resizing.",
        "tuple",
    ),
    (
        _EN_PAD_CS,
        "A semaphore is virtually the same as a traffic signal that coordinates cars.",
        "semaphore",
    ),
    (
        _EN_PAD_CS,
        "Binary search: Calculate the midpoint index and inspect the sorted array.",
        "binary search",
    ),
    (
        _EN_PAD_CS,
        "Workshop lab: An exercise for students during the weekly session.",
        "workshop lab",
    ),
])
def test_comparison_only_and_task_word_without_content_give_no_card_or_def(pad, bad_line, term):
    kq, _ = sinh_tai_lieu(f"{pad}\n\n{bad_line}")
    assert not _cau_dn(kq, term), f"Self-incomplete answer produced card/def for {term!r}: {kq}"


@pytest.mark.parametrize("pad,good_line,term", [
    (
        _VI_PAD_CS,
        "Hàng đợi ưu tiên: giống như hàng đợi, một cấu trúc dữ liệu trừu tượng mà mỗi phần tử gắn kèm mức độ ưu tiên khi lấy ra.",
        "hàng đợi ưu tiên",
    ),
    (
        _VI_PAD_CS,
        "Giao thức UDP: tương tự như giao thức TCP, một giao thức truyền tải gửi các gói tin độc lập không cần kết nối trước.",
        "giao thức udp",
    ),
    (
        _EN_PAD_CS,
        "A priority queue: similar to a standard queue, an abstract data structure that serves elements according to assigned rank.",
        "priority queue",
    ),
    (
        _EN_PAD_CS,
        "A deque is similar to a queue, a linear collection that permits insertion and removal at both ends.",
        "deque",
    ),
])
def test_comparison_followed_by_kind_and_feature_stays(pad, good_line, term):
    kq, _ = sinh_tai_lieu(f"{pad}\n\n{good_line}")
    assert _cau_dn(kq, term), f"Comparison followed by kind and feature was dropped for {term!r}: {kq}"
