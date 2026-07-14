from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.config import load_config
from medical_kb_reasoning.io.records import load_records
from medical_kb_reasoning.modeling import TransformerEntityTagger


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export raw learned entities as proposal-only JSON files."
    )
    parser.add_argument("--input_dir", required=True)
    parser.add_argument("--output_dir", required=True)
    parser.add_argument("--config", required=True)
    parser.add_argument("--nbest", action="store_true")
    parser.add_argument("--minimum_token_probability", type=float, default=0.02)
    parser.add_argument("--labels_per_token", type=int, default=4)
    parser.add_argument("--maximum_span_tokens", type=int, default=12)
    parser.add_argument("--maximum_proposals", type=int, default=2000)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = load_config(args.config)
    if not bool(config.get("entity_extraction", {}).get("use_ner", False)):
        raise RuntimeError("Proposal export requires entity_extraction.use_ner=true")
    tagger = TransformerEntityTagger(config)
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    total = 0
    records = load_records(args.input_dir)
    for record in records:
        candidates = (
            tagger.extract_nbest(
                record.text,
                minimum_token_probability=args.minimum_token_probability,
                labels_per_token=args.labels_per_token,
                maximum_span_tokens=args.maximum_span_tokens,
                maximum_proposals=args.maximum_proposals,
            )
            if args.nbest
            else tagger.extract(record.text)
        )
        payload = [
            {
                "text": item.text,
                "position": [item.start, item.end],
                "type": item.type,
                "assertions": [],
                "candidates": [],
                "proposal_source": item.source,
                "confidence": item.confidence,
            }
            for item in candidates
        ]
        (output / f"{record.record_id}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        total += len(payload)
    print(f"records={len(records)} proposals={total} output={output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
