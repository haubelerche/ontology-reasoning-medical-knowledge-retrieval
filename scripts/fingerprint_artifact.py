from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.config import load_config
from medical_kb_reasoning.provenance import build_run_manifest, sha256_file, write_run_manifest


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fingerprint and cross-check a scored artifact.")
    parser.add_argument("--archive", default="output.zip")
    parser.add_argument("--output_dir", default="outputs/candidate_verified_final_v24")
    parser.add_argument("--input_dir", default="test_data")
    parser.add_argument("--config", default="configs/hybrid.yaml")
    parser.add_argument("--manifest", default="outputs/debug_33/scored_artifact_manifest.yaml")
    parser.add_argument("--external_score", type=float, default=None)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    archive_path = Path(args.archive)
    output_root = Path(args.output_dir)
    output_files = {path.stem: path for path in output_root.glob("*.json")}
    with zipfile.ZipFile(archive_path) as archive:
        names = archive.namelist()
        archive_ids = {Path(name).stem for name in names if name.startswith("output/")}
        mismatched = []
        for record_id in sorted(set(output_files) & archive_ids):
            if archive.read(f"output/{record_id}.json") != output_files[record_id].read_bytes():
                mismatched.append(record_id)
    verification = {
        "archive_sha256": sha256_file(archive_path),
        "archive_files": len(archive_ids),
        "output_files": len(output_files),
        "missing_from_archive": sorted(set(output_files) - archive_ids),
        "extra_in_archive": sorted(archive_ids - set(output_files)),
        "content_mismatches": mismatched,
        "content_identical": not (
            set(output_files) ^ archive_ids or mismatched
        ),
    }
    manifest = build_run_manifest(
        config_path=args.config,
        resolved_config=load_config(args.config),
        input_dir=args.input_dir,
        output_dir=args.output_dir,
        run_result={
            "artifact_verification": verification,
            "external_score": args.external_score,
            "score_status": "pending_submission" if args.external_score is None else "scored",
        },
        archive_path=args.archive,
    )
    write_run_manifest(args.manifest, manifest)
    print(json.dumps(verification, ensure_ascii=False, indent=2))
    print(f"manifest={args.manifest}")
    return 0 if verification["content_identical"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
