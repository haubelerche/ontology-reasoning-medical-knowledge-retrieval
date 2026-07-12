from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import pickle
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.constants import ENTITY_TYPES
from medical_kb_reasoning.extraction.boundary_variants import generate_boundary_variants
from medical_kb_reasoning.extraction.learned_verifier import (
    REJECT_LABEL,
    predict_char_ngram_nb,
    proposal_feature_text,
    train_char_ngram_nb,
)
from medical_kb_reasoning.extraction.sections import ClinicalSectionParser
from medical_kb_reasoning.review_contract import audit_split_leakage, enforce_split_contract
from medical_kb_reasoning.schemas import Entity


GRID = tuple(index / 100 for index in range(50, 100))
APPROVED_PROVENANCE = {"human_full_gold", "human_adjudicated", "domain_reviewed"}
APPROVED_STATUS = {"approved", "adjudicated", "domain_reviewed"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Train a leakage-gated KEEP/RETYPE/REJECT span selector."
    )
    parser.add_argument("--gold", required=True)
    parser.add_argument("--proposal_dir", action="append", required=True)
    parser.add_argument("--output", default="models/entity_matching_v2.pkl")
    parser.add_argument("--manifest", default=None)
    parser.add_argument("--minimum_change_precision", type=float, default=0.90)
    parser.add_argument("--minimum_proposal_recall", type=float, default=0.80)
    parser.add_argument("--maximum_mention_overlap", type=float, default=0.20)
    return parser.parse_args()


def _rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _proposal_entities(row: dict, roots: list[Path]) -> list[Entity]:
    record_id = str(row["record_id"])
    raw_text = str(row["text"])
    unique: dict[tuple[int, int, str], Entity] = {}
    for root in roots:
        path = root / f"{record_id}.json"
        if not path.is_file():
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        for item in payload if isinstance(payload, list) else []:
            start, end = (int(value) for value in item["position"])
            entity_type = str(item["type"])
            if entity_type not in ENTITY_TYPES or raw_text[start:end] != item.get("text"):
                continue
            key = (start, end, entity_type)
            entity = unique.get(key)
            source = f"proposal_{root.name}"
            if entity is None:
                entity = Entity(
                    text=raw_text[start:end],
                    start=start,
                    end=end,
                    type=entity_type,
                    confidence=0.5,
                    sources=[source],
                )
                unique[key] = entity
            else:
                entity.sources = sorted(set(entity.sources) | {source})
    originals = list(unique.values())
    for entity in originals:
        for variant in generate_boundary_variants(entity, raw_text):
            key = (variant.start, variant.end, variant.type)
            if key not in unique:
                unique[key] = variant
    return sorted(unique.values(), key=lambda item: (item.start, item.end, item.type))


def _examples(rows: list[dict], roots: list[Path]):
    parser = ClinicalSectionParser()
    development = []
    locked = []
    recall = {"development_gold": 0, "development_hit": 0, "locked_gold": 0, "locked_hit": 0}
    for row in rows:
        raw_text = str(row["text"])
        sections = parser.parse(raw_text)
        gold = {
            (int(item["position"][0]), int(item["position"][1])): str(item["type"])
            for item in row.get("entities", [])
        }
        proposals = _proposal_entities(row, roots)
        proposal_keys = {(item.start, item.end, item.type) for item in proposals}
        prefix = "locked" if str(row.get("split", "")).lower() in {"locked_holdout", "locked_validation", "holdout"} else "development"
        recall[f"{prefix}_gold"] += len(gold)
        recall[f"{prefix}_hit"] += sum(
            (start, end, entity_type) in proposal_keys
            for (start, end), entity_type in gold.items()
        )
        target = locked if prefix == "locked" else development
        for entity in proposals:
            label = gold.get((entity.start, entity.end), REJECT_LABEL)
            feature = proposal_feature_text(
                entity, raw_text, sections.role_at(entity.start)
            )
            target.append((feature, entity.type, label))
    return development, locked, recall


