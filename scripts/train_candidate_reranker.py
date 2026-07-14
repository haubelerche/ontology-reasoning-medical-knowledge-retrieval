from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.config import load_config
from medical_kb_reasoning.constants import ENTITY_DIAGNOSIS, ENTITY_DRUG
from medical_kb_reasoning.modeling import load_fast_tokenizer, sha256_path
from medical_kb_reasoning.normalization import BaselineMapper, load_knowledge_base
from medical_kb_reasoning.schemas import Entity
from medical_kb_reasoning.training import dataset_sha256, item_span, load_gold_rows
from medical_kb_reasoning.utils.text import find_sentence_span


LOCKED_SPLITS = {"locked_holdout", "locked_validation", "holdout"}
CALIBRATION_SPLITS = {"development_calibration", "calibration"}
THRESHOLD_GRID = tuple(value / 100 for value in range(30, 96, 2))
MARGIN_GRID = (0.00, 0.02, 0.05, 0.08, 0.12)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Train and candidate-Jaccard-calibrate an ICD/RxNorm cross-encoder."
    )
    parser.add_argument("--gold", required=True)
    parser.add_argument("--config", default="configs/baseline.yaml")
    parser.add_argument("--output", default="models/release_40plus/candidate_reranker")
    parser.add_argument("--base_model", default="models/phobert-base-v2")
    parser.add_argument("--epochs", type=float, default=6.0)
    parser.add_argument("--batch_size", type=int, default=8)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--allow_unreviewed", action="store_true")
    parser.add_argument("--allow_ai_adjudicated", action="store_true")
    return parser.parse_args()


class _Rows:
    def __init__(self, rows):
        self.rows = rows

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        return self.rows[index]


def _pair_rows(rows, mapper, kb):
    groups = []
    for row in rows:
        raw_text = str(row["text"])
        split = str(row.get("split", "development")).lower()
        for item in row.get("entities", []):
            entity_type = str(item.get("type"))
            if entity_type not in {ENTITY_DIAGNOSIS, ENTITY_DRUG}:
                continue
            start, end = item_span(item)
            sentence_start, sentence_end = find_sentence_span(raw_text, start, end)
            entity = Entity(
                text=raw_text[start:end],
                start=start,
                end=end,
                type=entity_type,
                confidence=1.0,
                sources=["reviewed_gold"],
            )
            retrieved = (
                mapper.map_icd(entity)
                if entity_type == ENTITY_DIAGNOSIS
                else mapper._map_rxnorm_baseline(entity)
            )
            gold_codes = {str(code) for code in item.get("candidates", [])}
            retrieved_codes = {candidate.code for candidate in retrieved}
            pool = (
                retrieved_codes
                if split in (LOCKED_SPLITS | CALIBRATION_SPLITS)
                else retrieved_codes | gold_codes
            )
            pairs = []
            for code in sorted(pool):
                concept = kb.icd.get(code) if entity_type == ENTITY_DIAGNOSIS else kb.rxnorm.get(code)
                if concept is None:
                    continue
                left = (
                    f"[TYPE={entity_type}] [SECTION={item.get('section', 'narrative')}] "
                    f"{entity.text} [CTX] {raw_text[sentence_start:sentence_end]}"
                )
                right_values = (
                    (concept.canonical_name, concept.description)
                    if entity_type == ENTITY_DIAGNOSIS
                    else (
                        concept.name,
                        concept.ingredient,
                        concept.strength,
                        concept.dose_form,
                        concept.tty,
                    )
                )
                pairs.append(
                    {
                        "code": code,
                        "left": left,
                        "right": " ".join(value for value in right_values if value),
                        "label": int(code in gold_codes),
                    }
                )
            groups.append(
                {
                    "record_id": str(row["record_id"]),
                    "entity_type": entity_type,
                    "split": split,
                    "gold_codes": sorted(gold_codes),
                    "retrieved_codes": sorted(retrieved_codes),
                    "gold_retrieved": len(gold_codes & retrieved_codes),
                    "pairs": pairs,
                }
            )
    return groups


