from __future__ import annotations

from medical_kb_reasoning.constants import ENTITY_DIAGNOSIS, ENTITY_DRUG
from medical_kb_reasoning.normalization.kb import ICDConcept, KnowledgeBase, RxNormConcept
from medical_kb_reasoning.normalization.lexical import IndexHit
from medical_kb_reasoning.normalization.mappers import BaselineMapper
from medical_kb_reasoning.schemas import CandidateCode, Entity


class FakeSearcher:
    def __init__(self, hits: dict[str, list[IndexHit]]):
        self.hits = hits

    def search(self, system: str, query: str, top_k: int) -> list[IndexHit]:
        return self.hits.get(system, [])[:top_k]


def _entity(text: str, entity_type: str, candidates: list[CandidateCode] | None = None) -> Entity:
    return Entity(
        text=text,
        start=0,
        end=len(text),
        type=entity_type,
        confidence=0.9,
        sources=["candidate_remap_input"],
        candidates=list(candidates or []),
    )


def _hit(code: str, alias: str) -> IndexHit:
    return IndexHit(
        concept_id=code,
        alias=alias,
        source="official_normalized_name",
        confidence=1.0,
        priority=100,
        bm25_rank=-10.0,
    )


def test_supplied_icd_baseline_is_never_lost() -> None:
    kb = KnowledgeBase(icd={"N18.9": ICDConcept(code="N18.9", canonical_name="CKD")})
    baseline = CandidateCode(code="N18.9", score=0.99, source="v13_output_baseline")
    entity = _entity("benh than man khong dac hieu", ENTITY_DIAGNOSIS, [baseline])
    mapper = BaselineMapper(kb, {"normalization": {"use_bm25": False}})

    mapper.map_entities([entity])

    assert [candidate.code for candidate in entity.candidates] == ["N18.9"]
    assert entity.evidence["candidate_decision"].override_reason == "supplied_baseline"


def test_curated_icd_uses_longest_alias_without_abstaining() -> None:
    kb = KnowledgeBase(
        icd={
            "N19": ICDConcept(code="N19", canonical_name="kidney failure"),
            "N18.9": ICDConcept(code="N18.9", canonical_name="chronic kidney disease"),
        }
    )
    mapper = BaselineMapper(kb, {"normalization": {"use_bm25": False}})
    mapper.curated_icd_patterns = (("suy than", "N19"), ("suy than man", "N18.9"))
    entity = _entity("suy than man", ENTITY_DIAGNOSIS)

    mapper.map_entities([entity])

    assert [candidate.code for candidate in entity.candidates] == ["N18.9"]


def test_bare_ingredient_uses_canonical_in_concept() -> None:
    kb = KnowledgeBase(
        rxnorm={
            "7646": RxNormConcept(rxcui="7646", name="omeprazole", ingredient="omeprazole", tty="IN"),
            "389172": RxNormConcept(
                rxcui="389172",
                name="omeprazole 20 MG Oral Tablet",
                ingredient="omeprazole",
                strength="20 MG",
                tty="SCD",
            ),
        }
    )
    mapper = BaselineMapper(
        kb,
        {"normalization": {"use_bm25": True, "rxnorm_exact_top_k": 1}},
        searcher=FakeSearcher({"RXNORM": [_hit("7646", "omeprazole"), _hit("389172", "omeprazole 20 MG Oral Tablet")]}),  # type: ignore[arg-type]
    )
    entity = _entity("omeprazole", ENTITY_DRUG)

    mapper.map_entities([entity])

    assert [candidate.code for candidate in entity.candidates] == ["7646"]
    assert entity.candidates[0].source == "verified_rxnorm"


def test_bare_brand_uses_canonical_bn_concept() -> None:
    kb = KnowledgeBase(
        rxnorm={
            "202433": RxNormConcept(rxcui="202433", name="Tylenol", brand="Tylenol", tty="BN")
        }
    )
    mapper = BaselineMapper(
        kb,
        {"normalization": {"use_bm25": True}},
        searcher=FakeSearcher({"RXNORM": [_hit("202433", "Tylenol")]}),  # type: ignore[arg-type]
    )
    entity = _entity("Tylenol", ENTITY_DRUG)

    mapper.map_entities([entity])

    assert [candidate.code for candidate in entity.candidates] == ["202433"]


