"""Offline cloze question generator using clean prose sentences and chapter-aware distractors."""

from __future__ import annotations

import re
import secrets
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .qvalidate import normalize_stem, normalize_whitespace
from .textclean import (
    EMAIL_RE,
    INLINE_MARKER_RE,
    URL_RE,
    is_chapter_line,
    is_heading_line,
)

STOPWORDS: frozenset[str] = frozenset(
    {
        # Vietnamese (with diacritics)
        "và", "hoặc", "nhưng", "tuy", "nếu", "thì", "mà", "vì", "nên", "do", "bởi", "nhờ",
        "của", "cho", "với", "trong", "ngoài", "trên", "dưới", "giữa", "trước", "sau",
        "tại", "từ", "đến", "về", "qua", "theo", "như", "bằng", "cùng", "giống", "khác",
        "là", "có", "không", "chưa", "chẳng", "được", "bị", "phải", "cần", "muốn", "làm",
        "gồm", "gọi", "dùng", "giúp", "tạo", "mang", "lấy", "đưa", "nói", "biết",
        "thấy", "xem", "tính", "gây", "ra", "vào", "lên", "xuống", "lại", "đi", "này", "đó", "kia", "đây", "ấy", "nào", "gì", "sao", "đâu", "ai", "bao", "nhiêu",
        "các", "những", "một", "hai", "ba", "bốn", "năm", "mọi", "mỗi", "từng", "vài",
        "nhiều", "ít", "hơn", "nhất", "rất", "quá", "lắm", "khá", "hơi", "đều", "cũng",
        "vẫn", "còn", "đã", "đang", "sẽ", "chỉ", "mới", "luôn", "thường", "hay", "ngay",
        "khi", "lúc", "nơi", "chỗ", "lần", "cách", "loại", "phần", "điều", "thứ",
        "nhằm", "tránh", "giữ", "đặt", "chọn", "viết", "đọc",
        "rằng", "thế", "vậy", "nữa", "thêm", "bớt", "hết", "đủ", "toàn", "bộ", "riêng",
        "bên", "cái", "con", "tới",
        # Vietnamese (unaccented unambiguous function words)
        "va", "hoac", "nhung", "neu", "thi", "ma", "vi", "nen", "boi", "nho",
        "cua", "voi", "ngoai", "tren", "duoi", "giua", "truoc", "tai", "tu", "den", "ve", "nhu", "bang", "cung", "giong", "khac",
        "la", "co", "khong", "chua", "duoc", "bi", "phai",
        "cac", "mot", "nay", "day", "nao",
        "luc", "nham", "deu", "da", "dang", "se",
        "rang", "the", "vay", "nua", "them", "het", "toan",
        # English
        "and", "or", "but", "nor", "for", "yet", "so", "if", "then", "else",
        "not", "out", "off", "are", "was", "were", "has", "had", "have", "having",
        "can", "may", "any", "all", "one", "two", "use", "via", "per", "new", "old",
        "own", "say", "see", "way", "who", "why", "how", "its", "his", "her", "our",
        "you", "she", "him",
        "that", "this", "these", "those", "with", "from", "into", "onto", "upon",
        "about", "above", "below", "under", "over", "between", "through", "during",
        "before", "after", "while", "where", "when", "which", "what", "whose", "whom",
        "they", "their", "there", "here",
        "does", "did", "done", "doing", "will", "would", "could", "should", "shall",
        "might", "must", "being", "been", "also", "only", "just",
        "more", "most", "some", "many", "much", "each", "every", "other", "another",
        "such", "than", "very", "well", "both", "either", "neither", "because", "since",
        "until", "unless", "although", "though", "however", "therefore", "thus", "hence",
        "using", "used", "uses", "make", "made", "makes", "take", "took", "taken",
        "give", "gives", "given", "keep", "kept", "help", "helps", "need", "needs",
    }
)

