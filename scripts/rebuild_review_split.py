from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.review_contract import (
    audit_split_leakage,
    enforce_split_contract,
    optimize_holdout_split,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Rebuild a deterministic record-level split without changing annotations."
    )
    parser.add_argument("--input", required=True)
    parser.add_argument("--source_manifest", required=True)
    parser.add_argument("--output_dir", required=True)
    parser.add_argument("--holdout_records", type=int, default=10)
    parser.add_argument("--seed", type=int, default=4207)
    parser.add_argument("--restarts", type=int, default=200)
    parser.add_argument("--maximum_mention_overlap", type=float, default=0.20)
    parser.add_argument("--maximum_entity_density_deviation", type=float, default=0.20)
    parser.add_argument("--maximum_type_distribution_deviation", type=float, default=0.10)
    return parser.parse_args()


def _hash(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def main() -> int:
    args = parse_args()
    source = Path(args.input)
    rows = [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines() if line]
    before = audit_split_leakage(rows)
    holdout_ids, after, optimization = optimize_holdout_split(
        rows,
        holdout_count=args.holdout_records,
        seed=args.seed,
        restarts=args.restarts,
        maximum_entity_density_deviation=args.maximum_entity_density_deviation,
        maximum_type_distribution_deviation=args.maximum_type_distribution_deviation,
    )
    if optimization["objective"]["constraint_violation"] > 0:
        raise RuntimeError(
            "No split satisfies entity-density and type-distribution constraints"
        )
    enforce_split_contract(after, maximum_mention_overlap=args.maximum_mention_overlap)
    for row in rows:
        row["split"] = (
            "locked_holdout" if str(row["record_id"]) in holdout_ids else "development"
        )
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    packet = output / "adjudication_resplit.jsonl"
    packet.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )
    source_manifest_path = Path(args.source_manifest)
    source_manifest = json.loads(source_manifest_path.read_text(encoding="utf-8"))
    development_ids = sorted(set(str(row["record_id"]) for row in rows) - holdout_ids)
    manifest = {
        **source_manifest,
        "schema_version": "full_gold_annotation_resplit_v3",
        "development_records": len(development_ids),
        "locked_holdout_records": len(holdout_ids),
        "development_ids": development_ids,
        "holdout_ids": sorted(holdout_ids),
        "source_adjudication_sha256": _hash(source),
        "source_manifest_sha256": _hash(source_manifest_path),
        "resplit_adjudication_sha256": _hash(packet),
        "split_audit_before": before.to_dict(),
        "split_audit": after.to_dict(),
        "split_optimization": optimization,
    }
    manifest_path = output / "manifest_resplit.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    report = {
        "input_records": len(rows),
        "entities_preserved": sum(len(row.get("entities", [])) for row in rows),
        "input_sha256": _hash(source),
        "output_sha256": _hash(packet),
        "before": before.to_dict(),
        "after": after.to_dict(),
        "optimization": optimization,
        "holdout_ids": sorted(holdout_ids),
    }
    (output / "resplit_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
