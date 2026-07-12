from __future__ import annotations

from medical_kb_reasoning.constants import ENTITY_DIAGNOSIS, ENTITY_DRUG
from medical_kb_reasoning.extraction.boundary_variants import generate_boundary_variants
from medical_kb_reasoning.schemas import Entity


def _entity(raw_text: str, text: str, entity_type: str) -> Entity:
    start = raw_text.index(text)
    return Entity(
        text=text,
        start=start,
        end=start + len(text),
        type=entity_type,
        confidence=0.5,
        sources=["phobert_bio"],
    )


def test_boundary_variant_trims_presentation_cue() -> None:
    raw_text = "Chẩn đoán: viêm phổi"
    entity = _entity(raw_text, raw_text, ENTITY_DIAGNOSIS)

    variants = generate_boundary_variants(entity, raw_text)

    assert any(item.text == "viêm phổi" for item in variants)
    assert all(item.evidence.get("boundary_variant_of") for item in variants)


def test_boundary_variant_expands_adjacent_drug_sig() -> None:
    raw_text = "Dùng aspirin 100 mg/ngày."
    entity = _entity(raw_text, "aspirin", ENTITY_DRUG)

    variants = generate_boundary_variants(entity, raw_text)

    assert any(item.text.startswith("aspirin 100 mg/ngày") for item in variants)