def _selected_codes(scored, threshold: float, margin: float, entity_type: str) -> set[str]:
    ranked = sorted(
        ((pair["code"], float(pair["probability"])) for pair in scored if pair["probability"] >= threshold),
        key=lambda item: (-item[1], item[0]),
    )
    if not ranked:
        return set()
    selected = [ranked[0]]
    if len(ranked) > 1 and ranked[0][1] - ranked[1][1] <= margin:
        if entity_type != ENTITY_DIAGNOSIS or ranked[0][0].split(".", 1)[0] == ranked[1][0].split(".", 1)[0]:
            selected.append(ranked[1])
    return {code for code, _ in selected}


def _jaccard(left: set[str], right: set[str]) -> float:
    return len(left & right) / len(left | right) if left or right else 1.0


def _calibrate(groups, entity_type: str | None = None):
    subset = [group for group in groups if entity_type is None or group["entity_type"] == entity_type]
    if not subset:
        raise RuntimeError(f"No locked candidate groups for {entity_type or 'global'} calibration")
    candidates = []
    for threshold in THRESHOLD_GRID:
        for margin in MARGIN_GRID:
            scores = []
            exact = 0
            for group in subset:
                predicted = _selected_codes(group["pairs"], threshold, margin, group["entity_type"])
                gold = set(group["gold_codes"])
                scores.append(_jaccard(gold, predicted))
                exact += int(gold == predicted)
            candidates.append((sum(scores) / len(scores), exact / len(scores), threshold, margin))
    jaccard, exact, threshold, margin = max(
        candidates, key=lambda item: (item[0], item[1], item[2], -item[3])
    )
    return {
        "groups": len(subset),
        "candidate_jaccard": jaccard,
        "exact_set_accuracy": exact,
        "threshold": threshold,
        "ambiguity_margin": margin,
    }


def _evaluate_calibrated(groups, global_policy: dict, per_type: dict) -> dict:
    scores = []
    exact = 0
    for group in groups:
        policy = per_type.get(group["entity_type"], global_policy)
        predicted = _selected_codes(
            group["pairs"],
            float(policy["threshold"]),
            float(policy["ambiguity_margin"]),
            group["entity_type"],
        )
        gold = set(group["gold_codes"])
        scores.append(_jaccard(gold, predicted))
        exact += int(gold == predicted)
    return {
        "groups": len(groups),
        "candidate_jaccard": sum(scores) / max(1, len(scores)),
        "exact_set_accuracy": exact / max(1, len(groups)),
    }


