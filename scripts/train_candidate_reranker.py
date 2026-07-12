from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.config import load_config
from medical_kb_reasoning.constants import ENTITY_DIAGNOSIS, ENTITY_DRUG
from medical_kb_reasoning.modeling import sha256_path
from medical_kb_reasoning.normalization import BaselineMapper, load_knowledge_base
from medical_kb_reasoning.schemas import Entity
from medical_kb_reasoning.training import dataset_sha256, item_span, load_gold_rows, write_training_manifest
from medical_kb_reasoning.utils.text import find_sentence_span


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fine-tune the ICD/RxNorm candidate cross-encoder.")
    parser.add_argument("--gold", required=True)
    parser.add_argument("--config", default="configs/baseline.yaml")
    parser.add_argument("--output", default="models/phobert_candidate")
    parser.add_argument("--base_model", default="vinai/phobert-base-v2")
    parser.add_argument("--epochs", type=float, default=6.0)
    parser.add_argument("--batch_size", type=int, default=8)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--allow_unreviewed", action="store_true")
    return parser.parse_args()


class _Rows:
    def __init__(self, rows):
        self.rows = rows

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        return self.rows[index]


def main() -> int:
    args = parse_args()
    try:
        from transformers import (
            AutoModelForSequenceClassification,
            AutoTokenizer,
            DataCollatorWithPadding,
            Trainer,
            TrainingArguments,
        )
    except ImportError as exc:
        raise RuntimeError("Run this CLI from the Python 3.12 full environment") from exc
    rows = load_gold_rows(args.gold, allow_unreviewed=args.allow_unreviewed)
    config = load_config(args.config)
    config.setdefault("normalization", {})["use_cross_encoder"] = False
    config["normalization"]["icd_top_k"] = 20
    kb = load_knowledge_base(config)
    mapper = BaselineMapper(kb, config)
    tokenizer = AutoTokenizer.from_pretrained(args.base_model, use_fast=True)
    examples = []
    for row in rows:
        raw_text = str(row["text"])
        for item in row.get("entities", []):
            entity_type = str(item.get("type"))
            if entity_type not in {ENTITY_DIAGNOSIS, ENTITY_DRUG}:
                continue
            start, end = item_span(item)
            sentence_start, sentence_end = find_sentence_span(raw_text, start, end)
            entity = Entity(
                text=raw_text[start:end], start=start, end=end, type=entity_type,
                confidence=1.0, sources=["reviewed_gold"],
            )
            retrieved = (
                mapper.map_icd(entity)
                if entity_type == ENTITY_DIAGNOSIS
                else mapper._map_rxnorm_baseline(entity)
            )
            gold_codes = {str(code) for code in item.get("candidates", [])}
            pool = {candidate.code for candidate in retrieved} | gold_codes
            for code in sorted(pool):
                concept = kb.icd.get(code) if entity_type == ENTITY_DIAGNOSIS else kb.rxnorm.get(code)
                if concept is None:
                    continue
                left = f"{entity.text} [CTX] {raw_text[sentence_start:sentence_end]}"
                if entity_type == ENTITY_DIAGNOSIS:
                    right_values = (concept.canonical_name, concept.description)
                else:
                    right_values = (
                        concept.name,
                        concept.ingredient,
                        concept.strength,
                        concept.dose_form,
                        concept.tty,
                    )
                right = " ".join(value for value in right_values if value)
                encoded = tokenizer(left, right, truncation=True, max_length=256)
                encoded["labels"] = 1 if code in gold_codes else 0
                examples.append(encoded)
    if not examples or len({item["labels"] for item in examples}) < 2:
        raise RuntimeError("Candidate training requires positive and hard-negative ICD pairs")
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    model = AutoModelForSequenceClassification.from_pretrained(
        args.base_model,
        num_labels=2,
        id2label={0: "incorrect", 1: "correct"},
        label2id={"incorrect": 0, "correct": 1},
    )
    training = TrainingArguments(
        output_dir=str(output / "checkpoints"),
        num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch_size,
        gradient_accumulation_steps=2,
        learning_rate=2e-5,
        weight_decay=0.01,
        fp16=True,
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
    metrics = trainer.train().metrics
    trainer.save_model(output)
    tokenizer.save_pretrained(output)
    artifact_hash = sha256_path(output)
    write_training_manifest(
        output,
        task="icd_rxnorm_cross_encoder",
        source_path=args.gold,
        source_sha256=dataset_sha256(args.gold),
        base_model=args.base_model,
        seed=args.seed,
        examples=len(examples),
        metrics=metrics,
        artifact_sha256=artifact_hash,
    )
    print(f"model={output} examples={len(examples)} sha256={artifact_hash}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
