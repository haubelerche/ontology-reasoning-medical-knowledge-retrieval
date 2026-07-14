"""Pure training-data utilities shared by optional Transformer CLIs."""

from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from typing import Any, Sequence

from medical_kb_reasoning.constants import (
    ASSERTION_ALLOWED_TYPES,
    ASSERTION_ORDER,
    ENTITY_DIAGNOSIS,
    ENTITY_DRUG,
    ENTITY_LAB_NAME,
    ENTITY_LAB_RESULT,
    ENTITY_SYMPTOM,
)
from medical_kb_reasoning.utils.text import find_sentence_span


REVIEWED_STATUSES = {"domain_reviewed", "adjudicated", "approved"}
ORDERED_ENTITY_TYPES = (
    ENTITY_SYMPTOM,
    ENTITY_LAB_NAME,
    ENTITY_LAB_RESULT,
    ENTITY_DIAGNOSIS,
    ENTITY_DRUG,
)
BIO_LABELS = ("O",) + tuple(
    label for entity_type in ORDERED_ENTITY_TYPES for label in (f"B-{entity_type}", f"I-{entity_type}")
)


def load_gold_rows(
    path: str | Path,
    *,
    allow_unreviewed: bool = False,
    allow_ai_adjudicated: bool = False,
) -> list[dict[str, Any]]:
    rows = [
        json.loads(line)
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    pending = [
        str(row.get("record_id", "unknown"))
        for row in rows
        if str(row.get("review_status", "")).lower() not in REVIEWED_STATUSES
    ]
    if pending and not allow_unreviewed:
        raise RuntimeError(f"Refusing {len(pending)} unreviewed gold records")
    ai_rows = [
        str(row.get("record_id", "unknown"))
        for row in rows
        if str(row.get("annotation_provenance", "")).lower()
        == "ai_expert_adjudicated"
    ]
    if ai_rows and not allow_ai_adjudicated:
        raise RuntimeError(
            "AI-adjudicated gold requires explicit --allow_ai_adjudicated; "
            f"records={len(ai_rows)}"
        )
    return rows


def dataset_sha256(path: str | Path) -> str:
    return sha256(Path(path).read_bytes()).hexdigest()


def item_span(item: dict[str, Any]) -> tuple[int, int]:
    if "position" in item:
        return int(item["position"][0]), int(item["position"][1])
    return int(item["start"]), int(item["end"])


def bio_labels_for_offsets(
    offsets: Sequence[tuple[int, int]], entities: Sequence[dict[str, Any]]
) -> list[str]:
    """Align exact character spans to tokenizer offsets without losing punctuation."""

    spans = sorted(
        (*item_span(item), str(item["type"]))
        for item in entities
        if str(item.get("type", "")) in ORDERED_ENTITY_TYPES
    )
    labels: list[str] = []
    previous_span: tuple[int, int, str] | None = None
    for start, end in offsets:
        if start >= end:
            labels.append("O")
            previous_span = None
            continue
        match = next(
            (span for span in spans if span[0] <= start and end <= span[1]),
            None,
        )
        if match is None:
            labels.append("O")
            previous_span = None
            continue
        prefix = "I" if previous_span == match else "B"
        labels.append(f"{prefix}-{match[2]}")
        previous_span = match
    return labels


def assertion_example(row: dict[str, Any], entity: dict[str, Any]) -> tuple[str, list[float]]:
    raw_text = str(row["text"])
    start, end = item_span(entity)
    sentence_start, sentence_end = find_sentence_span(raw_text, start, end)
    section = str(entity.get("section", "narrative"))
    text = (
        f"[SECTION={section}] {raw_text[sentence_start:start]} <m> "
        f"{raw_text[start:end]} </m> {raw_text[end:sentence_end]}"
    )
    assertions = set(str(value) for value in entity.get("assertions", []))
    return text, [1.0 if label in assertions else 0.0 for label in ASSERTION_ORDER]


def iter_assertion_examples(rows: Sequence[dict[str, Any]]):
    for row in rows:
        for entity in row.get("entities", []):
            if str(entity.get("type")) in ASSERTION_ALLOWED_TYPES:
                yield assertion_example(row, entity)


def write_training_manifest(
    output_dir: str | Path,
    *,
    task: str,
    source_path: str | Path,
    source_sha256: str,
    base_model: str,
    seed: int,
    examples: int,
    metrics: dict[str, Any],
    artifact_sha256: str,
) -> Path:
    target = Path(output_dir) / "training_manifest.json"
    source_rows = [
        json.loads(line)
        for line in Path(source_path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    provenance = Counter(
        str(row.get("annotation_provenance", "unspecified")) for row in source_rows
    )
    ai_adjudicated = bool(provenance.get("ai_expert_adjudicated"))
    payload = {
        "schema_version": "medical_model_manifest_v1",
        "task": task,
        "source": Path(source_path).as_posix(),
        "source_sha256": source_sha256,
        "base_model": base_model,
        "seed": seed,
        "examples": examples,
        "metrics": metrics,
        "artifact_sha256": artifact_sha256,
        "annotation_provenance": dict(sorted(provenance.items())),
        "release_gate_eligible": not ai_adjudicated,
        "risk_tier": (
            "ai_adjudicated_weak_gold" if ai_adjudicated else "human_or_domain_gold"
        ),
    }
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return target
