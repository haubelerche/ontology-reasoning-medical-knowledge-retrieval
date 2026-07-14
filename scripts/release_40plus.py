from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.config import load_config
from medical_kb_reasoning.pipeline import BaselinePipeline
from medical_kb_reasoning.pipeline.baseline import validate_output_directory
from medical_kb_reasoning.provenance import sha256_file, write_submission_zip


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the only authorized 40+ release path and overwrite output.zip only after every gate."
    )
    parser.add_argument("--config", default="configs/release_40plus.yaml")
    parser.add_argument("--input_dir", default="test_data")
    parser.add_argument("--gold_dir", required=True)
    parser.add_argument("--baseline_holdout", required=True)
    parser.add_argument("--baseline_manifest", default="outputs/leaderboard_state/baseline_38_3696.json")
    parser.add_argument("--archive", default="output.zip")
    parser.add_argument("--run_root", default="outputs/release_40plus_run")
    return parser.parse_args()


def _tree_hash(root: Path) -> str:
    digest = sha256()
    for path in sorted(root.glob("*.json"), key=lambda item: item.name):
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _run_once(config: dict, input_dir: Path, output_dir: Path) -> float:
    if output_dir.exists() and any(output_dir.iterdir()):
        raise RuntimeError(f"Refusing to reuse non-empty deterministic output directory: {output_dir}")
    started = time.perf_counter()
    result = BaselinePipeline(config).run_batch(input_dir, output_dir)
    elapsed = time.perf_counter() - started
    if result.errors or result.written != result.processed:
        raise RuntimeError(f"Inference failed: processed={result.processed} written={result.written} errors={result.errors}")
    return elapsed


def main() -> int:
    args = parse_args()
    baseline_manifest = json.loads(Path(args.baseline_manifest).read_text(encoding="utf-8"))
    archive = Path(args.archive)
    locked_hash = str(baseline_manifest["artifact_hashes"]["archive_sha256"]).lower()
    if sha256_file(archive).lower() != locked_hash:
        raise RuntimeError("The immutable 38.3696 baseline archive changed before release gating")

    config_path = Path(args.config)
    raw_config = config_path.read_text(encoding="utf-8")
    if "__UNMATERIALIZED__" in raw_config:
        raise RuntimeError("Release config is not materialized from calibrated eligible models")
    config = load_config(config_path)
    gold_dir = Path(args.gold_dir)
    gold = gold_dir / "locked_holdout.jsonl"
    gold_manifest = gold_dir / "manifest.json"
    holdout_input = gold_dir / "locked_holdout_input"
    run_root = Path(args.run_root)
    run_root.mkdir(parents=True, exist_ok=True)

    holdout_a = run_root / "holdout_a"
    holdout_b = run_root / "holdout_b"
    full_a = run_root / "full_a"
    full_b = run_root / "full_b"
    _run_once(config, holdout_input, holdout_a)
    _run_once(config, holdout_input, holdout_b)
    full_runtime_a = _run_once(config, Path(args.input_dir), full_a)
    full_runtime_b = _run_once(config, Path(args.input_dir), full_b)
    runtime_report = run_root / "runtime.json"
    runtime_report.write_text(
        json.dumps(
            {"runtime_seconds": max(full_runtime_a, full_runtime_b), "runs": [full_runtime_a, full_runtime_b]},
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    gate_report = run_root / "gate.json"
    command = [
        sys.executable,
        str(ROOT / "scripts" / "check_release_gate.py"),
        "--gold", str(gold),
        "--gold_manifest", str(gold_manifest),
        "--baseline", str(args.baseline_holdout),
        "--candidate", str(holdout_a),
        "--candidate_repeat", str(holdout_b),
        "--runtime_report", str(runtime_report),
        "--report", str(gate_report),
    ]
    gate = subprocess.run(command, cwd=ROOT, check=False)
    if gate.returncode != 0:
        raise RuntimeError(f"Release gate failed; diagnostic report: {gate_report}")

    if len(list(full_a.glob("*.json"))) != 100 or len(list(full_b.glob("*.json"))) != 100:
        raise RuntimeError("Full release inference did not produce exactly 100 JSON files twice")
    if _tree_hash(full_a) != _tree_hash(full_b):
        raise RuntimeError("Full inference output-tree hashes differ across deterministic runs")
    validation = validate_output_directory(
        input_dir=args.input_dir, output_dir=full_a, config_path=args.config
    )
    if validation.errors or validation.written != 100:
        raise RuntimeError(f"Full output integrity failed: {validation.errors}")
    if sha256_file(archive).lower() != locked_hash:
        raise RuntimeError("Baseline archive changed during release gating")

    output_files = {path.stem: path for path in full_a.glob("*.json")}
    write_submission_zip(archive, output_files)
    release_manifest = {
        "schema_version": "release_40plus_artifact_v1",
        "archive": str(archive.resolve()),
        "archive_sha256": sha256_file(archive),
        "output_tree_sha256": _tree_hash(full_a),
        "config": str(config_path.resolve()),
        "config_sha256": sha256_file(config_path),
        "gate_report": str(gate_report.resolve()),
        "runtime_seconds": max(full_runtime_a, full_runtime_b),
        "files": 100,
        "replaced_baseline_sha256": locked_hash,
    }
    (run_root / "release_manifest.json").write_text(
        json.dumps(release_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(release_manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
