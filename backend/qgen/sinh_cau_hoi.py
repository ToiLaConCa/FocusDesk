"""Sinh câu hỏi mức GHI NHỚ từ tài liệu tiếng Việt hoặc tiếng Anh, offline, theo luật. Nguyên tắc: thà ít câu mà chắc.

0 kiểm tra đầu vào -> 1 tách câu, gom câu liên kết -> 2 tìm thuật ngữ qua 4 lớp lọc -> 3 áp mẫu -> 4 đáp án nhiễu -> 5 cổng chất lượng
Chạy: python3 -m bo_sinh_cau_hoi bai_giang.pptx        (nhận .txt .md .docx .pptx .pdf)
"""
import heapq, random, re, threading, unicodedata
from collections import Counter, defaultdict, namedtuple
from . import vi, en
from .ba_phan import ThuatNgu, chon, diem_tu_khoa
from .khung_chu import mo_khung, smartart
from .loc_rac import cau_rac

L = vi                                                              # gói ngôn ngữ đang dùng; lõi bên dưới không biết gì về ngôn ngữ
KHOA = threading.Lock()                                             # L là biến chung, nên mỗi lúc chỉ sinh cho một tài liệu

BIEN = re.compile(r"(?<![\w-])([A-Za-z])(?=\s*(?:[=∈∉⊂⊆⊇<>≤≥≠:→∪∩]|\([A-Za-z0-9]\)))")
Nhom = namedtuple("Nhom", "muc cau goc boi_canh")   # goc: các câu tạo thành một ý; boi_canh: câu trước phải hiện kèm khi hỏi

# ---------- 0. kiểm tra đầu vào: tài liệu bất kì ----------
CHU_VIET = set("ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ")
CODE = re.compile(r"[{};]\s*$|=>|::|</?\w+[^>]*>|^\s*(import |from \w+ import|def \w+\(|class \w+\s*[(:{]|public |private |#include|return\b.*[;)]$|(for|if|while|print|printf)\s*\(|System\.|cout)|"
                  r"\w+\([^)]*\)\s*[;{]|^\s*[\w.]+\s*=\s*\S")
def ngon_ngu(s):
    """'vi', 'en' hoặc None. Tiếng Việt: trên 10% chữ cái có dấu riêng. Tiếng Anh: trên 18% là hư từ tiếng Anh."""
    chu = [c for c in s.lower() if c.isalpha()]
    if not chu: return None
    if sum(c in CHU_VIET for c in chu) / len(chu) >= .10: return "vi"
    w = re.findall(r"[a-z]+", s.lower())
    return "en" if w and sum(x in en.HU_CHUC for x in w) / len(w) >= .18 else None

_URL_DONG = re.compile(r"^\s*(?:https?://|www\.)\S+\s*$", re.I)

def chuan_bi(vb):
    """Bỏ dòng code, bảng số; tách phần tiếng Việt và phần tiếng Anh. Trả về ({'vi': ..., 'en': ...}, thống kê)."""
    ra, tk, nn = defaultdict(list), Counter(), None
    dong = vb.splitlines()
    for i, d in enumerate(dong):
        k = re.sub(r"\s", "", d.replace("**", "")); n = len(d.split())
        if _URL_DONG.match(d) or (len(k) > 8 and (sum(c.isalpha() for c in k) / len(k) < .6 or CODE.search(d))): tk["bỏ"] += n; continue
        if n >= 6:
            m = ngon_ngu(d); tk[m or "khác"] += n
            if m and m != nn: ra[m].append(""); nn = m              # dòng không rõ ngôn ngữ (nhiều tên riêng) thì theo dòng trước
        elif nn is None and n: nn = ngon_ngu(d) or next((x for x in map(ngon_ngu, dong[i + 1:i + 12]) if x), None)
        ra[nn].append(d)
    return {x: "\n".join(t) for x, t in ra.items() if x}, tk

def chia_phan(t, toi_da=2500):
    ra, dem, dong = [[]], 0, t.splitlines()
    for i, d in enumerate(dong):
        tieu_de = d.startswith("#") or d.strip() and len(d.split()) <= 10 and d.strip()[-1] not in ".!?;:," and (i == 0 or not dong[i - 1].strip())
        if (dem > toi_da and (tieu_de or dem > 2 * toi_da)) and ra[-1]: ra.append([]); dem = 0
        ra[-1].append(d); dem += len(d.split())
    if len(ra) > 1 and dem < 400: cuoi = ra.pop(); ra[-1] += cuoi
    return ["\n".join(x) for x in ra]

def sinh_tai_lieu(vb, nguong=42, k=40, tien_do=None):
    """Điểm vào cho tài liệu bất kì: trả về (câu hỏi, lời nhắn cho người dùng). tien_do(xong, tổng) được gọi sau mỗi phần."""
    with KHOA: return _sinh_tai_lieu(vb, nguong, k, tien_do or (lambda xong, tong: None))

def _tach_ky_hieu_bo(vb):
    """Trích tên biến/định danh từ các dòng code hoặc công thức bị chuan_bi loại bỏ."""
    code_ids, formula_syms = set(), set()
    for d in vb.splitlines():
        k = re.sub(r"\s", "", d.replace("**", ""))
        is_code = bool(CODE.search(d))
        is_sym = len(k) > 8 and sum(c.isalpha() for c in k) / len(k) < .6
        if not (is_code or is_sym):
            continue
        if is_code:
            for pat in (r"\b(?:class|def)\s+([A-Za-z_]\w*)", r"^\s*([A-Za-z_]\w*)\s*=", r"\b([A-Za-z_]\w*)\(", r"\b([A-Za-z_]\w*)\.[A-Za-z_]\w*"):
                for m in re.findall(pat, d):
                    if len(m) > 1:
                        code_ids.add(m.lower())
        if "=" in d and is_sym:
            for m in re.findall(r"\b([A-Za-z][A-Za-z0-9_]{1,6})\b", d):
                formula_syms.add(m.lower())
    return code_ids, formula_syms

def _sinh_tai_lieu(vb, nguong, k, tien_do):
    global L
    vb = lam_sach(vb); phan, tk = chuan_bi(vb); kq, tong = [], tk["vi"] + tk["en"]
    bo_ids = _tach_ky_hieu_bo(vb)
    if tong + tk["khác"] < 40 <= tk["bỏ"]: return [], "Tài liệu này chủ yếu là code, công thức hoặc bảng số, chưa có câu giải thích để ra câu hỏi. Hãy thêm slide có lý thuyết, hoặc bấm Thêm câu để tự nhập."
    if tong + tk["khác"] < 40: return [], "Gần như không có chữ để đọc. Nếu là PDF ảnh quét thì cần nhận dạng chữ (OCR) trước."
    viec = [(m, p) for m, t in phan.items() if tk[m] >= 40 or tk[m] >= .5 * tong for p in chia_phan(t)]
    try:
        for i, (m, p) in enumerate(viec, 1):
            L = {"vi": vi, "en": en}[m]; kq += [dict(x, ngon_ngu=m) for x in sinh(p, nguong, 1, k, bo_ids=bo_ids)[0]]; tien_do(i, len(viec))
    finally: L = vi
    kq.sort(key=lambda x: -x["diem"])                       # k là giới hạn cho mỗi phần khoảng 2500 từ
    if tk["khác"] > tong: return kq, "Phần lớn tài liệu không phải tiếng Việt hay tiếng Anh. Hãy nhập câu hỏi bằng tay."
    mat_do = 1000 * len(kq) / max(1, tong)
    if len(kq) < 3 or mat_do < 2: return kq, "Tài liệu ít câu định nghĩa hoặc nêu sự kiện rõ ràng, nên tạo được ít câu. Nên nhập thêm bằng tay."
    return kq, f"Tạo được {len(kq)} câu từ {tong} từ" + (f", đã bỏ {tk['bỏ']} từ thuộc code, công thức hoặc bảng số" if tk["bỏ"] else "") + ". Hãy xem lại trước khi ôn."

# ---------- 1. tách câu, gom câu liên kết ----------
CHUOI_DN2 = re.compile(r"(?:\s[-–—]|[-–—]\s|->|-->|=>|→|⇒|⟶|↔)")
MUI_TEN_DN2 = re.compile(r"(?:->|-->|=>|→|⇒|⟶|↔)")
DONG_TU_DN2 = re.compile(r"\b(là|gồm|bao gồm|dùng để|giúp|cho phép|do|được|có|tạo|chứa|gây|is|are|was|were|means|refers|used|consists|contains|provides|allows|involves|occurs|which|that)\b", re.I)
THAM_KHAO_DN = re.compile(
    r"\([^():]{2,40}:\s*[^(),]{2,50},\s*(?:1\d{3}|20\d{2})\)"
    r"|\b(?:pp?\.|vol\.|eds?\.|isbn|doi|nxb|nhà xuất bản)\s*[:.]?\s*[\dA-Za-zÀ-ỸĐ]"
    r"|https?://|www\.|\b(?:trang|tr\.|tập|số)\s*\d+\b",
    re.I,
)

_NHAN_Y = re.compile(r"^(?:An? |The )?(?P<x>[^,;:“”\"–—]{2,50}?)(?:\s*\([^)]{2,60}\))?\s*(?::|–|—| - )\s*(?P<y>.+)$")
_NHAN_Y_COLON = re.compile(r"^(?:An? |The )?(?P<x>[^,;:“”\"—]{2,55}?)(?:\s*\([^)]{2,60}\))?\s*:\s*(?P<y>.+)$")

def _y_la_chuoi_hoac_ds(y):
    """True khi vế sau dấu ':'/'-' là chuỗi mũi tên/gạch ngang, cặp khóa-giá trị, hay danh sách tên."""
    if MUI_TEN_DN2.search(y) or len(CHUOI_DN2.findall(y)) >= 2 or y.count(":") >= 2:
        return True
    tu_y = [w.strip(".,;:()[]\"'“”") for w in y.split()]
    tu_dai = [w for w in tu_y if len(w) >= 4 and w[0].isalpha()]
    if len(tu_dai) >= 3 and sum(w[0].isupper() for w in tu_dai) / len(tu_dai) >= 0.65 and not DONG_TU_DN2.search(y):
        return True
    muc = [p.strip() for p in re.split(r",\s*(?:và\s+|and\s+|or\s+)?|;\s*", y) if p.strip()]
    return len(muc) >= 3 and all(1 <= len(p.split()) <= 5 for p in muc) and not DONG_TU_DN2.search(y)

def dn2_hop_le(m):
    """Kiểm tra phần sau ':' hoặc '-' không phải danh sách tên, chuỗi mũi tên/gạch ngang, cặp khóa-giá trị hay tựa sách."""
    if not m or m.re not in (L.DN2, getattr(L, "_DN2_COLON", None)):
        return bool(m)
    return not _y_la_chuoi_hoac_ds(m["y"].strip())

_CO_DONG_TU_NHAN = re.compile(r"\b(is|are|was|were|has|have|had|là|có|gồm|bao gồm)\b", re.I)

def _dong_nhom1_tu_choi(c, code_ids=None):
    """Dòng bị nhóm 1 từ chối (chuỗi, nhận xét/ghi chú, danh sách tên sau nhãn, hoặc nhãn: câu khác) -> không sinh điền khuyết."""
    if MUI_TEN_DN2.search(c) or len(CHUOI_DN2.findall(c)) >= 2:
        return True
    m_dn = L.DN.match(c)
    if m_dn and L.la_nhan_mo_dau(L.chuan(m_dn["x"])):
        return True
    m_ny = _NHAN_Y_COLON.match(c) or _NHAN_Y.match(c)
    if m_ny:
        x = L.chuan(m_ny["x"])
        if L.la_nhan_mo_dau(x):
            return True
        if x not in L.NHAN and len(x.split()) <= 5 and not _CO_DONG_TU_NHAN.search(m_ny["x"]) and not L.KHONG_LA.search(m_ny["x"]):
            if _y_la_chuoi_hoac_ds(m_ny["y"].strip()):
                return True
            if (getattr(L, "_DN2_COLON", L.DN2).match(c) or L.DN2.match(c)) and not khop_dn_sach(c, code_ids=code_ids) and (
                (L is en and en._y_cau_khac(m_ny["y"].strip()))
                or (L is vi and vi._y_noi_chuyen_khac(x, m_ny["y"].strip()))
            ):
                return True
    return False

def _chi_so_sanh(c):
    """None: vế định nghĩa không mở bằng phép so sánh. False: chỉ có so sánh ("giống như Y"), người học phải biết Y mới hiểu.
    Match: sau phép so sánh còn nêu loại và đặc điểm (", một cấu trúc dữ liệu mà ..."), nên giữ cả câu."""
    m = L.DN.match(c) or L._DN2_COLON.match(c) or L.DN2.match(c)
    if not m or not L.SO_SANH.match(m["y"]):
        return None
    ve = re.split(r"\s*[,;—–]\s*", m["y"], maxsplit=1)
    if len(ve) < 2 or len(ve[1].split()) < 6 or not L.MO_LOAI.match(ve[1]) or not L.khop_dn(c[:m.start("y")] + ve[1]):
        return False
    return m

def _la_ds_tran(y):
    """True khi cả vế sau chỉ là danh sách tên ("giấy dó, lụa, thẻ tre và phiến gỗ"): nó kể ra chứ không định nghĩa."""
    muc = _tach_chuoi_ds(y.strip(" .;"))
    return len(muc) >= 3 and all(len(x.split()) <= 5 and L.danh_tu_rong([w.lower() for w in L.tach(L.BO_MAO_TU.sub("", x))]) for x in muc)

def khop_dn_sach(c, code_ids=None):
    ss = _chi_so_sanh(c)
    if ss is False:
        return None
    m = ss or L.khop_dn(c, code_ids=code_ids)
    if m and (L.Y_GIAO_BAI.match(m["y"]) or _la_ds_tran(m["y"])):
        return None
    if not m or THAM_KHAO_DN.search(m["y"]):
        return None
    return m if dn2_hop_le(m) else None

