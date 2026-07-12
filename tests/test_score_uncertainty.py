from __future__ import annotations

from medical_kb_reasoning.evaluation import bootstrap_confidence_intervals
from medical_kb_reasoning.evaluation.scorer import RecordScore


def _record(record_id: str, score: float) -> RecordScore:
    return RecordScore(
        record_id=record_id,
        gold_entities=1,
        predicted_entities=1,
        true_positives=1,
        false_positives=0,
        false_negatives=0,
        text_wer=1 - score,
        text_score=score,
        assertions_score=score,
        candidates_score=score,
        candidate_weight=1,
        final_score=score,
    )


def test_bootstrap_intervals_are_deterministic_and_ordered() -> None:
    records = [_record("1", 0.4), _record("2", 0.8), _record("3", 0.6)]
    first = bootstrap_confidence_intervals(records, samples=200, seed=7)
    second = bootstrap_confidence_intervals(records, samples=200, seed=7)
    assert first == second
    for interval in first.values():
        assert interval["lower_95"] <= interval["median"] <= interval["upper_95"]
