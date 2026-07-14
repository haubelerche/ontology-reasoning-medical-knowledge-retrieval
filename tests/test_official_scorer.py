from __future__ import annotations

from medical_kb_reasoning.constants import ENTITY_DIAGNOSIS, ENTITY_SYMPTOM
from medical_kb_reasoning.evaluation import evaluate_records


def _gold(*entities: dict) -> list[dict]:
    return [{"record_id": "r1", "text": "ho sot", "entities": list(entities)}]


def _entity(
    text: str = "ho",
    entity_type: str = ENTITY_SYMPTOM,
    *,
    start: int = 0,
    assertions: list[str] | None = None,
    candidates: list[str] | None = None,
) -> dict:
    return {
        "text": text,
        "type": entity_type,
        "start": start,
        "end": start + len(text),
        "assertions": list(assertions or []),
        "candidates": list(candidates or []),
    }


def _prediction(entity: dict, *, start: int | None = None) -> dict:
    output = dict(entity)
    entity_start = int(entity["start"] if start is None else start)
    output["position"] = [entity_start, entity_start + len(str(entity["text"]))]
    output.pop("start", None)
    output.pop("end", None)
    return output


def test_perfect_prediction_scores_one() -> None:
    entity = _entity(assertions=["isNegated"])
    result = evaluate_records(_gold(entity), {"r1": [_prediction(entity)]})

    assert result.report.final_score == 1.0
    assert result.report.exact_entity_f1 == 1.0
    assert result.report.matched_assertion_jaccard == 1.0
    assert result.report.conditional_candidate_jaccard == 1.0
    assert result.ledger == []


def test_empty_prediction_is_penalized_in_all_components() -> None:
    result = evaluate_records(_gold(_entity()), {"r1": []})

    assert result.report.text_score == 0.0
    assert result.report.assertion_jaccard == 0.0
    assert result.report.candidate_jaccard == 0.0
    assert result.report.final_score == 0.0
    assert result.report.false_negatives == 1


def test_wrong_type_is_both_false_positive_and_false_negative() -> None:
    gold = _entity()
    wrong = _entity(entity_type=ENTITY_DIAGNOSIS)
    result = evaluate_records(_gold(gold), {"r1": [_prediction(wrong)]})

    assert result.report.final_score == 0.0
    assert result.report.text_score == 0.0
    assert result.report.assertion_jaccard == 0.0
    assert result.report.candidate_jaccard == 0.0
    assert result.report.false_positives == 1
    assert result.report.false_negatives == 1
    assert result.report.errors_by_taxonomy == {"wrong_type": 1}


def test_span_mismatch_is_diagnostic_but_content_score_still_matches() -> None:
    entity = _entity()
    result = evaluate_records(_gold(entity), {"r1": [_prediction(entity, start=3)]})

    assert result.report.final_score == 1.0
    assert result.report.entity_f1 == 1.0
    assert result.report.exact_entity_f1 == 0.0
    assert result.report.boundary_only_mismatches == 1
    assert result.report.errors_by_taxonomy == {"span_mismatch": 1}


def test_assertion_mismatch_reduces_record_jaccard() -> None:
    gold = _entity(assertions=["isNegated"])
    prediction = _entity()
    result = evaluate_records(_gold(gold), {"r1": [_prediction(prediction)]})

    assert result.report.text_score == 1.0
    assert result.report.assertion_jaccard == 0.0
    assert result.report.matched_assertion_jaccard == 0.0
    assert result.report.candidate_jaccard == 1.0
    assert result.report.final_score == 0.7


def test_extra_candidate_is_penalized_by_jaccard() -> None:
    gold = _entity(entity_type=ENTITY_DIAGNOSIS, candidates=["A"])
    prediction = _entity(entity_type=ENTITY_DIAGNOSIS, candidates=["A", "B"])
    result = evaluate_records(_gold(gold), {"r1": [_prediction(prediction)]})

    assert result.report.candidate_jaccard == 0.5
    assert result.report.matched_candidate_jaccard == 0.5
    assert result.report.final_score == 0.8
    assert result.report.errors_by_taxonomy == {"candidate_extra": 1}


def test_duplicate_mentions_are_occurrence_aware() -> None:
    first = _entity(start=0)
    second = _entity(start=3)
    result = evaluate_records(_gold(first, second), {"r1": [_prediction(first)]})

    assert result.report.true_positives == 1
    assert result.report.false_negatives == 1
    assert result.report.final_score == 0.5


def test_empty_candidate_lists_match_explicitly() -> None:
    entity = _entity(candidates=[])
    result = evaluate_records(_gold(entity), {"r1": [_prediction(entity)]})

    assert result.report.candidate_jaccard == 1.0


def test_candidate_score_is_weighted_across_records() -> None:
    first = _entity(entity_type=ENTITY_DIAGNOSIS, candidates=["A"])
    second = _entity(text="sot", start=3)
    gold_rows = [
        {"record_id": "r1", "text": "ho", "entities": [first]},
        {"record_id": "r2", "text": "sot", "entities": [second]},
    ]
    predictions = {"r1": [], "r2": [_prediction(second)]}

    result = evaluate_records(gold_rows, predictions)

    assert result.records[0].candidate_weight == 2
    assert result.records[1].candidate_weight == 1
    assert result.report.candidate_jaccard == 1 / 3


def test_position_schema_gold_has_exact_span_match() -> None:
    entity = {
        "text": "ho",
        "position": [0, 2],
        "type": ENTITY_SYMPTOM,
        "assertions": [],
        "candidates": [],
    }

    result = evaluate_records(
        [{"record_id": "r-position", "text": "ho", "entities": [entity]}],
        {"r-position": [entity]},
    )

    assert result.report.exact_entity_precision == 1.0
    assert result.report.exact_entity_recall == 1.0
    assert result.report.exact_entity_f1 == 1.0
