"""Chọn đáp án nhiễu. Đáp án đúng ở mọi ví dụ là "bộ nhớ ảo", có định nghĩa bắt đầu bằng "kỹ thuật dùng ..."."""
import pytest
from conftest import ban_dang_kiem

from backend.qgen.ba_phan import ThuatNgu

phan = ban_dang_kiem("dap_an_nhieu")
CAU_HOI = "kỹ thuật nào dùng ổ đĩa như bộ nhớ chính ?".split()
KY_THUAT = ("kỹ thuật", "dùng")


def _tn(ten, diem=60, dn=True, loai=KY_THUAT, dong_nghia=(), lien_quan=(), noi_dung=None):
    am = tuple(ten.split())
    return ThuatNgu(ten, am, am if noi_dung is None else tuple(noi_dung.split()), diem, dn, loai, frozenset(dong_nghia), frozenset(lien_quan))


DA = _tn("bộ nhớ ảo", dong_nghia=["virtual memory"], lien_quan=["trang nhớ"])
# Ba ứng viên tốt. Độ giống = cùng loại 3 + cùng có định nghĩa 2 + có từ chung 0 + số từ lệch không quá 1 thì 1:
#   "phân trang" (2 từ, lệch 1), "phân đoạn" (2 từ, lệch 1), "nạp chồng" (2 từ, lệch 1): đều là 6 -> xếp theo điểm.
TOT = [_tn("phân trang", 80), _tn("phân đoạn", 70), _tn("nạp chồng", 50)]


def _chon(*ung_vien, da=DA, trung=None):
    return phan.chon(da, [da, *ung_vien], tuple(CAU_HOI), lambda ten: (trung or {}).get(ten, 0.0))


def test_xep_theo_diem_khi_giong_nhau_nhu_nhau():
    assert _chon(*TOT) == ["phân trang", "phân đoạn", "nạp chồng"]
    assert _chon(*reversed(TOT)) == ["phân trang", "phân đoạn", "nạp chồng"]  # thứ tự đưa vào không quan trọng


def test_cung_loai_dung_truoc_diem_cao():
    # "giao thức" 100 điểm nhưng khác loại: 0 + 2 + 0 + 1 = 3 < 6 -> xếp thứ tư, không được lấy.
    assert _chon(*TOT, _tn("giao thức", 100, loai=("quy tắc", "trao"))) == ["phân trang", "phân đoạn", "nạp chồng"]


def test_bang_nhau_ca_diem_thi_theo_chu_cai():
    assert _chon(_tn("c c", 60), _tn("a a", 60), _tn("b b", 60)) == ["a a", "b b", "c c"]


@pytest.mark.parametrize("xau", [
    _tn("đánh dấu", 39),                                      # điểm dưới 40
    _tn("ổ đĩa", 90),                                         # luật 1: nằm ngay trong câu hỏi
    _tn("virtual memory", 90),                                # luật 2: là đồng nghĩa của đáp án
    _tn("vùng nhớ mượn", 90, dong_nghia=["bộ nhớ ảo"]),       # luật 2: nhìn từ phía kia
    _tn("swap", 90, dong_nghia=["virtual memory"]),           # luật 2: chung một tên khác
    _tn("trang nhớ", 90),                                     # luật 3: loại con hoặc được liệt kê cạnh đáp án
    _tn("ảo", 90, noi_dung=""),                               # luật 4: nằm trong đáp án
    _tn("bộ nhớ ảo phân cấp", 90),                            # luật 4: chứa đáp án
    _tn("hệ lưu trữ", 90, noi_dung="bộ nhớ ảo lớn"),          # luật 5: nội dung chứa trọn nội dung đáp án
    _tn("nhớ ảo lâu bền", 90, dn=False),                      # luật 6: chung "nhớ", "ảo" = 2, từ một nửa của 3 từ trở lên
])
def test_loai_bo(xau):
    # Chỉ có hai ứng viên tốt: bỏ đúng cái xấu thì còn hai, không đủ ba -> []. Quên một luật thì cái xấu sẽ lọt vào.
    assert _chon(xau, *TOT[:2]) == []
    assert _chon(xau, *TOT) == ["phân trang", "phân đoạn", "nạp chồng"]


def test_anh_em_cung_tu_dau_la_nhieu_tot():
    # "bộ nhớ đệm": noi_dung chung 2/3 từ là quá nửa -> luật 5 bỏ. Khi hư từ và từ chung không tính vào noi_dung thì qua luật 5;
    # luật 6: chung "bộ", "nhớ" nhưng cả hai 3 từ, cùng từ đầu "bộ" -> được tha. Độ giống 3 + 2 + 2 + 1 = 8 > 6 -> đứng đầu.
    da = DA._replace(noi_dung=("ảo",))
    assert _chon(_tn("bộ nhớ đệm", 41, noi_dung="đệm"), *TOT, da=da) == ["bộ nhớ đệm", "phân trang", "phân đoạn"]
    # Không có định nghĩa thì chỉ còn lý do "anh em" cứu nó: độ giống 3 + 0 + 2 + 1 = 6, điểm 41 -> đứng thứ ba.
    assert _chon(_tn("bộ nhớ đệm", 41, dn=False, noi_dung="đệm"), *TOT[:2], da=da) == ["phân trang", "phân đoạn", "bộ nhớ đệm"]
    # "vùng nhớ ảo đệm" khác từ đầu: chung "nhớ", "ảo" = 2 từ, từ một nửa của 3 trở lên, không được tha.
    assert _chon(_tn("vùng nhớ ảo đệm", 90, dn=False, noi_dung="đệm"), *TOT[:2], da=da) == []


