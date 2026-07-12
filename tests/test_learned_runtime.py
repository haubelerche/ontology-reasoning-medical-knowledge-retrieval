from __future__ import annotations

from pathlib import Path

import pytest

from medical_kb_reasoning.constants import ENTITY_DIAGNOSIS, ENTITY_SYMPTOM
from medical_kb_reasoning.modeling import (
    OffsetLabel,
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
