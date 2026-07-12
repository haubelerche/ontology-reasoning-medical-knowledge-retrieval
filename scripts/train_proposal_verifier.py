from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import pickle
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.constants import ENTITY_TYPES
from medical_kb_reasoning.extraction.learned_verifier import (
    REJECT_LABEL,
    proposal_feature_text,
    train_char_ngram_nb,
)
from medical_kb_reasoning.extraction.sections import ClinicalSectionParser
from medical_kb_reasoning.schemas import Entity


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Train a local proposal validity/type classifier from reviewed gold."
    )
    parser.add_argument("--gold", required=True)
    parser.add_argument("--proposal_dir", required=True)
    parser.add_argument("--output", default="models/proposal_verifier.pkl")
    parser.add_argument("--allow_unreviewed", action="store_true")
    return parser.parse_args()


def _rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _span(item: dict) -> tuple[int, int]:
    if "position" in item:
        return int(item["position"][0]), int(item["position"][1])
    return int(item["start"]), int(item["end"])


def build_training_examples(
    gold_rows: list[dict], proposal_dir: Path
) -> tuple[list[str], list[str]]:
    section_parser = ClinicalSectionParser()
    features: list[str] = []
    labels: list[str] = []
    for row in gold_rows:
        record_id, raw_text = str(row["record_id"]), str(row["text"])
        gold = list(row.get("entities", []))
        by_span = {_span(item): str(item["type"]) for item in gold}
        proposals = json.loads((proposal_dir / f"{record_id}.json").read_text(encoding="utf-8"))
        sections = section_parser.parse(raw_text)
        seen: set[tuple[int, int]] = set()
        for item in proposals:
            start, end = _span(item)
            entity = Entity(
                text=raw_text[start:end],
                start=start,
                end=end,
                type=str(item["type"]),
                confidence=0.5,
                sources=["training_proposal"],
            )
            features.append(proposal_feature_text(entity, raw_text, sections.role_at(start)))
            labels.append(by_span.get((start, end), REJECT_LABEL))
            seen.add((start, end))
        for item in gold:
            start, end = _span(item)
            if (start, end) in seen:
                continue
            entity = Entity(
                text=raw_text[start:end],
                start=start,
                end=end,
                type=str(item["type"]),
                confidence=1.0,
                sources=["gold_span"],
            )
            features.append(proposal_feature_text(entity, raw_text, sections.role_at(start)))
            labels.append(str(item["type"]))
    return features, labels


def main() -> int:
    args = parse_args()
    gold = _rows(Path(args.gold))
    pending = [
        str(row.get("record_id"))
        for row in gold
        if str(row.get("review_status", "")).lower()
        not in {"domain_reviewed", "adjudicated", "approved"}
    ]
    if pending and not args.allow_unreviewed:
        raise RuntimeError(f"Refusing unreviewed gold: {len(pending)} pending records")
    features, labels = build_training_examples(gold, Path(args.proposal_dir))
    invalid_labels = set(labels) - set(ENTITY_TYPES) - {REJECT_LABEL}
    if invalid_labels:
        raise RuntimeError(f"Invalid training labels: {sorted(invalid_labels)}")
    if len(set(labels)) < 2 or not features:
        raise RuntimeError("Training requires reviewed positive and negative proposal examples")
    artifact = train_char_ngram_nb(features, labels)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("wb") as handle:
        pickle.dump(artifact, handle, protocol=pickle.HIGHEST_PROTOCOL)
    print(
        f"model={target} examples={len(labels)} "
        f"labels={json.dumps(Counter(labels), ensure_ascii=True, sort_keys=True)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