def test_structured_drug_prefers_matching_single_ingredient_scd() -> None:
    text = "metoprolol 25mg po bid"
    kb = KnowledgeBase(
        rxnorm={
            "100": RxNormConcept(
                rxcui="100",
                name="metoprolol 25 MG Oral Tablet",
                ingredient="metoprolol",
                strength="25 MG",
                dose_form="Oral Tablet",
                tty="SCD",
            ),
            "101": RxNormConcept(
                rxcui="101",
                name="hydrochlorothiazide 25 MG / metoprolol 100 MG Oral Tablet",
                ingredient="hydrochlorothiazide / metoprolol",
                strength="25 MG / 100 MG",
                dose_form="Oral Tablet",
                tty="SCD",
            ),
        }
    )
    mapper = BaselineMapper(
        kb,
        {"normalization": {"use_bm25": True, "rxnorm_exact_top_k": 1}},
        searcher=FakeSearcher(
            {"RXNORM": [_hit("101", "hydrochlorothiazide 25 MG / metoprolol 100 MG Oral Tablet"), _hit("100", "metoprolol 25 MG Oral Tablet")]}
        ),  # type: ignore[arg-type]
    )
    entity = _entity(text, ENTITY_DRUG)

    mapper.map_entities([entity])

    assert [candidate.code for candidate in entity.candidates] == ["100"]
    assert entity.evidence["candidate_decision"].override_reason in {
        "verified_computed_baseline",
        "canonical_structured_match",
    }


def test_verified_bare_ingredient_keeps_supplied_rxnorm_baseline() -> None:
    kb = KnowledgeBase(
        rxnorm={"8640": RxNormConcept(rxcui="8640", name="prednisone", ingredient="prednisone", tty="IN")}
    )
    baseline = CandidateCode(code="8640", score=0.99, source="v13_output_baseline")
    mapper = BaselineMapper(kb, {"normalization": {"use_bm25": False}})
    entity = _entity("prednisone", ENTITY_DRUG, [baseline])

    mapper.map_entities([entity])

    assert [candidate.code for candidate in entity.candidates] == ["8640"]
    assert entity.evidence["candidate_decision"].override_reason == "verified_supplied_baseline"


def test_matching_structured_baseline_is_not_replaced_by_another_dose_form() -> None:
    text = "aspirin 325mg"
    kb = KnowledgeBase(
        rxnorm={
            "tablet": RxNormConcept(
                rxcui="tablet",
                name="aspirin 325 MG Oral Tablet",
                ingredient="aspirin",
                strength="325 MG",
                dose_form="Oral Tablet",
                tty="SCD",
            ),
            "capsule": RxNormConcept(
                rxcui="capsule",
                name="aspirin 325 MG Oral Capsule",
                ingredient="aspirin",
                strength="325 MG",
                dose_form="Oral Capsule",
                tty="SCD",
            ),
        }
    )
    baseline = CandidateCode(code="tablet", score=0.99, source="v13_output_baseline")
    mapper = BaselineMapper(
        kb,
        {"normalization": {"use_bm25": True}},
        searcher=FakeSearcher({"RXNORM": [_hit("capsule", "aspirin 325 MG Oral Capsule")]}),  # type: ignore[arg-type]
    )
    entity = _entity(text, ENTITY_DRUG, [baseline])

    mapper.map_entities([entity])

    assert [candidate.code for candidate in entity.candidates] == ["tablet"]
    assert entity.evidence["candidate_decision"].override_reason == "verified_supplied_baseline"


def test_safe_recompute_preserves_verified_bare_ingredient() -> None:
    kb = KnowledgeBase(
        rxnorm={
            "1202": RxNormConcept(
                rxcui="1202",
                name="atenolol",
                ingredient="atenolol",
                tty="IN",
            )
        }
    )
    baseline = CandidateCode(code="1202", score=0.99, source="leaderboard_baseline")
    mapper = BaselineMapper(kb, {"normalization": {"use_bm25": False}})
    entity = _entity("atenolol", ENTITY_DRUG, [baseline])

    mapper.map_entities([entity], candidate_policy="safe_recompute")

    assert [candidate.code for candidate in entity.candidates] == ["1202"]


def test_safe_recompute_rejects_wrong_diabetes_family() -> None:
    text = "Tiểu đường loại 1"
    kb = KnowledgeBase(
        icd={
            "E10": ICDConcept(code="E10", canonical_name="type 1 diabetes"),
            "E11.9": ICDConcept(code="E11.9", canonical_name="type 2 diabetes"),
        },
        icd_alias_to_codes={text.lower(): {"E10", "E11.9"}},
    )
    mapper = BaselineMapper(kb, {"normalization": {"use_bm25": False, "icd_top_k": 3}})
    entity = _entity(text, ENTITY_DIAGNOSIS)

    mapper.map_entities([entity], candidate_policy="safe_recompute")

    assert [candidate.code for candidate in entity.candidates] == ["E10"]


