from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

import yaml


ROOT = Path(__file__).resolve().parents[1]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run five-fold reviewed-model training and calibration.")
    parser.add_argument("--reviewed_dir", default="data/dev/reviewed_v1")
    parser.add_argument("--model_root", default="models/reviewed_cv_v2")
    parser.add_argument("--run_root", default="outputs/reviewed_cv_v2")
    parser.add_argument("--folds", type=int, default=5)
    return parser.parse_args()


def _run(arguments: list[str]) -> None:
    print("RUN", " ".join(arguments), flush=True)
    subprocess.run(arguments, cwd=ROOT, check=True)


def _hash(model_dir: Path) -> str:
    return str(json.loads((model_dir / "training_manifest.json").read_text(encoding="utf-8"))["artifact_sha256"])


def _write_config(path: Path, entity: Path, assertion: Path, candidate: Path) -> None:
    payload = {
        "defaults": [(ROOT / "configs" / "baseline").resolve().as_posix()],
        "runtime": {"mode": "reviewed_cv"},
        "entity_extraction": {"use_ner": True},
        "entity_model": {
            "path": entity.as_posix(), "sha256": _hash(entity), "required": True,
            "thresholds": {
                "TRIỆU_CHỨNG": 0.0, "TÊN_XÉT_NGHIỆM": 0.0,
                "KẾT_QUẢ_XÉT_NGHIỆM": 0.0, "CHẨN_ĐOÁN": 0.0, "THUỐC": 0.0,
            },
        },
        "assertion": {"use_classifier": True, "classifier_accept_confidence": 0.0},
        "assertion_model": {
            "path": assertion.as_posix(), "sha256": _hash(assertion), "required": True,
        },
        "normalization": {"use_cross_encoder": True, "candidate_policy": "safe_recompute"},
        "candidate_model": {
            "path": candidate.as_posix(), "sha256": _hash(candidate), "required": True,
            "threshold": 0.0, "ambiguity_margin": 1.0, "max_candidates": 20,
        },
        "ontology": {"enable_reasoner": False},
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8")


def _materialize(gold: Path, output: Path) -> None:
    _run([sys.executable, "scripts/materialize_gold_inputs.py", "--gold", str(gold), "--output_dir", str(output)])


def main() -> int:
    args = parse_args()
    reviewed = Path(args.reviewed_dir)
    model_root = Path(args.model_root)
    run_root = Path(args.run_root)
    aggregate_output = run_root / "oof_output"
    aggregate_trace = run_root / "oof_trace"
    aggregate_output.mkdir(parents=True, exist_ok=True)
    aggregate_trace.mkdir(parents=True, exist_ok=True)
    for fold in range(args.folds):
        fold_gold = reviewed / "cv" / f"fold_{fold}"
        train = fold_gold / "train.jsonl"
        validation = fold_gold / "validation.jsonl"
        models = model_root / f"fold_{fold}"
        entity = models / "entity"
        assertion = models / "assertion"
        candidate = models / "candidate"
        if not (entity / "training_manifest.json").is_file():
            _run([
                sys.executable, "scripts/train_entity_tagger.py", "--gold", str(train),
                "--output", str(entity), "--base_model", "models/phobert_entity_warmup_v2",
                "--epochs", "8", "--batch_size", "8", "--review_weight", "3",
            ])
        if not (assertion / "training_manifest.json").is_file():
            _run([
                sys.executable, "scripts/train_assertion_classifier.py", "--gold", str(train),
                "--output", str(assertion), "--base_model", "models/phobert_assertion_warmup",
                "--epochs", "8", "--batch_size", "8",
            ])
        if not (candidate / "training_manifest.json").is_file():
            _run([
                sys.executable, "scripts/train_candidate_reranker.py", "--gold", str(train),
                "--output", str(candidate), "--base_model", "models/phobert_candidate_warmup",
                "--epochs", "6", "--batch_size", "8",
            ])
        config = run_root / f"fold_{fold}.yaml"
        _write_config(config, entity, assertion, candidate)
        input_dir = run_root / f"fold_{fold}_input"
        output_dir = run_root / f"fold_{fold}_output"
        trace_dir = run_root / f"fold_{fold}_trace"
        _materialize(validation, input_dir)
        _run([
            sys.executable, "scripts/infer.py", "--input_dir", str(input_dir),
            "--output_dir", str(output_dir), "--trace_dir", str(trace_dir),
            "--config", str(config), "--no_manifest",
        ])
        for source, destination in ((output_dir, aggregate_output), (trace_dir, aggregate_trace)):
            for path in source.glob("*.json"):
                shutil.copy2(path, destination / path.name)
    calibration = run_root / "calibration"
    _run([
        sys.executable, "scripts/export_calibration_predictions.py",
        "--gold", str(reviewed / "train_calibration.jsonl"),
        "--trace_dir", str(aggregate_trace), "--output_dir", str(calibration),
    ])
    for task in ("entity", "assertion", "candidate"):
        predictions = calibration / f"{task}.jsonl"
        if predictions.is_file() and predictions.stat().st_size:
            _run([
                sys.executable, "scripts/calibrate_thresholds.py", "--task", task,
                "--predictions", str(predictions), "--output", str(calibration / f"{task}.json"),
            ])
    _run([
        sys.executable, "scripts/evaluate_hard_dev.py",
        "--gold", str(reviewed / "train_calibration.jsonl"),
        "--output_dir", str(aggregate_output), "--trace_dir", str(aggregate_trace),
        "--json_report", str(run_root / "oof_score.json"), "--bootstrap_samples", "1000",
    ])
    print(f"oof_run={run_root} calibration={calibration}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
