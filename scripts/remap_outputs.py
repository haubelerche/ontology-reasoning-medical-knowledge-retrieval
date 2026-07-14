from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.config import config_get, load_config
from medical_kb_reasoning.assertion import AssertionRuleEngine
from medical_kb_reasoning.extraction import (
    ClinicalSectionParser,
    EntityVerifier,
    cleanup_entity_boundaries,
    reconcile_entity_types,
    refine_entities,
    suppress_nonclinical_entities,
)
from medical_kb_reasoning.io.records import load_records, write_json
from medical_kb_reasoning.normalization import BaselineMapper, load_knowledge_base
from medical_kb_reasoning.schemas import CandidateCode, Entity
from medical_kb_reasoning.validation import entities_to_output_items, validate_output_items


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Filter and remap end-exclusive predictions.")
    parser.add_argument("--config", default="configs/hybrid.yaml")
    parser.add_argument("--input_dir", default="test_data")
    parser.add_argument("--source_dir", required=True)
    parser.add_argument("--output_dir", required=True)
    parser.add_argument(
        "--stages",
        default="legacy",
        help=(
            "Comma-separated controlled stages: boundary,suppression,type,verification,"
            "assertion,candidate. "
            "Use legacy to preserve the original all-in-one remap behavior."
        ),
    )
    parser.add_argument(
        "--candidate_policy",
        choices=(
            "default",
            "preserve",
            "repair",
            "contradiction_repair",
            "safe_recompute",
        ),
        default="safe_recompute",
    )
    parser.add_argument("--decision_ledger", default=None)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = load_config(args.config)
    kb = load_knowledge_base(config)
    mapper = BaselineMapper(kb, config)
    assertions = AssertionRuleEngine(config)
    verifier = EntityVerifier(kb, config)
    section_parser = ClinicalSectionParser()
    source_root, output_root = Path(args.source_dir), Path(args.output_dir)
    output_root.mkdir(parents=True, exist_ok=True)
    removed: dict[str, int] = {}
    ledger: list[dict] = []
    stages = _parse_stages(args.stages)
    written = 0
    for record in load_records(args.input_dir):
        source_path = source_root / f"{record.record_id}.json"
        items = json.loads(source_path.read_text(encoding="utf-8"))
        entities = [_entity_from_item(item) for item in items]
        next_probe_id = _ensure_probe_ids(entities, 0)
        sections = section_parser.parse(record.text)
        if stages == ["legacy"]:
            entities, audit = refine_entities(entities, record.text, kb, sections)
            _merge_audit(removed, audit)
            assertions.apply(entities, record.text, sections=sections)
            mapper.map_entities(entities)
        else:
            for stage in stages:
                before_entities = list(entities)
                before = {_probe_id(entity): _snapshot(entity) for entity in before_entities}
                if stage == "boundary":
                    entities, audit = cleanup_entity_boundaries(entities, record.text)
                elif stage == "suppression":
                    entities, audit = suppress_nonclinical_entities(entities, record.text)
                elif stage == "type":
                    entities, audit = reconcile_entity_types(
                        entities,
                        record.text,
                        kb,
                        sections,
                    )
                elif stage == "assertion":
                    assertions.apply(entities, record.text, sections=sections)
                    audit = {}
                elif stage == "verification":
                    entities, audit = verifier.apply(entities, record.text, sections)
                elif stage == "candidate":
                    mapper.map_entities(
                        entities,
                        candidate_policy=args.candidate_policy,
                    )
                    audit = {}
                else:  # pragma: no cover - guarded by _parse_stages.
                    raise ValueError(f"Unsupported remap stage: {stage}")
                _merge_audit(removed, {f"{stage}/{key}": value for key, value in audit.items()})
                next_probe_id = _ensure_probe_ids(entities, next_probe_id)
                ledger.extend(
                    _stage_ledger(
                        record.record_id,
                        stage,
                        before_entities,
                        before,
                        entities,
                    )
                )
        output_items = entities_to_output_items(
            entities,
            record.text,
            output_position_mode=str(
                config_get(config, "schema.output_position_mode", "end_exclusive")
            ),
        )
        validate_output_items(
            record.text,
            output_items,
            icd_codes=kb.icd_codes,
            rxnorm_codes=kb.rxnorm_codes,
            output_position_mode="end_exclusive",
        )
        write_json(output_root / f"{record.record_id}.json", output_items)
        written += 1
    if args.decision_ledger:
        target = Path(args.decision_ledger)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in ledger),
            encoding="utf-8",
        )
    print(f"written={written} removed={json.dumps(removed, ensure_ascii=True, sort_keys=True)}")
    return 0


