"""Tests for slide-style definitions (Term: Noun phrase), appositions, and no fill-in leaks from refused lines."""
import pytest
from backend.qgen import sinh_tai_lieu


def _cau_dn(kq, tu_khoa):
    tu = tu_khoa.lower()
    return [
        q for q in kq
        if q["dang"].split(",")[0] in ("định nghĩa", "thẻ nhớ")
        and (tu in q["dap_an"].lower() or tu in q["hoi"].lower())
    ]


def _cau_tu_dong(kq, doan_van):
    frag = doan_van.strip(" .").lower()
    return [q for q in kq if frag in q["nguon"].lower()]


_EN_PAD_ASTRO = (
    "Observational astronomy studies celestial objects by recording electromagnetic radiation across wide spectral bands. "
    "Telescopes gather faint starlight with mirrors and focus photons onto sensitive electronic detectors. "
    "Spectrographs disperse incoming light into narrow wavelengths to reveal chemical composition and radial velocity."
)

_VI_PAD_GEO = (
    "Địa chất học nghiên cứu cấu trúc, thành phần vật chất và lịch sử tiến hóa của vỏ Trái Đất. "
    "Các nhà khoa học phân tích mẫu lõi khoan và mặt cắt địa tầng để tái dựng quá trình biến đổi cổ đại. "
    "Thiết bị đo đạc hiện đại ghi nhận chuyển động chậm của các khối lục địa theo thời gian."
)


# --- Acceptance 1: Capital letter alone says nothing; relative/participle/apposition kept; main finite clause refused ---
@pytest.mark.parametrize("line,term", [
    ("Latency: Time taken for a packet to travel from source to destination.", "latency"),
    ("Firewall: Security system that monitors incoming traffic for unauthorized access.", "firewall"),
    ("Checksum: Small value used to detect accidental errors in stored records.", "checksum"),
    ("Bandwidth: Maximum rate at which data can be sent across a channel.", "bandwidth"),
    ("Iconic memory: Visual sensory register, a type of sensory memory that briefly stores an image.", "iconic memory"),
])
def test_en_capitalized_noun_phrase_and_apposition_are_definitions(line, term):
    pad = (
        "Computer science relies on structured mechanisms to manage data flow and memory retention. "
        "Engineers analyze system behavior across hardware layers to ensure reliable operation. "
        "Careful measurement reveals how components process information under varying workloads."
    )
    kq, _ = sinh_tai_lieu(f"{pad}\n\n{line}")
    assert _cau_dn(kq, term), f"Expected definition/flashcard for {term!r} from {line!r}, got: {kq}"


@pytest.mark.parametrize("line,term", [
    ("Jurisdiction: The appellate court overturned the ruling in March.", "jurisdiction"),
    ("Subpoena: Federal prosecutors issued fresh demands to witnesses during the inquiry.", "subpoena"),
    ("Verdict: Defense attorneys often challenge procedural errors after lengthy trials.", "verdict"),
])
def test_en_main_clause_with_subject_and_finite_verb_is_refused(line, term):
    pad = (
        "Civil courts evaluate pleadings, documentary evidence, and witness testimony before issuing orders. "
        "Appellate panels review legal questions raised by counsel in written briefs after judgment. "
        "Statutes and judicial opinions together shape how tribunals resolve commercial disputes."
    )
    kq, _ = sinh_tai_lieu(f"{pad}\n\n{line}")
    assert not _cau_dn(kq, term), f"Unexpected definition/flashcard for main clause {line!r}: {kq}"


def test_en_nine_slide_definitions_give_eighteen_questions():
    slide = """# Network Performance

Latency: Time taken for a packet to travel from source to destination.
Bandwidth: Maximum rate at which data can be sent across a link.
Throughput: Actual volume of payload delivered successfully per unit of time.
Jitter: Variation in arrival delay between consecutive packets in a stream.
Checksum: Small value used to detect accidental errors in transmitted frames.
Firewall: Security system that monitors incoming traffic for unauthorized access.
Router: Forwarding device that selects optimal paths across interconnected networks.
Protocol: Formal set of rules governing message syntax and timing between peers.
Packet loss: Fraction of transmitted datagrams failing to reach their intended target.
"""
    kq, _ = sinh_tai_lieu(slide)
    assert len(kq) == 18, f"Expected 18 questions from 9 slide definitions, got {len(kq)}: {kq}"


