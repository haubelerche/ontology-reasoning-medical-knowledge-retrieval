from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.config import load_config
from medical_kb_reasoning.constants import (
    ASSERTION_ALLOWED_TYPES,
    ASSERTION_TYPES,
    ENTITY_DIAGNOSIS,
    ENTITY_DRUG,
    ENTITY_TYPES,
)
from medical_kb_reasoning.normalization import load_knowledge_base
from medical_kb_reasoning.review_contract import audit_split_leakage, enforce_split_contract


APPROVED = {"approved", "adjudicated", "domain_reviewed"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate reviewed teacher gold and lock holdout.")
    parser.add_argument("--review_packet", required=True)
    parser.add_argument("--source_manifest", required=True)
    parser.add_argument("--output_dir", default="data/dev/reviewed_v1")
    parser.add_argument("--config", default="configs/baseline.yaml")
    parser.add_argument("--maximum_mention_overlap", type=float, default=0.20)
    return parser.parse_args()


def _hash(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def _write(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8"
    )


def _validate(rows: list[dict], icd: set[str], rxnorm: set[str]) -> None:
    ids: set[str] = set()
    for row in rows:
        record_id = str(row.get("record_id", ""))
        if not record_id or record_id in ids:
            raise RuntimeError(f"Missing or duplicate record_id: {record_id!r}")
        ids.add(record_id)
        if str(row.get("review_status", "")).lower() not in APPROVED:
            raise RuntimeError(f"Record is not human-approved: {record_id}")
        if str(row.get("annotation_provenance", "")).lower() not in {
            "human_full_gold",
            "human_adjudicated",
            "domain_reviewed",
        }:
            raise RuntimeError(f"Invalid or weak annotation provenance: {record_id}")
        text = str(row.get("text", ""))
        occupied: list[tuple[int, int]] = []
        for item in row.get("entities", []):
            start, end = (int(value) for value in item["position"])
            if not 0 <= start < end <= len(text) or text[start:end] != item.get("text"):
                raise RuntimeError(f"Invalid span in {record_id}: {item}")
            entity_type = str(item.get("type", ""))
            if entity_type not in ENTITY_TYPES:
                raise RuntimeError(f"Invalid type in {record_id}: {entity_type}")
            assertions = set(str(value) for value in item.get("assertions", []))
            if assertions - ASSERTION_TYPES or (assertions and entity_type not in ASSERTION_ALLOWED_TYPES):
                raise RuntimeError(f"Invalid assertions in {record_id}: {item}")
            candidates = set(str(value) for value in item.get("candidates", []))
            allowed = icd if entity_type == ENTITY_DIAGNOSIS else rxnorm if entity_type == ENTITY_DRUG else set()
            if candidates - allowed:
                raise RuntimeError(f"Invalid candidates in {record_id}: {sorted(candidates - allowed)}")
            if any(max(start, left) < min(end, right) for left, right in occupied):
                raise RuntimeError(f"Overlapping reviewed entities in {record_id}: {item}")
            occupied.append((start, end))


def main() -> int:
    args = parse_args()
    packet = Path(args.review_packet)
    rows = [json.loads(line) for line in packet.read_text(encoding="utf-8").splitlines() if line]
    source_manifest = json.loads(Path(args.source_manifest).read_text(encoding="utf-8"))
    holdout_ids = set(str(value) for value in source_manifest["holdout_ids"])
    if holdout_ids - {str(row.get("record_id")) for row in rows}:
        raise RuntimeError("Reviewed packet is missing locked holdout records")
    kb = load_knowledge_base(load_config(args.config))
    _validate(rows, set(kb.icd), set(kb.rxnorm))
    for row in rows:
        row["split"] = (
            "locked_holdout" if str(row["record_id"]) in holdout_ids else "development"
        )
    split_audit = audit_split_leakage(rows)
    enforce_split_contract(
        split_audit,
        maximum_mention_overlap=args.maximum_mention_overlap,
    )
    train = [row for row in rows if str(row["record_id"]) not in holdout_ids]
    holdout = [row for row in rows if str(row["record_id"]) in holdout_ids]
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    all_path = output / "reviewed_all.jsonl"
    train_path = output / "train_calibration.jsonl"
    holdout_path = output / "locked_holdout.jsonl"
    _write(all_path, rows)
    _write(train_path, train)
    _write(holdout_path, holdout)
    manifest = {
        "schema_version": "locked_reviewed_gold_v2",
        "records": len(rows),
        "train_calibration_records": len(train),
        "holdout_records": len(holdout),
        "source_manifest_sha256": _hash(Path(args.source_manifest)),
        "review_packet_sha256": _hash(packet),
        "train_calibration_sha256": _hash(train_path),
        "locked_holdout_sha256": _hash(holdout_path),
        "holdout_ids": sorted(holdout_ids),
        "split_audit": split_audit.to_dict(),
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    holdout_path.chmod(0o444)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
