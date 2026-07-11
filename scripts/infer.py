from __future__ import annotations

import argparse
import sys
import zipfile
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
    parser.add_argument(
        "--zip_output",
        default=None,
        help="Optional submission ZIP path; JSON files are stored under output/.",
    )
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
    print(f"audit {result.audit_summary()}")
    for error in result.errors:
        print(error, file=sys.stderr)
    if args.zip_output and not result.errors:
        zip_path = Path(args.zip_output)
        zip_path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for output_file in sorted(Path(output_dir).glob("*.json")):
                archive.write(output_file, arcname=f"output/{output_file.name}")
        print(f"zip={zip_path} files={result.written}")
    return 1 if result.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
