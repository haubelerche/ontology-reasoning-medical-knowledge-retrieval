"""Internal relation graph construction."""

from __future__ import annotations

from medical_kb_reasoning.constants import (
    ENTITY_LAB_NAME,
    ENTITY_LAB_RESULT,
    REL_HAS_ASSERTION,
    REL_HAS_RESULT,
    REL_MAPPED_TO,
)
from medical_kb_reasoning.schemas import Entity, InternalRelation
from medical_kb_reasoning.utils.text import find_sentence_span


def entity_id(entity: Entity) -> str:
    return f"{entity.type}:{entity.start}:{entity.end}"


def build_relation_graph(entities: list[Entity], raw_text: str) -> list[InternalRelation]:
    relations: list[InternalRelation] = []
    relations.extend(_assertion_relations(entities))
    relations.extend(_mapping_relations(entities))
    relations.extend(_lab_result_relations(entities, raw_text))
    return relations


def _assertion_relations(entities: list[Entity]) -> list[InternalRelation]:
    relations = []
    for entity in entities:
        for assertion in entity.assertions:
            relations.append(
                InternalRelation(
                    head_id=entity_id(entity),
                    tail_id=f"ASSERTION:{assertion}",
                    type=REL_HAS_ASSERTION,
                    confidence=1.0,
                    evidence={"assertion": assertion},
                )
            )
    return relations


def _mapping_relations(entities: list[Entity]) -> list[InternalRelation]:
    relations = []
    for entity in entities:
        for candidate in entity.candidates:
            relations.append(
                InternalRelation(
                    head_id=entity_id(entity),
                    tail_id=f"CODE:{candidate.code}",
                    type=REL_MAPPED_TO,
                    confidence=candidate.score,
                    evidence={"source": candidate.source},
                )
            )
    return relations


def _lab_result_relations(entities: list[Entity], raw_text: str) -> list[InternalRelation]:
    labs = [entity for entity in entities if entity.type == ENTITY_LAB_NAME]
    results = [entity for entity in entities if entity.type == ENTITY_LAB_RESULT]
    relations: list[InternalRelation] = []
    used_results: set[str] = set()
    for lab in labs:
        lab_sentence = find_sentence_span(raw_text, lab.start, lab.end)
        candidates = [
            result
            for result in results
            if result.start >= lab.end
            and entity_id(result) not in used_results
            and find_sentence_span(raw_text, result.start, result.end) == lab_sentence
            and result.start - lab.end <= 80
        ]
        if not candidates:
            continue
        result = min(candidates, key=lambda item: item.start)
        used_results.add(entity_id(result))
        relations.append(
            InternalRelation(
                head_id=entity_id(lab),
                tail_id=entity_id(result),
                type=REL_HAS_RESULT,
                confidence=0.95,
                evidence={"distance": result.start - lab.end},
            )
        )
    return relations

