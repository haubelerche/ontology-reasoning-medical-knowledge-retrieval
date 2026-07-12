"""Deterministic assertion detection rules."""

from __future__ import annotations

import re
from typing import Any

from medical_kb_reasoning.constants import (
    ASSERTION_ALLOWED_TYPES,
    ASSERTION_FAMILY,
    ASSERTION_HISTORICAL,
    ASSERTION_NEGATED,
    ASSERTION_ORDER,
    ENTITY_DRUG,
)
from medical_kb_reasoning.schemas import Entity
from medical_kb_reasoning.modeling import TransformerAssertionClassifier
from medical_kb_reasoning.utils.text import find_sentence_span, normalize_for_match
from medical_kb_reasoning.extraction.sections import (
    ClinicalSectionMap,
    ClinicalSectionParser,
    ROLE_CHRONIC_DIAGNOSIS,
    ROLE_CURRENT_SYMPTOM,
    ROLE_DIAGNOSTIC_FINDING,
    ROLE_FAMILY_HISTORY,
    ROLE_IMAGING,
    ROLE_LABORATORY,
    ROLE_PRIOR_MEDICATION,
    ROLE_PROCEDURE,
)


NEGATION_CUES = [
    "không",
    "chưa",
    "không ghi nhận",
    "chưa ghi nhận",
    "không phát hiện",
    "không thấy",
    "phủ nhận",
    "loại trừ",
]

FAMILY_CUES = [
    "bố",
    "mẹ",
    "cha",
    "anh",
    "chị",
    "em",
    "con",
    "người nhà",
    "gia đình",
    "tiền sử gia đình",
    "vợ",
    "chồng",
    "ông",
    "bà",
    "anh trai",
    "chị gái",
    "em trai",
    "em gái",
]

HISTORICAL_CUES = [
    "tiền sử",
    "trước đây",
    "đã từng",
    "từng mắc",
    "đã điều trị",
    "đã dùng",
    "từng dùng",
    "bệnh cũ",
]

CONTRAST_CUES = ["nhưng", "tuy nhiên", "còn", "song"]
CURRENT_CUES = ["đang dùng", "hiện dùng", "hiện tại", "đang điều trị"]
AFTER_HISTORICAL_CUES = [
    "trước đây",
    "tuần trước",
    "năm trước",
    "nhiều năm trước",
    "trước khi nhập viện",
    "trong quá khứ",
    "trong tiền sử",
]
NEGATION_CUES.append("thay vì")


class AssertionRuleEngine:
    def __init__(self, config: dict[str, Any] | None = None):
        self.config = config or {}
        self.use_llm_fallback = bool(
            self.config.get("assertion", {}).get("use_llm_fallback", False)
        )
        self.classifier = TransformerAssertionClassifier(self.config)
        self.classifier_accept_confidence = float(
            self.config.get("assertion", {}).get("classifier_accept_confidence", 0.70)
        )

    def apply(
        self,
        entities: list[Entity],
        raw_text: str,
        *,
        sections: ClinicalSectionMap | None = None,
    ) -> None:
        sections = sections or ClinicalSectionParser().parse(raw_text)
        for entity in entities:
            if entity.type not in ASSERTION_ALLOWED_TYPES:
                entity.assertions = []
                continue
            role = sections.role_at(entity.start)
            learned = self.classifier.predict(entity, raw_text, role)
            if learned is not None and learned[1] >= self.classifier_accept_confidence:
                entity.assertions = _sort_assertions(learned[0])
                entity.evidence["assertion_classifier"] = {
                    "confidence": learned[1],
                    "selected": list(entity.assertions),
                    "probabilities": learned[2],
                }
                continue
            detected = _detect_for_entity(entity, raw_text, sections)
            if self.use_llm_fallback and not detected and role == "narrative":
                detected = _llm_assertions(entity)
            entity.assertions = _sort_assertions(detected)


