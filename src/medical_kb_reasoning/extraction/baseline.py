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
from medical_kb_reasoning.extraction.sections import (
    ClinicalSectionMap,
    ClinicalSectionParser,
    ROLE_LABORATORY,
)
from medical_kb_reasoning.schemas import EntityCandidate, Record
from medical_kb_reasoning.utils.text import normalize_for_match, trim_span


LAB_PAIR_RE = re.compile(
    r"(?P<name>[A-Za-zÀ-ỹ][A-Za-zÀ-ỹ0-9%()./\-\s]{1,80}?)\s*[:=]\s*"
    r"(?P<value>[+-]?\d+(?:[,.]\d+)?(?:\s*(?:mg/L|mg/dL|mmol/L|g/L|U/L|IU/L|%|/uL|x10\^?\d+/L))?"
    r"|âm\s+tính|dương\s+tính|bình\s+thường|tăng|giảm)",
    flags=re.IGNORECASE | re.UNICODE,
)
SECTION_LAB_PAIR_RE = re.compile(
    r"^(?P<name>[^\d:=;]{2,70}?)\s*(?:[:=]|\blà\b|\.)?\s*"
    r"(?P<value>[+-]?\d+(?:[,.]\d+)?(?:\s*(?:mg/L|mg/dL|mmol/L|g/L|U/L|IU/L|%|"
    r"G/L|/uL|x10\^?\d+/L|mmHg|ng/mL|pg/mL))?)\b",
    flags=re.IGNORECASE | re.UNICODE,
)
SECTION_LAB_QUALITATIVE_RE = re.compile(
    r"^(?P<name>.{2,70}?)\s+(?P<value>âm\s+tính|dương\s+tính|bình\s+thường|"
    r"đang\s+chờ|tăng|giảm)\s*$",
    flags=re.IGNORECASE | re.UNICODE,
)

DRUG_WITH_STRENGTH_RE = re.compile(
    r"(?:(?:đã|đang|từng|trước\s+đây)?\s*(?:dùng|sử\s+dụng|uống|tiêm|điều\s+trị\s+bằng)\s+)?"
    r"(?P<drug>[A-ZÀ-Ỹ][A-Za-zÀ-ỹ0-9][A-Za-zÀ-ỹ0-9\- ]{1,60}?)\s+"
    r"(?P<strength>\d+(?:[,.]\d+)?(?:\s*-\s*\d+(?:[,.]\d+)?)?\s*"
    r"(?:mg/ml|mg|mcg|g|ml|iu|%))\b",
    flags=re.IGNORECASE | re.UNICODE,
)

DRUG_TRAILING_SIG_RE = re.compile(
    r"(?:\s+(?:delayed|extended|sustained|release|oral|tablet|capsule|suspension|solution|"
    r"succinate|hydrochloride|potassium|sodium|xl|xr|er|sr|ml|po|iv|im|sc|daily|qd|bid|tid|qid|"
    r"qam|qhs|prn|q\d+h)(?::prn)?)*",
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
    "sốt đau",
    "buồn nôn",
    "nôn",
    "chóng mặt",
    "mệt mỏi",
    "phù chân",
    "mất ngủ",
    "đánh trống ngực",
    "đau nhức",
    "táo bón",
    "lo âu",
    "đổ mồ hôi",
    "giảm dung nạp gắng sức",
    "khó chịu vùng ngực",
]

GENERIC_FORBIDDEN = {
    "bệnh nhân",
    "bệnh",
    "thuốc",
    "xét nghiệm",
    "chẩn đoán",
    "oral",
    "tablet",
    "capsule",
    "solution",
    "injection",
    "unknown",
}
GENERIC_FORBIDDEN_NORMALIZED = {
    normalize_for_match(value, fold_diacritics=True) for value in GENERIC_FORBIDDEN
}
DIAGNOSIS_HEADING_PREFIXES = (
    "hinh anh",
    "khac",
    "va dieu tri",
    "tham do",
    "/ tham do",
    "duoc do",
    "truoc day",
    "sau do",
    "voi ai",
)
TOKEN_RE = re.compile(r"\w+(?:[./-]\w+)*", flags=re.UNICODE)
MEDICATION_CONTEXT_RE = re.compile(
    r"(?:thuốc|dùng|sử\s+dụng|uống|tiêm|truyền|điều\s+trị|"
    r"\d+(?:[,.]\d+)?\s*(?:mg/ml|mg|mcg|g|ml|iu|%))",
    flags=re.IGNORECASE | re.UNICODE,
)
NON_MEDICATION_CONTEXT_RE = re.compile(
    r"(?:cà\s*phê|đồ\s*uống|thực\s*phẩm|caffeine)",
    flags=re.IGNORECASE | re.UNICODE,
)


