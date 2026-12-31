"""Gói tiếng Việt: tách từ, từ thông dụng và mẫu câu."""
import json, math, re, unicodedata
from .ba_phan import diem_cum, do_hiem, tach as _ghep_tu
from .du_lieu import doc_kem, nap_tu_dien

TD = nap_tu_dien()
_n = json.loads(doc_kem("thong_dung.json")); NEN, N_NEN, NGUONG = _n["df"], _n["n"], _n["nguong"]

HU_TU = set("""là và của các có được cho trong một những với không để khi thì mà ở từ này đó như theo về ra vào lên
xuống đến tới bằng hoặc hay nhưng nên vì do bởi nếu cũng đã đang sẽ rất hơn nhất mỗi mọi nhiều ít sau trước trên
dưới giữa cùng lại còn chỉ phải cần gồm nào gì ai đâu bị rồi tại qua lần nó chúng ta tôi họ ông bà người việc sự
cách điều đây ấy kia thường luôn vẫn đều vừa mới ngay cả hai ba bốn năm sáu bảy số vài thứ nữa thêm khá quá tức vậy
bao gồm bên cạnh ngoài ra đối với tuy nhiên thông qua dựa vào nhờ khiến giúp làm lấy đưa dùng gọi nằm thuộc trở thành
đầu tiên dành định nghĩa khái niệm gọi mang chạy tải viết đọc chia tách thành loại dạng kiểu tên họ phần nhóm mức
giúp tạo xem dạy học hỏi nói chọn thêm bớt mở đóng gửi nhận dẫn bán mua trả đặt giữ tăng giảm khác nhau tất cả toàn bộ một số hầu hết đa số chính cơ bản quan trọng khác lớn nhỏ cao thấp mạnh yếu""".split()) \
 | {"bao gồm", "bên cạnh", "ngoài ra", "đối với", "tuy nhiên", "thông qua", "dựa vào", "trở thành", "đầu tiên",
    "khác nhau", "tất cả", "toàn bộ", "một số", "hầu hết", "đa số", "cơ bản", "quan trọng", "chẳng hạn", "ví dụ",
    "thí dụ", "có thể", "sau đó", "trước đó", "do đó", "vì vậy", "như vậy", "từ đó", "hiện nay", "ngày nay", "chúng ta",
    "con người", "thực hiện", "sử dụng", "hoạt động", "quản lý", "cung cấp", "tạo ra", "bắt đầu", "yêu cầu", "cho phép",
    "phát triển", "nghiên cứu", "giải thích", "xuất hiện", "trực tiếp", "hiệu quả", "phổ biến", "đơn giản", "đặc biệt",
    "chủ yếu", "nhanh chóng", "dễ dàng", "cần thiết", "liên quan", "tương tự", "cụ thể", "rõ ràng", "khả năng", "sẵn có",
    "gọi là", "được gọi", "tức là", "nghĩa là", "như là", "cho là", "hay là", "điều khiển", "xử lý", "định nghĩa", "khái niệm", "phân loại", "bao gồm", "trao đổi", "thực thi", "truy xuất", "lưu trữ", "tìm hiểu", "vấn đề", "đảm bảo", "bảo đảm", "tính toán", "mô tả", "trình bày", "lựa chọn", "dành cho", "thay đổi", "xác định", "so sánh", "phân biệt", "áp dụng", "xây dựng", "thực tế", "đồng thời"}
MO_HO = re.compile(r"\b(này|đó|kia|ấy|trên đây|sau đây|dưới đây|ở trên|nói trên|kể trên|như trên|đã nêu|cả hai|cả ba|hình \d|bảng \d)\b", re.I)
Y_KIEN = re.compile(r"\b(có thể|có lẽ|đôi khi|tranh cãi|ý kiến|cho rằng|dường như|hình như|được cho là|nhiều người|theo ông|theo bà|chúng ta|chúng tôi|tôi|bạn|v\.v)\b", re.I)
P_DAITU = re.compile(r"^(Nó|Chúng)\s+(?=\S)")
P_DANH_NAY = re.compile(r"^(?:Các |Những |Loại )?(?P<n>[^\W\d_]+(?: [^\W\d_]+){0,2}) (?:này|đó)\s+(?=\S)")
P_MENH_DE = re.compile(r"^(Điều|Việc|Sự|Quá trình|Kết quả) (này|đó)\b|^(Do đó|Do vậy|Vì vậy|Vì thế|Như vậy|Như thế|Khi đó|Nhờ đó|Nhờ vậy|Từ đó|Kết quả là|Lúc này|Đây|Đó|Trong đó|Ở đây)\b")
P_NOI = re.compile(r"^(Tuy nhiên|Tuy vậy|Ngoài ra|Hơn nữa|Bên cạnh đó|Mặt khác|Đồng thời|Trong khi đó|Ngược lại|Cụ thể|Nói chung|Thông thường|Thực tế|Về cơ bản|Dẫu vậy|Nói cách khác|Trên thực tế|Theo đó|Hơn thế nữa|Thêm vào đó|Sau đấy|Sau đó|Do đấy),?\s+")
P_VIDU = re.compile(r"^(Ví dụ|Thí dụ|Chẳng hạn|VD)\b", re.I)
SO_CHU = dict(hai=2, ba=3, bốn=4, năm=5, sáu=6, bảy=7, tám=8, chín=9, mười=10)
P_BAO_TRUOC = re.compile(r"(gồm|có|chia (?:thành|làm)|theo)\s+(?:\w+\s+){0,3}?(hai|ba|bốn|năm|sáu|bảy|\d+)\s+[^.,;:]{2,50}?(?: chính| sau| sau đây| chính yếu sau)?$", re.I)

NHAN = {"ưu điểm", "khuyết điểm", "nhược điểm", "đặc điểm", "mục đích", "ý nghĩa",
        "vai trò", "chức năng", "nguyên nhân", "hậu quả", "giải pháp", "cách dùng", "lợi ích", "hạn chế", "nội dung", "kết quả",
        "tính chất", "nhiệm vụ", "mục tiêu", "ứng dụng", "thành phần", "cấu tạo", "điều kiện", "ký hiệu", "đơn vị", "công thức"}
NHAN_BO = {"lưu ý", "chú ý", "ghi chú", "kết luận", "tóm tắt", "tóm lại", "tổng kết", "nhận xét", "gợi ý", "cảnh báo",
           "chú thích", "ví dụ", "thí dụ", "bước", "mở đầu", "tiếp theo", "kế tiếp", "trước hết", "trước tiên"}
NHAN_TRON = {"input", "output", "đầu vào", "đầu ra", "bài toán", "nhắc lại", "lời giải", "tham khảo", "hình", "nội dung"}      # chỉ khi đứng một mình: "bài toán người du lịch" vẫn là thuật ngữ
NHAN |= NHAN_TRON
_NHAN_SO = re.compile(r"^(?:bước|ví dụ|thí dụ|lưu ý|chú ý|ghi chú|nhận xét|phần|mục|giai đoạn|trường hợp)\s+(?:\d+|[ivx]+|[a-z])$", re.I)
DINH_TRAI = {"người", "nhà", "sự", "tính", "độ", "bậc", "máy", "ngành", "môn", "con", "cái", "số"}
DINH_PHAI = {"cao", "thấp", "lớn", "nhỏ", "mới", "cũ", "chính", "khác", "chung", "riêng", "hơn"}

