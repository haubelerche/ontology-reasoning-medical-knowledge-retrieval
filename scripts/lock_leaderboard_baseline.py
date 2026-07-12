from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.leaderboard import file_sha256, output_tree_sha256, write_json_atomic
from medical_kb_reasoning.modeling import sha256_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Lock an immutable scored leaderboard baseline.")
    parser.add_argument("--baseline_dir", required=True)
    parser.add_argument("--manifest", default="outputs/leaderboard_state/baseline.json")
    parser.add_argument("--score", type=float, required=True)
    parser.add_argument("--wer", type=float, required=True)
    parser.add_argument("--assertion", type=float, required=True)
    parser.add_argument("--candidates", type=float, required=True)
    parser.add_argument("--archive", default=None)
    parser.add_argument("--config", default=None)
    parser.add_argument("--dataset_manifest", default=None)
    parser.add_argument("--model", action="append", default=[])
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    baseline_dir = Path(args.baseline_dir).resolve()
    files = list(baseline_dir.glob("*.json"))
    if len(files) != 100:
        raise RuntimeError(f"Baseline must contain exactly 100 JSON files, found {len(files)}")
    expected_score = (
        0.3 * (100.0 - args.wer)
        + 0.3 * args.assertion
        + 0.4 * args.candidates
    )
    if abs(expected_score - args.score) > 0.001:
        raise RuntimeError(
            f"Metrics do not satisfy official formula: {expected_score:.6f} != {args.score:.6f}"
        )
    artifact_hashes = {
        "output_tree_sha256": output_tree_sha256(baseline_dir),
    }
    if args.archive:
        artifact_hashes["archive_sha256"] = file_sha256(args.archive)
    if args.config:
        artifact_hashes["config_sha256"] = file_sha256(args.config)
    if args.dataset_manifest:
        artifact_hashes["dataset_manifest_sha256"] = file_sha256(args.dataset_manifest)
    model_hashes = {
        str(Path(value)): (
            file_sha256(value) if Path(value).is_file() else sha256_path(value)
        )
        for value in args.model
    }
    payload = {
        "schema_version": "leaderboard_baseline_v2",
        "locked_at": datetime.now(timezone.utc).isoformat(),
        "baseline_dir": str(baseline_dir),
        "records": len(files),
        "tree_sha256": artifact_hashes["output_tree_sha256"],
        "archive": str(Path(args.archive).resolve()) if args.archive else None,
        "config": str(Path(args.config).resolve()) if args.config else None,
        "dataset_manifest": (
            str(Path(args.dataset_manifest).resolve()) if args.dataset_manifest else None
        ),
        "artifact_hashes": artifact_hashes,
        "model_hashes": model_hashes,
        "metrics": {
            "score": args.score,
            "wer": args.wer,
            "assertion": args.assertion,
            "candidates": args.candidates,
        },
        "official_formula_score": expected_score,
        "targets": {
            "score": 40.0,
            "wer_max": 57.8384,
            "assertion_min": 47.0753,
            "candidates_min": 34.1059,
        },
    }
    write_json_atomic(args.manifest, payload)
    print(f"manifest={args.manifest} tree_sha256={payload['tree_sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
