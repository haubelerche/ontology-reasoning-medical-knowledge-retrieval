"""Entity-first verification and record-level consistency constraints.

Rules in this module are deliberately evidence based: they either reject a
non-clinical proposal or correct a type when a stronger KB/structural signal is
available.  They are the deterministic fallback for a future trained span
verifier and expose the same audit boundary.
"""

from __future__ import annotations

from collections import Counter, defaultdict
import re
from typing import Any

from medical_kb_reasoning.constants import (
    ASSERTION_ALLOWED_TYPES,
    ENTITY_DIAGNOSIS,
    ENTITY_DRUG,
    ENTITY_LAB_NAME,
    ENTITY_LAB_RESULT,
    ENTITY_SYMPTOM,
    TYPE_SORT_ORDER,
)
from medical_kb_reasoning.extraction.sections import (
    ClinicalSectionMap,
    ROLE_CHRONIC_DIAGNOSIS,
    ROLE_DIAGNOSTIC_FINDING,
    ROLE_LABORATORY,
)
from medical_kb_reasoning.extraction.learned_verifier import (
    REJECT_LABEL,
    LearnedProposalVerifier,
)
from medical_kb_reasoning.normalization.kb import KnowledgeBase
from medical_kb_reasoning.schemas import Entity
from medical_kb_reasoning.utils.text import find_sentence_span, normalize_for_match, overlap_len


LAB_TERMS = {
    "alt",
    "ast",
    "bnp",
    "bun",
    "canxi",
    "canxi ion hoa",
    "canxi toan phan",
    "creatinine",
    "cr",
    "crp",
    "glucose",
    "hemoglobin",
    "inr",
    "k",
    "kali",
    "natri",
    "neut",
    "neut%",
    "pcr",
    "platelet",
    "spo2",
    "troponin",
    "ure",
    "wbc",
}

PROCEDURE_PREFIXES = (
    "bac cau",
    "cat ",
    "choc do",
    "dat ",
    "dan luu",
    "noi soi",
    "phau thuat",
    "sinh thiet",
    "thu thuat",
)

HARD_NEGATIVE_VALUES = {
    "an uong",
    "benh nhan tinh",
    "cam thay khoe",
    "dieu tri tai benh vien",
    "hom nay",
    "hom qua",
    "kham thay",
    "mat viec lam",
    "nguoi benh tinh",
    "tien su",
    "tinh trang luc vao",
    "tinh trang luc vao vien",
    "tuong lai",
}

SOCIAL_OR_TEMPLATE_RE = re.compile(
    r"^(?:ca phe(?:\s+(?:co|khong)\s+caffeine)?|suy nghi tich cuc|"
    r"cuoc song khong dung lai|kham co quan khac chua phat hien bat thuong)$"
)