_ROMAN_NUMERALS = frozenset({"II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "XII"})

_BRACKET_LABEL_RE = re.compile(
    r"\[\[?\s*(?:Slide|Trang|Page|Ghi chú|Note|Hình|Bảng|Fig\.?|Table)\b[^\]]*\]\]?",
    re.IGNORECASE,
)
_CITATION_BRACKET_RE = re.compile(r"\[\s*\d+(?:\s*[-,]\s*\d+)*\s*\]")
_STANDALONE_BRACKET_RE = re.compile(r"(?:^|(?<=\s))\[[^\]]{1,80}\]")
_RNG = secrets.SystemRandom()

_UNIX_PATH_RE = re.compile(
    r"(?<![A-Za-zÀ-ỹ0-9_])(?:~|\.{1,2})?(?:/[A-Za-z0-9_.\-{}:]+)+/?"
    r"|(?<![A-Za-zÀ-ỹ0-9_/])[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.\-{}:]+)+/?"
)
_WIN_PATH_RE = re.compile(r"[A-Za-z]:\\[^\s,;()\"']+")
_DOTTED_IDENT_RE = re.compile(r"\b[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)+\b")
_NUMBER_SPAN_RE = re.compile(r"\b0[xX][0-9a-fA-F]+\b|(?<![A-Za-zÀ-ỹ])\d+(?:[.,:_/-]\d+)*%?")
_ANY_BRACKET_RE = re.compile(r"\[[^\]]*\]")

_WORD_TOKEN_RE = re.compile(
    r"(?<![A-Za-zÀ-ỹ0-9_/\\:@\-])[A-Za-zÀ-ỹ]+(?:-[A-Za-zÀ-ỹ]+)?(?![A-Za-zÀ-ỹ0-9_/\\:@\-])"
)
_NUMBER_TOKEN_RE = re.compile(
    r"(?<![A-Za-zÀ-ỹ0-9_./\\:@\-])(?:\d{1,3}(?:,\d{3})+|\d+(?:[.,]\d+)?)%?"
    r"(?![A-Za-zÀ-ỹ0-9_/\\@\-]|(?:[.:][A-Za-zÀ-ỹ0-9_]))"
)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")

_NUMBER_PROTECTED_REGEXES = (
    URL_RE,
    EMAIL_RE,
    _WIN_PATH_RE,
    _UNIX_PATH_RE,
    _ANY_BRACKET_RE,
)
_WORD_PROTECTED_REGEXES = (
    *_NUMBER_PROTECTED_REGEXES,
    _DOTTED_IDENT_RE,
    _NUMBER_SPAN_RE,
)


@dataclass(frozen=True)
class _TokenCandidate:
    text: str
    start: int
    end: int
    shape: str


@dataclass(frozen=True)
class _DistractorEntry:
    text: str
    chapter: str
    shape: str
    length: int
    is_capitalized: bool


@dataclass(frozen=True)
class _SentenceEntry:
    chunk_id: int
    chapter: str
    sentence: str
    candidates: tuple[_TokenCandidate, ...]
    sentence_words_cf: frozenset[str]


def _classify_shape(token: str) -> str:
    if any(ch.isdigit() for ch in token) and all(ch.isdigit() or ch in ".,:%-/" for ch in token):
        return "number"
    if token.isascii() and len(token) >= 2 and sum(1 for ch in token if ch.isupper()) >= 2:
        return "acronym"
    return "word"


def _number_subshape(token: str) -> str:
    if token.endswith("%"):
        return "percent"
    if "." in token or "," in token:
        return "decimal"
    return "int"


def _strip_bracket_labels(text: str) -> str:
    cleaned = INLINE_MARKER_RE.sub("", text)
    cleaned = _BRACKET_LABEL_RE.sub("", cleaned)
    cleaned = _CITATION_BRACKET_RE.sub("", cleaned)
    cleaned = _STANDALONE_BRACKET_RE.sub("", cleaned)
    return normalize_whitespace(cleaned)


def _collect_spans(
    sentence: str,
    regexes: tuple[re.Pattern[str], ...],
) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for regex in regexes:
        for match in regex.finditer(sentence):
            spans.append((match.start(), match.end()))
    return spans


def _overlaps_protected(start: int, end: int, spans: list[tuple[int, int]]) -> bool:
    return any(not (end <= s_start or start >= s_end) for s_start, s_end in spans)


def _extract_candidates(sentence: str) -> list[_TokenCandidate]:
    word_spans = _collect_spans(sentence, _WORD_PROTECTED_REGEXES)
    number_spans = _collect_spans(sentence, _NUMBER_PROTECTED_REGEXES)
    found: list[_TokenCandidate] = []
    for match in _WORD_TOKEN_RE.finditer(sentence):
        start, end = match.start(), match.end()
        if _overlaps_protected(start, end, word_spans):
            continue
        tok = match.group(0)
        if tok.casefold() in STOPWORDS:
            continue
        shape = _classify_shape(tok)
        if shape == "acronym":
            if tok in _ROMAN_NUMERALS:
                continue
        elif len(tok) < 3:
            continue
        found.append(_TokenCandidate(text=tok, start=start, end=end, shape=shape))
    for match in _NUMBER_TOKEN_RE.finditer(sentence):
        start, end = match.start(), match.end()
        if _overlaps_protected(start, end, number_spans):
            continue
        if start >= 2 and sentence[start - 1] == "(" and sentence[start - 2].isalnum():
            continue
        tok = match.group(0)
        found.append(_TokenCandidate(text=tok, start=start, end=end, shape="number"))
    found.sort(key=lambda c: c.start)
    return found


def _is_good_sentence(sentence: str, candidates: list[_TokenCandidate]) -> bool:
    if not (35 <= len(sentence) <= 280):
        return False
    if sentence.endswith(":"):
        return False
    if is_chapter_line(sentence) or is_heading_line(sentence):
        return False
    words = sentence.split()
    if len(words) < 6:
        return False
    if len(candidates) < 2:
        return False
    alpha_words = sum(1 for w in words if re.search(r"[A-Za-zÀ-ỹ]{2,}", w))
    return alpha_words / len(words) >= 0.4


def _pick_distractors(
    target: _TokenCandidate,
    chapter: str,
    sentence_words_cf: frozenset[str],
    pool: list[_DistractorEntry],
) -> list[str] | None:
    target_cf = target.text.casefold()
    target_len = len(target.text)
    target_cap = target.text[0].isupper()
    target_num_subshape = _number_subshape(target.text) if target.shape == "number" else ""

    ranked: list[tuple[tuple[int, int, int, int, int, str], _DistractorEntry]] = []
    for entry in pool:
        entry_cf = entry.text.casefold()
        if entry_cf == target_cf or entry_cf in STOPWORDS:
            continue
        if entry.shape != target.shape:
            continue
        not_in_sent = 0 if entry_cf not in sentence_words_cf else 1
        same_chapter = 0 if (chapter and entry.chapter == chapter) else 1
        same_subshape = (
            0
            if target.shape != "number" or _number_subshape(entry.text) == target_num_subshape
            else 1
        )
        cap_mismatch = 0 if entry.is_capitalized == target_cap else 1
        len_diff = abs(entry.length - target_len)
        score = (same_chapter, same_subshape, not_in_sent, cap_mismatch, len_diff, entry_cf)
        ranked.append((score, entry))

    ranked.sort(key=lambda pair: pair[0])

    chosen: list[str] = []
    chosen_cf: set[str] = {target_cf}
    for _, entry in ranked:
        cf = entry.text.casefold()
        if cf in chosen_cf:
            continue
        chosen.append(entry.text)
        chosen_cf.add(cf)
        if len(chosen) == 3:
            break

    return chosen if len(chosen) == 3 else None


def generate_offline_questions(
    chunks: Sequence[Mapping[str, Any]],
    count: int,
    existing_questions: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    """Generate offline fill-in-the-blank questions without filler or unsafe blanks."""
    if not chunks or count <= 0:
        return []

    seen_stems: set[str] = {
        normalize_stem(q)
        for q in (existing_questions or ())
        if isinstance(q, str) and q.strip()
    }

    sentences_pool: list[_SentenceEntry] = []
    distractor_map: dict[tuple[str, str], _DistractorEntry] = {}

    for ch in chunks:
        cid = ch.get("id")
        if isinstance(cid, bool) or not isinstance(cid, int):
            continue
        chapter = _strip_bracket_labels(str(ch.get("chapter") or ""))
        raw_content = str(ch.get("content") or "")

        for raw_sent in _SENTENCE_SPLIT_RE.split(raw_content):
            sent = _strip_bracket_labels(raw_sent)
            if not sent:
                continue
            candidates = _extract_candidates(sent)
            for cand in candidates:
                key = (chapter, cand.text.casefold())
                if key not in distractor_map:
                    distractor_map[key] = _DistractorEntry(
                        text=cand.text,
                        chapter=chapter,
                        shape=cand.shape,
                        length=len(cand.text),
                        is_capitalized=cand.text[0].isupper(),
                    )
            if _is_good_sentence(sent, candidates):
                sent_words_cf = frozenset(
                    w.strip(".,;:!?\"'()[]{}").casefold() for w in sent.split()
                )
                # Prefer acronyms, then numbers, then longer informative terms
                ordered_cands = tuple(
                    sorted(
                        candidates,
                        key=lambda c: (
                            0 if c.shape == "acronym" else (1 if c.shape == "number" else 2),
                            -len(c.text),
                            c.start,
                        ),
                    )
                )
                sentences_pool.append(
                    _SentenceEntry(
                        chunk_id=cid,
                        chapter=chapter,
                        sentence=sent,
                        candidates=ordered_cands,
                        sentence_words_cf=sent_words_cf,
                    )
                )

    if not sentences_pool:
        return []

    distractor_pool = list(distractor_map.values())
    _RNG.shuffle(sentences_pool)

    results: list[dict[str, Any]] = []
    used_spans_per_sentence: dict[int, set[tuple[int, int]]] = {
        idx: set() for idx in range(len(sentences_pool))
    }

    # Make multiple passes across distinct sentences so each good sentence yields
    # at most one question before reusing a sentence with a different target word.
    max_passes = max(len(entry.candidates) for entry in sentences_pool)
    for _ in range(max_passes):
        if len(results) >= count:
            break
        progress = False
        for s_idx, entry in enumerate(sentences_pool):
            if len(results) >= count:
                break
            used_spans = used_spans_per_sentence[s_idx]
            for target in entry.candidates:
                if (target.start, target.end) in used_spans:
                    continue
                masked = (
                    entry.sentence[: target.start]
                    + "______"
                    + entry.sentence[target.end :]
                )
                stem = f'Điền từ còn thiếu vào nhận định sau:\n"{masked}"'
                stem_norm = normalize_stem(stem)
                if stem_norm in seen_stems:
                    continue
                distractors = _pick_distractors(
                    target=target,
                    chapter=entry.chapter,
                    sentence_words_cf=entry.sentence_words_cf,
                    pool=distractor_pool,
                )
                if distractors is None:
                    continue

                options = [*distractors, target.text]
                _RNG.shuffle(options)
                correct_idx = options.index(target.text)

                used_spans.add((target.start, target.end))
                seen_stems.add(stem_norm)
                progress = True
                results.append(
                    {
                        "chunk_id": entry.chunk_id,
                        "question": stem,
                        "options": options,
                        "correct_index": correct_idx,
                        "explanation": (
                            f'Đáp án đúng là "{target.text}". '
                            f'Nguyên văn tài liệu: "{entry.sentence}"'
                        ),
                        "flashcard_front": f"Hoàn thiện ý sau:\n{masked}",
                        "flashcard_back": f"Đáp án: {target.text}\n\nĐầy đủ: {entry.sentence}",
                        "source_excerpt": entry.sentence[:280],
                        "bloom": "remember",
                    }
                )
                break
        if not progress:
            break

    return results