DN = re.compile(r"^(?:Trong [^,]{3,60}, |Theo [^,]{3,40}, )?(?:Một |Các |Những )?(?P<x>[^,;:“”\"]{2,60}?)(?: ?\((?P<g>[^)]{2,60})\))? (?P<v>là|được định nghĩa là|được hiểu là|(?:phát biểu|nói|cho) rằng) (?P<y>.+)$")
DN2 = re.compile(r"^(?P<x>[^,;:“”\"–]{2,50}?)(?: ?\((?P<g>[^)]{2,60})\))? ?(?::|–| - ) ?(?:tức là |nghĩa là |là )?(?P<y>[^\d].{24,})$")
_DN2_COLON = re.compile(r"^(?P<x>[^,;:“”\"]{2,55}?)(?: ?\((?P<g>[^)]{2,60})\))? ?: ?(?:tức là |nghĩa là |là )?(?P<y>[^\d].{24,})$")
LIET = re.compile(r"^(?P<dau>.{8,90}?\b(?:bao gồm|gồm có|gồm))(?: cả)? (?P<ds>[^.;:()]+)$")
Y_XAU2 = re.compile(r"^(ngoài ra|hầu hết|thông thường|một công ty|một người|tất cả|muốn|nhiều|trong đó|ví dụ|xem|hãy|có thể|thuỷ tổ của tất cả)\b", re.I)
KHONG_LA = re.compile(r"\b(tức|nghĩa|đó|gọi|có thể|có lẽ|không phải|không|chính|hay|như|cũng|vẫn|đều|thường|chỉ|coi|xem|đây|ví dụ|biết|rằng|nếu|khi|vì|để|sẽ|đã|đang|được|bị|hai|nhất|thế|thực chất|luôn|luôn luôn|thường xuyên|thỉnh thoảng|đôi lúc)$", re.I)
Y_XAU = re.compile(
    r"^(do|vì|để|khi|rất|không|của|cần|phải|có|từ|bởi|nhờ|sẽ|đã|đang|được|nơi mà|điều|như|những người|người|gì|bao|rằng|"
    r"ở|trong|theo|quan trọng|rõ ràng|dễ|khó|tốt|xấu|phổ biến|một trong|"
    r"giữa|trên|dưới|tại|ngoài|cạnh|gần|xung quanh|dọc theo|bên trong|bên ngoài|phía trên|phía dưới|phía trước|phía sau|"
    r"sau|trước|nếu|trường hợp|trong trường hợp|hễ|miễn là|chỉ khi|giả sử|(?:một )?cách (?:để|nhằm|giúp))\b",
    re.I,
)
GOI = re.compile(r"(?:được |còn được |còn |thường được |vẫn |còn có tên )?\bgọi là (?P<x>[^,;:.()“”\"]{2,50}?)(?: ?\((?P<g>[^)]{2,60})\))?(?=$|[,;.]|\s+(?:nằm|tọa lạc|thuộc|mà|khi|nếu|vì|để|nhằm|giúp|gồm|bao gồm|được|bị|bởi|do|là)\b)")
GLOSS = re.compile(r"(?P<x>[^\W\d_][^,;:.()“”\"]{1,50}?) ?\((?:tiếng Anh:? ?|còn gọi là |hay |viết tắt là |viết tắt: ?)?(?P<g>[^(),;]{2,50})\)")

_HYPHENS = ("-", "–", "\u2010", "\u2011", "\u2012")
_TOKEN = re.compile(r"\d+(?:[.,]\d+)*%?|_*[^\W\d_0-9]+(?:_[^\W_]+)+_*|_[^\W_]+|[^\W\d_]+(?:[-–\u2010\u2011\u2012/][^\W\d_]+)*|_+|[^\w\s]", re.U)
_VI_SO_DEM = {
    "không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín", "mười",
    "mươi", "chục", "trăm", "nghìn", "ngàn", "triệu", "tỷ", "tỉ", "đôi", "cặp", "vài", "mấy", "nửa",
}
_VI_SO_LUONG_PHRASE = {"số lượng", "tổng số", "một số", "đa số", "hầu hết", "phần lớn", "toàn bộ", "tất cả", "nhiều", "ít"}

def _dau_so_dem(ws):
    w0 = ws[0]
    if w0[0].isdigit() or w0 in _VI_SO_DEM or w0 in _VI_SO_LUONG_PHRASE:
        return True
    return len(ws) >= 2 and f"{ws[0]} {ws[1]}" in _VI_SO_LUONG_PHRASE

def chuan(s): return re.sub(r"\s+", " ", s).strip(" .,;:“”\"'").lower()
def tach(s, _=None): return _ghep_tu(_TOKEN.findall(s), TD)
def hiem(tu):
    """Độ đặc trưng 0..1 so với kho nền: từ thông dụng gần 0, từ chuyên ngành gần 1."""
    return do_hiem(math.log10(max(NEN.get(tu, NGUONG / 2), 1)), math.log10(N_NEN), 3)
def la_nhan_mo_dau(t):
    """Nhãn mở đầu bước, ghi chú, tóm tắt hoặc thứ tự — không phải thuật ngữ."""
    w = [x.lower() for x in tach(t, TD)]
    return t in NHAN_BO or bool(_NHAN_SO.match(t)) or (bool(w) and w[0] in NHAN_BO)

def danh_tu(ws):
    """Cụm có dạng thuật ngữ: 1-4 từ, không chứa hư từ hay động từ chung, không phải số; cho phép '-' ở giữa."""
    if not ws or ws[0] in _HYPHENS or ws[-1] in _HYPHENS or _dau_so_dem(ws):
        return False
    alpha = [w for w in ws if w not in _HYPHENS]
    return 1 <= len(alpha) <= 4 and all(
        w[0].isalpha() and "_" not in w and w not in HU_TU and w not in NHAN_BO and not all(s in HU_TU for s in w.split())
        for w in alpha
    ) and sum(len(w.split()) for w in alpha) <= 6

def dac_trung(cum):
    ws = [w.lower() for w in tach(cum, TD)]
    if not danh_tu(ws): return .5 if danh_tu_rong(ws) and len(ws) > 1 else 0.0
    alpha = [w for w in ws if w not in _HYPHENS]
    if len(alpha) == 1: return hiem(alpha[0]) if (len(alpha[0]) > 2 and (" " in alpha[0] or alpha[0].isascii() or hiem(alpha[0]) > .75)) else 0.0
    return diem_cum([hiem(w) for w in alpha], [hiem(" ".join(p)) for p in zip(alpha, alpha[1:])])

_CHU_THE_KHAC_VI = re.compile(
    r"^(?:các |những |một )?(?:nhà [^\W\d_]+|chuyên gia|giáo viên|giảng viên|sinh viên|học sinh|"
    r"nhân viên|tác giả|người dùng|người)\b",
    re.I,
)

def _y_noi_chuyen_khac(x, y):
    """Y là câu về chủ thể khác chứ không định nghĩa X."""
    if re.match(r"^(?:[A-Za-z0-9 ()]+\s+)?(?:là|gồm|bao gồm|dùng để|giúp|cho phép)\b", y, re.I):
        return False
    if _CHU_THE_KHAC_VI.match(y) and not re.match(r"^\S+(?:\s+\S+){0,5}\s+là\b", y, re.I):
        return True
    return bool(re.search(rf"(?<!\w){re.escape(x)}(?!\w)", y, re.I))

