from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.leaderboard import (
    evaluate_leaderboard_gate,
    load_json,
    write_json_atomic,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Record and gate a leaderboard probe result.")
    parser.add_argument("--probe_manifest", required=True)
    parser.add_argument("--baseline_manifest", default="outputs/leaderboard_state/baseline.json")
    parser.add_argument("--ledger", default="outputs/leaderboard_state/ledger.jsonl")
    parser.add_argument("--best", default="outputs/leaderboard_state/best.json")
    parser.add_argument("--score", type=float, required=True)
    parser.add_argument("--wer", type=float, required=True)
    parser.add_argument("--assertion", type=float, required=True)
    parser.add_argument("--candidates", type=float, required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    probe = load_json(args.probe_manifest)
    baseline = load_json(args.baseline_manifest)
    result = {
        "score": args.score,
        "wer": args.wer,
        "assertion": args.assertion,
        "candidates": args.candidates,
    }
    accepted, reasons = evaluate_leaderboard_gate(
        str(probe["probe_type"]), baseline["metrics"], result
    )
    row = {
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "probe_name": probe["probe_name"],
        "probe_type": probe["probe_type"],
        "probe_manifest": str(Path(args.probe_manifest).resolve()),
        "archive_sha256": probe["archive_sha256"],
        "metrics": result,
        "delta": {key: result[key] - float(baseline["metrics"][key]) for key in result},
        "accepted": accepted,
        "reasons": reasons,
    }
    ledger = Path(args.ledger)
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    if accepted:
        current = load_json(args.best) if Path(args.best).is_file() else None
        if current is None or result["score"] > float(current["metrics"]["score"]):
            write_json_atomic(args.best, row)
    print(json.dumps({"accepted": accepted, "reasons": reasons, "delta": row["delta"]}))
    return 0 if accepted else 1


if __name__ == "__main__":
    raise SystemExit(main())