class BaselineExtractor:
    def __init__(self, kb: KnowledgeBase, config: dict[str, Any]):
        self.kb = kb
        self.config = config

    def extract(self, record: Record) -> list[EntityCandidate]:
        text = record.text
        sections = ClinicalSectionParser().parse(text)
        candidates: list[EntityCandidate] = []
        candidates.extend(self._extract_lab_pairs(text))
        candidates.extend(self._extract_section_lab_pairs(text, sections))
        candidates.extend(self._extract_section_symptom_lines(text, sections))
        candidates.extend(self._extract_narrative_symptom_cues(text, sections))
        candidates.extend(self._extract_drugs(text))
        candidates.extend(self._extract_kb_dictionary(text))
        candidates.extend(self._extract_diagnosis_cues(text))
        candidates.extend(self._extract_symptoms(text))
        valid = [candidate for candidate in candidates if _valid_candidate(candidate, text)]
        for candidate in valid:
            candidate.evidence = dict(candidate.evidence)
            candidate.evidence.setdefault("section_role", sections.role_at(candidate.start))
        return valid

    def _extract_narrative_symptom_cues(
        self,
        text: str,
        sections: ClinicalSectionMap,
    ) -> list[EntityCandidate]:
        candidates: list[EntityCandidate] = []
        pattern = re.compile(
            r"(?:\bxuất\s+hiện\s+|(?:vợ|chồng|bố|mẹ|cha|người\s+nhà|bệnh\s+nhân)"
            r"[^.;\n]{0,30}?\bcó\s+)(?P<symptom>[^.;\n]{2,80}?)(?:\s+tương\s+tự)?(?=[.;\n])",
            flags=re.IGNORECASE | re.UNICODE,
        )
        for match in pattern.finditer(text):
            if sections.role_at(match.start("symptom")) != "narrative":
                continue
            start, end = trim_span(text, match.start("symptom"), match.end("symptom"))
            mention = text[start:end]
            if len(mention.split()) > 12 or not _contains_known_symptom(mention):
                continue
            candidates.append(
                EntityCandidate(
                    text=mention,
                    start=start,
                    end=end,
                    type=ENTITY_SYMPTOM,
                    confidence=0.92,
                    source="narrative_symptom_parser",
                    evidence={"section_role": "narrative", "pattern": "subject_or_event_cue"},
                )
            )
        return candidates

    def _extract_section_symptom_lines(
        self,
        text: str,
        sections: ClinicalSectionMap,
    ) -> list[EntityCandidate]:
        candidates: list[EntityCandidate] = []
        offset = 0
        for line in text.splitlines(keepends=True):
            if sections.role_at(offset) != "current_symptom":
                offset += len(line)
                continue
            raw_content = line.strip()
            content = raw_content.lstrip("-* ").strip()
            normalized = normalize_for_match(content, fold_diacritics=True)
            if normalized.startswith(("trieu chung", "dac diem", "dau hieu lam sang")):
                if ":" not in content:
                    offset += len(line)
                    continue
                content = content.split(":", 1)[1].strip()
                normalized = normalize_for_match(content, fold_diacritics=True)
            cue = re.match(
                r"^(?:không\s+có|không\s+ghi\s+nhận|phủ\s+nhận|không|chưa)\s+",
                content,
                flags=re.IGNORECASE,
            )
            if cue:
                content = content[cue.end() :].strip()
                normalized = normalize_for_match(content, fold_diacritics=True)
            content = content.rstrip(".; ")
            if (
                not content
                or len(content.split()) > 14
                or re.search(r"[,;/]|\b(?:va|hay|hoac)\b", normalized)
                or re.search(r"\b(?:khong|chua|phu nhan)\b", normalized)
            ):
                offset += len(line)
                continue
            start = offset + line.find(content)
            end = start + len(content)
            if start < offset or text[start:end] != content:
                offset += len(line)
                continue
            candidates.append(
                EntityCandidate(
                    text=content,
                    start=start,
                    end=end,
                    type=ENTITY_SYMPTOM,
                    confidence=0.97,
                    source="section_symptom_parser",
                    evidence={"section_role": "current_symptom", "pattern": "single_bullet"},
                )
            )
            offset += len(line)
        return candidates

    def _extract_section_lab_pairs(
        self,
        text: str,
        sections: ClinicalSectionMap,
    ) -> list[EntityCandidate]:
        candidates: list[EntityCandidate] = []
        offset = 0
        for line in text.splitlines(keepends=True):
            if sections.role_at(offset) != ROLE_LABORATORY:
                offset += len(line)
                continue
            content_start = offset + len(line) - len(line.lstrip(" \t-*"))
            content = line[content_start - offset :].strip()
            match = SECTION_LAB_PAIR_RE.match(content) or SECTION_LAB_QUALITATIVE_RE.match(content)
            if match is None:
                offset += len(line)
                continue
            name = _clean_section_lab_name(match.group("name"))
            value = match.group("value").strip()
            if not _looks_like_section_lab_name(name):
                offset += len(line)
                continue
            raw_name_start = content.find(match.group("name"))
            cleaned_name_offset = match.group("name").find(name)
            name_start = content_start + raw_name_start + max(0, cleaned_name_offset)
            name_end = name_start + len(name)
            value_start = content_start + match.start("value")
            value_end = value_start + len(value)
            if text[name_start:name_end] != name or text[value_start:value_end] != value:
                offset += len(line)
                continue
            evidence = {
                "pattern": "section_name_value_pair",
                "section_role": ROLE_LABORATORY,
            }
            candidates.extend(
                [
                    EntityCandidate(
                        text=name,
                        start=name_start,
                        end=name_end,
                        type=ENTITY_LAB_NAME,
                        confidence=0.97,
                        source="section_lab_parser",
                        evidence=evidence,
                    ),
                    EntityCandidate(
                        text=value,
                        start=value_start,
                        end=value_end,
                        type=ENTITY_LAB_RESULT,
                        confidence=0.97,
                        source="section_lab_parser",
                        evidence={**evidence, "lab_name": name},
                    ),
                ]
            )
            offset += len(line)
        return candidates

    def _extract_lab_pairs(self, text: str) -> list[EntityCandidate]:
        candidates: list[EntityCandidate] = []
        for match in LAB_PAIR_RE.finditer(text):
            name_start, name_end = trim_span(text, match.start("name"), match.end("name"))
            name_start = _trim_name_to_last_boundary(text, name_start, name_end)
            name_start = _trim_lab_name_prefix(text, name_start, name_end)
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
            trailing = DRUG_TRAILING_SIG_RE.match(text, end)
            if trailing:
                end = trailing.end()
            start, end = trim_span(text, start, end)
            mention = text[start:end]
            if (
                normalize_for_match(match.group("drug"), fold_diacritics=True)
                in GENERIC_FORBIDDEN_NORMALIZED
            ):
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
        if not self.config.get("entity_extraction", {}).get("use_dictionaries", True):
            return []
        extraction_config = self.config.get("entity_extraction", {})
        max_alias_tokens = max(1, int(extraction_config.get("max_alias_tokens", 8)))
        min_alias_chars = max(1, int(extraction_config.get("min_alias_chars", 3)))
        tokens = list(TOKEN_RE.finditer(text))
        candidates: list[EntityCandidate] = []
        for first in range(len(tokens)):
            last_limit = min(len(tokens), first + max_alias_tokens)
            for last in range(first, last_limit):
                start, end = tokens[first].start(), tokens[last].end()
                mention = text[start:end]
                folded = normalize_for_match(mention, fold_diacritics=True)
                if not _eligible_kb_alias(folded, last - first + 1, min_alias_chars):
                    continue
                norms = {
                    normalize_for_match(mention, fold_diacritics=False),
                    folded,
                }
                rx_codes = _lookup_codes(self.kb.rxnorm_alias_to_codes, norms)
                if rx_codes and _has_medication_context(text, start, end):
                    trailing = DRUG_TRAILING_SIG_RE.match(text, end)
                    if trailing:
                        end = trailing.end()
                    start, end = trim_span(text, start, end)
                    mention = text[start:end]
                    candidates.append(
                        EntityCandidate(
                            text=mention,
                            start=start,
                            end=end,
                            type=ENTITY_DRUG,
                            confidence=0.92,
                            source="rxnorm_alias_ngram",
                            evidence={"codes": sorted(rx_codes), "exact": True},
                        )
                    )
                icd_codes = _lookup_codes(self.kb.icd_alias_to_codes, norms)
                if icd_codes:
                    candidates.append(
                        EntityCandidate(
                            text=mention,
                            start=start,
                            end=end,
                            type=ENTITY_DIAGNOSIS,
                            confidence=0.90,
                            source="icd_alias_ngram",
                            evidence={"codes": sorted(icd_codes), "exact": True},
                        )
                    )
        return candidates

    def _extract_diagnosis_cues(self, text: str) -> list[EntityCandidate]:
        candidates: list[EntityCandidate] = []
        for match in DIAGNOSIS_CUE_RE.finditer(text):
            start, end = trim_span(text, match.start("dx"), match.end("dx"))
            start, end = _clean_diagnosis_span(text, start, end)
            if start >= end:
                continue
            mention = text[start:end]
            if (
                not mention
                or normalize_for_match(mention, fold_diacritics=True)
                in GENERIC_FORBIDDEN_NORMALIZED
            ):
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
    if (
        not normalized_alias
        or normalized_alias in GENERIC_FORBIDDEN_NORMALIZED
        or len(normalized_alias) < 2
    ):
        return []
    candidates = []
    for start, end in _iter_boundary_matches(text, alias):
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