def _entity_from_item(item: dict) -> Entity:
    start, end = item["position"]
    return Entity(
        text=item["text"],
        start=start,
        end=end,
        type=item["type"],
        assertions=list(item.get("assertions", [])),
        candidates=[
            CandidateCode(
                code=str(code),
                score=0.99,
                source="remap_supplied",
            )
            for code in item.get("candidates", [])
        ],
        confidence=0.8,
        sources=["remap_input"],
    )


def _parse_stages(value: str) -> list[str]:
    stages = [item.strip().lower() for item in value.split(",") if item.strip()]
    allowed = {
        "legacy",
        "boundary",
        "suppression",
        "type",
        "verification",
        "assertion",
        "candidate",
    }
    invalid = [stage for stage in stages if stage not in allowed]
    if not stages or invalid or ("legacy" in stages and len(stages) != 1):
        raise ValueError(f"Invalid --stages value: {value!r}")
    if len(stages) != len(set(stages)):
        raise ValueError(f"Duplicate stage in --stages: {value!r}")
    return stages


def _probe_id(entity: Entity) -> int:
    return int(entity.evidence["_probe_id"])


def _ensure_probe_ids(entities: list[Entity], next_id: int) -> int:
    seen: set[int] = set()
    for entity in entities:
        value = entity.evidence.get("_probe_id")
        if not isinstance(value, int) or value in seen:
            value = next_id
            next_id += 1
            entity.evidence["_probe_id"] = value
        seen.add(value)
    return next_id


def _snapshot(entity: Entity) -> dict:
    return {
        "text": entity.text,
        "position": [entity.start, entity.end],
        "type": entity.type,
        "assertions": list(entity.assertions),
        "candidates": [candidate.code for candidate in entity.candidates],
    }


def _stage_ledger(
    record_id: str,
    stage: str,
    before_entities: list[Entity],
    before: dict[int, dict],
    after_entities: list[Entity],
) -> list[dict]:
    before_objects = {_probe_id(entity): entity for entity in before_entities}
    after_objects = {_probe_id(entity): entity for entity in after_entities}
    after = {key: _snapshot(entity) for key, entity in after_objects.items()}
    rows: list[dict] = []
    for key in sorted(set(before) | set(after)):
        left, right = before.get(key), after.get(key)
        if left == right:
            continue
        entity = after_objects.get(key) or before_objects.get(key)
        changed_fields = _changed_fields(left, right)
        rules = _quality_rules(entity, stage) if entity is not None else []
        rows.append(
            {
                "record_id": record_id,
                "stage": stage,
                "taxonomy": _taxonomy(left, right, changed_fields),
                "rule": rules[-1] if rules else stage,
                "changed_fields": changed_fields,
                "before": left,
                "after": right,
            }
        )
    return rows


def _changed_fields(left: dict | None, right: dict | None) -> list[str]:
    if left is None:
        return ["entity_added"]
    if right is None:
        return ["entity_removed"]
    return [key for key in left if left[key] != right[key]]


def _taxonomy(left: dict | None, right: dict | None, fields: list[str]) -> str:
    if left is None:
        return "entity_added"
    if right is None:
        return "entity_suppressed"
    if "type" in fields:
        return "type_changed"
    if "text" in fields or "position" in fields:
        return "boundary_changed"
    if fields == ["assertions"]:
        return "assertion_changed"
    if fields == ["candidates"]:
        return "candidate_changed"
    return "entity_changed"


def _quality_rules(entity: Entity, stage: str) -> list[str]:
    rules = entity.evidence.get("quality_rules", [])
    return [
        str(item.get("rule"))
        for item in rules
        if isinstance(item, dict) and item.get("stage") == stage and item.get("rule")
    ]


def _merge_audit(target: dict[str, int], values: dict[str, int]) -> None:
    for key, value in values.items():
        target[key] = target.get(key, 0) + int(value)


if __name__ == "__main__":
    raise SystemExit(main())
