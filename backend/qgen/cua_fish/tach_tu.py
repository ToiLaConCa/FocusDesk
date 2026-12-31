"""Tách từ tiếng Việt: Fish tự viết.

Từ điển có từ một đến nhiều âm tiết. Cần tìm nhanh từ dài nhất bắt đầu ở một vị trí, nên từ điển được cất trong cây tiền tố.
"""


class Trie:
    def __init__(self, tu=()):
        """tu: các từ của từ điển, chữ thường, âm tiết cách nhau một dấu cách, ví dụ ["cấu trúc", "dữ liệu"]."""
        raise NotImplementedError

    def them(self, cum):
        """Thêm một từ, ví dụ "cấu trúc dữ liệu". Thêm hai lần cũng như một lần."""
        raise NotImplementedError

    def dai_nhat(self, am, i):
        """Số âm tiết của từ DÀI NHẤT trong từ điển bắt đầu đúng ở vị trí i của danh sách am (chữ thường).

        Không có từ nào thì trả về 1: âm tiết đó đứng một mình.
        Ví dụ từ điển có "cấu trúc" và "cấu trúc dữ liệu", am = ["cấu", "trúc", "dữ", "liệu"]: ở vị trí 0 là 4, ở vị trí 1 là 1.
        """
        raise NotImplementedError


def tach(am, trie):
    """Ghép các âm tiết thành từ, đi từ trái sang phải, mỗi lần lấy từ dài nhất rồi đi tiếp sau từ đó.

    am: danh sách âm tiết, số, dấu câu với chữ hoa như trong tài liệu. Tra từ điển bằng chữ thường, nhưng trả về đúng chữ gốc.
    Ví dụ ["Ngăn", "xếp", "là", "cấu", "trúc", "."] với từ điển {"cấu trúc"}: ["Ngăn", "xếp", "là", "cấu trúc", "."].
    """
    raise NotImplementedError
