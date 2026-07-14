from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from medical_kb_reasoning.constants import ENTITY_DIAGNOSIS, ENTITY_SYMPTOM
from medical_kb_reasoning.extraction.offline_proposals import OfflineProposalProvider
from medical_kb_reasoning.extraction import merge_candidates
from medical_kb_reasoning.modeling import sha256_path
from medical_kb_reasoning.schemas import EntityCandidate, Record
from scripts.build_diagnostic_annotation_packet import select_locked_ids
from scripts.finalize_review_corpus import _validate_independent_review_contract
from scripts.train_candidate_reranker import _calibrate, _pair_rows
from scripts.train_span_selector import _balanced_development_examples, _examples


class _Record:
    def __init__(self, record_id: str):
        self.record_id = record_id


def _review(record_id: str, reviewer: str, entities: list[dict]) -> dict:
    return {
        "record_id": record_id,
        "text": "ho",
        "source_sha256": "source",
        "review_status": "approved",
        "reviewer": reviewer,
        "entities": entities,
    }


def test_locked_split_balances_all_marginal_strata() -> None:
    records = [_Record(str(index)) for index in range(40)]
    features = {
        record.record_id: {"stratum": [index // 10, index % 4, (index // 2) % 4]}
        for index, record in enumerate(records)
    }

    locked = select_locked_ids(records, 15, 4015, features)

    assert len(locked) == 15
    for axis in range(3):
        counts = [
            sum(features[record_id]["stratum"][axis] == value for record_id in locked)
            for value in range(4)
        ]
        assert max(counts) - min(counts) <= 1


def test_independent_review_contract_requires_embedded_evidence() -> None:
    entity = {
        "position": [0, 2],
        "text": "ho",
        "type": "TRIỆU_CHỨNG",
        "assertions": [],
        "candidates": [],
    }
    reviewer_a = [_review("1", "clinician-a", [entity])]
    reviewer_b = [_review("1", "clinician-b", [])]
    adjudication = [
        {
            **_review("1", "adjudicator", [entity]),
            "reviewer_a_entities": [entity],
            "reviewer_b_entities": [],
        }
    ]

    report = _validate_independent_review_contract(adjudication, reviewer_a, reviewer_b)

    assert report["pre_adjudication_exact_agreement"] == 0.0
    adjudication[0]["reviewer_a_entities"] = []
    with pytest.raises(RuntimeError, match="reviewer A evidence"):
        _validate_independent_review_contract(adjudication, reviewer_a, reviewer_b)


def test_candidate_calibration_optimizes_set_jaccard_with_abstention() -> None:
    groups = [
        {
            "entity_type": "CHẨN_ĐOÁN",
            "gold_codes": ["A.1"],
            "pairs": [
                {"code": "A.1", "probability": 0.90},
                {"code": "B.1", "probability": 0.20},
            ],
        },
        {
            "entity_type": "CHẨN_ĐOÁN",
            "gold_codes": [],
            "pairs": [{"code": "C.1", "probability": 0.10}],
        },
    ]

    calibration = _calibrate(groups)

    assert calibration["candidate_jaccard"] == 1.0
    assert calibration["exact_set_accuracy"] == 1.0


def test_selector_proposal_gate_counts_exact_span_available_for_retype(tmp_path) -> None:
    proposal_dir = tmp_path / "proposals"
    proposal_dir.mkdir()
    (proposal_dir / "1.json").write_text(
        json.dumps(
            [
                {
                    "text": "ho",
                    "position": [0, 2],
                    "type": ENTITY_DIAGNOSIS,
                    "proposal_source": "test",
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows = [
        {
            "record_id": "1",
            "text": "ho",
            "split": "development",
            "entities": [
                {"text": "ho", "position": [0, 2], "type": ENTITY_SYMPTOM}
            ],
        }
    ]

    development, _, _, recall = _examples(rows, [proposal_dir])

    assert recall["development_span_hit"] == 1
    assert recall["development_typed_hit"] == 0
    assert development[0][2] == ENTITY_SYMPTOM


def test_candidate_locked_pool_never_injects_gold_code() -> None:
    concept = SimpleNamespace(canonical_name="name", description="description")
    kb = SimpleNamespace(icd={"RETRIEVED": concept, "GOLD_ONLY": concept}, rxnorm={})

    class _Mapper:
        def map_icd(self, entity):
            return [SimpleNamespace(code="RETRIEVED")]

    base = {
        "record_id": "1",
        "text": "benh",
        "entities": [
            {
                "text": "benh",
                "position": [0, 4],
                "type": ENTITY_DIAGNOSIS,
                "candidates": ["GOLD_ONLY"],
            }
        ],
    }
    development = _pair_rows([{**base, "split": "development"}], _Mapper(), kb)[0]
    calibration = _pair_rows(
        [{**base, "split": "development_calibration"}], _Mapper(), kb
    )[0]
    locked = _pair_rows([{**base, "split": "locked_holdout"}], _Mapper(), kb)[0]

    assert {pair["code"] for pair in development["pairs"]} == {
        "RETRIEVED",
        "GOLD_ONLY",
    }
    assert {pair["code"] for pair in locked["pairs"]} == {"RETRIEVED"}
    assert {pair["code"] for pair in calibration["pairs"]} == {"RETRIEVED"}
    assert locked["gold_retrieved"] == 0


def test_selector_negative_sampling_is_bounded_and_deterministic() -> None:
    examples = [
        ("positive", ENTITY_SYMPTOM, ENTITY_SYMPTOM),
        *[
            (f"negative-{index}", ENTITY_SYMPTOM, "__REJECT__")
            for index in range(20)
        ],
    ]

    first, report = _balanced_development_examples(
        examples, negative_ratio=3, seed=42
    )
    second, _ = _balanced_development_examples(examples, negative_ratio=3, seed=42)

    assert first == second
    assert report["positive_examples"] == 1
    assert report["selected_negative_examples"] == 3
    assert len(first) == 4


def test_offline_proposals_are_hash_locked_and_span_validated(tmp_path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "1.json").write_text(
        json.dumps(
            [
                {
                    "text": "ho",
                    "position": [0, 2],
                    "type": ENTITY_SYMPTOM,
                    "proposal_source": "cached",
                    "confidence": 0.4,
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    config = {
        "offline_proposals": {
            "enabled": True,
            "sources": [
                {"name": "cached", "path": str(source), "sha256": sha256_path(source)}
            ],
        }
    }

    provider = OfflineProposalProvider(config)
    proposals = provider.extract(Record(record_id="1", text="ho", path=tmp_path / "1.txt"))

    assert len(proposals) == 1
    assert proposals[0].source == "cached"
    config["offline_proposals"]["sources"][0]["sha256"] = "0" * 64
    with pytest.raises(RuntimeError, match="hash mismatch"):
        OfflineProposalProvider(config)


def test_structured_selector_can_receive_overlapping_raw_proposals() -> None:
    text = "dau nguc"
    candidates = [
        EntityCandidate(text, 0, 8, ENTITY_SYMPTOM, 0.8, "long"),
        EntityCandidate("nguc", 4, 8, ENTITY_SYMPTOM, 0.7, "short"),
    ]

    eager = merge_candidates(candidates, text)
    deferred = merge_candidates(candidates, text, resolve_overlaps=False)

    assert len(eager) == 1
    assert len(deferred) == 2
