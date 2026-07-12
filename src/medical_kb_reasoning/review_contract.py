"""Leakage-resistant contracts for reviewed clinical annotation corpora."""

from __future__ import annotations

from dataclasses import asdict, dataclass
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
    train_names = train_splits or {"train", "development", "train_calibration"}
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

