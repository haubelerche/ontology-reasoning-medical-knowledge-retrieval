from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.config import config_get, load_config
from medical_kb_reasoning.io.records import load_records, write_json
from medical_kb_reasoning.normalization import BaselineMapper, load_knowledge_base
from medical_kb_reasoning.ontology import OntologyReasoner, build_relation_graph
from medical_kb_reasoning.schemas import CandidateCode, Entity
from medical_kb_reasoning.validation import entities_to_output_items, validate_output_items


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Remap candidates without changing entity spans, types, or assertions."
    )
    parser.add_argument("--config", default="configs/hybrid.yaml")
    parser.add_argument("--input_dir", default="test_data")
    parser.add_argument("--source_dir", required=True)
    parser.add_argument("--output_dir", required=True)
    parser.add_argument(
        "--candidate_policy",
        choices=("preserve", "recompute", "repair", "contradiction_repair"),
        default="preserve",
        help=(
            "Preserve, recompute, broadly repair, or only replace non-empty ICD "
            "candidates contradicted by explicit mention semantics."
        ),
    )
    parser.add_argument(
        "--decision_report",
        default=None,
        help="Optional JSONL path containing baseline/proposed/selected decisions.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = load_config(args.config)
    kb = load_knowledge_base(config)
    mapper = BaselineMapper(kb, config)
    reasoner = OntologyReasoner(config)
    source_root = Path(args.source_dir)
    output_root = Path(args.output_dir)
    output_root.mkdir(parents=True, exist_ok=True)
    written = 0
    decisions: list[dict] = []

    for record in load_records(args.input_dir):
        source_path = source_root / f"{record.record_id}.json"
        items = json.loads(source_path.read_text(encoding="utf-8"))
        entities = [
            _entity_from_item(item, preserve_candidates=args.candidate_policy != "recompute")
            for item in items
        ]
        mapper.map_entities(
            entities,
            candidate_policy=(
                None if args.candidate_policy == "recompute" else args.candidate_policy
            ),
        )
        relations = build_relation_graph(entities, record.text)
        reasoner.rerank(entities, relations)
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
        for entity in entities:
            decision = entity.evidence.get("candidate_decision")
            if decision is None:
                continue
            decisions.append(
                {
                    "record_id": record.record_id,
                    "text": entity.text,
                    "type": entity.type,
                    "position": [entity.start, entity.end],
                    "policy": args.candidate_policy,
                    **asdict(decision),
                }
            )
        written += 1

    if args.decision_report:
        report_path = Path(args.decision_report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in decisions),
            encoding="utf-8",
        )

    print(
        f"written={written} candidate_mapping="
        + json.dumps(dict(mapper.audit_counts), ensure_ascii=True, sort_keys=True)
    )
    return 0


def _entity_from_item(item: dict, *, preserve_candidates: bool = True) -> Entity:
    start, end = item["position"]
    return Entity(
        text=item["text"],
        start=start,
        end=end,
        type=item["type"],
        assertions=list(item.get("assertions", [])),
        candidates=(
            [
                CandidateCode(code=str(code), score=0.99, source="remap_supplied_baseline")
                for code in item.get("candidates", [])
            ]
            if preserve_candidates
            else []
        ),
        confidence=0.8,
        sources=["candidate_remap_input"],
    )


if __name__ == "__main__":
    raise SystemExit(main())
