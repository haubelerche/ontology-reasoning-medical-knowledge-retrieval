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
sys.path.insert(0, str(ROOT / "scripts"))

from medical_kb_reasoning.constants import ENTITY_TYPES
from medical_kb_reasoning.extraction.learned_verifier import (
    REJECT_LABEL,
    predict_char_ngram_nb,
    proposal_feature_text,
    should_abstain_from_change,
    train_char_ngram_nb,
)
from medical_kb_reasoning.extraction.sections import ClinicalSectionParser
from medical_kb_reasoning.schemas import Entity
from medical_kb_reasoning.utils.text import normalize_for_match
from medical_kb_reasoning.review_contract import audit_split_leakage, enforce_split_contract
from train_proposal_verifier import build_training_examples


DECISIONS = {"KEEP", "RETYPE", "REJECT"}
DECISION_ALIASES = {
    "ACCEPT": "KEEP",
    "CORRECT_TYPE": "RETYPE",
    "REJECT": "REJECT",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Train and gate a proposal verifier from an active review packet."
    )
    parser.add_argument("--review_packet", required=True)
    parser.add_argument("--output", default="models/reviewed_proposal_verifier.pkl")
    parser.add_argument("--manifest", default=None)
    parser.add_argument("--minimum_change_precision", type=float, default=0.90)
    parser.add_argument("--minimum_long_gain_points", type=float, default=5.0)
    parser.add_argument("--maximum_mention_overlap", type=float, default=0.20)
    parser.add_argument("--allow_weak_labels", action="store_true")
    parser.add_argument(
        "--v1_gold", default="data/dev/reviewed_v1/locked_holdout.jsonl"
    )
    parser.add_argument(
        "--v1_proposal_dir", default="outputs/reviewed_holdout_baseline"
    )
    return parser.parse_args()


def _rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _examples(rows: list[dict]) -> tuple[list[tuple[str, str, str]], list[tuple[str, str, str]]]:
    parser = ClinicalSectionParser()
    train: list[tuple[str, str, str]] = []
    locked: list[tuple[str, str, str]] = []
    for row in rows:
        raw_text = str(row["text"])
        sections = parser.parse(raw_text)
        target = locked if row["split"] == "locked_validation" else train
        for item in row.get("proposals", []):
            raw_decision = str(item.get("decision", "")).strip().upper()
            decision = DECISION_ALIASES.get(raw_decision, raw_decision)
            if decision not in DECISIONS:
                raise RuntimeError(
                    f"Unreviewed proposal: {row['record_id']}/{item.get('proposal_id')}"
                )
            start, end = (int(value) for value in item["position"])
            if raw_text[start:end] != item.get("text"):
                raise RuntimeError(f"Invalid reviewed span: {row['record_id']}/{item}")
            proposed = str(item["proposed_type"])
            corrected = item.get("corrected_type")
            if decision == "RETYPE":
                if corrected not in ENTITY_TYPES or corrected == proposed:
                    raise RuntimeError(f"Invalid RETYPE decision: {row['record_id']}/{item}")
                gold = str(corrected)
            elif decision == "REJECT":
                gold = REJECT_LABEL
            else:
                if corrected not in {None, ""}:
                    raise RuntimeError(f"KEEP must not set corrected_type: {row['record_id']}")
                gold = proposed
            entity = Entity(
                text=raw_text[start:end],
                start=start,
                end=end,
                type=proposed,
                confidence=0.5,
                sources=sorted(str(value) for value in item.get("source_types", {})),
            )
            feature = proposal_feature_text(entity, raw_text, sections.role_at(start))
            target.append((feature, proposed, gold))
    return train, locked


def _score(
    model: dict,
    examples: list[tuple[str, str, str]],
    threshold: float,
) -> dict[str, float | int]:
    baseline_correct = 0
    final_correct = 0
    changes = 0
    correct_changes = 0
    for feature, proposed, gold in examples:
        predicted, confidence = predict_char_ngram_nb(model, feature)
        mention_match = re.search(r"\[mention\]\s+(.*?)\s+\[right\]", feature)
        mention = mention_match.group(1) if mention_match else ""
        source_match = re.search(r"\[source\]\s+(.*?)\s+\[left\]", feature)
        sources = source_match.group(1).split() if source_match else []
        if should_abstain_from_change(proposed, mention, predicted, sources):
            confidence = -1.0
        final = predicted if confidence >= threshold else proposed
        baseline_correct += int(proposed == gold)
        final_correct += int(final == gold)
        if final != proposed:
            changes += 1
            correct_changes += int(final == gold)
    total = max(1, len(examples))
    return {
        "examples": len(examples),
        "baseline_accuracy": baseline_correct / total,
        "final_accuracy": final_correct / total,
        "gain_points": 100.0 * (final_correct - baseline_correct) / total,
        "changes": changes,
        "correct_changes": correct_changes,
        "change_precision": correct_changes / max(1, changes),
    }