_PHO_TU_MUC_DO = re.compile(r"\b(?:rất|khá|quá(?!\s+trình)|vô cùng|cực kỳ|hết sức|tương đối)\b", re.I)
_MENH_DE_DN_VI = re.compile(r"\b(?:mà|để|nhằm|giúp|cho phép|dùng|khi|nếu|bởi|vì|do|nghĩa là|tức là)\b", re.I)
_QUAN_HE_VI = re.compile(
    r"\b(?:mà|để|nhằm|giúp|cho phép|dùng|có|gồm|chứa|bao gồm|hoạt động|làm|tạo|gây|thuộc|nơi|khi|"
    r"trong|trên|dưới|giữa|của|về|từ|bằng|theo|dựa|với|sau|trước|như|bởi|do|được|qua|tại|giảm|tăng|chỉ|tới|đến)\b",
    re.I,
)
_THU_TU_VI = re.compile(r"^(?:(?:một|các|những) )?(?:\S+ ){0,3}?(?:thứ (?:nhất|hai|ba|tư|năm|sáu|bảy|tám|chín|mười|\d+)|đầu tiên|cuối cùng)\b", re.I)
_DUY_NHAT_VI = re.compile(r"^(?:(?:một|các|những) )?(?:\S+ ){0,3}?duy nhất\b", re.I)
_NHAT_VI = re.compile(r"^(?:(?:một|các|những) )?(?:\S+ ){1,4}?nhất(?! định)\b", re.I)
_DONG_TU_VE_VI = re.compile(
    r"\b(?:là|có|ở|bị|được|đã|sẽ|đang|làm|tạo|gây|gửi|nhận|tăng|giảm|đưa|tách|hoạt động|thực hiện|sử dụng|trả|cần|phải|cho phép|cung cấp)\b",
    re.I,
)
_NOI_VE_PHU_VI = re.compile(r"^(?:và |hay |hoặc |nhưng |mà |như |tức là|nghĩa là|ví dụ|chẳng hạn|đặc biệt |chủ yếu |nhất là |giúp |để |nhằm |được |bị |là |theo đó|trong đó)\b", re.I)

_KE_VI = re.compile(r"^(?:(?:nói|cho|khẳng định|nêu|chỉ ra|giả sử|đề xuất)\s+rằng\b|(?:thực chất|về cơ bản|thực ra|trên thực tế)\s+(?:là|một)\b|(?:một\s+)?thuật ngữ\s+(?:dùng\s+để|chỉ)\b|(?:được|bị)\s+(?:điều chỉnh|kiểm soát|quy định|xác định|mô tả)\s+(?:\S+\s+){0,2}(?:để|sao cho)\b)", re.I)
_NHAN_XET_VI = re.compile(r"^(?:một\s+)?(?:mối\s+đe\s+dọa|nguy\s+cơ|rủi\s+ro|vấn\s+đề|thách\s+thức|trở\s+ngại|rào\s+cản|lợi\s+ích|lợi\s+thế|bất\s+lợi|nhược\s+điểm|hạn\s+chế|sai\s+lầm|gánh\s+nặng)\b", re.I)
_DAC_TRUNG_VI = re.compile(r"\b(?:mà|trong đó|nơi|khi|để|nhằm|làm|gây|tạo|dùng|giúp|cho phép|có|gồm|bao gồm|chứa)\b", re.I)

_KHEN_VI = re.compile(r"^(?:một\s+)?(?:[^\s,;]+\s+){1,3}?(?:quan trọng|hữu ích|phổ biến|then chốt|thiết yếu|cần thiết|vô giá|quý giá|quý báu|nổi tiếng)\b", re.I)
_NEU_DAC_DIEM_VI = re.compile(r"\b(?:được|dùng|mà|gồm|có|chứa|trong đó|nơi|cấu tạo|làm (?:từ|bằng)|rằng|khẳng định|phát biểu)\b", re.I)
_KE_THEM_VI = re.compile(r",?\s(?:nhưng|song|tuy nhiên)\s(?:(?:chúng ta|ta|người ta|chúng tôi|ông|bà|họ|nó)\b|[A-ZĐ]\w+ (?:chưa|không|đã)\b)")

def _dn_xau_vi(y, la_dn2=False):
    """True khi vế sau không phải định nghĩa (cảm tính, số thứ tự/so sánh nhất, lời kể/nhận xét hay chuỗi mệnh đề)."""
    y = y.strip()
    if _MO_TA_NOI_TIEP_VI.match(y) or _KE_THEM_VI.search(y) or (_KHEN_VI.match(y) and not _NEU_DAC_DIEM_VI.search(y)): return True                                               # khen chê hay kể chuyện, không nêu đặc điểm
    if _KE_VI.match(y) or (_NHAN_XET_VI.match(y) and not _DAC_TRUNG_VI.search(y)):
        return True
    if _THU_TU_VI.match(y) or _DUY_NHAT_VI.match(y):
        return True
    if _NHAT_VI.match(y) and len(y.split()) <= 14 and not re.search(r"[,;]|nghĩa là|tức là", y, re.I):
        return True
    if not la_dn2:
        if _PHO_TU_MUC_DO.search(y) and not re.search(r"[,;:]", y) and not _MENH_DE_DN_VI.search(y):
            return True
        ws_y = [w.lower() for w in tach(y, TD) if w[0].isalpha()]
        if 0 < len(ws_y) <= 8 and not re.search(r"[,;:]", y) and not _QUAN_HE_VI.search(y):
            if ws_y[-1] in HU_TU or hiem(ws_y[-1]) < .45:
                return True
    ve = [p.strip() for p in re.split(r"[,;]", y) if p.strip()]
    min_ve = 2 if la_dn2 else 3
    if len(ve) >= min_ve and not (la_dn2 and re.match(r"^(?:là|gồm|bao gồm|dùng để|giúp|cho phép)\b", y, re.I)):
        if sum(bool(_DONG_TU_VE_VI.search(p)) for p in ve) >= 2 and any(not _NOI_VE_PHU_VI.match(p) and _DONG_TU_VE_VI.search(p) for p in ve[1:]):
            return True
    return False