# --- Acceptance 2: Full English & Vietnamese slides (8+ valid, 6 refused) on own subjects ---
_EN_SLIDE_GOOD = [
    ("photosphere", "Photosphere: Visible luminous outer shell of a star that radiates thermal energy."),
    ("parallax", "Parallax: Apparent angular shift of a nearby star observed from two orbital positions."),
    ("event horizon", "Event horizon: Boundary surrounding a black hole beyond which light cannot escape."),
    ("redshift", "Redshift: Increase in observed wavelength caused by a celestial source moving away."),
    ("accretion disk", "Accretion disk: Rotating ring of gas and dust drawn inward toward a compact object."),
    ("nucleosynthesis", "Nucleosynthesis: Process used to fuse lighter atomic nuclei into heavier elements inside stellar cores."),
    ("roche limit", "Roche limit: Minimum orbital distance at which tidal forces tear apart a satellite."),
    ("chandrasekhar limit", "Chandrasekhar limit: Maximum mass supported by electron degeneracy pressure in a white dwarf."),
    ("cepheid variable", "Cepheid variable: Pulsating giant star whose brightness cycles regularly, a type of standard candle used to measure galactic distances."),
]

_EN_SLIDE_BAD = [
    "Solar flare: Astronomers recorded an intense burst of X-rays during the spring observation.",
    "Spectroscopy: Observatories often compare absorption lines against reference lamps after midnight.",
    "Spectral classes: Palomar, Keck, Paranal, Atacama, Greenwich.",
    "Stellar evolution: Molecular cloud -> Protostar -> Main sequence -> Red giant -> White dwarf.",
    "Atmospheric layers: Photosphere - Chromosphere - Transition region - Corona.",
    "Note: Photosphere measurements require calibrated filters to protect optical sensors from glare.",
]


def test_en_slide_valid_terms_kept_and_six_bad_lines_give_none():
    doc = "# Stellar Astrophysics\n\n" + "\n".join(line for _, line in _EN_SLIDE_GOOD) + "\n\n" + "\n".join(_EN_SLIDE_BAD)
    kq, _ = sinh_tai_lieu(doc)
    for term, _ in _EN_SLIDE_GOOD:
        assert _cau_dn(kq, term), f"Missing definition/flashcard for {term!r}"
    for bad in _EN_SLIDE_BAD:
        assert not _cau_tu_dong(kq, bad), f"Refused slide line produced question(s): {bad!r} -> {_cau_tu_dong(kq, bad)}"


_VI_SLIDE_GOOD = [
    ("kiến tạo mảng", "Kiến tạo mảng: Học thuyết mô tả chuyển động tương đối của các mảng thạch quyển trên bề mặt Trái Đất."),
    ("đới hút chìm", "Đới hút chìm: Ranh giới hội tụ nơi một mảng đại dương nặng hơn chìm xuống dưới mảng khác vào lớp phủ."),
    ("đá biến chất", "Đá biến chất: Loại đá hình thành khi đá ban đầu biến đổi cấu trúc dưới nhiệt độ và áp suất cao."),
    ("đá trầm tích", "Đá trầm tích: Loại đá hình thành từ sự tích tụ và nén chặt các hạt vật liệu qua hàng triệu năm."),
    ("đứt gãy nghịch", "Đứt gãy nghịch: Cấu trúc đứt gãy địa chất trong đó khối treo bị đẩy trượt lên phía trên khối nằm dưới."),
    ("chu trình thạch học", "Chu trình thạch học: Quá trình chuyển hóa liên tục giữa đá mácma, đá trầm tích và đá biến chất trong tự nhiên."),
    ("sóng địa chấn", "Sóng địa chấn: Dao động đàn hồi lan truyền qua các tầng đất đá khi năng lượng tích tụ được giải phóng."),
    ("biến chất khu vực", "Biến chất khu vực: Quá trình tái kết tinh khoáng vật trên diện rộng dưới áp suất và nhiệt độ cao trong vỏ Trái Đất."),
    ("khoáng vật silicat", "Khoáng vật silicat: Nhóm khoáng vật phổ biến nhất trong vỏ Trái Đất cấu tạo từ đơn vị tứ diện silic và oxy."),
]

