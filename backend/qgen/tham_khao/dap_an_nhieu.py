"""Chọn 3 đáp án nhiễu: cùng loại với đáp án đúng, nhưng chắc chắn sai."""


def _chua(ngan, dai):
    return f" {ngan} " in f" {dai} "


def _bi_loai(da, uv, cau_hoi, do_trung):
    ten, ten_da = uv.ten.split(), set(da.ten.split())
    chuan, chuan_da = " ".join(uv.am), " ".join(da.am)
    if uv.ten == da.ten or uv.diem < 40 or _chua(chuan, " ".join(cau_hoi)):
        return True
    if uv.ten in da.dong_nghia or da.ten in uv.dong_nghia or da.dong_nghia & uv.dong_nghia or uv.ten in da.lien_quan:
        return True
    if _chua(da.ten, uv.ten) or _chua(uv.ten, da.ten) or _chua(chuan_da, chuan) or _chua(chuan, chuan_da):
        return True
    a, b = set(da.noi_dung), set(uv.noi_dung)
    if a and b and (a <= b or b <= a or len(a & b) * 2 > max(len(da.noi_dung), len(uv.noi_dung))):
        return True
    chung = ten_da & set(ten)
    hai_dinh_nghia = da.co_dinh_nghia and uv.co_dinh_nghia
    anh_em = ten[0] == da.ten.split()[0] and min(len(ten), len(da.ten.split())) >= 3
    if len(chung) == len(ten_da) or (len(chung) * 2 >= min(len(ten_da), len(ten)) and not anh_em and not hai_dinh_nghia):
        return True
    return do_trung(uv.ten) > (.95 if hai_dinh_nghia else .7)


def _do_giong(da, uv):
    ten_da = set(da.ten.split())
    return (3 * (bool(da.loai) and da.loai == uv.loai) + 2 * (da.co_dinh_nghia and uv.co_dinh_nghia)
            + 2 * bool(ten_da & set(uv.ten.split())) + (abs(len(uv.ten.split()) - len(ten_da)) <= 1))


def chon(da, ung_vien, cau_hoi, do_trung):
    """Tên của đúng 3 đáp án nhiễu, tốt nhất trước; không đủ 3 cái tốt thì []."""
    xep = sorted((-_do_giong(da, uv), -uv.diem, uv.ten, uv) for uv in ung_vien if not _bi_loai(da, uv, cau_hoi, do_trung))
    kq = []
    for giong, _, _, uv in xep:
        if any(uv.ten in c.dong_nghia or c.ten in uv.dong_nghia for c in kq):
            continue
        kq.append(uv)
        if len(kq) <= 2 and -giong < 2:
            return []
        if len(kq) == 3:
            return [c.ten for c in kq]
    return []
