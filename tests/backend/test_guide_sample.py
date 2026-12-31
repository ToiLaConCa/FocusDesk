"""Verify that the guide's 5-line sample note produces the exact 2 sample questions via backend.qgen."""

from html.parser import HTMLParser
from pathlib import Path

from backend.qgen import sinh_tai_lieu

INDEX_HTML = Path(__file__).resolve().parents[2] / "frontend" / "index.html"


class _GuideSampleParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._in_lines = False
        self._lines_depth = 0
        self._in_line = False
        self._line_buf: list[str] = []
        self.lines: list[str] = []

        self._in_qa = False
        self._qa_depth = 0
        self._capture: str | None = None
        self._buf: list[str] = []
        self._cur_q: str | None = None
        self.qa: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        cls = set((attr_map.get("class") or "").split())
        if attr_map.get("id") == "guideSampleLines":
            self._in_lines = True
            self._lines_depth = 1
            return
        if self._in_lines:
            self._lines_depth += 1
            if tag == "p":
                self._in_line = True
                self._line_buf = []
            return

        if attr_map.get("id") == "guideSampleQA":
            self._in_qa = True
            self._qa_depth = 1
            return
        if self._in_qa:
            self._qa_depth += 1
            if "guide-q" in cls:
                self._capture = "q"
                self._buf = []
            elif "guide-a" in cls:
                self._capture = "a"
                self._buf = []

    def handle_endtag(self, tag: str) -> None:
        if self._in_lines:
            if tag == "p" and self._in_line:
                self.lines.append("".join(self._line_buf).strip())
                self._in_line = False
            self._lines_depth -= 1
            if self._lines_depth == 0:
                self._in_lines = False
            return

        if self._in_qa:
            if self._capture == "q":
                self._cur_q = "".join(self._buf).strip()
                self._capture = None
            elif self._capture == "a":
                ans = "".join(self._buf).strip()
                assert self._cur_q is not None
                self.qa.append((self._cur_q, ans))
                self._cur_q = None
                self._capture = None
            self._qa_depth -= 1
            if self._qa_depth == 0:
                self._in_qa = False

    def handle_data(self, data: str) -> None:
        if self._in_line:
            self._line_buf.append(data)
        elif self._capture:
            self._buf.append(data)


def test_guide_sample_lines_produce_shown_questions():
    parser = _GuideSampleParser()
    parser.feed(INDEX_HTML.read_text(encoding="utf-8"))

    assert len(parser.lines) == 5
    assert len(parser.qa) == 2

    generated, _ = sinh_tai_lieu("\n".join(parser.lines))
    pairs = {(q["hoi"], q["dap_an"]) for q in generated}
    for question, answer in parser.qa:
        assert (question, answer) in pairs
