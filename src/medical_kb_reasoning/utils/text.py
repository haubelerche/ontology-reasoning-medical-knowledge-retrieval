"""Text normalization and span utilities."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator


_SPACE_RE = re.compile(r"\s+")
_PUNCT_TRANSLATION = str.maketrans(
    {
        "–": "-",
        "—": "-",
        "−": "-",
        "，": ",",
        "；": ";",
        "：": ":",
        "（": "(",
        "）": ")",
    }
)


def remove_vietnamese_diacritics(text: str) -> str:
    normalized = unicodedata.normalize("NFD", text)
    without_marks = "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")
    return without_marks.replace("đ", "d").replace("Đ", "D")


def normalize_for_match(text: str, *, fold_diacritics: bool = False) -> str:
    value = unicodedata.normalize("NFC", text).translate(_PUNCT_TRANSLATION).lower()
    value = value.replace("mg / ml", "mg/ml").replace("mg/ ml", "mg/ml").replace("mg /ml", "mg/ml")
    value = _SPACE_RE.sub(" ", value).strip()
    if fold_diacritics:
        value = remove_vietnamese_diacritics(value)
    return value


def token_set(text: str) -> set[str]:
    return set(re.findall(r"\w+", normalize_for_match(text, fold_diacritics=True), flags=re.UNICODE))


def sentence_spans(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    start = 0
    for match in re.finditer(r"[.!?\n]+", text):
        end = match.end()
        if start < end:
            spans.append((start, end))
        start = end
    if start < len(text):
        spans.append((start, len(text)))
    return spans or [(0, len(text))]


def find_sentence_span(text: str, start: int, end: int) -> tuple[int, int]:
    for sent_start, sent_end in sentence_spans(text):
        if sent_start <= start and end <= sent_end:
            return sent_start, sent_end
    return 0, len(text)


def iter_exact_matches(raw_text: str, needle: str, *, case_sensitive: bool = False) -> Iterator[tuple[int, int]]:
    if not needle:
        return
    haystack = raw_text if case_sensitive else raw_text.lower()
    query = needle if case_sensitive else needle.lower()
    offset = 0
    while True:
        found = haystack.find(query, offset)
        if found < 0:
            break
        yield found, found + len(needle)
        offset = found + max(1, len(needle))


def overlap_len(a_start: int, a_end: int, b_start: int, b_end: int) -> int:
    return max(0, min(a_end, b_end) - max(a_start, b_start))


def iou(a_start: int, a_end: int, b_start: int, b_end: int) -> float:
    intersection = overlap_len(a_start, a_end, b_start, b_end)
    if intersection == 0:
        return 0.0
    union = max(a_end, b_end) - min(a_start, b_start)
    return intersection / union if union else 0.0


def trim_span(raw_text: str, start: int, end: int) -> tuple[int, int]:
    while start < end and raw_text[start].isspace():
        start += 1
    while end > start and raw_text[end - 1].isspace():
        end -= 1
    while end > start and raw_text[end - 1] in ",;:. ":
        end -= 1
    return start, end

