from __future__ import annotations

import argparse
import json
from pathlib import Path


GRID = tuple(index / 100 for index in range(20, 96, 5))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Calibrate model decoders on out-of-fold predictions.")
    parser.add_argument("--task", choices=("entity", "assertion", "candidate"), required=True)
    parser.add_argument("--predictions", required=True)
    parser.add_argument("--output", required=True)
    return parser.parse_args()


def _rows(path: str) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line]


def _jaccard(left: set[str], right: set[str]) -> float:
    return 1.0 if not left and not right else len(left & right) / max(1, len(left | right))


def calibrate_entity(rows: list[dict]) -> dict:
    output = {}
    for entity_type in sorted({str(row["type"]) for row in rows}):
        values = [row for row in rows if str(row["type"]) == entity_type]
        best = (0.0, 0.5)
        for threshold in GRID:
            tp = sum(bool(row["correct"]) and float(row["confidence"]) >= threshold for row in values)
            fp = sum(not bool(row["correct"]) and float(row["confidence"]) >= threshold for row in values)
            fn = sum(bool(row["correct"]) and float(row["confidence"]) < threshold for row in values)
            f1 = 2 * tp / max(1, 2 * tp + fp + fn)
            best = max(best, (f1, threshold), key=lambda item: (item[0], -item[1]))
        output[entity_type] = {"threshold": best[1], "f1": best[0]}
    return output


def calibrate_assertion(rows: list[dict]) -> dict:
    labels = sorted({label for row in rows for label in row["probabilities"]})
    thresholds = {label: 0.5 for label in labels}
    for _ in range(3):
        for label in labels:
            best = (-1.0, thresholds[label])
            for threshold in GRID:
                proposal = {**thresholds, label: threshold}
                score = sum(
                    _jaccard(
                        {name for name, value in row["probabilities"].items() if value >= proposal[name]},
                        set(row.get("gold", [])),
                    )
                    for row in rows
                ) / max(1, len(rows))
                best = max(best, (score, threshold), key=lambda item: (item[0], -item[1]))
            thresholds[label] = best[1]
    return {"thresholds": thresholds, "jaccard": best[0]}


def _calibrate_candidate_group(rows: list[dict]) -> tuple[float, float, float]:
    best = (-1.0, 0.5, 0.08)
    for threshold in GRID:
        for margin_index in range(0, 31, 2):
            margin = margin_index / 100
            scores = []
            for row in rows:
                ranked = sorted(row["scores"].items(), key=lambda item: (-float(item[1]), item[0]))
                selected = set()
                if ranked and float(ranked[0][1]) >= threshold:
                    top = float(ranked[0][1])
                    selected = {
                        code for code, value in ranked[:2]
                        if float(value) >= threshold and top - float(value) <= margin
                    }
                scores.append(_jaccard(selected, set(row.get("gold", []))))
            value = sum(scores) / max(1, len(scores))
            best = max(best, (value, threshold, margin), key=lambda item: (item[0], -item[1], -item[2]))
    return best


def calibrate_candidate(rows: list[dict]) -> dict:
    best = _calibrate_candidate_group(rows)
    thresholds = {}
    margins = {}
    entity_types = sorted({str(row.get("type", "")) for row in rows if row.get("type")})
    for entity_type in entity_types:
        group = [row for row in rows if str(row.get("type")) == entity_type]
        if len(group) < 5:
            continue
        _, threshold, margin = _calibrate_candidate_group(group)
        thresholds[entity_type] = threshold
        margins[entity_type] = margin
    return {
        "jaccard": best[0],
        "threshold": best[1],
        "ambiguity_margin": best[2],
        "thresholds": thresholds,
        "ambiguity_margins": margins,
        "max_candidates": 2,
        "selection_policy": "calibrated_set_prediction",
    }


def main() -> int:
    args = parse_args()
    rows = _rows(args.predictions)
    if not rows:
        raise RuntimeError("Calibration predictions are empty")
    if args.task == "entity":
        result = calibrate_entity(rows)
    elif args.task == "assertion":
        result = calibrate_assertion(rows)
    else:
        result = calibrate_candidate(rows)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
