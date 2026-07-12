from __future__ import annotations

import pytest

from medical_kb_reasoning.review_contract import (
    audit_split_leakage,
    enforce_split_contract,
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