_TRUOC_TEN_EN = (
    en._EN_DET | en._EN_PREP_CONJ | en._EN_AUX_FINITE | en._EN_LINK_FINITE
    | {"that", "which", "who", "whom", "whose", "where", "when", "why", "how", "if", "whether", "because", "although", "though", "since", "while", "whereas", "unless", "until"}
)
_TRUOC_TEN_VI = {
    "của", "và", "hay", "hoặc", "nhưng", "mà", "ở", "tại", "trong", "ngoài", "trên", "dưới", "giữa", "về", "cho", "từ",
    "với", "theo", "bằng", "như", "khi", "nếu", "vì", "do", "bởi", "để", "nên", "thì", "rằng", "là", "gồm", "các",
    "những", "một", "mỗi", "mọi", "này", "đó", "kia", "ấy", "được", "bị", "người", "nước", "ông", "bà", "tên", "tiếng", "gốc", "chữ",
}
_VI_NGU_VI = re.compile(r"\b(?:là|có|gồm|bao gồm|được|bị|sẽ|đã|đang|phát sinh|hoạt động|xảy ra|tạo|gây|chứa|giúp)\b", re.I)
_CAU_DOC_LAP_VI = re.compile(r"^[A-ZÀ-ỸĐ][^\s,;.]*(?:\s+[^\s,;.]*){0,4}\s+(?:là|có|gồm|bao gồm|được|bị|sẽ|đã|đang)\b")
_VI_NGU_EN = re.compile(r"\b(?:is|are|was|were|has|have|had|can|could|will|would|may|might|must|occurs?|involves?|consists?|requires?|contains?|provides?|allows?|causes?|produces?|creates?|forms?)\b", re.I)
_CAU_DOC_LAP_EN = re.compile(r"^[A-Z][a-z]+(?:\s+[A-Za-z]+){0,3}\s+(?:is|are|was|were|has|have|had|can|could|will|would|may|might|must|occurs?|involves?|consists?|requires?|contains?|provides?|allows?|causes?|produces?|creates?|forms?)\b")
_MO_MENH_DE_EN = {
    "the", "a", "an", "this", "that", "these", "those", "each", "every", "some", "many", "most", "all",
    "when", "if", "while", "although", "because", "since", "in", "on", "at", "for", "during", "after",
    "before", "under", "however", "therefore", "thus", "it", "they", "such",
}
_MO_MENH_DE_VI = {
    "các", "những", "một", "mỗi", "mọi", "khi", "nếu", "trong", "theo", "sau", "trước", "do", "vì",
    "để", "tuy", "ngoài", "nó", "chúng", "đây", "đó", "hệ", "quá", "định", "hiện",
}
_PREP_TEN_EN = {"of", "by", "in", "at", "from", "with", "to", "for", "on", "as", "into"}
_PREP_TEN_VI = {"của", "từ", "ở", "tại", "theo", "bởi", "do", "với", "cho"}
_DONG_TU_RONG_VI = re.compile(
    r"\b(?:là|có|gồm|bao gồm|được|bị|sẽ|đã|đang|bằng|tạo|gây|sinh|làm|cho|chứa|giúp|tăng|giảm|đo|tính|phát|xảy|diễn|hoạt|chuyển|biến|thu|giải|quan sát|nghiên cứu|xác định|chỉ ra|phân tích|tổng hợp)\b",
    re.I,
)
_ENDS_WITH_MARK = re.compile(r"[.!?][\"”’')]*$")

_DET_EN = {"a", "an", "the", "this", "that", "these", "those", "its", "their", "his", "her", "my", "our", "your", "each", "every", "some", "any", "such", "another"}
_DET_VI = {"các", "những", "một", "mỗi", "mọi"}

def _cau_dut_giua(c):
    """True khi câu bị mất công thức/tên riêng ở giữa nên câu sau nối liền không dấu chấm (từ nhỏ + Chữ hoa mở mệnh đề mới)."""
    if len(c) > 500: return True                                    # dài hơn mọi câu được hỏi; xét từng chữ hoa trong đó thì chậm theo bình phương
    cuoi = 0
    for m in re.finditer(r"\s+", c):
        tu, cuoi = c[cuoi:m.start()], m.end()
        if m.start() == 0 or m.end() >= len(c):
            continue
        ch_tr, ch_sau = c[m.start() - 1], c[m.end()]
        if not (ch_tr.islower() and ch_tr.isalpha() and ch_sau.isupper() and ch_sau.isalpha()):
            continue
        if m.end() + 1 < len(c) and c[m.end() + 1].isalpha() and not c[m.end() + 1].islower():
            continue
        prev = tu.strip(".,;:()\"'“”").lower()
        if not tu[0].islower():
            continue
        left, right = c[:m.start()].strip(), c[m.end():].strip()
        if not _ngoac_can_bang(left) or len(left.split()) < 3 or len(right.split()) < 3:
            continue
        first_r = right.split()[0].strip(".,;:()\"'“”").lower()
        if L is en:
            left_pred = bool(_VI_NGU_EN.search(left) or en._co_menh_de_chinh(left))
            if not left_pred:
                continue
            right_clause = bool(en._co_menh_de_chinh(right) or _CAU_DOC_LAP_EN.match(right))
            if not right_clause:
                continue
            if first_r in _MO_MENH_DE_EN or (prev in (en._EN_KET_DUT - _PREP_TEN_EN - _DET_EN)):
                return True
            if prev in _PREP_TEN_EN and en._co_menh_de_chinh(re.split(r"\s+to\s", right, maxsplit=1)[0]):          # "by Ada Lovelace to help readers see ..." không đứt
                return True
        else:
            if prev == "là" and re.search(r"\bgọi\s+là$", left, re.I):
                continue
            left_pred = bool(_DONG_TU_RONG_VI.search(left))
            if not left_pred:
                continue
            right_clause = bool(vi._ve_co_vi_ngu_vi(right) or _CAU_DOC_LAP_VI.match(right) or (first_r in _MO_MENH_DE_VI and _DONG_TU_RONG_VI.search(right)))
            if not right_clause:
                continue
            if first_r in _MO_MENH_DE_VI or (prev in (vi._VI_KET_DUT - _PREP_TEN_VI - _DET_VI)):
                return True
    return False

def _cau_mat_dau_cau(vb):
    """Trả về tập (muc, cau) các câu kết dòng không có dấu kết câu khi văn xuôi xung quanh có dùng dấu kết câu."""
    dong = [d.strip() for d in vb.splitlines()]
    ro = any(d.startswith("# ") for d in dong)
    dau_dong_re = re.compile(r"^\s*([*•–\-+]|\d+[.)])\s+")
    secs = defaultdict(list)
    muc, i = "", 0
    kn, thu = None, 9
    while i < len(dong):
        raw = dong[i]
        d = raw.strip("\t#*•–- ")
        if not d:
            i += 1; continue
        trong_truoc = i == 0 or not dong[i - 1]
        trong_sau = i + 1 >= len(dong) or not dong[i + 1]
        if raw.startswith("#") or (not ro and len(d.split()) <= 10 and d[-1] not in ".!?;:," and (trong_truoc or trong_sau) and not khop_dn_sach(d)):
            muc = d; kn, thu = khai_niem(d), 0; i += 1; continue
        if kn and thu < 2 and ghep_tieu_de(kn, d, thu):
            kn = None; i += 1; continue
        thu += 1
        if d.endswith(":"):
            j, muc_ds = i + 1, []
            co_dau = j < len(dong) and bool(dau_dong_re.match(dong[j]))
            while j < len(dong) and dong[j] and len(dong[j].split()) <= 14 and not dong[j].endswith(":") \
                  and (not co_dau or dau_dong_re.match(dong[j])) and not (j + 1 < len(dong) and dong[j + 1].startswith(dong[j] + " ")):
                muc_ds.append(dong[j]); j += 1
            if len(muc_ds) >= 2:
                i = j; continue
            hd = d[:-1].strip()
            if not ro and hd and len(hd.split()) <= 5 and (trong_truoc or trong_sau) and not khop_dn_sach(d) \
               and (_MUC_BO_QUA.match(hd) or (not L.P_VIDU.match(hd) and not re.search(r"\b(?:following|below|sau đây|như sau)$", hd, re.I)
                    and (trong_sau or (i + 1 < len(dong) and dong[i + 1] and dong[i + 1][0].isupper())))):
                muc = hd; kn, thu = khai_niem(hd), 0; i += 1; continue
        is_bullet = bool(dau_dong_re.match(raw))
        secs[muc].append((is_bullet, d))
        i += 1
    dut = set()
    for sec_muc, lines in secs.items():
        prose_lines = [d for is_b, d in lines if not is_b and len(d.split()) >= 5]
        if len(prose_lines) < 2:
            continue
        n_ended = sum(bool(_ENDS_WITH_MARK.search(d)) for d in prose_lines)
        n_sents = sum(len(re.findall(r"[.!?](?:\s|$)", d)) for d in prose_lines)
        is_prose = n_sents >= 2 and (n_ended / len(prose_lines) >= 0.6 or (len(prose_lines) == 2 and n_ended == 1))
        if not is_prose:
            continue
        for is_b, d in lines:
            if is_b or _ENDS_WITH_MARK.search(d):
                continue
            d_tmp = L.VIET_TAT_CHAM.sub(lambda m: m[1] + "\u2024", d) if L.VIET_TAT_CHAM else d
            parts = [p.replace("\u2024", ".").strip() for p in re.split(r"(?<=[.!?])\s+(?=[“\"(]?(?:[A-ZÀ-ỸĐ]|[a-z][A-Z]))", d_tmp) if p.strip()]
            if parts and not _ENDS_WITH_MARK.search(parts[-1]):
                for p in _tach_cau_dinh(parts[-1]):
                    dut.add((sec_muc, p))
    return dut

def _cau_bi_dut(c, goc, muc, dut_cau):
    """True khi câu bị đứt cuối, đứt giữa (mất công thức/tên) hoặc thiếu dấu kết câu giữa văn xuôi."""
    if L.cau_ket_dut(c) or (goc and L.cau_ket_dut(goc[-1])):
        return True
    if _cau_dut_giua(c) or (goc and _cau_dut_giua(goc[-1])):
        return True
    return bool(dut_cau and any((muc, g) in dut_cau for g in goc))

_CUM_CUOI = re.compile(r",\s*(?!(?:and|or|và|hoặc|hay)\b)([^,;:]+)$", re.I)

def _cau_nua(nh, dut_cau):
    """True khi câu gốc không đủ để hỏi theo chiều nào: chỉ có mệnh đề phụ, hoặc danh sách ở cuối dừng giữa chừng."""
    if "," not in nh.cau and L.MENH_DE_PHU.match(nh.cau) and not L.MENH_DE_CHINH.search(nh.cau):
        return True
    m = _CUM_CUOI.search(nh.cau)
    return bool(m and len(L.tach(m[1])) == 1 and any((nh.muc, g) in dut_cau for g in nh.goc))

def _tach_cau_dinh(c):
    """Tách hai câu dính liền nhau (chữ thường rồi khoảng trắng rồi chữ hoa bắt đầu câu mới)."""
    cuoi = 0                                                        # chỗ bắt đầu của từ liền trước khoảng trắng
    for m in re.finditer(r"\s+", c):
        tu, cuoi = c[cuoi:m.start()], m.end()
        if m.start() == 0 or m.end() >= len(c):
            continue
        ch_tr, ch_sau = c[m.start() - 1], c[m.end()]
        if not (ch_tr.islower() and ch_tr.isalpha() and ch_sau.isupper() and ch_sau.isalpha()):
            continue
        if m.end() + 1 < len(c) and c[m.end() + 1].isalpha() and not c[m.end() + 1].islower():
            continue
        prev = tu.strip(".,;:()\"'“”").lower()                      # xét từ này trước: tách cả câu ở mỗi khoảng trắng thì câu dài chạy mãi không xong
        if tu[0].isupper() or prev in (_TRUOC_TEN_EN if L is en else _TRUOC_TEN_VI):
            continue
        left = c[:m.start()].strip()
        right = c[m.end():].strip()
        if left.count("(") != left.count(")") or left.count('"') % 2 == 1 or left.count("“") != left.count("”"):
            continue
        lw = left.split()
        if len(lw) < 3 or len(right.split()) < 3:
            continue
        if L is en:
            if not _VI_NGU_EN.search(left):
                continue
            if en._co_menh_de_chinh(right) or _CAU_DOC_LAP_EN.match(right):
                return [left] + _tach_cau_dinh(right)
        else:
            dau = re.match(r"\w+", right)
            if not _VI_NGU_VI.search(left) or (dau and dau[0].isascii() and vi.hiem(dau[0].lower()) > .75):       # "phép chiếu Mercator là ...": tên đứng sau danh từ, không mở câu mới
                continue
            if _CAU_DOC_LAP_VI.match(right):
                return [left] + _tach_cau_dinh(right)
    return [c]

def _la_bien(t, bien):
    """'u', 'tập u', 'hàm f' là biến toán học. 'ngôn ngữ C', 'vitamin C' vẫn là thuật ngữ, dù bài có câu 'C = 5'."""
    return t in bien or (t.split()[-1] in bien and bool(L.KIEU_BIEN.match(t)))

def khai_niem(td):
    """Khái niệm mà tiêu đề nêu tên: '2.1 Khái niệm ngăn xếp (Stack)' -> 'ngăn xếp (Stack)'. Không chắc thì trả về None."""
    t = L.TD_SO.sub("", td); t = L.TD_DUOI.sub("", L.TD_DAU.sub("", t)).strip(" .:–-"); m = re.fullmatch(r"(?P<x>[^()/]{2,60}?) ?(?:[(/–-] ?(?P<g>[A-Za-z][A-Za-z /-]{1,40}?)\)?)?", t)
    if not m or L.TD_XAU.match(m["x"]): return None
    w = [x.lower() for x in L.tach(m["x"])]; x = L.chuan(m["x"])
    if not L.danh_tu_rong(w) or x in L.NHAN or (L.dac_trung(x) < .42 and not m["g"]): return None
    return m["x"].strip() + (f" ({m['g'].strip()})" if m["g"] else "")

def ghep_tieu_de(kn, d, thu):
    """Slide hay để khái niệm ở tiêu đề, dòng dưới là 'Là ...', 'Định nghĩa: ...' hoặc chỉ là cụm danh từ. Ghép lại thành câu đủ chủ ngữ."""
    if m := L.TD_NHAN.match(d):
        if khop_dn_sach(m["y"]): return m["y"]
        return L.ghep(kn, m["y"])
    if m := L.TD_LA.match(d): return L.ghep(kn, m["y"])
    if thu == 0 and L.cum_dinh_nghia(d) and L.chuan(kn.split(" (")[0]) not in d.lower(): return L.ghep(kn, d)

