from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from scripts.train_span_selector import REJECT_LABEL, _proposal_entities
from medical_kb_reasoning.assertion import AssertionRuleEngine
from medical_kb_reasoning.config import load_config
from medical_kb_reasoning.evaluation import evaluate_records
from medical_kb_reasoning.extraction.learned_verifier import proposal_feature_text
from medical_kb_reasoning.extraction.sections import ClinicalSectionParser
from medical_kb_reasoning.modeling import load_fast_tokenizer, sha256_path
from medical_kb_reasoning.normalization import BaselineMapper, load_knowledge_base
from medical_kb_reasoning.schemas import Entity


CALIBRATION_SPLITS = {"development_calibration", "calibration"}
LOCKED_SPLITS = {"locked_holdout", "locked_validation", "holdout"}
THRESHOLDS = tuple(value / 100 for value in range(50, 100)) + (1.01,)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Evaluate a baseline-anchored selector cascade without packaging a ZIP."
    )
    parser.add_argument("--gold", required=True)
    parser.add_argument("--baseline_dir", required=True)
    parser.add_argument("--proposal_dir", action="append", required=True)
    parser.add_argument("--selector", required=True)
    parser.add_argument("--output_dir", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--config", default="configs/baseline.yaml")
    parser.add_argument("--batch_size", type=int, default=256)
    parser.add_argument("--max_length", type=int, default=256)
    parser.add_argument("--minimum_addition_precision", type=float, default=0.90)
    return parser.parse_args()


def _read_rows(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _key(item: dict) -> tuple[int, int, str]:
    position = item.get("position", [item.get("start", -1), item.get("end", -1)])
    return int(position[0]), int(position[1]), str(item["type"])


def _overlaps(left: tuple[int, int], right: tuple[int, int]) -> bool:
    return max(left[0], right[0]) < min(left[1], right[1])


def _select_items(baseline: list[dict], scored: list[dict], threshold: float) -> tuple[list[dict], list[dict]]:
    selected = [dict(item) for item in baseline]
    selected_keys = {_key(item) for item in selected}
    occupied = [(start, end) for start, end, _ in selected_keys]
    additions: list[dict] = []
    ranked = sorted(
        scored,
        key=lambda item: (
            -float(item["confidence"]),
            int(item["position"][0]),
            int(item["position"][1]),
            str(item["type"]),
        ),
    )
    for item in ranked:
        if item["label"] == REJECT_LABEL or float(item["confidence"]) < threshold:
            continue
        candidate = {
            "text": item["text"],
            "position": list(item["position"]),
            "type": item["label"],
            "assertions": [],
            "candidates": [],
        }
        key = _key(candidate)
        span = key[:2]
        if key in selected_keys or any(_overlaps(span, previous) for previous in occupied):
            continue
        selected.append(candidate)
        additions.append(candidate)
        selected_keys.add(key)
        occupied.append(span)
    return sorted(selected, key=_key), additions


def _entity_metrics(rows: list[dict], baseline_by_id: dict[str, list[dict]], scored_by_id: dict[str, list[dict]], threshold: float) -> dict:
    tp = fp = fn = additions = correct_additions = 0
    for row in rows:
        record_id = str(row["record_id"])
        predicted, new_items = _select_items(
            baseline_by_id[record_id], scored_by_id[record_id], threshold
        )
        gold = {_key(item) for item in row.get("entities", [])}
        prediction = {_key(item) for item in predicted}
        new_keys = {_key(item) for item in new_items}
        tp += len(gold & prediction)
        fp += len(prediction - gold)
        fn += len(gold - prediction)
        additions += len(new_keys)
        correct_additions += len(gold & new_keys)
    precision = tp / max(1, tp + fp)
    recall = tp / max(1, tp + fn)
    return {
        "threshold": threshold,
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "precision": precision,
        "recall": recall,
        "f1": 2 * precision * recall / max(1e-12, precision + recall),
        "additions": additions,
        "correct_additions": correct_additions,
        "addition_precision": correct_additions / max(1, additions),
    }


def _score_proposals(rows: list[dict], roots: list[Path], model_path: Path, batch_size: int, max_length: int) -> dict[str, list[dict]]:
    import torch
    from transformers import AutoModelForSequenceClassification

    tokenizer = load_fast_tokenizer(model_path)
    model = AutoModelForSequenceClassification.from_pretrained(model_path)
    if model.get_input_embeddings().num_embeddings != len(tokenizer):
        raise RuntimeError(
            "Selector tokenizer/model vocabulary mismatch: "
            f"{len(tokenizer)} != {model.get_input_embeddings().num_embeddings}"
        )
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model.to(device).eval()
    id2label = {int(key): str(value) for key, value in model.config.id2label.items()}
    parser = ClinicalSectionParser()
    flat: list[tuple[str, Entity, str]] = []
    for row in rows:
        text = str(row["text"])
        sections = parser.parse(text)
        for entity in _proposal_entities(row, roots):
            flat.append(
                (
                    str(row["record_id"]),
                    entity,
                    proposal_feature_text(entity, text, sections.role_at(entity.start)),
                )
            )
    output = {str(row["record_id"]): [] for row in rows}
    for begin in range(0, len(flat), max(1, batch_size)):
        batch = flat[begin : begin + max(1, batch_size)]
        encoded = tokenizer(
            [feature for _, _, feature in batch],
            truncation=True,
            max_length=max_length,
            padding=True,
            return_tensors="pt",
        )
        with torch.no_grad():
            probabilities = torch.softmax(
                model(**{key: value.to(device) for key, value in encoded.items()}).logits,
                dim=-1,
            ).cpu()
        for (record_id, entity, _), row in zip(batch, probabilities, strict=True):
            index = int(torch.argmax(row).item())
            output[record_id].append(
                {
                    "text": entity.text,
                    "position": [entity.start, entity.end],
                    "type": entity.type,
                    "label": id2label[index],
                    "confidence": float(row[index].item()),
                }
            )
    return output


def _enrich(text: str, items: list[dict], additions: list[dict], mapper: BaselineMapper, assertion_engine: AssertionRuleEngine) -> list[dict]:
    addition_keys = {_key(item) for item in additions}
    entities = [
        Entity(
            text=item["text"],
            start=int(item["position"][0]),
            end=int(item["position"][1]),
            type=item["type"],
            confidence=1.0,
            sources=["diagnostic_selector_cascade"],
        )
        for item in items
        if _key(item) in addition_keys
    ]
    assertion_engine.apply(entities, text)
    mapper.map_entities(entities, candidate_policy="default")
    enriched = {
        (entity.start, entity.end, entity.type): entity for entity in entities
    }
    output = []
    for raw in items:
        item = dict(raw)
        entity = enriched.get(_key(item))
        if entity is not None:
            item["assertions"] = list(entity.assertions)
            item["candidates"] = [candidate.code for candidate in entity.candidates]
        output.append(item)
    return output


def main() -> int:
    args = parse_args()
    rows = _read_rows(Path(args.gold))
    calibration = [row for row in rows if str(row.get("split", "")).lower() in CALIBRATION_SPLITS]
    locked = [row for row in rows if str(row.get("split", "")).lower() in LOCKED_SPLITS]
    if not calibration or not locked:
        raise RuntimeError("Cascade evaluation requires calibration and locked holdout rows")
    baseline_root = Path(args.baseline_dir)
    baseline_by_id = {
        str(row["record_id"]): json.loads(
            (baseline_root / f"{row['record_id']}.json").read_text(encoding="utf-8")
        )
        for row in [*calibration, *locked]
    }
    scored_by_id = _score_proposals(
        [*calibration, *locked],
        [Path(value) for value in args.proposal_dir],
        Path(args.selector),
        args.batch_size,
        args.max_length,
    )
    trials = [
        _entity_metrics(calibration, baseline_by_id, scored_by_id, threshold)
        for threshold in THRESHOLDS
    ]
    eligible = [
        item
        for item in trials
        if not item["additions"]
        or item["addition_precision"] >= args.minimum_addition_precision
    ]
    selected = max(eligible, key=lambda item: (item["f1"], item["recall"], item["threshold"]))
    locked_entity = _entity_metrics(
        locked, baseline_by_id, scored_by_id, float(selected["threshold"])
    )

    config = load_config(args.config)
    config.setdefault("normalization", {})["use_cross_encoder"] = False
    mapper = BaselineMapper(load_knowledge_base(config), config)
    assertion_engine = AssertionRuleEngine(config)
    output_root = Path(args.output_dir)
    output_root.mkdir(parents=True, exist_ok=True)
    predictions: dict[str, list[dict]] = {}
    for row in locked:
        record_id = str(row["record_id"])
        selected_items, additions = _select_items(
            baseline_by_id[record_id],
            scored_by_id[record_id],
            float(selected["threshold"]),
        )
        final_items = _enrich(
            str(row["text"]), selected_items, additions, mapper, assertion_engine
        )
        predictions[record_id] = final_items
        (output_root / f"{record_id}.json").write_text(
            json.dumps(final_items, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    official = evaluate_records(locked, predictions)
    report = {
        "schema_version": "baseline_anchored_selector_cascade_v1",
        "selector": str(Path(args.selector).resolve()),
        "selector_sha256": sha256_path(args.selector),
        "calibration": selected,
        "calibration_trials": trials,
        "locked_entity_metrics": locked_entity,
        "locked_official_metrics": asdict(official.report),
        "release_gate_eligible": False,
        "risk_tier": "ai_adjudicated_weak_gold",
    }
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