_VI_TU_LOAI_DAU = {
    "máy", "thiết bị", "công cụ", "dụng cụ", "hệ thống", "phương pháp", "quá trình", "quy trình",
    "nguyên tắc", "cơ chế", "bộ", "sự", "việc", "cách", "tính", "độ",
}
_VI_DONG_TU_X = {
    "là", "có", "gồm", "bao gồm", "được", "bị", "sẽ", "đã", "đang", "vừa", "mới", "sắp", "phải", "cần",
    "đo", "giữ", "truyền", "chuyển", "kiểm tra", "giải quyết", "xác định", "gửi", "nhận",
    "tạo", "gây", "làm", "chứa", "điều chỉnh", "bảo vệ", "giảm", "tăng",
    "tách", "chia", "duy trì", "đổi", "xử lý", "quản lý", "cung cấp", "sử dụng", "thực hiện", "hoạt động",
}
_VI_VI_TU_Y = _VI_DONG_TU_X | {"nằm", "thuộc", "xảy ra", "phát sinh", "mang", "dùng", "giúp", "cho phép"}
_VI_CHIA_VE_Y = re.compile(r"\s*,\s*(?:và|còn|nhưng|trong khi)\s+|\s+(?:còn|trong khi|nhưng|và)\s+|\s*[,;]\s+", re.I)
_VI_TIEP_PHU = re.compile(
    r"^(?:mà|trong đó|nơi|khi|để|nhằm|giúp|nghĩa là|tức là|chủ yếu là|đặc biệt là|ví dụ|chẳng hạn|"
    r"như|gồm|bao gồm|tạo|làm|gây|cho phép|là|có|được|bị|sẽ|đã|đang|hay|hoặc|"
    r"của|trong|trên|dưới|giữa|với|cho|từ|về|theo|bằng|tại|ở|qua|đến|tới|vì|nếu|do|bởi|tuy|mặc dù|sau khi|trước khi)\b",
    re.I,
)
_VI_GIOI_TU_MENH_DE = {"mà", "trong đó", "nơi", "khi", "để", "nhằm", "vì", "nếu", "do", "bởi"}
_VI_TR_CAT_XAU = {
    "mà", "rằng", "nếu", "khi", "vì", "bởi", "do", "nên", "để", "nhằm", "và", "hoặc", "hay", "nhưng", "còn",
    "của", "trong", "ngoài", "trên", "dưới", "giữa", "tại", "ở", "với", "cho", "từ", "về", "theo", "bằng",
    "như", "qua", "sau", "trước", "tới", "đến", "vào", "ra", "lên", "xuống", "là", "có", "gồm", "bao gồm",
    "được", "bị", "sẽ", "đã", "đang", "các", "những", "một", "mỗi", "mọi",
}
_VI_NOI_DS_TRUOC = re.compile(r"(?:^|\s)(?:gồm|bao gồm|như|của|với|từ|bằng|giữa)\s+(?:\S+\s+){0,3}\S+$", re.I)

_VI_XAY_RA = {"ra đời", "nổ ra", "xảy ra", "diễn ra", "xuất hiện", "sụp đổ", "biến mất", "trở thành", "bùng nổ", "tan rã"}
DUOI_DONG_TU = _VI_XAY_RA
_MO_TA_NOI_TIEP_VI = re.compile(r"^(?:một\s+)?(?:[^\s,;]+\s+){1,3}?(?:khác|nữa)\b", re.I)       # "phường in ra đời là ...": câu kể, không phải thuật ngữ

def _x_la_menh_de(x):
    """True khi vế X bản thân là một mệnh đề có động từ chứ không phải cụm thuật ngữ."""
    ws = [w.lower() for w in tach(x, TD) if w[0].isalpha()]
    if len(ws) >= 2 and ("mà" in ws or (ws[0] not in _VI_TU_LOAI_DAU and ws[0] not in _VI_CONTAINER_NOUNS and any(w in _VI_XAY_RA for w in ws[1:]))):
        return True
    if len(ws) < 3:
        return False
    if any(w in {"đã", "đang", "sẽ", "vừa", "mới", "sắp", "phải", "cần", "bị", "được", "là", "gồm", "bao gồm"} for w in ws):
        return True
    if ws[0] in _VI_TU_LOAI_DAU:
        return False
    start = 2 if ws[0] == "bộ" else 1
    if any(ws[i] in _VI_DONG_TU_X for i in range(start, len(ws) - 1)):
        return True
    cuoi = ws[-1].split()
    return len(cuoi) == 2 and cuoi[0] in _VI_DONG_TU_X and ws[0] not in {"máy", "thiết bị", "bộ"}

_VI_AUX_DAU = {
    "là", "có", "gồm", "bao gồm", "được", "bị", "sẽ", "đã", "đang", "vừa", "mới", "sắp", "phải", "cần",
    "nằm", "thuộc", "xảy ra", "phát sinh", "giúp", "cho phép",
}
_VI_CLAUSE_PRED_STRONG = _VI_AUX_DAU | {"tồn tại", "diễn ra", "khiến", "trở thành", "đóng vai trò", "cho biết", "cho thấy"}
_VI_CLAUSE_PRED = _VI_VI_TU_Y | {
    "biểu diễn", "phản ánh", "thể hiện", "khẳng định", "đòi hỏi", "đảm bảo", "bảo đảm",
    "quy định", "thiết lập", "tạo dựng", "chuyển đổi", "biến đổi", "chỉ ra", "nêu rõ", "làm rõ",
}
_VI_CONTAINER_NOUNS = {
    "nguyên nhân", "hệ thống", "quá trình", "quy trình", "phương pháp", "cơ chế", "công cụ", "chương trình",
    "kỹ thuật", "sơ đồ", "biểu đồ", "mô hình", "thực đơn", "kế hoạch", "bài toán", "hiệu quả", "khả năng",
    "tính", "sự", "cách", "dữ liệu", "thông tin", "thiết bị", "cấu trúc", "ứng dụng", "nhiệm vụ", "mục tiêu",
    "vai trò", "chức năng", "đặc điểm", "ưu điểm", "nhược điểm", "hạn chế", "tác động", "ảnh hưởng", "hiện tượng",
}
_VI_PREP_STOP = {"của", "trong", "trên", "dưới", "tại", "ở", "về", "cho", "với", "từ", "bằng", "qua", "theo", "giữa", "sau", "trước"}
_VI_NHAN_DUOC = {"nhận", "thu", "tìm", "đạt", "đo", "ghi", "lấy", "chọn", "mua", "bán"}

_VI_MO_VI_NGU = {
    "cũng", "luôn", "thường", "vẫn", "đều", "lại", "rồi", "đồng thời", "tiếp tục", "tự động", "trực tiếp", "sau đó",
    "thực hiện", "tiêu diệt", "nhận diện", "chuyển tiếp", "biến đổi", "cung cấp", "ngăn chặn", "loại bỏ",
    "thay thế", "bổ sung", "kích hoạt", "ức chế", "duy trì", "bảo vệ", "đảm bảo", "bảo đảm", "kiểm tra",
    "gửi", "nhận", "tiếp nhận", "tạo ra", "tạo thành", "gây ra", "hấp thụ", "giải phóng", "vận chuyển",
}
_VI_NOI_NHOM_NP = re.compile(
    r"^(?:(?:một|các|những)\s+)?(?:tập hợp|hỗn hợp|kết hợp|sự kết hợp|tổng|hiệu|tích|tỉ số|tỷ lệ|nhóm|chuỗi|dãy|hệ thống|cặp|bộ)\b",
    re.I,
)

