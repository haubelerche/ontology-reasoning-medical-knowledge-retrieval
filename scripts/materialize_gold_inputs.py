from __future__ import annotations

import argparse
import json
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Materialize reviewed JSONL text as inference inputs.")
    parser.add_argument("--gold", required=True)
    parser.add_argument("--output_dir", required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    rows = [
        json.loads(line)
        for line in Path(args.gold).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    expected = {f"{row['record_id']}.txt" for row in rows}
    for stale in output.glob("*.txt"):
        if stale.name not in expected:
            stale.unlink()
    for row in rows:
        (output / f"{row['record_id']}.txt").write_text(str(row["text"]), encoding="utf-8")
    print(f"records={len(rows)} output={output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