def test_repair_replaces_only_explicitly_incompatible_diabetes_family() -> None:
    text = "dai thao duong tip 1"
    kb = KnowledgeBase(
        icd={
            "E10.9": ICDConcept(code="E10.9", canonical_name="type 1 diabetes"),
            "E11.9": ICDConcept(code="E11.9", canonical_name="type 2 diabetes"),
        },
        icd_alias_to_codes={text.lower(): {"E10.9", "E11.9"}},
    )
    mapper = BaselineMapper(kb, {"normalization": {"use_bm25": False, "icd_top_k": 3}})
    baseline = CandidateCode(code="E11.9", score=0.99, source="leaderboard_baseline")
    entity = _entity(text, ENTITY_DIAGNOSIS, [baseline])

    mapper.map_entities([entity], candidate_policy="repair")

    assert [candidate.code for candidate in entity.candidates] == ["E10.9"]


def test_repair_preserves_semantically_compatible_icd_candidate() -> None:
    text = "benh than man"
    kb = KnowledgeBase(
        icd={"N18.9": ICDConcept(code="N18.9", canonical_name="chronic kidney disease")}
    )
    baseline = CandidateCode(code="N18.9", score=0.99, source="leaderboard_baseline")
    entity = _entity(text, ENTITY_DIAGNOSIS, [baseline])
    mapper = BaselineMapper(kb, {"normalization": {"use_bm25": False}})

    mapper.map_entities([entity], candidate_policy="repair")

    assert [candidate.code for candidate in entity.candidates] == ["N18.9"]


def test_contradiction_repair_does_not_populate_empty_candidates() -> None:
    diagnosis_text = "dai thao duong tip 1"
    kb = KnowledgeBase(
        icd={"E10.9": ICDConcept(code="E10.9", canonical_name="type 1 diabetes")},
        icd_alias_to_codes={diagnosis_text: {"E10.9"}},
        rxnorm={
            "1202": RxNormConcept(rxcui="1202", name="atenolol", tty="IN")
        },
        rxnorm_alias_to_codes={"atenolol": {"1202"}},
    )
    mapper = BaselineMapper(kb, {"normalization": {"use_bm25": False}})
    diagnosis = _entity(diagnosis_text, ENTITY_DIAGNOSIS)
    drug = _entity("atenolol", ENTITY_DRUG)

    mapper.map_entities([diagnosis, drug], candidate_policy="contradiction_repair")

    assert diagnosis.candidates == []
    assert drug.candidates == []


def test_contradiction_repair_replaces_incompatible_nonempty_candidate() -> None:
    text = "dai thao duong tip 1"
    kb = KnowledgeBase(
        icd={
            "E10.9": ICDConcept(code="E10.9", canonical_name="type 1 diabetes"),
            "E11.9": ICDConcept(code="E11.9", canonical_name="type 2 diabetes"),
        },
        icd_alias_to_codes={text: {"E10.9", "E11.9"}},
    )
    mapper = BaselineMapper(kb, {"normalization": {"use_bm25": False, "icd_top_k": 3}})
    baseline = CandidateCode(code="E11.9", score=0.99, source="leaderboard_baseline")
    entity = _entity(text, ENTITY_DIAGNOSIS, [baseline])

    mapper.map_entities([entity], candidate_policy="contradiction_repair")

    assert [candidate.code for candidate in entity.candidates] == ["E10.9"]


def test_safe_recompute_keeps_exact_same_family_ambiguity_set() -> None:
    text = "bệnh trào ngược dạ dày - thực quản"
    normalized = text.lower()
    kb = KnowledgeBase(
        icd={
            "K21.0": ICDConcept(code="K21.0", canonical_name=text),
            "K21.9": ICDConcept(code="K21.9", canonical_name=text),
        },
        icd_alias_to_codes={normalized: {"K21.0", "K21.9"}},
    )
    mapper = BaselineMapper(
        kb,
        {
            "normalization": {
                "use_bm25": False,
                "icd_top_k": 3,
                "icd_dynamic_max_k": 2,
            }
        },
    )
    entity = _entity(text, ENTITY_DIAGNOSIS)

    mapper.map_entities([entity], candidate_policy="safe_recompute")

    assert {candidate.code for candidate in entity.candidates} == {"K21.0", "K21.9"}


def test_safe_recompute_rejects_unmentioned_extended_release_form() -> None:
    text = "metoprolol 25mg po bid"
    kb = KnowledgeBase(
        rxnorm={
            "extended": RxNormConcept(
                rxcui="extended",
                name="metoprolol 25 MG Extended Release Oral Tablet",
                ingredient="metoprolol",
                strength="25 MG",
                dose_form="Extended Release Oral Tablet",
                tty="SCD",
            )
        }
    )
    mapper = BaselineMapper(
        kb,
        {"normalization": {"use_bm25": True}},
        searcher=FakeSearcher(
            {
                "RXNORM": [
                    _hit(
                        "extended",
                        "metoprolol 25 MG Extended Release Oral Tablet",
                    )
                ]
            }
        ),  # type: ignore[arg-type]
    )
    entity = _entity(text, ENTITY_DRUG)

    mapper.map_entities([entity], candidate_policy="safe_recompute")

    assert entity.candidates == []
