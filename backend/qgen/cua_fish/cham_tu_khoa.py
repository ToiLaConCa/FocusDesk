"""Chấm điểm từ khoá: Fish tự viết. Ba hàm chỉ nhận số, không biết gì về ngôn ngữ."""


def do_hiem(muc, moc, khoang):
    """Độ hiếm của một từ, từ 0 (ai cũng dùng) tới 1 (từ chuyên ngành).

    muc: từ này thông dụng tới đâu, theo thang log: càng lớn càng hay gặp.
    moc: mức mà từ đó trở lên coi như không hiếm chút nào (kết quả 0).
    khoang: thấp hơn moc đúng bằng khoang, hoặc hơn nữa, thì hiếm tuyệt đối (kết quả 1). Ở giữa thì tăng đều.
    Ví dụ moc 5, khoang 2: mức 5 cho 0, mức 4 cho 0.5, mức 3 cho 1; mức 6 vẫn là 0 và mức 1 vẫn là 1.
    """
    raise NotImplementedError


def diem_cum(hiem_tu, hiem_cap=()):
    """Độ đặc trưng 0..1 của một cụm từ.

    hiem_tu: độ hiếm của từng từ trong cụm, ít nhất một số.
    hiem_cap: độ hiếm của từng cặp từ đứng cạnh nhau; rỗng khi ngôn ngữ đó không có số liệu về cặp.
    - Cụm chỉ có một từ: bằng độ hiếm của từ đó.
    - Có số liệu về cặp: nửa của cặp hiếm nhất cộng nửa của từ hiếm nhất.
    - Không có số liệu về cặp: 0.4 cộng nửa của từ hiếm nhất, không vượt quá 1.
    Ví dụ hiem_tu [0.2, 0.6], hiem_cap [1.0]: 0.5 + 0.3 = 0.8. Không có hiem_cap: 0.4 + 0.3 = 0.7.
    """
    raise NotImplementedError


def diem_tu_khoa(dac_trung, so_lan, so_bang_chung):
    """Điểm cuối của một thuật ngữ, cộng ba phần:

    - độ đặc trưng (0..1) nhân 30;
    - log cơ số 2 của (số lần xuất hiện + 1), nhiều nhất tính 3, nhân 8: nhắc lại nhiều thì thêm điểm, nhưng thêm chậm dần;
    - mỗi bằng chứng trong tài liệu (có câu định nghĩa, nằm ở tiêu đề, in đậm...) 12 điểm.
    Ví dụ đặc trưng 0.5, gặp 3 lần, 1 bằng chứng: 15 + 8 x 2 + 12 = 43.
    """
    raise NotImplementedError
