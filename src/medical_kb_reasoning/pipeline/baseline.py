"""End-to-end deterministic baseline pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from medical_kb_reasoning.assertion import AssertionRuleEngine
from medical_kb_reasoning.config import config_get, load_config
from medical_kb_reasoning.extraction import BaselineExtractor, merge_candidates
from medical_kb_reasoning.io.records import load_records, write_json
from medical_kb_reasoning.normalization import BaselineMapper, KnowledgeBase, load_knowledge_base
from medical_kb_reasoning.ontology import OntologyReasoner, build_relation_graph
from medical_kb_reasoning.schemas import Entity, Record
from medical_kb_reasoning.validation import ValidationError, entities_to_output_items, validate_output_items


@dataclass
class RunResult:
    processed: int = 0
    written: int = 0
    errors: list[str] = field(default_factory=list)


class BaselinePipeline:
    def __init__(self, config: dict[str, Any], kb: KnowledgeBase | None = None):
        self.config = config
        self.kb = kb or load_knowledge_base(config)
        self.extractor = BaselineExtractor(self.kb, config)
        self.mapper = BaselineMapper(self.kb, config)
        self.assertions = AssertionRuleEngine()
        self.reasoner = OntologyReasoner(config)

    @classmethod
    def from_config_path(cls, config_path: str | Path) -> "BaselinePipeline":
        return cls(load_config(config_path))

    def process_record(self, record: Record) -> list[dict]:
        candidates = self.extractor.extract(record)
        entities = merge_candidates(
            candidates,
            record.text,
            overlap_iou_threshold=float(config_get(self.config, "entity_extraction.merge_overlap_iou", 0.5)),
        )
        self.assertions.apply(entities, record.text)
        self.mapper.map_entities(entities)
        relations = build_relation_graph(entities, record.text)
        self.reasoner.rerank(entities, relations)
        # Rebuild mapping relations after ontology scores are updated for trace consistency.
        relations = build_relation_graph(entities, record.text)
        output_items = self._to_output(record, entities)
        self._validate(record, output_items)
        return output_items

    def run_batch(self, input_dir: str | Path, output_dir: str | Path) -> RunResult:
        result = RunResult()
        records = load_records(input_dir, encoding=str(config_get(self.config, "io.encoding", "utf-8")))
        output_root = Path(output_dir)
        output_root.mkdir(parents=True, exist_ok=True)
        fail_fast = bool(config_get(self.config, "runtime.fail_fast", True))

        for record in records:
            result.processed += 1
            try:
                items = self.process_record(record)
                write_json(output_root / f"{record.record_id}.json", items)
                result.written += 1
            except Exception as exc:  # noqa: BLE001 - CLI should report record-level failures.
                message = f"{record.record_id}: {exc}"
                result.errors.append(message)
                if fail_fast:
                    raise
        return result

    def _to_output(self, record: Record, entities: list[Entity]) -> list[dict]:
        return entities_to_output_items(
            entities,
            record.text,
            output_position_mode=str(config_get(self.config, "schema.output_position_mode", "end_inclusive")),
        )

    def _validate(self, record: Record, items: list[dict]) -> None:
        validate_output_items(
            record.text,
            items,
            icd_codes=self.kb.icd_codes,
            rxnorm_codes=self.kb.rxnorm_codes,
            output_position_mode=str(config_get(self.config, "schema.output_position_mode", "end_inclusive")),
            strict_fields=bool(config_get(self.config, "schema.require_all_fields", True)),
        )


def validate_output_directory(
    *,
    input_dir: str | Path,
    output_dir: str | Path,
    config_path: str | Path,
) -> RunResult:
    config = load_config(config_path)
    kb = load_knowledge_base(config)
    records = load_records(input_dir, encoding=str(config_get(config, "io.encoding", "utf-8")))
    output_root = Path(output_dir)
    result = RunResult()
    for record in records:
        result.processed += 1
        output_path = output_root / f"{record.record_id}.json"
        if not output_path.exists():
            result.errors.append(f"{record.record_id}: missing output {output_path}")
            continue
        try:
            import json

            with output_path.open("r", encoding="utf-8") as handle:
                items = json.load(handle)
            validate_output_items(
                record.text,
                items,
                icd_codes=kb.icd_codes,
                rxnorm_codes=kb.rxnorm_codes,
                output_position_mode=str(config_get(config, "schema.output_position_mode", "end_inclusive")),
                strict_fields=bool(config_get(config, "schema.require_all_fields", True)),
            )
            result.written += 1
        except (ValidationError, ValueError, OSError) as exc:
            result.errors.append(f"{record.record_id}: {exc}")
    return result