def main() -> int:
    args = parse_args()
    try:
        import torch
        from transformers import (
            AutoModelForSequenceClassification,
            DataCollatorWithPadding,
            Trainer,
            TrainingArguments,
        )
    except ImportError as exc:
        raise RuntimeError("Run this CLI from the Python 3.12 full environment") from exc

    rows = load_gold_rows(
        args.gold,
        allow_unreviewed=args.allow_unreviewed,
        allow_ai_adjudicated=args.allow_ai_adjudicated,
    )
    config = load_config(args.config)
    config.setdefault("normalization", {})["use_cross_encoder"] = False
    config["normalization"]["icd_top_k"] = 20
    config["normalization"]["rxnorm_exact_top_k"] = 20
    config["normalization"]["rxnorm_ambiguous_top_k"] = 20
    kb = load_knowledge_base(config)
    groups = _pair_rows(rows, BaselineMapper(kb, config), kb)
    development = [
        group
        for group in groups
        if group["split"] not in (LOCKED_SPLITS | CALIBRATION_SPLITS)
    ]
    calibration = [group for group in groups if group["split"] in CALIBRATION_SPLITS]
    locked = [group for group in groups if group["split"] in LOCKED_SPLITS]
    if not development or not calibration or not locked:
        raise RuntimeError(
            "Candidate training requires model_training, development_calibration, and locked_holdout records"
        )

    tokenizer = load_fast_tokenizer(args.base_model)
    examples = []
    for group in development:
        for pair in group["pairs"]:
            item = tokenizer(pair["left"], pair["right"], truncation=True, max_length=256)
            item["labels"] = pair["label"]
            examples.append(item)
    if not examples or len({item["labels"] for item in examples}) < 2:
        raise RuntimeError("Candidate training requires positive and hard-negative pairs")

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    model = AutoModelForSequenceClassification.from_pretrained(
        args.base_model,
        num_labels=2,
        id2label={0: "incorrect", 1: "correct"},
        label2id={"incorrect": 0, "correct": 1},
    )
    if model.get_input_embeddings().num_embeddings != len(tokenizer):
        model.resize_token_embeddings(len(tokenizer))
    training = TrainingArguments(
        output_dir=str(output / "checkpoints"),
        num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch_size,
        gradient_accumulation_steps=2,
        learning_rate=2e-5,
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
        train_dataset=_Rows(examples),
        data_collator=DataCollatorWithPadding(tokenizer),
    )
    training_metrics = trainer.train().metrics

    model.eval()
    device = next(model.parameters()).device
    for group in [*calibration, *locked]:
        for pair in group["pairs"]:
            encoded = tokenizer(
                pair["left"], pair["right"], truncation=True, max_length=256, return_tensors="pt"
            )
            with torch.no_grad():
                logits = model(**{key: value.to(device) for key, value in encoded.items()}).logits[0]
                pair["probability"] = float(torch.softmax(logits, dim=-1)[-1].cpu())

    global_calibration = _calibrate(calibration)
    per_type = {
        entity_type: _calibrate(calibration, entity_type)
        for entity_type in (ENTITY_DIAGNOSIS, ENTITY_DRUG)
        if any(group["entity_type"] == entity_type for group in calibration)
    }
    locked_metrics = _evaluate_calibrated(locked, global_calibration, per_type)
    model.config.candidate_threshold = global_calibration["threshold"]
    model.config.candidate_thresholds = {
        key: value["threshold"] for key, value in per_type.items()
    }
    model.config.candidate_ambiguity_margin = global_calibration["ambiguity_margin"]
    model.config.candidate_ambiguity_margins = {
        key: value["ambiguity_margin"] for key, value in per_type.items()
    }
    trainer.save_model(output)
    tokenizer.save_pretrained(output)
    artifact_hash = sha256_path(output)
    provenance = sorted({str(row.get("annotation_provenance", "")) for row in rows})
    release_eligible = "ai_expert_adjudicated" not in provenance
    manifest = {
        "schema_version": "candidate_reranker_v2",
        "task": "icd_rxnorm_candidate_jaccard_reranker",
        "source": str(Path(args.gold).resolve()),
        "source_sha256": dataset_sha256(args.gold),
        "base_model": args.base_model,
        "artifact_sha256": artifact_hash,
        "seed": args.seed,
        "development_records": len({group["record_id"] for group in development}),
        "calibration_records": len({group["record_id"] for group in calibration}),
        "locked_records": len({group["record_id"] for group in locked}),
        "training_pairs": len(examples),
        "training_metrics": training_metrics,
        "retrieval_coverage": {
            split_name: {
                entity_type: (
                    sum(group["gold_retrieved"] for group in split_groups if group["entity_type"] == entity_type)
                    / max(
                        1,
                        sum(
                            len(group["gold_codes"])
                            for group in split_groups
                            if group["entity_type"] == entity_type
                        ),
                    )
                )
                for entity_type in (ENTITY_DIAGNOSIS, ENTITY_DRUG)
            }
            for split_name, split_groups in (
                ("model_training", development),
                ("development_calibration", calibration),
                ("locked_holdout", locked),
            )
        },
        "calibration": {"global": global_calibration, "per_type": per_type},
        "locked_metrics": locked_metrics,
        "policy": {"max_candidates": 2, "preserve_on_abstain": False, "same_family_only": True},
        "annotation_provenance": provenance,
        "release_gate_eligible": release_eligible,
        "risk_tier": "human_or_domain_gold" if release_eligible else "ai_adjudicated_weak_gold",
    }
    (output / "training_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(manifest, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
