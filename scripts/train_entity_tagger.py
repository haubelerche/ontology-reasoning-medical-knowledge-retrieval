from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.modeling import encode_with_word_offsets, sha256_path
from medical_kb_reasoning.training import (
    BIO_LABELS,
    bio_labels_for_offsets,
    dataset_sha256,
    load_gold_rows,
    write_training_manifest,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fine-tune PhoBERT BIO entity extraction.")
    parser.add_argument("--gold", required=True)
    parser.add_argument("--output", default="models/phobert_entity")
    parser.add_argument("--base_model", default="vinai/phobert-base-v2")
    parser.add_argument("--epochs", type=float, default=8.0)
    parser.add_argument("--batch_size", type=int, default=4)
    parser.add_argument("--review_weight", type=int, default=3)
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


def _class_weights(examples, label_count: int):
    import math
    import torch

    counts = [0] * label_count
    for item in examples:
        for label in item["labels"]:
            if label >= 0:
                counts[label] += 1
    total = sum(counts)
    weights = [math.sqrt(total / max(1, count)) for count in counts]
    weights[0] = min(weights[0], 0.20)
    scale = sum(weights) / max(1, len(weights))
    return torch.tensor([value / scale for value in weights], dtype=torch.float32)


def main() -> int:
    args = parse_args()
    try:
        from transformers import (
            AutoModelForTokenClassification,
            AutoTokenizer,
            DataCollatorForTokenClassification,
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
    tokenizer = AutoTokenizer.from_pretrained(args.base_model, use_fast=False)
    label2id = {label: index for index, label in enumerate(BIO_LABELS)}
    examples = []
    for row in rows:
        windows = encode_with_word_offsets(tokenizer, str(row["text"]), max_length=256, stride=64)
        for window in windows:
            window_offsets = window.pop("offsets")
            labels = bio_labels_for_offsets(window_offsets, list(row.get("entities", [])))
            item = dict(window)
            item["labels"] = [
                -100 if start == end else label2id[label]
                for label, (start, end) in zip(labels, window_offsets, strict=True)
            ]
            examples.extend([item] * max(1, args.review_weight))
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    model = AutoModelForTokenClassification.from_pretrained(
        args.base_model,
        num_labels=len(BIO_LABELS),
        id2label={index: label for label, index in label2id.items()},
        label2id=label2id,
    )
    training = TrainingArguments(
        output_dir=str(output / "checkpoints"),
        num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch_size,
        gradient_accumulation_steps=4,
        learning_rate=2e-5,
        weight_decay=0.01,
        fp16=True,
        save_strategy="no",
        logging_steps=10,
        seed=args.seed,
        data_seed=args.seed,
        report_to=[],
    )
    class WeightedTokenTrainer(Trainer):
        def __init__(self, *values, class_weights, **options):
            super().__init__(*values, **options)
            self.class_weights = class_weights

        def compute_loss(
            self, model, inputs, return_outputs=False, num_items_in_batch=None
        ):
            import torch

            labels = inputs.pop("labels")
            outputs = model(**inputs)
            loss = torch.nn.functional.cross_entropy(
                outputs.logits.view(-1, outputs.logits.shape[-1]),
                labels.view(-1),
                weight=self.class_weights.to(outputs.logits.device),
                ignore_index=-100,
            )
            return (loss, outputs) if return_outputs else loss

    trainer = WeightedTokenTrainer(
        model=model,
        args=training,
        train_dataset=_Rows(examples),
        data_collator=DataCollatorForTokenClassification(tokenizer),
        class_weights=_class_weights(examples, len(BIO_LABELS)),
    )
    metrics = trainer.train().metrics
    trainer.save_model(output)
    tokenizer.save_pretrained(output)
    artifact_hash = sha256_path(output)
    write_training_manifest(
        output,
        task="entity_bio",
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