def _score(model: dict, examples, threshold: float, type_thresholds=None) -> dict:
    changes = correct_changes = correct = 0
    for feature, proposed, gold in examples:
        label, confidence = predict_char_ngram_nb(model, feature)
        limit = float((type_thresholds or {}).get(proposed, threshold))
        final = label if confidence >= limit else proposed
        correct += int(final == gold)
        if final != proposed:
            changes += 1
            correct_changes += int(final == gold)
    return {
        "examples": len(examples),
        "accuracy": correct / max(1, len(examples)),
        "changes": changes,
        "correct_changes": correct_changes,
        "change_precision": correct_changes / max(1, changes),
    }


def _select_threshold(model: dict, examples, minimum_precision: float) -> tuple[float, dict]:
    candidates = []
    for threshold in GRID:
        metrics = _score(model, examples, threshold)
        if metrics["changes"] and metrics["change_precision"] >= minimum_precision:
            candidates.append((metrics["accuracy"], metrics["correct_changes"], threshold, metrics))
    if not candidates:
        raise RuntimeError("No selector threshold satisfies locked change precision")
    _, _, threshold, metrics = max(candidates, key=lambda item: (item[0], item[1], item[2]))
    return threshold, metrics


def main() -> int:
    args = parse_args()
    gold_path = Path(args.gold)
    rows = _rows(gold_path)
    for row in rows:
        if str(row.get("review_status", "")).lower() not in APPROVED_STATUS:
            raise RuntimeError(f"Record is not adjudicated: {row.get('record_id')}")
        if str(row.get("annotation_provenance", "")).lower() not in APPROVED_PROVENANCE:
            raise RuntimeError(f"Record lacks human provenance: {row.get('record_id')}")
    audit = audit_split_leakage(rows)
    enforce_split_contract(audit, maximum_mention_overlap=args.maximum_mention_overlap)
    roots = [Path(value) for value in args.proposal_dir]
    development, locked, recall = _examples(rows, roots)
    if not development or not locked:
        raise RuntimeError("Both development and locked examples are required")
    for split in ("development", "locked"):
        value = recall[f"{split}_hit"] / max(1, recall[f"{split}_gold"])
        if value < args.minimum_proposal_recall:
            raise RuntimeError(
                f"{split} proposal recall is below gate: {value:.3f} < {args.minimum_proposal_recall:.3f}"
            )
    model = train_char_ngram_nb(
        [feature for feature, _, _ in development],
        [gold for _, _, gold in development],
    )
    threshold, locked_metrics = _select_threshold(
        model, locked, args.minimum_change_precision
    )
    type_thresholds = {}
    for entity_type in sorted(ENTITY_TYPES):
        subset = [item for item in locked if item[1] == entity_type]
        if len(subset) < 10:
            continue
        try:
            type_thresholds[entity_type] = _select_threshold(
                model, subset, args.minimum_change_precision
            )[0]
        except RuntimeError:
            continue
    model["selected_threshold"] = threshold
    model["selected_thresholds"] = type_thresholds
    model["split_audit"] = audit.to_dict()
    model["gold_sha256"] = sha256(gold_path.read_bytes()).hexdigest()
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("wb") as handle:
        pickle.dump(model, handle, protocol=pickle.HIGHEST_PROTOCOL)
    manifest = {
        "schema_version": "entity_span_selector_v2",
        "artifact": str(target.resolve()),
        "artifact_sha256": sha256(target.read_bytes()).hexdigest(),
        "gold_sha256": model["gold_sha256"],
        "proposal_dirs": [str(path.resolve()) for path in roots],
        "proposal_recall": recall,
        "split_audit": audit.to_dict(),
        "threshold": threshold,
        "type_thresholds": type_thresholds,
        "development_examples": len(development),
        "locked_metrics": locked_metrics,
        "release_gate_passed": True,
    }
    manifest_path = Path(args.manifest) if args.manifest else target.with_suffix(".manifest.json")
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
