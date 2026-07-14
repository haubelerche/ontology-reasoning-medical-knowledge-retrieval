from __future__ import annotations

import pytest

from medical_kb_reasoning.review_contract import (
    audit_split_leakage,
    enforce_split_contract,
    optimize_holdout_split,
)


def _row(record_id: str, split: str, source: str, mention: str) -> dict:
    return {
        "record_id": record_id,
        "source_record_id": source,
        "split": split,
        "entities": [{"text": mention}],
    }


def test_source_group_overlap_fails_closed() -> None:
    rows = [
        _row("train", "development", "source-a", "đau ngực"),
        _row("held", "locked_holdout", "source-a", "khó thở"),
    ]
    audit = audit_split_leakage(rows)

    with pytest.raises(RuntimeError, match="Source-group leakage"):
        enforce_split_contract(audit)


def test_normalized_mention_overlap_is_bounded() -> None:
    rows = [
        _row("train", "development", "source-a", "Đau ngực"),
        _row("held", "locked_holdout", "source-b", "dau nguc"),
    ]
    audit = audit_split_leakage(rows)

    assert audit.holdout_mention_overlap_rate == 1.0
    with pytest.raises(RuntimeError, match="mention leakage"):
        enforce_split_contract(audit, maximum_mention_overlap=0.20)


def test_disjoint_corpus_passes_contract() -> None:
    rows = [
        _row("train", "development", "source-a", "đau ngực"),
        _row("held", "locked_holdout", "source-b", "khó thở"),
    ]

    enforce_split_contract(audit_split_leakage(rows))


def test_split_optimizer_is_deterministic_and_preserves_record_count() -> None:
    rows = [
        {
            **_row(str(index), "development", f"source-{index}", f"mention-{index}"),
            "entities": [
                {"text": f"mention-{index}", "type": "TRIỆU_CHỨNG"}
            ],
        }
        for index in range(6)
    ]
    first_ids, first_audit, first_meta = optimize_holdout_split(
        rows,
        holdout_count=2,
        seed=7,
        restarts=10,
        maximum_entity_density_deviation=1.0,
        maximum_type_distribution_deviation=1.0,
    )
    second_ids, second_audit, second_meta = optimize_holdout_split(
        rows,
        holdout_count=2,
        seed=7,
        restarts=10,
        maximum_entity_density_deviation=1.0,
        maximum_type_distribution_deviation=1.0,
    )

    assert first_ids == second_ids
    assert len(first_ids) == 2
    assert first_audit == second_audit
    assert first_meta["objective"] == second_meta["objective"]
