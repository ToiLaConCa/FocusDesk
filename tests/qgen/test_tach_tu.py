"""Tách từ bằng Trie. Mỗi ví dụ có lời giải từng bước, dò lại được trên giấy."""
from conftest import ban_dang_kiem

phan = ban_dang_kiem("tach_tu")


def _tach(cau, *tu_dien):
    return phan.tach(cau.split(), phan.Trie(tu_dien))


def test_lay_tu_dai_nhat():
    # Ở vị trí 0: "cấu trúc" (2 âm tiết) và "cấu trúc dữ liệu" (4 âm tiết) đều khớp -> lấy 4.
    trie = phan.Trie(["cấu trúc", "dữ liệu", "cấu trúc dữ liệu"])
    am = ["cấu", "trúc", "dữ", "liệu", "tốt"]
    assert trie.dai_nhat(am, 0) == 4
    # Ở vị trí 1 không có từ nào bắt đầu bằng "trúc" -> 1.  Ở vị trí 2: "dữ liệu" -> 2.
    assert [trie.dai_nhat(am, i) for i in (1, 2, 4)] == [1, 2, 1]


def test_doan_dau_cua_mot_tu_dai_chua_phai_la_tu():
    # Từ điển chỉ có "hệ điều hành". Câu "hệ điều phối": đi được "hệ" -> "điều" rồi hết đường, chưa gặp chỗ kết thúc từ -> 1.
    trie = phan.Trie(["hệ điều hành"])
    assert trie.dai_nhat(["hệ", "điều", "phối"], 0) == 1
    # Hết câu giữa chừng cũng vậy: "hệ điều" -> 1, và không được đọc quá cuối danh sách.
    assert trie.dai_nhat(["hệ", "điều"], 0) == 1
    # Có thêm từ "hệ điều": đi tiếp mà không tới đích thì quay về từ dài nhất ĐÃ gặp -> 2.
    trie.them("hệ điều")
    assert trie.dai_nhat(["hệ", "điều", "phối"], 0) == 2


def test_hai_tu_chong_len_nhau_thi_ben_trai_duoc_truoc():
    # "học sinh học sinh học", từ điển {học sinh, sinh học}:
    #   vị trí 0: "học sinh" -> nhảy tới 2;  vị trí 2: "học sinh" -> nhảy tới 4;  vị trí 4: chỉ còn "học" -> đứng một mình.
    assert _tach("học sinh học sinh học", "học sinh", "sinh học") == ["học sinh", "học sinh", "học"]


def test_khong_khop_gi_thi_tung_am_tiet_dung_rieng():
    assert _tach("ngăn xếp là gì ?", "cấu trúc") == ["ngăn", "xếp", "là", "gì", "?"]
    assert _tach("ngăn xếp") == ["ngăn", "xếp"]
    assert _tach("", "cấu trúc") == []


def test_tra_bang_chu_thuong_nhung_tra_ve_chu_goc():
    assert _tach("Cấu Trúc của HÀ NỘI", "cấu trúc", "hà nội") == ["Cấu Trúc", "của", "HÀ NỘI"]


def test_dau_cau_ngat_tu():
    # Dấu phẩy là một phần tử của danh sách, nên "cấu , trúc" không khớp "cấu trúc". Từ ở cuối câu vẫn được ghép.
    assert _tach("cấu , trúc dữ liệu", "cấu trúc", "dữ liệu") == ["cấu", ",", "trúc", "dữ liệu"]


def test_them_hai_lan_va_ghep_lai_khong_mat_chu():
    trie = phan.Trie()
    trie.them("dữ liệu")
    trie.them("dữ liệu")
    am = "Mỗi dữ liệu là dữ liệu .".split()
    kq = phan.tach(am, trie)
    assert kq == ["Mỗi", "dữ liệu", "là", "dữ liệu", "."]
    assert " ".join(kq).split() == am


def test_tu_dai_hon_bon_am_tiet():
    assert _tach("cộng hoà xã hội chủ nghĩa Việt Nam", "cộng hoà xã hội chủ nghĩa") == ["cộng hoà xã hội chủ nghĩa", "Việt", "Nam"]