def _ve_co_vi_ngu_vi(s, giu_de=False, cho_phep_dt_dau=False):
    """True nếu mệnh đề đầu của s có chủ ngữ riêng và vị ngữ rõ ràng."""
    s = re.sub(r"\([^)]*\)", "", s).strip()
    if not s or _VI_TIEP_PHU.match(s):
        return False
    stop = r"[,;—–]|\s+(?:mà|trong đó|nơi|khi|trước khi|sau khi|nếu|vì)\b" if giu_de else r"[,;—–]|\s+(?:mà|trong đó|nơi|khi|trước khi|sau khi|để|nhằm|vì|nếu)\b"
    first_clause = re.split(stop, s, maxsplit=1)[0].strip()
    rw = [w.lower() for w in tach(first_clause, TD) if w[0].isalpha()]
    dau_cam = _VI_AUX_DAU if cho_phep_dt_dau else (_VI_VI_TU_Y | _VI_MO_VI_NGU)
    if len(rw) < 4 or rw[0] in dau_cam or rw[1] == "rằng" or any(w in _VI_GIOI_TU_MENH_DE for w in rw[:2]):
        return False
    saw_prep = False
    for j in range(1, len(rw) - 1):
        w = rw[j]
        if w in _VI_PREP_STOP:
            saw_prep = True
            continue
        if w == "được" and rw[j - 1] in _VI_NHAN_DUOC:
            continue
        if w in _VI_CLAUSE_PRED_STRONG:
            if not (rw[j - 1] in _VI_CONTAINER_NOUNS and w in {"giúp", "cho phép"}):
                return True
            continue
        if not saw_prep and rw[j - 1] not in _VI_CONTAINER_NOUNS:
            if w in _VI_CLAUSE_PRED or (j >= 2 and w in (_VI_DONG_TU_X | {"nêu", "chỉ", "hình"}) and rw[j + 1] in {"rõ", "ra", "thành", "lại"}):
                return True
    return False

def _co_cap_mo_vi(tail, sep_s):
    tl = re.sub(r"\([^)]*\)", "", tail).lower()
    for a, b in (("cả", "và"), ("cả", "lẫn")):
        ms = list(re.finditer(rf"\b{a}\b", tl))
        if ms and not re.search(rf"\b{b}\b", tl[ms[-1].end():]):
            return True
    ms = list(re.finditer(r"\bgiữa\b", tl))
    if ms:
        sau = tl[ms[-1].end():].strip()
        if not re.search(r"\bvà\b", sau) and ("và" in sep_s or not re.match(r"^(?:các|những|hai|ba|nhiều)\b", sau)):
            return True
    return False

def _cat_menh_de_y(y):
    """Tách mệnh đề độc lập thứ hai; trả về (y_moi, 'cut'|'keep'|'drop')."""
    for m in _VI_CHIA_VE_Y.finditer(y):
        seg = y[:m.start()]
        if (seg.count("(") > seg.count(")") or seg.count("[") > seg.count("]")
                or (seg.count('"') % 2 == 1) or ((seg.count("“") - seg.count("”")) > 0)):
            continue
        left_y = seg.strip()
        right_y = re.sub(r"\([^)]*\)", "", y[m.end():]).strip()
        if not left_y or not right_y or _VI_TIEP_PHU.match(right_y):
            continue
        sep_s = m.group(0).strip().lower()
        if not _ve_co_vi_ngu_vi(right_y, giu_de=(sep_s in ("còn", "trong khi"))):
            continue
        if (left_y.count("(") != left_y.count(")") or left_y.count("[") != left_y.count("]")
                or left_y.count('"') % 2 == 1 or left_y.count("“") != left_y.count("”") or left_y[-1] in ",;:-–—/"):
            continue
        lw = [w.lower() for w in tach(left_y, TD) if w[0].isalpha()]
        if not lw or lw[-1] in _VI_TR_CAT_XAU:
            continue
        tail = re.sub(r"\([^)]*\)", "", left_y).strip()
        if _co_cap_mo_vi(tail, sep_s):
            return y, "drop"
        if sep_s in (", và", "và", ", hoặc", "hoặc", "hay"):
            sau_phay = tail.rsplit(",", 1)[-1].strip()
            in_sub = bool(re.search(r"\b(?:mà|trong đó|nơi|khi|nếu|vì|để|nhằm)\b", sau_phay, re.I))
            if "," not in sep_s and in_sub:
                continue
            if "," in tail and not _ve_co_vi_ngu_vi(sau_phay) and not re.search(r"\b(?:là|có|được|bị)\b", sau_phay, re.I) and not in_sub:
                continue
            if "," not in sep_s and (_VI_NOI_DS_TRUOC.search(tail) or (_VI_NOI_NHOM_NP.match(tail) and not re.search(r"\b(?:là|được|bị)\b", tail, re.I))):
                continue
            if "," not in sep_s and re.match(r"^[^,;]+?\s+của\s+", right_y, re.I) and not _ve_co_vi_ngu_vi(right_y.split(" của ", 1)[0]):
                continue
        elif sep_s == ",":
            if re.match(r"^[^,;]{1,40},\s*(?:và|hoặc|hay)\b", right_y, re.I) or _VI_NOI_DS_TRUOC.search(tail):
                continue
        return left_y, "cut"
    return y, "keep"

_VI_STATEMENT_HEAD = re.compile(r"^(?:định luật|quy tắc|nguyên lý|nguyên lí|thuyết|giả thuyết|định lý|định lí)(?:\s|$)", re.I)
_VI_STATEMENT_VERBS = re.compile(r"^(?:phát biểu|nói|cho)\s+rằng$", re.I)
_VI_DANH_HOA_TRUOC = {"sự", "việc", "cách", "tính", "độ", "bộ", "quá trình", "hệ", "chất", "phép", "nguyên lý", "định luật"}
_VI_VI_TU_MENH_DE = _VI_VI_TU_Y | {
    "không đổi", "không thay đổi", "không ngừng", "tỉ lệ", "tỉ lệ thuận", "tỉ lệ nghịch",
    "tỷ lệ", "tỷ lệ thuận", "tỷ lệ nghịch", "tương đương", "lớn hơn", "nhỏ hơn",
    "luôn", "đều", "không thể", "giữ nguyên", "bảo toàn", "phụ thuộc",
    "tồn tại", "diễn ra", "chuyển hóa", "biến đổi", "cân bằng", "biểu diễn",
    "truyền", "hút", "đẩy", "chứa", "chiếm", "mang", "sinh", "tự sinh", "mất",
}

def _la_ten_menh_de_vi(x):
    """True khi danh từ chính (đầu cụm) của X là định luật, quy tắc, nguyên lý, thuyết, giả thuyết hoặc định lý."""
    return bool(_VI_STATEMENT_HEAD.match(re.sub(r"\s+", " ", x).strip(" .,;:“”\"'()")))

def _la_menh_de_tron_ven_vi(y):
    """True khi Y trong 'X phát biểu/nói/cho rằng Y' là một mệnh đề trọn vẹn có chủ ngữ và vị ngữ."""
    if len(y.split()) < 5:
        return False
    if _ve_co_vi_ngu_vi(y):
        return True
    s = re.sub(r"\([^)]*\)", "", y).strip()
    if not s or _VI_TIEP_PHU.match(s):
        return False
    first_clause = re.split(r"[,;—–]|\s+(?:mà|trong đó|nơi|khi|nếu|vì)\b", s, maxsplit=1)[0].strip()
    rw = [w.lower() for w in tach(first_clause, TD) if w[0].isalpha()]
    if len(rw) < 4 or rw[0] in _VI_VI_TU_Y or any(w in _VI_GIOI_TU_MENH_DE for w in rw[:2]):
        return False
    for j in range(1, len(rw)):
        w = rw[j]
        if rw[j - 1] in _VI_DANH_HOA_TRUOC:
            continue
        if w in _VI_VI_TU_MENH_DE:
            return True
        if w == "bằng" and j < len(rw) - 1 and rw[j - 1] not in {"làm", "tính", "viết", "vẽ", "đo", "nối", "chia", "nhân", "cộng", "trừ"} and rw[j + 1] not in {"cách", "phương pháp"}:
            return True
        if w == "không" and j < len(rw) - 1 and rw[j - 1] not in {"nếu", "khi"}:
            return True
    return False

