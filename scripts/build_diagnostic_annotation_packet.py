from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.io.records import load_records


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create blinded, prediction-free packets for diagnostic gold annotation."
    )
    parser.add_argument("--input_dir", default="test_data")
    parser.add_argument("--output_dir", default="data/dev/diagnostic_review")
    parser.add_argument("--records", type=int, default=30)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def select_records(records: list, count: int, seed: int) -> list:
    """Length-stratified deterministic sample without reading model predictions."""

    ordered = sorted(records, key=lambda item: (len(item.text), item.record_id))
    buckets = [ordered[index::4] for index in range(4)]
    rng = random.Random(seed)
    selected = []
    target = min(max(0, count), len(records))
    while len(selected) < target:
        progressed = False
        for bucket in buckets:
            available = [item for item in bucket if item not in selected]
            if not available or len(selected) >= target:
                continue
            selected.append(rng.choice(available))
            progressed = True
        if not progressed:
            break
    return sorted(selected, key=lambda item: item.record_id)


def _review_row(record, reviewer: str) -> dict:
    return {
        "record_id": record.record_id,
        "text": record.text,
        "entities": [],
        "review_status": "pending_independent_review",
        "reviewer": reviewer,
        "source_sha256": hashlib.sha256(record.text.encode("utf-8")).hexdigest(),
    }


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def main() -> int:
    args = parse_args()
    records = load_records(args.input_dir)
    selected = select_records(records, args.records, args.seed)
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    _write_jsonl(output / "reviewer_a.jsonl", [_review_row(row, "A") for row in selected])
    _write_jsonl(output / "reviewer_b.jsonl", [_review_row(row, "B") for row in selected])
    _write_jsonl(
        output / "adjudication.jsonl",
        [
            {
                **_review_row(row, "adjudicator"),
                "review_status": "pending_adjudication",
                "reviewer_a_entities": [],
                "reviewer_b_entities": [],
            }
            for row in selected
        ],
    )
    manifest = {
        "schema_version": "diagnostic_annotation_packet_v1",
        "input_dir": str(args.input_dir),
        "records": len(selected),
        "seed": args.seed,
        "record_ids": [row.record_id for row in selected],
        "annotation_policy": "ANNOTATION_POLICY.md",
        "predictions_included": False,
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"records={len(selected)} output={output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
