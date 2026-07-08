from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.config import config_get, load_config
from medical_kb_reasoning.pipeline.baseline import validate_output_directory


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate final JSON outputs.")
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
    if not Path(output_dir).exists():
        print(f"Output directory does not exist: {output_dir}", file=sys.stderr)
        return 2
    result = validate_output_directory(input_dir=input_dir, output_dir=output_dir, config_path=args.config)
    print(f"validated={result.written}/{result.processed} errors={len(result.errors)}")
    for error in result.errors:
        print(error, file=sys.stderr)
    return 1 if result.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
