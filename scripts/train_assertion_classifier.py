from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.constants import ASSERTION_ORDER
from medical_kb_reasoning.modeling import sha256_path
from medical_kb_reasoning.training import (
    dataset_sha256,
    iter_assertion_examples,
    load_gold_rows,
    write_training_manifest,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fine-tune the span-context assertion classifier.")
    parser.add_argument("--gold", required=True)
    parser.add_argument("--output", default="models/phobert_assertion")
    parser.add_argument("--base_model", default="vinai/phobert-base-v2")
    parser.add_argument("--epochs", type=float, default=8.0)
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
    rows = load_gold_rows(
        args.gold,
        allow_unreviewed=args.allow_unreviewed,
        allow_ai_adjudicated=args.allow_ai_adjudicated,
    )
    tokenizer = AutoTokenizer.from_pretrained(args.base_model, use_fast=True)
    examples = []
    for text, labels in iter_assertion_examples(rows):
        item = tokenizer(text, truncation=True, max_length=256)
        item["labels"] = labels
        examples.append(item)
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    label2id = {label: index for index, label in enumerate(ASSERTION_ORDER)}
    model = AutoModelForSequenceClassification.from_pretrained(
        args.base_model,
        num_labels=len(ASSERTION_ORDER),
        problem_type="multi_label_classification",
        id2label={index: label for label, index in label2id.items()},
        label2id=label2id,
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
        task="assertion_multilabel",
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
