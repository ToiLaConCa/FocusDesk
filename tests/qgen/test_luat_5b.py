"""Tests for qgen rule group 5b: whole-word verb boundaries, grammar-based index letters, term-only answers, and citations."""
import pytest
from backend.qgen import en, sinh_tai_lieu

_EN_PAD_NET = (
    "Computer networks rely on layered protocols to move datagrams reliably across physical links. "
    "Switches forward frames within a local segment using hardware addresses stored in memory. "
    "Network engineers inspect traffic logs when diagnosing latency spikes across routers."
)
_EN_PAD_CHEM = (
    "Analytical chemistry determines quantitative composition across aqueous solutions and solid precipitates. "
    "Technicians calibrate spectrophotometers and analytical balances before recording molar absorbance. "
    "Reproducible titrations require standardized reagents and clean borosilicate glassware."
)
_EN_PAD_BIO = (
    "Cellular biology examines the metabolic pathways across the organelles and the semi-permeable membranes of living cells. "
    "Microscopes resolve the stained structures inside eukaryotic tissues during routine laboratory assays. "
    "Biochemists measure reaction rates under a controlled temperature and with a buffered pH solution."
)
_VI_PAD_NET = (
    "Mạng máy tính truyền tải dữ liệu qua nhiều tầng giao thức từ tầng vật lý đến tầng ứng dụng. "
    "Bộ định tuyến là thiết bị chuyển tiếp gói tin giữa các mạng con dựa vào bảng định tuyến hiện hành. "
    "Quản trị viên theo dõi lưu lượng truyền dẫn để phát hiện điểm nghẽn kịp thời."
)


def _cau_dn(kq, tu_khoa=None):
    res = [q for q in kq if q["dang"].split(",")[0] in ("định nghĩa", "thẻ nhớ")]
    if tu_khoa is None:
        return res
    tu = tu_khoa.lower()
    return [q for q in res if tu in q["dap_an"].lower() or tu in q["hoi"].lower()]


# --- 1. Whole-word verb boundary in DN and other patterns ---
@pytest.mark.parametrize("pad,line,expected_term,wrong_term", [
    (
        _EN_PAD_NET,
        "A local area network (LAN) is a computer network that interconnects devices within a limited building or campus.",
        "local area network",
        "local",
    ),
    (
        _EN_PAD_NET,
        "A wide area network (WAN) is a telecommunications network that extends over a large geographic region.",
        "wide area network",
        "wide",
    ),
    (
        _EN_PAD_NET,
        "A storage area network (SAN) is a dedicated high-speed network that provides block-level access to shared storage.",
        "storage area network",
        "storage",
    ),
    (
        _EN_PAD_CHEM,
        "Thermal isolation is a physical barrier that prevents heat transfer between adjacent compartments inside a calorimeter.",
        "thermal isolation",
        "thermal",
    ),
    (
        _EN_PAD_CHEM,
        "Color meanshift is a clustering algorithm that iteratively shifts feature vectors toward local density maxima.",
        "color meanshift",
        "color",
    ),
])
def test_en_dn_verb_requires_word_boundary(pad, line, expected_term, wrong_term):
    kq, _ = sinh_tai_lieu(f"{pad}\n\n{line}")
    assert _cau_dn(kq, expected_term), f"Expected definition/flashcard for {expected_term!r}, got: {kq}"
    wrong_qs = [q for q in _cau_dn(kq) if wrong_term in (q["dap_an"].lower(), q["hoi"].lower().strip('what does “” mean?'))]
    assert not wrong_qs, f"Verb matched inside word {wrong_term!r}: {wrong_qs}"
    assert not any(f"“{wrong_term}”" in q["hoi"].lower() for q in _cau_dn(kq)), f"Truncated term asked: {kq}"


@pytest.mark.parametrize("line,term", [
    (
        "Cellular respiration occurs when living organisms oxidize glucose molecules inside mitochondria to release chemical energy.",
        "cellular respiration",
    ),
    (
        "Active transport involves moving dissolved solutes across biological membranes against an electrochemical concentration gradient.",
        "active transport",
    ),
])
def test_en_dn_lookahead_verbs_still_work(line, term):
    kq, _ = sinh_tai_lieu(f"{_EN_PAD_BIO}\n\n{line}")
    assert _cau_dn(kq, term), f"Lookahead DN failed for {term!r}: {kq}"