class EntityVerifier:
    """Verify proposals before assertions and normalization."""

    def __init__(self, kb: KnowledgeBase, config: dict[str, Any]):
        self.kb = kb
        settings = config.get("entity_verification", {})
        self.enabled = bool(settings.get("enabled", True))
        self.global_consistency = bool(settings.get("global_consistency", True))
        self.resolve_overlaps = bool(settings.get("resolve_overlaps", True))
        self.learned = LearnedProposalVerifier(config)

    def apply(
        self,
        entities: list[Entity],
        raw_text: str,
        sections: ClinicalSectionMap,
    ) -> tuple[list[Entity], dict[str, int]]:
        if not self.enabled:
            return entities, {}
        audit: Counter[str] = Counter()
        verified: list[Entity] = []
        for entity in entities:
            entity.validate_span(raw_text)
            learned = self.learned.predict(entity, raw_text, sections.role_at(entity.start))
            if learned is not None:
                label, confidence = learned
                entity.evidence["learned_verifier"] = {
                    "label": label,
                    "confidence": confidence,
                }
                if label == REJECT_LABEL:
                    audit["learned_rejected"] += 1
                    continue
                if label != entity.type:
                    before_type = entity.type
                    entity.type = label
                    entity.candidates = []
                    entity.assertions = (
                        entity.assertions if label in ASSERTION_ALLOWED_TYPES else []
                    )
                    entity.sources = sorted(set(entity.sources) | {"learned_verifier"})
                    audit[
                        f"learned_retyped_{_type_key(before_type)}_to_{_type_key(label)}"
                    ] += 1
            if self._reject(entity):
                audit[f"rejected_{_type_key(entity.type)}"] += 1
                continue
            before_type = entity.type
            self._correct_type(entity, raw_text, sections)
            if entity.type != before_type:
                entity.assertions = (
                    entity.assertions if entity.type in ASSERTION_ALLOWED_TYPES else []
                )
                entity.candidates = []
                entity.sources = sorted(set(entity.sources) | {"entity_verifier"})
                entity.evidence.setdefault("verification", []).append(
                    {"rule": "strong_evidence_type_correction", "before_type": before_type}
                )
                audit[f"retyped_{_type_key(before_type)}_to_{_type_key(entity.type)}"] += 1
            verified.append(entity)
        if self.global_consistency:
            verified = self._apply_global_consistency(verified, raw_text, sections, audit)
        if self.resolve_overlaps:
            verified = _resolve_remaining_overlaps(verified, audit)
        return sorted(
            verified,
            key=lambda item: (item.start, item.end, TYPE_SORT_ORDER.get(item.type, 999)),
        ), dict(audit)

    def _reject(self, entity: Entity) -> bool:
        normalized = normalize_for_match(entity.text, fold_diacritics=True).strip(" :*.-")
        if entity.type == ENTITY_SYMPTOM and (
            normalized in HARD_NEGATIVE_VALUES or SOCIAL_OR_TEMPLATE_RE.fullmatch(normalized)
        ):
            return True
        if entity.type == ENTITY_DIAGNOSIS:
            if any(normalized.startswith(prefix) for prefix in PROCEDURE_PREFIXES):
                return True
            if normalized in {"vung chau", "tran thai duong phai", "he thong dan luu"}:
                return True
        return False

    def _correct_type(
        self,
        entity: Entity,
        raw_text: str,
        sections: ClinicalSectionMap,
    ) -> None:
        normalized = normalize_for_match(entity.text, fold_diacritics=True).strip(" :*.-")
        role = sections.role_at(entity.start)
        if normalized in LAB_TERMS and _has_nearby_lab_value(raw_text, entity):
            entity.type = ENTITY_LAB_NAME
            return
        if entity.type == ENTITY_LAB_RESULT and normalized in LAB_TERMS:
            entity.type = ENTITY_LAB_NAME
            return
        if role == ROLE_LABORATORY and entity.type == ENTITY_DRUG and normalized in LAB_TERMS:
            entity.type = ENTITY_LAB_NAME
            return
        if (
            entity.type != ENTITY_DRUG
            and normalized not in LAB_TERMS
            and normalized in self.kb.rxnorm_alias_to_codes
            and _has_medication_context(raw_text, entity)
        ):
            entity.type = ENTITY_DRUG
            return
        if (
            entity.type == ENTITY_SYMPTOM
            and normalized in self.kb.icd_alias_to_codes
            and role in {ROLE_CHRONIC_DIAGNOSIS, ROLE_DIAGNOSTIC_FINDING}
        ):
            entity.type = ENTITY_DIAGNOSIS

    def _apply_global_consistency(
        self,
        entities: list[Entity],
        raw_text: str,
        sections: ClinicalSectionMap,
        audit: Counter[str],
    ) -> list[Entity]:
        groups: dict[str, list[Entity]] = defaultdict(list)
        for entity in entities:
            key = normalize_for_match(entity.text, fold_diacritics=True).strip(" :*.-")
            if key:
                groups[key].append(entity)
        for normalized, group in groups.items():
            if len({item.type for item in group}) < 2:
                continue
            target: str | None = None
            if normalized in LAB_TERMS and any(
                _has_nearby_lab_value(raw_text, item)
                or sections.role_at(item.start) == ROLE_LABORATORY
                for item in group
            ):
                target = ENTITY_LAB_NAME
            elif normalized in self.kb.rxnorm_alias_to_codes and normalized not in LAB_TERMS:
                if any(item.type == ENTITY_DRUG for item in group):
                    target = ENTITY_DRUG
            if target is None:
                audit["inconsistent_surface_unresolved"] += 1
                continue
            for entity in group:
                if entity.type == target:
                    continue
                before = entity.type
                entity.type = target
                entity.assertions = entity.assertions if target in ASSERTION_ALLOWED_TYPES else []
                entity.candidates = []
                entity.sources = sorted(set(entity.sources) | {"global_consistency"})
                audit[f"consistent_{_type_key(before)}_to_{_type_key(target)}"] += 1
        return entities


def _has_nearby_lab_value(raw_text: str, entity: Entity) -> bool:
    after = raw_text[entity.end : min(len(raw_text), entity.end + 28)]
    before = raw_text[max(0, entity.start - 12) : entity.start]
    return bool(
        re.match(r"\s*(?::|là|la)?\s*[<>]?[+-]?\d+(?:[,.]\d+)?", after, re.IGNORECASE)
        or re.search(r"(?:xét\s*nghiệm|ket\s*qua)\s*$", before, re.IGNORECASE)
    )


def _has_medication_context(raw_text: str, entity: Entity) -> bool:
    sentence_start, sentence_end = find_sentence_span(raw_text, entity.start, entity.end)
    context = normalize_for_match(
        raw_text[sentence_start:sentence_end],
        fold_diacritics=True,
    )
    return bool(
        re.search(
            r"\b(?:dung|uống|uong|tiem|truyen|thuoc|lieu|mg|mcg|ml|bid|tid|qid|po|iv)\b",
            context,
            re.IGNORECASE,
        )
    )


def _resolve_remaining_overlaps(
    entities: list[Entity], audit: Counter[str]
) -> list[Entity]:
    kept: list[Entity] = []
    for entity in sorted(entities, key=_verification_priority):
        conflict = next(
            (
                existing
                for existing in kept
                if overlap_len(entity.start, entity.end, existing.start, existing.end) > 0
                and _overlap_is_conflict(entity, existing)
            ),
            None,
        )
        if conflict is None:
            kept.append(entity)
        else:
            audit["overlap_rejected"] += 1
    return kept


def _overlap_is_conflict(left: Entity, right: Entity) -> bool:
    overlap = overlap_len(left.start, left.end, right.start, right.end)
    shorter = min(left.end - left.start, right.end - right.start)
    if left.type == right.type:
        return True
    return overlap / max(1, shorter) >= 0.5


def _verification_priority(entity: Entity) -> tuple[int, int, float, int]:
    strong = int(
        "section_lab_parser" in entity.sources
        or "drug_strength_pattern" in entity.sources
        or "rxnorm_alias_ngram" in entity.sources
        or "icd_alias_ngram" in entity.sources
    )
    return (-strong, -len(entity.text), -entity.confidence, entity.start)


def _type_key(value: str) -> str:
    mapping = {
        ENTITY_DIAGNOSIS: "diagnosis",
        ENTITY_DRUG: "drug",
        ENTITY_LAB_NAME: "lab_name",
        ENTITY_LAB_RESULT: "lab_result",
        ENTITY_SYMPTOM: "symptom",
    }
    return mapping.get(value, "unknown")
