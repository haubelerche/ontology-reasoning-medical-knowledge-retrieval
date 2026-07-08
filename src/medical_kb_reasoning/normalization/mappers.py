"""Deterministic baseline candidate mapping."""

from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any

from medical_kb_reasoning.constants import ENTITY_DIAGNOSIS, ENTITY_DRUG
from medical_kb_reasoning.normalization.kb import ICDConcept, KnowledgeBase, RxNormConcept
from medical_kb_reasoning.schemas import CandidateCode, Entity
from medical_kb_reasoning.utils.text import normalize_for_match, token_set

try:
    from rapidfuzz import fuzz
except ImportError:  # pragma: no cover - exercised only when dependency is absent.
    fuzz = None


class BaselineMapper:
    def __init__(self, kb: KnowledgeBase, config: dict[str, Any]):
        self.kb = kb
        self.config = config

    def map_entities(self, entities: list[Entity]) -> None:
        for entity in entities:
            if entity.type == ENTITY_DIAGNOSIS:
                entity.candidates = self.map_icd(entity)
            elif entity.type == ENTITY_DRUG:
                entity.candidates = self.map_rxnorm(entity)
            else:
                entity.candidates = []

    def map_icd(self, entity: Entity) -> list[CandidateCode]:
        top_k = int(self.config.get("normalization", {}).get("icd_top_k", 3))
        scored: dict[str, CandidateCode] = {}
        mention_norms = _norm_variants(entity.text)

        for alias_norm in mention_norms:
            for code in self.kb.icd_alias_to_codes.get(alias_norm, set()):
                self._upsert(scored, self._icd_candidate(code, 1.0, "exact_alias", {"exact": True}))

        for code, concept in self.kb.icd.items():
            lexical_score, evidence = _best_alias_score(entity.text, concept.all_aliases)
            if lexical_score >= 0.58:
                self._upsert(scored, self._icd_candidate(code, lexical_score, "lexical", evidence))

        return _top_candidates(scored.values(), top_k)

    def map_rxnorm(self, entity: Entity) -> list[CandidateCode]:
        exact_top_k = int(self.config.get("normalization", {}).get("rxnorm_exact_top_k", 1))
        ambiguous_top_k = int(self.config.get("normalization", {}).get("rxnorm_ambiguous_top_k", 3))
        scored: dict[str, CandidateCode] = {}
        mention_norms = _norm_variants(entity.text)

        exact_match = False
        for alias_norm in mention_norms:
            for code in self.kb.rxnorm_alias_to_codes.get(alias_norm, set()):
                exact_match = True
                self._upsert(scored, self._rx_candidate(code, 1.0, "exact_alias", {"exact": True}))

        for code, concept in self.kb.rxnorm.items():
            lexical_score, evidence = _best_alias_score(entity.text, concept.all_aliases)
            structure_score = _rx_structure_score(entity.text, concept)
            score = min(1.0, lexical_score + structure_score)
            if score >= 0.55:
                evidence["structure_score"] = structure_score
                self._upsert(scored, self._rx_candidate(code, score, "lexical_structured", evidence))

        return _top_candidates(scored.values(), exact_top_k if exact_match else ambiguous_top_k)

    def _icd_candidate(
        self,
        code: str,
        score: float,
        source: str,
        evidence: dict[str, Any],
    ) -> CandidateCode:
        concept = self.kb.icd[code]
        return CandidateCode(
            code=code,
            name=concept.canonical_name,
            score=score,
            source=source,
            evidence=evidence,
            metadata={
                "parent_code": concept.parent_code,
                "chapter": concept.chapter,
                "description": concept.description,
            },
        )

    def _rx_candidate(
        self,
        code: str,
        score: float,
        source: str,
        evidence: dict[str, Any],
    ) -> CandidateCode:
        concept = self.kb.rxnorm[code]
        return CandidateCode(
            code=code,
            name=concept.name,
            score=score,
            source=source,
            evidence=evidence,
            metadata={
                "tty": concept.tty,
                "ingredient": concept.ingredient,
                "brand": concept.brand,
                "strength": concept.strength,
                "dose_form": concept.dose_form,
                "route": concept.route,
            },
        )

    @staticmethod
    def _upsert(scored: dict[str, CandidateCode], candidate: CandidateCode) -> None:
        existing = scored.get(candidate.code)
        if existing is None or candidate.score > existing.score:
            scored[candidate.code] = candidate


def _norm_variants(text: str) -> list[str]:
    return [
        normalize_for_match(text, fold_diacritics=False),
        normalize_for_match(text, fold_diacritics=True),
    ]


def _best_alias_score(text: str, aliases: list[str]) -> tuple[float, dict[str, Any]]:
    best = 0.0
    best_alias = ""
    mention_norm = normalize_for_match(text, fold_diacritics=True)
    mention_tokens = token_set(text)
    for alias in aliases:
        alias_norm = normalize_for_match(alias, fold_diacritics=True)
        if not alias_norm:
            continue
        if alias_norm == mention_norm:
            score = 1.0
        elif alias_norm in mention_norm or mention_norm in alias_norm:
            score = 0.86
        else:
            if fuzz is not None:
                score = fuzz.token_set_ratio(mention_norm, alias_norm) / 100.0
            else:
                score = SequenceMatcher(None, mention_norm, alias_norm).ratio()
            alias_tokens = token_set(alias)
            if mention_tokens and alias_tokens:
                score = max(score, len(mention_tokens & alias_tokens) / len(mention_tokens | alias_tokens))
        if score > best:
            best = score
            best_alias = alias
    return best, {"best_alias": best_alias, "lexical_score": best}


def _rx_structure_score(text: str, concept: RxNormConcept) -> float:
    mention_norm = normalize_for_match(text, fold_diacritics=True)
    score = 0.0
    for field_name, weight in (
        ("ingredient", 0.18),
        ("brand", 0.12),
        ("strength", 0.22),
        ("dose_form", 0.08),
    ):
        value = getattr(concept, field_name)
        if value and normalize_for_match(value, fold_diacritics=True) in mention_norm:
            score += weight
    return score


def _top_candidates(candidates: list[CandidateCode] | Any, top_k: int) -> list[CandidateCode]:
    unique = {candidate.code: candidate for candidate in candidates}
    return sorted(unique.values(), key=lambda item: (-item.score, item.code))[: max(0, top_k)]

