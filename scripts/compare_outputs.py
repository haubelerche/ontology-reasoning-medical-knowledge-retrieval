from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict
import json
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.evaluation import evaluate_paths


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compare two output runs for controlled ablations."
    )
    parser.add_argument("--left", required=True)
    parser.add_argument("--right", required=True)
    parser.add_argument("--gold", default=None)
    parser.add_argument("--json_report", default=None)
    return parser.parse_args()


def _full_key(item: dict) -> tuple[int, int, str, str]:
    start, end = item["position"]
    return int(start), int(end), str(item.get("type", "")), str(item.get("text", ""))


def compare(left: Path, right: Path, gold: str | None = None) -> dict:
    record_ids = sorted(
        {path.stem for path in left.glob("*.json")}
        | {path.stem for path in right.glob("*.json")},
        key=lambda value: (int(value), value) if value.isdigit() else (10**9, value),
    )
    totals: Counter[str] = Counter()
    records: list[dict] = []
    for record_id in record_ids:
        left_path = left / f"{record_id}.json"
        right_path = right / f"{record_id}.json"
        left_items = json.loads(left_path.read_text(encoding="utf-8")) if left_path.exists() else []
        right_items = (
            json.loads(right_path.read_text(encoding="utf-8")) if right_path.exists() else []
        )
        diff = _compare_record(left_items, right_items)
        row = {
            "record_id": record_id,
            "left_entities": len(left_items),
            "right_entities": len(right_items),
            **diff["counts"],
        }
        totals.update({key: int(value) for key, value in row.items() if key != "record_id"})
        if any(
            row[key]
            for key in (
                "added",
                "removed",
                "boundary_changes",
                "type_changes",
                "assertion_changes",
                "candidate_changes",
            )
        ):
            row["changes"] = diff["changes"]
            records.append(row)
    payload: dict = {"summary": dict(sorted(totals.items())), "changed_records": records}
    if gold:
        left_report = evaluate_paths(gold, left).report
        right_report = evaluate_paths(gold, right).report
        payload["scores"] = {
            "left": asdict(left_report),
            "right": asdict(right_report),
            "delta": {
                "final_score": right_report.final_score - left_report.final_score,
                "text_score": right_report.text_score - left_report.text_score,
                "assertions_score": right_report.assertion_jaccard - left_report.assertion_jaccard,
                "candidates_score": right_report.candidate_jaccard - left_report.candidate_jaccard,
                "entity_precision": right_report.entity_precision - left_report.entity_precision,
                "entity_recall": right_report.entity_recall - left_report.entity_recall,
            },
        }
    return payload


def _compare_record(left_items: list[dict], right_items: list[dict]) -> dict[str, Any]:
    left_remaining = set(range(len(left_items)))
    right_remaining = set(range(len(right_items)))
    pairs: list[tuple[int, int, str]] = []

    right_by_key: dict[tuple[int, int, str, str], list[int]] = {}
    for index, item in enumerate(right_items):
        right_by_key.setdefault(_full_key(item), []).append(index)
    for left_index, item in enumerate(left_items):
        choices = right_by_key.get(_full_key(item), [])
        right_index = next((value for value in choices if value in right_remaining), None)
        if right_index is None:
            continue
        pairs.append((left_index, right_index, "exact"))
        left_remaining.remove(left_index)
        right_remaining.remove(right_index)

    _pair_remaining(
        left_items,
        right_items,
        left_remaining,
        right_remaining,
        pairs,
        kind="type",
    )
    _pair_remaining(
        left_items,
        right_items,
        left_remaining,
        right_remaining,
        pairs,
        kind="boundary",
    )

    counts: Counter[str] = Counter(
        {
            "added": len(right_remaining),
            "removed": len(left_remaining),
            "boundary_changes": sum(kind == "boundary" for _, _, kind in pairs),
            "type_changes": sum(kind == "type" for _, _, kind in pairs),
        }
    )
    changes: list[dict] = []
    for left_index, right_index, kind in pairs:
        left, right = left_items[left_index], right_items[right_index]
        assertion_changed = set(left.get("assertions", [])) != set(right.get("assertions", []))
        candidate_changed = set(left.get("candidates", [])) != set(right.get("candidates", []))
        counts["assertion_changes"] += int(assertion_changed)
        counts["candidate_changes"] += int(candidate_changed)
        if kind != "exact" or assertion_changed or candidate_changed:
            changes.append(
                {
                    "kind": kind,
                    "before": left,
                    "after": right,
                    "assertion_changed": assertion_changed,
                    "candidate_changed": candidate_changed,
                }
            )
    changes.extend(
        {"kind": "removed", "before": left_items[index], "after": None}
        for index in sorted(left_remaining)
    )
    changes.extend(
        {"kind": "added", "before": None, "after": right_items[index]}
        for index in sorted(right_remaining)
    )
    for key in ("assertion_changes", "candidate_changes"):
        counts.setdefault(key, 0)
    return {"counts": dict(counts), "changes": changes}


def _pair_remaining(
    left_items: list[dict],
    right_items: list[dict],
    left_remaining: set[int],
    right_remaining: set[int],
    pairs: list[tuple[int, int, str]],
    *,
    kind: str,
) -> None:
    candidates: list[tuple[float, int, int]] = []
    for left_index in left_remaining:
        left = left_items[left_index]
        for right_index in right_remaining:
            right = right_items[right_index]
            if kind == "type":
                if (
                    left.get("text") != right.get("text")
                    or left.get("position") != right.get("position")
                ):
                    continue
                score = 1.0
            else:
                if left.get("type") != right.get("type"):
                    continue
                score = _span_iou(left.get("position", []), right.get("position", []))
                if score <= 0 or not _boundary_related(left, right):
                    continue
            candidates.append((score, left_index, right_index))
    for _, left_index, right_index in sorted(candidates, reverse=True):
        if left_index not in left_remaining or right_index not in right_remaining:
            continue
        pairs.append((left_index, right_index, kind))
        left_remaining.remove(left_index)
        right_remaining.remove(right_index)


def _span_iou(left: list, right: list) -> float:
    if len(left) != 2 or len(right) != 2:
        return 0.0
    overlap = max(0, min(int(left[1]), int(right[1])) - max(int(left[0]), int(right[0])))
    union = max(int(left[1]), int(right[1])) - min(int(left[0]), int(right[0]))
    return overlap / union if union else 0.0


def _boundary_related(left: dict, right: dict) -> bool:
    left_text = str(left.get("text", "")).strip(" \t\r\n:*.-")
    right_text = str(right.get("text", "")).strip(" \t\r\n:*.-")
    left_start, _ = left.get("position", [None, None])
    right_start, _ = right.get("position", [None, None])
    return left_text == right_text or left_start == right_start


def main() -> int:
    args = parse_args()
    payload = compare(Path(args.left), Path(args.right), args.gold)
    rendered = json.dumps(payload, ensure_ascii=False, indent=2)
    print(json.dumps(payload, ensure_ascii=True, indent=2))
    if args.json_report:
        target = Path(args.json_report)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(rendered + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
