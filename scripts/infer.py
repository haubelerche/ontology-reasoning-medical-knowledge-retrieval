from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.config import config_get, load_config
from medical_kb_reasoning.pipeline import BaselinePipeline


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run deterministic baseline inference.")
    parser.add_argument("--input_dir", default=None)
    parser.add_argument("--output_dir", default=None)
    parser.add_argument("--config", default="configs/baseline.yaml")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = load_config(args.config)
    input_dir = args.input_dir or config_get(config, "io.input_dir", "test/input")
    output_dir = args.output_dir or config_get(config, "io.output_dir", "outputs/final")
    if not Path(input_dir).exists():
        print(f"Input directory does not exist: {input_dir}", file=sys.stderr)
        print(
            "Pass --input_dir to the official extracted input directory or a local fixture directory.",
            file=sys.stderr,
        )
        return 2
    pipeline = BaselinePipeline(config)
    result = pipeline.run_batch(input_dir, output_dir)
    print(f"processed={result.processed} written={result.written} errors={len(result.errors)}")
    for error in result.errors:
        print(error, file=sys.stderr)
    return 1 if result.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
