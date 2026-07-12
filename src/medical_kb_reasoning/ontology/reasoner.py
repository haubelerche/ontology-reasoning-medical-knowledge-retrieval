"""Deterministic ontology-aware candidate score adjustment."""

from __future__ import annotations

from collections import Counter
from typing import Any

from medical_kb_reasoning.constants import ENTITY_DIAGNOSIS, ENTITY_DRUG
from medical_kb_reasoning.schemas import CandidateCode, Entity, InternalRelation
from medical_kb_reasoning.utils.text import normalize_for_match


class OntologyReasoner:
    def __init__(self, config: dict[str, Any]):
        self.config = config
        self.enabled = bool(config.get("ontology", {}).get("enable_reasoner", True))
        self.weight = float(config.get("ontology", {}).get("ontology_score_weight", 0.20))
        self.audit_counts: Counter[str] = Counter()

    def rerank(self, entities: list[Entity], relations: list[InternalRelation]) -> None:
        self.audit_counts["calls"] += 1
        self.audit_counts["relations_received"] += len(relations)
        if not self.enabled:
            self.audit_counts["disabled_calls"] += 1
            return
        for entity in entities:
            if entity.type not in {ENTITY_DIAGNOSIS, ENTITY_DRUG}:
                continue
            adjusted = []
            for candidate in entity.candidates:
                before = candidate.score
                ontology_score = self._score_candidate(entity, candidate, relations)
                candidate.evidence["ontology_score"] = ontology_score
                candidate.evidence["pre_ontology_score"] = candidate.score
                # Preserve lexical ordering near 1.0 instead of saturating many candidates into ties.
                candidate.score = min(
                    1.0,
                    max(
                        0.0,
                        candidate.score
                        + self.weight * ontology_score * (1.0 - candidate.score),
                    ),
                )
                candidate.evidence["final_score"] = candidate.score
                self.audit_counts["candidates_seen"] += 1
                if ontology_score > 0:
                    self.audit_counts["nonzero_ontology_score"] += 1
                if candidate.score != before:
                    self.audit_counts["candidates_adjusted"] += 1
                adjusted.append(candidate)
            entity.candidates = sorted(adjusted, key=lambda item: (-item.score, item.code))

    def _score_candidate(
        self,
        entity: Entity,
        candidate: CandidateCode,
        relations: list[InternalRelation],
    ) -> float:
        if entity.type == ENTITY_DIAGNOSIS:
            return _icd_ontology_score(entity, candidate)
        if entity.type == ENTITY_DRUG:
            return _rxnorm_ontology_score(entity, candidate)
        return 0.0


def _icd_ontology_score(entity: Entity, candidate: CandidateCode) -> float:
    text_norm = normalize_for_match(entity.text, fold_diacritics=True)
    score = 0.0
    parent_code = candidate.metadata.get("parent_code")
    chapter = candidate.metadata.get("chapter")
    if parent_code:
        score += 0.10
    if chapter:
        score += 0.05
    if any(token in text_norm for token in ("cap", "man", "bien chung", "trao nguoc")):
        score += 0.15
    if candidate.code.endswith(".9") and any(token in text_norm for token in ("khong xac dinh", "theo doi")):
        score += 0.10
    return min(score, 1.0)


def _rxnorm_ontology_score(entity: Entity, candidate: CandidateCode) -> float:
    text_norm = normalize_for_match(entity.text, fold_diacritics=True)
    score = 0.0
    for field_name, weight in (
        ("ingredient", 0.35),
        ("brand", 0.20),
        ("strength", 0.35),
        ("dose_form", 0.15),
    ):
        value = candidate.metadata.get(field_name)
        if value and normalize_for_match(str(value), fold_diacritics=True) in text_norm:
            score += weight
    tty = candidate.metadata.get("tty")
    if tty:
        score += 0.05
    return min(score, 1.0)