def _detect_for_entity(
    entity: Entity,
    raw_text: str,
    sections: ClinicalSectionMap,
) -> list[str]:
    sent_start, sent_end = find_sentence_span(raw_text, entity.start, entity.end)
    sentence = raw_text[sent_start:sent_end]
    local_start = entity.start - sent_start
    local_end = entity.end - sent_start
    before = sentence[:local_start]
    after = sentence[local_end:]
    before_scope = _after_last_contrast(_after_last_boundary(before))
    after_scope = _before_next_contrast(after)
    before_norm = normalize_for_match(before_scope[-120:], fold_diacritics=True)
    after_norm = normalize_for_match(after_scope[:80], fold_diacritics=True)
    section = sections.role_at(entity.start)

    assertions = []
    is_negated = _negation_applies(before_norm) or _contains_phrase(after_norm, ["âm tính"])
    if entity.type == ENTITY_DRUG and _drug_is_present_despite_negation_cue(before_norm):
        is_negated = False
    if is_negated:
        assertions.append(ASSERTION_NEGATED)

    has_family = _has_family_subject(before_norm) or section == ROLE_FAMILY_HISTORY
    inherited_history = section == ROLE_CHRONIC_DIAGNOSIS or (
        section == ROLE_PRIOR_MEDICATION and entity.type == ENTITY_DRUG
    )
    has_history = (
        _contains_phrase(before_norm, HISTORICAL_CUES)
        or _contains_phrase(after_norm, AFTER_HISTORICAL_CUES)
        or inherited_history
    )
    family_history_context = (
        _contains_phrase(before_norm, ["tiền sử gia đình"])
        or section == ROLE_FAMILY_HISTORY
    )
    if family_history_context:
        has_family = True
        # The public contract defines isHistorical as the patient's own history.
        # A relative's condition is represented by isFamily unless an independent
        # patient-history cue applies to a different occurrence.
        has_history = False
    if _contains_phrase(before_norm, ["từng bị"]) and not family_history_context:
        has_history = True
    if _nearest_current_cue_is_later(before_norm):
        has_history = False
    if is_negated and _contains_phrase(before_norm, ["chưa từng", "không từng"]):
        has_history = False

    current_roles = {
        ROLE_CURRENT_SYMPTOM,
        ROLE_LABORATORY,
        ROLE_IMAGING,
        ROLE_PROCEDURE,
        ROLE_DIAGNOSTIC_FINDING,
    }
    if section in current_roles and not (
        _contains_phrase(before_norm, HISTORICAL_CUES)
        or _contains_phrase(after_norm, AFTER_HISTORICAL_CUES)
    ):
        has_history = False

    if has_family:
        assertions.append(ASSERTION_FAMILY)
    if has_history and not _nearest_current_cue_is_later(before_norm):
        assertions.append(ASSERTION_HISTORICAL)
    return assertions


def _drug_is_present_despite_negation_cue(before_norm: str) -> bool:
    """Distinguish negated drug use from intolerance or lack of response."""

    scope = before_norm[-80:]
    return bool(
        re.search(
            r"(?:khong|chua)\s+(?:dung nap|dap ung|cai thien|co tac dung)"
            r"(?:\s+voi|\s+do)?(?:\s+\w+){0,4}\s*$",
            scope,
            flags=re.UNICODE,
        )
    )


def _contains_phrase(normalized_scope: str, cues: list[str]) -> bool:
    return any(
        re.search(
            rf"(?<!\w){re.escape(normalize_for_match(cue, fold_diacritics=True))}(?!\w)",
            normalized_scope,
            flags=re.UNICODE,
        )
        is not None
        for cue in cues
    )


def _has_family_subject(before_norm: str) -> bool:
    family = (
        r"(?:bo|me|cha|vo|chong|ong|ba|anh|chi|em|con|nguoi nha|gia dinh|"
        r"anh trai|chi gai|em trai|em gai)"
    )
    clinical_link = r"(?:co|bi|mac|tung|xuat hien|khong co|khong ai|tien su)"
    return re.search(
        rf"(?<!\w){family}(?!\w)(?:\s+\w+){{0,7}}\s+(?<!\w){clinical_link}(?!\w)",
        before_norm,
        flags=re.UNICODE,
    ) is not None


