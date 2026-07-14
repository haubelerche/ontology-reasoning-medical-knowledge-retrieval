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
from medical_kb_reasoning.modeling import load_fast_tokenizer, sha256_path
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
    parser.add_argument("--output", default="models/release_40plus/entity_selector")
    parser.add_argument("--manifest", default=None)
    parser.add_argument(
        "--model_type", choices=("transformer", "char_ngram_nb"), default="transformer"
    )
    parser.add_argument("--base_model", default="models/phobert-base-v2")
    parser.add_argument("--epochs", type=float, default=6.0)
    parser.add_argument("--batch_size", type=int, default=8)
    parser.add_argument("--learning_rate", type=float, default=2e-5)
    parser.add_argument("--max_length", type=int, default=256)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--negative_ratio", type=int, default=5)
    parser.add_argument("--evaluation_batch_size", type=int, default=64)
    parser.add_argument("--minimum_change_precision", type=float, default=0.90)
    parser.add_argument("--minimum_proposal_recall", type=float, default=0.80)
    parser.add_argument("--maximum_mention_overlap", type=float, default=0.20)
    parser.add_argument("--allow_ai_adjudicated", action="store_true")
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
            source = str(item.get("proposal_source") or f"proposal_{root.name}")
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
    calibration = []
    locked = []
    recall = {
        "development_gold": 0,
        "development_hit": 0,
        "development_span_hit": 0,
        "development_typed_hit": 0,
        "calibration_gold": 0,
        "calibration_hit": 0,
        "calibration_span_hit": 0,
        "calibration_typed_hit": 0,
        "locked_gold": 0,
        "locked_hit": 0,
        "locked_span_hit": 0,
        "locked_typed_hit": 0,
    }
    for row in rows:
        raw_text = str(row["text"])
        sections = parser.parse(raw_text)
        gold = {
            (int(item["position"][0]), int(item["position"][1])): str(item["type"])
            for item in row.get("entities", [])
        }
        proposals = _proposal_entities(row, roots)
        proposal_keys = {(item.start, item.end, item.type) for item in proposals}
        proposal_spans = {(item.start, item.end) for item in proposals}
        split = str(row.get("split", "")).lower()
        prefix = (
            "locked"
            if split in {"locked_holdout", "locked_validation", "holdout"}
            else "calibration"
            if split in {"development_calibration", "calibration"}
            else "development"
        )
        recall[f"{prefix}_gold"] += len(gold)
        span_hits = sum((start, end) in proposal_spans for start, end in gold)
        typed_hits = sum(
            (start, end, entity_type) in proposal_keys
            for (start, end), entity_type in gold.items()
        )
        recall[f"{prefix}_hit"] += span_hits
        recall[f"{prefix}_span_hit"] += span_hits
        recall[f"{prefix}_typed_hit"] += typed_hits
        target = (
            locked
            if prefix == "locked"
            else calibration
            if prefix == "calibration"
            else development
        )
        for entity in proposals:
            label = gold.get((entity.start, entity.end), REJECT_LABEL)
            feature = proposal_feature_text(
                entity, raw_text, sections.role_at(entity.start)
            )
            target.append((feature, entity.type, label))
    return development, calibration, locked, recall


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


class _TokenRows:
    def __init__(self, rows):
        self.rows = rows

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        return self.rows[index]


def _balanced_development_examples(examples, *, negative_ratio: int, seed: int):
    positives = [item for item in examples if item[2] != REJECT_LABEL]
    negatives = [item for item in examples if item[2] == REJECT_LABEL]
    if not positives:
        raise RuntimeError("Structured selector training has no positive proposal")

    def rank(item):
        feature, proposed, gold = item
        return sha256(
            f"{seed}:{proposed}:{gold}:{feature}".encode("utf-8")
        ).hexdigest()

    selected_negatives = sorted(negatives, key=rank)[
        : max(1, max(1, negative_ratio) * len(positives))
    ]
    selected = sorted([*positives, *selected_negatives], key=rank)
    return selected, {
        "raw_examples": len(examples),
        "positive_examples": len(positives),
        "available_negative_examples": len(negatives),
        "selected_negative_examples": len(selected_negatives),
        "training_examples": len(selected),
        "negative_ratio": max(1, negative_ratio),
    }


def _transformer_metrics(predictions, threshold: float, type_thresholds=None) -> dict:
    accepted = correct_accepted = gold_positive = correct = 0
    actions: dict[str, dict[str, int]] = {}
    for proposed, gold, label, confidence, action in predictions:
        limit = float((type_thresholds or {}).get(proposed, threshold))
        final = label if confidence >= limit else REJECT_LABEL
        accepted += int(final != REJECT_LABEL)
        correct_accepted += int(final != REJECT_LABEL and final == gold)
        gold_positive += int(gold != REJECT_LABEL)
        correct += int(final == gold)
        bucket = actions.setdefault(action, {"examples": 0, "correct": 0})
        bucket["examples"] += 1
        bucket["correct"] += int(final == gold)
    precision = correct_accepted / max(1, accepted)
    recall = correct_accepted / max(1, gold_positive)
    return {
        "examples": len(predictions),
        "accuracy": correct / max(1, len(predictions)),
        "accepted": accepted,
        "acceptance_precision": precision,
        "proposal_recall": recall,
        "exact_f1": 2 * precision * recall / max(1e-12, precision + recall),
        "actions": {
            key: {**value, "accuracy": value["correct"] / max(1, value["examples"])}
            for key, value in sorted(actions.items())
        },
    }


