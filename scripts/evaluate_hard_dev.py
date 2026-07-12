from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.evaluation import (  # noqa: E402
    EvaluationReport,
    bootstrap_confidence_intervals,
    evaluate_paths,
    gates_pass,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate predictions with the official formula.")
    parser.add_argument("--gold", default="data/dev/hard_dev.jsonl")
    parser.add_argument("--output_dir", default="outputs/debug_hard_dev")
    parser.add_argument("--json_report", default=None)
    parser.add_argument("--error_ledger", default=None)
    parser.add_argument("--trace_dir", default=None)
    parser.add_argument("--top_records", type=int, default=10)
    parser.add_argument("--bootstrap_samples", type=int, default=2000)
    parser.add_argument("--enforce_gates", action="store_true")
    parser.add_argument(
        "--allow_unreviewed_gates",
        action="store_true",
        help="Explicitly allow gates on machine/pending-review gold (not recommended).",
    )
    return parser.parse_args()


def evaluate(gold_path: str | Path, output_dir: str | Path) -> EvaluationReport:
    """Backward-compatible programmatic entry point returning the summary."""

    return evaluate_paths(gold_path, output_dir).report


def _write_json(path: str | Path, payload: object) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_ledger(path: str | Path, entries: list[object]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        "".join(json.dumps(asdict(item), ensure_ascii=False) + "\n" for item in entries),
        encoding="utf-8",
    )


def _print_table(result: object, top_records: int) -> None:
    report = result.report
    print(
        "metric                     value\n"
        f"final_score                {report.final_score:.6f}\n"
        f"text_score                 {report.text_score:.6f}\n"
        f"assertions_score           {report.assertion_jaccard:.6f}\n"
        f"candidates_score           {report.candidate_jaccard:.6f}\n"
        f"entity_precision           {report.entity_precision:.6f}\n"
        f"entity_recall              {report.entity_recall:.6f}\n"
        f"entity_f1                  {report.entity_f1:.6f}\n"
        "tp/fp/fn                   "
        f"{report.true_positives}/{report.false_positives}/{report.false_negatives}"
    )
    print("\ntop records by score loss")
    print("record_id                 final       text assertions candidates")
    ranked = sorted(result.records, key=lambda item: (item.final_score, item.record_id))
    for item in ranked[: max(0, top_records)]:
        print(
            f"{item.record_id:<25} {item.final_score:>7.4f} "
            f"{item.text_score:>10.4f} {item.assertions_score:>10.4f} "
            f"{item.candidates_score:>10.4f}"
        )


def main() -> int:
    args = parse_args()
    result = evaluate_paths(args.gold, args.output_dir, trace_dir=args.trace_dir)
    _print_table(result, args.top_records)
    intervals = bootstrap_confidence_intervals(
        result.records, samples=args.bootstrap_samples, seed=42
    )
    if intervals:
        print("\n95% bootstrap confidence intervals")
        for name, values in intervals.items():
            print(
                f"{name:<24} {values['lower_95']:.4f} "
                f"{values['median']:.4f} {values['upper_95']:.4f}"
            )
    if args.json_report:
        payload = result.to_dict(include_records=True, include_ledger=False)
        payload["confidence_intervals"] = intervals
        _write_json(args.json_report, payload)
    if args.error_ledger:
        _write_ledger(args.error_ledger, result.ledger)
    if args.enforce_gates:
        pending = _pending_review_records(args.gold)
        if pending and not args.allow_unreviewed_gates:
            print(
                f"release gates refused: {len(pending)} gold records are not domain-reviewed",
                file=sys.stderr,
            )
            return 2
        if not gates_pass(result.report):
            print("hard-dev acceptance gates failed", file=sys.stderr)
            return 1
    return 0


def _pending_review_records(path: str | Path) -> list[str]:
    pending: list[str] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        status = str(row.get("review_status", "")).lower()
        if status not in {"domain_reviewed", "adjudicated", "approved"}:
            pending.append(str(row.get("record_id", "unknown")))
    return pending


if __name__ == "__main__":
    raise SystemExit(main())
