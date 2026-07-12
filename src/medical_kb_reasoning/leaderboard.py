"""Immutable baseline, controlled probe, and leaderboard ledger helpers."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
from typing import Any


BASELINE_METRIC_KEYS = ("score", "wer", "assertion", "candidates")


def file_sha256(path: str | Path) -> str:
    digest = sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def output_tree_sha256(directory: str | Path) -> str:
    root = Path(directory)
    files = sorted(root.glob("*.json"), key=lambda path: _record_key(path.stem))
    if not files:
        raise RuntimeError(f"No JSON outputs found: {root}")
    digest = sha256()
    for path in files:
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def load_json(path: str | Path) -> dict[str, Any]:
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return value


def write_json_atomic(path: str | Path, payload: object) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(target)


def assert_baseline_unchanged(manifest: dict[str, Any]) -> None:
    baseline_dir = Path(str(manifest["baseline_dir"]))
    actual = output_tree_sha256(baseline_dir)
    expected = str(manifest["tree_sha256"])
    if actual != expected:
        raise RuntimeError(
            f"Immutable leaderboard baseline changed: expected={expected} actual={actual}"
        )


def assert_probe_invariants(probe_type: str, summary: dict[str, int]) -> None:
    changed = {
        key: int(summary.get(key, 0))
        for key in (
            "added",
            "removed",
            "boundary_changes",
            "type_changes",
            "assertion_changes",
            "candidate_changes",
        )
    }
    forbidden = {
        "assertion": ("added", "removed", "boundary_changes", "type_changes", "candidate_changes"),
        "candidate": ("added", "removed", "boundary_changes", "type_changes", "assertion_changes"),
        "verifier": ("added", "boundary_changes"),
        "composition": ("added", "boundary_changes"),
    }
    if probe_type not in forbidden:
        raise ValueError(f"Unknown probe type: {probe_type}")
    violations = {key: changed[key] for key in forbidden[probe_type] if changed[key]}
    if violations:
        raise RuntimeError(f"{probe_type} probe invariant violation: {violations}")
    target_key = {
        "assertion": "assertion_changes",
        "candidate": "candidate_changes",
        "verifier": "type_changes",
    }.get(probe_type)
    if target_key and changed[target_key] == 0 and changed["removed"] == 0:
        raise RuntimeError(f"{probe_type} probe has no effective delta")


def evaluate_leaderboard_gate(
    probe_type: str,
    baseline: dict[str, float],
    result: dict[str, float],
    *,
    unchanged_tolerance: float = 0.0001,
) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    if probe_type == "assertion":
        if abs(result["wer"] - baseline["wer"]) > unchanged_tolerance:
            reasons.append("WER changed in assertion-only probe")
        if abs(result["candidates"] - baseline["candidates"]) > unchanged_tolerance:
            reasons.append("J_candidates changed in assertion-only probe")
        if result["assertion"] <= baseline["assertion"]:
            reasons.append("J_assertion did not improve")
    elif probe_type == "candidate":
        if abs(result["wer"] - baseline["wer"]) > unchanged_tolerance:
            reasons.append("WER changed in candidate-only probe")
        if abs(result["assertion"] - baseline["assertion"]) > unchanged_tolerance:
            reasons.append("J_assertion changed in candidate-only probe")
        if result["candidates"] <= baseline["candidates"]:
            reasons.append("J_candidates did not improve")
    elif probe_type == "verifier":
        if result["score"] < baseline["score"] + 0.5:
            reasons.append("total score gain is below 0.5")
        if result["wer"] > baseline["wer"] + 0.2:
            reasons.append("WER regressed by more than 0.2")
        if result["assertion"] < baseline["assertion"] - 0.2:
            reasons.append("J_assertion regressed by more than 0.2")
        if result["candidates"] < baseline["candidates"] - 0.2:
            reasons.append("J_candidates regressed by more than 0.2")
    elif probe_type == "composition":
        if result["score"] <= baseline["score"]:
            reasons.append("composition did not beat the locked baseline")
    else:
        raise ValueError(f"Unknown probe type: {probe_type}")
    return not reasons, reasons


def _record_key(value: str) -> tuple[int, str]:
    return (int(value), value) if value.isdigit() else (10**9, value)
