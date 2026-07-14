"""Competition scorer with record-level diagnostics.

Concepts are occurrence-aware and identified by text plus entity type.  Empty
assertion/candidate lists are represented explicitly so missing, extra, and
wrongly typed concepts reduce all applicable Jaccard components instead of
silently disappearing from the metric.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
import random
from typing import Any, Iterable, Sequence

from medical_kb_reasoning.extraction.sections import ClinicalSectionParser


EMPTY_VALUE = "<EMPTY>"


@dataclass(frozen=True)
class ConceptKey:
    text: str
    type: str
    occurrence: int

    def label(self) -> str:
        return f"{self.type}|{self.text}|{self.occurrence}"


@dataclass
class RecordScore:
    record_id: str
    gold_entities: int
    predicted_entities: int
    true_positives: int
    false_positives: int
    false_negatives: int
    text_wer: float
    text_score: float
    assertions_score: float
    candidates_score: float
    candidate_weight: int
    final_score: float
    matched_candidates_score: float = 0.0
    matched_candidate_weight: int = 0
    matched_assertions_score: float = 0.0
    matched_assertion_weight: int = 0
    exact_true_positives: int = 0
    boundary_only_mismatches: int = 0
    word_boundary_violations: int = 0
    same_type_containments: int = 0


@dataclass
class ErrorLedgerEntry:
    record_id: str
    stage: str
    taxonomy: str
    entity_key: str
    section: str
    sources: list[str]
    gold: dict[str, Any] | None
    prediction: dict[str, Any] | None
    score_loss: float
    hypothesis: str


@dataclass
class EvaluationReport:
    records: int
    gold_entities: int
    predicted_entities: int
    true_positives: int
    false_positives: int
    false_negatives: int
    entity_precision: float
    entity_recall: float
    entity_f1: float
    exact_entity_precision: float
    exact_entity_recall: float
    exact_entity_f1: float
    text_wer: float
    text_score: float
    assertion_jaccard: float
    candidate_jaccard: float
    final_score: float
    word_boundary_violations: int
    same_type_containments: int
    matched_candidate_jaccard: float = 0.0
    conditional_candidate_jaccard: float = 0.0
    matched_assertion_jaccard: float = 0.0
    boundary_only_mismatches: int = 0
    type_only_mismatches: int = 0
    entity_insertions: int = 0
    entity_deletions: int = 0
    errors_by_taxonomy: dict[str, int] = field(default_factory=dict)
    entities_by_type: dict[str, dict[str, int]] = field(default_factory=dict)


@dataclass
class EvaluationResult:
    report: EvaluationReport
    records: list[RecordScore]
    ledger: list[ErrorLedgerEntry]

    def to_dict(
        self, *, include_records: bool = True, include_ledger: bool = False
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"summary": asdict(self.report)}
        if include_records:
            payload["records"] = [asdict(item) for item in self.records]
        if include_ledger:
            payload["error_ledger"] = [asdict(item) for item in self.ledger]
        return payload


def evaluate_paths(
    gold_path: str | Path,
    output_dir: str | Path,
    trace_dir: str | Path | None = None,
) -> EvaluationResult:
    rows = [
        json.loads(line)
        for line in Path(gold_path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    output_root = Path(output_dir)
    predictions: dict[str, list[dict[str, Any]]] = {}
    traces: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        record_id = str(row["record_id"])
        prediction_path = output_root / f"{record_id}.json"
        if not prediction_path.is_file():
            predictions[record_id] = []
            continue
        payload = json.loads(prediction_path.read_text(encoding="utf-8"))
        if not isinstance(payload, list):
            raise ValueError(f"Prediction must be a JSON list: {prediction_path}")
        predictions[record_id] = payload
        if trace_dir is not None:
            trace_path = Path(trace_dir) / f"{record_id}.json"
            if trace_path.is_file():
                trace_payload = json.loads(trace_path.read_text(encoding="utf-8"))
                if isinstance(trace_payload, list):
                    traces[record_id] = trace_payload
    return evaluate_records(rows, predictions, traces_by_record=traces)


def evaluate_records(
    gold_rows: Sequence[dict[str, Any]],
    predictions_by_record: dict[str, list[dict[str, Any]]],
    traces_by_record: dict[str, list[dict[str, Any]]] | None = None,
) -> EvaluationResult:
    record_scores: list[RecordScore] = []
    ledger: list[ErrorLedgerEntry] = []
    type_counts: dict[str, Counter[str]] = defaultdict(Counter)

    for row in gold_rows:
        record_id = str(row["record_id"])
        raw_text = str(row.get("text", ""))
        gold_items = list(row.get("entities", []))
        predicted_items = list(predictions_by_record.get(record_id, []))
        trace_items = list((traces_by_record or {}).get(record_id, []))
        score, record_ledger, record_types = _evaluate_record(
            record_id, raw_text, gold_items, predicted_items, trace_items
        )
        record_scores.append(score)
        ledger.extend(record_ledger)
        for entity_type, counts in record_types.items():
            type_counts[entity_type].update(counts)

    total_gold = sum(item.gold_entities for item in record_scores)
    total_predicted = sum(item.predicted_entities for item in record_scores)
    tp = sum(item.true_positives for item in record_scores)
    fp = sum(item.false_positives for item in record_scores)
    fn = sum(item.false_negatives for item in record_scores)
    candidate_denominator = sum(item.candidate_weight for item in record_scores)
    candidate_score = _ratio(
        sum(item.candidates_score * item.candidate_weight for item in record_scores),
        candidate_denominator,
    )
    matched_candidate_denominator = sum(
        item.matched_candidate_weight for item in record_scores
    )
    matched_candidate_score = _ratio(
        sum(
            item.matched_candidates_score * item.matched_candidate_weight
            for item in record_scores
        ),
        matched_candidate_denominator,
    )
    matched_assertion_denominator = sum(
        item.matched_assertion_weight for item in record_scores
    )
    matched_assertion_score = _ratio(
        sum(
            item.matched_assertions_score * item.matched_assertion_weight
            for item in record_scores
        ),
        matched_assertion_denominator,
    )
    exact_tp = sum(item.exact_true_positives for item in record_scores)
    text_wer = _mean(item.text_wer for item in record_scores)
    text_score = _mean(item.text_score for item in record_scores)
    assertion_score = _mean(item.assertions_score for item in record_scores)
    final_score = 0.3 * text_score + 0.3 * assertion_score + 0.4 * candidate_score
    taxonomy_counts = Counter(item.taxonomy for item in ledger)
    report = EvaluationReport(
        records=len(record_scores),
        gold_entities=total_gold,
        predicted_entities=total_predicted,
        true_positives=tp,
        false_positives=fp,
        false_negatives=fn,
        entity_precision=_ratio(tp, tp + fp),
        entity_recall=_ratio(tp, tp + fn),
        entity_f1=_ratio(2 * tp, 2 * tp + fp + fn),
        exact_entity_precision=_ratio(exact_tp, total_predicted),
        exact_entity_recall=_ratio(exact_tp, total_gold),
        exact_entity_f1=_ratio(2 * exact_tp, total_predicted + total_gold),
        text_wer=text_wer,
        text_score=text_score,
        assertion_jaccard=assertion_score,
        candidate_jaccard=candidate_score,
        final_score=final_score,
        word_boundary_violations=sum(item.word_boundary_violations for item in record_scores),
        same_type_containments=sum(item.same_type_containments for item in record_scores),
        matched_candidate_jaccard=matched_candidate_score,
        conditional_candidate_jaccard=matched_candidate_score,
        matched_assertion_jaccard=matched_assertion_score,
        boundary_only_mismatches=sum(
            item.boundary_only_mismatches for item in record_scores
        ),
        type_only_mismatches=taxonomy_counts.get("wrong_type", 0),
        entity_insertions=fp,
        entity_deletions=fn,
        errors_by_taxonomy=dict(sorted(taxonomy_counts.items())),
        entities_by_type={
            key: dict(sorted(value.items())) for key, value in sorted(type_counts.items())
        },
    )
    return EvaluationResult(report=report, records=record_scores, ledger=ledger)


def gates_pass(report: EvaluationReport) -> bool:
    return all(
        (
            report.final_score >= 0.48,
            report.text_wer <= 0.50,
            report.assertion_jaccard >= 0.55,
            report.candidate_jaccard >= 0.42,
            report.word_boundary_violations == 0,
            report.same_type_containments == 0,
        )
    )


def bootstrap_confidence_intervals(
    records: Sequence[RecordScore], *, samples: int = 2000, seed: int = 42
) -> dict[str, dict[str, float]]:
    """Return record-level percentile bootstrap intervals for score components."""

    if not records or samples <= 0:
        return {}
    rng = random.Random(seed)
    values = {name: [] for name in ("text_score", "assertion_jaccard", "candidate_jaccard", "final_score")}
    for _ in range(samples):
        sample = [records[rng.randrange(len(records))] for _ in records]
        text_score = _mean(item.text_score for item in sample)
        assertion_score = _mean(item.assertions_score for item in sample)
        candidate_weight = sum(item.candidate_weight for item in sample)
        candidate_score = _ratio(
            sum(item.candidates_score * item.candidate_weight for item in sample),
            candidate_weight,
        )
        final_score = 0.3 * text_score + 0.3 * assertion_score + 0.4 * candidate_score
        values["text_score"].append(text_score)
        values["assertion_jaccard"].append(assertion_score)
        values["candidate_jaccard"].append(candidate_score)
        values["final_score"].append(final_score)
    return {
        name: {
            "lower_95": _percentile(items, 0.025),
            "median": _percentile(items, 0.5),
            "upper_95": _percentile(items, 0.975),
        }
        for name, items in values.items()
    }


def _evaluate_record(
    record_id: str,
    raw_text: str,
    gold_items: list[dict[str, Any]],
    predicted_items: list[dict[str, Any]],
    trace_items: list[dict[str, Any]],
) -> tuple[RecordScore, list[ErrorLedgerEntry], dict[str, Counter[str]]]:
    gold = _index_concepts(gold_items, gold=True, raw_text=raw_text)
    predicted = _index_concepts(predicted_items, gold=False, raw_text=raw_text)
    common = set(gold) & set(predicted)
    missing = set(gold) - set(predicted)
    extra = set(predicted) - set(gold)

    reference_words = _typed_entity_words(gold_items, gold=True)
    prediction_words = _typed_entity_words(predicted_items, gold=False)
    text_wer = _word_error_rate(reference_words, prediction_words)
    text_score = max(0.0, 1.0 - text_wer)
    assertions_score = _jaccard(
        _field_tokens(gold, "assertions"), _field_tokens(predicted, "assertions")
    )
    candidates_score = _jaccard(
        _field_tokens(gold, "candidates"), _field_tokens(predicted, "candidates")
    )
    matched_gold = {key: gold[key] for key in common}
    matched_predicted = {key: predicted[key] for key in common}
    matched_candidates_score = _jaccard(
        _field_tokens(matched_gold, "candidates"),
        _field_tokens(matched_predicted, "candidates"),
    )
    matched_assertions_score = _jaccard(
        _field_tokens(matched_gold, "assertions"),
        _field_tokens(matched_predicted, "assertions"),
    )
    exact_common = {
        key
        for key in common
        if _span(gold[key], gold=True) == _span(predicted[key], gold=False)
    }
    boundary_only_mismatches = len(common - exact_common)
    matched_candidate_weight = sum(
        len(item.get("candidates", [])) + 1 for item in matched_gold.values()
    )
    candidate_weight = sum(len(item.get("candidates", [])) + 1 for item in gold_items)
    final_score = (
        0.3 * text_score + 0.3 * assertions_score + 0.4 * candidates_score
    )
    score = RecordScore(
        record_id=record_id,
        gold_entities=len(gold_items),
        predicted_entities=len(predicted_items),
        true_positives=len(common),
        false_positives=len(extra),
        false_negatives=len(missing),
        text_wer=text_wer,
        text_score=text_score,
        assertions_score=assertions_score,
        candidates_score=candidates_score,
        candidate_weight=candidate_weight,
        final_score=final_score,
        matched_candidates_score=matched_candidates_score,
        matched_candidate_weight=matched_candidate_weight,
        matched_assertions_score=matched_assertions_score,
        matched_assertion_weight=len(common),
        exact_true_positives=len(exact_common),
        boundary_only_mismatches=boundary_only_mismatches,
        word_boundary_violations=_count_boundary_violations(raw_text, predicted_items),
        same_type_containments=_count_same_type_containments(predicted_items),
    )
    ledger = _build_ledger(
        record_id,
        raw_text,
        gold,
        predicted,
        set(missing),
        set(extra),
        common,
        score,
        trace_items,
    )
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    for key in gold:
        counts[key.type]["gold"] += 1
        counts[key.type]["tp" if key in common else "fn"] += 1
    for key in extra:
        counts[key.type]["fp"] += 1
    for key in predicted:
        counts[key.type]["predicted"] += 1
    return score, ledger, counts


def _index_concepts(
    items: list[dict[str, Any]], *, gold: bool, raw_text: str
) -> dict[ConceptKey, dict[str, Any]]:
    ordered = sorted(
        enumerate(items),
        key=lambda pair: (*_span(pair[1], gold=gold), pair[0]),
    )
    fallback_occurrences: Counter[tuple[str, str]] = Counter()
    result: dict[ConceptKey, dict[str, Any]] = {}
    for _, item in ordered:
        base = (str(item.get("text", "")), str(item.get("type", "")))
        start, _ = _span(item, gold=gold)
        occurrence = _raw_occurrence(raw_text, base[0], start)
        if occurrence is None:
            occurrence = fallback_occurrences[base]
        fallback_occurrences[base] = max(fallback_occurrences[base], occurrence + 1)
        key = ConceptKey(base[0], base[1], occurrence)
        while key in result:
            occurrence += 1
            key = ConceptKey(base[0], base[1], occurrence)
        result[key] = item
    return result


def _raw_occurrence(raw_text: str, mention: str, start: int) -> int | None:
    if not mention:
        return None
    starts: list[int] = []
    offset = 0
    while True:
        found = raw_text.find(mention, offset)
        if found < 0:
            break
        starts.append(found)
        offset = found + max(1, len(mention))
    if not starts:
        return None
    if len(starts) == 1:
        return 0
    for index, found in enumerate(starts):
        if found == start:
            return index
        if found > start:
            return index
    return len(starts)


def _span(item: dict[str, Any], *, gold: bool) -> tuple[int, int]:
    if gold:
        if "start" in item or "end" in item:
            return int(item.get("start", -1)), int(item.get("end", -1))
        position = item.get("position", [-1, -1])
        return int(position[0]), int(position[1])
    position = item.get("position", [-1, -1])
    return int(position[0]), int(position[1])


def _typed_entity_words(items: list[dict[str, Any]], *, gold: bool) -> list[str]:
    words: list[str] = []
    for _, item in sorted(enumerate(items), key=lambda pair: (*_span(pair[1], gold=gold), pair[0])):
        entity_type = str(item.get("type", ""))
        text_words = str(item.get("text", "")).lower().split()
        words.extend(f"{entity_type}\x1f{word}" for word in text_words)
    return words


def _field_tokens(
    concepts: dict[ConceptKey, dict[str, Any]], field_name: str
) -> set[tuple[str, str]]:
    tokens: set[tuple[str, str]] = set()
    for key, item in concepts.items():
        values = [str(value) for value in item.get(field_name, [])]
        if not values:
            values = [EMPTY_VALUE]
        tokens.update((key.label(), value) for value in values)
    return tokens


def _build_ledger(
    record_id: str,
    raw_text: str,
    gold: dict[ConceptKey, dict[str, Any]],
    predicted: dict[ConceptKey, dict[str, Any]],
    missing: set[ConceptKey],
    extra: set[ConceptKey],
    common: set[ConceptKey],
    score: RecordScore,
    trace_items: list[dict[str, Any]],
) -> list[ErrorLedgerEntry]:
    parser = ClinicalSectionParser().parse(raw_text)
    entries: list[ErrorLedgerEntry] = []
    missing_by_text = _keys_by_text(missing)
    extra_by_text = _keys_by_text(extra)
    wrong_type_pairs: list[tuple[ConceptKey, ConceptKey]] = []
    for text in sorted(set(missing_by_text) & set(extra_by_text)):
        left = missing_by_text[text]
        right = extra_by_text[text]
        for gold_key, prediction_key in zip(left, right):
            if gold_key.type != prediction_key.type:
                wrong_type_pairs.append((gold_key, prediction_key))
                missing.discard(gold_key)
                extra.discard(prediction_key)

    extraction_loss = 0.3 * (1.0 - score.text_score)
    assertion_loss = 0.3 * (1.0 - score.assertions_score)
    candidate_loss = 0.4 * (1.0 - score.candidates_score)
    extraction_errors = max(1, len(missing) + len(extra) + len(wrong_type_pairs))

    for gold_key, prediction_key in wrong_type_pairs:
        entries.append(
            _ledger_entry(
                record_id,
                "extraction",
                "wrong_type",
                gold_key,
                raw_text,
                gold[gold_key],
                predicted[prediction_key],
                extraction_loss / extraction_errors,
                "Classification or section-based retyping changed the entity type.",
                parser,
                trace_items,
            )
        )
    for key in sorted(missing, key=_concept_sort_key):
        entries.append(
            _ledger_entry(
                record_id,
                "extraction",
                "false_negative",
                key,
                raw_text,
                gold[key],
                None,
                extraction_loss / extraction_errors,
                "No extraction source produced a surviving matching concept.",
                parser,
                trace_items,
            )
        )
    for key in sorted(extra, key=_concept_sort_key):
        entries.append(
            _ledger_entry(
                record_id,
                "extraction",
                "false_positive",
                key,
                raw_text,
                None,
                predicted[key],
                extraction_loss / extraction_errors,
                "An extraction or refinement rule emitted a concept absent from gold.",
                parser,
                trace_items,
            )
        )

    assertion_mismatches = [
        key
        for key in common
        if set(gold[key].get("assertions", [])) != set(predicted[key].get("assertions", []))
    ]
    candidate_mismatches = [
        key
        for key in common
        if set(gold[key].get("candidates", [])) != set(predicted[key].get("candidates", []))
    ]
    for key in sorted(assertion_mismatches, key=_concept_sort_key):
        entries.append(
            _ledger_entry(
                record_id,
                "assertion",
                "assertion_mismatch",
                key,
                raw_text,
                gold[key],
                predicted[key],
                assertion_loss / max(1, len(assertion_mismatches)),
                "Assertion cue scope or section context differs from gold.",
                parser,
                trace_items,
            )
        )
    for key in sorted(candidate_mismatches, key=_concept_sort_key):
        gold_codes = set(gold[key].get("candidates", []))
        predicted_codes = set(predicted[key].get("candidates", []))
        taxonomy = "candidate_missing" if not predicted_codes else "candidate_mismatch"
        if gold_codes and gold_codes < predicted_codes:
            taxonomy = "candidate_extra"
        entries.append(
            _ledger_entry(
                record_id,
                "normalization",
                taxonomy,
                key,
                raw_text,
                gold[key],
                predicted[key],
                candidate_loss / max(1, len(candidate_mismatches)),
                "Alias retrieval, candidate verification, or top-k policy differs from gold.",
                parser,
                trace_items,
            )
        )
    for key in sorted(common, key=_concept_sort_key):
        if _span(gold[key], gold=True) != _span(predicted[key], gold=False):
            entries.append(
                _ledger_entry(
                    record_id,
                    "input_package",
                    "span_mismatch",
                    key,
                    raw_text,
                    gold[key],
                    predicted[key],
                    0.0,
                    "Content matched but the emitted offset differs from reviewed gold.",
                    parser,
                    trace_items,
                )
            )
    scored_entries = [item for item in entries if item.taxonomy != "span_mismatch"]
    unattributed = max(0.0, (1.0 - score.final_score) - sum(item.score_loss for item in entries))
    if scored_entries and unattributed > 0:
        share = unattributed / len(scored_entries)
        for item in scored_entries:
            item.score_loss += share
    return entries


def _ledger_entry(
    record_id: str,
    stage: str,
    taxonomy: str,
    key: ConceptKey,
    raw_text: str,
    gold: dict[str, Any] | None,
    prediction: dict[str, Any] | None,
    score_loss: float,
    hypothesis: str,
    sections: Any,
    trace_items: list[dict[str, Any]],
) -> ErrorLedgerEntry:
    item = gold or prediction or {}
    is_gold = gold is not None
    start, _ = _span(item, gold=is_gold)
    section = sections.role_at(start) if 0 <= start < len(raw_text) else "unknown"
    return ErrorLedgerEntry(
        record_id=record_id,
        stage=stage,
        taxonomy=taxonomy,
        entity_key=key.label(),
        section=section,
        sources=_trace_sources(trace_items, prediction),
        gold=gold,
        prediction=prediction,
        score_loss=score_loss,
        hypothesis=hypothesis,
    )


def _trace_sources(
    trace_items: list[dict[str, Any]], prediction: dict[str, Any] | None
) -> list[str]:
    if prediction is None:
        return []
    for trace in trace_items:
        if (
            trace.get("text") == prediction.get("text")
            and trace.get("type") == prediction.get("type")
            and trace.get("position") == prediction.get("position")
        ):
            return [str(value) for value in trace.get("sources", [])]
    return []


def _keys_by_text(keys: set[ConceptKey]) -> dict[str, list[ConceptKey]]:
    grouped: dict[str, list[ConceptKey]] = defaultdict(list)
    for key in keys:
        grouped[key.text].append(key)
    for values in grouped.values():
        values.sort(key=_concept_sort_key)
    return grouped


def _concept_sort_key(key: ConceptKey) -> tuple[str, str, int]:
    return key.text, key.type, key.occurrence


def _word_error_rate(reference: Sequence[str], prediction: Sequence[str]) -> float:
    if not reference:
        return 0.0 if not prediction else 1.0
    previous = list(range(len(prediction) + 1))
    for index, expected in enumerate(reference, start=1):
        current = [index]
        for prediction_index, actual in enumerate(prediction, start=1):
            current.append(
                min(
                    current[-1] + 1,
                    previous[prediction_index] + 1,
                    previous[prediction_index - 1] + int(expected != actual),
                )
            )
        previous = current
    return previous[-1] / len(reference)


def _jaccard(left: set[Any], right: set[Any]) -> float:
    if not left and not right:
        return 1.0
    return _ratio(len(left & right), len(left | right))


def _count_boundary_violations(text: str, items: list[dict[str, Any]]) -> int:
    violations = 0
    for item in items:
        start, end = _span(item, gold=False)
        if not (0 <= start < end <= len(text)):
            violations += 1
            continue
        if start > 0 and text[start - 1].isalnum() and text[start].isalnum():
            violations += 1
        if end < len(text) and text[end - 1].isalnum() and text[end].isalnum():
            violations += 1
    return violations


def _count_same_type_containments(items: list[dict[str, Any]]) -> int:
    count = 0
    for index, left in enumerate(items):
        left_start, left_end = _span(left, gold=False)
        for right in items[index + 1 :]:
            if left.get("type") != right.get("type"):
                continue
            right_start, right_end = _span(right, gold=False)
            if (left_start <= right_start and right_end <= left_end) or (
                right_start <= left_start and left_end <= right_end
            ):
                count += 1
    return count


def _ratio(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator else 1.0


def _mean(values: Iterable[float]) -> float:
    materialized = list(values)
    return sum(materialized) / len(materialized) if materialized else 1.0


def _percentile(values: Sequence[float], quantile: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    position = max(0.0, min(1.0, quantile)) * (len(ordered) - 1)
    lower = int(position)
    upper = min(len(ordered) - 1, lower + 1)
    fraction = position - lower
    return ordered[lower] * (1.0 - fraction) + ordered[upper] * fraction
