from __future__ import annotations

from medical_kb_reasoning.constants import ENTITY_DIAGNOSIS
from medical_kb_reasoning.ontology import OntologyReasoner
from medical_kb_reasoning.schemas import CandidateCode, Entity


def _entity() -> Entity:
    return Entity(
        text="bệnh mạn",
        start=0,
        end=len("bệnh mạn"),
        type=ENTITY_DIAGNOSIS,
        candidates=[
            CandidateCode(
                code="A00",
                score=0.8,
                metadata={"parent_code": "A0", "chapter": "I"},
            )
        ],
    )


def test_disabled_ontology_does_not_adjust_candidates() -> None:
    entity = _entity()
    reasoner = OntologyReasoner({"ontology": {"enable_reasoner": False}})

    reasoner.rerank([entity], [])

    assert entity.candidates[0].score == 0.8
    assert reasoner.audit_counts["disabled_calls"] == 1


def test_enabled_ontology_records_adjustment() -> None:
    entity = _entity()
    reasoner = OntologyReasoner(
        {"ontology": {"enable_reasoner": True, "ontology_score_weight": 0.2}}
    )

    reasoner.rerank([entity], [])

    assert entity.candidates[0].score > 0.8
    assert reasoner.audit_counts["candidates_adjusted"] == 1