def tach_doan(vb):
    """[(mục, 'cau'|'ds', nội dung)]; dòng ngắn đứng riêng là tiêu đề; các dòng ngắn sau dấu ':' là danh sách."""
    dong = [d.strip() for d in vb.splitlines()]; kq, muc, i = [], "", 0; kn, thu = None, 9      # kn: khái niệm ở tiêu đề; thu: đang ở dòng thứ mấy dưới nó
    ro = any(d.startswith("# ") for d in dong)                       # slide, Word: biết chắc dòng nào là tiêu đề, không phải đoán
    while i < len(dong):
        d = dong[i].strip("\t#*•–- ")
        if not d: i += 1; continue
        trong_truoc = i == 0 or not dong[i - 1]; trong_sau = i + 1 >= len(dong) or not dong[i + 1]
        if dong[i].startswith("#") or (not ro and len(d.split()) <= 10 and d[-1] not in ".!?;:," and (trong_truoc or trong_sau) and not khop_dn_sach(d)):
            muc = d; kn, thu = khai_niem(d), 0; i += 1; continue
        if kn and thu < 2 and (c := ghep_tieu_de(kn, d, thu)): kq.append((muc, "cau", c.rstrip(" .;") + ".")); kn = None; i += 1; continue
        thu += 1
        if d.endswith(":"):
            j, muc_ds = i + 1, []; dau_dong = re.compile(r"^\s*([*•–\-+]|\d+[.)])\s+")
            co_dau = j < len(dong) and bool(dau_dong.match(dong[j]))
            while j < len(dong) and dong[j] and len(dong[j].split()) <= 14 and not dong[j].endswith(":") \
                  and (not co_dau or dau_dong.match(dong[j])) and not (j + 1 < len(dong) and dong[j + 1].startswith(dong[j] + " ")):
                muc_ds.append(dau_dong.sub("", dong[j]).strip(" .;,")); j += 1
            if len(muc_ds) >= 2: kq.append((muc, "ds", (d[:-1], muc_ds))); i = j; continue
            hd = d[:-1].strip()
            if not ro and hd and len(hd.split()) <= 5 and (trong_truoc or trong_sau) and not khop_dn_sach(d) \
               and (_MUC_BO_QUA.match(hd) or (not L.P_VIDU.match(hd) and not re.search(r"\b(?:following|below|sau đây|như sau)$", hd, re.I)
                    and (trong_sau or (i + 1 < len(dong) and dong[i + 1] and dong[i + 1][0].isupper())))):
                muc = hd; kn, thu = khai_niem(hd), 0; i += 1; continue
        if L.VIET_TAT_CHAM: d = L.VIET_TAT_CHAM.sub(lambda m: m[1] + "\u2024", d)       # e.g. U.S. không phải hết câu
        for c in re.split(r"(?<=[.!?])\s+(?=[“\"(]?(?:[A-ZÀ-ỸĐ]|[a-z][A-Z]))", d):
            c = c.replace("\u2024", ".").strip()
            if c:
                for p in _tach_cau_dinh(c):
                    kq.append((muc, "cau", p))
        i += 1
    return kq

_NHAN_DONG = re.compile(r"^([^,;:–—]{2,55}?)(?: ?:| [-–—]) (\S.{17,})$")

def _bo_nhan_lap(doan, code_ids=None):
    """Bỏ các dòng "Nhãn: nội dung" mà nhãn trở lại với nội dung khác hẳn (cột của bảng, ví dụ, trạng thái): chúng không định nghĩa nhãn.
    Một thuật ngữ cũng có khi được giải thích hai lần, nên cần thêm một dấu hiệu: từ thông dụng, từ ba lần, hoặc có nhãn khác cũng lặp như thế.
    Dòng định nghĩa của nhãn thì ở lại ("Fields – Are variables that ..." trước các ví dụ "Fields: color, size"), khi nó đứng đầu
    và nhãn không có định nghĩa thứ hai khác nó: nếu không thì đó là bảng văn xuôi có dòng tình cờ giống định nghĩa."""
    theo = defaultdict(dict)
    for i, (_, k, nd) in enumerate(doan):
        if k == "cau" and (m := _NHAN_DONG.match(nd)):
            theo[L.chuan(m[1])][i] = {w for w in L.am_tiet(m[2]) if w not in L.HU_TU}
    khac = lambda a, b: 2 * len(a & b) < min(len(a), len(b))
    lap = {t: y for t, y in theo.items() if any(khac(a, b) for y0 in [[*y.values()]] for a in y0[:3] for b in y0)}      # so với ba dòng đầu là đủ: bảng có thể dài nhiều nghìn dòng
    bo = set()
    for t, y in lap.items():
        if len(lap) > 1 or len(y) > 2 or L.dac_trung(t) < .56:
            dn = [i for i in y if khop_dn_sach(doan[i][2].rstrip(" ."), code_ids=code_ids)]
            mot = len({_NHAN_DONG.match(doan[i][2])[2].rstrip(" .") for i in dn}) == 1      # "điện âm" với "điện dương", "mA" với "MA" chỉ khác một chỗ: vẫn là hai định nghĩa
            bo |= y.keys() - set(dn if mot and min(y) in dn else ())
    return [x for i, x in enumerate(doan) if i not in bo]

_HYPHENS = ("-", "–", "\u2010", "\u2011", "\u2012")
_WB_L = r"(?<![\w\-–\u2010\u2011\u2012])"
_WB_R = r"(?![\w\-–\u2010\u2011\u2012])"

def chu_de(c, manh):
    """Thuật ngữ mạnh đứng làm chủ ngữ ở đầu câu (nếu có)."""
    t = c.lower(); t = L.BO_CHU_NGU.sub("", t)
    ung = [x for x in manh if re.match(rf"{L.mau(x)}{_WB_R}", t)]
    return max(ung, key=len) if ung else None

_MUC_BO_QUA = re.compile(
    r"^(?:examples?|illustrations?|sample\s+problems?|exercises?|practice\s+problems?|review\s+questions?|"
    r"learning\s+objectives?|objectives?|ví\s+dụ|thí\s+dụ|minh\s+họa|bài\s+tập|mục\s+tiêu(?:\s+bài\s+học)?|"
    r"câu\s+hỏi\s+ôn\s+tập)(?:\s+\d+)?(?:\s*[:\-–].*)?$",
    re.I,
)
_CAU_VI_DU_CT = re.compile(
    r"^(?:in (?:this|the above|the following|our) examples?|as an example|to illustrate|in this formula|in the equation|"
    r"trong ví dụ|xét ví dụ|theo ví dụ|giả sử|trong công thức)\b",
    re.I,
)
_CAU_GIAI_THICH_CT = re.compile(
    r"^(?:where|here,|trong đó[,:]?)\s+[A-Za-z0-9_]{1,8}\s+(?:is|are|denotes?|represents?|là|biểu thị|đại diện)\b",
    re.I,
)

def _c2_khong_noi(c):
    noi = L.P_NOI.match(c)
    if not noi:
        return c
    c2 = c[noi.end():]
    return c2[:1].upper() + c2[1:]

_THAM_KHAO_DONG = re.compile(
    r"(?:accessed|retrieved|last\s+modified|updated|truy\s+cập|cập\s+nhật)\s+(?:on\s+|ngày\s+)?"
    r"(?:(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|tháng\s+\d{1,2})\s+"
    r"(?:\d{1,2},?\s+)?(?:1\d{3}|20\d{2})|\d{1,2}[/-]\d{1,2}[/-](?:1\d{3}|20\d{2}))"
    r"|https?://|www\.|\b(?:isbn|doi)\s*[:.]?\s*[\dA-Za-z]|\b(?:pp?\.|vol\.|eds?\.|nxb|nhà xuất bản)\s*[:.]?\s*\d",
    re.I,
)

def _la_cau_vi_du_hoac_bai_tap(muc, c):
    c2 = _c2_khong_noi(c.rstrip(" .;"))
    la_bt = L.la_bai_tap(c2) if hasattr(L, "la_bai_tap") else bool(L.P_BAI_TAP.match(c2))
    return (
        bool(muc and _MUC_BO_QUA.match(muc.strip()))
        or la_bt
        or bool(L.P_VIDU.match(c2))
        or bool(_CAU_VI_DU_CT.match(c2))
        or bool(_CAU_GIAI_THICH_CT.match(c2))
        or bool(_THAM_KHAO_DONG.search(c))
    )

def gom(doan, manh, loai):
    """Mỗi câu được: giữ nguyên / thay đại từ bằng chủ đề câu trước / gắn vào câu trước làm phần bổ sung."""
    kq, truoc_muc, cd, doc_lap = [], None, None, ""      # doc_lap: câu liền trước, nếu tự nó đã rõ nghĩa
    for muc, kieu, nd in doan:
        if muc != truoc_muc: cd = None; truoc_muc = muc; doc_lap = ""
        if kieu == "ds":
            if muc and _MUC_BO_QUA.match(muc.strip()):
                continue
            kq.append(Nhom(muc, nd, [nd[0] + ": " + "; ".join(nd[1]) + "."], "")); cd = None; doc_lap = ""; continue
        c, sua = nd.rstrip(" .;"), None
        noi = L.P_NOI.match(c)
        if noi: c2 = c[noi.end():]; c2 = c2[:1].upper() + c2[1:]
        else: c2 = c
        gan = bool(kq) and kq[-1].muc == muc
        la_bt = L.la_bai_tap(c2) if hasattr(L, "la_bai_tap") else bool(L.P_BAI_TAP.match(c2))
        if (muc and _MUC_BO_QUA.match(muc.strip())) or la_bt or _THAM_KHAO_DONG.search(c): doc_lap = ""; cd = None; continue                # đề bài tập, mục tiêu bài học, trích dẫn: không phải kiến thức
        if L.P_VIDU.match(c2) or L.P_MENH_DE.match(c2) or _CAU_VI_DU_CT.match(c2) or _CAU_GIAI_THICH_CT.match(c2):
            if gan: kq[-1].goc.append(nd)          # ý bổ sung: chỉ hiện ở phần nguồn, không hỏi
            doc_lap = ""; continue
        m = L.P_DAITU.match(c2)
        if m and cd: sua = L.chu_ngu(cd, m[1]) + " " + c2[m.end():]
        m2 = L.co_danh_nay(c2)
        if m2 and cd: sua = L.thay_danh_nay(c2, cd, loai)          # "Cấu trúc này" <- X là CẤU TRÚC...
        if (m or m2) and not sua:                  # không chắc đại từ chỉ ai -> hỏi kèm nguyên câu trước
            if gan and doc_lap: kq.append(Nhom(muc, c2, [doc_lap, nd], doc_lap))
            elif gan: kq[-1].goc.append(nd)
            doc_lap = ""; continue
        if sua:
            goc = (kq[-1].goc[-1:] if gan else []) + [nd]
            kq.append(Nhom(muc, sua, goc, "")); doc_lap = ""; continue    # chủ đề giữ nguyên cho câu sau nữa
        kq.append(Nhom(muc, c2, [nd], "")); cd = chu_de(c2, manh)
        doc_lap = "" if con_mo_ho(c2) or noi or len(c2.split()) > 30 or nd[-1:] not in ".!" else nd
        if gan and len(kq) > 1 and isinstance(kq[-2].cau, str) and L.P_BAO_TRUOC.search(kq[-2].cau):
            kq[-2].goc.append(nd)                   # "có hai thao tác chính." + câu kể ra hai thao tác đó
    return kq

# ---------- 2. thuật ngữ ----------
def cuoi_cum(s):
    """Cụm danh từ dài nhất đứng ở cuối chuỗi: 'the outer ear includes the pinna' -> 'pinna'."""
    w = [t.lower() for t in L.tach(s)]
    for n in (4, 3, 2, 1):
        if len(w) >= n and L.danh_tu(w[-n:]) and (len(w) == n or not L.danh_tu(w[-n - 1:]) or n == 4): return L.chuan(" ".join(w[-n:]))

def dn_giua(c):
    ra = []
    for mau in L.DN_GIUA:
        for m in mau.finditer(c):
            x = cuoi_cum(m["x"])
            if x and L.dac_trung(x) >= .42 and not L.MO_HO.search(m["y"]): ra.append((x, m["y"].strip()))
    return ra

_NOI_TEN_RIENG = {"of", "the", "and", "or", "for", "in", "on", "at", "to", "by", "from", "into", "&", "của", "và", "về", "cho", "trong", "tại", "-", "–"}
_MO_DAU_BO_QUA_TEN = {
    "a", "an", "the", "this", "that", "these", "those", "its", "their", "his", "her", "my", "our", "your",
    "each", "every", "some", "any", "no", "many", "few", "several", "another", "such", "in", "on", "at",
    "to", "for", "from", "by", "with", "of", "as", "into", "through", "during", "under", "over", "between",
    "among", "before", "after", "since", "while", "when", "where", "whereas", "although", "though", "because",
    "if", "unless", "until", "however", "therefore", "moreover", "furthermore", "additionally", "meanwhile",
    "consequently", "accordingly", "generally", "typically", "usually", "often", "sometimes", "finally",
    "first", "second", "third", "here", "there", "now", "then", "both", "all", "either", "neither", "not",
    "các", "những", "một", "mỗi", "mọi", "trong", "theo", "khi", "nếu", "vì", "do", "để", "với", "tại",
    "ở", "từ", "về", "sau", "trước", "ngoài", "bên", "tuy", "nhưng", "và", "hoặc", "hay", "còn", "nên",
    "thì", "mà", "đây", "đó", "này", "kia", "hãy", "cũng", "đã", "đang", "sẽ", "rất", "nhiều", "ít",
}
_ABBR_NGOAC = re.compile(r"^[A-ZĐ][A-Z0-9Đ&.\-]{1,10}s?$")
_TEN_VIET_TAT = {"dr", "mr", "mrs", "ms", "prof", "st", "mt", "fig", "no", "vol", "ch", "sec", "pp", "u.s", "u.k"}

def _noi_ten(toks):
    return re.sub(r"\s+\.\s+", ". ", " ".join(toks))

def _la_tu_viet_hoa(w, idx, ws):
    """True nếu token là từ viết hoa tên riêng (không phải viết tắt đứng trước từ thường)."""
    if not w or not w[0].isupper() or not w[0].isalpha():
        return False
    if idx == 0 and w.lower() in _MO_DAU_BO_QUA_TEN:
        return False
    if w.isupper() and len(w) >= 2 and idx + 1 < len(ws) and ws[idx + 1][0:1].islower() and ws[idx + 1].lower() not in _NOI_TEN_RIENG:
        return False
    return True

def _vung_ten_rieng(w):
    """Trả về (vùng_bảo_vệ, vùng_kèm_viết_tắt) các tên dài/ghép gạch nối không được tách lẻ."""
    vung, kem_vt = set(), set()
    n = len(w)
    i = 0
    while i < n:
        if _la_tu_viet_hoa(w[i], i, w):
            j, cap_cnt = i + 1, 1
            while j < n:
                if _la_tu_viet_hoa(w[j], j, w):
                    cap_cnt += 1; j += 1; continue
                if w[j].lower() in _NOI_TEN_RIENG:
                    k = j
                    while k < n and k - j < 2 and w[k].lower() in _NOI_TEN_RIENG:
                        k += 1
                    if k < n and _la_tu_viet_hoa(w[k], k, w):
                        j = k; continue
                break
            co_vt = j + 2 < n and w[j] == "(" and bool(_ABBR_NGOAC.match(w[j + 1])) and w[j + 2] == ")"
            co_title = any(w[p][0].isupper() and any(ch.islower() for ch in w[p]) for p in range(i, j))
            if (cap_cnt >= 2 and co_title) or co_vt:
                vung.add((i, j))
                if co_vt:
                    kem_vt.add((i, j))
            i = j
        else:
            i += 1
    for k in range(1, n - 1):
        if w[k] in _HYPHENS and w[k - 1][0].isalpha() and w[k + 1][0].isalpha():
            l1, l2 = w[k - 1].lower(), w[k + 1].lower()
            if l1 in L.HU_TU or l2 in L.HU_TU:
                continue
            ngan_sau = (n - (k + 1) <= 3) or (k + 2 < n and (w[k + 2] in ":,.;)" or DONG_TU_DN2.fullmatch(w[k + 2])))
            cung_hoa = w[k - 1][0].isupper() and w[k + 1][0].isupper()
            sau_dong_tu = k + 2 < n and bool(_CO_DONG_TU_NHAN.match(w[k + 2]) or L.la_dong_tu(w, [x.lower() for x in w], k + 2, 1))
            if ngan_sau or cung_hoa or sau_dong_tu or (k + 2 < n and w[k + 2][0].isalpha() and len(w[k + 1]) <= 12):
                a, b = k - 1, k + 2
                while a >= 2 and w[a - 1] in _HYPHENS and w[a - 2][0].isalpha():
                    a -= 2
                while b + 1 < n and w[b] in _HYPHENS and w[b + 1][0].isalpha():
                    b += 2
                vung.add((a, b))
    for k in range(2, n):
        if w[k - 1] == "." and w[k][0].isalpha() and ((len(w[k - 2]) == 1 and w[k - 2].isupper()) or w[k - 2].lower() in _TEN_VIET_TAT):
            b = k + 1
            while b < n and _la_tu_viet_hoa(w[b], b, w):
                b += 1
            vung.add((k - 2, b))
    return vung, kem_vt

