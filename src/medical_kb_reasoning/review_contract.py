"""Leakage-resistant contracts for reviewed clinical annotation corpora."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from collections import Counter
import random
import re
from typing import Any, Iterable, Sequence

from medical_kb_reasoning.utils.text import normalize_for_match


@dataclass(frozen=True)
class SplitAudit:
    train_records: int
    holdout_records: int
    train_sources: int
    holdout_sources: int
    source_overlap: tuple[str, ...]
    train_mentions: int
    holdout_mentions: int
    mention_overlap: int
    holdout_mention_overlap_rate: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def source_ids(row: dict[str, Any]) -> set[str]:
    """Return immutable source groups, falling back to the physical record id."""

    values = row.get("source_record_ids")
    if isinstance(values, Sequence) and not isinstance(values, (str, bytes)):
        sources = {str(value).strip() for value in values if str(value).strip()}
        if sources:
            return sources
    value = str(row.get("source_record_id", "")).strip()
    if value:
        return {value}
    record_id = str(row.get("record_id", "")).strip()
    return {record_id} if record_id else set()


def normalized_mentions(row: dict[str, Any]) -> set[str]:
    """Extract normalized mentions from full gold or proposal-review rows."""

    items = row.get("entities")
    if not isinstance(items, list):
        items = row.get("proposals", [])
    mentions: set[str] = set()
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        value = normalize_for_match(str(item.get("text", "")), fold_diacritics=True)
        value = re.sub(r"\s+", " ", value).strip()
        if value:
            mentions.add(value)
    return mentions


def audit_split_leakage(
    rows: Iterable[dict[str, Any]],
    *,
    train_splits: set[str] | None = None,
    holdout_splits: set[str] | None = None,
) -> SplitAudit:
    train_names = train_splits or {
        "train",
        "development",
        "train_calibration",
        "model_training",
        "development_calibration",
    }
    holdout_names = holdout_splits or {"holdout", "locked_holdout", "locked_validation"}
    train: list[dict[str, Any]] = []
    holdout: list[dict[str, Any]] = []
    for row in rows:
        split = str(row.get("split", "")).strip().lower()
        if split in train_names:
            train.append(row)
        elif split in holdout_names:
            holdout.append(row)
    train_sources = set().union(*(source_ids(row) for row in train)) if train else set()
    holdout_sources = set().union(*(source_ids(row) for row in holdout)) if holdout else set()
    train_mentions = (
        set().union(*(normalized_mentions(row) for row in train)) if train else set()
    )
    holdout_mentions = (
        set().union(*(normalized_mentions(row) for row in holdout)) if holdout else set()
    )
    mention_overlap = train_mentions & holdout_mentions
    return SplitAudit(
        train_records=len(train),
        holdout_records=len(holdout),
        train_sources=len(train_sources),
        holdout_sources=len(holdout_sources),
        source_overlap=tuple(sorted(train_sources & holdout_sources)),
        train_mentions=len(train_mentions),
        holdout_mentions=len(holdout_mentions),
        mention_overlap=len(mention_overlap),
        holdout_mention_overlap_rate=(
            len(mention_overlap) / len(holdout_mentions) if holdout_mentions else 0.0
        ),
    )


def enforce_split_contract(
    audit: SplitAudit,
    *,
    maximum_mention_overlap: float = 0.20,
    require_both_splits: bool = True,
) -> None:
    if require_both_splits and (audit.train_records == 0 or audit.holdout_records == 0):
        raise RuntimeError("Review corpus must contain both development and locked holdout rows")
    if audit.source_overlap:
        preview = ", ".join(audit.source_overlap[:10])
        raise RuntimeError(f"Source-group leakage detected: {preview}")
    if audit.holdout_mention_overlap_rate > maximum_mention_overlap:
        raise RuntimeError(
            "Normalized mention leakage exceeds the configured gate: "
            f"{audit.holdout_mention_overlap_rate:.3f} > {maximum_mention_overlap:.3f}"
        )


def audit_for_holdout_ids(
    rows: Sequence[dict[str, Any]], holdout_ids: set[str]
) -> SplitAudit:
    assigned = []
    for row in rows:
        copied = dict(row)
        copied["split"] = (
            "locked_holdout"
            if str(row.get("record_id", "")) in holdout_ids
            else "development"
        )
        assigned.append(copied)
    return audit_split_leakage(assigned)


def optimize_holdout_split(
    rows: Sequence[dict[str, Any]],
    *,
    holdout_count: int,
    seed: int,
    restarts: int = 200,
    maximum_entity_density_deviation: float = 0.20,
    maximum_type_distribution_deviation: float = 0.10,
) -> tuple[set[str], SplitAudit, dict[str, Any]]:
    """Deterministically minimize mention leakage with type balance as a tie-breaker.

    The optimizer changes only record membership; annotations and source groups are immutable.
    Its objective and seed must be recorded because the split is selected after annotation.
    """

    ids = sorted(str(row.get("record_id", "")) for row in rows)
    if len(ids) != len(set(ids)) or any(not value for value in ids):
        raise RuntimeError("Split optimization requires unique non-empty record ids")
    if not 0 < holdout_count < len(ids):
        raise ValueError("holdout_count must be between zero and the corpus size")
    by_id = {str(row["record_id"]): row for row in rows}
    mentions_by_id = {
        record_id: normalized_mentions(row) for record_id, row in by_id.items()
    }
    type_counts_by_id = {
        record_id: Counter(
            str(item.get("type", "")) for item in row.get("entities", [])
        )
        for record_id, row in by_id.items()
    }
    global_types = Counter(
        str(item.get("type", ""))
        for row in rows
        for item in row.get("entities", [])
    )
    global_total = max(1, sum(global_types.values()))

    def objective(
        holdout: set[str],
    ) -> tuple[float, float, float, float, tuple[str, ...]]:
        development = set(ids) - holdout
        holdout_mentions = set().union(*(mentions_by_id[value] for value in holdout))
        development_mentions = set().union(
            *(mentions_by_id[value] for value in development)
        )
        mention_overlap_rate = len(holdout_mentions & development_mentions) / max(
            1, len(holdout_mentions)
        )
        holdout_types = sum(
            (type_counts_by_id[record_id] for record_id in holdout), Counter()
        )
        holdout_total = max(1, sum(holdout_types.values()))
        type_deviation = max(
            (
                abs(
                    holdout_types.get(entity_type, 0) / holdout_total
                    - count / global_total
                )
                for entity_type, count in global_types.items()
            ),
            default=0.0,
        )
        target_entities = global_total * holdout_count / len(rows)
        density_deviation = abs(holdout_total - target_entities) / max(1.0, target_entities)
        constraint_violation = max(
            0.0, density_deviation - maximum_entity_density_deviation
        ) + max(
            0.0,
            type_deviation - maximum_type_distribution_deviation,
        )
        return (
            constraint_violation,
            mention_overlap_rate,
            density_deviation,
            type_deviation,
            tuple(sorted(holdout)),
        )

    rng = random.Random(seed)
    original = {
        str(row["record_id"])
        for row in rows
        if str(row.get("split", "")).lower()
        in {"holdout", "locked_holdout", "locked_validation"}
    }
    starts: list[set[str]] = []
    if len(original) == holdout_count:
        starts.append(original)
    while len(starts) < max(1, restarts):
        starts.append(set(rng.sample(ids, holdout_count)))

    best_ids: set[str] | None = None
    best_objective: tuple[float, float, float, float, tuple[str, ...]] | None = None
    evaluated = 0
    for start in starts:
        current = set(start)
        current_objective = objective(current)
        evaluated += 1
        while True:
            candidate_ids = current
            candidate_objective = current_objective
            development = [value for value in ids if value not in current]
            for held in sorted(current):
                for available in development:
                    proposal = (current - {held}) | {available}
                    proposal_objective = objective(proposal)
                    evaluated += 1
                    if proposal_objective < candidate_objective:
                        candidate_ids = proposal
                        candidate_objective = proposal_objective
            if candidate_objective >= current_objective:
                break
            current = candidate_ids
            current_objective = candidate_objective
        if best_objective is None or current_objective < best_objective:
            best_ids = current
            best_objective = current_objective
    assert best_ids is not None and best_objective is not None
    audit = audit_for_holdout_ids(rows, best_ids)
    metadata = {
        "algorithm": "deterministic_seeded_multistart_pair_swap_v1",
        "seed": seed,
        "restarts": max(1, restarts),
        "evaluated_splits": evaluated,
        "objective": {
            "constraint_violation": best_objective[0],
            "mention_overlap_rate": best_objective[1],
            "entity_density_deviation": best_objective[2],
            "maximum_type_distribution_deviation": best_objective[3],
        },
        "constraints": {
            "maximum_entity_density_deviation": maximum_entity_density_deviation,
            "maximum_type_distribution_deviation": maximum_type_distribution_deviation,
        },
        "post_annotation_split_selection": True,
    }
    return best_ids, audit, metadata
