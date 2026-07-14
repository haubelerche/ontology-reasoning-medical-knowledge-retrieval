"""End-to-end deterministic baseline pipeline."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, is_dataclass
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from time import perf_counter
from typing import Any

from medical_kb_reasoning.assertion import AssertionRuleEngine
from medical_kb_reasoning.config import config_get, load_config
from medical_kb_reasoning.extraction import (
    BaselineExtractor,
    ClinicalSectionParser,
    EntityVerifier,
    LlamaCppExtractor,
    OfflineProposalProvider,
    apply_entity_quality_pipeline,
    merge_candidates,
)
from medical_kb_reasoning.modeling import TransformerEntityTagger
from medical_kb_reasoning.io.records import load_records, write_json
from medical_kb_reasoning.normalization import BaselineMapper, KnowledgeBase, load_knowledge_base
from medical_kb_reasoning.ontology import OntologyReasoner, build_relation_graph
from medical_kb_reasoning.schemas import Entity, Record
from medical_kb_reasoning.validation import (
    ValidationError,
    entities_to_output_items,
    validate_output_items,
)
from medical_kb_reasoning.utils.text import find_sentence_span


@dataclass
class RunResult:
    processed: int = 0
    written: int = 0
    errors: list[str] = field(default_factory=list)
    elapsed_seconds: float = 0.0
    total_entities: int = 0
    entities_by_type: dict[str, int] = field(default_factory=dict)
    candidates_by_type: dict[str, int] = field(default_factory=dict)
    sources: dict[str, int] = field(default_factory=dict)
    llm_stats: dict[str, int] = field(default_factory=dict)
    refinement_stats: dict[str, int] = field(default_factory=dict)
    section_type_counts: dict[str, int] = field(default_factory=dict)
    candidate_mapping_stats: dict[str, int] = field(default_factory=dict)
    ontology_stats: dict[str, int] = field(default_factory=dict)
    trace_files: int = 0

    def audit_summary(self) -> str:
        parts = [
            f"elapsed_seconds={self.elapsed_seconds:.3f}",
            f"entities={self.total_entities}",
        ]
        for entity_type in sorted(self.entities_by_type):
            total = self.entities_by_type[entity_type]
            with_candidates = self.candidates_by_type.get(entity_type, 0)
            empty_rate = 0.0 if total == 0 else (total - with_candidates) / total
            parts.append(
                f"{_audit_type_label(entity_type)}:total={total},"
                f"with_candidates={with_candidates},"
                f"empty_rate={empty_rate:.3f}"
            )
        if self.sources:
            parts.append(
                "sources=" + ",".join(f"{key}:{self.sources[key]}" for key in sorted(self.sources))
            )
        if self.llm_stats:
            parts.append(
                "llm="
                + ",".join(f"{key}:{self.llm_stats[key]}" for key in sorted(self.llm_stats))
            )
        if self.refinement_stats:
            parts.append(
                "refined="
                + ",".join(
                    f"{_ascii_audit_key(key)}:{self.refinement_stats[key]}"
                    for key in sorted(self.refinement_stats)
                )
            )
        if self.section_type_counts:
            parts.append(
                "section_types="
                + ",".join(
                    f"{_ascii_audit_key(key)}:{self.section_type_counts[key]}"
                    for key in sorted(self.section_type_counts)
                )
            )
        if self.candidate_mapping_stats:
            parts.append(
                "candidate_mapping="
                + ",".join(
                    f"{_ascii_audit_key(key)}:{self.candidate_mapping_stats[key]}"
                    for key in sorted(self.candidate_mapping_stats)
                )
            )
        if self.ontology_stats:
            parts.append(
                "ontology="
                + ",".join(
                    f"{key}:{self.ontology_stats[key]}" for key in sorted(self.ontology_stats)
                )
            )
        return " ".join(parts)


class BaselinePipeline:
    def __init__(self, config: dict[str, Any], kb: KnowledgeBase | None = None):
        self.config = config
        self.kb = kb or load_knowledge_base(config)
        self.extractor = BaselineExtractor(self.kb, config)
        self.entity_tagger = TransformerEntityTagger(config)
        self.offline_proposals = OfflineProposalProvider(config)
        self.llm_extractor = (
            LlamaCppExtractor(config) if bool(config_get(config, "llm.enabled", False)) else None
        )
        if self.llm_extractor is not None and bool(config_get(config, "llm.required", False)):
            self.llm_extractor.healthcheck()
        self.mapper = BaselineMapper(self.kb, config)
        self.assertions = AssertionRuleEngine(config)
        self.entity_verifier = EntityVerifier(self.kb, config)
        self.reasoner = OntologyReasoner(config)
        self.section_parser = ClinicalSectionParser()
        self.source_counts: dict[str, int] = {}
        self.refinement_counts: dict[str, int] = {}
        self.section_type_counts: dict[str, int] = {}
        self._audit_lock = Lock()

    @classmethod
    def from_config_path(cls, config_path: str | Path) -> "BaselinePipeline":
        return cls(load_config(config_path))

    def process_record(self, record: Record) -> list[dict]:
        output_items, _ = self._process_record_with_trace(record)
        return output_items

    def _process_record_with_trace(self, record: Record) -> tuple[list[dict], list[dict]]:
        sections = self.section_parser.parse(record.text)
        candidates = self.extractor.extract(record)
        learned_candidates = self.entity_tagger.extract(record.text)
        allowed_roles = config_get(self.config, "entity_model.allowed_section_roles", {})
        if isinstance(allowed_roles, dict) and allowed_roles:
            learned_candidates = [
                entity
                for entity in learned_candidates
                if sections.role_at(entity.start) in set(allowed_roles.get(entity.type, ()))
            ]
        candidates.extend(learned_candidates)
        candidates.extend(self.offline_proposals.extract(record))
        if self.llm_extractor is not None:
            candidates.extend(self.llm_extractor.extract(record))
        entities = merge_candidates(
            candidates,
            record.text,
            overlap_iou_threshold=float(
                config_get(self.config, "entity_extraction.merge_overlap_iou", 0.5)
            ),
            resolve_overlaps=bool(
                config_get(
                    self.config,
                    "entity_extraction.pre_verification_overlap_resolution",
                    True,
                )
            ),
        )
        entities, refinement_stats = apply_entity_quality_pipeline(
            entities,
            record.text,
            self.kb,
            sections,
            self.entity_verifier,
        )
        with self._audit_lock:
            for key, value in refinement_stats.items():
                self.refinement_counts[key] = self.refinement_counts.get(key, 0) + value
            for entity in entities:
                role = str(entity.evidence.get("section_role", "narrative"))
                section_key = f"{role}/{entity.type}"
                self.section_type_counts[section_key] = (
                    self.section_type_counts.get(section_key, 0) + 1
                )
                for source in entity.sources:
                    self.source_counts[source] = self.source_counts.get(source, 0) + 1
        self.assertions.apply(entities, record.text, sections=sections)
        for entity in entities:
            sentence_start, sentence_end = find_sentence_span(
                record.text, entity.start, entity.end
            )
            entity.evidence["context"] = record.text[sentence_start:sentence_end]
        self.mapper.map_entities(entities)
        relations = build_relation_graph(entities, record.text)
        self.reasoner.rerank(entities, relations)
        # Rebuild mapping relations after ontology scores are updated for trace consistency.
        relations = build_relation_graph(entities, record.text)
        trace_items = [_entity_trace(entity) for entity in entities]
        output_items = self._to_output(record, entities)
        self._validate(record, output_items)
        return output_items, trace_items

    def run_batch(
        self,
        input_dir: str | Path,
        output_dir: str | Path,
        trace_dir: str | Path | None = None,
    ) -> RunResult:
        result = RunResult()
        started = perf_counter()
        records = load_records(
            input_dir,
            encoding=str(config_get(self.config, "io.encoding", "utf-8")),
        )
        output_root = Path(output_dir)
        output_root.mkdir(parents=True, exist_ok=True)
        trace_root = Path(trace_dir) if trace_dir is not None else None
        if trace_root is not None:
            trace_root.mkdir(parents=True, exist_ok=True)
        fail_fast = bool(config_get(self.config, "runtime.fail_fast", True))
        workers = max(1, int(config_get(self.config, "runtime.workers", 1)))

        def process(
            record: Record,
        ) -> tuple[Record, list[dict] | None, list[dict] | None, Exception | None]:
            try:
                items, trace = self._process_record_with_trace(record)
                return record, items, trace, None
            except Exception as exc:  # noqa: BLE001 - converted to a record-level result.
                return record, None, None, exc

        if workers == 1:
            processed_records = map(process, records)
        else:
            executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="inference")
            processed_records = executor.map(process, records)

        try:
            for record, items, trace, error in processed_records:
                result.processed += 1
                if error is not None:
                    message = f"{record.record_id}: {error}"
                    result.errors.append(message)
                    if fail_fast:
                        raise error
                    continue
                assert items is not None
                write_json(output_root / f"{record.record_id}.json", items)
                if trace_root is not None:
                    assert trace is not None
                    write_json(trace_root / f"{record.record_id}.json", trace)
                    result.trace_files += 1
                result.written += 1
                result.total_entities += len(items)
                for item in items:
                    entity_type = str(item["type"])
                    result.entities_by_type[entity_type] = (
                        result.entities_by_type.get(entity_type, 0) + 1
                    )
                    if item.get("candidates"):
                        result.candidates_by_type[entity_type] = (
                            result.candidates_by_type.get(entity_type, 0) + 1
                        )
        finally:
            if workers > 1:
                executor.shutdown(wait=True, cancel_futures=bool(result.errors))

        result.elapsed_seconds = perf_counter() - started
        result.sources = dict(self.source_counts)
        if self.llm_extractor is not None:
            result.llm_stats = dict(self.llm_extractor.stats)
        result.refinement_stats = dict(self.refinement_counts)
        result.section_type_counts = dict(self.section_type_counts)
        result.candidate_mapping_stats = dict(self.mapper.audit_counts)
        result.ontology_stats = dict(self.reasoner.audit_counts)
        return result

    def _to_output(self, record: Record, entities: list[Entity]) -> list[dict]:
        return entities_to_output_items(
            entities,
            record.text,
            output_position_mode=str(
                config_get(self.config, "schema.output_position_mode", "end_exclusive")
            ),
        )

    def _validate(self, record: Record, items: list[dict]) -> None:
        validate_output_items(
            record.text,
            items,
            icd_codes=self.kb.icd_codes,
            rxnorm_codes=self.kb.rxnorm_codes,
            output_position_mode=str(
                config_get(self.config, "schema.output_position_mode", "end_exclusive")
            ),
            strict_fields=bool(config_get(self.config, "schema.require_all_fields", True)),
        )


def _audit_type_label(entity_type: str) -> str:
    labels = {
        "CHẨN_ĐOÁN": "diagnosis",
        "THUỐC": "drug",
        "TRIỆU_CHỨNG": "symptom",
        "TÊN_XÉT_NGHIỆM": "lab_name",
        "KẾT_QUẢ_XÉT_NGHIỆM": "lab_result",
    }
    return labels.get(entity_type, entity_type.encode("ascii", "backslashreplace").decode("ascii"))


def _ascii_audit_key(value: str) -> str:
    return value.encode("ascii", "backslashreplace").decode("ascii")


def _entity_trace(entity: Entity) -> dict:
    decision = entity.evidence.get("candidate_decision")
    if is_dataclass(decision):
        decision = asdict(decision)
    return {
        "text": entity.text,
        "position": [entity.start, entity.end],
        "type": entity.type,
        "confidence": entity.confidence,
        "sources": list(entity.sources),
        "section": entity.evidence.get("section_role", "narrative"),
        "assertions": list(entity.assertions),
        "assertion_classifier": entity.evidence.get("assertion_classifier"),
        "candidate_decision": decision,
        "candidate_reranker_scores": entity.evidence.get("candidate_reranker_scores"),
        "candidates": [
            {
                "code": candidate.code,
                "score": candidate.score,
                "source": candidate.source,
                "ontology_score": candidate.evidence.get("ontology_score"),
                "pre_ontology_score": candidate.evidence.get("pre_ontology_score"),
                "cross_encoder_probability": candidate.evidence.get(
                    "cross_encoder_probability"
                ),
            }
            for candidate in entity.candidates
        ],
    }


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
                output_position_mode=str(
                    config_get(config, "schema.output_position_mode", "end_exclusive")
                ),
                strict_fields=bool(config_get(config, "schema.require_all_fields", True)),
            )
            result.written += 1
        except (ValidationError, ValueError, OSError) as exc:
            result.errors.append(f"{record.record_id}: {exc}")
    return result
