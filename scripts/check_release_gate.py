from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.evaluation import evaluate_paths


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Enforce the single 40+ fail-closed release contract.")
    parser.add_argument("--gold", required=True)
    parser.add_argument("--gold_manifest", required=True)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--candidate_repeat", required=True)
    parser.add_argument("--runtime_report", required=True)
    parser.add_argument("--report", default="outputs/release_40plus_gate.json")
    parser.add_argument("--leaderboard_baseline_score", type=float, default=0.383696)
    parser.add_argument("--minimum_exact_f1_gain", type=float, default=0.08)
    parser.add_argument("--minimum_recall_gain", type=float, default=0.12)
    parser.add_argument("--maximum_precision_regression", type=float, default=0.02)
    parser.add_argument("--minimum_wer_improvement", type=float, default=0.03)
    parser.add_argument("--minimum_candidate_gain", type=float, default=0.04)
    parser.add_argument("--maximum_assertion_regression", type=float, default=0.005)
    parser.add_argument("--minimum_median_gain", type=float, default=0.04)
    parser.add_argument("--minimum_bootstrap_lower", type=float, default=0.02)
    parser.add_argument("--minimum_estimated_official", type=float, default=0.41)
    parser.add_argument("--maximum_runtime_seconds", type=float, default=600.0)
    parser.add_argument("--expected_records", type=int, default=0)
    parser.add_argument("--bootstrap_samples", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def _record_formula(row) -> float:
    return 0.3 * row.text_score + 0.3 * row.assertions_score + 0.4 * row.candidates_score


def _paired_bootstrap_delta(baseline, candidate, samples: int, seed: int) -> dict:
    left = {row.record_id: row for row in baseline.records}
    right = {row.record_id: row for row in candidate.records}
    if not left or set(left) != set(right):
        raise RuntimeError("Baseline and candidate record ids are not aligned")
    ids = sorted(left)
    rng = random.Random(seed)
    deltas = []
    for _ in range(max(1, samples)):
        chosen = [ids[rng.randrange(len(ids))] for _ in ids]
        deltas.append(
            sum(_record_formula(right[value]) - _record_formula(left[value]) for value in chosen)
            / len(chosen)
        )
    ordered = sorted(deltas)

    def percentile(q: float) -> float:
        position = q * (len(ordered) - 1)
        lower = int(position)
        upper = min(len(ordered) - 1, lower + 1)
        fraction = position - lower
        return ordered[lower] * (1.0 - fraction) + ordered[upper] * fraction

    return {"lower_95": percentile(0.025), "median": percentile(0.5), "upper_95": percentile(0.975)}


def _tree_hash(root: str | Path) -> str:
    directory = Path(root)
    digest = sha256()
    for path in sorted(directory.glob("*.json"), key=lambda item: item.name):
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _integrity(gold_path: str | Path, output_dir: str | Path, expected: int) -> dict:
    gold_rows = [
        json.loads(line)
        for line in Path(gold_path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    texts = {str(row["record_id"]): str(row["text"]) for row in gold_rows}
    root = Path(output_dir)
    files = sorted(root.glob("*.json"))
    errors = []
    if len(files) != expected:
        errors.append(f"file_count={len(files)} expected={expected}")
    if expected == len(texts) and {path.stem for path in files} != set(texts):
        errors.append("record_id_set_mismatch")
    for path in files:
        try:
            items = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"{path.name}:invalid_json:{exc}")
            continue
        if not isinstance(items, list):
            errors.append(f"{path.name}:root_not_list")
            continue
        text = texts.get(path.stem)
        spans = []
        for index, item in enumerate(items):
            try:
                start, end = map(int, item["position"])
                if text is not None and (not 0 <= start < end <= len(text) or text[start:end] != item["text"]):
                    raise ValueError("span_text_mismatch")
                if not isinstance(item.get("assertions", []), list) or not isinstance(item.get("candidates", []), list):
                    raise ValueError("schema_list_mismatch")
                if any(max(start, left) < min(end, right) for left, right in spans):
                    raise ValueError("overlap")
                spans.append((start, end))
            except (KeyError, TypeError, ValueError) as exc:
                errors.append(f"{path.name}:{index}:{exc}")
    return {"files": len(files), "errors": errors, "passed": not errors}


def main() -> int:
    args = parse_args()
    manifest = json.loads(Path(args.gold_manifest).read_text(encoding="utf-8"))
    human_gold = bool(manifest.get("release_gate_eligible")) and bool(manifest.get("human_reviewed"))
    baseline_result = evaluate_paths(args.gold, args.baseline)
    candidate_result = evaluate_paths(args.gold, args.candidate)
    baseline = baseline_result.report
    candidate = candidate_result.report
    interval = _paired_bootstrap_delta(
        baseline_result, candidate_result, args.bootstrap_samples, args.seed
    )
    local_gain = candidate.final_score - baseline.final_score
    estimated_official = args.leaderboard_baseline_score + local_gain
    expected = args.expected_records or len(candidate_result.records)
    integrity = _integrity(args.gold, args.candidate, expected)
    repeat_integrity = _integrity(args.gold, args.candidate_repeat, expected)
    tree_hash = _tree_hash(args.candidate)
    repeat_hash = _tree_hash(args.candidate_repeat)
    runtime = json.loads(Path(args.runtime_report).read_text(encoding="utf-8"))
    runtime_seconds = float(runtime.get("runtime_seconds", runtime.get("elapsed_seconds", -1)))
    checks = {
        "human_independent_gold": human_gold,
        "exact_entity_f1_gain": candidate.exact_entity_f1 - baseline.exact_entity_f1 >= args.minimum_exact_f1_gain,
        "entity_recall_gain": candidate.exact_entity_recall - baseline.exact_entity_recall >= args.minimum_recall_gain,
        "precision_regression": candidate.exact_entity_precision - baseline.exact_entity_precision >= -args.maximum_precision_regression,
        "wer_improvement": baseline.text_wer - candidate.text_wer >= args.minimum_wer_improvement,
        "candidate_jaccard_gain": candidate.candidate_jaccard - baseline.candidate_jaccard >= args.minimum_candidate_gain,
        "assertion_regression": candidate.assertion_jaccard - baseline.assertion_jaccard >= -args.maximum_assertion_regression,
        "holdout_median_gain": interval["median"] >= args.minimum_median_gain,
        "bootstrap_lower_95": interval["lower_95"] >= args.minimum_bootstrap_lower,
        "estimated_official": estimated_official >= args.minimum_estimated_official,
        "candidate_integrity": integrity["passed"],
        "repeat_integrity": repeat_integrity["passed"],
        "deterministic_tree_hash": tree_hash == repeat_hash,
        "runtime": 0 <= runtime_seconds <= args.maximum_runtime_seconds,
        "boundary_violations": candidate.word_boundary_violations == 0,
        "overlap_violations": candidate.same_type_containments == 0,
    }
    payload = {
        "schema_version": "release_40plus_gate_v1",
        "passed": all(checks.values()),
        "checks": checks,
        "baseline": baseline_result.to_dict(include_records=False),
        "candidate": candidate_result.to_dict(include_records=False),
        "deltas": {
            "local_official_formula": local_gain,
            "exact_entity_f1": candidate.exact_entity_f1 - baseline.exact_entity_f1,
            "exact_entity_recall": candidate.exact_entity_recall - baseline.exact_entity_recall,
            "exact_entity_precision": candidate.exact_entity_precision - baseline.exact_entity_precision,
            "wer_improvement": baseline.text_wer - candidate.text_wer,
            "candidate_jaccard": candidate.candidate_jaccard - baseline.candidate_jaccard,
            "assertion_jaccard": candidate.assertion_jaccard - baseline.assertion_jaccard,
        },
        "paired_bootstrap": interval,
        "estimated_official": estimated_official,
        "integrity": integrity,
        "repeat_integrity": repeat_integrity,
        "output_tree_sha256": tree_hash,
        "repeat_tree_sha256": repeat_hash,
        "runtime_seconds": runtime_seconds,
    }
    target = Path(args.report)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