DUNG_NHU_DONG_TU = None                                            # tiếng Việt: một từ vừa là danh từ vừa là động từ mà không đổi dạng
# câu nối tiếp ý của câu trước: chỗ trống trong đó có nhiều đáp án đúng
DUA_CAU_TRUOC = re.compile(r"^(?:thay vào đó|lúc này|khi ấy|cùng lúc|(?:một|hai|ba|bốn|các|những) (?:\S+ ){1,4}(?:khác|còn lại)\b|(?:\S+ ){1,4}cũng\b(?! (?:gọi|được gọi|như)\b))", re.I)

# câu chỉ có mệnh đề phụ: mở bằng "Vì", "Mặc dù", "Mà" mà không có vế chính
MENH_DE_PHU = re.compile(r"^(?:vì|bởi vì|bởi|mặc dù|mặc dầu|dù|tuy|mà)\b", re.I)
MENH_DE_CHINH = re.compile(r"\b(?:nên|cho nên|nhưng|vẫn|thì|song|mà lại)\b", re.I)

# ---------- câu thiếu ngữ cảnh: chỉ người đọc cả bài mới biết đang nói về cái gì ----------
_THU_TU_LAN = re.compile(r"\b(?:lần thứ|thứ) (?:nhất|hai|ba|tư|bốn|năm|sáu|bảy|tám|chín|mười(?: \w+)?|\d+|[IVX]+)\b(?P<sau>[^,;.]{0,60})", re.I)
_LOAI_SU_KIEN = {"cuộc", "kỳ", "kì", "đợt", "phiên", "vòng", "giai đoạn", "bước", "hội nghị", "hội thảo", "đại hội", "cuộc họp", "hội đàm", "thời kỳ", "chặng", "chiến dịch", "nhiệm kỳ"}
_CO_TEN = re.compile(r"^\s+(?:của|tại|ở|về|do|trong)\b")
_DA_KE = re.compile(r"\b(?:đầu tiên|thứ nhất|(?:hai|ba|bốn|năm|sáu|bảy|tám|chín|mười) (?:" + "|".join(sorted(_LOAI_SU_KIEN, key=len, reverse=True)) + r"))\b", re.I)

def thieu_ten(c):
    """True khi câu nói về "hội nghị lần thứ sáu", "giai đoạn thứ ba" mà không cho biết là của cái gì."""
    for m in _THU_TU_LAN.finditer(c):
        truoc = [w.lower() for w in tach(c[:m.start()])]
        if not truoc or truoc[-1] not in _LOAI_SU_KIEN and not (len(truoc) >= 2 and truoc[-2] == "cuộc"):
            continue                                               # "Chiến tranh thế giới lần thứ hai": phần đứng trước đã là tên
        if not _CO_TEN.match(m["sau"]) and not m["sau"].strip()[:1].isupper() and not _DA_KE.search(c[:m.start()]):
            return True
    return False

_BO_MOC = re.compile(r"^(?:(?:Tiếp đến|Ngoài ra|Tuy nhiên),? )?(?:(?:vào|đến|từ|trong|tới|khoảng) )?(?:(?:đầu|giữa|cuối) )?(?:ngày \d+ )?(?:tháng \w+ )?năm \d{4},?\s+", re.I)
_TU_DAU_MO = re.compile(r"^(?:(?:kể )?từ đó|sau đó|trước đó|(?:lúc|khi) (?:đó|ấy)|cho đến nay)\b", re.I)
_MO_TRANG = re.compile(r"^(?:vì|bởi vì|mặc dù|dù|tuy|sau|sau khi|trước|trước khi|khi|trong|tại|ở|từ|với|nhờ|theo)\b", re.I)
_DAI_TU_NGUOI = {"ông", "bà", "anh", "chị", "cô", "ông ấy", "bà ấy", "nó", "họ", "chúng", "người này", "chúng ta", "chúng tôi"}

def su_kien_mo(c):
    """True khi câu có mốc năm mà chủ ngữ là đại từ, bị thiếu, hoặc chỉ là một danh từ chung ("thành phố", "hội nghị")."""
    s = _BO_MOC.sub("", c)
    if _TU_DAU_MO.match(s):
        return True
    dau, _, sau = s.partition(", ")
    if sau and _MO_TRANG.match(dau) and not any(x[0].isupper() for x in dau.split()[1:]):
        s = sau                                                    # xét chủ ngữ của vế chính, sau "Mặc dù ...," hay "Sau ...,"
    w = tach(s); lw = [x.lower() for x in w]
    if len(w) < 3:
        return True
    if lw[0] in _DAI_TU_NGUOI:
        return not w[1][0].isupper()
    if lw[0] in _VI_AUX_DAU or lw[0] in _VI_VI_TU_Y:
        return True
    ten = s is not c and w[0][0].isupper() or w[0].isascii()        # đứng giữa câu mà viết hoa thì là tên riêng
    return not ten and (lw[1] in _VI_VI_TU_Y or lw[1] in _VI_CLAUSE_PRED or lw[1] in HU_CHU_VI) and dac_trung(lw[0]) < .56

HU_CHU_VI = {"đã", "sẽ", "đang", "được", "bị", "không", "có", "là", "bắt đầu", "kết thúc"}

# định nghĩa phải nhờ một thứ khác mới hiểu, hoặc chỉ là lời giao bài
SO_SANH = re.compile(r"^(?:(?:một|các|những) )?(?:(?:khái niệm|thứ|điều|cái gì đó) )?(?:(?:rất|khá|gần|hơi|cũng|gần như|hầu như|hoàn toàn|về cơ bản) )*"
                     r"(?:giống (?:hệt )?(?:như|với)|giống hệt|tương tự(?: như| với)?|tựa như|như (?:là )?một|cùng loại với)\b", re.I)
MO_LOAI = re.compile(r"^(?:một|" + "|".join(sorted(("cấu trúc", "tập hợp", "quá trình", "phương pháp", "kỹ thuật", "kĩ thuật", "thuật toán", "hệ thống", "công cụ",
                     "thiết bị", "mô hình", "ngôn ngữ", "giao thức", "loại", "dạng", "kiểu"), key=len, reverse=True)) + r")\b", re.I)
Y_GIAO_BAI = re.compile(r"^(?:(?:một |các |những )?(?:bài tập|nhiệm vụ|yêu cầu|hoạt động|câu hỏi|bài thực hành) (?:của|cho|dành cho) (?:các )?(?:sinh viên|học sinh|người học|lớp|nhóm)\b"
                        r"|(?:Hãy|Viết (?:các|một|những|hàm|chương trình|đoạn|mã))\b)")