def test_vi_dn_whole_word_verbs():
    doc = (
        f"{_VI_PAD_NET}\n\n"
        "Mạng cục bộ là mạng máy tính kết nối các thiết bị trong phạm vi một tòa nhà hoặc khuôn viên.\n"
        "Mạng diện rộng là hệ thống truyền thông kết nối các mạng con trên phạm vi địa lý rộng lớn."
    )
    kq, _ = sinh_tai_lieu(doc)
    assert _cau_dn(kq, "mạng cục bộ")
    assert _cau_dn(kq, "mạng diện rộng")


# --- 2. Grammar-based _VAR_INDEX_EN (no hardcoded topic words) ---
def test_var_index_en_has_no_topic_words():
    from backend.qgen import sinh_cau_hoi
    pat = sinh_cau_hoi._VAR_INDEX_EN.pattern.lower()
    for word in ("vitamin", "chlorophyll", "hepatitis", "type", "group", "class"):
        assert word not in pat, f"Topic word {word!r} should not be in _VAR_INDEX_EN: {pat}"


@pytest.mark.parametrize("phrase", [
    "a backup plan b for emergencies",
    "a rare nutrient vitamin k for clotting",
    "a contingency tier c for operations",
    "an alternative option d during fallback",
    "a revised phase b in clinical trials",
    "a historical model t from early manufacturing",
])
def test_var_index_en_ignores_letter_behind_noun(phrase):
    from backend.qgen import sinh_cau_hoi
    assert not sinh_cau_hoi._VAR_INDEX_EN.search(phrase), f"Letter behind noun falsely matched as index: {phrase!r}"


@pytest.mark.parametrize("phrase", [
    "the coefficient for k in the matrix",
    "the pressure at i inside the vessel",
    "the value of b during steady flow",
    "the entry in row, j across columns",
    "the sum x = k + 1 in the loop",
    "the pair i and j in the grid",
    "either b or c in the expression",
    "the index the k in the sequence",
])
def test_var_index_en_matches_index_letter_by_grammar(phrase):
    from backend.qgen import sinh_cau_hoi
    assert sinh_cau_hoi._VAR_INDEX_EN.search(phrase), f"Index letter not matched in {phrase!r}"


def test_var_index_en_keeps_name_terms_and_drops_index_vars_end_to_end():
    doc = (
        f"{_EN_PAD_NET}\n\n"
        "PlnBb is a contingency plan b that network operators activate during fiber backbone failures.\n"
        "OptDb is a resilient option d that routing daemons select under severe congestion.\n"
        "LnXk is the bandwidth allocation for k in a multi-tenant backbone link."
    )
    kq, _ = sinh_tai_lieu(doc)
    assert _cau_dn(kq, "plnbb"), f"Valid name with noun+letter dropped: {kq}"
    assert _cau_dn(kq, "optdb"), f"Valid name with noun+letter dropped: {kq}"
    assert not [q for q in kq if "lnxk" in q["dap_an"].lower() or "lnxk" in q["hoi"].lower()], f"Index variable leaked: {kq}"


