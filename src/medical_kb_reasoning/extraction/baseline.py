"""Deterministic baseline entity extractors."""

from __future__ import annotations

import re
from typing import Any

from medical_kb_reasoning.constants import (
    ENTITY_DIAGNOSIS,
    ENTITY_DRUG,
    ENTITY_LAB_NAME,
    ENTITY_LAB_RESULT,
    ENTITY_SYMPTOM,
)
from medical_kb_reasoning.normalization.kb import KnowledgeBase
from medical_kb_reasoning.schemas import EntityCandidate, Record
from medical_kb_reasoning.utils.text import iter_exact_matches, normalize_for_match, trim_span


LAB_PAIR_RE = re.compile(
    r"(?P<name>[A-Za-zÀ-ỹ][A-Za-zÀ-ỹ0-9%()./\-\s]{1,80}?)\s*[:=]\s*"
    r"(?P<value>[+-]?\d+(?:[,.]\d+)?(?:\s*(?:mg/L|mg/dL|mmol/L|g/L|U/L|IU/L|%|/uL|x10\^?\d+/L))?"
    r"|âm\s+tính|dương\s+tính|bình\s+thường|tăng|giảm)",
    flags=re.IGNORECASE | re.UNICODE,
)

DRUG_WITH_STRENGTH_RE = re.compile(
    r"(?:(?:đã|đang|từng|trước\s+đây)?\s*(?:dùng|sử\s+dụng|uống|tiêm|điều\s+trị\s+bằng)\s+)?"
    r"(?P<drug>[A-ZÀ-Ỹ][A-Za-zÀ-ỹ0-9][A-Za-zÀ-ỹ0-9\- ]{1,60}?)\s+"
    r"(?P<strength>\d+(?:[,.]\d+)?\s*(?:mg/ml|mg|mcg|g|ml|iu|%))\b",
    flags=re.IGNORECASE | re.UNICODE,
)

DIAGNOSIS_CUE_RE = re.compile(
    r"(?:chẩn\s*đoán|kết\s*luận|theo\s*dõi|nghi\s*ngờ)"
    r"(?:\s+mắc)?\s+(?P<dx>bệnh\s+[^.;\n]+|[^.;\n]{3,100})",
    flags=re.IGNORECASE | re.UNICODE,
)

DEFAULT_SYMPTOMS = [
    "ho đờm xanh",
    "ho",
    "tức ngực",
    "đau thượng vị",
    "ợ hơi",
    "đau bụng",
    "đau ngực",
    "khó thở",
    "sốt",
    "buồn nôn",
    "nôn",
    "chóng mặt",
    "mệt mỏi",
]

GENERIC_FORBIDDEN = {
    "bệnh nhân",
    "bệnh",
    "thuốc",
    "xét nghiệm",
    "chẩn đoán",
}


class BaselineExtractor:
    def __init__(self, kb: KnowledgeBase, config: dict[str, Any]):
        self.kb = kb
        self.config = config

    def extract(self, record: Record) -> list[EntityCandidate]:
        text = record.text
        candidates: list[EntityCandidate] = []
        candidates.extend(self._extract_lab_pairs(text))
        candidates.extend(self._extract_drugs(text))
        candidates.extend(self._extract_kb_dictionary(text))
        candidates.extend(self._extract_diagnosis_cues(text))
        candidates.extend(self._extract_symptoms(text))
        return [candidate for candidate in candidates if _valid_candidate(candidate, text)]

    def _extract_lab_pairs(self, text: str) -> list[EntityCandidate]:
        candidates: list[EntityCandidate] = []
        for match in LAB_PAIR_RE.finditer(text):
            name_start, name_end = trim_span(text, match.start("name"), match.end("name"))
            name_start = _trim_name_to_last_boundary(text, name_start, name_end)
            name_start, name_end = trim_span(text, name_start, name_end)
            value_start, value_end = trim_span(text, match.start("value"), match.end("value"))
            name = text[name_start:name_end]
            value = text[value_start:value_end]
            if not _looks_like_lab_name(name):
                continue
            candidates.append(
                EntityCandidate(
                    text=name,
                    start=name_start,
                    end=name_end,
                    type=ENTITY_LAB_NAME,
                    confidence=0.93,
                    source="lab_parser",
                    evidence={"pattern": "name_value_pair"},
                )
            )
            candidates.append(
                EntityCandidate(
                    text=value,
                    start=value_start,
                    end=value_end,
                    type=ENTITY_LAB_RESULT,
                    confidence=0.93,
                    source="lab_parser",
                    evidence={"pattern": "name_value_pair", "lab_name": name},
                )
            )
        return candidates

    def _extract_drugs(self, text: str) -> list[EntityCandidate]:
        candidates: list[EntityCandidate] = []
        for match in DRUG_WITH_STRENGTH_RE.finditer(text):
            start, end = trim_span(text, match.start("drug"), match.end("strength"))
            start = _trim_drug_leading_context(text, start, end)
            start, end = trim_span(text, start, end)
            mention = text[start:end]
            if normalize_for_match(match.group("drug"), fold_diacritics=True) in GENERIC_FORBIDDEN:
                continue
            candidates.append(
                EntityCandidate(
                    text=mention,
                    start=start,
                    end=end,
                    type=ENTITY_DRUG,
                    confidence=0.90,
                    source="drug_strength_pattern",
                    evidence={"strength": match.group("strength")},
                )
            )
        return candidates

    def _extract_kb_dictionary(self, text: str) -> list[EntityCandidate]:
        candidates: list[EntityCandidate] = []
        for concept in self.kb.rxnorm.values():
            for alias in concept.all_aliases:
                candidates.extend(
                    _alias_candidates(
                        text,
                        alias,
                        ENTITY_DRUG,
                        "rxnorm_alias",
                        {"code": concept.rxcui},
                        confidence=0.92,
                    )
                )
        for concept in self.kb.icd.values():
            for alias in concept.all_aliases:
                candidates.extend(
                    _alias_candidates(
                        text,
                        alias,
                        ENTITY_DIAGNOSIS,
                        "icd_alias",
                        {"code": concept.code},
                        confidence=0.88,
                    )
                )
        return candidates

    def _extract_diagnosis_cues(self, text: str) -> list[EntityCandidate]:
        candidates: list[EntityCandidate] = []
        for match in DIAGNOSIS_CUE_RE.finditer(text):
            start, end = trim_span(text, match.start("dx"), match.end("dx"))
            mention = text[start:end]
            if not mention or normalize_for_match(mention, fold_diacritics=True) in GENERIC_FORBIDDEN:
                continue
            candidates.append(
                EntityCandidate(
                    text=mention,
                    start=start,
                    end=end,
                    type=ENTITY_DIAGNOSIS,
                    confidence=0.82,
                    source="diagnosis_cue",
                    evidence={"cue": match.group(0)[: match.start("dx") - match.start(0)]},
                )
            )
        return candidates

    def _extract_symptoms(self, text: str) -> list[EntityCandidate]:
        candidates: list[EntityCandidate] = []
        for symptom in DEFAULT_SYMPTOMS:
            candidates.extend(
                _alias_candidates(
                    text,
                    symptom,
                    ENTITY_SYMPTOM,
                    "symptom_dictionary",
                    {"alias": symptom},
                    confidence=0.78,
                )
            )
        return candidates


