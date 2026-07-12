"""Competition-faithful evaluation and diagnostic reporting."""

from medical_kb_reasoning.evaluation.scorer import (
    ErrorLedgerEntry,
    EvaluationReport,
    EvaluationResult,
    RecordScore,
    bootstrap_confidence_intervals,
    evaluate_paths,
    evaluate_records,
    gates_pass,
)

__all__ = [
    "ErrorLedgerEntry",
    "EvaluationReport",
    "EvaluationResult",
    "RecordScore",
    "bootstrap_confidence_intervals",
    "evaluate_paths",
    "evaluate_records",
    "gates_pass",
]
