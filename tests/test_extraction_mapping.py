from __future__ import annotations

from medical_kb_reasoning.assertion import AssertionRuleEngine
from medical_kb_reasoning.constants import (
    ASSERTION_FAMILY,
    ASSERTION_HISTORICAL,
    ASSERTION_NEGATED,
    ENTITY_DIAGNOSIS,
    ENTITY_DRUG,
    ENTITY_LAB_NAME,
    ENTITY_LAB_RESULT,
)
from medical_kb_reasoning.extraction import BaselineExtractor, merge_candidates
from medical_kb_reasoning.normalization.kb import ICDConcept, KnowledgeBase, RxNormConcept
from medical_kb_reasoning.normalization.lexical import IndexHit
from medical_kb_reasoning.normalization.mappers import BaselineMapper, _rx_structure_score
from medical_kb_reasoning.normalization.medications import MedicationMention
from medical_kb_reasoning.schemas import EntityCandidate, Record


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


def test_combination_medication_conjunction_avoids_single_ingredient_penalty() -> None:
    concept = RxNormConcept(
        rxcui="1",
        name="amoxicillin / clavulanate",
        ingredient="amoxicillin/clavulanate",
    )
    combination = MedicationMention(
        raw="amoxicillin va clavulanate",
        name="amoxicillin va clavulanate",
        strength=None,
        lower_strength=None,
        has_range=False,
        formulation=(),
        sig=(),
        has_brand_cue=False,
    )
    single = MedicationMention(
        raw="amoxicillin",
        name="amoxicillin",
        strength=None,
        lower_strength=None,
        has_range=False,
        formulation=(),
        sig=(),
        has_brand_cue=False,
    )

    assert _rx_structure_score(combination, concept) == 0.0
    assert _rx_structure_score(single, concept) == -0.18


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


def test_exact_alias_ngram_preserves_raw_offsets() -> None:
    text = "Kết luận: bệnh trào ngược dạ dày - thực quản."
    kb = mini_kb()
    extractor = BaselineExtractor(kb, {"entity_extraction": {"max_alias_tokens": 8}})

    candidates = extractor.extract(Record("1", text, path=None))  # type: ignore[arg-type]
    exact = next(item for item in candidates if item.source == "icd_alias_ngram")

    assert text[exact.start : exact.end] == exact.text
    assert exact.text == "bệnh trào ngược dạ dày - thực quản"


def test_generic_short_alias_is_not_extracted() -> None:
    kb = KnowledgeBase(rxnorm={"1": RxNormConcept(rxcui="1", name="oral")})
    kb.rxnorm_alias_to_codes = {"oral": {"1"}}

    candidates = BaselineExtractor(kb, {}).extract(
        Record("1", "Đường oral được ghi trong hồ sơ.", path=None)  # type: ignore[arg-type]
    )

    assert not any(item.source == "rxnorm_alias_ngram" for item in candidates)


def test_exact_alias_outranks_fts_candidate() -> None:
    kb = mini_kb()
    kb.icd["I10"] = ICDConcept(code="I10", canonical_name="tăng huyết áp")

    class FakeSearcher:
        def search(self, system: str, query: str, top_k: int) -> list[IndexHit]:
            return [
                IndexHit(
                    concept_id="I10",
                    alias="tăng huyết áp",
                    source="manual_vi_seed",
                    confidence=0.9,
                    priority=90,
                    bm25_rank=-5.0,
                )
            ]

    entity_text = "bệnh trào ngược dạ dày - thực quản"
    extractor = BaselineExtractor(kb, {})
    entities = merge_candidates(
        extractor.extract(Record("1", entity_text, path=None)),  # type: ignore[arg-type]
        entity_text,
    )
    mapper = BaselineMapper(
        kb,
        {"normalization": {"use_bm25": True, "icd_top_k": 3}},
        searcher=FakeSearcher(),  # type: ignore[arg-type]
    )
    mapper.map_entities(entities)

    diagnosis = next(item for item in entities if item.type == ENTITY_DIAGNOSIS)
    assert diagnosis.candidates[0].code == "K21.9"
    assert diagnosis.candidates[0].source == "exact_alias"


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


def test_short_symptom_requires_word_boundaries() -> None:
    text = "Hôm nay không cho thuốc, bệnh nhân ho."
    entities = merge_candidates(
        BaselineExtractor(KnowledgeBase(), {}).extract(Record("1", text, path=None)),  # type: ignore[arg-type]
        text,
    )

    ho_entities = [item for item in entities if item.text.lower() == "ho"]
    assert len(ho_entities) == 1
    assert text[ho_entities[0].start : ho_entities[0].end] == "ho"


def test_containment_prefers_complete_drug_and_symptom_spans() -> None:
    text = "Đã dùng Chlorpheniramine 0.4 MG/ML. Bệnh nhân ho đờm xanh."
    kb = mini_kb()
    entities = merge_candidates(
        BaselineExtractor(kb, {}).extract(Record("1", text, path=None)),  # type: ignore[arg-type]
        text,
    )

    drug_texts = [item.text for item in entities if item.type == ENTITY_DRUG]
    symptom_texts = [item.text for item in entities if item.type == "TRIỆU_CHỨNG"]
    assert drug_texts == ["Chlorpheniramine 0.4 MG/ML"]
    assert symptom_texts == ["ho đờm xanh"]


