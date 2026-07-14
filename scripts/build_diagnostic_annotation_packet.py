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
from medical_kb_reasoning.extraction.sections import ClinicalSectionParser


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
    parser.add_argument(
        "--exclude_manifest",
        action="append",
        default=[],
        help="Manifest(s) whose record_ids must not be sampled again.",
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


def _baseline_density(records: list, baseline_dir: str | Path | None) -> dict[str, int]:
    if baseline_dir is None:
        return {record.record_id: 0 for record in records}
    root = Path(baseline_dir)
    result: dict[str, int] = {}
    for record in records:
        path = root / f"{record.record_id}.json"
        if not path.is_file():
            raise RuntimeError(f"Missing baseline output for stratification: {path}")
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, list):
            raise RuntimeError(f"Baseline output must be a list: {path}")
        result[record.record_id] = len(value)
    return result


def _rank_bins(values: dict[str, int], bins: int = 4) -> dict[str, int]:
    ordered = sorted(values, key=lambda record_id: (values[record_id], record_id))
    size = max(1, len(ordered))
    return {
        record_id: min(bins - 1, bins * index // size)
        for index, record_id in enumerate(ordered)
    }


def stratification_features(records: list, baseline_dir: str | Path | None) -> dict[str, dict]:
    """Return blinded document-level features; no entity prediction is copied."""

    parser = ClinicalSectionParser()
    lengths = {record.record_id: len(record.text) for record in records}
    densities = _baseline_density(records, baseline_dir)
    section_complexity = {
        record.record_id: len(parser.parse(record.text).spans) for record in records
    }
    length_bins = _rank_bins(lengths)
    density_bins = _rank_bins(densities)
    section_bins = _rank_bins(section_complexity)
    return {
        record.record_id: {
            "length": lengths[record.record_id],
            "baseline_entity_density": densities[record.record_id],
            "section_complexity": section_complexity[record.record_id],
            "stratum": [
                length_bins[record.record_id],
                density_bins[record.record_id],
                section_bins[record.record_id],
            ],
        }
        for record in records
    }


def select_locked_ids(records: list, count: int, seed: int, features: dict[str, dict]) -> set[str]:
    """Greedily balance every marginal stratum with deterministic hash tie-breaking."""

    selected: set[str] = set()
    total = len(records)
    all_ids = [record.record_id for record in records]
    totals: dict[tuple[int, int], int] = {}
    for record_id in all_ids:
        for axis, value in enumerate(features[record_id]["stratum"]):
            totals[(axis, int(value))] = totals.get((axis, int(value)), 0) + 1

    def cost(candidate: str, next_size: int) -> tuple[float, str]:
        candidate_ids = selected | {candidate}
        deviation = 0.0
        for key, population_count in totals.items():
            axis, value = key
            observed = sum(
                int(features[record_id]["stratum"][axis]) == value
                for record_id in candidate_ids
            )
            target = population_count * next_size / total
            deviation += abs(observed - target)
        tie = hashlib.sha256(f"{seed}:locked:{candidate}".encode("utf-8")).hexdigest()
        return deviation, tie

    while len(selected) < count:
        candidate = min(
            (record_id for record_id in all_ids if record_id not in selected),
            key=lambda record_id: cost(record_id, len(selected) + 1),
        )
        selected.add(candidate)
    return selected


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
    excluded_ids: set[str] = set()
    for value in args.exclude_manifest:
        manifest = json.loads(Path(value).read_text(encoding="utf-8"))
        excluded_ids.update(str(item) for item in manifest.get("record_ids", []))
        excluded_ids.update(str(item) for item in manifest.get("development_ids", []))
        excluded_ids.update(str(item) for item in manifest.get("holdout_ids", []))
    records = [row for row in records if row.record_id not in excluded_ids]
    if len(records) < args.records:
        raise RuntimeError(
            f"Only {len(records)} records remain after exclusions; requested {args.records}"
        )
    if not 0 < args.locked_records < args.records:
        raise ValueError("locked_records must be positive and smaller than records")
    selected = select_records_with_density(
        records, args.records, args.seed, args.baseline_dir
    )
    features = stratification_features(selected, args.baseline_dir)
    locked_ids = select_locked_ids(selected, args.locked_records, args.seed, features)

    def split_for(record) -> str:
        return "locked_holdout" if record.record_id in locked_ids else "development"

    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    reviewer_a_path = output / "reviewer_a.jsonl"
    reviewer_b_path = output / "reviewer_b.jsonl"
    adjudication_path = output / "adjudication.jsonl"
    _write_jsonl(
        reviewer_a_path,
        [_review_row(row, "A", split_for(row)) for row in selected],
    )
    _write_jsonl(
        reviewer_b_path,
        [_review_row(row, "B", split_for(row)) for row in selected],
    )
    _write_jsonl(
        adjudication_path,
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
        "schema_version": "full_gold_annotation_packet_v3",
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
        "excluded_record_ids": sorted(excluded_ids),
        "exclude_manifests": [str(value) for value in args.exclude_manifest],
        "stratification_axes": ["document_length", "baseline_entity_density", "section_complexity"],
        "stratification_features": features,
        "source_tree_sha256": hashlib.sha256(
            "\n".join(
                f"{row.record_id}:{hashlib.sha256(row.text.encode('utf-8')).hexdigest()}"
                for row in selected
            ).encode("utf-8")
        ).hexdigest(),
        "split_sha256": hashlib.sha256(
            json.dumps(
                {
                    "development_ids": [row.record_id for row in selected if row.record_id not in locked_ids],
                    "holdout_ids": sorted(locked_ids),
                },
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest(),
        "reviewer_a_sha256": hashlib.sha256(reviewer_a_path.read_bytes()).hexdigest(),
        "reviewer_b_sha256": hashlib.sha256(reviewer_b_path.read_bytes()).hexdigest(),
        "adjudication_template_sha256": hashlib.sha256(adjudication_path.read_bytes()).hexdigest(),
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"records={len(selected)} output={output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