def khop_dn(c, code_ids=None):
    m = DN.match(c)
    if m and not KHONG_LA.search(m["x"]) and not Y_XAU.match(m["y"]) and not la_nhan_mo_dau(chuan(m["x"])) and not _x_la_menh_de(m["x"]):
        is_stmt = bool(m["v"] and _VI_STATEMENT_VERBS.match(m["v"]))
        if is_stmt and not _la_ten_menh_de_vi(m["x"]):
            return None
        if _dn_xau_vi(m["y"]): return None
        y, st = _cat_menh_de_y(m["y"])
        if st == "drop": return None
        if st == "cut":
            if len(y.split()) < 5:
                return None
            m = DN.match(c[:m.start("y")] + y)
            if not m or _dn_xau_vi(y): return None
        if is_stmt and not _la_menh_de_tron_ven_vi(y):
            return None
        return m
    m = _DN2_COLON.match(c) or DN2.match(c)
    if m and not Y_XAU.match(m["y"]) and not Y_XAU2.match(m["y"]) and m["y"].count(",") < 4 and sum(t not in ("-", "–") for t in m["x"].split()) <= 5:
        x = chuan(m["x"])
        if not la_nhan_mo_dau(x) and not _x_la_menh_de(m["x"]) and not _y_noi_chuyen_khac(x, m["y"]):
            if _dn_xau_vi(m["y"], la_dn2=True): return None
            y, st = _cat_menh_de_y(m["y"])
            if st == "drop": return None
            if st == "cut":
                if len(y.split()) < 5:
                    return None
                m = m.re.match(c[:m.start("y")] + y)
                if not m or _dn_xau_vi(y, la_dn2=True): return None
            return m

def bo_dau_chu(s): return "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c)).replace("đ", "d")

def gan_giong(d, thieu, h):
    """True khi cả thuật ngữ (từ hai âm tiết) nằm sẵn trong câu hỏi, chỉ khác dấu hoặc thừa, thiếu một chữ cái."""
    from .sinh_cau_hoi import _lech_mot_chu
    n, da = len(d), bo_dau_chu(" ".join(d))
    if n < 2 or len(da) < 6:
        return False
    for i in range(len(h) - n + 1):
        x = bo_dau_chu(" ".join(h[i:i + n]))
        if x == da or (abs(len(x) - len(da)) == 1 and _lech_mot_chu(x, da)):
            return True
    return False

def viet_tat(t): return "".join(a[0] for a in t.split())


def mau(t): return re.sub(r"(?:\\ )?(?:\\?[-–\u2010\u2011\u2012])(?:\\ )?", lambda _: r"\s*[-–\u2010\u2011\u2012]\s*", re.escape(t))
def dang_goc(t): return t
HOI = {"dn": "Khái niệm nào được mô tả: “{}”?", "la": "{} là gì?", "ten": "{} được gọi là gì?", "ke": "Kể đủ {} mục: {}...", "nhan": "{}: {} là gì?"}
NAM = re.compile(r"(?<!những )(?<!\w)[Nn]ăm (1\d{3}|20\d{2})(?!\d)")
BO_MAO_TU = re.compile(r"^(?:một|các|những) ", re.I)
BO_DAU = re.compile(r"^(một|các|những|tập hợp|loại|dạng) ")
BO_CHU_NGU = re.compile(r"^(một|các|những|mỗi|trong [^,]{3,40},) ")
MO_CUOI = re.compile(r"\b(sau|trước|lúc|thời|khi) đó\b|thông thường đây", re.I)
TRUOC_GOI = re.compile(r"\b(được|là|còn)$")
MO_HO_OK = re.compile(r"\b(khi|sau|trước|từ|do|trong) đó\b", re.I)
BO_THAY = re.compile(r"^(\S+ ){1,4}(này|đó) ")
TACH_DS = re.compile(r",\s*(?:và\s+)?|\s+và\s+")
NGUONG_DN = .42
def am_tiet(s): return re.findall(r"[^\W_]+", s.lower())
def co_danh_nay(c): return bool(P_DANH_NAY.match(c))
def thay_danh_nay(c, cd, loai):
    """'Cấu trúc này ...' <- 'Ngăn xếp là CẤU TRÚC dữ liệu ...'"""
    m = P_DANH_NAY.match(c)
    if loai.get(cd, "").startswith(m["n"].lower()): return cd[:1].upper() + cd[1:] + " " + c[m.end():]
def chu_ngu(cd, dt): return cd[:1].upper() + cd[1:]
def hoi_ten(c, m, boi_canh):
    truoc = c[:m.start()].rstrip(" ,")
    if len(truoc.split()) >= 5 and not TRUOC_GOI.search(truoc) and "(" not in truoc[-3:]: return HOI["ten"].format(truoc)
_VI_KET_DUT = {
    "là", "làm", "gồm", "bao gồm", "trở thành",
    "của", "bằng", "với", "cho", "từ", "về", "theo", "tại", "ở", "giữa", "qua", "tới", "đến",
    "để", "nhằm", "vì", "do", "bởi", "như", "nếu", "khi", "mà", "rằng", "thì", "nên",
    "và", "hay", "hoặc", "nhưng", "còn",
    "các", "những", "một", "mỗi", "mọi", "sẽ", "đã", "đang", "vừa", "mới", "sắp", "bị",
    "trong", "trên", "dưới", "sau", "trước", "vào",
}
_VI_RA_OK = {"xảy", "diễn", "đầu", "thoát", "phát", "tỏa", "chảy", "đi", "bước", "nổ", "bùng", "trôi", "lộ", "mở", "vào"}
_VI_VI_TRI_OK = {"bên", "phía", "ở", "về", "từ", "nói", "kể", "bước", "lần", "mặt", "phần", "lớp", "ngăn", "vùng", "đầu", "đi", "chảy", "truyền", "đưa", "nạp", "hấp"}

def cau_ket_dut(s):
    """True khi câu kết thúc bằng từ đòi hỏi phần tiếp theo (hệ từ, giới từ, mạo từ, liên từ)."""
    s = re.sub(r"[.!?;:,\"”’')\]\s]+$", "", s.strip())
    if not s:
        return False
    ws = [w.strip(".,;:()\"'“”").lower() for w in s.split() if w.strip(".,;:()\"'“”")]
    if not ws:
        return False
    last = ws[-1]
    prev = ws[-2] if len(ws) >= 2 else ""
    if last == "ra":
        return prev not in _VI_RA_OK
    if last == "có":
        return prev != "sẵn"
    if last in {"trong", "trên", "dưới", "sau", "trước", "vào"}:
        return prev not in _VI_VI_TRI_OK
    if last in _VI_KET_DUT:
        return True
    return len(ws) >= 2 and f"{prev} {last}" in {"bao gồm", "gồm có", "trở thành", "nghĩa là", "tức là"}

