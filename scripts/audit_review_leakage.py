from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.review_contract import audit_split_leakage, enforce_split_contract


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit source and mention leakage in review data.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--maximum_mention_overlap", type=float, default=0.20)
    parser.add_argument("--report", default=None)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    path = Path(args.input)
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    audit = audit_split_leakage(rows)
    payload = audit.to_dict()
    if args.report:
        target = Path(args.report)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    enforce_split_contract(audit, maximum_mention_overlap=args.maximum_mention_overlap)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
