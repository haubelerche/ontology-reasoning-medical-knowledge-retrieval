from __future__ import annotations

from medical_kb_reasoning.assertion import AssertionRuleEngine
from medical_kb_reasoning.constants import (
    ENTITY_DIAGNOSIS,
    ENTITY_DRUG,
    ENTITY_LAB_NAME,
    ENTITY_LAB_RESULT,
    ENTITY_SYMPTOM,
)
from medical_kb_reasoning.extraction import (
    ClinicalSectionParser,
    cleanup_entity_boundaries,
    reconcile_entity_types,
    suppress_nonclinical_entities,
)
from medical_kb_reasoning.normalization.kb import ICDConcept, KnowledgeBase
from medical_kb_reasoning.schemas import Entity
from medical_kb_reasoning.utils.text import normalize_for_match


def _entity(text: str, raw_text: str, entity_type: str, occurrence: int = 0) -> Entity:
    start = -1
    cursor = 0
    for _ in range(occurrence + 1):
        start = raw_text.index(text, cursor)
        cursor = start + len(text)
    return Entity(
        text=text,
        start=start,
        end=start + len(text),
        type=entity_type,
        confidence=0.9,
        sources=["test"],
    )


def test_boundary_cleanup_trims_markdown_and_updates_exact_span() -> None:
    raw_text = "- **khó thở:**\n"
    entity = _entity("khó thở:**", raw_text, ENTITY_SYMPTOM)

    entities, audit = cleanup_entity_boundaries([entity], raw_text)

    assert audit == {"boundary_trimmed": 1}
    assert entities[0].text == "khó thở"
    assert raw_text[entities[0].start : entities[0].end] == "khó thở"


def test_suppression_removes_metadata_but_keeps_clinical_phrase() -> None:
    raw_text = "Hôm qua\nVị trí: Ngực\nThời gian: 30 giây\nđau ngực trái"
    entities = [
        _entity("Hôm qua", raw_text, ENTITY_SYMPTOM),
        _entity("Vị trí: Ngực", raw_text, ENTITY_SYMPTOM),
        _entity("Thời gian: 30 giây", raw_text, ENTITY_SYMPTOM),
        _entity("đau ngực trái", raw_text, ENTITY_SYMPTOM),
    ]

    kept, audit = suppress_nonclinical_entities(entities, raw_text)

    assert [entity.text for entity in kept] == ["đau ngực trái"]
    assert sum(audit.values()) == 3


def test_suppression_trims_metadata_label_when_value_is_clinical() -> None:
    raw_text = "Vị trí: đau hố chậu\nMức độ nghiêm trọng: đau tăng dần"
    entities = [
        _entity("Vị trí: đau hố chậu", raw_text, ENTITY_SYMPTOM),
        _entity("Mức độ nghiêm trọng: đau tăng dần", raw_text, ENTITY_SYMPTOM),
    ]

    kept, audit = suppress_nonclinical_entities(entities, raw_text)

    assert [entity.text for entity in kept] == ["đau hố chậu", "đau tăng dần"]
    assert audit == {"metadata_value_trimmed": 2}
    assert all(raw_text[entity.start : entity.end] == entity.text for entity in kept)


def test_suppression_removes_generic_diagnosis() -> None:
    raw_text = "Tiền sử bệnh"
    kept, audit = suppress_nonclinical_entities(
        [_entity("bệnh", raw_text, ENTITY_DIAGNOSIS)],
        raw_text,
    )

    assert kept == []
    assert audit == {"suppressed_generic_diagnosis": 1}


def test_diagnostic_finding_retypes_verified_disease() -> None:
    raw_text = "Các phát hiện chẩn đoán khác\n- Viêm phổi bệnh viện"
    mention = "Viêm phổi bệnh viện"
    normalized = normalize_for_match(mention, fold_diacritics=True)
    kb = KnowledgeBase(
        icd={"J18.9": ICDConcept(code="J18.9", canonical_name=mention)},
        icd_alias_to_codes={normalized: {"J18.9"}},
    )
    sections = ClinicalSectionParser().parse(raw_text)

    entities, audit = reconcile_entity_types(
        [_entity(mention, raw_text, ENTITY_SYMPTOM)],
        raw_text,
        kb,
        sections,
    )

    assert entities[0].type == ENTITY_DIAGNOSIS
    assert audit["symptom_to_diagnosis"] == 1


def test_compound_diagnosis_splits_only_when_both_sides_are_verified() -> None:
    raw_text = "viêm tủy xương và bàng quang thần kinh"
    aliases = {
        normalize_for_match("viêm tủy xương", fold_diacritics=True): {"M86"},
        normalize_for_match("bàng quang thần kinh", fold_diacritics=True): {"N31.9"},
    }
    kb = KnowledgeBase(
        icd={
            "M86": ICDConcept(code="M86", canonical_name="viêm tủy xương"),
            "N31.9": ICDConcept(code="N31.9", canonical_name="bàng quang thần kinh"),
        },
        icd_alias_to_codes=aliases,
    )

    entities, audit = reconcile_entity_types(
        [_entity(raw_text, raw_text, ENTITY_DIAGNOSIS)],
        raw_text,
        kb,
    )

    assert [(entity.text, entity.type) for entity in entities] == [
        ("viêm tủy xương", ENTITY_DIAGNOSIS),
        ("bàng quang thần kinh", ENTITY_DIAGNOSIS),
    ]
    assert audit["compound_diagnosis_split"] == 1


def test_lab_name_and_numeric_value_are_split() -> None:
    raw_text = "troponin 0.01"
    entities, audit = reconcile_entity_types(
        [_entity(raw_text, raw_text, ENTITY_LAB_RESULT)],
        raw_text,
        KnowledgeBase(),
    )

    assert [(entity.text, entity.type) for entity in entities] == [
        ("troponin", ENTITY_LAB_NAME),
        ("0.01", ENTITY_LAB_RESULT),
    ]
    assert audit["lab_name_value_split"] == 1


def test_drug_intolerance_is_not_negated() -> None:
    raw_text = "Bệnh nhân không dung nạp amoxicillin do tiêu chảy."
    entity = _entity("amoxicillin", raw_text, ENTITY_DRUG)

    AssertionRuleEngine().apply([entity], raw_text)

    assert entity.assertions == []


def test_family_history_does_not_imply_patient_history() -> None:
    raw_text = "Tiền sử gia đình\nMẹ từng bị tăng huyết áp."
    entity = _entity("tăng huyết áp", raw_text, ENTITY_DIAGNOSIS)

    AssertionRuleEngine().apply([entity], raw_text)

    assert entity.assertions == ["isFamily"]