def _proposed_from_feature(feature: str) -> str:
    match = re.search(r"\[type\]\s+(\S+)", feature)
    if not match:
        raise RuntimeError(f"Feature lacks proposal type: {feature[:100]}")
    normalized = match.group(1)
    mapping = {
        normalize_for_match(value, fold_diacritics=True): value for value in ENTITY_TYPES
    }
    if normalized not in mapping:
        raise RuntimeError(f"Unknown normalized proposal type: {normalized}")
    return mapping[normalized]


def main() -> int:
    args = parse_args()
    packet = Path(args.review_packet)
    rows = _rows(packet)
    weak_rows = [
        str(row.get("record_id", ""))
        for row in rows
        if str(row.get("annotation_provenance", "")).lower()
        not in {"human_full_gold", "human_adjudicated", "domain_reviewed"}
    ]
    if weak_rows and not args.allow_weak_labels:
        raise RuntimeError(
            "Release training refuses weak or missing annotation provenance; "
            f"first records: {', '.join(weak_rows[:5])}"
        )
    split_audit = audit_split_leakage(rows)
    enforce_split_contract(
        split_audit,
        maximum_mention_overlap=args.maximum_mention_overlap,
    )
    train, locked = _examples(rows)
    if not train or not locked:
        raise RuntimeError("Both train and locked_validation reviewed examples are required")
    model = train_char_ngram_nb(
        [feature for feature, _, _ in train],
        [gold for _, _, gold in train],
    )
    candidates: list[tuple[tuple[float, int, float], float, dict]] = []
    for step in range(50, 100):
        threshold = step / 100.0
        metrics = _score(model, locked, threshold)
        if (
            metrics["changes"] >= 5
            and metrics["change_precision"] >= args.minimum_change_precision
        ):
            key = (
                float(metrics["final_accuracy"]),
                int(metrics["correct_changes"]),
                threshold,
            )
            candidates.append((key, threshold, metrics))
    if not candidates:
        raise RuntimeError("No threshold reaches the minimum locked change precision")
    _, threshold, locked_metrics = max(candidates, key=lambda item: item[0])
    if float(locked_metrics["gain_points"]) < args.minimum_long_gain_points:
        raise RuntimeError(
            f"Long validation gain is below gate: {locked_metrics['gain_points']:.3f}"
        )

    v1_features, v1_labels = build_training_examples(
        _rows(Path(args.v1_gold)), Path(args.v1_proposal_dir)
    )
    v1_examples = [
        (feature, _proposed_from_feature(feature), label)
        for feature, label in zip(v1_features, v1_labels, strict=True)
    ]
    v1_metrics = _score(model, v1_examples, threshold)
    if float(v1_metrics["gain_points"]) < -1.0:
        raise RuntimeError(
            f"V1 regression exceeds one point: {v1_metrics['gain_points']:.3f}"
        )

    model["selected_threshold"] = threshold
    model["review_packet_sha256"] = sha256(packet.read_bytes()).hexdigest()
    model["split_audit"] = split_audit.to_dict()
    model["weak_labels_allowed"] = bool(args.allow_weak_labels)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("wb") as handle:
        pickle.dump(model, handle, protocol=pickle.HIGHEST_PROTOCOL)
    artifact_hash = sha256(target.read_bytes()).hexdigest()
    manifest_path = Path(args.manifest) if args.manifest else target.with_suffix(".manifest.json")
    manifest = {
        "schema_version": "reviewed_proposal_verifier_v2",
        "artifact": str(target.resolve()),
        "artifact_sha256": artifact_hash,
        "review_packet_sha256": model["review_packet_sha256"],
        "threshold": threshold,
        "train_examples": len(train),
        "locked_metrics": locked_metrics,
        "v1_metrics": v1_metrics,
        "split_audit": split_audit.to_dict(),
        "weak_labels_allowed": bool(args.allow_weak_labels),
        "release_gate_passed": True,
    }
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