def test_co_tu_chung_nhung_ca_hai_co_dinh_nghia():
    da = DA._replace(noi_dung=("ảo",))
    # "ảo hoá nhớ": chung "ảo", "nhớ" = 2 từ trên 3, nhưng cả hai có định nghĩa -> được tha. Độ giống 3 + 2 + 2 + 1 = 8 -> đứng đầu.
    assert _chon(_tn("ảo hoá nhớ", 41, noi_dung="hoá"), *TOT[:2], da=da) == ["ảo hoá nhớ", "phân trang", "phân đoạn"]
    # "nhớ bộ đệm ảo" có đủ cả "bộ", "nhớ", "ảo" -> bỏ, có định nghĩa cũng không được tha.
    assert _chon(_tn("nhớ bộ đệm ảo", 90, noi_dung="đệm"), *TOT[:2], da=da) == []


def test_nhieu_cung_dung_voi_cau_hoi_thi_bo():
    # Cả hai có định nghĩa: giới hạn là 0.95.
    assert _chon(*TOT, trung={"phân trang": 0.96}) == []
    assert _chon(*TOT, trung={"phân trang": 0.90}) == ["phân trang", "phân đoạn", "nạp chồng"]
    # Ứng viên không có định nghĩa: giới hạn là 0.7.
    kho = [_tn("bảng băm", 90, dn=False), *TOT]     # độ giống 3 + 0 + 0 + 1 = 4 -> xếp cuối
    assert _chon(*kho[:3], trung={"bảng băm": 0.71}) == []
    assert _chon(*kho[:3], trung={"bảng băm": 0.70}) == ["phân trang", "phân đoạn", "bảng băm"]


def test_hai_ten_cua_mot_thu_chi_lay_mot():
    hai = [_tn("phân trang", 80, dong_nghia=["paging"]), _tn("paging", 75)]
    assert _chon(*hai, *TOT[1:]) == ["phân trang", "phân đoạn", "nạp chồng"]


def test_khong_du_ba_cai_tot_thi_khong_co_gi():
    assert _chon(*TOT[:2]) == []
    assert _chon() == []
    # Cái thứ hai chỉ giống 1 điểm (khác loại, không định nghĩa, không từ chung, lệch 1 từ) -> [].
    la = [_tn("quả táo", 90, dn=False, loai=()), _tn("cái cân", 80, dn=False, loai=())]
    assert _chon(TOT[0], *la) == []
    # Cái thứ ba thì được phép: hai cái đầu đủ giống là đủ.
    assert _chon(*TOT[:2], la[0]) == ["phân trang", "phân đoạn", "quả táo"]


def test_dung_40_diem_van_duoc_nhan():
    assert _chon(*TOT[:2], _tn("đánh dấu", 40)) == ["phân trang", "phân đoạn", "đánh dấu"]


def test_noi_dung_ung_vien_nam_tron_trong_dap_an_thi_bo():
    assert _chon(_tn("kho tạm", 90, noi_dung="nhớ"), *TOT[:2]) == []


def test_noi_dung_chung_dung_mot_nua_thi_giu():
    da = DA._replace(noi_dung=("ảo", "trang"))
    assert _chon(_tn("kho tạm", 90, noi_dung="ảo chậm"), *TOT[:2], da=da) == ["kho tạm", "phân trang", "phân đoạn"]


def test_do_dai_noi_dung_dem_ca_tu_lap():
    # Chung "ảo", "trang" = 2 trên 5 từ (đếm cả ba lần "chậm"): chưa quá nửa. Đếm từ khác nhau thì thành 2 trên 3 và bị bỏ nhầm.
    da = DA._replace(noi_dung=("ảo", "trang", "sâu"))
    assert _chon(_tn("kho tạm", 90, noi_dung="ảo trang chậm chậm chậm"), *TOT[:2], da=da) == ["kho tạm", "phân trang", "phân đoạn"]


def test_ten_chung_dung_mot_nua_thi_bo():
    assert _chon(_tn("nhớ đệm", 90, dn=False), *TOT[:2]) == []


def test_so_tu_cua_ten_ung_vien_dem_ca_tu_lap():
    # Chung "nhớ" = 1 từ; hai tên dài 3 và 4 từ, nên chưa tới một nửa. Đếm từ khác nhau thì còn 2 và bị bỏ nhầm.
    assert _chon(_tn("nhớ lại nhớ lại", 90, dn=False), *TOT[:2]) == ["nhớ lại nhớ lại", "phân trang", "phân đoạn"]


def test_ten_hai_tu_cung_tu_dau_khong_phai_anh_em():
    assert _chon(_tn("bộ xử", 90, dn=False), *TOT[:2]) == []


def test_ca_hai_co_dinh_nghia_thi_trung_093_van_duoc_nhan():
    assert _chon(*TOT, trung={"phân trang": 0.93}) == ["phân trang", "phân đoạn", "nạp chồng"]


def test_loai_rong_ca_hai_ben_khong_duoc_cong_diem():
    da = DA._replace(loai=())
    ung = [_tn("giao thức", 90), _tn("kho tạm", 50, loai=()), _tn("phân trang", 80)]
    assert _chon(*ung, da=da) == ["giao thức", "phân trang", "kho tạm"]


def test_so_tu_lech_hai_khong_duoc_cong_diem():
    # "phóng" 1 từ, đáp án 3 từ: độ giống 3 + 2 + 0 + 0 = 5, thua ba ứng viên 6 điểm dù điểm cao hơn.
    assert _chon(_tn("phóng", 100), *TOT) == ["phân trang", "phân đoạn", "nạp chồng"]
