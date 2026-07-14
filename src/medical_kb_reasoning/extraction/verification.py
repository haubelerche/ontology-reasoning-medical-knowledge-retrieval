"""Entity-first verification and record-level consistency constraints.

Rules in this module are deliberately evidence based: they either reject a
non-clinical proposal or correct a type when a stronger KB/structural signal is
available.  They are the deterministic fallback for a future trained span
verifier and expose the same audit boundary.
"""

from __future__ import annotations

from bisect import bisect_right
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
from medical_kb_reasoning.extraction.boundary_variants import generate_boundary_variants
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

NON_CLINICAL_DESCRIPTOR_RE = re.compile(
    r"^(?:hom\s+(?:nay|qua|kia)|(?:benh|nguoi)\s+nhan\s+tinh|"
    r"tinh\s+trang\s+luc\s+vao(?:\s+vien)?|tien\s+su|"
    r"dieu\s+tri\s+tai\s+benh\s+vien|kham\s+thay|"
    r"(?:mat|that)\s+(?:viec|nghiep)(?:\s+lam)?)$"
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
        self.proposal_only_sources = {
            str(value) for value in settings.get("proposal_only_sources", ())
        }
        boundary = settings.get("boundary_variants", {})
        self.boundary_variants_enabled = bool(
            boundary.get("enabled", False) if isinstance(boundary, dict) else boundary
        )
        if self.boundary_variants_enabled and not self.learned.enabled:
            raise RuntimeError("Boundary variants require a configured learned verifier")

    def apply(
        self,
        entities: list[Entity],
        raw_text: str,
        sections: ClinicalSectionMap,
    ) -> tuple[list[Entity], dict[str, int]]:
        if not self.enabled:
            return entities, {}
        audit: Counter[str] = Counter()
        if self.boundary_variants_enabled:
            variants = [
                variant
                for entity in entities
                for variant in generate_boundary_variants(entity, raw_text)
            ]
            entities = [*entities, *variants]
            audit["boundary_variants_generated"] += len(variants)
        learned_predictions = self.learned.predict_many(
            entities,
            raw_text,
            [sections.role_at(entity.start) for entity in entities],
        )
        verified: list[Entity] = []
        for entity, learned in zip(entities, learned_predictions, strict=True):
            entity.validate_span(raw_text)
            requires_learned_acceptance = bool(
                "boundary_variant" in entity.sources
                or (
                    self.proposal_only_sources
                    and set(entity.sources).issubset(self.proposal_only_sources)
                )
            )
            if learned is None and requires_learned_acceptance:
                audit["proposal_only_rejected_low_confidence"] += 1
                continue
            if learned is not None:
                label, confidence = learned
                entity.evidence["learned_verifier"] = {
                    "label": label,
                    "confidence": confidence,
                }
                if label == REJECT_LABEL:
                    audit["learned_rejected"] += 1
                    continue
                entity.confidence = max(entity.confidence, confidence)
                entity.evidence.setdefault("verification_decisions", []).append(
                    {
                        "stage": "learned_span_selector",
                        "before": {
                            "text": entity.text,
                            "position": [entity.start, entity.end],
                            "type": entity.type,
                        },
                        "label": label,
                        "confidence": confidence,
                        "sources": list(entity.sources),
                    }
                )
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
        if entity.type == ENTITY_SYMPTOM and NON_CLINICAL_DESCRIPTOR_RE.fullmatch(normalized):
            return True
        if entity.type == ENTITY_DIAGNOSIS:
            if any(normalized.startswith(prefix) for prefix in PROCEDURE_PREFIXES):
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
    """Select the maximum-evidence non-overlapping entity set.

    This weighted interval schedule avoids the former length-first greedy rule,
    which systematically retained over-wide LLM spans over atomic concepts.
    """

    if len(entities) < 2:
        return entities
    ordered = sorted(entities, key=lambda item: (item.end, item.start, item.type))
    ends = [item.end for item in ordered]
    previous = [bisect_right(ends, item.start, hi=index) - 1 for index, item in enumerate(ordered)]
    scores: list[float] = [0.0]
    selections: list[tuple[int, ...]] = [()]
    for index, entity in enumerate(ordered):
        compatible = previous[index] + 1
        include_score = scores[compatible] + _verification_weight(entity)
        include_selection = selections[compatible] + (index,)
        exclude_score = scores[-1]
        exclude_selection = selections[-1]
        if include_score > exclude_score + 1e-9 or (
            abs(include_score - exclude_score) <= 1e-9
            and _selection_key(include_selection, ordered) < _selection_key(exclude_selection, ordered)
        ):
            scores.append(include_score)
            selections.append(include_selection)
        else:
            scores.append(exclude_score)
            selections.append(exclude_selection)
    selected = set(selections[-1])
    kept = [entity for index, entity in enumerate(ordered) if index in selected]
    audit["overlap_rejected"] += len(ordered) - len(kept)
    return kept


def _overlap_is_conflict(left: Entity, right: Entity) -> bool:
    overlap = overlap_len(left.start, left.end, right.start, right.end)
    shorter = min(left.end - left.start, right.end - right.start)
    if left.type == right.type:
        return True
    return overlap / max(1, shorter) >= 0.5


def _verification_weight(entity: Entity) -> float:
    strong = int(
        "section_lab_parser" in entity.sources
        or "drug_strength_pattern" in entity.sources
        or "rxnorm_alias_ngram" in entity.sources
        or "icd_alias_ngram" in entity.sources
        or "phobert_bio" in entity.sources
    )
    source_support = min(3, len(set(entity.sources)))
    structural = 0.0
    normalized = normalize_for_match(entity.text, fold_diacritics=True)
    if entity.type == ENTITY_DRUG:
        if re.match(r"^(?:bid|tid|qid|qd|po|iv|im|sc|mg|mcg|ml)\b", normalized):
            structural -= 2.0
        elif re.search(r"[a-z]{3,}", normalized) and re.search(
            r"\b(?:mg|mcg|g|ml|bid|tid|qid|qd|po|iv|im|sc)\b", normalized
        ):
            structural += 1.5
    # A tiny length penalty breaks length-only ties without discarding complete formulations.
    return (
        4.0 * strong
        + 1.5 * source_support
        + 3.0 * entity.confidence
        + structural
        - 0.002 * len(entity.text)
    )


def _selection_key(selection: tuple[int, ...], entities: list[Entity]) -> tuple:
    return tuple((entities[index].start, entities[index].end, entities[index].type) for index in selection)


def _type_key(value: str) -> str:
    mapping = {
        ENTITY_DIAGNOSIS: "diagnosis",
        ENTITY_DRUG: "drug",
        ENTITY_LAB_NAME: "lab_name",
        ENTITY_LAB_RESULT: "lab_result",
        ENTITY_SYMPTOM: "symptom",
    }
    return mapping.get(value, "unknown")
