"""Chọn đáp án nhiễu: Fish tự viết.

Đáp án nhiễu tốt thì cùng loại với đáp án đúng, nên người chưa học kỹ sẽ phân vân, nhưng phải chắc chắn là sai.
Thuật ngữ được đưa vào dưới dạng ThuatNgu; từng trường được giải thích trong backend/qgen/ba_phan.py.
"""


def chon(da, ung_vien, cau_hoi, do_trung):
    """Trả về danh sách tên của đúng 3 đáp án nhiễu, tốt nhất trước. Không đủ 3 cái tốt thì trả về [].

    da: đáp án đúng. ung_vien: mọi thuật ngữ của tài liệu, có cả đáp án đúng. cau_hoi: các từ của câu hỏi, dạng gốc.
    do_trung(ten): số 0..1, câu hỏi khớp với chỗ nói về `ten` trong tài liệu tới đâu. Chậm, nên chỉ gọi khi các luật khác đã qua.

    BỎ một ứng viên khi có một trong các điều sau ("nằm trong" luôn tính theo từ nguyên vẹn, không phải mẩu chữ):
     1. nó là đáp án đúng, hoặc điểm dưới 40, hoặc `am` của nó nằm liền nhau trong câu hỏi;
     2. nó đồng nghĩa với đáp án (tên này nằm trong đồng nghĩa của tên kia, hoặc hai bên có chung một đồng nghĩa);
     3. nó nằm trong `lien_quan` của đáp án (loại cha, loại con, được liệt kê cạnh nhau);
     4. tên này nằm trong tên kia, xét cả `ten` lẫn `am`: "bộ nhớ" và "bộ nhớ ảo";
     5. so `noi_dung` khi cả hai đều không rỗng: tập này chứa trọn tập kia, hoặc số từ chung quá nửa bên dài hơn
        (độ dài đếm cả từ lặp lại);
     6. so các từ của `ten`: mọi từ của đáp án đều có trong ứng viên; hoặc số từ chung từ một nửa bên ngắn hơn trở lên
        (đáp án đếm số từ khác nhau, ứng viên đếm cả từ lặp lại).
        Vế sau được tha khi cả hai có định nghĩa, hoặc cả hai có từ 3 từ trở lên và cùng từ đầu ("bộ nhớ ảo", "bộ nhớ đệm");
     7. do_trung của nó lớn hơn 0.7 (lớn hơn 0.95 khi cả hai có định nghĩa): nó cũng đúng với câu hỏi này.

    XẾP các ứng viên còn lại theo độ giống, cao trước:
        +3 `loai` giống nhau và không rỗng;  +2 cả hai có định nghĩa;  +2 có ít nhất một từ chung trong `ten`;
        +1 số từ của ứng viên và số từ khác nhau của đáp án lệch nhau không quá 1.
    Bằng nhau thì `diem` cao trước, vẫn bằng thì theo thứ tự chữ cái của `ten`.

    LẤY lần lượt từ trên xuống, bỏ qua cái đồng nghĩa với cái đã lấy (ở đây chỉ tính khi tên này nằm trong đồng nghĩa của tên kia). Cái thứ nhất và thứ hai phải có độ giống từ 2 trở lên,
    nếu không thì trả về []. Ví dụ đủ cả ba bước nằm trong tests/qgen/test_dap_an_nhieu.py.
    """
    raise NotImplementedError