def _negation_applies(before_norm: str) -> bool:
    exclusions = (
        "khong ro",
        "khong lien quan",
        "khong dac hieu",
        "khong chan doan duoc",
        "khong the",
    )
    if any(value in before_norm for value in exclusions):
        return False
    cue = (
        r"(?:khong co|khong ghi nhan|khong thay|chua ghi nhan|phu nhan|"
        r"thay vi|khong|chua|loai tru)"
    )
    if re.search(rf"(?<!\w){cue}(?!\w)(?:\s+\w+){{0,3}}\s*$", before_norm):
        return True
    matches = list(re.finditer(rf"(?<!\w){cue}(?!\w)", before_norm))
    if not matches:
        return False
    tail = before_norm[matches[-1].end() :]
    if len(tail.split()) > 12:
        return False
    return bool(
        re.fullmatch(
            r"(?:\s|,|/|\bva\b|\bhoac\b|\bhay\b|\w)+",
            tail,
            flags=re.UNICODE,
        )
        and re.search(r"[,/]|\b(?:va|hoac|hay)\b", tail)
    )


def _nearest_current_cue_is_later(before_norm: str) -> bool:
    current_positions = [
        before_norm.rfind(normalize_for_match(cue, fold_diacritics=True))
        for cue in CURRENT_CUES + ["hiện", "sau đó"]
    ]
    historical_positions = [
        before_norm.rfind(normalize_for_match(cue, fold_diacritics=True))
        for cue in HISTORICAL_CUES + AFTER_HISTORICAL_CUES + ["từng bị"]
    ]
    return max(current_positions, default=-1) > max(historical_positions, default=-1)


def _after_last_contrast(text: str) -> str:
    normalized = normalize_for_match(text, fold_diacritics=True)
    cut = 0
    for cue in CONTRAST_CUES:
        normalized_cue = normalize_for_match(cue, fold_diacritics=True)
        for match in re.finditer(rf"(?<!\w){re.escape(normalized_cue)}(?!\w)", normalized):
            if normalized_cue == "con" and normalized[max(0, match.start() - 6) : match.start()].endswith("khong "):
                continue
            cut = max(cut, match.end())
    return text[cut:]


def _after_last_boundary(text: str) -> str:
    cut = max(text.rfind("."), text.rfind(";"), text.rfind("\n"))
    return text[cut + 1 :] if cut >= 0 else text


def _before_next_contrast(text: str) -> str:
    normalized = normalize_for_match(text, fold_diacritics=True)
    indexes = [
        normalized.find(normalize_for_match(cue, fold_diacritics=True))
        for cue in CONTRAST_CUES
        if normalize_for_match(cue, fold_diacritics=True) in normalized
    ]
    return text[: min(indexes)] if indexes else text


def _looks_current_medication(before_norm: str) -> bool:
    return _contains_phrase(before_norm, CURRENT_CUES)


def _section_at(raw_text: str, entity_start: int) -> str | None:
    prefix = raw_text[:entity_start]
    lines = prefix.splitlines()
    for line in reversed(lines[-30:]):
        normalized = normalize_for_match(line, fold_diacritics=True).strip(" :-0123456789.\t")
        if not normalized:
            continue
        if "tien su benh hien tai" in normalized or "trieu chung hien tai" in normalized:
            return "current"
        if "tien su gia dinh" in normalized:
            return "family_history"
        if "thuoc truoc khi nhap vien" in normalized or "thuoc truoc nhap vien" in normalized:
            return "prior_medication"
        if normalized.startswith("tien su"):
            return "history"
        if any(
            normalized.startswith(value)
            for value in ("danh gia", "ket qua", "kham", "dien bien", "tinh trang hien tai")
        ):
            return "current"
        if len(normalized.split()) > 12:
            break
    return None


def _sort_assertions(assertions: list[str]) -> list[str]:
    order = {name: idx for idx, name in enumerate(ASSERTION_ORDER)}
    return sorted(set(assertions), key=lambda item: order.get(item, 999))


def _llm_assertions(entity: Entity) -> list[str]:
    values = []
    for evidence in entity.evidence.get("candidates", []):
        if not isinstance(evidence, dict):
            continue
        values.extend(
            value for value in evidence.get("assertions", []) if value in ASSERTION_ORDER
        )
    return values