_VAR_INDEX_VI = re.compile(r"(?<![\w.])([a-z])(?![\w.])")
_VAR_INDEX_EN = re.compile(
    r"(?:"
    r"(?i:\b(?:a|an|the|of|in|on|at|to|for|from|by|with|as|into|onto|over|under|per|via|"
    r"after|before|between|among|near|around|within|without|against|across|through|"
    r"during|about|above|below|until|till|than|like|and|or)\s+|,\s*)"
    r"|(?<![A-Za-z0-9_])[=+*/<>^≤≥≠±×÷]\s*"
    r"|(?:^|[\s=(,])[-–]\s*"
    r")([b-z])(?![\w.]|-[A-Za-z]{2,})"
    r"|(?:,\s*|(?<![A-Za-z0-9_])[=+*/<>^≤≥≠±×÷]\s*|(?:^|[\s=(,])[-–]\s*|(?i:\b(?:and|or)\s+))"
    r"a(?![\w.]|-[A-Za-z]{2,})"
)

def tim_thuat_ngu(doan, dam=(), bo_ids=None):
    """{thuật ngữ: điểm}. Mạnh = đúng ranh giới từ + đủ đặc trưng + có bằng chứng cấu trúc trong tài liệu."""
    code_ids, formula_syms = bo_ids or (set(), set())
    bc, loai, dong_nghia, tf, sau = defaultdict(set), {}, defaultdict(set), Counter(), defaultdict(Counter)
    cau_all = [(m, n) for m, k, n in doan if k == "cau"] + [(m, n[0]) for m, k, n in doan if k == "ds"]
    cau = [(m, c) for m, c in cau_all if not _la_cau_vi_du_hoac_bai_tap(m, c)]
    vb_non_ex = "\n".join(c for _, c in cau)
    var_terms = set()
    for muc, c in cau:
        w = L.tach(c); lw = [x.lower() for x in w]
        for tok in w:
            if re.fullmatch(r"[A-Z]{2,}[a-z]", tok) and tok[-1] != "s":
                ch = tok[-1]
                if (L is vi or ch != "a") and re.search(rf"(?<![\w.]){re.escape(ch)}(?![\w.])", c):
                    var_terms.add(tok.lower())
                elif tok.lower() in formula_syms:
                    var_terms.add(tok.lower())
            elif re.fullmatch(r"[a-z][a-z0-9]*[A-Z][a-z][A-Za-z0-9]*", tok):
                var_terms.add(tok.lower())
        for i in range(len(w)):
            for n in range(1, 5):
                g = lw[i:i + n]
                if len(g) == n and L.danh_tu(g):
                    if g[-1] in L.DUOI_DONG_TU: break                  # "lũ quét xảy ra"
                    g = L.dang_goc(" ".join(g)); tf[g] += 1; sau[g][lw[i + n] if i + n < len(lw) else "."] += 1
                else: break
        vung_ten, kem_vt = _vung_ten_rieng(w)
        for a, b in vung_ten:
            if 2 <= b - a <= 9:
                g_toks = lw[a:b]
                if "." in g_toks and b - a == 3 and g_toks[1] == ".":
                    if (a and w[a - 1] == ".") or len(g_toks[2]) < 2: continue      # "U.S. Census Bureau": "S. Census" không phải tên như "E. coli"
                    g = L.dang_goc(_noi_ten(g_toks))
                    tf[g] += 1
                    sau[g][lw[b] if b < len(lw) else "."] += 1
                    bc[g].add("định nghĩa")
                elif L.danh_tu_rong(g_toks):
                    g = L.dang_goc(" ".join(g_toks))
                    if not (b - a <= 4 and L.danh_tu(g_toks)):
                        tf[g] += 1
                        sau[g][lw[b] if b < len(lw) else "."] += 1
                    if (a, b) in kem_vt and b + 1 < len(w):
                        abbr = L.chuan(w[b + 1])
                        bc[g].add("chú thích tiếng Anh")
                        dong_nghia[g].add(abbr); dong_nghia[abbr].add(g)
        c2 = c.rstrip(" ."); m = khop_dn_sach(c2, code_ids=code_ids)
        if m and len(m["y"].split()) >= 5:
            x = L.chuan(m["x"]); x_raw = m["x"].strip()
            var_re = _VAR_INDEX_VI if L is vi else _VAR_INDEX_EN
            if re.fullmatch(r"[A-Za-z]{1,4}[a-z]", x_raw) and not x_raw.islower() and not x_raw.istitle() and var_re.search(m["y"]):
                var_terms.add(x)
            elif L.danh_tu_rong([t.lower() for t in L.tach(x)]):
                bc[x].add("định nghĩa"); y = L.BO_DAU.sub("", re.sub(r"\s+", " ", m["y"]).strip().lower())
                loai.setdefault(x, y)
                if m["g"]: dong_nghia[x].add(L.chuan(m["g"]))
        for m in L.GOI.finditer(c2):
            x = L.chuan(m["x"]); 
            if L.danh_tu_rong([t.lower() for t in L.tach(x)]):
                bc[x].add("gọi là")
                if m["g"]:
                    g = L.chuan(m["g"])
                    dong_nghia[x].add(g); dong_nghia[g].add(x)
        for x, y in dn_giua(c2): bc[x].add("định nghĩa"); loai.setdefault(x, L.BO_DAU.sub("", y.lower()))
        for m in (L.DONG_NGHIA.finditer(c2) if L.DONG_NGHIA else ()):
            x, y = cuoi_cum(m["x"]), L.chuan(m["g"])
            if x and L.danh_tu_rong([t.lower() for t in L.tach(y)]): dong_nghia[x].add(y); dong_nghia[y].add(x)
        for m in L.GLOSS.finditer(c2):
            x, g = m["x"], m["g"].strip()
            if not (re.fullmatch(r"[A-Za-z][A-Za-z0-9 /&.\-]+", g) or (len(g.split()) <= 5 and L.danh_tu_rong([t.lower() for t in L.tach(g)]))):
                continue
            ws = L.tach(x)
            for n in (4, 3, 2, 1):                                   # cụm dài nhất đứng sát ngay trước ngoặc
                g2 = [t.lower() for t in ws[-n:]]
                if len(g2) == n and L.danh_tu(g2) and (n == 1 or L.dac_trung(" ".join(g2)) > .55):
                    g2 = L.dang_goc(" ".join(g2)); cg = L.chuan(g)
                    bc[g2].add("chú thích tiếng Anh"); dong_nghia[g2].add(cg); dong_nghia[cg].add(g2); break
    tieu_de = " | ".join({m.lower() for m, _, _ in doan})
    bien = {x.lower() for _, c in cau for x in BIEN.findall(c)}       # chữ cái được dùng như biến: "f(x)", "U = {...}", "x ∈ A"
    class TN(dict): vt, cha_con, cung_ds, ung_vien = {}, {}, {}, None                                         # vt: chữ viết tắt -> các thuật ngữ đầy đủ
    kq = TN(); kq.vt = defaultdict(set)
    for t in sorted(set(tf) | set(bc)):
        f = max(tf[t], 1); d = L.dac_trung(t)
        if d < (L.NGUONG_DN if "định nghĩa" in bc.get(t, ()) else .42): continue
        if "định nghĩa" in bc.get(t, ()): d = max(d, .42)
        if sau[t]:
            w1, k1 = sau[t].most_common(1)[0]
            if k1 >= 2 and k1 >= .6 * f and w1[0].isalpha() and w1 not in L.DUOI_DONG_TU and (w1 in L.DINH_PHAI or w1 not in L.HU_TU) and "định nghĩa" not in bc.get(t, ()): continue
        b = set(bc.get(t, ()))
        if re.search(rf"{_WB_L}{L.mau(t)}{_WB_R}", tieu_de): b.add("tiêu đề")
        if L.lap(f, d, len(L.tach(t))): b.add("lặp lại nhiều")
        if t in dam: b.add("in đậm")
        if t in L.NHAN or L.la_nhan_mo_dau(t) or _la_bien(t, bien): continue
        if "_" in t or t in var_terms or t in formula_syms: continue
        if t in code_ids and not re.search(rf"(?<!\w){re.escape(t)}(?!\w)", vb_non_ex): continue
        if not b: continue
        if L.DUNG_NHU_DONG_TU and " " not in t and not b & {"định nghĩa", "gọi là"} and re.search(L.DUNG_NHU_DONG_TU.format(re.escape(t)), vb_non_ex): continue
        if b == {"định nghĩa"} and tf[t] == 1:
            ws = t.split()
            if len(ws) >= 2 and tf[ws[0]] <= 1 and L.hiem(ws[0]) < .55 and any("định nghĩa" in bc.get(" ".join(ws[j:]), ()) and tf[" ".join(ws[j:])] >= 3 for j in range(1, len(ws))):
                continue
        kq[t] = (diem_tu_khoa(d, f, len(b)), b)
    co_am = defaultdict(set)
    for u in kq:
        for a in u.split(): co_am[a].add(u)
    for t in [t for t in kq if not kq[t][1] & {"định nghĩa", "chú thích tiếng Anh"}]:       # "băm" chỉ là mảnh của "hàm băm"
        cha = [u for u in co_am[t.split()[0]] if u in kq and u != t and f" {t} " in f" {u} "]
        if any(tf[u] >= .6 * tf[t] for u in cha) or (" " not in t and sum(tf[u] for u in cha) >= .6 * tf[t]): del kq[t]
    for u in kq:                                                    # HĐH = hệ điều hành
        t = L.viet_tat(u)
        if " " in u: kq.vt[t].add(u)
        if " " in u and t in kq: dong_nghia[u].add(t); dong_nghia[t].add(u)
    kq.cha_con, kq.cung_ds = _xay_quan_he(doan, kq, loai, dong_nghia)
    return kq, loai, dong_nghia, tf

_HYPO_REL = re.compile(
    r"^(?:(?:an?|the|một)\s+)?(?:type|kind|form|class|category|subtype|subclass|example|instance|member|subset|"
    r"branch|part|component|group|family|series|loại|dạng|kiểu|nhóm|hình thức|phần|thành phần|ví dụ|trường hợp)\s+(?:of|của)\s+|"
    r"^(?:an?|the|một)\s+",
    re.I,
)
_INLINE_HYPO = re.compile(r"(?P<dau>[^.;:]{4,90}?)\s*(?:,\s*)?\b(?:such as|including|như|bao gồm|gồm)\s+(?P<ds>[^.;:]+)", re.I)
_HYPO_TU = re.compile(r"\b(?:such as|including|như|bao gồm|gồm)\s", re.I)
_CAU_NGAN_RE = re.compile(r"[.;:]+")
_DS_LIEN_TU_RE = re.compile(r",\s*(?:and|or|và|hoặc)\s+\S", re.I)
_DS_TACH_RE = re.compile(r",\s*(?:and\s+|or\s+|và\s+|hoặc\s+)?|\s+(?:and|or|và|hoặc)\s+")

def _xay_quan_he(doan, kq, loai, dong_nghia):
    """Dựng quan hệ đồng nghĩa bắc cầu, cha-con và liệt kê cạnh nhau trong tài liệu."""
    cha_con, cung_ds = defaultdict(set), defaultdict(set)
    for a in list(dong_nghia):
        for b in list(dong_nghia[a]):
            for c in list(dong_nghia.get(b, ())):
                if c != a:
                    dong_nghia[a].add(c)
    by_vt = defaultdict(list)
    for u in kq:
        if len(u.split()) >= 3:
            by_vt[L.viet_tat(u)].append(u)
    for us in by_vt.values():
        if len(us) > 1:
            for u in us:
                for v in us:
                    if u != v:
                        dong_nghia[u].add(v)
    loai_norm = {u: Counter(L.am_tiet(y)) for u, y in loai.items() if y}
    kq_list = list(kq)
    for idx, u in enumerate(kq_list):
        cu = loai_norm.get(u)
        if not cu:
            continue
        su = sum(cu.values())
        for v in kq_list[idx + 1:]:
            cv = loai_norm.get(v)
            if cv and 2 * sum((cu & cv).values()) / max(1, su + sum(cv.values())) >= 0.85:
                dong_nghia[u].add(v); dong_nghia[v].add(u)
    for c, y in loai.items():
        if c not in kq or not y:
            continue
        rest = _HYPO_REL.sub("", y, count=1)
        if rest != y:
            for p in kq:
                if p != c and re.match(rf"{L.mau(p)}(?!\w)", rest):
                    cha_con[p].add(c); cha_con[c].add(p)
    def _terms_in(s):
        sl = s.lower()
        return [t for t in kq if re.search(rf"(?<!\w){L.mau(t)}(?!\w)", sl)]
    def _add_list_terms(items):
        found = []
        for it in items:
            it_s = it.strip()
            if not it_s or len(it_s.split()) > 8:
                continue
            ts = _terms_in(it_s)
            if ts:
                found.append(max(ts, key=len))
        for i in range(len(found)):
            for j in range(i + 1, len(found)):
                if found[i] != found[j]:
                    cung_ds[found[i]].add(found[j]); cung_ds[found[j]].add(found[i])
        return found
    for _, k, nd in doan:
        if k == "ds":
            ps = _terms_in(nd[0])
            cs = _add_list_terms(nd[1])
            for p in ps:
                for c in cs:
                    if p != c:
                        cha_con[p].add(c); cha_con[c].add(p)
            continue
        m_l = L.LIET.match(nd)
        if m_l:
            ps = _terms_in(m_l["dau"])
            cs = _add_list_terms(re.split(r",\s*(?:and\s+|or\s+|và\s+|hoặc\s+)?|\s+(?:and|or|và|hoặc)\s+", m_l["ds"]))
            for p in ps:
                for c in cs:
                    if p != c:
                        cha_con[p].add(c); cha_con[c].add(p)
        for m_h in _INLINE_HYPO.finditer(nd) if _HYPO_TU.search(nd) else ():           # xét từ khoá trước: mẫu đầy đủ thử lại ở từng chữ cái
            ps = _terms_in(m_h["dau"])
            cs = _add_list_terms(re.split(r",\s*(?:and\s+|or\s+|và\s+|hoặc\s+)?|\s+(?:and|or|và|hoặc)\s+", m_h["ds"]))
            for p in ps:
                for c in cs:
                    if p != c:
                        cha_con[p].add(c); cha_con[c].add(p)
        for piece in _CAU_NGAN_RE.split(nd):
            if _DS_LIEN_TU_RE.search(piece, 1):
                _add_list_terms(_DS_TACH_RE.split(piece))
    for i, u in enumerate(kq_list):
        uw = u.split()
        if len(uw) < 2:
            continue
        for v in kq_list[i + 1:]:
            vw = v.split()
            if len(vw) < 2:
                continue
            for kl in (2, 1):
                if len(uw) > kl and len(vw) > kl and uw[:kl] == vw[:kl]:
                    tu, tv = " ".join(uw[kl:]), " ".join(vw[kl:])
                    if (tv in cha_con.get(tu, ())
                            or re.search(rf"(?<!\w){L.mau(tu)}(?!\w)", loai.get(v, ""))
                            or re.search(rf"(?<!\w){L.mau(tv)}(?!\w)", loai.get(u, ""))):
                        cha_con[u].add(v); cha_con[v].add(u)
                    break
    return cha_con, cung_ds

