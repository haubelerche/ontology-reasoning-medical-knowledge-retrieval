from __future__ import annotations

import json
from pathlib import Path

from medical_kb_reasoning.pipeline import BaselinePipeline
from medical_kb_reasoning.evaluation import evaluate_records
from medical_kb_reasoning.provenance import write_submission_zip
from medical_kb_reasoning.validation import validate_output_items


def test_pipeline_writes_matching_json_files(tmp_path: Path) -> None:
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    (input_dir / "1.txt").write_text("Bệnh nhân không ho. WBC:14,43;", encoding="utf-8")
    (input_dir / "2.txt").write_text("", encoding="utf-8")

    pipeline = BaselinePipeline({"schema": {"output_position_mode": "end_exclusive"}})
    result = pipeline.run_batch(input_dir, output_dir)

    assert result.processed == 2
    assert result.written == 2
    assert (output_dir / "1.json").exists()
    assert (output_dir / "2.json").exists()

    raw = (input_dir / "1.txt").read_text(encoding="utf-8")
    items = json.loads((output_dir / "1.json").read_text(encoding="utf-8"))
    validate_output_items(raw, items)


def test_infer_validate_score_package_chain(tmp_path: Path) -> None:
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    trace_dir = tmp_path / "trace"
    input_dir.mkdir()
    text = "Bệnh nhân không ho."
    (input_dir / "1.txt").write_text(text, encoding="utf-8")
    result = BaselinePipeline(
        {"schema": {"output_position_mode": "end_exclusive"}}
    ).run_batch(input_dir, output_dir, trace_dir=trace_dir)
    predictions = json.loads((output_dir / "1.json").read_text(encoding="utf-8"))
    validate_output_items(text, predictions)
    gold = [{"record_id": "1", "text": text, "entities": []}]
    evaluation = evaluate_records(gold, {"1": predictions})
    archive = write_submission_zip(tmp_path / "submission.zip", {"1": output_dir / "1.json"})

    assert result.errors == []
    assert result.trace_files == 1
    assert (trace_dir / "1.json").is_file()
    assert 0.0 <= evaluation.report.final_score <= 1.0
    assert archive.is_file()
