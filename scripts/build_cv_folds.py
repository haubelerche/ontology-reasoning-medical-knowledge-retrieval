from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build deterministic record-grouped CV folds.")
    parser.add_argument("--gold", required=True)
    parser.add_argument("--output_dir", required=True)
    parser.add_argument("--folds", type=int, default=5)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def _signature(row: dict) -> tuple:
    entities = row.get("entities", [])
    return (
        tuple(sorted({item.get("type") for item in entities})),
        tuple(sorted({value for item in entities for value in item.get("assertions", [])})),
        any(item.get("candidates") for item in entities),
        len(entities) >= 5,
    )


def _write(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8"
    )


def main() -> int:
    args = parse_args()
    if args.folds < 2:
        raise ValueError("folds must be at least two")
    source = Path(args.gold)
    rows = [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines() if line]
    buckets: dict[tuple, list[dict]] = {}
    for row in rows:
        buckets.setdefault(_signature(row), []).append(row)
    assignments: dict[str, int] = {}
    cursor = 0
    for signature, values in sorted(buckets.items(), key=lambda item: repr(item[0])):
        ranked = sorted(
            values,
            key=lambda row: sha256(f"{args.seed}:{row['record_id']}".encode()).hexdigest(),
        )
        for row in ranked:
            assignments[str(row["record_id"])] = cursor % args.folds
            cursor += 1
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    folds = []
    for fold in range(args.folds):
        validation = [row for row in rows if assignments[str(row["record_id"])] == fold]
        train = [row for row in rows if assignments[str(row["record_id"])] != fold]
        fold_dir = output / f"fold_{fold}"
        fold_dir.mkdir(parents=True, exist_ok=True)
        _write(fold_dir / "train.jsonl", train)
        _write(fold_dir / "validation.jsonl", validation)
        folds.append({"fold": fold, "train": len(train), "validation": len(validation)})
    manifest = {
        "schema_version": "grouped_cv_manifest_v1",
        "source_sha256": sha256(source.read_bytes()).hexdigest(),
        "seed": args.seed,
        "folds": folds,
        "assignments": dict(sorted(assignments.items())),
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