def _alias_candidates(
    text: str,
    alias: str,
    entity_type: str,
    source: str,
    evidence: dict[str, Any],
    *,
    confidence: float,
) -> list[EntityCandidate]:
    normalized_alias = normalize_for_match(alias, fold_diacritics=True)
    if not normalized_alias or normalized_alias in GENERIC_FORBIDDEN or len(normalized_alias) < 2:
        return []
    candidates = []
    for start, end in iter_exact_matches(text, alias, case_sensitive=False):
        start, end = trim_span(text, start, end)
        if start >= end:
            continue
        candidates.append(
            EntityCandidate(
                text=text[start:end],
                start=start,
                end=end,
                type=entity_type,
                confidence=confidence,
                source=source,
                evidence=evidence,
            )
        )
    return candidates


def _looks_like_lab_name(name: str) -> bool:
    normalized = normalize_for_match(name, fold_diacritics=True)
    if any(bad in normalized for bad in ("chan doan", "benh nhan", "tien su", "da dung")):
        return False
    if any(token in normalized for token in ("xet nghiem", "wbc", "neut", "lymph", "hgb", "plt", "crp")):
        return True
    if "%" in name or "(" in name or ")" in name:
        return True
    compact = name.strip()
    return bool(re.fullmatch(r"[A-Za-z0-9%/_\-]{2,12}", compact))


def _trim_drug_leading_context(text: str, start: int, end: int) -> int:
    mention = text[start:end]
    mention_norm = normalize_for_match(mention, fold_diacritics=True)
    cues = [
        "dieu tri bang",
        "su dung",
        "da dung",
        "dang dung",
        "tung dung",
        "dung",
        "uong",
        "tiem",
    ]
    best = -1
    best_cue = ""
    for cue in cues:
        idx = mention_norm.rfind(cue)
        if idx >= 0 and idx >= best:
            best = idx
            best_cue = cue
    if best < 0:
        return start

    raw_lower_folded = normalize_for_match(mention[:], fold_diacritics=True)
    prefix_norm = raw_lower_folded[: best + len(best_cue)]
    consumed = 0
    normalized = ""
    for idx, char in enumerate(mention):
        normalized = normalize_for_match(mention[: idx + 1], fold_diacritics=True)
        if len(normalized) >= len(prefix_norm):
            consumed = idx + 1
            break
    return start + consumed


def _trim_name_to_last_boundary(text: str, start: int, end: int) -> int:
    segment = text[start:end]
    last_boundary = max(segment.rfind("."), segment.rfind(";"), segment.rfind("\n"))
    if last_boundary >= 0:
        return start + last_boundary + 1
    return start


def _valid_candidate(candidate: EntityCandidate, text: str) -> bool:
    try:
        candidate.validate_span(text)
    except ValueError:
        return False
    normalized = normalize_for_match(candidate.text, fold_diacritics=True)
    return bool(normalized and normalized not in GENERIC_FORBIDDEN)
