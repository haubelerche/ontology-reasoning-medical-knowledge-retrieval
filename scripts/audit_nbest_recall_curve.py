from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.constants import ENTITY_TYPES
from medical_kb_reasoning.extraction.boundary_variants import generate_boundary_variants
from medical_kb_reasoning.schemas import Entity
from scripts.train_span_selector import _proposal_entities, _rows


LOCKED_SPLITS = {"locked_holdout", "locked_validation", "holdout"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Measure exact proposal recall against top-K n-best cost.")
    parser.add_argument("--gold", required=True)
    parser.add_argument("--ranked_dir", required=True)
    parser.add_argument("--fixed_dir", action="append", default=[])
    parser.add_argument("--k", action="append", type=int, default=[])
    parser.add_argument("--report", default=None)
    return parser.parse_args()


def _ranked_entities(row: dict, root: Path) -> list[Entity]:
    raw_text = str(row["text"])
    payload = json.loads((root / f"{row['record_id']}.json").read_text(encoding="utf-8"))
    output = []
    for item in payload:
        start, end = map(int, item["position"])
        if str(item.get("type")) not in ENTITY_TYPES or raw_text[start:end] != item.get("text"):
            continue
        output.append(
            Entity(
                text=raw_text[start:end],
                start=start,
                end=end,
                type=str(item["type"]),
                confidence=float(item.get("confidence", 0.0)),
                sources=[str(item.get("proposal_source", "ranked"))],
            )
        )
    return sorted(output, key=lambda item: (-item.confidence, item.start, item.end, item.type))


def main() -> int:
    args = parse_args()
    rows = _rows(Path(args.gold))
    fixed_roots = [Path(value) for value in args.fixed_dir]
    ranked_root = Path(args.ranked_dir)
    ks = sorted(set(args.k or [50, 100, 200, 400, 800, 1200, 2000]))
    counts = {
        k: {
            "development": {"gold": 0, "span_hit": 0, "typed_hit": 0},
            "locked_holdout": {"gold": 0, "span_hit": 0, "typed_hit": 0},
        }
        for k in ks
    }
    for row in rows:
        split = (
            "locked_holdout"
            if str(row.get("split", "")).lower() in LOCKED_SPLITS
            else "development"
        )
        fixed = _proposal_entities(row, fixed_roots)
        ranked = _ranked_entities(row, ranked_root)
        for k in ks:
            selected = ranked[:k]
            expanded = [*fixed, *selected]
            expanded.extend(
                variant for entity in selected for variant in generate_boundary_variants(entity, str(row["text"]))
            )
            spans = {(item.start, item.end) for item in expanded}
            typed = {(item.start, item.end, item.type) for item in expanded}
            for gold in row.get("entities", []):
                start, end = map(int, gold["position"])
                entity_type = str(gold["type"])
                counts[k][split]["gold"] += 1
                counts[k][split]["span_hit"] += int((start, end) in spans)
                counts[k][split]["typed_hit"] += int((start, end, entity_type) in typed)
    curve = {}
    for k in ks:
        curve[str(k)] = {}
        for split, values in counts[k].items():
            curve[str(k)][split] = {
                **values,
                "span_recall": values["span_hit"] / max(1, values["gold"]),
                "typed_recall": values["typed_hit"] / max(1, values["gold"]),
            }
    report = {
        "schema_version": "nbest_recall_curve_v1",
        "ranked_dir": str(ranked_root),
        "fixed_dirs": [str(value) for value in fixed_roots],
        "curve": curve,
    }
    if args.report:
        target = Path(args.report)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
