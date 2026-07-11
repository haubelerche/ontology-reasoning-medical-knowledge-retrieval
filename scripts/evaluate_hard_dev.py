from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.constants import ENTITY_DIAGNOSIS, ENTITY_DRUG


@dataclass
class EvaluationReport:
    gold_entities: int
    predicted_entities: int
    true_positives: int
    false_positives: int
    false_negatives: int
    entity_precision: float
    entity_recall: float
    entity_f1: float
    text_wer: float
    text_score: float
    assertion_jaccard: float
    candidate_jaccard: float
    word_boundary_violations: int
    same_type_containments: int


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate predictions against hard-dev gold.")
    parser.add_argument("--gold", default="data/dev/hard_dev.jsonl")
    parser.add_argument("--output_dir", default="outputs/debug_hard_dev")
    parser.add_argument("--enforce_gates", action="store_true")
    return parser.parse_args()


def evaluate(gold_path: str | Path, output_dir: str | Path) -> EvaluationReport:
    rows = [
        json.loads(line)
        for line in Path(gold_path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    output_root = Path(output_dir)
    tp = fp = fn = boundary_violations = containments = 0
    gold_total = prediction_total = 0
    assertion_scores: list[float] = []
    candidate_scores: list[float] = []
    wer_scores: list[float] = []

    for row in rows:
        prediction_path = output_root / f"{row['record_id']}.json"
        predictions = json.loads(prediction_path.read_text(encoding="utf-8"))
        gold_entities = {_gold_key(item): item for item in row["entities"]}
        predicted_entities = {_prediction_key(item): item for item in predictions}
        common = gold_entities.keys() & predicted_entities.keys()

        tp += len(common)
        fp += len(predicted_entities.keys() - gold_entities.keys())
        fn += len(gold_entities.keys() - predicted_entities.keys())
        gold_total += len(gold_entities)
        prediction_total += len(predicted_entities)

        for key in common:
            gold_item = gold_entities[key]
            predicted_item = predicted_entities[key]
            assertion_scores.append(
                _jaccard(gold_item.get("assertions", []), predicted_item.get("assertions", []))
            )
            if key[1] in {ENTITY_DIAGNOSIS, ENTITY_DRUG}:
                candidate_scores.append(
                    _jaccard(gold_item.get("candidates", []), predicted_item.get("candidates", []))
                )

        reference_words = _entity_words(row["entities"])
        prediction_words = _entity_words(predictions)
        wer_scores.append(_word_error_rate(reference_words, prediction_words))
        boundary_violations += _count_boundary_violations(row["text"], predictions)
        containments += _count_same_type_containments(predictions)

    precision = _ratio(tp, tp + fp)
    recall = _ratio(tp, tp + fn)
    f1 = _ratio(2 * tp, 2 * tp + fp + fn)
    mean_wer = sum(wer_scores) / len(wer_scores) if wer_scores else 0.0
    return EvaluationReport(
        gold_entities=gold_total,
        predicted_entities=prediction_total,
        true_positives=tp,
        false_positives=fp,
        false_negatives=fn,
        entity_precision=precision,
        entity_recall=recall,
        entity_f1=f1,
        text_wer=mean_wer,
        text_score=max(0.0, 1.0 - mean_wer),
        assertion_jaccard=_mean(assertion_scores),
        candidate_jaccard=_mean(candidate_scores),
        word_boundary_violations=boundary_violations,
        same_type_containments=containments,
    )


def gates_pass(report: EvaluationReport) -> bool:
    return all(
        (
            report.entity_precision >= 0.90,
            report.entity_recall >= 0.90,
            report.entity_f1 >= 0.90,
            report.assertion_jaccard >= 0.90,
            report.candidate_jaccard >= 0.95,
            report.word_boundary_violations == 0,
            report.same_type_containments == 0,
        )
    )


def _gold_key(item: dict[str, Any]) -> tuple[str, str, int, int]:
    return item["text"], item["type"], int(item["start"]), int(item["end"])


def _prediction_key(item: dict[str, Any]) -> tuple[str, str, int, int]:
    return item["text"], item["type"], int(item["position"][0]), int(item["position"][1])


def _entity_words(items: list[dict[str, Any]]) -> list[str]:
    words: list[str] = []
    for item in items:
        words.extend(str(item["text"]).lower().split())
    return words


def _word_error_rate(reference: list[str], prediction: list[str]) -> float:
    if not reference:
        return 0.0 if not prediction else 1.0
    previous = list(range(len(prediction) + 1))
    for index, expected in enumerate(reference, start=1):
        current = [index]
        for pred_index, actual in enumerate(prediction, start=1):
            current.append(
                min(
                    current[-1] + 1,
                    previous[pred_index] + 1,
                    previous[pred_index - 1] + int(expected != actual),
                )
            )
        previous = current
    return previous[-1] / len(reference)


def _jaccard(left: list[str], right: list[str]) -> float:
    left_set, right_set = set(left), set(right)
    if not left_set and not right_set:
        return 1.0
    return _ratio(len(left_set & right_set), len(left_set | right_set))


def _count_boundary_violations(text: str, items: list[dict[str, Any]]) -> int:
    violations = 0
    for item in items:
        start, end = item["position"]
        if start > 0 and text[start - 1].isalnum() and text[start].isalnum():
            violations += 1
        if end < len(text) and text[end - 1].isalnum() and text[end].isalnum():
            violations += 1
    return violations


def _count_same_type_containments(items: list[dict[str, Any]]) -> int:
    count = 0
    for index, left in enumerate(items):
        left_start, left_end = left["position"]
        for right in items[index + 1 :]:
            if left["type"] != right["type"]:
                continue
            right_start, right_end = right["position"]
            if (left_start <= right_start and right_end <= left_end) or (
                right_start <= left_start and left_end <= right_end
            ):
                count += 1
    return count


def _ratio(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 1.0


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 1.0


def main() -> int:
    args = parse_args()
    report = evaluate(args.gold, args.output_dir)
    print(json.dumps(asdict(report), ensure_ascii=True, indent=2))
    if args.enforce_gates and not gates_pass(report):
        print("hard-dev acceptance gates failed", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
