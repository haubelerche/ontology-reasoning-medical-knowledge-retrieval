from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.leaderboard import output_tree_sha256
from medical_kb_reasoning.config import load_config
from medical_kb_reasoning.normalization import KnowledgeBase, load_knowledge_base
from medical_kb_reasoning.utils.text import normalize_for_match


FIELDS = ("text", "position", "type", "assertions", "candidates")
DIAGNOSIS_TYPE = "CHẨN_ĐOÁN"
DRUG_TYPE = "THUỐC"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build an explicitly AI-adjudicated record-specific leaderboard probe."
    )
    parser.add_argument("--baseline_dir", required=True)
    parser.add_argument("--reviewed_gold", required=True)
    parser.add_argument("--output_dir", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--include_split", default="development")
    parser.add_argument("--allow_ai_adjudicated", action="store_true")
    parser.add_argument(
        "--candidate_policy",
        choices=("preserve_existing", "ai_replace"),
        default="preserve_existing",
        help="Preserve trustworthy candidates on unchanged entities or accept AI replacements.",
    )
    parser.add_argument(
        "--candidate_baseline_dir",
        default=None,
        help="Optional pre-review output used as the source of existing candidates.",
    )
    parser.add_argument("--config", default="configs/baseline.yaml")
    parser.add_argument(
        "--candidate_decision_ledger",
        default=None,
        help="JSONL audit path; defaults beside the probe manifest.",
    )
    return parser.parse_args()


def entity_key(item: dict) -> tuple[str, tuple[int, ...], str]:
    position = item.get("position") or []
    return str(item.get("text", "")), tuple(int(value) for value in position), str(
        item.get("type", "")
    )


def candidate_metadata(candidates: list[str], kb: KnowledgeBase, entity_type: str) -> list[dict]:
    metadata = []
    for raw_code in candidates:
        code = str(raw_code)
        if entity_type == DIAGNOSIS_TYPE:
            concept = kb.icd.get(code)
            metadata.append(
                {"code": code, "kb_member": concept is not None, "tty": "ICD" if concept else None}
            )
        elif entity_type == DRUG_TYPE:
            concept = kb.rxnorm.get(code)
            metadata.append(
                {
                    "code": code,
                    "kb_member": concept is not None,
                    "tty": concept.tty if concept else None,
                }
            )
        else:
            metadata.append({"code": code, "kb_member": False, "tty": None})
    return metadata


def valid_candidates(candidates: list[str], kb: KnowledgeBase, entity_type: str) -> list[str]:
    if entity_type == DIAGNOSIS_TYPE:
        allowed = kb.icd_codes
    elif entity_type == DRUG_TYPE:
        allowed = kb.rxnorm_codes
    else:
        allowed = set()
    return [str(code) for code in candidates if str(code) in allowed]


def is_bare_brand(text: str, candidates: list[str], kb: KnowledgeBase) -> bool:
    mention = normalize_for_match(text, fold_diacritics=True)
    if not mention:
        return False
    for code in candidates:
        concept = kb.rxnorm.get(str(code))
        if concept is None or str(concept.tty or "").upper() != "BN":
            continue
        brand_surfaces = [concept.name, concept.brand or "", *(concept.aliases or [])]
        if any(
            normalize_for_match(surface, fold_diacritics=True) == mention
            for surface in brand_surfaces
            if surface
        ):
            return True
    return False


def select_candidates(
    item: dict,
    existing: dict | None,
    kb: KnowledgeBase,
    *,
    policy: str,
) -> tuple[list[str], str]:
    """Choose candidates without transferring labels across boundary/type changes."""

    entity_type = str(item.get("type", ""))
    proposed_raw = [str(code) for code in item.get("candidates", [])]
    proposed = valid_candidates(proposed_raw, kb, entity_type)
    before = [str(code) for code in (existing or {}).get("candidates", [])]
    invalid_proposed = len(proposed) != len(proposed_raw)

    if policy == "ai_replace":
        return proposed, "invalid_ai_drop" if invalid_proposed else "ai_replace"
    if existing is None:
        return proposed, "invalid_ai_drop_new" if invalid_proposed else "new_entity_ai"
    if before and not proposed:
        reason = "invalid_ai_fallback_existing" if invalid_proposed else "restore_nonempty_existing"
        return before, reason
    if (
        entity_type == DRUG_TYPE
        and before
        and is_bare_brand(str(item.get("text", "")), before, kb)
        and not any(
            str(kb.rxnorm[code].tty or "").upper() == "BN"
            for code in proposed
            if code in kb.rxnorm
        )
    ):
        return before, "preserve_bare_brand_bn"
    return proposed, "invalid_ai_partial_drop" if invalid_proposed else "ai_selected"


def load_output_record(directory: Path, record_id: str) -> list[dict]:
    path = directory / f"{record_id}.json"
    if not path.is_file():
        raise RuntimeError(f"Candidate baseline record is absent: {record_id}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise RuntimeError(f"Candidate baseline record must be a list: {path}")
    return payload


def main() -> int:
    args = parse_args()
    baseline = Path(args.baseline_dir)
    candidate_baseline = Path(args.candidate_baseline_dir or args.baseline_dir)
    output = Path(args.output_dir)
    if output.exists() and any(output.iterdir()):
        raise RuntimeError(f"Refusing to overwrite non-empty probe directory: {output}")
    baseline_files = sorted(baseline.glob("*.json"))
    if len(baseline_files) != 100:
        raise RuntimeError(f"Expected 100 baseline files, found {len(baseline_files)}")
    rows = [
        json.loads(line)
        for line in Path(args.reviewed_gold).read_text(encoding="utf-8").splitlines()
        if line
    ]
    selected = [
        row for row in rows if str(row.get("split", "")).lower() == args.include_split.lower()
    ]
    if not selected:
        raise RuntimeError(f"No reviewed records found for split={args.include_split}")
    ai_rows = [
        row
        for row in selected
        if str(row.get("annotation_provenance", "")).lower()
        == "ai_expert_adjudicated"
    ]
    if ai_rows and not args.allow_ai_adjudicated:
        raise RuntimeError("AI-adjudicated output requires explicit --allow_ai_adjudicated")
    kb = load_knowledge_base(load_config(args.config))
    output.mkdir(parents=True, exist_ok=True)
    for path in baseline_files:
        shutil.copy2(path, output / path.name)
    replacements = {}
    decision_ledger = []
    for row in selected:
        record_id = str(row["record_id"])
        existing_by_key = {
            entity_key(item): item for item in load_output_record(candidate_baseline, record_id)
        }
        payload = []
        for item in row.get("entities", []):
            entity = {
                key: item.get(key, [] if key in {"assertions", "candidates"} else None)
                for key in FIELDS
            }
            existing = existing_by_key.get(entity_key(entity))
            selected_candidates, reason = select_candidates(
                entity, existing, kb, policy=args.candidate_policy
            )
            proposed = [str(code) for code in entity.get("candidates", [])]
            before = [str(code) for code in (existing or {}).get("candidates", [])]
            entity["candidates"] = selected_candidates
            if before or proposed or selected_candidates or reason.startswith("invalid"):
                decision_ledger.append(
                    {
                        "record_id": record_id,
                        "entity": {
                            "text": entity["text"],
                            "position": entity["position"],
                            "type": entity["type"],
                        },
                        "exact_existing_entity": existing is not None,
                        "before": before,
                        "ai_proposed": proposed,
                        "selected": selected_candidates,
                        "before_metadata": candidate_metadata(before, kb, entity["type"]),
                        "ai_proposed_metadata": candidate_metadata(proposed, kb, entity["type"]),
                        "selected_metadata": candidate_metadata(
                            selected_candidates, kb, entity["type"]
                        ),
                        "override_reason": reason,
                    }
                )
            payload.append(entity)
        target = output / f"{record_id}.json"
        if not target.is_file():
            raise RuntimeError(f"Reviewed record is absent from baseline: {record_id}")
        target.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        replacements[record_id] = len(payload)
    source_path = Path(args.reviewed_gold)
    ledger_path = Path(
        args.candidate_decision_ledger
        or str(Path(args.manifest).with_suffix(".candidate_decisions.jsonl"))
    )
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    ledger_content = "".join(
        json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n"
        for entry in decision_ledger
    )
    ledger_path.write_text(ledger_content, encoding="utf-8")
    restored = [
        entry
        for entry in decision_ledger
        if entry["selected"] != entry["ai_proposed"]
        and entry["override_reason"]
        in {"restore_nonempty_existing", "invalid_ai_fallback_existing", "preserve_bare_brand_bn"}
    ]
    manifest = {
        "schema_version": "ai_adjudicated_record_probe_v2",
        "baseline_dir": str(baseline.resolve()),
        "baseline_tree_sha256": output_tree_sha256(baseline),
        "candidate_baseline_dir": str(candidate_baseline.resolve()),
        "candidate_baseline_tree_sha256": output_tree_sha256(candidate_baseline),
        "candidate_policy": args.candidate_policy,
        "reviewed_gold": str(source_path.resolve()),
        "reviewed_gold_sha256": sha256(source_path.read_bytes()).hexdigest(),
        "output_dir": str(output.resolve()),
        "output_tree_sha256": output_tree_sha256(output),
        "include_split": args.include_split,
        "replaced_records": len(replacements),
        "replacement_entity_counts": dict(sorted(replacements.items())),
        "candidate_decision_ledger": str(ledger_path.resolve()),
        "candidate_decision_ledger_sha256": sha256(ledger_content.encode("utf-8")).hexdigest(),
        "candidate_decisions": len(decision_ledger),
        "candidate_restored": len(restored),
        "brand_preservation_decisions": sum(
            entry["override_reason"] == "preserve_bare_brand_bn" for entry in restored
        ),
        "invalid_code_fallbacks": sum(
            entry["override_reason"] == "invalid_ai_fallback_existing"
            for entry in decision_ledger
        ),
        "invalid_code_drops": sum(
            entry["override_reason"] in {"invalid_ai_drop", "invalid_ai_drop_new", "invalid_ai_partial_drop"}
            for entry in decision_ledger
        ),
        "annotation_provenance": sorted(
            {str(row.get("annotation_provenance", "")) for row in selected}
        ),
        "record_annotation_provenance": {
            str(row["record_id"]): str(row.get("annotation_provenance", ""))
            for row in sorted(selected, key=lambda value: str(value["record_id"]))
        },
        "human_reviewed": False,
        "release_gate_eligible": False,
        "risk_tier": "record_specific_ai_adjudicated_probe",
        "warning": (
            "This probe directly uses AI annotations for known input records and must be "
            "evaluated as a controlled leaderboard probe, not as independent validation."
        ),
    }
    target_manifest = Path(args.manifest)
    target_manifest.parent.mkdir(parents=True, exist_ok=True)
    target_manifest.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
