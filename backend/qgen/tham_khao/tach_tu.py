"""Tách từ tiếng Việt: từ điển trong cây tiền tố (Trie), khớp từ dài nhất."""


class Trie:
    """Mỗi nút là một dict: âm tiết -> nút con. Khoá "" đánh dấu chỗ kết thúc một từ."""

    def __init__(self, tu=()):
        self.goc = {}
        for t in tu:
            self.them(t)

    def them(self, cum):
        n = self.goc
        for a in cum.split():
            n = n.setdefault(a, {})
        n[""] = True

    def dai_nhat(self, am, i):
        """Số âm tiết của từ dài nhất trong từ điển bắt đầu ở vị trí i (ít nhất 1)."""
        n, dai, j = self.goc, 1, i
        while j < len(am) and am[j] in n:
            n = n[am[j]]
            j += 1
            if "" in n:
                dai = j - i
        return dai


def tach(am, trie):
    """['Ngăn', 'xếp', 'là', 'cấu', 'trúc'] -> ['Ngăn xếp', 'là', 'cấu trúc']: tra bằng chữ thường, trả về đúng chữ gốc."""
    thuong = [a.lower() for a in am]
    kq, i = [], 0
    while i < len(am):
        d = trie.dai_nhat(thuong, i)
        kq.append(" ".join(am[i:i + d]))
        i += d
    return kq
