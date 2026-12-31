"""Bỏ câu hỏi hỏng gặp trên slide thật: câu cụt, code, nhãn bài tập, lời dặn. Chỉ bỏ bớt, không đổi điểm hay ngưỡng."""
import re

# Cụt ở từ nối: xét trên dòng gốc, còn dấu kết câu thì thôi, vì "... what it was designed for." là câu đủ.
_CUT = re.compile(r"(?:^|\s)(?:an?|the|of|to|on|in|by|for|with|from|at|as|and|or|that|which|into|between|than|is|are|everyday|various"
                  r"|của|và|là|để|(?<!đã )cho|với|các|những|bởi|trong|theo|hoặc|mà|thì)$")
_KIEU = r"(?:void|int|float|double|char|bool|boolean|String)"
_CODE = re.compile(rf"\b{_KIEU} \*?\w+\(|\\\w+\\|\\[sdwSDW][+*]|_____ ?\( ?\)")
_TEN_HAM = re.compile(rf"^{_KIEU} [a-z]+[A-Z]\w*$")
_DINH = re.compile(r"([A-Z][a-z]{2,})\1|< \w+(?:, ?\w+)+ ?>")
_BAI_TAP = re.compile(r"^(?:problem|exercise|bài tập|bài toán) ?\d+ ?[:.]|^\d+[.)] ?(?:tạo|viết|cài đặt|create|write|implement)\b|• ?output ?:", re.I)
_LOI_DAN = re.compile(r"^(?:please|pay attention|note that|check (?:that|if|whether|the|your)|see (?:also|the|slide|page|section)|remember (?:that|to)|chú ý|lưu ý|hãy)\b", re.I)
_QUA_CHUNG = {"operation", "operations", "explanation", "explanations", "description", "cơ chế", "giải thích", "mô tả"}
_MUC_CHUNG = {"example", "examples", "ví dụ"}
_NGON_NGU_LT = re.compile(r"^(?:java|python|javascript|c|c\+\+|c#|php|kotlin)$", re.I)


def cau_rac(dang, hoi, dap_an, mo_ta, cau, nguon):
    """hoi: phần hỏi chưa thêm lời dẫn; mo_ta: vế định nghĩa (rỗng nếu không có); cau: câu đem hỏi; nguon: dòng gốc trong tài liệu."""
    if any(_BAI_TAP.search(x) for x in (cau, nguon)) or _CODE.search(cau) or _CODE.search(hoi) or _DINH.search(cau): return True
    if dang == "liệt kê": return any(x.lower() in _MUC_CHUNG for x in dap_an)
    if mo_ta and (_CUT.search(nguon.strip()) or _LOI_DAN.match(mo_ta)): return True
    if mo_ta and _TEN_HAM.match(cau[:len(cau) - len(mo_ta)].strip(" :–-()")): return True
    if dang != "thẻ nhớ" and dap_an.lower() in _QUA_CHUNG: return True
    return bool(dang == "điền khuyết" and _NGON_NGU_LT.match(dap_an) and re.match(r"(?:In|With|Trong|Với) _____", hoi))
