from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from scripts.train_span_selector import _proposal_entities, _rows


LOCKED_SPLITS = {"locked_holdout", "locked_validation", "holdout"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit exact recall and residual FN taxonomy of a proposal union.")
    parser.add_argument("--gold", required=True)
    parser.add_argument("--proposal_dir", action="append", required=True)
    parser.add_argument("--report", default=None)
    parser.add_argument("--ledger", default=None)
    return parser.parse_args()


def _overlap(left_start: int, left_end: int, right_start: int, right_end: int) -> int:
    return max(0, min(left_end, right_end) - max(left_start, right_start))


def audit(rows: list[dict], roots: list[Path]) -> tuple[dict, list[dict]]:
    counts: dict[str, Counter[str]] = {
        "development": Counter(),
        "locked_holdout": Counter(),
    }
    by_type: dict[str, Counter[str]] = {}
    ledger = []
    for row in rows:
        raw_text = str(row["text"])
        split = (
            "locked_holdout"
            if str(row.get("split", "")).lower() in LOCKED_SPLITS
            else "development"
        )
        proposals = _proposal_entities(row, roots)
        exact = {(item.start, item.end, item.type) for item in proposals}
        for gold in row.get("entities", []):
            start, end = map(int, gold["position"])
            entity_type = str(gold["type"])
            key = (start, end, entity_type)
            bucket = by_type.setdefault(entity_type, Counter())
            counts[split]["gold"] += 1
            bucket[f"{split}_gold"] += 1
            if key in exact:
                counts[split]["hit"] += 1
                bucket[f"{split}_hit"] += 1
                continue
            same_span = [item for item in proposals if item.start == start and item.end == end]
            same_type_overlap = [
                item
                for item in proposals
                if item.type == entity_type and _overlap(start, end, item.start, item.end)
            ]
            if same_span:
                taxonomy = "wrong_type_only"
            elif same_type_overlap:
                taxonomy = "boundary_only"
            elif any(item.text == gold.get("text") and item.type == entity_type for item in proposals):
                taxonomy = "wrong_occurrence"
            else:
                taxonomy = "no_candidate"
            counts[split][taxonomy] += 1
            bucket[f"{split}_{taxonomy}"] += 1
            ledger.append(
                {
                    "record_id": str(row["record_id"]),
                    "split": split,
                    "text": str(gold.get("text", raw_text[start:end])),
                    "position": [start, end],
                    "type": entity_type,
                    "taxonomy": taxonomy,
                    "nearby": [
                        {
                            "text": item.text,
                            "position": [item.start, item.end],
                            "type": item.type,
                            "sources": item.sources,
                        }
                        for item in sorted(
                            same_span or same_type_overlap,
                            key=lambda item: (item.start, item.end, item.type),
                        )[:10]
                    ],
                }
            )
    summary = {}
    for split, values in counts.items():
        payload = dict(sorted(values.items()))
        payload["exact_recall"] = values["hit"] / max(1, values["gold"])
        payload["selector_span_coverage"] = (
            values["hit"] + values["wrong_type_only"]
        ) / max(1, values["gold"])
        summary[split] = payload
    return {
        "schema_version": "proposal_pool_audit_v1",
        "proposal_dirs": [str(path) for path in roots],
        "summary": summary,
        "by_type": {key: dict(sorted(value.items())) for key, value in sorted(by_type.items())},
        "false_negative_records": len({item["record_id"] for item in ledger}),
    }, ledger


def main() -> int:
    args = parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    report, ledger = audit(_rows(Path(args.gold)), [Path(value) for value in args.proposal_dir])
    if args.report:
        target = Path(args.report)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.ledger:
        target = Path(args.ledger)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in ledger),
            encoding="utf-8",
        )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
