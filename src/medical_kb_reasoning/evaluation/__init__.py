"""Competition-faithful evaluation and diagnostic reporting."""

from medical_kb_reasoning.evaluation.scorer import (
    ErrorLedgerEntry,
    EvaluationReport,
    EvaluationResult,
    RecordScore,
    evaluate_paths,
    evaluate_records,
    gates_pass,
)

__all__ = [
    "ErrorLedgerEntry",
    "EvaluationReport",
    "EvaluationResult",
    "RecordScore",
    "evaluate_paths",
    "evaluate_records",
    "gates_pass",
]
