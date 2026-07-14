from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.io.records import load_records


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Rank untouched records by an auditable entity score-loss proxy."
    )
    parser.add_argument("--input_dir", default="test_data")
    parser.add_argument("--baseline_dir", required=True)
    parser.add_argument("--proposal_dir", required=True)
    parser.add_argument("--exclude_manifest", action="append", default=[])
    parser.add_argument("--top_k", type=int, default=20)
    parser.add_argument("--output", required=True)
    return parser.parse_args()


def _scale(value: float, values: list[float]) -> float:
    lower, upper = min(values), max(values)
    return 0.0 if upper <= lower else (value - lower) / (upper - lower)


def _overlap(left: dict, right: dict) -> bool:
    if str(left.get("type")) != str(right.get("type")):
        return False
    ls, le = (int(value) for value in left["position"])
    rs, re_ = (int(value) for value in right["position"])
    return max(ls, rs) < min(le, re_)


def main() -> int:
    args = parse_args()
    excluded: set[str] = set()
    for value in args.exclude_manifest:
        manifest = json.loads(Path(value).read_text(encoding="utf-8"))
        for key in ("record_ids", "development_ids", "holdout_ids", "excluded_record_ids"):
            excluded.update(str(item) for item in manifest.get(key, []))
    baseline_root = Path(args.baseline_dir)
    proposal_root = Path(args.proposal_dir)
    raw_rows = []
    for record in load_records(args.input_dir):
        if record.record_id in excluded:
            continue
        baseline = json.loads(
            (baseline_root / f"{record.record_id}.json").read_text(encoding="utf-8")
        )
        proposals = json.loads(
            (proposal_root / f"{record.record_id}.json").read_text(encoding="utf-8")
        )
        novel = [
            item for item in proposals if not any(_overlap(item, old) for old in baseline)
        ]
        length = len(record.text)
        density = 1000.0 * len(baseline) / max(1, length)
        disagreement = len(novel) / max(1, len(baseline))
        headings = sum(
            bool(
                re.match(r"^\s*(?:\d+[.)]|[-*])\s+", line)
                or any(
                    cue in line.casefold()
                    for cue in ("tiền sử", "triệu chứng", "kết quả", "đánh giá")
                )
            )
            for line in record.text.splitlines()
            if line.strip()
        )
        raw_rows.append(
            {
                "record_id": record.record_id,
                "length": length,
                "baseline_entities": len(baseline),
                "proposal_entities": len(proposals),
                "novel_same_type_nonoverlap_proposals": len(novel),
                "entity_density_per_1000_chars": density,
                "proposal_disagreement": disagreement,
                "section_complexity": headings,
            }
        )
    if not raw_rows:
        raise RuntimeError("No untouched records remain after exclusions")
    lengths = [float(row["length"]) for row in raw_rows]
    disagreements = [float(row["proposal_disagreement"]) for row in raw_rows]
    complexities = [float(row["section_complexity"]) for row in raw_rows]
    densities = [float(row["entity_density_per_1000_chars"]) for row in raw_rows]
    median_density = statistics.median(densities)
    density_gaps = [max(0.0, median_density - value) for value in densities]
    for row, density_gap in zip(raw_rows, density_gaps, strict=True):
        components = {
            "proposal_disagreement": _scale(
                float(row["proposal_disagreement"]), disagreements
            ),
            "document_length": _scale(float(row["length"]), lengths),
            "under_extraction_density_gap": _scale(density_gap, density_gaps),
            "section_complexity": _scale(
                float(row["section_complexity"]), complexities
            ),
        }
        row["score_components"] = components
        row["score_loss_proxy"] = (
            0.35 * components["proposal_disagreement"]
            + 0.25 * components["document_length"]
            + 0.25 * components["under_extraction_density_gap"]
            + 0.15 * components["section_complexity"]
        )
    ranked = sorted(
        raw_rows,
        key=lambda row: (-float(row["score_loss_proxy"]), int(row["record_id"])),
    )
    payload = {
        "schema_version": "v6_score_loss_ranking_v1",
        "weights": {
            "proposal_disagreement": 0.35,
            "document_length": 0.25,
            "under_extraction_density_gap": 0.25,
            "section_complexity": 0.15,
        },
        "excluded_records": len(excluded),
        "eligible_records": len(ranked),
        "top_k": min(args.top_k, len(ranked)),
        "selected_ids": [row["record_id"] for row in ranked[: args.top_k]],
        "ranking": ranked,
    }
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({key: payload[key] for key in ("eligible_records", "top_k", "selected_ids")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
