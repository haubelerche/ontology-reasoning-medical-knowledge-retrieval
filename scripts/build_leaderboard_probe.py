from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from compare_outputs import compare
from medical_kb_reasoning.leaderboard import (
    assert_baseline_unchanged,
    assert_probe_invariants,
    file_sha256,
    load_json,
    output_tree_sha256,
    write_json_atomic,
)
from medical_kb_reasoning.provenance import write_submission_zip


PROBE_DEFAULTS = {
    "assertion": ("assertion", "preserve"),
    "candidate": ("candidate", "contradiction_repair"),
    "verifier": ("verification", "preserve"),
    "composition": ("verification,assertion,candidate", "contradiction_repair"),
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a controlled leaderboard probe.")
    parser.add_argument("--probe_name", required=True)
    parser.add_argument("--probe_type", choices=tuple(PROBE_DEFAULTS), required=True)
    parser.add_argument("--baseline_manifest", default="outputs/leaderboard_state/baseline.json")
    parser.add_argument("--input_dir", default="test_data")
    parser.add_argument("--output_dir", required=True)
    parser.add_argument("--config", default="configs/baseline.yaml")
    parser.add_argument("--stages", default=None)
    parser.add_argument("--candidate_policy", default=None)
    parser.add_argument("--archive", default="output.zip")
    parser.add_argument("--state_dir", default="outputs/leaderboard_state")
    return parser.parse_args()


def _run(command: list[str]) -> None:
    subprocess.run(command, cwd=ROOT, check=True)


def main() -> int:
    args = parse_args()
    baseline = load_json(args.baseline_manifest)
    assert_baseline_unchanged(baseline)
    baseline_dir = Path(str(baseline["baseline_dir"]))
    default_stages, default_policy = PROBE_DEFAULTS[args.probe_type]
    stages = args.stages or default_stages
    policy = args.candidate_policy or default_policy
    if args.probe_type != "composition" and (stages, policy) != (
        default_stages,
        default_policy,
    ):
        raise RuntimeError(
            f"{args.probe_type} probe must use stages={default_stages!r} "
            f"candidate_policy={default_policy!r}"
        )

    output_dir = Path(args.output_dir)
    repeat_dir = output_dir.with_name(output_dir.name + "_repeat")
    for target in (output_dir, repeat_dir):
        _run(
            [
                sys.executable,
                "scripts/remap_outputs.py",
                "--config",
                args.config,
                "--input_dir",
                args.input_dir,
                "--source_dir",
                str(baseline_dir),
                "--output_dir",
                str(target),
                "--stages",
                stages,
                "--candidate_policy",
                policy,
            ]
        )
        _run(
            [
                sys.executable,
                "scripts/validate_outputs.py",
                "--input_dir",
                args.input_dir,
                "--output_dir",
                str(target),
                "--config",
                args.config,
            ]
        )

    first_hash = output_tree_sha256(output_dir)
    repeat_hash = output_tree_sha256(repeat_dir)
    if first_hash != repeat_hash:
        raise RuntimeError(
            f"Probe inference is nondeterministic: first={first_hash} repeat={repeat_hash}"
        )
    comparison = compare(baseline_dir, output_dir)
    assert_probe_invariants(args.probe_type, comparison["summary"])

    output_files = {path.stem: path for path in output_dir.glob("*.json")}
    archive = write_submission_zip(args.archive, output_files)
    root_archives = sorted(path.name for path in ROOT.glob("*.zip"))
    if root_archives != [Path(args.archive).name]:
        raise RuntimeError(f"Exactly one root submission ZIP is allowed: {root_archives}")

    manifest_path = Path(args.state_dir) / "probes" / f"{args.probe_name}.json"
    payload = {
        "schema_version": "leaderboard_probe_v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "probe_name": args.probe_name,
        "probe_type": args.probe_type,
        "baseline_manifest": str(Path(args.baseline_manifest).resolve()),
        "baseline_tree_sha256": baseline["tree_sha256"],
        "config": str(Path(args.config).resolve()),
        "config_sha256": file_sha256(args.config),
        "stages": stages.split(","),
        "candidate_policy": policy,
        "output_dir": str(output_dir.resolve()),
        "output_tree_sha256": first_hash,
        "repeat_tree_sha256": repeat_hash,
        "delta": comparison["summary"],
        "archive": str(Path(archive).resolve()),
        "archive_sha256": file_sha256(archive),
        "records": len(output_files),
    }
    write_json_atomic(manifest_path, payload)
    print(
        f"probe={args.probe_name} type={args.probe_type} manifest={manifest_path} "
        f"archive_sha256={payload['archive_sha256']} delta={payload['delta']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
