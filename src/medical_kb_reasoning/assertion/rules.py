"""Deterministic assertion detection rules."""

from __future__ import annotations

from medical_kb_reasoning.constants import (
    ASSERTION_ALLOWED_TYPES,
    ASSERTION_FAMILY,
    ASSERTION_HISTORICAL,
    ASSERTION_NEGATED,
    ASSERTION_ORDER,
)
from medical_kb_reasoning.schemas import Entity
from medical_kb_reasoning.utils.text import find_sentence_span, normalize_for_match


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


class AssertionRuleEngine:
    def apply(self, entities: list[Entity], raw_text: str) -> None:
        for entity in entities:
            if entity.type not in ASSERTION_ALLOWED_TYPES:
                entity.assertions = []
                continue
            entity.assertions = _sort_assertions(_detect_for_entity(entity, raw_text))


def _detect_for_entity(entity: Entity, raw_text: str) -> list[str]:
    sent_start, sent_end = find_sentence_span(raw_text, entity.start, entity.end)
    sentence = raw_text[sent_start:sent_end]
    local_start = entity.start - sent_start
    local_end = entity.end - sent_start
    before = sentence[:local_start]
    after = sentence[local_end:]
    before_scope = _after_last_contrast(_after_last_boundary(before))
    after_scope = _before_next_contrast(after)
    before_norm = normalize_for_match(before_scope, fold_diacritics=True)
    after_norm = normalize_for_match(after_scope[:40], fold_diacritics=True)

    assertions = []
    if _contains_any(before_norm, NEGATION_CUES) or "am tinh" in after_norm:
        assertions.append(ASSERTION_NEGATED)

    has_family = _contains_any(before_norm, FAMILY_CUES)
    has_history = _contains_any(before_norm, HISTORICAL_CUES)
    if "tien su gia dinh" in before_norm:
        has_family = True
        has_history = True

    if has_family:
        assertions.append(ASSERTION_FAMILY)
    if has_history and not _looks_current_medication(before_norm):
        assertions.append(ASSERTION_HISTORICAL)
    return assertions


def _contains_any(normalized_scope: str, cues: list[str]) -> bool:
    return any(normalize_for_match(cue, fold_diacritics=True) in normalized_scope for cue in cues)


def _after_last_contrast(text: str) -> str:
    normalized = normalize_for_match(text, fold_diacritics=True)
    cut = 0
    for cue in CONTRAST_CUES:
        idx = normalized.rfind(normalize_for_match(cue, fold_diacritics=True))
        if idx >= 0:
            cut = max(cut, idx + len(cue))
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
    return "dang dung" in before_norm or "hien dung" in before_norm


def _sort_assertions(assertions: list[str]) -> list[str]:
    order = {name: idx for idx, name in enumerate(ASSERTION_ORDER)}
    return sorted(set(assertions), key=lambda item: order.get(item, 999))
