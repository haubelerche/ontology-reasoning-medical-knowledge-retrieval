"""Internal data models.

All internal spans use end-exclusive offsets. The final writer is the only layer
that converts spans to the competition output convention.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Record:
    record_id: str
    text: str
    path: Path


@dataclass
class EntityCandidate:
    text: str
    start: int
    end: int
    type: str
    confidence: float
    source: str
    evidence: dict[str, Any] = field(default_factory=dict)

    def validate_span(self, raw_text: str) -> None:
        if not (0 <= self.start < self.end <= len(raw_text)):
            raise ValueError(f"Invalid internal span: {self.start}:{self.end}")
        if raw_text[self.start : self.end] != self.text:
            raise ValueError(
                f"Span text mismatch: expected {self.text!r}, "
                f"got {raw_text[self.start:self.end]!r}"
            )


@dataclass
class CandidateCode:
    code: str
    name: str = ""
    score: float = 0.0
    source: str = ""
    evidence: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class Entity:
    text: str
    start: int
    end: int
    type: str
    assertions: list[str] = field(default_factory=list)
    candidates: list[CandidateCode] = field(default_factory=list)
    confidence: float = 0.0
    sources: list[str] = field(default_factory=list)
    evidence: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_candidate(cls, candidate: EntityCandidate) -> "Entity":
        return cls(
            text=candidate.text,
            start=candidate.start,
            end=candidate.end,
            type=candidate.type,
            confidence=candidate.confidence,
            sources=[candidate.source],
            evidence={"candidates": [candidate.evidence]},
        )

    def validate_span(self, raw_text: str) -> None:
        if not (0 <= self.start < self.end <= len(raw_text)):
            raise ValueError(f"Invalid entity span: {self.start}:{self.end}")
        if raw_text[self.start : self.end] != self.text:
            raise ValueError(
                f"Entity text mismatch: expected {self.text!r}, "
                f"got {raw_text[self.start:self.end]!r}"
            )


@dataclass
class InternalRelation:
    head_id: str
    tail_id: str
    type: str
    confidence: float
    evidence: dict[str, Any] = field(default_factory=dict)

