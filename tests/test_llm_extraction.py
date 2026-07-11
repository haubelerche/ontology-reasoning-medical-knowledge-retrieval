from __future__ import annotations

from medical_kb_reasoning.constants import ASSERTION_NEGATED, ENTITY_SYMPTOM
from medical_kb_reasoning.extraction.llm import LlamaCppExtractor
from medical_kb_reasoning.schemas import Record


def test_llm_extractor_repairs_span_and_preserves_raw_text() -> None:
    text = "Bệnh nhân không khó thở."

    def fake_request(payload: dict) -> dict:
        assert payload["response_format"]["type"] == "json_schema"
        return {
            "choices": [
                {
                    "message": {
                        "content": {
                            "entities": [
                                {
                                    "text": "KHÓ THỞ",
                                    "start": 0,
                                    "end": 2,
                                    "type": ENTITY_SYMPTOM,
                                    "assertions": [ASSERTION_NEGATED],
                                }
                            ]
                        }
                    }
                }
            ]
        }

    extractor = LlamaCppExtractor(
        {"llm": {"chunk_chars": 1000, "overlap_chars": 0}},
        request_fn=fake_request,
    )
    candidates = extractor.extract(Record("1", text, path=None))  # type: ignore[arg-type]

    assert len(candidates) == 1
    assert candidates[0].text == "khó thở"
    assert text[candidates[0].start : candidates[0].end] == "khó thở"
    assert candidates[0].evidence["span_repaired"] is True


def test_llm_extractor_discards_hallucinated_text() -> None:
    def fake_request(payload: dict) -> dict:
        return {
            "choices": [
                {
                    "message": {
                        "content": {
                            "entities": [
                                {
                                    "text": "viêm phổi",
                                    "start": 0,
                                    "end": 10,
                                    "type": "CHẨN_ĐOÁN",
                                    "assertions": [],
                                }
                            ]
                        }
                    }
                }
            ]
        }

    extractor = LlamaCppExtractor({}, request_fn=fake_request)
    candidates = extractor.extract(Record("1", "Bệnh nhân khỏe.", path=None))  # type: ignore[arg-type]

    assert candidates == []
    assert extractor.stats["discarded_spans"] == 1


def test_llm_extractor_adaptively_splits_failed_dense_chunk() -> None:
    text = "đau bụng. " * 100

    def fake_request(payload: dict) -> dict:
        chunk = payload["messages"][1]["content"].removeprefix("CHUNK:\n")
        if len(chunk) >= 800:
            raise ValueError("truncated JSON")
        start = chunk.find("đau bụng")
        return {
            "choices": [
                {
                    "message": {
                        "content": {
                            "entities": [
                                {
                                    "text": "đau bụng",
                                    "start": start,
                                    "end": start + len("đau bụng"),
                                    "type": ENTITY_SYMPTOM,
                                    "assertions": [],
                                }
                            ]
                        }
                    }
                }
            ]
        }

    extractor = LlamaCppExtractor(
        {"llm": {"chunk_chars": 2000, "overlap_chars": 80, "retries": 0}},
        request_fn=fake_request,
    )
    candidates = extractor.extract(Record("dense", text, path=None))  # type: ignore[arg-type]

    assert len(candidates) == 2
    assert extractor.stats["adaptive_splits"] == 1
    assert extractor.stats["chunk_errors"] == 0
