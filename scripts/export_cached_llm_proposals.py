from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.config import load_config
from medical_kb_reasoning.extraction.llm import LlamaCppExtractor
from medical_kb_reasoning.io.records import load_records


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export offline cached Qwen entities as proposal-only JSON; never call the network."
    )
    parser.add_argument("--input_dir", required=True)
    parser.add_argument("--output_dir", required=True)
    parser.add_argument("--config", default="configs/hybrid.yaml")
    parser.add_argument("--cache_dir", default="outputs/llm_cache")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = load_config(args.config)
    llm = config.setdefault("llm", {})
    llm["cache_mode"] = "replay"
    llm["cache_dir"] = args.cache_dir
    llm["required"] = False
    llm["fail_on_chunk_error"] = False
    extractor = LlamaCppExtractor(config)
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    records = load_records(args.input_dir)
    total = 0
    for record in records:
        payload = []
        for item in extractor.extract(record):
            payload.append(
                {
                    "text": item.text,
                    "position": [item.start, item.end],
                    "type": item.type,
                    "assertions": [],
                    "candidates": [],
                    "proposal_source": "qwen_cached",
                    "confidence": item.confidence,
                }
            )
        (output / f"{record.record_id}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        total += len(payload)
    manifest = {
        "schema_version": "cached_llm_proposals_v1",
        "records": len(records),
        "proposals": total,
        "runtime_llm_allowed": False,
        "cache_mode": "replay",
        "stats": extractor.stats,
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
