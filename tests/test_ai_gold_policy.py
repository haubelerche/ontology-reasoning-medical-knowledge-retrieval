from __future__ import annotations

import json

import pytest

from medical_kb_reasoning.training import load_gold_rows
from scripts.finalize_review_corpus import _validate


def _row() -> dict:
    return {
        "record_id": "r1",
        "text": "đau ngực",
        "review_status": "adjudicated",
        "annotation_provenance": "ai_expert_adjudicated",
        "entities": [
            {
                "text": "đau ngực",
                "position": [0, 8],
                "type": "TRIỆU_CHỨNG",
                "assertions": [],
                "candidates": [],
            }
        ],
    }


def test_ai_gold_requires_explicit_training_opt_in(tmp_path) -> None:
    path = tmp_path / "gold.jsonl"
    path.write_text(json.dumps(_row(), ensure_ascii=False) + "\n", encoding="utf-8")

    with pytest.raises(RuntimeError, match="allow_ai_adjudicated"):
        load_gold_rows(path)
    assert load_gold_rows(path, allow_ai_adjudicated=True)[0]["record_id"] == "r1"


def test_finalizer_preserves_ai_provenance_with_explicit_opt_in() -> None:
    with pytest.raises(RuntimeError, match="provenance"):
        _validate([_row()], set(), set())

    ledger = _validate(
        [_row()], set(), set(), allow_ai_adjudicated=True
    )
    assert ledger == []


def test_invalid_candidate_drop_is_audited() -> None:
    row = _row()
    row["entities"][0] = {
        **row["entities"][0],
        "type": "CHẨN_ĐOÁN",
        "candidates": ["NOT-IN-KB"],
    }

    ledger = _validate(
        [row],
        set(),
        set(),
        allow_ai_adjudicated=True,
        invalid_candidate_policy="drop",
    )

    assert row["entities"][0]["candidates"] == []
    assert ledger[0]["removed_candidates"] == ["NOT-IN-KB"]
