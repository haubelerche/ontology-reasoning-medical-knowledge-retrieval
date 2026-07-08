"""Candidate merge and overlap resolution."""

from __future__ import annotations

from collections import defaultdict

from medical_kb_reasoning.constants import TYPE_SORT_ORDER
from medical_kb_reasoning.schemas import Entity, EntityCandidate
from medical_kb_reasoning.utils.text import iou, overlap_len


def merge_candidates(
    candidates: list[EntityCandidate],
    raw_text: str,
    *,
    overlap_iou_threshold: float = 0.50,
) -> list[Entity]:
    exact_groups: dict[tuple[int, int, str, str], list[EntityCandidate]] = defaultdict(list)
    for candidate in candidates:
        candidate.validate_span(raw_text)
        exact_groups[(candidate.start, candidate.end, candidate.type, candidate.text)].append(candidate)

    entities = [_merge_exact(group) for group in exact_groups.values()]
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
                if iou(entity.start, entity.end, existing.start, existing.end) >= threshold:
                    conflict = True
                    break
            elif _serious_cross_type_overlap(entity, existing):
                conflict = True
                break
        if not conflict:
            kept.append(entity)
    return kept


def _priority_key(entity: Entity) -> tuple[float, int, int]:
    length = entity.end - entity.start
    return (-entity.confidence, -length, TYPE_SORT_ORDER.get(entity.type, 999))


def _serious_cross_type_overlap(left: Entity, right: Entity) -> bool:
    overlap = overlap_len(left.start, left.end, right.start, right.end)
    if overlap == 0:
        return False
    shorter = min(left.end - left.start, right.end - right.start)
    return overlap / max(1, shorter) >= 0.80