def _clean_section_lab_name(name: str) -> str:
    cleaned = name.strip(" -*.:\t")
    cleaned = re.sub(r"\s+(?:tăng|giảm)\s*$", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+là\s*$", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def _looks_like_section_lab_name(name: str) -> bool:
    normalized = normalize_for_match(name, fold_diacritics=True)
    if not normalized or len(normalized.split()) > 8:
        return False
    forbidden = (
        "benh nhan",
        "chup",
        "sieu am",
        "chan doan",
        "thu thuat",
        "duoc dung",
    )
    if any(value in normalized for value in forbidden):
        return False
    common = (
        "bach cau",
        "hong cau",
        "tieu cau",
        "hemoglobin",
        "creatinin",
        "creatinine",
        "kali",
        "natri",
        "glucose",
        "troponin",
        "canxi",
        "ure",
        "bun",
        "hba1c",
        "bnp",
        "inr",
        "crp",
        "wbc",
        "hgb",
        "plt",
        "pcr",
        "cum",
        "phan tich",
        "xet nghiem",
    )
    return any(value in normalized for value in common) or bool(
        re.fullmatch(r"[A-Za-z][A-Za-z0-9%/_().-]{1,15}", name.strip())
    )


def _trim_drug_leading_context(text: str, start: int, end: int) -> int:
    mention = text[start:end]
    mention_norm = normalize_for_match(mention, fold_diacritics=True)
    cues = [
        "dieu tri bang",
        "dieu tri",
        "thay vi",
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


def _trim_lab_name_prefix(text: str, start: int, end: int) -> int:
    segment = text[start:end]
    match = re.match(
        r"\s*(?:kết\s+quả(?:\s+xét\s+nghiệm)?|xét\s+nghiệm)\s*:?[ \t]*",
        segment,
        flags=re.IGNORECASE | re.UNICODE,
    )
    return start + match.end() if match else start


def _iter_boundary_matches(text: str, alias: str):
    pattern = re.compile(rf"(?<!\w){re.escape(alias)}(?!\w)", flags=re.IGNORECASE | re.UNICODE)
    for match in pattern.finditer(text):
        yield match.start(), match.end()


def _has_medication_context(text: str, start: int, end: int) -> bool:
    window_start = max(0, start - 48)
    window_end = min(len(text), end + 64)
    window = text[window_start:window_end]
    if NON_MEDICATION_CONTEXT_RE.search(window) and not re.search(
        r"\b(?:mg/ml|mg|mcg|g|ml|iu)\b", window, flags=re.IGNORECASE
    ):
        return False
    return bool(MEDICATION_CONTEXT_RE.search(window))


def _clean_diagnosis_span(text: str, start: int, end: int) -> tuple[int, int]:
    mention = text[start:end]
    normalized = normalize_for_match(mention, fold_diacritics=True)
    if any(normalized == prefix or normalized.startswith(prefix) for prefix in DIAGNOSIS_HEADING_PREFIXES):
        return end, end
    if normalized.startswith("so bo"):
        colon = mention.find(":")
        if colon >= 0:
            return trim_span(text, start + colon + 1, end)
    return start, end


def _valid_candidate(candidate: EntityCandidate, text: str) -> bool:
    try:
        candidate.validate_span(text)
    except ValueError:
        return False
    normalized = normalize_for_match(candidate.text, fold_diacritics=True)
    return bool(normalized and normalized not in GENERIC_FORBIDDEN_NORMALIZED)


def _eligible_kb_alias(normalized: str, token_count: int, min_chars: int) -> bool:
    if not normalized or normalized in GENERIC_FORBIDDEN_NORMALIZED:
        return False
    compact_length = len(normalized.replace(" ", ""))
    if compact_length < min_chars:
        return False
    return token_count > 1 or compact_length >= max(4, min_chars)


def _lookup_codes(index: dict[str, set[str]], norms: set[str]) -> set[str]:
    codes: set[str] = set()
    for norm in norms:
        codes.update(index.get(norm, ()))
    return codes


def _contains_known_symptom(text: str) -> bool:
    normalized = normalize_for_match(text, fold_diacritics=True)
    return any(
        re.search(
            rf"(?<!\w){re.escape(normalize_for_match(alias, fold_diacritics=True))}(?!\w)",
            normalized,
        )
        for alias in DEFAULT_SYMPTOMS
    )