# ---------- 3. áp mẫu ----------
def con_mo_ho(s):
    """Còn từ chỉ ra ngoài câu ('này', 'ở trên', 'hình 2') -> người học không đủ dữ kiện để trả lời."""
    return bool(L.MO_HO.search(L.MO_HO_OK.sub("", s)))

def _lech_mot_chu(a, b):
    """True khi hai chữ khác nhau đúng một chỗ: thừa, thiếu hoặc sai một chữ cái."""
    if abs(len(a) - len(b)) > 1:
        return False
    i = next((k for k, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return a[i:] == b[i + 1:] or a[i + 1:] == b[i:] or a[i + 1:] == b[i + 1:]

def lo(da, q):
    d, h = L.am_tiet(da), L.am_tiet(q); a = {x for x in d if x not in L.HU_TU}; co = set(h)
    doi = set(zip(d, d[1:])) & set(zip(h, h[1:]))                  # vd "Tính lâu bền" mà câu hỏi có sẵn "lâu bền"
    if not a: return False
    return a <= co or (bool(doi) and 2 * len(doi) >= len(d) - 1 and len(d) >= 3) or L.gan_giong(d, a - co, h)

_DS_MO_GIOI_THIEU = {"including", "includes", "like", "như", "gồm", "bao gồm", "chẳng hạn", "ví dụ"}
_DS_MO_CAP = {("such", "as"), ("for", "example"), ("for", "instance"), ("e", "g"), ("ví", "dụ"), ("chẳng", "hạn"), ("bao", "gồm")}
_DS_DONG_TU = {
    "respectively", "two", "both", "between", "either", "neither", "ultimately", "finally",
    "whereas", "while", "unlike", "versus", "lần lượt", "hai", "cả hai", "giữa", "cuối cùng", "trong khi", "ngược lại",
}
_DS_LIEN_TU = {"and", "or", "và", "hoặc", "hay"}
_DS_TR_BOI_CANH = {"", "of", "with", "from", "for", "by", "in", "into", "của", "với", "từ", "cho", "các", "những"}
_DONG_TU_SAU_DS = {
    "is", "are", "was", "were", "can", "could", "will", "would", "may", "might", "must",
    "have", "has", "had", "include", "includes", "form", "forms", "là", "có", "gồm", "bao gồm",
}
_MAU_DOC_NHAT = re.compile(
    r"\b(?:which|where|that|only|uniquely|solely|mà|trong đó|duy nhất|chỉ có|khác với)\b",
    re.I,
)

def _dem_tu_hiem_con_lai(w, lw, i, n, t):
    """Đếm số từ gốc hiếm khác biệt nằm ngoài chỗ trống."""
    bo = set(lw[i:i + n]) | set(t.split())
    hiem_set, noi_dung = set(), set()
    for idx, z in enumerate(lw):
        if i <= idx < i + n or not z[0].isalpha():
            continue
        zg = L.dang_goc(z)
        if z in L.HU_TU or zg in L.HU_TU or z in bo or zg in bo:
            continue
        noi_dung.add(zg)
        if L.hiem(z) > .45 or (len(w[idx]) >= 2 and w[idx].isalpha() and (w[idx].isupper() or any(ch.isupper() for ch in w[idx][1:]))):
            hiem_set.add(zg)
    return len(hiem_set), len(noi_dung)

def _co_gioi_thieu_ds(lw, i):
    """True khi trong mệnh đề ngay trước chỗ trống có dấu hiệu liệt kê ví dụ."""
    dau = max(0, i - 14)
    for k in range(i - 1, dau - 1, -1):
        if lw[k] in ".;:!?":
            break
        if lw[k] in _DS_MO_GIOI_THIEU:
            return True
        if k > dau and (lw[k - 1], lw[k]) in _DS_MO_CAP:
            return True
    return False

_DS_KHEP_KIN = re.compile(
    r"\b(?:in the form of|forms of|consists? of|composed of|made up of|divided into|classified into|"
    r"bằng hình thức|dưới hình thức|dưới dạng|chia thành|chia làm)\b",
    re.I,
)
_DS_MO_HAN_CHE = re.compile(
    r"\b(?:such as|for example|for instance|e\.g|like|chẳng hạn|ví dụ|etc|v\.v)\b|\.\.\.|(?<!\w)như(?!\w)",
    re.I,
)

def _trong_ds_mo(w, lw, i, n, tn, t, c):
    """True khi chỗ trống là một mục trong danh sách mở các ví dụ hoặc mục ngang hàng."""
    tr = lw[i - 1] if i else ""
    sau = lw[i + n] if i + n < len(lw) else "."
    sau2 = lw[i + n + 1] if i + n + 1 < len(lw) else "."
    co_vi_du = _co_gioi_thieu_ds(lw, i)
    c_low = c.lower()
    co_moc_dong = any(re.search(rf"(?<!\w){re.escape(m)}(?!\w)", c_low) for m in _DS_DONG_TU)
    if re.search(r"\btừ\b.+\b(?:cho )?đến\b", c_low):
        co_moc_dong = True
    ngoac_sau = sau == "(" and (not co_vi_du or "định nghĩa" in tn[t][1])
    dinh_nghia_doc_nhat = "định nghĩa" in tn[t][1] and bool(_MAU_DOC_NHAT.search(c))
    # Danh sách đóng đầy đủ ("bằng hình thức A, B hoặc C", "in the form of A, B or C", "consists of A and B") giữ được chỗ trống
    if not _DS_MO_HAN_CHE.search(c_low):
        if _DS_KHEP_KIN.search(c_low):
            return False
        if co_vi_du and tr in ("và", "and") and sau in (".", ";", "!") and "," not in " ".join(lw[max(0, i - 6):i]):
            return False
    if co_vi_du and (tr in (",", "and", "or", "và", "hoặc") or tr in _DS_MO_GIOI_THIEU or sau in (",", "and", "or", "và", "hoặc")):
        return not (dinh_nghia_doc_nhat or ngoac_sau)
    if co_moc_dong or (sau == "(" and not co_vi_du) or dinh_nghia_doc_nhat:
        return False
    if tr in (",", ":") and sau in (",", "and", "or", "và", "hoặc"):
        return True
    if tr in _DS_LIEN_TU:
        if tr in ("hay", "or") and sau in ("là", "is", "are", "means"):
            return False
        return True
    if sau in _DS_LIEN_TU and sau2 not in _DONG_TU_SAU_DS and tr in _DS_TR_BOI_CANH:
        return True
    return False

def _khop_khong_dong_tu(mau_re, vb_lower):
    """True khi mẫu khớp ít nhất một vị trí mà cụm thuật ngữ không đứng ngay sau dấu hiệu động từ."""
    for m in mau_re.finditer(vb_lower):
        truoc = vb_lower[max(0, m.start(1) - 24):m.start(1)].split()
        if truoc and L is vi and (truoc[-1] in vi._VI_TRUOC_DONG_TU or (len(truoc) >= 2 and (truoc[-2], truoc[-1]) in vi._VI_CAP_DONG_TU)):
            continue
        if truoc and L is en and truoc[-1] in en._EN_MODAL_AUX:
            continue
        return True
    return False

def _co_tu_khac_khop(t, lw, i, n, tn, dn, vb_lower):
    """True khi tài liệu có thuật ngữ khác khớp cùng khung ngữ cảnh xung quanh chỗ trống."""
    tr2 = lw[i - 2] if i >= 2 else ""
    tr = lw[i - 1] if i else ""
    sau = lw[i + n] if i + n < len(lw) else ""
    sau2 = lw[i + n + 1] if i + n + 1 < len(lw) else ""
    tr_ok = bool(tr2 and tr and tr2[0].isalpha() and tr[0].isalpha() and (tr2 not in L.HU_TU or tr not in L.HU_TU))
    sau_ok = bool(sau and sau2 and sau[0].isalpha() and sau2[0].isalpha() and (sau not in L.HU_TU or sau2 not in L.HU_TU))
    both_ok = bool(tr and sau and tr[0].isalpha() and sau[0].isalpha() and (tr not in L.HU_TU or sau not in L.HU_TU))
    khung_tr = f"{tr2} {tr} " if tr_ok else ""
    khung_sau = f" {sau} {sau2}" if sau_ok else ""
    khung_tr1 = f"{tr} " if both_ok else ""
    khung_sau1 = f" {sau}" if both_ok else ""
    for t2, (d2, _) in tn.items():
        if d2 < 40 or t2 == t or t2 in t or t in t2 or t2 in dn.get(t, ()) or t in dn.get(t2, ()):
            continue
        if khung_tr and (khung_tr + t2) in vb_lower and _khop_khong_dong_tu(re.compile(rf"(?<!\w){re.escape(khung_tr)}({L.mau(t2)})(?!\w)"), vb_lower):
            return True
        if khung_sau and (t2 + khung_sau) in vb_lower and _khop_khong_dong_tu(re.compile(rf"(?<!\w)({L.mau(t2)}){re.escape(khung_sau)}(?!\w)"), vb_lower):
            return True
        if both_ok and (khung_tr1 + t2 + khung_sau1) in vb_lower and _khop_khong_dong_tu(re.compile(rf"(?<!\w){re.escape(tr)}\s+({L.mau(t2)})\s+{re.escape(sau)}(?!\w)"), vb_lower):
            return True
    return False

_CLASS_TR_TRUOC_EN = {"these", "those", "such", "another", "high", "low", "higher", "lower", "increased", "decreased", "greater", "less"}
_CLASS_SCALAR_EN = {"high", "low", "higher", "lower", "increased", "decreased", "greater", "less"}
_CLASS_TR_TRUOC_VI = {"các", "những", "cao", "thấp", "tăng", "giảm", "lớn", "nhỏ"}
_CLASS_LOAI_TRUOC = {"type", "types", "kind", "kinds", "class", "classes", "form", "forms", "group", "groups", "loại", "dạng", "nhóm"}
_EN_AFTER_NP = (
    en._EN_PREP_CONJ | en._EN_AUX_FINITE | en._EN_LINK_FINITE | en._EN_VERBS_3SG
    | {"that", "which", "who", "whom", "whose", "where", "when", "while", "depending"}
)

def _la_tu_loai_chung(t, tn, lw, i, n, vb_lower, c=""):
    """True khi đáp án 1 từ chỉ cả một lớp chung (dùng kèm tính từ hoặc 'of ...' ở chỗ khác trong bài)."""
    if n != 1 or len(t) <= 2 or (L is en and " " in t) or (L is vi and len(L.tach(t)) != 1):
        return False
    tr = lw[i - 1] if i else ""
    tr2 = lw[i - 2] if i >= 2 else ""
    sau = lw[i + n] if i + n < len(lw) else "."
    trig_a = tr in (_CLASS_TR_TRUOC_VI if L is vi else _CLASS_TR_TRUOC_EN)
    trig_b = sau in ("of", "của")
    trig_c = tr in ("of", "for", "của", "cho")
    if not (trig_a or trig_b or trig_c):
        return False
    pat_t = L.mau(t)
    vb_other = vb_lower.replace(c.lower(), "", 1) if c else vb_lower
    if L is en:
        has_mod = False
        for m in re.finditer(rf"(?:\b([a-z-]+)\s+)?\b([a-z-]+)\s+{pat_t}(?=\s*(?:[,.;:!?)]|$|\b[a-z-]+\b))", vb_other):
            prev_w, mod = m.group(1) or "", m.group(2)
            tail = vb_other[m.end():].lstrip()
            nxt = re.match(r"([a-z-]+)", tail)
            is_plural_head = m.group(0).endswith("s") and not t.endswith("s")
            if not is_plural_head and tail and tail[0] not in ",.;:!?)" and (not nxt or nxt.group(1) not in _EN_AFTER_NP):
                continue
            if mod in _CLASS_SCALAR_EN:
                has_mod = True; break
            if mod not in en.HU_CHUC and mod not in en.DINH_PHAI and not mod.isdigit() and mod not in en._EN_NUM and (
                is_plural_head or prev_w in (en._EN_DET | en._EN_PREP_CONJ | {"has", "have", "had"})
            ) and mod not in (en._EN_DET | en._EN_PREP_CONJ | en._EN_AUX_FINITE | en._EN_LINK_FINITE | en._EN_VERBS_3SG | en._EN_PURE_VERBS):
                has_mod = True; break
        has_of = bool(re.search(rf"(?<!\w){pat_t}\s+of\s+[a-z-]+", vb_other))
        has_these = bool(re.search(rf"\b(?:these|those|such)\s+{pat_t}\b", vb_other))
    else:
        has_mod = any(u != t and u.startswith(t + " ") for u in tn)
        if not has_mod:
            for m in re.finditer(rf"(?<!\w){pat_t}\s+([^\W\d_]+(?:\s+[^\W\d_]+)?)", vb_other):
                toks = vi.tach(m.group(1))
                if toks and toks[0] not in vi.HU_TU and vi.hiem(toks[0]) >= vi.NGUONG_DN:
                    has_mod = True
                    break
        has_of = bool(re.search(rf"(?<!\w){pat_t}\s+của\s+[^\W\d_]+", vb_other))
        has_these = bool(re.search(rf"\b(?:các|những)\s+{pat_t}\b", vb_other))
    if trig_a and ((L is vi and tr in {"các", "những"} and has_mod) or ((L is en or tr not in {"các", "những"}) and (has_mod or has_of))):
        return True
    if trig_b and has_mod:
        return True
    if trig_c and (has_of or has_these or (tr2 in _CLASS_LOAI_TRUOC and has_mod)):
        return True
    return False

_NHIEU_TEN = re.compile(r"(?: \([^)]{1,60}\))?(?:, [\w-]+(?: [\w-]+){0,2}){0,4},? (?:or|hoặc|hay) (?!in\b|by\b|as\b|an\b|a\b|the\b|tại\b|ở\b|trong\b)[\w-]+")
_DANG_DAT_TEN = re.compile(r"(?:\b(?:called|known as|termed|named|referred to as)|gọi là|tên là|còn gọi)\s*$", re.I)
def _nhieu_ten(sau):
    """"... called A, B or C": tên nào trong đó cũng đúng, nên không hỏi riêng một tên."""
    return bool(_NHIEU_TEN.match(sau))

def _du_chat_tu_go(t, tn, w, lw, i, n, khac, noi_dung, chu_de_bai, q, dn, vb_lower, boi_canh="", c=""):
    """Kiểm tra câu tự gõ có đáp án đủ đặc trưng và phần còn lại đủ dữ kiện duy nhất."""
    ev = tn[t][1]
    tr = lw[i - 1] if i else ""
    sau = lw[i + n] if i + n < len(lw) else "."
    if boi_canh:
        wb = L.tach(boi_canh)
        kb, nb = _dem_tu_hiem_con_lai(wb, [x.lower() for x in wb], -1, 0, t)
        khac += kb
        noi_dung += nb
    if ev == {"lặp lại nhiều"} and khac < 3:
        return False
    if khac < 2 and not (noi_dung >= 4 and ("tiêu đề" in ev or "định nghĩa" in ev)):
        return False
    if tr == "" and sau in ("can", "may", "could", "might", "có thể") and len(re.sub(r"\([^)]*\)", "", q).split()) <= 9:
        return False
    hoi_full = (boi_canh + " " + q) if boi_canh else q
    co_so_rieng = bool(re.search(r"\d|(?<!^)\b[A-ZÀ-ỸĐ]\w{2,}", hoi_full))
    if L.hiem_tu(t) < .45 and not (khac >= 6 or (khac >= 4 and (co_so_rieng or "định nghĩa" in ev)) or (khac >= 3 and "tiêu đề" in ev and co_so_rieng)):
        return False
    if chu_de_bai and t != chu_de_bai and ev == {"lặp lại nhiều"} and re.search(rf"(?<!\w){L.mau(chu_de_bai)}(?!\w)", t):
        bo_cd = set(L.tach(chu_de_bai) if L is vi else chu_de_bai.split())
        ngoai = [x for x in (L.tach(t) if L is vi else t.split()) if x not in bo_cd]
        if ngoai and all(L.hiem(x) <= .46 for x in ngoai):
            return False
    if tr == "another" and ev == {"lặp lại nhiều"}:
        return False
    if tr in ("các", "những") and L.dac_trung(t) < .55 and ev == {"lặp lại nhiều"}:
        return False
    if vb_lower and _la_tu_loai_chung(t, tn, lw, i, n, vb_lower, c):
        return False
    if vb_lower and _co_tu_khac_khop(t, lw, i, n, tn, dn, vb_lower):
        return False
    return True

_DS_GIOI_TU_DAU = {
    "in", "on", "at", "to", "for", "from", "by", "with", "of", "as", "into", "onto", "upon",
    "through", "throughout", "during", "under", "beneath", "below", "above", "over", "between",
    "among", "across", "against", "within", "without", "before", "after", "around", "about",
    "via", "per", "toward", "towards", "near", "beside", "beyond", "despite", "except", "inside",
    "outside", "out", "off", "up", "down", "and", "or", "nor", "but",
    "which", "who", "whom", "whose", "that", "where", "when", "while", "whereas", "because",
    "although", "though", "since", "unless", "until",
    "của", "và", "hay", "hoặc", "nhưng", "mà", "rằng", "ở", "tại", "trong", "ngoài", "trên", "dưới",
    "giữa", "về", "cho", "từ", "với", "theo", "bằng", "như", "khi", "nếu", "vì", "do", "bởi",
    "để", "nên", "vào", "ra", "lên", "xuống", "qua", "đến", "tới", "sau", "trước",
}
_DS_KET_CUT = _DS_GIOI_TU_DAU | {
    "a", "an", "the", "this", "that", "these", "those", "its", "their", "his", "her", "my",
    "our", "your", "is", "are", "was", "were", "has", "have", "had",
    "các", "những", "một", "mỗi", "mọi", "là", "có", "gồm", "được", "bị",
}

def _ngoac_can_bang(s):
    return (
        s.count("(") == s.count(")")
        and s.count("[") == s.count("]")
        and s.count('"') % 2 == 0
        and s.count("“") == s.count("”")
    )

def _tach_ngoai_ngoac(s, sep_re):
    """Tách chuỗi theo sep_re chỉ tại các vị trí nằm ngoài ngoặc và ngoặc kép."""
    parts, start, par, sq, dq, q2 = [], 0, 0, 0, False, 0
    i, n = 0, len(s)
    while i < n:
        ch = s[i]
        if ch == "(": par += 1
        elif ch == ")" and par > 0: par -= 1
        elif ch == "[": sq += 1
        elif ch == "]" and sq > 0: sq -= 1
        elif ch == '"': dq = not dq
        elif ch == "“": q2 += 1
        elif ch == "”" and q2 > 0: q2 -= 1
        elif par == 0 and sq == 0 and not dq and q2 == 0:
            m = sep_re.match(s, i)
            if m:
                parts.append(s[start:i])
                i = m.end()
                start = i
                continue
        i += 1
    parts.append(s[start:])
    return [p.strip() for p in parts if p.strip()]

def _item_hop_le(x, max_words):
    ws = x.split()
    if not (1 <= len(ws) <= max_words) or "_" in x or not _ngoac_can_bang(x):
        return False
    xl = x.strip(" .").lower()
    if xl in ("etc", "v.v", "vv", "..."):
        return False
    w0 = ws[0].strip(".,;:()\"'“”").lower()
    wn = ws[-1].strip(".,;:()\"'“”").lower()
    return bool(w0 and wn and any(ch.isalpha() for ch in x) and w0 not in _DS_GIOI_TU_DAU and wn not in _DS_KET_CUT)

def _tach_chuoi_ds(s):
    """Tách danh sách nội dòng mà không cắt giữa cụm từ tại 'and'/'và' hay bên trong ngoặc."""
    semi = _tach_ngoai_ngoac(s, re.compile(r";\s*"))
    if len(semi) > 1:
        return semi
    has_comma_conj = bool(re.search(r",\s*(?:and|or|và|hoặc)\s+", s, re.I)) and len(_tach_ngoai_ngoac(s, re.compile(r",\s*(?:and|or|và|hoặc)\s+", re.I))) > 1
    parts = _tach_ngoai_ngoac(s, re.compile(r",\s*(?:(?:and|or|và|hoặc)\s+)?", re.I))
    if len(parts) == 1:
        return _tach_ngoai_ngoac(s, re.compile(r"\s+(?:and|or|và|hoặc)\s+", re.I))
    if not has_comma_conj:
        last = parts[-1]
        sub = _tach_ngoai_ngoac(last, re.compile(r"\s+(?:and|or|và|hoặc)\s+", re.I))
        if len(sub) >= 2:
            left = " ".join(sub[:-1]).strip() if len(sub) == 2 else None
            if (left and _item_hop_le(left, 6) and _item_hop_le(sub[-1], 6)
                    and not any(w.strip(".,;:()\"'“”").lower() in _DS_GIOI_TU_DAU for w in left.split()[-2:])):
                parts = parts[:-1] + [left, sub[-1]]
    return parts

def _ds_hop_le(ds_raw, cat_sau_dau=False, max_words=6):
    """Kiểm tra các mục danh sách đầy đủ, cùng kiểu, không chứa định danh code có '_'."""
    if not (3 <= len(ds_raw) <= 7):
        return None
    if any("_" in x or not _ngoac_can_bang(x) for x in ds_raw):
        return None
    if cat_sau_dau:
        kv = 0
        for x in ds_raw:
            if ":" in x:
                _, v = x.split(":", 1)
                vs = v.strip()
                if not vs or vs in ("''", '""') or len(vs.split()) <= 2:
                    kv += 1
        if kv >= 2:
            return None
        ds = [re.split(r" ?[:(–]| - ", x)[0].strip() for x in ds_raw]
    else:
        ds = [x.strip() for x in ds_raw]
    if not all(_item_hop_le(x, max_words) for x in ds):
        return None
    if L is en:
        clauses = [en._co_menh_de_chinh(x) for x in ds]
        infs = [x.lower().startswith("to ") for x in ds]
        if len(set(clauses)) > 1 or len(set(infs)) > 1:
            return None
    else:
        clauses = [vi._ve_co_vi_ngu_vi(x) for x in ds]
        if len(set(clauses)) > 1:
            return None
    return ds

def ap_mau(nh, tn, loai, chu_de_bai="", dn=None, noi=(), vb_lower="", code_ids=None, dut_cau=()):
    kq, c = [], nh.cau; vt = tn.vt
    if isinstance(c, tuple):                                        # danh sách sau dấu ':'
        dau, ds_raw = c; m = L.P_BAO_TRUOC.search(dau); so = None
        if m: so = L.SO_CHU.get(m[2].lower()) or (int(m[2]) if m[2].isdigit() else None)
        ds = _ds_hop_le(ds_raw, cat_sau_dau=True, max_words=7)
        if ds and (so is None or so == len(ds)) and not con_mo_ho(dau) and any(t in dau.lower() for t in tn):
            kq.append(("liệt kê", dau, ds, 60 + (12 if so else 0)))
        return kq
    if _cau_nua(nh, dut_cau): return kq
    if not nh.boi_canh and L.thieu_ten(c): return kq                 # "Hội nghị lần thứ sáu ...": của ai, về việc gì?
    m = L.LIET.match(c)
    if m and not con_mo_ho(c) and not L.Y_KIEN.search(c) and any(t in m["dau"].lower() for t in tn):
        ds = _ds_hop_le(_tach_chuoi_ds(m["ds"]), cat_sau_dau=False, max_words=6)
        if ds: kq.append(("liệt kê", m["dau"], ds, 58))
    mh = con_mo_ho(L.BO_THAY.sub("", c) if nh.boi_canh else c)
    if c.endswith(("?", "!", ",", ":")) or mh or not 6 <= len(c.split()) <= 45 or len(c) > 500: return kq
    tru = 14 if L.Y_KIEN.search(c) else 0
    tru += 6 if len(c.split()) > 32 else 0
    m = khop_dn_sach(c, code_ids=code_ids)
    if m and not nh.boi_canh:
        x = L.chuan(m["x"]); y = m["y"].strip()
        if x in tn and x in loai and "định nghĩa" in tn[x][1] and (not L.Y_XAU.match(y) or L.SO_SANH.match(y)):
            d = 60 + tn[x][0] / 5 - tru - (20 if L.MO_CUOI.search(y) else 0)
            if not lo(x, y): kq.append(("định nghĩa", L.HOI["dn"].format(y), x, d))
            kq.append(("thẻ nhớ", L.HOI["la"].format(x if L is en else m["x"].strip()[:1].upper() + m["x"].strip()[1:]), y, d - 4))
    if not kq and not nh.boi_canh:
        for x, y in dn_giua(c):
            if x in tn and not L.Y_KIEN.search(y):
                d = 56 + tn[x][0] / 5 - tru
                if not lo(x, y): kq.append(("định nghĩa", L.HOI["dn"].format(y), x, d))
                kq.append(("thẻ nhớ", L.HOI["la"].format(x), y, d - 4))
    m = getattr(L, "_DN2_COLON", L.DN2).match(c) or L.DN2.match(c)
    if m and L.chuan(m["x"]) in L.NHAN - L.NHAN_BO - L.NHAN_TRON and 1 <= len(nh.muc.split()) <= 7 and not nh.boi_canh:
        kq.append(("thẻ nhớ", L.HOI["nhan"].format(nh.muc, L.chuan(m["x"])), m["y"], 50 - tru))
    dut = _cau_bi_dut(c, nh.goc, nh.muc, dut_cau)
    if not dut:
        for m in L.GOI.finditer(c):
            x = L.chuan(m["x"]); q = L.hoi_ten(c, m, nh.boi_canh)
            if q and x in tn and not lo(x, q) and not _nhieu_ten(c[m.end("x"):]): kq.append(("tên gọi", q, x, 56 + tn[x][0] / 6 - tru))
        m = L.NAM.search(c)
        if m and len(re.findall(r"\b(1\d{3}|20\d{2})\b", c)) == 1 and not L.Y_KIEN.search(c) and not L.su_kien_mo(c):
            manh = [t for t in tn if tn[t][0] > 38 and re.search(rf"(?<!\w){L.mau(t)}(?!\w)", c, re.I)]
            if len(c.split()) >= 9 and (manh or re.search(r"(?<!^)(?<![.“] )\b[A-ZĐ][\w]+ [A-ZĐ]\w+", c)):
                kq.append(("mốc năm", c[:m.start(1)] + "_____" + c[m.end(1):], m[1], 54 - tru))
    if not nh.boi_canh and L.DUA_CAU_TRUOC.match(c): return [x for x in kq if x[0] != "tên gọi"]             # "Rather, ...", "X also ...": phải đọc câu trước mới trả lời được
    if not dut and (not kq or kq[0][0] == "mốc năm") and not _dong_nhom1_tu_choi(c, code_ids=code_ids) and len(re.findall(r"(?<!\w)[A-Za-z]\d?(?!\w)", c)) < 2:      # điền khuyết; bỏ câu nhiều ký hiệu và dòng nhóm 1 từ chối
        if ":" in c:
            truoc_colon = c.split(":", 1)[0].strip()
            m_bt = L.P_BAO_TRUOC.search(truoc_colon)
            if m_bt and ((L is en and en._x_la_menh_de(truoc_colon)) or (L is vi and vi._x_la_menh_de(truoc_colon))) and not any(t in m_bt.group(0).lower() for t in tn):
                return kq
        w = L.tach(c); lw = [t.lower() for t in w]; ung = []; dn = dn or {}
        dt = [t for t in lw if t not in L.HU_TU and t[0].isalpha() and L.hiem(t) > .45]
        vung_ten, kem_vt = _vung_ten_rieng(w)
        dai_hon_tn = [
            (a, b) for a in range(len(w)) for b in range(a + 2, min(len(w), a + 9) + 1)
            if L.dang_goc(_noi_ten(lw[a:b])) in tn
        ]
        for i in range(len(w)):
            if i >= 2 and w[i - 1] == "." and ((len(w[i - 2]) == 1 and w[i - 2].isalpha()) or w[i - 2].lower() in _TEN_VIET_TAT):
                continue
            for n in range(min(9, len(w) - i), 0, -1):
                t = L.dang_goc(_noi_ten(lw[i:i + n]))
                if len(lw[i:i + n]) < n or t not in tn: continue
                cat_ten = any(not (i + n <= a or b <= i) and (i, i + n) != (a, b) for a, b in vung_ten)
                cat_tn = any(ua <= i and i + n <= ub and (i > ua or i + n < ub) for ua, ub in dai_hon_tn)
                co_vt_sat = (i, i + n) in kem_vt or (i + n + 2 < len(w) and w[i + n] == "(" and bool(_ABBR_NGOAC.match(w[i + n + 1])) and w[i + n + 2] == ")")
                if cat_ten or cat_tn or co_vt_sat:
                    continue
                tr = lw[i - 1] if i else ""; sau = lw[i + n] if i + n < len(lw) else "."
                rieng = (not tr or tr in L.HU_TU - L.DINH_TRAI or not tr[0].isalnum()) and (sau in L.HU_TU - L.DINH_PHAI or not sau[0].isalpha())
                if rieng and sau in ("and", "or", "và", "hoặc") and i + n + 2 < len(lw) and (f"{t} {L.dang_goc(lw[i + n + 2])}" in tn or f"{L.dang_goc(lw[i + n + 2])} {t}" in tn):
                    rieng = False
                if rieng and getattr(L, "la_danh_tu_sau", None) and L.la_danh_tu_sau(w, lw, i, n):
                    rieng = False
                q = " ".join(w[:i] + ["_____"] + w[i + n:]); q = L.sua_hoi(re.sub(r" ([,.;:)%’])", r"\1", q).replace("( ", "("))
                khac_raw = sum(1 for z in dt if z not in t)
                khac, noi_dung = _dem_tu_hiem_con_lai(w, lw, i, n, t)
                if _DANG_DAT_TEN.search(q.split("_____")[0]) and _nhieu_ten(q.split("_____")[1]): break       # "được gọi là _____, B hay C"
                if t == chu_de_bai: break                           # đáp án lúc nào cũng là tên bài: quá dễ đoán
                if tr in ("-", "–", "\u2010", "\u2011", "\u2012", "/") and i > 1 and lw[i - 2][0].isdigit(): break            # 32-bit
                if len(re.sub(r"\([^)]*\)", "", q).split()) < 7: break               # bỏ ngoặc đi thì không còn dữ kiện
                if any(x in L.am_tiet(q) for x in [L.viet_tat(t)] if " " in t) or any(re.search(rf"(?<!\w){L.mau(u)}(?!\w)", q, re.I) for u in vt.get(t, ())): break    # CNS nằm cạnh "central nervous system"
                if rieng and khac_raw >= 3 and not lo(t, q) and lw.count(lw[i]) == 1 and not L.la_dong_tu(w, lw, i, n) and not _trong_ds_mo(w, lw, i, n, tn, t, c):
                    tot_tu_go = _du_chat_tu_go(t, tn, w, lw, i, n, khac, noi_dung, chu_de_bai, q, dn, vb_lower, nh.boi_canh, c)
                    if tot_tu_go or len(nhieu(t, q, "điền khuyết", tn, loai, dn, noi)) == 3:
                        diem_dk = 26 + tn[t][0] / 3 + min(8, khac_raw) - tru
                        ung.append((diem_dk + 6 * (L.dac_trung(t) >= .56), ("điền khuyết", q, t, diem_dk)))
                break
        if ung: kq.append(max(ung, key=lambda u: u[0])[1])
    return kq

# ---------- 4. đáp án nhiễu ----------
def do_trung(t, q, doan_noi):
    """Phần (0..1) nội dung câu hỏi q nằm chung một nhóm câu với t ở chỗ khác: gần 1 thì t cũng là đáp án đúng."""
    w = L.am_tiet(q); hoi = {p for p in zip(w, w[1:]) if not (p[0] in L.HU_TU and p[1] in L.HU_TU)}
    if len(hoi) < 3: return 0.0
    cao = 0.0
    for s in doan_noi:
        if re.search(rf"{_WB_L}{L.mau(t)}{_WB_R}", s):
            z = L.am_tiet(s); cao = max(cao, len(hoi & set(zip(z, z[1:]))) / len(hoi))
    return cao

def _thuat_ngu(t, tn, loai, dn):
    diem, b = tn.get(t, (0, ())); am = tuple(L.am_tiet(t))
    return ThuatNgu(t, am, tuple(w for w in am if w not in L.HU_TU), diem, "định nghĩa" in b, tuple(loai.get(t, "").split()[:2]),
                    frozenset(dn.get(t, ())), frozenset(tn.cha_con.get(t, ())) | frozenset(tn.cung_ds.get(t, ())))

def _nd_mo_ta(y):
    """Các từ có nghĩa của một mô tả. Mô tả của A nằm trọn trong mô tả của B thì B cũng là một A: hỏi A mà đưa B ra là có hai đáp án đúng."""
    return {w for w in L.am_tiet(y) if w not in L.HU_TU}

def nhieu(da, q, dang, tn, loai, dn, noi):
    if dang == "mốc năm":
        v = int(da); return [str(v + k) for k in random.Random(v).sample([-12, -8, -5, 4, 7, 10], 3)]
    if tn.ung_vien is None: tn.ung_vien = [_thuat_ngu(t, tn, loai, dn) for t in tn]
    uv = tn.ung_vien
    if dang == "định nghĩa" and (y := _nd_mo_ta(loai.get(da, ""))): uv = [u for u in uv if not (y <= _nd_mo_ta(loai.get(u.ten, "")) or re.search(rf"{_WB_L}{L.mau(da)}{_WB_R}", loai.get(u.ten, "")))]      # "mộ chí là bia ký ...": mộ chí cũng là một bia ký
    return chon(_thuat_ngu(da, tn, loai, dn), uv, tuple(L.am_tiet(q)), lambda t: do_trung(t, q, noi))

# ---------- 5. cổng chất lượng ----------
def sinh(vb, nguong=42, hat=1, k=40, bo_ids=None):
    dam = {L.chuan(x) for x in re.findall(r"\*\*([^*\n]{2,60})\*\*", vb)}; vb = re.sub(r" {2,}", " ", vb.replace("**", ""))      # chữ in đậm là một bằng chứng
    rng = random.Random(hat); doan = _bo_nhan_lap(tach_doan(vb), bo_ids[0] if bo_ids else None); dut_cau = _cau_mat_dau_cau(vb); tn, loai, dn, tf = tim_thuat_ngu(doan, dam, bo_ids=bo_ids)
    manh = {t for t in tn if tn[t][0] >= 40}
    nhom = gom(doan, manh, loai); noi = [(" ".join(n.goc)).lower() for n in nhom]
    top = [t for t, _ in tf.most_common(60) if t in tn][:2]             # chủ đề bài: nhắc nhiều gấp rưỡi thuật ngữ kế tiếp
    chu_de_bai = top[0] if len(top) == 1 or (top and tf[top[0]] >= 1.5 * tf[top[1]] and tf[top[0]] >= 8) else ""
    kq, dem, da_thay = [], Counter(), set()
    vb_lower = vb.lower()
    code_ids = bo_ids[0] if bo_ids else None
    for nh in nhom:
        for dang, q, da, d in ap_mau(nh, tn, loai, chu_de_bai, dn, noi, vb_lower, code_ids=code_ids, dut_cau=dut_cau):
            if d < nguong: continue
            mo_ta = da if dang == "thẻ nhớ" else q[q.find("“") + 1:q.rfind("”")] if dang == "định nghĩa" else ""
            if cau_rac(dang, q, da, mo_ta, " ".join(map(str, nh.cau)) if isinstance(nh.cau, tuple) else nh.cau, " ".join(nh.goc)): continue
            if dang == "liệt kê":
                hoi = L.HOI["ke"].format(len(da), q); dung = "; ".join(da); lc = [dung]      # nhớ lại, tự chấm
            else:
                khoa = (dang == "thẻ nhớ", da if dang != "thẻ nhớ" else q)
                if dem[khoa] >= 2 or q in da_thay: continue
                hoi, dung = (nh.boi_canh + " " + q if nh.boi_canh else q), da
                if nh.boi_canh and (dang == "thẻ nhớ" or lo(da, nh.boi_canh)): continue
                if dang == "thẻ nhớ": lc = [da]
                else:
                    nh3 = nhieu(da, q, dang, tn, loai, dn, noi); lc = [da] + nh3 if len(nh3) == 3 else [da]
                dem[khoa] += 1
            if dang == "thẻ nhớ" and L is en:
                m_x = re.search(r"“([^”]+)”", hoi)
                if m_x:
                    ten_x = _ten_the_nho(m_x.group(1), vb)
                    hoi = hoi[:m_x.start(1)] + ten_x + hoi[m_x.end(1):]
            da_thay.add(q)
            hoa = lambda s: _giu_chu_dau(s) if dang in ("liệt kê", "thẻ nhớ") else mat_chu(s, vb)
            lc = [hoa(x) for x in lc]; rng.shuffle(lc)
            if len(lc) == 1 and dang not in ("liệt kê", "thẻ nhớ"): dang += ", tự gõ"
            kq.append(dict(dang=dang, hoi=_giu_chu_dau(hoi), chon=lc, dap_an=hoa(dung), nguon=" ".join(nh.goc), muc=nh.muc, diem=round(d)))
    h = []                                                          # giữ k câu điểm cao nhất bằng Min-Heap: O(m log k)
    for i, x in enumerate(kq):
        if len(h) < k: heapq.heappush(h, (x["diem"], -i))
        elif (x["diem"], -i) > h[0]: heapq.heapreplace(h, (x["diem"], -i))
    return [kq[-i] for _, i in sorted(h, reverse=True)], tn, nhom

def _giu_chu_dau(s):
    """Viết hoa chữ cái đầu trừ các tên riêng bắt đầu bằng chữ thường (cAMP, mRNA)."""
    return s if len(s) >= 2 and s[0].islower() and s[1].isupper() else s[:1].upper() + s[1:]

def _rut_so_it_giu_hoa(x, t):
    """Giữ nguyên chữ hoa của tài liệu khi chuyển số nhiều về số ít khớp t."""
    if x.lower() == t:
        return x
    if x.lower().startswith(t):
        return x[:len(t)]
    x_norm = re.sub(r"\s*[-–\u2010\u2011\u2012]\s*", "-", x)
    t_norm = re.sub(r"\s*[-–\u2010\u2011\u2012]\s*", "-", t)
    if x_norm.lower().startswith(t_norm):
        diff = len(x_norm) - len(t_norm)
        return x[:-diff] if 0 < diff <= len(x) else x
    if x.lower().endswith("ies") and t.endswith("y"):
        return x[:-3] + "y"
    return t

_PREP_DAU_CAU_EN = {"in", "on", "at", "for", "with", "from", "by", "under", "across", "near", "inside", "between", "around", "through"}

def _trong_cau_en(vb, start):
    """True khi vị trí start nằm bên trong một câu (không ở đầu câu, đầu dòng hay dòng tiêu đề)."""
    line_start = vb.rfind("\n", 0, start) + 1
    line_before = vb[line_start:start]
    if line_before.lstrip().startswith("#"):
        return False
    before_in_sent = re.split(r"(?:[.!?]|:\s)\s*", line_before)[-1].strip(" \t\"'“”([")
    if not before_in_sent or re.match(r"^(?:[-*•–+]|\d+[.)])\s*$", before_in_sent):
        return False
    ws_b = [w.strip(".,;:()\"'“”") for w in before_in_sent.split() if w.strip(".,;:()\"'“”")]
    if not ws_b:
        return False
    return any(w[0].islower() for w in ws_b) or (len(ws_b) == 1 and ws_b[0].lower() in _PREP_DAU_CAU_EN)

def _ten_rieng_giu_s(t, vb):
    """Khi tài liệu luôn viết hoa (cả giữa câu) và luôn có 's' ở cuối, giữ nguyên 's' của tên riêng."""
    ms = list(re.finditer(rf"{_WB_L}{L.mau(t)}{_WB_R}", vb, re.I))
    if not ms:
        return None
    in_sent = False
    for m in ms:
        raw = m.group(0)
        if raw.lower() == t or not raw[-1].lower() == "s":
            return None
        ws = raw.split()
        for idx, w in enumerate(ws):
            if not w[0].isalpha():
                return None
            if (idx == 0 or idx == len(ws) - 1 or w.lower() not in en.HU_CHUC) and not w[0].isupper():
                return None
        if _trong_cau_en(vb, m.start()):
            in_sent = True
    if not in_sent:
        return None
    return Counter(m.group(0) for m in ms).most_common(1)[0][0]

def _ten_the_nho(t, vb):
    """Giữ chữ hoa đặc biệt (Wi-Fi, cAMP, T cell) trong câu hỏi thẻ nhớ, danh từ thường vẫn viết thường."""
    if L is en and (pn := _ten_rieng_giu_s(t, vb)):
        return pn
    ms = list(re.finditer(rf"{_WB_L}{L.mau(t)}{_WB_R}", vb, re.I))
    co_thuong = any(m.group(0).islower() for m in ms)
    for m in ms:
        x = _rut_so_it_giu_hoa(m.group(0), t)
        co_hoa_giua = any(ch.isupper() for w in x.split() for ch in w[1:])
        co_tat_hoa = any((len(w) >= 2 and w.isupper()) or re.match(r"^[A-Z](?:$|[-–])", w) for w in x.split())
        nhieu_hoa = sum(w[0].isupper() for w in x.split() if w[0].isalpha()) >= 2
        if co_hoa_giua or co_tat_hoa or (not co_thuong and nhieu_hoa):
            return x
    return t

def mat_chu(t, vb):
    """Lấy lại cách viết trong tài liệu: usb -> USB, adam smith -> Adam Smith."""
    if L is en and (pn := _ten_rieng_giu_s(t, vb)):
        return pn
    c = Counter(re.findall(rf"{_WB_L}{L.mau(t)}{_WB_R}", vb, re.I)); x = c.most_common(1)[0][0] if c else t
    if L is en and x.lower() != t and not x.isupper(): x = _rut_so_it_giu_hoa(x, t)      # quy về số ít, tránh lộ đáp án
    return x if not x.islower() else _giu_chu_dau(x)

def in_ra(kq):
    for i, x in enumerate(kq, 1):
        print(f"{i}. [{x['dang']} {x['diem']}] {x['hoi']}")
        for ch, l in zip("ABCD", x["chon"]): print(f"   {ch}. {l}{'  <- đúng' if l == x['dap_an'] else ''}")
        print(f"   Nguồn: {x['nguon'][:260]}")

def noi_dong(vb):
    """PDF xuống dòng giữa câu: nối lại nếu dòng trước chưa kết thúc câu và dòng sau bắt đầu bằng chữ thường."""
    ra = []; thuong = vb.lower()
    for d in vb.splitlines():
        d = d.strip()
        if ra and re.search(r"[^\W\d_]{2}-$", ra[-1]) and d[:1].islower():                        # "func-" + "tion"; từ ghép "peer-" + "to-peer" thì giữ gạch
            a, b = ra[-1].split()[-1], re.match(r"[\w-]+", d)[0]; giu = "-" in b or not (a + b).isascii() or f"{a}{b}".lower() in thuong
            ra[-1] = (ra[-1] if giu else ra[-1][:-1]) + d; continue
        if ra and ra[-1] and d and not ra[-1].startswith("# ") and ra[-1][-1] not in ".!?:;" and (d[0].islower() or ra[-1][-1] == ",") and not (DAU_CHU.match(d) or DAU_LA.match(d) or re.match(r"[a-z]{1,4}\)\s", d)): ra[-1] += " " + d
        else: ra.append(d)
    return "\n".join(ra)

# ---------- làm sạch chữ ----------
KI_TU_AN = re.compile(r"[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff\x00-\x08\x0e-\x1f\x7f]")
DAU_LA = re.compile(r"^\s*(?:[▪▫■□●○◦‣⁃∙▸►▶➢➤➔→⇒✓✔✗✘❖◆◇★☆§¤\ue000-\uf8ff]\s*)+")       # dấu đầu dòng, kể cả của phông Wingdings
DAU_CHU = re.compile(r"^\s*([ØüÜqvnloà])\s+(?=[^\W\d_])")                               # Wingdings đọc ra thành chữ cái
DAU_MUC = re.compile(r"^\s*([a-zA-Z]|[ivx]{2,4}|[IVX]{2,4})([.)])\s+(?=\S)")                # a) b) ii. IV.
def _dau_muc_that(dong):
    """Các kiểu 'A.' thật sự đánh số mục. 'E. coli', 'J. Smith' cũng mở bằng một chữ cái và dấu chấm: chỉ nhận khi có dãy bắt đầu từ A, B (hoặc i, ii)."""
    co = {m[1] for d in dong if (m := re.match(r"\s*([a-zA-Z]|[ivx]{2,4}|[IVX]{2,4})\.\s+(\S)", d)) and (m[1].islower() or not m[2].islower())}
    ra = set()
    for dau, canh in (("a", "ii"), ("A", "II")):
        i = ord(dau)
        while chr(i) in co: i += 1
        if i - ord(dau) >= 2: ra |= {chr(x) for x in range(ord(dau), i)}
        if canh in co: ra |= {x for x in co if set(x) <= set("ivx" if dau == "a" else "IVX")}
    return ra

def lam_sach(vb):
    """Bỏ kí tự ẩn, gộp khoảng trắng, đưa mọi kiểu đánh dấu đầu dòng về '- '."""
    vb = re.sub(r"\r\n?|[\x0b\x0c\x85\u2028\u2029]", "\n", unicodedata.normalize("NFC", vb))
    dong = re.sub(r"[^\S\n]+", " ", KI_TU_AN.sub("", vb)).split("\n")
    la_dau = lambda d: (m := DAU_CHU.match(d)) and d[m.end():m.end() + 1].isupper() and m[1]
    chu = {c for c, n in Counter(filter(None, map(la_dau, dong))).items() if n >= 2}            # chữ cái chỉ là dấu đầu dòng khi lặp lại nhiều dòng
    muc = _dau_muc_that(dong); ra = []
    for d in dong:
        if DAU_LA.match(d): d = "- " + DAU_LA.sub("", d)
        elif la_dau(d) in chu: d = "- " + d[DAU_CHU.match(d).end():]
        elif (m := DAU_MUC.match(d)) and (m[2] == ")" or len(m[1]) > 1 or m[1] in muc and (m[1].islower() or not d[m.end()].islower())): d = "- " + d[m.end():]
        ra.append(d)
    return "\n".join(ra)

def bo_dau_trang(trang):
    """Dòng lặp ở nhiều trang (tên trường, tên bài, số trang, mục lục bên lề) không phải nội dung.
    Dòng đầu trang được nới tới nửa số trang: tiêu đề hay lặp lại trên vài slide liền nhau."""
    khoa = lambda d: re.sub(r"\d+", "#", d.strip().lower())
    dem = Counter(x for t in trang for x in {khoa(d) for d in t.splitlines()}); nguong = max(3, .3 * len(trang)); ra = []
    for t in trang:
        dong = t.splitlines(); dau = next((i for i, d in enumerate(dong) if d.strip()), -1)
        ra.append("\n".join(d for i, d in enumerate(dong) if not d.strip() or _MUC_BO_QUA.match(d.strip()) or dem[khoa(d)] < (max(4, .5 * len(trang)) if i == dau else nguong)))
    return ra

def dat_tieu_de(trang):
    """PDF xuất từ slide: ít chữ mỗi trang, và dòng đầu trang là tiêu đề. 'Ngăn xếp' rồi 'Stack' thành 'Ngăn xếp (Stack)'."""
    so = sorted(len(t.split()) for t in trang if t.split())
    if len(so) < 4 or so[len(so) // 2] > 130: return trang
    ra = []
    for t in trang:
        d = [x.strip() for x in t.splitlines() if x.strip()]
        if d and len(d[0].split()) <= 10 and d[0][-1] not in ".!?;:," and not DAU_LA.match(d[0]) and d[0][0].isupper() \
                and not (len(d) > 1 and d[1][0].islower() and not re.match(r"(?:là|is|are)\b", d[1])):                    # dòng sau viết thường: dòng đầu chỉ là nửa câu
            ten_anh = lambda x: len(x.split()) <= 4 and not x.isupper() and bool(re.fullmatch(r"[A-Za-z][A-Za-z -]+", x))
            if len(d) > 2 and not d[0].isascii() and ten_anh(d[1]) and not ten_anh(d[2]): d[:2] = [f"{d[0]} ({d[1]})"]
            d[0] = "# " + d[0] + "\n"
        ra.append("\n" + "\n".join(d) + "\n")
    return ra

def chu_cua_doan(q, dam):
    """Chữ của một đoạn trong Word, PowerPoint. Giữ chỗ ngắt dòng mềm (Shift+Enter) và bọc ** quanh cụm in đậm, trừ khi cả đoạn đều đậm."""
    r_ = [x for x in q.runs if x.text.strip()]
    if not r_ or all(dam(x) for x in r_) or not any(dam(x) for x in r_): return noi_dong(q.text.replace("\x0b", "\n"))
    return noi_dong("".join(f"**{x.text.strip()}** " if dam(x) and 2 <= len(x.text.strip()) <= 60 else x.text for x in q.runs).replace("\x0b", "\n"))

def cac_hinh(ds):
    """Mọi hình trên slide, kể cả hình nằm trong nhóm."""
    for h in ds:
        if hasattr(h, "shapes"): yield from cac_hinh(h.shapes)
        else: yield h

class KhongDocDuoc(Exception):
    """File không đọc được; nội dung lỗi là câu tiếng Việt để hiện thẳng cho người dùng."""

def doc_file(p):
    """Đọc file thành chữ. Dấu tiếng Việt được gộp về một dạng (NFC), nếu không thì tách từ sẽ hỏng."""
    p = str(p); duoi = p.lower().rsplit(".", 1)[-1]
    if duoi in ("doc", "ppt"): raise KhongDocDuoc(f"Định dạng .{duoi} quá cũ. Hãy mở bằng Word hoặc PowerPoint rồi lưu thành .{duoi}x.")
    if duoi not in ("txt", "md", "docx", "pptx", "pdf"): raise KhongDocDuoc("Chỉ nhận file .txt, .md, .docx, .pptx và .pdf.")
    try:
        with open(p, "rb"): pass                                    # python-docx, python-pptx đổi lỗi mở file thành "file hỏng", nên thử mở trước
        return unicodedata.normalize("NFC", _doc(p))
    except ModuleNotFoundError as e:                                    # lỗi của người cài, không phải lỗi của file
        goi = {"docx": "python-docx", "pptx": "python-pptx", "pypdf": "pypdf"}.get(e.name, e.name)
        raise KhongDocDuoc(f"Thiếu thư viện để đọc file .{duoi}. Hãy cài thêm: pip install {goi}") from e
    except FileNotFoundError as e: raise KhongDocDuoc("Không tìm thấy file.") from e
    except PermissionError as e: raise KhongDocDuoc("Không mở được file. Hãy đóng Word hoặc PowerPoint đang mở file này rồi thử lại.") from e
    except Exception as e:
        if "Decrypt" in type(e).__name__: raise KhongDocDuoc("PDF này có mật khẩu. Hãy bỏ mật khẩu rồi thêm lại.") from e
        raise KhongDocDuoc("Không mở được file. File có thể bị hỏng hoặc sai định dạng.") from e

_BANG_COT_TRAI = {
    "term", "terms", "concept", "concepts", "name", "names", "word", "words",
    "keyword", "keywords", "item", "items", "topic", "topics", "component", "components",
    "protocol", "protocols", "method", "methods", "layer", "layers", "type", "types",
    "structure", "structures", "metric", "metrics", "symbol", "symbols",
    "khái niệm", "thuật ngữ", "tên", "từ khóa", "mục", "thành phần", "loại", "cấu trúc",
}
_BANG_COT_PHAI = {
    "definition", "definitions", "meaning", "meanings", "description", "descriptions",
    "explanation", "explanations", "function", "functions", "purpose", "purposes",
    "role", "roles", "details", "summary", "overview", "note", "notes", "example", "examples",
    "định nghĩa", "mô tả", "ý nghĩa", "giải thích", "chức năng", "vai trò", "nội dung",
    "công dụng", "tóm tắt", "ví dụ", "ghi chú", "đặc điểm",
}

def _la_tieu_de_bang_2_cot(l0, r0, data_rows):
    """True khi dòng đầu của bảng 2 cột chỉ đặt tên cho hai cột."""
    if not data_rows or l0[-1] in ".!?:;" or r0[-1] in ".!?:;":
        return False
    if len(l0.split()) > 4 or len(r0.split()) > 4:
        return False
    if re.search(r"\b(?:is|are|was|were|means|refers|là|gồm|bao gồm)\b", r0, re.I):
        return False
    if re.match(r"^(?:an?|the|một|các|những)\s+", r0, re.I):
        return False
    if l0.lower() in _BANG_COT_TRAI or r0.lower() in _BANG_COT_PHAI:
        return True
    return len(r0.split()) <= 3 and all(len(r[1].split()) >= max(5, len(r0.split()) + 3) for r in data_rows)

def _o_text(c, bold_fn, is_pptx):
    paras = c.text_frame.paragraphs if is_pptx else c.paragraphs
    return re.sub(r"\s+", " ", " ".join(chu_cua_doan(q, bold_fn) for q in paras)).strip()

def _bang_so_sanh(rows):
    """Bảng đặt hai thứ cạnh nhau ("Class | Object"): ô nào cũng là một câu về tên cột của nó, nên không ghép 'trái: phải'."""
    if len(rows) < 3 or any(len(r) != 2 for r in rows) or any(len(x.split()) > 4 for x in rows[0]): return False
    ve = lambda k: sum(r[k].lower().startswith(rows[0][k].lower() + " ") for r in rows[1:])
    return ve(1) * 2 >= len(rows) - 1 and ve(0) * 2 >= len(rows) - 1

def _doc_bang(bang, bold_fn, is_pptx=False):
    """Đọc bảng Word/PowerPoint: bảng 2 cột -> 'trái: phải' (bỏ tiêu đề cột), bảng khác -> từng ô theo hàng."""
    seen, rows = set(), []
    for r in bang.rows:
        cells = []
        for c in r.cells:
            if (is_pptx and getattr(c, "is_spanned", False)) or c._tc in seen:
                continue
            seen.add(c._tc)
            txt = _o_text(c, bold_fn, is_pptx)
            if txt:
                cells.append(txt)
        if cells:
            rows.append(cells)
    if not rows:
        return []
    if len(bang.columns) == 2 and not _bang_so_sanh(rows):
        start = 0
        if len(rows) >= 2 and len(rows[0]) == 2:
            data_rows = [r for r in rows[1:] if len(r) == 2]
            if _la_tieu_de_bang_2_cot(rows[0][0], rows[0][1], data_rows):
                start = 1
        return [f"{r[0]}: {r[1]}" if len(r) == 2 else r[0] for r in rows[start:]]
    return [txt for r in rows for txt in r]

def _mo_pdf(b):
    import io, pypdf
    try: r = pypdf.PdfReader(io.BytesIO(b)); len(r.pages); return r
    except pypdf.errors.PdfReadError:                                   # sau dấu hết file còn đuôi thừa (chữ kí số, rác khi tải về)
        return pypdf.PdfReader(io.BytesIO(b[:b.rindex(b"%%EOF") + 5]))

def trang_pdf(b):
    """Chữ của từng trang, chưa làm sạch. Một trang hỏng không được làm mất cả file: nó thành chuỗi rỗng, số trang không lệch."""
    trang, hong = [], 0
    for t in _mo_pdf(b).pages:
        try: trang.append(t.extract_text() or "")
        except Exception: trang.append(""); hong += 1
    if hong and hong == len(trang): raise ValueError("không đọc được trang nào")
    return trang

def _doc(p):
    duoi = p.lower().rsplit(".", 1)[-1]
    if duoi == "docx":
        import docx
        ra = []
        for khoi in mo_khung(docx.Document(p)).iter_inner_content():
            if hasattr(khoi, "rows"):
                dong = _doc_bang(khoi, lambda x: x.bold)
                if dong:
                    ra += ["", *dong, ""]
            else:
                ra.append(("\n# " + khoi.text + "\n") if khoi.style.name.startswith("Heading") else chu_cua_doan(khoi, lambda x: x.bold))
        return "\n".join(ra)
    if duoi == "pptx":
        import pptx
        ra = []
        for sl in pptx.Presentation(p).slides:
            td = sl.shapes.title
            if td is not None and td.has_text_frame: ra += ["", "# " + re.sub(r"\s+", " ", td.text_frame.text).strip(), ""]
            for sh in cac_hinh(sl.shapes):
                if sh.has_text_frame and (td is None or sh.shape_id != td.shape_id): ra += [chu_cua_doan(q, lambda x: x.font.bold) for q in sh.text_frame.paragraphs] + [""]
                elif getattr(sh, "has_table", False):
                    dong = _doc_bang(sh.table, lambda x: x.font.bold, is_pptx=True)
                    if dong: ra += dong + [""]
                elif so_do := smartart(sl.part, sh._element): ra += so_do + [""]
        return "\n".join(ra)
    if duoi == "pdf":
        with open(p, "rb") as f: du_lieu = f.read()
        return noi_dong("\n\n".join(dat_tieu_de(bo_dau_trang(trang_pdf(du_lieu)))))
    with open(p, "rb") as f: b = f.read()                           # Notepad trên Windows có thể lưu UTF-8 kèm BOM, UTF-16 hoặc cp1258
    for m in (["utf-16"] if b[:2] in (b"\xff\xfe", b"\xfe\xff") else ["utf-8-sig", "cp1258"]):
        try: return b.decode(m)
        except UnicodeDecodeError: pass
    return b.decode("utf-8", "replace")
