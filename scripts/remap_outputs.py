from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.config import config_get, load_config
from medical_kb_reasoning.assertion import AssertionRuleEngine
from medical_kb_reasoning.extraction import ClinicalSectionParser, refine_entities
from medical_kb_reasoning.io.records import load_records, write_json
from medical_kb_reasoning.normalization import BaselineMapper, load_knowledge_base
from medical_kb_reasoning.schemas import Entity
from medical_kb_reasoning.validation import entities_to_output_items, validate_output_items


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Filter and remap end-exclusive predictions.")
    parser.add_argument("--config", default="configs/hybrid.yaml")
    parser.add_argument("--input_dir", default="test_data")
    parser.add_argument("--source_dir", required=True)
    parser.add_argument("--output_dir", required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = load_config(args.config)
    kb = load_knowledge_base(config)
    mapper = BaselineMapper(kb, config)
    assertions = AssertionRuleEngine(config)
    section_parser = ClinicalSectionParser()
    source_root, output_root = Path(args.source_dir), Path(args.output_dir)
    output_root.mkdir(parents=True, exist_ok=True)
    removed: dict[str, int] = {}
    written = 0
    for record in load_records(args.input_dir):
        source_path = source_root / f"{record.record_id}.json"
        items = json.loads(source_path.read_text(encoding="utf-8"))
        entities = [_entity_from_item(item) for item in items]
        sections = section_parser.parse(record.text)
        entities, audit = refine_entities(entities, record.text, kb, sections)
        for key, value in audit.items():
            removed[key] = removed.get(key, 0) + value
        assertions.apply(entities, record.text, sections=sections)
        mapper.map_entities(entities)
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
        confidence=0.8,
        sources=["remap_input"],
    )


if __name__ == "__main__":
    raise SystemExit(main())
