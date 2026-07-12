from __future__ import annotations

from scripts.prepare_gold_review import split_rows


def test_review_split_is_deterministic_and_disjoint() -> None:
    rows = [
        {
            "record_id": f"r{index}",
            "text": "ho",
            "entities": [
                {
                    "text": "ho",
                    "type": "TRIỆU_CHỨNG" if index % 2 else "CHẨN_ĐOÁN",
                    "assertions": ["isNegated"] if index % 3 == 0 else [],
                    "candidates": ["A"] if index % 2 == 0 else [],
                }
            ],
        }
        for index in range(20)
    ]

    diagnostic, holdout = split_rows(rows, holdout_fraction=0.30, seed=42)
    diagnostic_again, holdout_again = split_rows(rows, holdout_fraction=0.30, seed=42)

    assert [row["record_id"] for row in diagnostic] == [
        row["record_id"] for row in diagnostic_again
    ]
    assert [row["record_id"] for row in holdout] == [
        row["record_id"] for row in holdout_again
    ]
    assert len(holdout) == 6
    assert {row["record_id"] for row in diagnostic}.isdisjoint(
        {row["record_id"] for row in holdout}
    )