_VI_SLIDE_BAD = [
    "Đới hút chìm: Các nhà địa chất thường đo đới hút chìm bằng mạng lưới cảm biến đáy biển.",
    "Thạch quyển: Chuyên gia địa vật lý theo dõi biến dạng bề mặt bằng vệ tinh định vị toàn cầu.",
    "Khoáng vật tạo đá: Thạch anh, Fenspat, Mica, Olivin, Pyroxen.",
    "Tiến hóa mácma: Bazan -> Anđezit -> Đaxit -> Riolit.",
    "Chuỗi phân dị: Olivin - Pyroxen - Amphibole - Biotit.",
    "Lưu ý: Sinh viên cần phân biệt rõ đứt gãy nghịch với nếp uốn khi quan sát mẫu đá ngoài thực địa.",
]


def test_vi_slide_valid_terms_kept_and_six_bad_lines_give_none():
    doc = "# Địa chất kiến tạo\n\n" + "\n".join(line for _, line in _VI_SLIDE_GOOD) + "\n\n" + "\n".join(_VI_SLIDE_BAD)
    kq, _ = sinh_tai_lieu(doc)
    for term, _ in _VI_SLIDE_GOOD:
        assert _cau_dn(kq, term), f"Missing Vietnamese definition/flashcard for {term!r}"
    for bad in _VI_SLIDE_BAD:
        assert not _cau_tu_dong(kq, bad), f"Refused Vietnamese slide line produced question(s): {bad!r} -> {_cau_tu_dong(kq, bad)}"


# --- Acceptance 3: Refused group-1 lines (list of names, chain, remark) also give no fill-in question ---
@pytest.mark.parametrize("pad,defn,refused", [
    (
        _EN_PAD_ASTRO,
        "Cepheid variable: Pulsating giant star whose brightness varies in a predictable cycle for distance calibration.",
        "Catalog stars: Blue supergiant, Cepheid variable, Neutron pulsar, Red dwarf, White dwarf.",
    ),
    (
        _EN_PAD_ASTRO,
        "Photosphere: Visible luminous outer shell of a star that radiates thermal energy into space.",
        "Solar structure: Stellar core -> Radiative zone -> Convective envelope -> Photosphere -> Outer corona.",
    ),
    (
        _EN_PAD_ASTRO,
        "Accretion disk: Rotating ring of gas and dust spiraling inward toward a compact gravitational object.",
        "Note: Observatories inspect the accretion disk across ultraviolet and infrared wavelengths during observational campaigns.",
    ),
    (
        _VI_PAD_GEO,
        "Đá trầm tích: Loại đá hình thành từ sự tích tụ và nén chặt các hạt vật liệu qua hàng triệu năm.",
        "Mẫu đá thực hành: Đá hoa cương, Đá trầm tích, Đá phiến sét, Đá bazan, Đá cuội kết.",
    ),
    (
        _VI_PAD_GEO,
        "Sóng địa chấn: Dao động đàn hồi lan truyền qua các tầng đất đá khi năng lượng tích tụ được giải phóng.",
        "Lan truyền sóng: Tâm chấn động đất -> Sóng địa chấn -> Trạm quan trắc -> Biểu đồ ghi chấn.",
    ),
    (
        _VI_PAD_GEO,
        "Đứt gãy nghịch: Cấu trúc đứt gãy địa chất trong đó khối treo bị đẩy trượt lên phía trên khối nằm dưới.",
        "Lưu ý: Kỹ thuật viên địa chất xác định đứt gãy nghịch qua độ dốc mặt trượt trên bản đồ địa hình.",
    ),
])
def test_refused_group1_lines_give_no_fill_in_question(pad, defn, refused):
    kq, _ = sinh_tai_lieu(f"{pad}\n\n{defn}\n\n{refused}")
    leaked = _cau_tu_dong(kq, refused)
    assert not leaked, f"Refused group-1 line produced fill-in/question: {refused!r} -> {leaked}"
