from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.provenance import sha256_file


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create blinded dual-review packets and a locked holdout split."
    )
    parser.add_argument("--gold", default="data/dev/hard_dev.jsonl")
    parser.add_argument("--output_dir", default="data/dev/review")
    parser.add_argument("--holdout_fraction", type=float, default=0.30)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def split_rows(
    rows: list[dict[str, Any]], *, holdout_fraction: float, seed: int
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not 0.0 < holdout_fraction < 1.0:
        raise ValueError("holdout_fraction must be between zero and one")
    target = max(1, min(len(rows) - 1, round(len(rows) * holdout_fraction)))
    groups: dict[tuple, list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault(_stratum(row), []).append(row)
    holdout_ids: set[str] = set()
    for signature, members in sorted(groups.items(), key=lambda item: repr(item[0])):
        ranked = sorted(members, key=lambda row: _rank(row, seed))
        count = round(len(ranked) * holdout_fraction)
        if len(ranked) >= 3:
            count = max(1, count)
        holdout_ids.update(str(row["record_id"]) for row in ranked[:count])
    ranked_all = sorted(rows, key=lambda row: _rank(row, seed))
    if len(holdout_ids) < target:
        for row in ranked_all:
            holdout_ids.add(str(row["record_id"]))
            if len(holdout_ids) == target:
                break
    elif len(holdout_ids) > target:
        keep = sorted(
            (row for row in rows if str(row["record_id"]) in holdout_ids),
            key=lambda row: _rank(row, seed),
        )[:target]
        holdout_ids = {str(row["record_id"]) for row in keep}
    diagnostic = [row for row in rows if str(row["record_id"]) not in holdout_ids]
    holdout = [row for row in rows if str(row["record_id"]) in holdout_ids]
    return diagnostic, holdout


def _stratum(row: dict[str, Any]) -> tuple:
    entities = list(row.get("entities", []))
    types = tuple(sorted({str(item.get("type", "")) for item in entities}))
    assertions = tuple(
        sorted({str(value) for item in entities for value in item.get("assertions", [])})
    )
    has_candidates = any(item.get("candidates") for item in entities)
    return types, assertions, has_candidates, len(entities) >= 4


def _rank(row: dict[str, Any], seed: int) -> str:
    value = f"{seed}:{row['record_id']}".encode("utf-8")
    return sha256(value).hexdigest()


def _blinded_packet(row: dict[str, Any], split: str) -> dict[str, Any]:
    return {
        "record_id": row["record_id"],
        "text": row["text"],
        "entities": [],
        "split": split,
        "review_status": "pending_independent_review",
        "reviewer": "",
        "notes": "",
    }


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def main() -> int:
    args = parse_args()
    source = Path(args.gold)
    rows = [
        json.loads(line)
        for line in source.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    output = Path(args.output_dir)
    if output.exists() and any(output.iterdir()) and not args.overwrite:
        raise SystemExit(f"Review directory is not empty: {output}; pass --overwrite to replace it")
    output.mkdir(parents=True, exist_ok=True)
    diagnostic, holdout = split_rows(
        rows, holdout_fraction=args.holdout_fraction, seed=args.seed
    )
    machine = output / "machine_suggestions.jsonl"
    diagnostic_source = output / "diagnostic_source.jsonl"
    holdout_source = output / "holdout_source.jsonl"
    reviewer_a = output / "reviewer_a.jsonl"
    reviewer_b = output / "reviewer_b.jsonl"
    adjudication = output / "adjudication.jsonl"
    _write_jsonl(machine, rows)
    _write_jsonl(diagnostic_source, diagnostic)
    _write_jsonl(holdout_source, holdout)
    review_rows = [
        _blinded_packet(row, "diagnostic" if row in diagnostic else "holdout") for row in rows
    ]
    _write_jsonl(reviewer_a, review_rows)
    _write_jsonl(reviewer_b, review_rows)
    _write_jsonl(
        adjudication,
        [
            {
                **_blinded_packet(row, "diagnostic" if row in diagnostic else "holdout"),
                "review_status": "pending_adjudication",
                "reviewer_a_entities": [],
                "reviewer_b_entities": [],
            }
            for row in rows
        ],
    )
    manifest = {
        "schema_version": "gold_review_manifest_v1",
        "source": source.as_posix(),
        "source_sha256": sha256_file(source),
        "seed": args.seed,
        "holdout_fraction": args.holdout_fraction,
        "records": len(rows),
        "diagnostic_records": len(diagnostic),
        "holdout_records": len(holdout),
        "protocol": {
            "blinded": True,
            "independent_reviewers": 2,
            "adjudication_required": True,
            "holdout_locked_until_release": True,
        },
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
