"""Candidate merge and overlap resolution."""

from __future__ import annotations

from collections import defaultdict
import re

from medical_kb_reasoning.constants import (
    ENTITY_DIAGNOSIS,
    ENTITY_DRUG,
    ENTITY_LAB_NAME,
    ENTITY_LAB_RESULT,
    ENTITY_SYMPTOM,
    TYPE_SORT_ORDER,
)
from medical_kb_reasoning.schemas import Entity, EntityCandidate
from medical_kb_reasoning.extraction.sections import ROLE_NARRATIVE, section_compatible
from medical_kb_reasoning.utils.text import iou, overlap_len


def merge_candidates(
    candidates: list[EntityCandidate],
    raw_text: str,
    *,
    overlap_iou_threshold: float = 0.50,
    resolve_overlaps: bool = True,
) -> list[Entity]:
    exact_groups: dict[tuple[int, int, str, str], list[EntityCandidate]] = defaultdict(list)
    for candidate in candidates:
        candidate.validate_span(raw_text)
        exact_groups[(candidate.start, candidate.end, candidate.type, candidate.text)].append(candidate)

    entities = [_merge_exact(group) for group in exact_groups.values()]
    if resolve_overlaps:
        entities = _resolve_overlaps(entities, overlap_iou_threshold)
    return sorted(entities, key=lambda item: (item.start, item.end, TYPE_SORT_ORDER.get(item.type, 999)))


def _merge_exact(group: list[EntityCandidate]) -> Entity:
    best = max(group, key=lambda item: item.confidence)
    entity = Entity.from_candidate(best)
    entity.sources = sorted({candidate.source for candidate in group})
    entity.confidence = max(candidate.confidence for candidate in group)
    entity.evidence = {"candidates": [candidate.evidence for candidate in group]}
    return entity


def _resolve_overlaps(entities: list[Entity], threshold: float) -> list[Entity]:
    kept: list[Entity] = []
    for entity in sorted(entities, key=_priority_key):
        conflict = False
        for existing in kept:
            if overlap_len(entity.start, entity.end, existing.start, existing.end) == 0:
                continue
            if entity.type == existing.type:
                if _same_type_conflict(entity, existing, threshold):
                    conflict = True
                    break
            elif _serious_cross_type_overlap(entity, existing):
                conflict = True
                break
        if not conflict:
            kept.append(entity)
    return kept


def _priority_key(entity: Entity) -> tuple[int, int, int, float, int, int]:
    length = entity.end - entity.start
    return (
        -int(section_compatible(_section_role(entity), entity.type)),
        -_span_completeness(entity),
        -_source_priority(entity),
        -entity.confidence,
        -length,
        TYPE_SORT_ORDER.get(entity.type, 999),
    )


def _span_completeness(entity: Entity) -> int:
    length = entity.end - entity.start
    token_count = len(entity.text.split())
    if entity.type == ENTITY_SYMPTOM:
        normalized = entity.text.lower()
        if "," in normalized or ";" in normalized or re.search(
            r"\b(?:và|hay|hoặc)\b", normalized
        ):
            return -length
        return length if token_count <= 10 else -length
    if entity.type == ENTITY_DIAGNOSIS:
        return length if token_count <= 16 else -length
    return 0


def _same_type_conflict(left: Entity, right: Entity, threshold: float) -> bool:
    containment = (
        left.start <= right.start and right.end <= left.end
    ) or (
        right.start <= left.start and left.end <= right.end
    )
    return containment or iou(left.start, left.end, right.start, right.end) >= threshold


def _source_priority(entity: Entity) -> int:
    sources = set(entity.sources)
    priorities = {
        ENTITY_DRUG: {
            "drug_line_parser": 60,
            "drug_strength_pattern": 60,
            "llm_extractor": 55,
            "rxnorm_alias_ngram": 30,
        },
        ENTITY_DIAGNOSIS: {
            "llm_extractor": 60,
            "icd_alias_ngram": 45,
            "diagnosis_cue": 40,
        },
        ENTITY_SYMPTOM: {
            "section_symptom_parser": 70,
            "narrative_symptom_parser": 65,
            "llm_extractor": 60,
            "symptom_dictionary": 40,
        },
        ENTITY_LAB_NAME: {
            "section_lab_parser": 70,
            "lab_parser": 60,
            "llm_extractor": 45,
        },
        ENTITY_LAB_RESULT: {
            "section_lab_parser": 70,
            "lab_parser": 60,
            "llm_extractor": 45,
        },
    }
    return max((priorities.get(entity.type, {}).get(source, 10) for source in sources), default=10)


def _section_role(entity: Entity) -> str:
    for evidence in entity.evidence.get("candidates", []):
        if isinstance(evidence, dict) and evidence.get("section_role"):
            return str(evidence["section_role"])
    return ROLE_NARRATIVE


def _serious_cross_type_overlap(left: Entity, right: Entity) -> bool:
    overlap = overlap_len(left.start, left.end, right.start, right.end)
    if overlap == 0:
        return False
    shorter = min(left.end - left.start, right.end - right.start)
    return overlap / max(1, shorter) >= 0.80