def test_section_compatible_llm_full_span_beats_short_dictionary_span() -> None:
    text = "Triệu chứng hiện tại\n- khó thở khi gắng sức nhẹ"
    full = "khó thở khi gắng sức nhẹ"
    short = "khó thở"
    start = text.index(short)
    candidates = [
        EntityCandidate(
            text=short,
            start=start,
            end=start + len(short),
            type="TRIỆU_CHỨNG",
            confidence=0.95,
            source="symptom_dictionary",
            evidence={"section_role": "current_symptom"},
        ),
        EntityCandidate(
            text=full,
            start=start,
            end=start + len(full),
            type="TRIỆU_CHỨNG",
            confidence=0.84,
            source="llm_extractor",
            evidence={"section_role": "current_symptom"},
        ),
    ]

    entities = merge_candidates(candidates, text)

    assert [entity.text for entity in entities] == [full]


def test_family_assertion_uses_subject_relation_not_substrings() -> None:
    texts = [
        "Chẩn đoán viêm dạ dày không xác định.",
        "Gia đình đưa bệnh nhân vào viện vì đau bụng.",
    ]
    for text in texts:
        entities = merge_candidates(
            BaselineExtractor(KnowledgeBase(), {}).extract(Record("1", text, path=None)),  # type: ignore[arg-type]
            text,
        )
        AssertionRuleEngine().apply(entities, text)
        assert all(ASSERTION_FAMILY not in item.assertions for item in entities)


def test_prior_medication_section_sets_historical() -> None:
    text = "Thuốc trước khi nhập viện\n- Chlorpheniramine 0.4 MG/ML"
    entities = merge_candidates(
        BaselineExtractor(KnowledgeBase(), {}).extract(Record("1", text, path=None)),  # type: ignore[arg-type]
        text,
    )
    AssertionRuleEngine().apply(entities, text)
    drug = next(item for item in entities if item.type == ENTITY_DRUG)

    assert ASSERTION_HISTORICAL in drug.assertions


def test_current_history_does_not_inherit_history_or_unrelated_negation() -> None:
    text = (
        "1. Tiền sử bệnh\nCác bệnh lý mạn tính\n- tăng huyết áp\n"
        "2. Bệnh sử hiện tại\nLý do nhập viện: tụt huyết áp không rõ nguyên nhân và mệt mỏi"
    )
    entities = merge_candidates(
        BaselineExtractor(KnowledgeBase(), {}).extract(Record("1", text, path=None)),  # type: ignore[arg-type]
        text,
    )
    AssertionRuleEngine().apply(entities, text)
    fatigue = next(item for item in entities if item.text == "mệt mỏi")

    assert ASSERTION_HISTORICAL not in fatigue.assertions
    assert ASSERTION_NEGATED not in fatigue.assertions


def test_family_subject_in_current_narrative_is_family_only() -> None:
    text = "2. Bệnh sử hiện tại\nVợ bệnh nhân có ho và sốt tương tự."
    entities = merge_candidates(
        BaselineExtractor(KnowledgeBase(), {}).extract(Record("1", text, path=None)),  # type: ignore[arg-type]
        text,
    )
    AssertionRuleEngine().apply(entities, text)

    assert entities
    assert all(ASSERTION_FAMILY in item.assertions for item in entities)
    assert all(ASSERTION_HISTORICAL not in item.assertions for item in entities)


def test_negation_list_does_not_leak_past_unrelated_not_phrase() -> None:
    text = "Không có sốt, đau ngực, chóng mặt. Mệt mỏi không rõ nguyên nhân."
    entities = merge_candidates(
        BaselineExtractor(KnowledgeBase(), {}).extract(Record("1", text, path=None)),  # type: ignore[arg-type]
        text,
    )
    AssertionRuleEngine().apply(entities, text)
    values = {item.text.lower(): item.assertions for item in entities}

    assert ASSERTION_NEGATED in values["sốt"]
    assert ASSERTION_NEGATED in values["đau ngực"]
    assert ASSERTION_NEGATED in values["chóng mặt"]
    assert ASSERTION_NEGATED not in values["mệt mỏi"]


def test_section_lab_parser_handles_space_separated_values() -> None:
    text = "3. Đánh giá tại bệnh viện\nKết quả xét nghiệm\n- kali 6.3\n- cúm âm tính\n"
    entities = merge_candidates(
        BaselineExtractor(KnowledgeBase(), {}).extract(Record("1", text, path=None)),  # type: ignore[arg-type]
        text,
    )
    pairs = {(item.text, item.type) for item in entities}

    assert ("kali", ENTITY_LAB_NAME) in pairs
    assert ("6.3", ENTITY_LAB_RESULT) in pairs
    assert ("cúm", ENTITY_LAB_NAME) in pairs
    assert ("âm tính", ENTITY_LAB_RESULT) in pairs