def sua_hoi(q): return q
VIET_TAT_CHAM = None
DN_GIUA = []
DONG_NGHIA = re.compile(
    r"(?P<x>[^\W\d_][^,;:.()“”\"]{1,45}?)(?:,\s*(?:hay còn gọi là|còn gọi là|tức là|nghĩa là)|\s+(?:còn gọi là|hay còn gọi là))\s+(?P<g>[^\W\d_][^,;:.()“”\"]{1,45}?)(?=[,.;)]|$)",
    re.I,
)
def danh_tu_rong(ws):
    """Cho phép 'của/và/về/cho/trong/-' ở giữa tên khái niệm dài ở vị trí định nghĩa hoặc chú thích."""
    if not 1 <= len(ws) <= 9 or not all(((w[0].isalpha() and "_" not in w) or w in _HYPHENS) for w in ws):
        return False
    if not ws[0][0].isalpha() or not ws[-1][0].isalpha() or _dau_so_dem(ws):
        return False
    if len(ws) <= 4 and danh_tu(ws):
        return True
    if ws[0] in HU_TU or ws[0] in NHAN_BO or ws[-1] in NHAN_BO:
        return False
    if ws[-1] in HU_TU and not (len(ws) >= 3 and ws[-2] in _HYPHENS):
        return False
    for i, w in enumerate(ws):
        if w in _HYPHENS:
            if i == 0 or i == len(ws) - 1 or ws[i - 1] in {"là", "và", "hoặc", "hay", "nhưng", "vì", "nếu", "khi"} or ws[i + 1] in {"là", "và", "hoặc", "hay", "nhưng", "vì", "nếu", "khi"}:
                return False
            continue
        if w in HU_TU and not (w in ("của", "và", "về", "cho", "trong") and 0 < i < len(ws) - 1) and not (i > 0 and ws[i - 1] in _HYPHENS) and not (i + 1 < len(ws) and ws[i + 1] in _HYPHENS):
            return False
    return any(w[0].isalpha() and w not in HU_TU for w in ws)
def lap(f, d, n): return f >= 4 and d >= .5
_VI_TRUOC_DONG_TU = {"phải", "nên", "sẽ", "đang", "đã", "vừa", "sắp", "hãy", "đừng", "chớ"}
_VI_CAP_DONG_TU = {("có", "thể"), ("không", "thể"), ("không", "nên"), ("không", "phải"), ("còn", "phải"), ("cần", "phải")}

def hiem_tu(t):
    """Độ hiếm cao nhất của cụm hoặc từng từ tách được trong tiếng Việt."""
    return max(dac_trung(t), max((hiem(x) for x in tach(t, TD)), default=0.0))

def la_dong_tu(w, lw, i, n):
    """True khi cụm tại vị trí i..i+n đứng ngay sau từ chỉ thì/thể/tình thái động từ."""
    tr = lw[i - 1] if i else ""
    tr2 = lw[i - 2] if i >= 2 else ""
    sau = lw[i + n] if i + n < len(lw) else "."
    if tr == "nên" and sau in {"sẽ", "đã", "đang", "có", "không", "cần", "phải", "thường", "luôn", "vẫn", "cũng"}:
        return False
    return tr in _VI_TRUOC_DONG_TU or (tr2, tr) in _VI_CAP_DONG_TU

P_BAI_TAP = re.compile(r"^(Hãy|Nêu|Trình bày|Cho biết|Bài tập|Câu hỏi|Bài \d|Câu \d|Viết chương trình|Giải thích vì sao)\b")
_VI_OBJ_NOTE = re.compile(
    r"\bmục\s+tiêu\s+(?:bài\s+học|học\s+tập|chương)\b"
    r"|^(?:Sinh viên|Học sinh|Người học)\s+(?:sẽ|cần|phải|có thể|được yêu cầu|nắm vững)\b"
    r"|^(?:Sau khi học|Kết thúc bài|Kết thúc chương|Mục tiêu(?: bài học)?)\b"
)
_VI_IMP_AMB = re.compile(r"^(?:Liệt kê|Chứng minh|Phân tích|So sánh|Xác định|Thiết kế|Xây dựng|Mô tả|Vẽ|Kiểm tra)\b")

def la_bai_tap(c):
    """True khi câu là đề bài tập, mệnh lệnh thực hành hoặc mục tiêu bài học."""
    if P_BAI_TAP.match(c) or _VI_OBJ_NOTE.search(c):
        return True
    if _VI_IMP_AMB.match(c) and not _ve_co_vi_ngu_vi(c, cho_phep_dt_dau=True):
        return True
    return False

# ---------- khái niệm nằm ở tiêu đề, định nghĩa nằm ở dòng dưới ----------
TD_SO = re.compile(r"^(?:(?:Chương|Bài|Phần|Mục|Tiết) *)?(?:\d+(?:\.\d+)*|[IVX]+(?=[.):]))[.):]* *[-–:]? *", re.I)
TD_DAU = re.compile(r"^(?:Khái niệm(?: về)?|Định nghĩa(?: về)?|Giới thiệu(?: về)?|Tổng quan(?: về)?|Thế nào là|Khái quát(?: về)?) +", re.I)
TD_DUOI = re.compile(r" *(?:là gì *\??|\((?:tiếp theo|tiếp|tt|cont\.?|\d+(?:/\d+)?)\)|\d+/\d+)$", re.I)
TD_XAU = re.compile(r"^(?:Các|Một số|Những|Ví dụ|Bài tập|Câu hỏi|Nội dung|Mục tiêu|Mục lục|Tài liệu|Kết luận|Tổng kết|Ứng dụng|Cài đặt|So sánh|Phân loại|Ưu|Nhược|Cách|Tại sao|Vì sao|Khi nào|Đặc điểm|Lịch sử|Yêu cầu|Thực hành|Giải|Chứng minh|Xây dựng|Thiết kế|Minh hoạ|Minh họa)\b", re.I)
TD_LA = re.compile(r"^(?:Là|là) (?P<y>\S.{14,})$")
TD_NHAN = re.compile(r"^(?:Định nghĩa|Khái niệm|ĐN|KN) ?[:–-] ?(?:là |Là )?(?P<y>\S.{14,})$", re.I)
LOAI = set("cấu trúc|tập|tập hợp|quá trình|phương pháp|kỹ thuật|kĩ thuật|thuật toán|giải thuật|hệ thống|công cụ|phần mềm|chương trình|thiết bị|mô hình|ngôn ngữ|giao thức|hàm|kiểu|kiểu dữ liệu|"
           "hiện tượng|đại lượng|tỉ lệ|tỷ lệ|tổng|đơn vị|chuỗi|dãy|danh sách|cơ chế|nguyên lý|nguyên tắc|quy tắc|dạng|loại|bộ|khoảng|khả năng|trạng thái|một|nhóm|tổ chức|chất|hợp chất".split("|"))
KHONG_CUM = re.compile(r"\b(phải|cần|nên|sẽ|đã|đang|không thể|có thể|bị|thường|rất|vẫn|cũng|này|đó|số \d)\b|[:?!]", re.I)
KIEU_BIEN = re.compile(r"^(?:tập|tập hợp|hàm|hàm số|biến|ẩn|số|hệ số|hằng số|giá trị|điểm|đỉnh|cạnh|nút|góc|đoạn|đoạn thẳng|đường thẳng|mặt phẳng|khoảng|vectơ|véctơ|vector|ma trận|phần tử|mệnh đề|quan hệ|đồ thị|cây|mảng|dãy|chuỗi|xâu|sự kiện|biến cố|tam giác|hình) [a-zđ]$")      # "tập U", "hàm f"
def cum_dinh_nghia(d):
    """Dòng chỉ là một cụm danh từ mở bằng tên loại: 'Cấu trúc dữ liệu ánh xạ khoá tới giá trị thông qua hàm băm'."""
    w = tach(d); return bool(w) and w[0].lower() in LOAI and 7 <= len(d.split()) <= 40 and not KHONG_CUM.search(d[len(w[0]):]) and not re.search(r" là ", d)
def ghep(kn, y): return f"{kn} là {y[:1].lower() + y[1:] if y[1:2].islower() or ' ' in y[:3] else y}"
