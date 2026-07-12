from __future__ import annotations

import argparse
import json
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export trace probabilities for threshold calibration.")
    parser.add_argument("--gold", required=True)
    parser.add_argument("--trace_dir", required=True)
    parser.add_argument("--output_dir", required=True)
    return parser.parse_args()


def _span(item: dict) -> tuple[int, int]:
    value = item.get("position") or [item["start"], item["end"]]
    return int(value[0]), int(value[1])


def _write(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8"
    )


def main() -> int:
    args = parse_args()
    gold_rows = [
        json.loads(line) for line in Path(args.gold).read_text(encoding="utf-8").splitlines() if line
    ]
    entity_rows, assertion_rows, candidate_rows = [], [], []
    for row in gold_rows:
        record_id = str(row["record_id"])
        trace_path = Path(args.trace_dir) / f"{record_id}.json"
        traces = json.loads(trace_path.read_text(encoding="utf-8")) if trace_path.is_file() else []
        gold = {(*_span(item), str(item["type"])): item for item in row.get("entities", [])}
        matched_gold: set[tuple] = set()
        for trace in traces:
            key = (*_span(trace), str(trace["type"]))
            entity_rows.append(
                {
                    "record_id": record_id,
                    "type": trace["type"],
                    "confidence": float(trace.get("confidence", 0.0)),
                    "correct": key in gold,
                }
            )
            if key not in gold:
                continue
            matched_gold.add(key)
            assertion = trace.get("assertion_classifier") or {}
            probabilities = assertion.get("probabilities")
            if probabilities:
                assertion_rows.append(
                    {
                        "record_id": record_id,
                        "probabilities": probabilities,
                        "gold": list(gold[key].get("assertions", [])),
                    }
                )
            scores = trace.get("candidate_reranker_scores") or {}
            if scores:
                candidate_rows.append(
                    {
                        "record_id": record_id,
                        "type": trace["type"],
                        "scores": scores,
                        "gold": list(gold[key].get("candidates", [])),
                    }
                )
        for key in set(gold) - matched_gold:
            entity_rows.append(
                {
                    "record_id": record_id,
                    "type": key[2],
                    "confidence": 0.0,
                    "correct": True,
                    "missing_gold": True,
                }
            )
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    _write(output / "entity.jsonl", entity_rows)
    _write(output / "assertion.jsonl", assertion_rows)
    _write(output / "candidate.jsonl", candidate_rows)
    print(
        json.dumps(
            {"entity": len(entity_rows), "assertion": len(assertion_rows), "candidate": len(candidate_rows)},
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
