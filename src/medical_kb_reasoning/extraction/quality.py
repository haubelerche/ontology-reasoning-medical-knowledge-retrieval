"""Single ordered quality pipeline for merged entity proposals."""

from __future__ import annotations

from collections import Counter

from medical_kb_reasoning.extraction.refine import (
    cleanup_entity_boundaries,
    reconcile_entity_types,
    refine_entities,
    suppress_nonclinical_entities,
)
from medical_kb_reasoning.extraction.sections import ClinicalSectionMap
from medical_kb_reasoning.extraction.verification import EntityVerifier
from medical_kb_reasoning.normalization.kb import KnowledgeBase
from medical_kb_reasoning.schemas import Entity


def apply_entity_quality_pipeline(
    entities: list[Entity],
    raw_text: str,
    kb: KnowledgeBase,
    sections: ClinicalSectionMap,
    verifier: EntityVerifier,
) -> tuple[list[Entity], dict[str, int]]:
    """Run every mutating entity-quality stage exactly once and in a fixed order."""

    audit: Counter[str] = Counter()
    stages = (
        ("boundary", lambda values: cleanup_entity_boundaries(values, raw_text)),
        ("suppression", lambda values: suppress_nonclinical_entities(values, raw_text)),
        ("type", lambda values: reconcile_entity_types(values, raw_text, kb, sections)),
        ("context", lambda values: refine_entities(values, raw_text, kb, sections)),
        ("verification", lambda values: verifier.apply(values, raw_text, sections)),
    )
    current = entities
    for stage, operation in stages:
        current, values = operation(current)
        audit.update({f"{stage}/{key}": value for key, value in values.items()})
    return current, dict(audit)
