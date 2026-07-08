from __future__ import annotations

import pytest

from medical_kb_reasoning.constants import ENTITY_DIAGNOSIS, ENTITY_SYMPTOM
from medical_kb_reasoning.schemas import CandidateCode, Entity
from medical_kb_reasoning.validation import ValidationError, entity_to_output_item, validate_output_items


def test_writer_converts_internal_exclusive_to_output_inclusive() -> None:
    raw = "Bệnh nhân ho."
    start = raw.index("ho")
    entity = Entity(text="ho", start=start, end=start + 2, type=ENTITY_SYMPTOM)

    item = entity_to_output_item(entity, raw)

    assert item["position"] == [start, start + 1]
    validate_output_items(raw, [item])


def test_validator_rejects_extra_field_and_wrong_offset() -> None:
    raw = "Bệnh nhân ho."
    item = {
        "text": "ho",
        "position": [0, 1],
        "type": ENTITY_SYMPTOM,
        "assertions": [],
        "candidates": [],
        "debug": {},
    }

    with pytest.raises(ValidationError):
        validate_output_items(raw, [item])


def test_validator_rejects_wrong_candidate_kb() -> None:
    raw = "Chẩn đoán bệnh A."
    start = raw.index("bệnh A")
    item = {
        "text": "bệnh A",
        "position": [start, start + len("bệnh A") - 1],
        "type": ENTITY_DIAGNOSIS,
        "assertions": [],
        "candidates": ["BAD"],
    }

    with pytest.raises(ValidationError):
        validate_output_items(raw, [item], icd_codes={"A00"})


def test_validator_rejects_duplicate_entity_item() -> None:
    raw = "Bệnh nhân ho."
    start = raw.index("ho")
    item = {
        "text": "ho",
        "position": [start, start + len("ho") - 1],
        "type": ENTITY_SYMPTOM,
        "assertions": [],
        "candidates": [],
    }

    with pytest.raises(ValidationError):
        validate_output_items(raw, [item, dict(item)])


def test_candidate_order_is_score_desc_then_code_asc() -> None:
    raw = "Chẩn đoán bệnh A."
    start = raw.index("bệnh A")
    entity = Entity(
        text="bệnh A",
        start=start,
        end=start + len("bệnh A"),
        type=ENTITY_DIAGNOSIS,
        candidates=[
            CandidateCode(code="B02", score=0.8),
            CandidateCode(code="A01", score=0.9),
            CandidateCode(code="A00", score=0.9),
        ],
    )

    item = entity_to_output_item(entity, raw)

    assert item["candidates"] == ["A00", "A01", "B02"]
