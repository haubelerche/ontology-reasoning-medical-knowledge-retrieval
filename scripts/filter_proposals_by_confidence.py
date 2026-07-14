from __future__ import annotations

import argparse
import json
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Deterministically cap an offline proposal source per record.")
    parser.add_argument("--input_dir", required=True)
    parser.add_argument("--output_dir", required=True)
    parser.add_argument("--maximum_per_record", type=int, required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    source = Path(args.input_dir)
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    records = proposals = 0
    for path in sorted(source.glob("*.json"), key=lambda item: item.name):
        if path.name == "manifest.json":
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, list):
            raise ValueError(f"Proposal payload must be a list: {path}")
        selected = sorted(
            payload,
            key=lambda item: (
                -float(item.get("confidence", 0.0)),
                int(item["position"][0]),
                int(item["position"][1]),
                str(item.get("type", "")),
            ),
        )[: max(1, args.maximum_per_record)]
        (output / path.name).write_text(
            json.dumps(selected, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        records += 1
        proposals += len(selected)
    manifest = {
        "schema_version": "filtered_offline_proposals_v1",
        "source": str(source),
        "records": records,
        "proposals": proposals,
        "maximum_per_record": args.maximum_per_record,
        "selection": "confidence_desc_span_type_deterministic",
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
