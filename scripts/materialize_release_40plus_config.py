from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.modeling import sha256_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Materialize the only release config from eligible calibrated model manifests."
    )
    parser.add_argument("--config", default="configs/release_40plus.yaml")
    parser.add_argument(
        "--selector_manifest",
        default="models/release_40plus/entity_selector/training_manifest.json",
    )
    parser.add_argument(
        "--candidate_manifest",
        default="models/release_40plus/candidate_reranker/training_manifest.json",
    )
    parser.add_argument("--gold_manifest", required=True)
    return parser.parse_args()


def _load_json(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main() -> int:
    args = parse_args()
    selector = _load_json(args.selector_manifest)
    candidate = _load_json(args.candidate_manifest)
    gold = _load_json(args.gold_manifest)
    if not gold.get("release_gate_eligible") or not gold.get("human_reviewed"):
        raise RuntimeError("Release config requires independently adjudicated human/domain gold")
    for name, manifest in (("selector", selector), ("candidate", candidate)):
        if not manifest.get("release_gate_eligible"):
            raise RuntimeError(f"{name} model manifest is not release-gate eligible")
        if manifest.get("gold_sha256", manifest.get("source_sha256")) not in {
            gold.get("train_calibration_sha256"),
            gold.get("reviewed_all_sha256"),
        }:
            raise RuntimeError(f"{name} model was not trained from the locked gold corpus")

    path = Path(args.config)
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    config["entity_verification"]["model_sha256"] = selector["artifact_sha256"]
    config["entity_verification"]["model_threshold"] = selector["threshold"]
    config["entity_verification"]["thresholds"] = selector.get("type_thresholds", {})
    calibration = candidate["calibration"]
    config["candidate_model"]["sha256"] = candidate["artifact_sha256"]
    config["candidate_model"]["threshold"] = calibration["global"]["threshold"]
    config["candidate_model"]["ambiguity_margin"] = calibration["global"]["ambiguity_margin"]
    config["candidate_model"]["thresholds"] = {
        key: value["threshold"] for key, value in calibration.get("per_type", {}).items()
    }
    config["candidate_model"]["ambiguity_margins"] = {
        key: value["ambiguity_margin"]
        for key, value in calibration.get("per_type", {}).items()
    }
    for source in config.get("offline_proposals", {}).get("sources", []):
        proposal_path = Path(str(source["path"]))
        if not proposal_path.is_dir():
            raise FileNotFoundError(f"Offline proposal directory is missing: {proposal_path}")
        source["sha256"] = sha256_path(proposal_path)
    path.write_text(
        yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    print(f"materialized={path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