def _select_transformer_threshold(predictions, minimum_precision: float) -> tuple[float, dict]:
    candidates = []
    for threshold in GRID:
        metrics = _transformer_metrics(predictions, threshold)
        if metrics["accepted"] and metrics["acceptance_precision"] >= minimum_precision:
            candidates.append((metrics["exact_f1"], metrics["proposal_recall"], threshold, metrics))
    if not candidates:
        raise RuntimeError("No transformer threshold satisfies locked acceptance precision")
    _, _, threshold, metrics = max(candidates, key=lambda item: (item[0], item[1], item[2]))
    return threshold, metrics


def _predict_transformer_examples(
    model, tokenizer, examples, *, batch_size: int, max_length: int
):
    import torch

    predictions = []
    model.eval()
    device = next(model.parameters()).device
    labels = [REJECT_LABEL, *sorted(ENTITY_TYPES)]
    for begin in range(0, len(examples), max(1, batch_size)):
        batch_examples = examples[begin : begin + max(1, batch_size)]
        batch = tokenizer(
            [feature for feature, _, _ in batch_examples],
            truncation=True,
            max_length=max_length,
            padding=True,
            return_tensors="pt",
        )
        with torch.no_grad():
            probabilities = torch.softmax(
                model(**{key: value.to(device) for key, value in batch.items()}).logits,
                dim=-1,
            ).cpu()
        for (feature, proposed, gold), row in zip(
            batch_examples, probabilities, strict=True
        ):
            index = int(torch.argmax(row).item())
            action = (
                "REJECT"
                if gold == REJECT_LABEL
                else "REBOUND"
                if "boundary_variant" in feature
                else "KEEP"
                if gold == proposed
                else "RETYPE"
            )
            predictions.append(
                (proposed, gold, labels[index], float(row[index]), action)
            )
    return predictions


def _train_transformer(args, development, calibration, locked, output: Path):
    try:
        import torch
        from transformers import (
            AutoModelForSequenceClassification,
            DataCollatorWithPadding,
            Trainer,
            TrainingArguments,
        )
    except ImportError as exc:
        raise RuntimeError("Transformer selector requires the full Python 3.12 environment") from exc

    labels = [REJECT_LABEL, *sorted(ENTITY_TYPES)]
    label2id = {label: index for index, label in enumerate(labels)}
    tokenizer = load_fast_tokenizer(args.base_model)
    selected_development, sampling = _balanced_development_examples(
        development, negative_ratio=args.negative_ratio, seed=args.seed
    )
    encoded = []
    for feature, _, gold in selected_development:
        item = tokenizer(feature, truncation=True, max_length=args.max_length)
        item["labels"] = label2id[gold]
        encoded.append(item)
    model = AutoModelForSequenceClassification.from_pretrained(
        args.base_model,
        num_labels=len(labels),
        id2label={index: label for label, index in label2id.items()},
        label2id=label2id,
    )
    if model.get_input_embeddings().num_embeddings != len(tokenizer):
        model.resize_token_embeddings(len(tokenizer))
    output.mkdir(parents=True, exist_ok=True)
    training = TrainingArguments(
        output_dir=str(output / "checkpoints"),
        num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch_size,
        gradient_accumulation_steps=2,
        learning_rate=args.learning_rate,
        weight_decay=0.01,
        fp16=torch.cuda.is_available(),
        save_strategy="no",
        logging_steps=10,
        seed=args.seed,
        data_seed=args.seed,
        report_to=[],
    )
    trainer = Trainer(
        model=model,
        args=training,
        train_dataset=_TokenRows(encoded),
        data_collator=DataCollatorWithPadding(tokenizer),
    )
    train_metrics = trainer.train().metrics

    calibration_predictions = _predict_transformer_examples(
        model,
        tokenizer,
        calibration,
        batch_size=args.evaluation_batch_size,
        max_length=args.max_length,
    )
    locked_predictions = _predict_transformer_examples(
        model,
        tokenizer,
        locked,
        batch_size=args.evaluation_batch_size,
        max_length=args.max_length,
    )
    threshold, locked_metrics = _select_transformer_threshold(
        calibration_predictions, args.minimum_change_precision
    )
    type_thresholds = {}
    for entity_type in sorted(ENTITY_TYPES):
        subset = [item for item in calibration_predictions if item[0] == entity_type]
        if len(subset) < 10:
            continue
        try:
            type_thresholds[entity_type] = _select_transformer_threshold(
                subset, args.minimum_change_precision
            )[0]
        except RuntimeError:
            continue
    model.config.selector_threshold = threshold
    model.config.selector_thresholds = type_thresholds
    model.config.selector_actions = ["KEEP", "REJECT", "RETYPE", "REBOUND"]
    model.config.selector_max_length = args.max_length
    trainer.save_model(output)
    tokenizer.save_pretrained(output)
    train_metrics["sampling"] = sampling
    calibration_metrics = _transformer_metrics(
        calibration_predictions, threshold, type_thresholds
    )
    locked_metrics = _transformer_metrics(
        locked_predictions, threshold, type_thresholds
    )
    return (
        threshold,
        type_thresholds,
        calibration_metrics,
        locked_metrics,
        train_metrics,
    )


