from __future__ import annotations

from pathlib import Path

import pytest

from medical_kb_reasoning.constants import ENTITY_DIAGNOSIS, ENTITY_SYMPTOM
from medical_kb_reasoning.modeling import (
    OffsetLabel,
    TransformerAssertionClassifier,
    TransformerCandidateReranker,
    TransformerEntityTagger,
    decode_bio,
    sha256_path,
    validate_model_artifact,
)
from medical_kb_reasoning.training import BIO_LABELS, bio_labels_for_offsets


def test_bio_decoder_repairs_invalid_i_and_preserves_character_offsets() -> None:
    text = "Bệnh nhân đau ngực dữ dội."
    labels = [
        OffsetLabel(10, 13, f"I-{ENTITY_SYMPTOM}", 0.9),
        OffsetLabel(14, 18, f"I-{ENTITY_SYMPTOM}", 0.8),
        OffsetLabel(19, 21, f"I-{ENTITY_SYMPTOM}", 0.7),
        OffsetLabel(22, 25, f"I-{ENTITY_SYMPTOM}", 0.7),
    ]
    entities = decode_bio(labels, text)
    assert len(entities) == 1
    assert entities[0].text == "đau ngực dữ dội"
    assert text[entities[0].start : entities[0].end] == entities[0].text


def test_gold_span_alignment_uses_b_then_i() -> None:
    offsets = [(0, 4), (5, 8), (9, 13), (14, 18)]
    entities = [{"position": [9, 18], "type": ENTITY_DIAGNOSIS}]
    assert bio_labels_for_offsets(offsets, entities) == [
        "O", "O", f"B-{ENTITY_DIAGNOSIS}", f"I-{ENTITY_DIAGNOSIS}"
    ]
    assert len(BIO_LABELS) == 11


def test_model_hash_validation_fails_closed(tmp_path: Path) -> None:
    artifact = tmp_path / "model"
    artifact.mkdir()
    (artifact / "config.json").write_text("{}", encoding="utf-8")
    digest = sha256_path(artifact)
    assert validate_model_artifact(artifact, digest, required=True) == artifact
    with pytest.raises(RuntimeError, match="hash mismatch"):
        validate_model_artifact(artifact, "0" * 64, required=True)


def test_enabled_model_requires_artifact() -> None:
    with pytest.raises(FileNotFoundError, match="required model path"):
        TransformerEntityTagger(
            {"entity_extraction": {"use_ner": True}, "entity_model": {"required": True}}
        )


def test_nbest_decoder_enumerates_bounded_multi_token_span() -> None:
    import torch

    tagger = object.__new__(TransformerEntityTagger)
    tagger.enabled = True
    tagger.path = Path("model")
    id2label = {0: "O", 1: f"B-{ENTITY_SYMPTOM}", 2: f"I-{ENTITY_SYMPTOM}"}
    tagger._token_probabilities = lambda _: (
        torch,
        {
            (0, 3): torch.tensor([0.1, 0.8, 0.1]),
            (4, 8): torch.tensor([0.1, 0.1, 0.8]),
        },
        id2label,
    )

    proposals = tagger.extract_nbest("dau nguc", minimum_token_probability=0.05)

    assert any(item.text == "dau nguc" and item.type == ENTITY_SYMPTOM for item in proposals)


def test_lazy_runtimes_keep_assertion_and_candidate_calibration_separate(
    tmp_path: Path, monkeypatch
) -> None:
    import sys
    from types import SimpleNamespace
    import torch

    artifact = tmp_path / "model"
    artifact.mkdir()

    class _Tokenizer:
        @classmethod
        def from_pretrained(cls, path, use_fast=True):
            return cls()

    class _Model:
        def __init__(self):
            self.config = SimpleNamespace(
                candidate_threshold=0.7,
                candidate_thresholds={ENTITY_DIAGNOSIS: 0.8},
                candidate_ambiguity_margin=0.03,
                candidate_ambiguity_margins={ENTITY_DIAGNOSIS: 0.02},
            )

        @classmethod
        def from_pretrained(cls, path):
            return cls()

        def to(self, device):
            return self

        def eval(self):
            return self

    monkeypatch.setitem(
        sys.modules,
        "transformers",
        SimpleNamespace(
            AutoModelForSequenceClassification=_Model,
            AutoTokenizer=_Tokenizer,
        ),
    )
    assertion = TransformerAssertionClassifier(
        {
            "assertion": {"use_classifier": True},
            "assertion_model": {"path": str(artifact), "required": False},
        }
    )
    assertion._runtime()

    candidate = TransformerCandidateReranker(
        {
            "normalization": {"use_cross_encoder": True},
            "candidate_model": {"path": str(artifact), "required": False},
        }
    )
    candidate._runtime()

    assert candidate.threshold == 0.7
    assert candidate.thresholds[ENTITY_DIAGNOSIS] == 0.8
    assert candidate.ambiguity_margin == 0.03
