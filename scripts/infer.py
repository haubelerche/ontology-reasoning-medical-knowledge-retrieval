from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.config import config_get, load_config
from medical_kb_reasoning.pipeline import BaselinePipeline
from medical_kb_reasoning.provenance import (
    build_run_manifest,
    write_run_manifest,
    write_submission_zip,
)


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
    parser.add_argument(
        "--llm_cache_mode",
        choices=("read_write", "replay", "refresh"),
        default=None,
        help="Optional override for the configured local LLM cache mode.",
    )
    parser.add_argument(
        "--skip_llm_healthcheck",
        action="store_true",
        help="Allow cache replay without requiring a running llama.cpp server.",
    )
    parser.add_argument(
        "--manifest",
        default=None,
        help="Run manifest path; defaults to <output_dir>/run_manifest.yaml.",
    )
    parser.add_argument(
        "--no_manifest",
        action="store_true",
        help="Disable run manifest generation.",
    )
    parser.add_argument(
        "--disable_ontology",
        action="store_true",
        help="Disable ontology reranking for a controlled ablation run.",
    )
    parser.add_argument(
        "--trace_dir",
        default=None,
        help="Optional sidecar directory for entity source and scoring provenance.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = load_config(args.config)
    if args.llm_cache_mode:
        config.setdefault("llm", {})["cache_mode"] = args.llm_cache_mode
    if args.skip_llm_healthcheck:
        config.setdefault("llm", {})["required"] = False
    if args.disable_ontology:
        config.setdefault("ontology", {})["enable_reasoner"] = False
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
    result = pipeline.run_batch(input_dir, output_dir, trace_dir=args.trace_dir)
    print(f"processed={result.processed} written={result.written} errors={len(result.errors)}")
    print(f"audit {result.audit_summary()}")
    for error in result.errors:
        print(error, file=sys.stderr)
    zip_path = None
    if args.zip_output and not result.errors:
        output_files = {path.stem: path for path in Path(output_dir).glob("*.json")}
        zip_path = write_submission_zip(args.zip_output, output_files)
        print(f"zip={zip_path} files={result.written}")
    if not args.no_manifest:
        manifest_path = Path(args.manifest) if args.manifest else Path(output_dir) / "run_manifest.yaml"
        manifest = build_run_manifest(
            config_path=args.config,
            resolved_config=config,
            input_dir=input_dir,
            output_dir=output_dir,
            run_result=result,
            archive_path=zip_path,
        )
        write_run_manifest(manifest_path, manifest)
        print(f"manifest={manifest_path}")
    return 1 if result.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
