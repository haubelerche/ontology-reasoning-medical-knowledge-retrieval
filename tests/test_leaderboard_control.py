from __future__ import annotations

import json

import pytest

from medical_kb_reasoning.leaderboard import (
    assert_probe_invariants,
    evaluate_leaderboard_gate,
    output_tree_sha256,
)


def test_output_tree_hash_is_numeric_name_stable(tmp_path) -> None:
    (tmp_path / "10.json").write_text(json.dumps([]), encoding="utf-8")
    (tmp_path / "2.json").write_text(json.dumps([{"x": 1}]), encoding="utf-8")
    first = output_tree_sha256(tmp_path)
    (tmp_path / "10.json").write_text(json.dumps([]), encoding="utf-8")
    assert output_tree_sha256(tmp_path) == first


def test_assertion_probe_rejects_candidate_or_span_delta() -> None:
    with pytest.raises(RuntimeError):
        assert_probe_invariants(
            "assertion",
            {"assertion_changes": 3, "candidate_changes": 1, "removed": 1},
        )


def test_candidate_probe_accepts_only_candidate_delta() -> None:
    assert_probe_invariants("candidate", {"candidate_changes": 3})


def test_assertion_leaderboard_gate_requires_isolated_improvement() -> None:
    baseline = {"score": 34.861, "wer": 63.3926, "assertion": 41.434, "candidates": 28.6215}
    result = {"score": 35.161, "wer": 63.3926, "assertion": 42.434, "candidates": 28.6215}
    accepted, reasons = evaluate_leaderboard_gate("assertion", baseline, result)
    assert accepted
    assert reasons == []
