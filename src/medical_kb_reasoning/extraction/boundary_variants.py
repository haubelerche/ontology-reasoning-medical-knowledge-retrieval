"""Conservative boundary alternatives for learned span selection."""

from __future__ import annotations

from copy import deepcopy
import re

from medical_kb_reasoning.constants import ENTITY_DRUG
from medical_kb_reasoning.schemas import Entity


LEADING_CUE_RE = re.compile(
    r"^(?:[*#\-]+\s*)?(?:chẩn\s*đoán|triệu\s*chứng|kết\s*luận|"
    r"tiền\s*sử|khám\s*thấy|thuốc|điều\s*trị)\s*[:\-]\s*",
    flags=re.IGNORECASE,
)
TRAILING_PRESENTATION_RE = re.compile(r"(?:\s*[*#|;,.:\-]+\s*)$")
DRUG_SIG_RE = re.compile(
    r"^\s*(?:,?\s*(?:\d+(?:[.,]\d+)?\s*)?"
    r"(?:mg|mcg|g|ml|viên|vien|lần/ngày|lan/ngay|mg/ngày|mg/ngay|"
    r"bid|tid|qid|qd|po|iv|im|sc)(?:\s*/?\s*[\wÀ-ỹ.-]+){0,3})",
    flags=re.IGNORECASE,
)


def generate_boundary_variants(entity: Entity, raw_text: str) -> list[Entity]:
    """Return unique trim/expand alternatives while preserving exact offsets."""

    alternatives: set[tuple[int, int]] = set()
    leading = LEADING_CUE_RE.match(entity.text)
    if leading and entity.start + leading.end() < entity.end:
        alternatives.add((entity.start + leading.end(), entity.end))
    trailing = TRAILING_PRESENTATION_RE.search(entity.text)
    if trailing and entity.start < entity.start + trailing.start():
        alternatives.add((entity.start, entity.start + trailing.start()))
    if entity.type == ENTITY_DRUG:
        right = raw_text[entity.end : min(len(raw_text), entity.end + 48)]
        match = DRUG_SIG_RE.match(right)
        if match and match.end() > 0:
            end = entity.end + match.end()
            end = min(end, len(raw_text))
            if end > entity.end:
                alternatives.add((entity.start, end))

    variants: list[Entity] = []
    for index, (start, end) in enumerate(sorted(alternatives), start=1):
        while start < end and raw_text[start].isspace():
            start += 1
        while end > start and raw_text[end - 1].isspace():
            end -= 1
        if start >= end or (start == entity.start and end == entity.end):
            continue
        variant = deepcopy(entity)
        variant.start = start
        variant.end = end
        variant.text = raw_text[start:end]
        variant.candidates = []
        variant.assertions = []
        variant.sources = sorted(set(variant.sources) | {"boundary_variant"})
        variant.evidence["boundary_variant_of"] = {
            "text": entity.text,
            "position": [entity.start, entity.end],
            "variant_index": index,
        }
        variant.validate_span(raw_text)
        variants.append(variant)
    return variants