def main() -> int:
    args = parse_args()
    gold_path = Path(args.gold)
    rows = _rows(gold_path)
    for row in rows:
        if str(row.get("review_status", "")).lower() not in APPROVED_STATUS:
            raise RuntimeError(f"Record is not adjudicated: {row.get('record_id')}")
        provenance = str(row.get("annotation_provenance", "")).lower()
        allowed = set(APPROVED_PROVENANCE)
        if args.allow_ai_adjudicated:
            allowed.add("ai_expert_adjudicated")
        if provenance not in allowed:
            raise RuntimeError(f"Record lacks human provenance: {row.get('record_id')}")
    ai_adjudicated = any(
        str(row.get("annotation_provenance", "")).lower() == "ai_expert_adjudicated"
        for row in rows
    )
    audit = audit_split_leakage(rows)
    enforce_split_contract(audit, maximum_mention_overlap=args.maximum_mention_overlap)
    roots = [Path(value) for value in args.proposal_dir]
    development, calibration, locked, recall = _examples(rows, roots)
    if not development or not calibration or not locked:
        raise RuntimeError(
            "Model training, development calibration, and locked examples are required"
        )
    for split in ("development", "locked"):
        value = recall[f"{split}_hit"] / max(1, recall[f"{split}_gold"])
        if value < args.minimum_proposal_recall:
            raise RuntimeError(
                f"{split} proposal recall is below gate: {value:.3f} < {args.minimum_proposal_recall:.3f}"
            )
    target = Path(args.output)
    gold_hash = sha256(gold_path.read_bytes()).hexdigest()
    train_metrics: dict = {}
    calibration_metrics: dict = {}
    if args.model_type == "transformer":
        (
            threshold,
            type_thresholds,
            calibration_metrics,
            locked_metrics,
            train_metrics,
        ) = _train_transformer(args, development, calibration, locked, target)
        artifact_hash = sha256_path(target)
    else:
        model = train_char_ngram_nb(
            [feature for feature, _, _ in development],
            [gold for _, _, gold in development],
        )
        threshold, calibration_metrics = _select_threshold(
            model, calibration, args.minimum_change_precision
        )
        type_thresholds = {}
        for entity_type in sorted(ENTITY_TYPES):
            subset = [item for item in calibration if item[1] == entity_type]
            if len(subset) < 10:
                continue
            try:
                type_thresholds[entity_type] = _select_threshold(
                    model, subset, args.minimum_change_precision
                )[0]
            except RuntimeError:
                continue
        locked_metrics = _score(model, locked, threshold, type_thresholds)
        model["selected_threshold"] = threshold
        model["selected_thresholds"] = type_thresholds
        model["split_audit"] = audit.to_dict()
        model["gold_sha256"] = gold_hash
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("wb") as handle:
            pickle.dump(model, handle, protocol=pickle.HIGHEST_PROTOCOL)
        artifact_hash = sha256_path(target)
    manifest = {
        "schema_version": "structured_entity_selector_v3",
        "model_type": args.model_type,
        "actions": ["KEEP", "REJECT", "RETYPE", "REBOUND"],
        "artifact": str(target.resolve()),
        "artifact_sha256": artifact_hash,
        "gold_sha256": gold_hash,
        "base_model": args.base_model if args.model_type == "transformer" else None,
        "max_length": args.max_length if args.model_type == "transformer" else None,
        "proposal_dirs": [str(path.resolve()) for path in roots],
        "proposal_recall": recall,
        "split_audit": audit.to_dict(),
        "threshold": threshold,
        "type_thresholds": type_thresholds,
        "development_examples": len(development),
        "calibration_examples": len(calibration),
        "calibration_metrics": calibration_metrics,
        "locked_metrics": locked_metrics,
        "training_metrics": train_metrics,
        "release_gate_passed": not ai_adjudicated,
        "release_gate_eligible": not ai_adjudicated,
        "risk_tier": (
            "ai_adjudicated_weak_gold" if ai_adjudicated else "human_or_domain_gold"
        ),
    }
    manifest_path = (
        Path(args.manifest)
        if args.manifest
        else (target / "training_manifest.json" if target.is_dir() else target.with_suffix(".manifest.json"))
    )
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
