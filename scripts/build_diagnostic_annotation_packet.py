from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path
from typing import Any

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
    parser.add_argument("--locked_records", type=int, default=10)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--baseline_dir",
        default=None,
        help="Optional outputs used only for density stratification; predictions are never copied.",
    )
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


def select_records_with_density(
    records: list, count: int, seed: int, baseline_dir: str | Path | None
) -> list:
    """Stratify by document length and baseline entity density without exposing predictions."""

    if baseline_dir is None:
        return select_records(records, count, seed)
    root = Path(baseline_dir)
    density: dict[str, int] = {}
    for record in records:
        path = root / f"{record.record_id}.json"
        if not path.is_file():
            raise RuntimeError(f"Missing baseline output for stratification: {path}")
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, list):
            raise RuntimeError(f"Baseline output must be a list: {path}")
        density[record.record_id] = len(value)
    length_rank = {
        item.record_id: index
        for index, item in enumerate(sorted(records, key=lambda row: (len(row.text), row.record_id)))
    }
    density_rank = {
        item.record_id: index
        for index, item in enumerate(
            sorted(records, key=lambda row: (density[row.record_id], row.record_id))
        )
    }
    size = max(1, len(records))
    strata: dict[tuple[int, int], list] = {}
    for record in records:
        key = (
            min(3, 4 * length_rank[record.record_id] // size),
            min(3, 4 * density_rank[record.record_id] // size),
        )
        strata.setdefault(key, []).append(record)
    rng = random.Random(seed)
    for values in strata.values():
        rng.shuffle(values)
    selected = []
    while len(selected) < min(count, len(records)):
        progressed = False
        for key in sorted(strata):
            values = strata[key]
            if values and len(selected) < count:
                selected.append(values.pop())
                progressed = True
        if not progressed:
            break
    return sorted(selected, key=lambda item: item.record_id)


def _review_row(record, reviewer: str, split: str) -> dict[str, Any]:
    return {
        "record_id": record.record_id,
        "source_record_id": record.record_id,
        "source_record_ids": [record.record_id],
        "split": split,
        "text": record.text,
        "entities": [],
        "review_status": "pending_independent_review",
        "reviewer": reviewer,
        "annotation_provenance": "pending_human_full_gold",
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
    if not 0 < args.locked_records < args.records:
        raise ValueError("locked_records must be positive and smaller than records")
    selected = select_records_with_density(
        records, args.records, args.seed, args.baseline_dir
    )
    locked_ids = {
        row.record_id
        for row in sorted(
            selected,
            key=lambda item: hashlib.sha256(
                f"{args.seed}:locked:{item.record_id}".encode("utf-8")
            ).hexdigest(),
        )[: args.locked_records]
    }

    def split_for(record) -> str:
        return "locked_holdout" if record.record_id in locked_ids else "development"

    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    _write_jsonl(
        output / "reviewer_a.jsonl",
        [_review_row(row, "A", split_for(row)) for row in selected],
    )
    _write_jsonl(
        output / "reviewer_b.jsonl",
        [_review_row(row, "B", split_for(row)) for row in selected],
    )
    _write_jsonl(
        output / "adjudication.jsonl",
        [
            {
                **_review_row(row, "adjudicator", split_for(row)),
                "review_status": "pending_adjudication",
                "reviewer_a_entities": [],
                "reviewer_b_entities": [],
            }
            for row in selected
        ],
    )
    manifest = {
        "schema_version": "full_gold_annotation_packet_v2",
        "input_dir": str(args.input_dir),
        "records": len(selected),
        "development_records": len(selected) - len(locked_ids),
        "locked_holdout_records": len(locked_ids),
        "seed": args.seed,
        "record_ids": [row.record_id for row in selected],
        "development_ids": [row.record_id for row in selected if row.record_id not in locked_ids],
        "holdout_ids": sorted(locked_ids),
        "annotation_policy": "ANNOTATION_POLICY.md",
        "required_annotation_provenance": "human_full_gold",
        "baseline_dir_used_for_stratification": str(args.baseline_dir or ""),
        "predictions_included": False,
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"records={len(selected)} output={output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