# --- 3. Bare verbs, noun + participle behind it, and citation lines ---
@pytest.mark.parametrize("doc,bad_verb", [
    (
        f"{_EN_PAD_BIO}\n\n"
        "Innate immunity is the rapid defense system protecting host tissues against invading microbes. "
        "Innate immunity uses barriers. Innate immunity uses phagocytes. Innate immunity uses cytokines. "
        "Innate immunity uses complement. Innate immunity uses antimicrobial peptides. "
        "Enzymes **phosphorylate** substrates. Kinases **phosphorylate** receptors. Catalysts **phosphorylate** proteins. Cofactors **phosphorylate** lipids.\n"
        "Innate immunity deploys specialized antimicrobial polypeptides that phosphorylate and disrupt bacterial cell membranes.",
        "phosphorylate",
    ),
    (
        f"{_EN_PAD_NET}\n\n"
        "Packet filtering is the selective inspection of network headers against security rules. "
        "Packet filtering checks ports. Packet filtering checks addresses. Packet filtering checks flags. "
        "Packet filtering logs drops. Packet filtering enforces policy. "
        "Firewalls **filter** traffic. Gateways **filter** packets. Proxies **filter** requests. Routers **filter** frames.\n"
        "Perimeter firewalls are security appliances that filter and inspect network packets across gateways.",
        "filter",
    ),
    (
        f"{_EN_PAD_CHEM}\n\n"
        "Enzyme kinetics is the quantitative study of reaction rates catalyzed by biological proteins. "
        "Enzyme kinetics measures velocity. Enzyme kinetics tracks affinity. Enzyme kinetics models saturation. "
        "Enzyme kinetics tests inhibitors. Enzyme kinetics compares cofactors. "
        "Enzymes **catalyze** reactions. Catalysts **catalyze** synthesis. Proteins **catalyze** cleavage. Metals **catalyze** oxidation.\n"
        "Catalytic enzymes are specialized proteins that catalyze and regulate chemical reactions inside cells.",
        "catalyze",
    ),
])
def test_bare_verb_is_not_an_answer(doc, bad_verb):
    kq, _ = sinh_tai_lieu(doc)
    bad = [q for q in kq if q["dap_an"].lower() == bad_verb]
    assert not bad, f"Bare verb {bad_verb!r} used as answer: {bad}"


def test_noun_with_participle_behind_is_not_an_answer():
    doc_en = (
        f"{_EN_PAD_BIO}\n\n"
        "The brain contains a curved structure called the hippocampus located in the temporal lobe for memory consolidation.\n"
        "Eukaryotic cells contain an organelle called a ribosome attached to the endoplasmic reticulum during synthesis.\n"
        "A membrane composed of phospholipids is a selective barrier regulating cellular ion transport."
    )
    kq_en, _ = sinh_tai_lieu(doc_en)
    for q in kq_en:
        ans = q["dap_an"].lower()
        assert "located" not in ans and "attached" not in ans and "composed" not in ans, (
            f"Noun with trailing participle used as answer: {q}"
        )

    doc_vi = (
        f"{_VI_PAD_NET}\n\n"
        "Não bộ chứa một vùng được gọi là hồi hải mã nằm ở thùy thái dương giữ vai trò ghi nhớ thông tin."
    )
    kq_vi, _ = sinh_tai_lieu(doc_vi)
    for q in kq_vi:
        assert "nằm" not in q["dap_an"].lower(), f"Trailing verb/participle in VI answer: {q}"


@pytest.mark.parametrize("doc,frag", [
    (
        f"{_EN_PAD_NET}\n\n"
        "**Office of the Keeper of the Lighthouses** is a public bureau supervising the lamps and foghorns along the northern coast.\n"
        "N.C. Department of the Harbours. “Office of the Keeper of the Lighthouses.” Accessed November 2013. http://www.example.org/",
        "accessed november 2013",
    ),
    (
        f"{_EN_PAD_NET}\n\n"
        "https://en.wikipedia.org/wiki/Local_area_network",
        "wikipedia",
    ),
    (
        f"{_EN_PAD_NET}\n\n"
        "www.example.org/networking/backbone-routing",
        "example.org",
    ),
    (
        f"{_EN_PAD_NET}\n\n"
        "**Reserve Liquidity Guidelines** is a regulatory framework governing short-term capital buffers.\n"
        "National Banking Commission. “Reserve Liquidity Guidelines.” Accessed March 2019.",
        "accessed march 2019",
    ),
    (
        f"{_VI_PAD_NET}\n\n"
        "**Chuẩn bảo mật mạng nội bộ** là bộ quy tắc kiểm soát truy cập trong doanh nghiệp.\n"
        "Cục An toàn Thông tin. “Chuẩn bảo mật mạng nội bộ.” Truy cập tháng 11 năm 2022. https://example.vn/tai-lieu",
        "truy cập tháng 11 năm 2022",
    ),
    (
        f"{_VI_PAD_NET}\n\n"
        "https://example.vn/mang-may-tinh/bo-dinh-tuyen",
        "example.vn",
    ),
])
def test_citation_lines_and_bare_urls_give_no_question(doc, frag):
    kq, _ = sinh_tai_lieu(doc)
    leaked = [q for q in kq if frag in (q["hoi"] + " " + q["dap_an"] + " " + q["nguon"]).lower()]
    assert not leaked, f"Citation/URL leaked question: {leaked}"
