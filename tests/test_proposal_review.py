from __future__ import annotations

import pytest

from medical_kb_reasoning.constants import ENTITY_DIAGNOSIS, ENTITY_SYMPTOM
from scripts.build_long_proposal_review import _proposal_groups
from scripts.train_reviewed_proposal_verifier import _examples


def test_review_packet_omits_exact_teacher_deterministic_agreement() -> None:
    weak = {
        "text": "dau nguc tang huyet ap",
        "entities": [
            {"text": "dau nguc", "position": [0, 8], "type": ENTITY_SYMPTOM},
            {"text": "tang huyet ap", "position": [9, 22], "type": ENTITY_DIAGNOSIS},
        ],
    }
    deterministic = [
        {"text": "dau nguc", "position": [0, 8], "type": ENTITY_SYMPTOM},
        {"text": "tang huyet ap", "position": [9, 22], "type": ENTITY_SYMPTOM},
    ]

    proposals = _proposal_groups(weak, deterministic)

    assert len(proposals) == 1
    assert proposals[0]["origin"] == "type_conflict"
    assert proposals[0]["proposed_type"] == ENTITY_SYMPTOM


def test_training_refuses_pending_review_decision() -> None:
    rows = [
        {
            "record_id": "long_001",
            "split": "train",
            "text": "dau nguc",
            "proposals": [
                {
                    "proposal_id": "p0001",
                    "text": "dau nguc",
                    "position": [0, 8],
                    "proposed_type": ENTITY_SYMPTOM,
                    "source_types": {"deterministic": ENTITY_SYMPTOM},
                    "decision": "pending_review",
                    "corrected_type": None,
                }
            ],
        }
    ]

    with pytest.raises(RuntimeError, match="Unreviewed proposal"):
        _examples(rows)


def test_training_accepts_review_packet_decision_vocabulary() -> None:
    rows = [
        {
            "record_id": "long_001",
            "split": "train",
            "text": "dau nguc tang huyet ap",
            "proposals": [
                {
                    "proposal_id": "p0001",
                    "text": "dau nguc",
                    "position": [0, 8],
                    "proposed_type": ENTITY_SYMPTOM,
                    "source_types": {"deterministic": ENTITY_SYMPTOM},
                    "decision": "accept",
                    "corrected_type": None,
                },
                {
                    "proposal_id": "p0002",
                    "text": "tang huyet ap",
                    "position": [9, 22],
                    "proposed_type": ENTITY_SYMPTOM,
                    "source_types": {"deterministic": ENTITY_SYMPTOM},
                    "decision": "correct_type",
                    "corrected_type": ENTITY_DIAGNOSIS,
                },
            ],
        }
    ]

    train, locked = _examples(rows)

    assert locked == []
    assert [example[2] for example in train] == [ENTITY_SYMPTOM, ENTITY_DIAGNOSIS]
