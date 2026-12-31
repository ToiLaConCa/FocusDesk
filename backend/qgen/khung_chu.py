"""Chữ mà python-docx và python-pptx không đưa ra: khung nội dung (content control), khung chữ của Word, SmartArt."""
import copy

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_D = "{http://schemas.openxmlformats.org/drawingml/2006/diagram}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"


def smartart(phan, hinh):
    """Chữ của từng ô SmartArt trong một hình, theo thứ tự lưu trong tệp. Sơ đồ hỏng thì coi như không có chữ."""
    from docx.oxml import parse_xml                                 # không mở thực thể ngoài
    ra = []
    for lien_ket in hinh.iter(_D + "relIds"):
        try: cay = parse_xml(phan.rels[lien_ket.get(_R + "dm")].target_part.blob)
        except (KeyError, SyntaxError): continue
        for o in cay.iter(_D + "pt"):
            if o.get("type", "node") not in ("node", "asst"): continue
            ra += [c for q in o.iter(_A + "p") if (c := "".join(t.text or "" for t in q.iter(_A + "t")).strip())]
    return ra


def mo_khung(tai_lieu):
    """Đưa chữ trong khung ra thành đoạn thường, chỉ trong bộ nhớ. Mục lục và chữ gợi ý ("Bấm để nhập") thì bỏ."""
    than = tai_lieu.element.body
    for sdt in list(than.iter(_W + "sdt")):
        cha = sdt.getparent()
        kieu = sdt.find(f"{_W}sdtPr/{_W}docPartObj/{_W}docPartGallery")
        goi_y = sdt.find(f"{_W}sdtPr/{_W}showingPlcHdr")
        ruot = sdt.find(_W + "sdtContent")
        if ruot is not None and goi_y is None and (kieu is None or kieu.get(_W + "val") != "Table of Contents"):
            for x in list(ruot): sdt.addprevious(x)
        cha.remove(sdt)
    for doan in list(than.iter(_W + "p")):
        them = [copy.deepcopy(x) for khung in doan.iter(_W + "txbxContent") if _cua(khung, doan) for x in khung if x.tag in (_W + "p", _W + "tbl")]
        for chu in smartart(tai_lieu.part, doan):
            q, r, t = (than.makeelement(_W + x) for x in "prt"); t.text = chu; r.append(t); q.append(r); them.append(q)
        for x in reversed(them): doan.addnext(x)
    return tai_lieu


def _cua(khung, doan):
    """Khung nằm thẳng trong đoạn này (không qua khung khác), và không phải bản dự phòng Word ghi lần hai cho máy cũ."""
    for cha in khung.iterancestors():
        if cha is doan: return True
        if cha.tag in (_FALLBACK, _W + "txbxContent"): return False
    return False
