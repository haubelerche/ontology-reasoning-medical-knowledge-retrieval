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
    parser.add_argument(
        "--reviewer_a",
        help="First independently completed human annotation JSONL.",
    )
    parser.add_argument(
        "--reviewer_b",
        help="Second independently completed human annotation JSONL.",
    )
    parser.add_argument("--source_manifest", required=True)
    parser.add_argument("--output_dir", default="data/dev/reviewed_v1")
    parser.add_argument("--config", default="configs/baseline.yaml")
    parser.add_argument("--maximum_mention_overlap", type=float, default=0.20)
    parser.add_argument("--calibration_records", type=int, default=5)
    parser.add_argument(
        "--allow_ai_adjudicated",
        action="store_true",
        help="Accept explicitly disclosed AI-adjudicated weak gold; never relabel it as human.",
    )
    parser.add_argument(
        "--invalid_candidate_policy",
        choices=("strict", "drop"),
        default="strict",
        help="Drop is permitted only with an emitted audit ledger.",
    )
    return parser.parse_args()


def _hash(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def _write(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8"
    )


def _read_rows(path: str | Path) -> list[dict]:
    return [
        json.loads(line)
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _entity_signature(item: dict) -> tuple:
    position = item.get("position")
    if position is None:
        position = [item.get("start", -1), item.get("end", -1)]
    return (
        int(position[0]),
        int(position[1]),
        str(item.get("text", "")),
        str(item.get("type", "")),
        tuple(sorted(str(value) for value in item.get("assertions", []))),
        tuple(sorted(str(value) for value in item.get("candidates", []))),
    )


def _validate_independent_review_contract(
    adjudicated: list[dict], reviewer_a: list[dict], reviewer_b: list[dict]
) -> dict:
    tables = []
    for name, rows in (("reviewer_a", reviewer_a), ("reviewer_b", reviewer_b)):
        table = {str(row.get("record_id", "")): row for row in rows}
        if len(table) != len(rows) or "" in table:
            raise RuntimeError(f"{name} contains a missing or duplicate record_id")
        tables.append(table)
    adjudicated_table = {str(row.get("record_id", "")): row for row in adjudicated}
    if set(tables[0]) != set(adjudicated_table) or set(tables[1]) != set(adjudicated_table):
        raise RuntimeError("Reviewer and adjudication record ids are not exactly aligned")

    reviewer_identities: list[set[str]] = [set(), set()]
    intersection = 0
    union = 0
    disagreements = 0
    for record_id, final_row in adjudicated_table.items():
        reviewer_entities: list[list[dict]] = []
        for index, table in enumerate(tables):
            row = table[record_id]
            if row.get("text") != final_row.get("text"):
                raise RuntimeError(f"Reviewer source text differs for record {record_id}")
            if row.get("source_sha256") != final_row.get("source_sha256"):
                raise RuntimeError(f"Reviewer source hash differs for record {record_id}")
            if str(row.get("review_status", "")).lower() not in APPROVED:
                raise RuntimeError(f"Independent review is incomplete for record {record_id}")
            identity = str(row.get("reviewer", "")).strip()
            if identity.lower() in {"", "a", "b", "reviewer_a", "reviewer_b"}:
                raise RuntimeError(f"Concrete reviewer identity is required for record {record_id}")
            reviewer_identities[index].add(identity)
            reviewer_entities.append(list(row.get("entities", [])))

        if reviewer_identities[0] & reviewer_identities[1]:
            raise RuntimeError("Reviewer A and reviewer B must be distinct people")
        signatures = [set(map(_entity_signature, items)) for items in reviewer_entities]
        intersection += len(signatures[0] & signatures[1])
        union += len(signatures[0] | signatures[1])
        disagreements += len(signatures[0] ^ signatures[1])
        embedded_a = list(final_row.get("reviewer_a_entities", []))
        embedded_b = list(final_row.get("reviewer_b_entities", []))
        if set(map(_entity_signature, embedded_a)) != signatures[0]:
            raise RuntimeError(f"Adjudication lacks the exact reviewer A evidence for {record_id}")
        if set(map(_entity_signature, embedded_b)) != signatures[1]:
            raise RuntimeError(f"Adjudication lacks the exact reviewer B evidence for {record_id}")

    return {
        "reviewer_a_identities": sorted(reviewer_identities[0]),
        "reviewer_b_identities": sorted(reviewer_identities[1]),
        "pre_adjudication_exact_agreement": intersection / union if union else 1.0,
        "pre_adjudication_symmetric_difference": disagreements,
    }


def _validate(
    rows: list[dict],
    icd: set[str],
    rxnorm: set[str],
    *,
    allow_ai_adjudicated: bool = False,
    invalid_candidate_policy: str = "strict",
) -> list[dict]:
    ids: set[str] = set()
    candidate_ledger: list[dict] = []
    for row in rows:
        record_id = str(row.get("record_id", ""))
        if not record_id or record_id in ids:
            raise RuntimeError(f"Missing or duplicate record_id: {record_id!r}")
        ids.add(record_id)
        if str(row.get("review_status", "")).lower() not in APPROVED:
            raise RuntimeError(f"Record is not adjudicated: {record_id}")
        allowed_provenance = {
            "human_full_gold",
            "human_adjudicated",
            "domain_reviewed",
        }
        if allow_ai_adjudicated:
            allowed_provenance.add("ai_expert_adjudicated")
        if str(row.get("annotation_provenance", "")).lower() not in allowed_provenance:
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
            invalid = candidates - allowed
            if invalid:
                if invalid_candidate_policy == "strict":
                    raise RuntimeError(
                        f"Invalid candidates in {record_id}: {sorted(invalid)}"
                    )
                item["candidates"] = [
                    str(value) for value in item.get("candidates", []) if str(value) in allowed
                ]
                candidate_ledger.append(
                    {
                        "record_id": record_id,
                        "text": str(item.get("text", "")),
                        "type": entity_type,
                        "position": list(item.get("position", [])),
                        "removed_candidates": sorted(invalid),
                        "reason": "candidate_absent_from_release_kb",
                        "policy": "drop_with_audit",
                    }
                )
            if any(max(start, left) < min(end, right) for left, right in occupied):
                raise RuntimeError(f"Overlapping reviewed entities in {record_id}: {item}")
            occupied.append((start, end))
    return candidate_ledger


def main() -> int:
    args = parse_args()
    packet = Path(args.review_packet)
    rows = _read_rows(packet)
    source_manifest = json.loads(Path(args.source_manifest).read_text(encoding="utf-8"))
    holdout_ids = set(str(value) for value in source_manifest["holdout_ids"])
    if holdout_ids - {str(row.get("record_id")) for row in rows}:
        raise RuntimeError("Reviewed packet is missing locked holdout records")
    kb = load_knowledge_base(load_config(args.config))
    review_contract: dict = {"mode": "explicit_ai_exception"}
    if not args.allow_ai_adjudicated:
        if not args.reviewer_a or not args.reviewer_b:
            raise RuntimeError(
                "Human release gold requires --reviewer_a and --reviewer_b independent annotations"
            )
        reviewer_a_rows = _read_rows(args.reviewer_a)
        reviewer_b_rows = _read_rows(args.reviewer_b)
        _validate(reviewer_a_rows, set(kb.icd), set(kb.rxnorm))
        _validate(reviewer_b_rows, set(kb.icd), set(kb.rxnorm))
        review_contract = _validate_independent_review_contract(
            rows, reviewer_a_rows, reviewer_b_rows
        )
        review_contract.update(
            {
                "mode": "two_independent_humans_plus_adjudication",
                "reviewer_a_sha256": _hash(Path(args.reviewer_a)),
                "reviewer_b_sha256": _hash(Path(args.reviewer_b)),
            }
        )
    candidate_ledger = _validate(
        rows,
        set(kb.icd),
        set(kb.rxnorm),
        allow_ai_adjudicated=args.allow_ai_adjudicated,
        invalid_candidate_policy=args.invalid_candidate_policy,
    )
    development_ids = sorted(
        str(row["record_id"])
        for row in rows
        if str(row["record_id"]) not in holdout_ids
    )
    if not 0 < args.calibration_records < len(development_ids):
        raise ValueError("calibration_records must be positive and smaller than development")
    split_seed = int(source_manifest.get("seed", 42))
    calibration_ids = set(
        sorted(
            development_ids,
            key=lambda record_id: sha256(
                f"{split_seed}:calibration:{record_id}".encode("utf-8")
            ).hexdigest(),
        )[: args.calibration_records]
    )
    for row in rows:
        record_id = str(row["record_id"])
        row["split"] = (
            "locked_holdout"
            if record_id in holdout_ids
            else "development_calibration"
            if record_id in calibration_ids
            else "model_training"
        )
    split_audit = audit_split_leakage(rows)
    enforce_split_contract(
        split_audit,
        maximum_mention_overlap=args.maximum_mention_overlap,
    )
    train = [row for row in rows if str(row["record_id"]) not in holdout_ids]
    model_training = [
        row
        for row in rows
        if str(row["record_id"]) not in (holdout_ids | calibration_ids)
    ]
    calibration = [row for row in rows if str(row["record_id"]) in calibration_ids]
    holdout = [row for row in rows if str(row["record_id"]) in holdout_ids]
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    development_input = output / "development_input"
    holdout_input = output / "locked_holdout_input"
    development_input.mkdir(parents=True, exist_ok=True)
    holdout_input.mkdir(parents=True, exist_ok=True)
    all_path = output / "reviewed_all.jsonl"
    train_path = output / "train_calibration.jsonl"
    model_training_path = output / "model_training.jsonl"
    calibration_path = output / "development_calibration.jsonl"
    holdout_path = output / "locked_holdout.jsonl"
    candidate_ledger_path = output / "invalid_candidate_ledger.jsonl"
    _write(all_path, rows)
    _write(train_path, train)
    _write(model_training_path, model_training)
    _write(calibration_path, calibration)
    _write(holdout_path, holdout)
    _write(candidate_ledger_path, candidate_ledger)
    for row in train:
        (development_input / f"{row['record_id']}.txt").write_text(
            str(row["text"]), encoding="utf-8"
        )
    for row in holdout:
        (holdout_input / f"{row['record_id']}.txt").write_text(
            str(row["text"]), encoding="utf-8"
        )
    manifest = {
        "schema_version": "locked_reviewed_gold_v2",
        "records": len(rows),
        "train_calibration_records": len(train),
        "model_training_records": len(model_training),
        "development_calibration_records": len(calibration),
        "holdout_records": len(holdout),
        "source_manifest_sha256": _hash(Path(args.source_manifest)),
        "review_packet_sha256": _hash(packet),
        "reviewed_all_sha256": _hash(all_path),
        "train_calibration_sha256": _hash(train_path),
        "model_training_sha256": _hash(model_training_path),
        "development_calibration_sha256": _hash(calibration_path),
        "locked_holdout_sha256": _hash(holdout_path),
        "holdout_ids": sorted(holdout_ids),
        "calibration_ids": sorted(calibration_ids),
        "calibration_split_seed": split_seed,
        "calibration_selection": "record_id_sha256_without_label_features",
        "split_audit": split_audit.to_dict(),
        "invalid_candidate_policy": args.invalid_candidate_policy,
        "invalid_candidates_removed": sum(
            len(row["removed_candidates"]) for row in candidate_ledger
        ),
        "invalid_candidate_ledger_sha256": _hash(candidate_ledger_path),
        "annotation_provenance": sorted(
            {str(row.get("annotation_provenance", "")) for row in rows}
        ),
        "human_reviewed": all(
            str(row.get("annotation_provenance", "")).lower()
            in {"human_full_gold", "human_adjudicated", "domain_reviewed"}
            for row in rows
        ),
        "release_gate_eligible": all(
            str(row.get("annotation_provenance", "")).lower()
            in {"human_full_gold", "human_adjudicated", "domain_reviewed"}
            for row in rows
        ),
        "risk_tier": (
            "human_or_domain_gold"
            if all(
                str(row.get("annotation_provenance", "")).lower()
                in {"human_full_gold", "human_adjudicated", "domain_reviewed"}
                for row in rows
            )
            else "ai_adjudicated_weak_gold"
        ),
        "independent_review_contract": review_contract,
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    holdout_path.chmod(0o444)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
