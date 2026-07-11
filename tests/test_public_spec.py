from __future__ import annotations

from medical_kb_reasoning.assertion import AssertionRuleEngine
from medical_kb_reasoning.constants import ENTITY_DRUG, ENTITY_SYMPTOM
from medical_kb_reasoning.extraction import BaselineExtractor, merge_candidates, refine_entities
from medical_kb_reasoning.normalization.kb import KnowledgeBase, RxNormConcept
from medical_kb_reasoning.normalization.mappers import BaselineMapper
from medical_kb_reasoning.normalization.medications import PUBLIC_SPEC_RXNORM
from medical_kb_reasoning.schemas import Record
from medical_kb_reasoning.validation import entities_to_output_items, validate_output_items


PUBLIC_INPUT = (
    "Danh sách thuốc trước nhập viện chính xác và đầy đủ. 1. amlodipine 10 mg po daily "
    "2. aspirin 81 mg po daily 3. metoprolol succinate xl 50 mg po daily "
    "4. guaifenesin ml po q6h:prn điều trị ho "
    "5. nystatin oral suspension 5 ml po qid:prn điều trị đau nhức "
    "6. acetaminophen 325-650 mg po q6h:prn điều trị sốt đau "
    "7. pravastatin 40 mg po daily "
    "8. docusate sodium 100 mg po bid điều trị táo bón "
    "9. senna 8.6 mg po bid:prn điều trị táo bón "
    "10. clonazepam 0.5 mg po qam:prn điều trị lo âu "
    "11. clonazepam 1.5 mg po qhs điều trị lo âu mất ngủ"
)

EXPECTED = [
    ("amlodipine 10 mg po daily", ENTITY_DRUG, ["isHistorical"], "308135"),
    ("aspirin 81 mg po daily", ENTITY_DRUG, ["isHistorical"], "243670"),
    ("metoprolol succinate xl 50 mg po daily", ENTITY_DRUG, ["isHistorical"], "866436"),
    ("guaifenesin ml po q6h:prn", ENTITY_DRUG, ["isHistorical"], "392085"),
    ("ho", ENTITY_SYMPTOM, [], None),
    ("nystatin oral suspension 5 ml po qid:prn", ENTITY_DRUG, ["isHistorical"], "7597"),
    ("đau nhức", ENTITY_SYMPTOM, [], None),
    ("acetaminophen 325-650 mg po q6h:prn", ENTITY_DRUG, ["isHistorical"], "313782"),
    ("sốt đau", ENTITY_SYMPTOM, [], None),
    ("pravastatin 40 mg po daily", ENTITY_DRUG, ["isHistorical"], "904475"),
    ("docusate sodium 100 mg po bid", ENTITY_DRUG, ["isHistorical"], "1099279"),
    ("táo bón", ENTITY_SYMPTOM, [], None),
    ("senna 8.6 mg po bid:prn", ENTITY_DRUG, ["isHistorical"], "312935"),
    ("táo bón", ENTITY_SYMPTOM, [], None),
    ("clonazepam 0.5 mg po qam:prn", ENTITY_DRUG, ["isHistorical"], "197527"),
    ("lo âu", ENTITY_SYMPTOM, [], None),
    ("clonazepam 1.5 mg po qhs", ENTITY_DRUG, ["isHistorical"], "197528"),
    ("lo âu", ENTITY_SYMPTOM, [], None),
    ("mất ngủ", ENTITY_SYMPTOM, [], None),
]


def _public_kb() -> KnowledgeBase:
    concepts = {
        code: RxNormConcept(rxcui=code, name=alias, aliases=[alias], tty="SCD")
        for alias, code in PUBLIC_SPEC_RXNORM
    }
    kb = KnowledgeBase(rxnorm=concepts)
    kb.rxnorm_alias_to_codes = {
        alias.split()[0].lower(): {code} for alias, code in PUBLIC_SPEC_RXNORM
    }
    return kb


def test_public_spec_19_entities_end_exclusive_and_candidates() -> None:
    kb = _public_kb()
    record = Record("public", PUBLIC_INPUT, path=None)  # type: ignore[arg-type]
    entities = merge_candidates(BaselineExtractor(kb, {}).extract(record), PUBLIC_INPUT)
    entities, _ = refine_entities(entities, PUBLIC_INPUT, kb)
    AssertionRuleEngine().apply(entities, PUBLIC_INPUT)
    BaselineMapper(kb, {"normalization": {"use_bm25": False}}).map_entities(entities)
    items = entities_to_output_items(entities, PUBLIC_INPUT)

    actual = [
        (item["text"], item["type"], item["assertions"], (item["candidates"] or [None])[0])
        for item in items
    ]
    assert actual == EXPECTED
    assert all(end - start == len(item["text"]) for item in items for start, end in [item["position"]])
    validate_output_items(PUBLIC_INPUT, items, rxnorm_codes=kb.rxnorm_codes)
