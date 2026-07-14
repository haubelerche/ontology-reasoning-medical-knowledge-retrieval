from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.assertion import AssertionRuleEngine
from medical_kb_reasoning.config import load_config
from medical_kb_reasoning.leaderboard import output_tree_sha256
from medical_kb_reasoning.normalization import BaselineMapper, load_knowledge_base
from medical_kb_reasoning.schemas import Entity


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build one baseline-anchored output from fail-closed semantic consensus decisions."
    )
    parser.add_argument("--baseline_dir", required=True)
    parser.add_argument("--reviewed_gold", required=True)
    parser.add_argument("--audit", required=True)
    parser.add_argument("--output_dir", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--config", default="configs/baseline.yaml")
    return parser.parse_args()


def _overlaps(item: dict, others: list[dict]) -> bool:
    start, end = (int(value) for value in item["position"])
    return any(
        max(start, int(other["position"][0]))
        < min(end, int(other["position"][1]))
        for other in others
    )


def main() -> int:
    args = parse_args()
    baseline = Path(args.baseline_dir)
    output = Path(args.output_dir)
    if output.exists() and any(output.iterdir()):
        raise RuntimeError(f"Refusing to overwrite non-empty output: {output}")
    baseline_files = sorted(baseline.glob("*.json"))
    if len(baseline_files) != 100:
        raise RuntimeError(f"Expected 100 baseline files, found {len(baseline_files)}")
    reviewed_path = Path(args.reviewed_gold)
    reviewed = {
        str(row["record_id"]): row
        for row in (
            json.loads(line)
            for line in reviewed_path.read_text(encoding="utf-8").splitlines()
            if line
        )
    }
    audit_path = Path(args.audit)
    audit = [
        json.loads(line)
        for line in audit_path.read_text(encoding="utf-8").splitlines()
        if line
    ]
    if len(audit) != 40 or set(reviewed) != {str(row["record_id"]) for row in audit}:
        raise RuntimeError("Semantic audit must cover the exact 40 reviewed records")

    config = load_config(args.config)
    config.setdefault("normalization", {})["use_cross_encoder"] = False
    kb = load_knowledge_base(config)
    mapper = BaselineMapper(kb, config)
    assertion_engine = AssertionRuleEngine(config)
    output.mkdir(parents=True, exist_ok=True)
    for path in baseline_files:
        shutil.copy2(path, output / path.name)

    decisions: list[dict] = []
    accepted_total = 0
    for audit_row in audit:
        record_id = str(audit_row["record_id"])
        source = reviewed[record_id]
        text = str(source["text"])
        target = output / f"{record_id}.json"
        baseline_items = json.loads(target.read_text(encoding="utf-8"))
        additions: list[Entity] = []
        for item in audit_row.get("candidates", []):
            semantic = dict(item.get("semantic_audit", {}))
            if not bool(semantic.get("accept")):
                continue
            start, end = (int(value) for value in item["position"])
            if not (0 <= start < end <= len(text)) or text[start:end] != item["text"]:
                raise RuntimeError(f"record={record_id} accepted candidate has invalid exact span: {item}")
            if _overlaps(item, baseline_items):
                raise RuntimeError(f"record={record_id} accepted candidate overlaps baseline: {item}")
            additions.append(
                Entity(
                    text=str(item["text"]),
                    start=start,
                    end=end,
                    type=str(item["type"]),
                    confidence=1.0,
                    sources=["qwen_two_pass_semantic_consensus"],
                )
            )
        assertion_engine.apply(additions, text)
        mapper.map_entities(additions, candidate_policy="default")
        accepted_items = [
            {
                "text": entity.text,
                "position": [entity.start, entity.end],
                "type": entity.type,
                "assertions": list(entity.assertions),
                "candidates": [candidate.code for candidate in entity.candidates],
            }
            for entity in additions
        ]
        combined = sorted(
            [*baseline_items, *accepted_items],
            key=lambda item: (
                int(item["position"][0]),
                int(item["position"][1]),
                str(item["type"]),
            ),
        )
        target.write_text(
            json.dumps(combined, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        accepted_total += len(accepted_items)
        decisions.extend(
            {"record_id": record_id, "entity": item, "decision": "accepted_semantic_consensus"}
            for item in accepted_items
        )

    manifest_path = Path(args.manifest)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    ledger_path = manifest_path.with_suffix(".decisions.jsonl")
    ledger_path.write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in decisions),
        encoding="utf-8",
    )
    manifest = {
        "schema_version": "semantic_consensus_output_v1",
        "baseline_dir": str(baseline.resolve()),
        "baseline_tree_sha256": output_tree_sha256(baseline),
        "reviewed_gold_sha256": sha256(reviewed_path.read_bytes()).hexdigest(),
        "semantic_audit_sha256": sha256(audit_path.read_bytes()).hexdigest(),
        "accepted_new_entities": accepted_total,
        "decision_ledger": str(ledger_path.resolve()),
        "decision_ledger_sha256": sha256(ledger_path.read_bytes()).hexdigest(),
        "output_tree_sha256": output_tree_sha256(output),
        "selection_policy": "qwen_pass1_pass2_candidate_focused_semantic_consensus",
        "release_gate_eligible": False,
        "risk_tier": "ai_semantic_consensus_submission_candidate",
    }
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
