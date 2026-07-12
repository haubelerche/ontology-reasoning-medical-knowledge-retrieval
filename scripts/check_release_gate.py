from __future__ import annotations

import argparse
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.evaluation import evaluate_paths, gates_pass


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Enforce the 45+ release contract.")
    parser.add_argument("--gold", required=True)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--minimum_gain", type=float, default=0.08)
    parser.add_argument("--max_component_regression", type=float, default=0.01)
    parser.add_argument("--max_type_recall_regression", type=float, default=0.02)
    parser.add_argument("--bootstrap_samples", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--require_threshold_gate", action="store_true")
    return parser.parse_args()


def _paired_bootstrap_delta(baseline, candidate, samples: int, seed: int) -> dict:
    if len(baseline.records) != len(candidate.records) or not baseline.records:
        raise RuntimeError("Baseline and candidate evaluations must contain aligned records")
    left = {row.record_id: row for row in baseline.records}
    right = {row.record_id: row for row in candidate.records}
    if set(left) != set(right):
        raise RuntimeError("Baseline and candidate record ids are not aligned")
    ids = sorted(left)
    rng = random.Random(seed)
    deltas = []
    for _ in range(max(1, samples)):
        chosen = [ids[rng.randrange(len(ids))] for _ in ids]

        def score(table):
            rows = [table[value] for value in chosen]
            text = sum(row.text_score for row in rows) / len(rows)
            assertion = sum(row.assertions_score for row in rows) / len(rows)
            weight = sum(row.candidate_weight for row in rows)
            candidates = sum(row.candidates_score * row.candidate_weight for row in rows) / max(1, weight)
            return 0.3 * text + 0.3 * assertion + 0.4 * candidates

        deltas.append(score(right) - score(left))
    ordered = sorted(deltas)

    def percentile(q: float) -> float:
        position = q * (len(ordered) - 1)
        lower = int(position)
        upper = min(len(ordered) - 1, lower + 1)
        fraction = position - lower
        return ordered[lower] * (1.0 - fraction) + ordered[upper] * fraction

    return {
        "lower_95": percentile(0.025),
        "median": percentile(0.5),
        "upper_95": percentile(0.975),
    }


def _type_recalls(report) -> dict[str, float]:
    values = {}
    for entity_type, counts in report.entities_by_type.items():
        gold = int(counts.get("gold", 0))
        values[entity_type] = int(counts.get("tp", 0)) / gold if gold else 0.0
    return values


def main() -> int:
    args = parse_args()
    baseline_result = evaluate_paths(args.gold, args.baseline)
    candidate_result = evaluate_paths(args.gold, args.candidate)
    baseline = baseline_result.report
    candidate = candidate_result.report
    components = {
        "text_score": (baseline.text_score, candidate.text_score),
        "assertion_jaccard": (baseline.assertion_jaccard, candidate.assertion_jaccard),
        "candidate_jaccard": (baseline.candidate_jaccard, candidate.candidate_jaccard),
    }
    deltas = {name: new - old for name, (old, new) in components.items()}
    regressions = {
        name: delta for name, delta in deltas.items() if delta < -args.max_component_regression
    }
    gain = candidate.final_score - baseline.final_score
    paired_interval = _paired_bootstrap_delta(
        baseline_result, candidate_result, args.bootstrap_samples, args.seed
    )
    baseline_recalls = _type_recalls(baseline)
    candidate_recalls = _type_recalls(candidate)
    type_recall_deltas = {
        key: candidate_recalls.get(key, 0.0) - baseline_recalls.get(key, 0.0)
        for key in sorted(set(baseline_recalls) | set(candidate_recalls))
    }
    type_regressions = {
        key: value
        for key, value in type_recall_deltas.items()
        if value < -args.max_type_recall_regression
    }
    matched_candidate_delta = (
        candidate.matched_candidate_jaccard - baseline.matched_candidate_jaccard
    )
    payload = {
        "baseline": baseline.final_score,
        "candidate": candidate.final_score,
        "gain": gain,
        "component_deltas": deltas,
        "threshold_gate": gates_pass(candidate),
        "regressions": regressions,
        "paired_bootstrap_delta": paired_interval,
        "type_recall_deltas": type_recall_deltas,
        "type_recall_regressions": type_regressions,
        "candidate_jaccard_all": {
            "baseline": baseline.candidate_jaccard,
            "candidate": candidate.candidate_jaccard,
            "delta": deltas["candidate_jaccard"],
        },
        "candidate_jaccard_matched_entities": {
            "baseline": baseline.matched_candidate_jaccard,
            "candidate": candidate.matched_candidate_jaccard,
            "delta": matched_candidate_delta,
        },
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    threshold_ok = gates_pass(candidate) if args.require_threshold_gate else True
    return 0 if (
        threshold_ok
        and gain >= args.minimum_gain
        and paired_interval["lower_95"] >= 0.0
        and not regressions
        and not type_regressions
    ) else 1


if __name__ == "__main__":
    raise SystemExit(main())
