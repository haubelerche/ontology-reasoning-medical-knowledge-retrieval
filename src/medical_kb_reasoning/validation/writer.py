"""Final JSON writer conversion logic."""

from __future__ import annotations

from medical_kb_reasoning.constants import (
    ASSERTION_ALLOWED_TYPES,
    ASSERTION_ORDER,
    TYPE_SORT_ORDER,
)
from medical_kb_reasoning.schemas import CandidateCode, Entity


def sort_assertions(assertions: list[str]) -> list[str]:
    order = {name: idx for idx, name in enumerate(ASSERTION_ORDER)}
    unique = sorted(set(assertions), key=lambda item: order.get(item, 999))
    return unique


def sort_candidate_codes(candidates: list[CandidateCode]) -> list[CandidateCode]:
    return sorted(candidates, key=lambda item: (-float(item.score), item.code))


def entity_sort_key(entity: Entity) -> tuple[int, int, int, str]:
    return (
        entity.start,
        entity.end,
        TYPE_SORT_ORDER.get(entity.type, 999),
        entity.text,
    )


def entity_to_output_item(
    entity: Entity,
    raw_text: str,
    *,
    output_position_mode: str = "end_inclusive",
) -> dict:
    entity.validate_span(raw_text)

    if output_position_mode == "end_inclusive":
        position = [entity.start, entity.end - 1]
    elif output_position_mode == "end_exclusive":
        position = [entity.start, entity.end]
    else:
        raise ValueError(f"Unsupported output position mode: {output_position_mode}")

    assertions = sort_assertions(entity.assertions) if entity.type in ASSERTION_ALLOWED_TYPES else []
    candidates = [item.code for item in sort_candidate_codes(entity.candidates)]

    return {
        "text": entity.text,
        "position": position,
        "type": entity.type,
        "assertions": assertions,
        "candidates": candidates,
    }


def entities_to_output_items(
    entities: list[Entity],
    raw_text: str,
    *,
    output_position_mode: str = "end_inclusive",
) -> list[dict]:
    return [
        entity_to_output_item(entity, raw_text, output_position_mode=output_position_mode)
        for entity in sorted(entities, key=entity_sort_key)
    ]

