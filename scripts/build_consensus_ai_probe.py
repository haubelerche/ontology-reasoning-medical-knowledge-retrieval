from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.assertion import AssertionRuleEngine
from medical_kb_reasoning.config import load_config
from medical_kb_reasoning.extraction.sections import ClinicalSectionParser
from medical_kb_reasoning.extraction.verification import EntityVerifier
from medical_kb_reasoning.leaderboard import output_tree_sha256
from medical_kb_reasoning.normalization import BaselineMapper, load_knowledge_base
from medical_kb_reasoning.schemas import Entity
from medical_kb_reasoning.utils.text import normalize_for_match


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Add only two-pass exact-consensus entities accepted by a fail-closed verifier."
    )
    parser.add_argument("--baseline_dir", required=True)
    parser.add_argument("--reviewed_gold", required=True)
    parser.add_argument("--output_dir", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--include_split", default="development")
    parser.add_argument("--config", default="configs/baseline.yaml")
    parser.add_argument(
        "--verifier_model", default="models/reviewed_proposal_verifier.pkl"
    )
    parser.add_argument("--verifier_threshold", type=float, default=0.99)
    parser.add_argument(
        "--proposal_dir",
        default=None,
        help="When set, require exact agreement with this independent proposal source.",
    )
    parser.add_argument(
        "--denylist",
        default=None,
        help="Optional JSON list of record_id/position/type proposals rejected by semantic QA.",
    )
    return parser.parse_args()


def _key(item: dict) -> tuple[str, tuple[int, int], str]:
    start, end = (int(value) for value in item["position"])
    return str(item["text"]), (start, end), str(item["type"])


def _overlaps(item: dict, others: list[dict]) -> bool:
    start, end = (int(value) for value in item["position"])
    return any(
        max(start, int(other["position"][0])) < min(end, int(other["position"][1]))
        for other in others
    )


def _entity(item: dict) -> Entity:
    start, end = (int(value) for value in item["position"])
    return Entity(
        text=str(item["text"]),
        start=start,
        end=end,
        type=str(item["type"]),
        assertions=[],
        confidence=1.0,
        sources=["qwen_two_pass_consensus"],
    )


def _output_item(entity: Entity) -> dict:
    return {
        "text": entity.text,
        "position": [entity.start, entity.end],
        "type": entity.type,
        "assertions": list(entity.assertions),
        "candidates": [candidate.code for candidate in entity.candidates],
    }


def _remove_unsupported_family_assertion(entity: Entity, raw_text: str) -> None:
    if "isFamily" not in entity.assertions:
        return
    left = normalize_for_match(
        raw_text[max(0, entity.start - 160) : entity.start], fold_diacritics=True
    )
    local_line = left.split("\n")[-1]
    explicit_family = re.search(
        r"(?<!\w)(?:bo|me|cha|vo|chong|anh trai|chi gai|em trai|em gai|"
        r"nguoi nha|gia dinh)(?!\w)",
        local_line,
    )
    if "tien su gia dinh" not in left and explicit_family is None:
        entity.assertions = [value for value in entity.assertions if value != "isFamily"]


def main() -> int:
    args = parse_args()
    baseline = Path(args.baseline_dir)
    output = Path(args.output_dir)
    if output.exists() and any(output.iterdir()):
        raise RuntimeError(f"Refusing to overwrite non-empty output: {output}")
    baseline_files = sorted(baseline.glob("*.json"))
    if len(baseline_files) != 100:
        raise RuntimeError(f"Expected 100 baseline files, found {len(baseline_files)}")
    rows = [
        json.loads(line)
        for line in Path(args.reviewed_gold).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    selected = [
        row for row in rows if str(row.get("split", "")).lower() == args.include_split.lower()
    ]
    if not selected:
        raise RuntimeError(f"No rows for split={args.include_split}")
    if any(
        str(row.get("annotation_provenance", "")).lower() != "ai_expert_adjudicated"
        for row in selected
    ):
        raise RuntimeError("Consensus probe requires explicit ai_expert_adjudicated provenance")

    config = load_config(args.config)
    model_path = Path(args.verifier_model)
    model_hash = sha256(model_path.read_bytes()).hexdigest()
    config["entity_verification"] = {
        "enabled": True,
        "global_consistency": True,
        "resolve_overlaps": True,
        "model_path": str(model_path),
        "model_sha256": model_hash,
        "model_required": True,
        "model_threshold": args.verifier_threshold,
        "proposal_only_sources": ["qwen_two_pass_consensus"],
        "boundary_variants": {"enabled": False},
    }
    kb = load_knowledge_base(config)
    verifier = EntityVerifier(kb, config)
    assertion_engine = AssertionRuleEngine(config)
    mapper = BaselineMapper(kb, config)
    section_parser = ClinicalSectionParser()
    output.mkdir(parents=True, exist_ok=True)
    for path in baseline_files:
        shutil.copy2(path, output / path.name)

    audit: Counter[str] = Counter()
    ledger: list[dict] = []
    proposal_root = Path(args.proposal_dir) if args.proposal_dir else None
    denylist_rows = (
        json.loads(Path(args.denylist).read_text(encoding="utf-8"))
        if args.denylist
        else []
    )
    denied = {
        (
            str(item["record_id"]),
            tuple(int(value) for value in item["position"]),
            str(item["type"]),
        )
        for item in denylist_rows
    }
    for row in selected:
        record_id = str(row["record_id"])
        text = str(row["text"])
        target = output / f"{record_id}.json"
        baseline_items = json.loads(target.read_text(encoding="utf-8"))
        baseline_keys = {_key(item) for item in baseline_items}
        pass_one = {_key(item): item for item in row.get("reviewer_a_entities", [])}
        pass_two = {_key(item): item for item in row.get("entities", [])}
        agreement_keys = set(pass_one) & set(pass_two)
        if proposal_root is not None:
            proposal_path = proposal_root / f"{record_id}.json"
            proposal_keys = {
                _key(item)
                for item in json.loads(proposal_path.read_text(encoding="utf-8"))
            }
            agreement_keys &= proposal_keys
        consensus = [
            pass_two[key]
            for key in sorted(agreement_keys, key=lambda value: value[1])
            if key not in baseline_keys
        ]
        audit["two_pass_consensus"] += len(consensus)
        nonoverlap = []
        for item in consensus:
            deny_key = (record_id, tuple(int(value) for value in item["position"]), item["type"])
            if deny_key in denied:
                audit["rejected_semantic_denylist"] += 1
                continue
            if _overlaps(item, baseline_items):
                audit["rejected_overlap_baseline"] += 1
                continue
            nonoverlap.append(_entity(item))
        if proposal_root is None:
            verified, verifier_audit = verifier.apply(
                nonoverlap, text, section_parser.parse(text)
            )
            for key, value in verifier_audit.items():
                audit[key] += value
        else:
            verified = nonoverlap
            audit["accepted_three_model_exact_before_enrichment"] += len(verified)
        assertion_engine.apply(verified, text)
        for entity in verified:
            _remove_unsupported_family_assertion(entity, text)
        mapper.map_entities(verified, candidate_policy="default")
        accepted_items = [_output_item(entity) for entity in verified]
        audit["accepted_new_entities"] += len(accepted_items)
        for item in accepted_items:
            ledger.append(
                {
                    "record_id": record_id,
                    "decision": "add_two_pass_verified_consensus",
                    "entity": item,
                    "verifier_threshold": args.verifier_threshold,
                }
            )
        combined = sorted(
            [*baseline_items, *accepted_items],
            key=lambda item: (int(item["position"][0]), int(item["position"][1]), item["type"]),
        )
        target.write_text(
            json.dumps(combined, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    manifest_path = Path(args.manifest)
    ledger_path = manifest_path.with_suffix(".decisions.jsonl")
    ledger_path.write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in ledger),
        encoding="utf-8",
    )
    manifest = {
        "schema_version": "two_pass_consensus_probe_v1",
        "baseline_dir": str(baseline.resolve()),
        "baseline_tree_sha256": output_tree_sha256(baseline),
        "reviewed_gold": str(Path(args.reviewed_gold).resolve()),
        "include_split": args.include_split,
        "selected_records": len(selected),
        "verifier_model": str(model_path.resolve()),
        "verifier_model_sha256": model_hash,
        "verifier_threshold": args.verifier_threshold,
        "proposal_dir": str(proposal_root.resolve()) if proposal_root else None,
        "selection_policy": (
            "qwen_pass1_pass2_phobert_exact_consensus"
            if proposal_root
            else "qwen_two_pass_learned_verifier"
        ),
        "semantic_denylist": str(Path(args.denylist).resolve()) if args.denylist else None,
        "semantic_denylist_entries": len(denied),
        "candidate_policy": "preserve_existing_and_map_new_only",
        "audit": dict(sorted(audit.items())),
        "decision_ledger": str(ledger_path.resolve()),
        "decision_ledger_sha256": sha256(ledger_path.read_bytes()).hexdigest(),
        "output_tree_sha256": output_tree_sha256(output),
        "annotation_provenance": "ai_expert_adjudicated",
        "risk_tier": "record_specific_ai_adjudicated_probe",
        "release_gate_eligible": False,
    }
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
