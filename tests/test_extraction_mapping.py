from __future__ import annotations

from medical_kb_reasoning.assertion import AssertionRuleEngine
from medical_kb_reasoning.constants import (
    ASSERTION_HISTORICAL,
    ASSERTION_NEGATED,
    ENTITY_DIAGNOSIS,
    ENTITY_DRUG,
    ENTITY_LAB_NAME,
    ENTITY_LAB_RESULT,
)
from medical_kb_reasoning.extraction import BaselineExtractor, merge_candidates
from medical_kb_reasoning.normalization.kb import ICDConcept, KnowledgeBase, RxNormConcept
from medical_kb_reasoning.normalization.mappers import BaselineMapper
from medical_kb_reasoning.schemas import Record


def mini_kb() -> KnowledgeBase:
    kb = KnowledgeBase(
        icd={
            "K21.9": ICDConcept(
                code="K21.9",
                canonical_name="bệnh trào ngược dạ dày - thực quản",
                aliases=["trào ngược dạ dày thực quản"],
                parent_code="K21",
                chapter="K",
            )
        },
        rxnorm={
            "360047": RxNormConcept(
                rxcui="360047",
                name="Chlorpheniramine 0.4 MG/ML",
                aliases=["Chlorpheniramine"],
                ingredient="Chlorpheniramine",
                strength="0.4 mg/ml",
                tty="SCD",
            )
        },
    )
    kb.icd_alias_to_codes = {"bệnh trào ngược dạ dày - thực quản": {"K21.9"}}
    kb.rxnorm_alias_to_codes = {"chlorpheniramine": {"360047"}}
    return kb


def test_lab_parser_splits_name_and_result() -> None:
    text = "WBC:14,43; NEUT% (Tỷ lệ % bạch cầu trung tính):76,4;"
    extractor = BaselineExtractor(KnowledgeBase(), {})
    candidates = extractor.extract(Record("1", text, path=None))  # type: ignore[arg-type]

    assert any(item.type == ENTITY_LAB_NAME and item.text == "WBC" for item in candidates)
    assert any(item.type == ENTITY_LAB_RESULT and item.text == "14,43" for item in candidates)


def test_drug_parser_extracts_strength_span() -> None:
    text = "Đã dùng Chlorpheniramine 0.4 MG/ML."
    extractor = BaselineExtractor(KnowledgeBase(), {})
    candidates = extractor.extract(Record("1", text, path=None))  # type: ignore[arg-type]

    assert any(item.type == ENTITY_DRUG and item.text == "Chlorpheniramine 0.4 MG/ML" for item in candidates)


def test_mapping_uses_kb_only_for_diagnosis_and_drug() -> None:
    text = "Chẩn đoán bệnh trào ngược dạ dày - thực quản. Đã dùng Chlorpheniramine 0.4 MG/ML."
    kb = mini_kb()
    extractor = BaselineExtractor(kb, {})
    entities = merge_candidates(extractor.extract(Record("1", text, path=None)), text)  # type: ignore[arg-type]
    BaselineMapper(kb, {"normalization": {"icd_top_k": 3, "rxnorm_exact_top_k": 1}}).map_entities(entities)

    dx = next(item for item in entities if item.type == ENTITY_DIAGNOSIS)
    drug = next(item for item in entities if item.type == ENTITY_DRUG)

    assert [item.code for item in dx.candidates] == ["K21.9"]
    assert [item.code for item in drug.candidates] == ["360047"]


def test_assertion_scope_stops_at_contrast_cue() -> None:
    text = "Bệnh nhân không ho, còn tức ngực."
    extractor = BaselineExtractor(KnowledgeBase(), {})
    entities = merge_candidates(extractor.extract(Record("1", text, path=None)), text)  # type: ignore[arg-type]
    AssertionRuleEngine().apply(entities, text)

    ho = next(item for item in entities if item.text == "ho")
    tuc_nguc = next(item for item in entities if item.text == "tức ngực")

    assert ASSERTION_NEGATED in ho.assertions
    assert ASSERTION_NEGATED not in tuc_nguc.assertions


def test_historical_drug_assertion() -> None:
    text = "Bệnh nhân đã dùng Chlorpheniramine 0.4 MG/ML."
    extractor = BaselineExtractor(KnowledgeBase(), {})
    entities = merge_candidates(extractor.extract(Record("1", text, path=None)), text)  # type: ignore[arg-type]
    AssertionRuleEngine().apply(entities, text)
    drug = next(item for item in entities if item.type == ENTITY_DRUG)

    assert ASSERTION_HISTORICAL in drug.assertions

