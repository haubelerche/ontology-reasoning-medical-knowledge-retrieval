"""Deterministic baseline candidate mapping."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
from typing import Any

from medical_kb_reasoning.constants import ENTITY_DIAGNOSIS, ENTITY_DRUG
from medical_kb_reasoning.normalization.kb import KnowledgeBase, RxNormConcept
from medical_kb_reasoning.normalization.lexical import CodeSystem, IndexHit, LexicalIndexSearcher
from medical_kb_reasoning.normalization.medications import (
    MedicationMention,
    parse_medication_mention,
    public_spec_code,
)
from medical_kb_reasoning.schemas import CandidateCode, Entity
from medical_kb_reasoning.modeling import TransformerCandidateReranker
from medical_kb_reasoning.utils.text import normalize_for_match, token_set

try:
    from rapidfuzz import fuzz
except ImportError:  # pragma: no cover - exercised only when dependency is absent.
    fuzz = None


CURATED_ICD_PATTERNS: tuple[tuple[str, str], ...] = (
    ("rung nhi kich phat", "I48.0"),
    ("rung nhi", "I48.9"),
    ("beo phi", "E66.9"),
    ("ung thu bieu mo tuyen dai trang", "C18.9"),
    ("ung thu dai trang", "C18.9"),
    ("u ac cua dai trang", "C18.9"),
    ("u ac truc trang", "C20"),
    ("ung thu truc trang", "C20"),
    ("tang san tuyen tien liet", "N40"),
    ("bach cau dong tuy man", "C92.1"),
    ("benh dong mach vanh", "I25.1"),
    ("benh tim mach do xo vua dong mach", "I25.1"),
    ("viem mo te bao", "L03.9"),
    ("herpes simplex", "B00.9"),
    ("thuy dau zona", "B02.9"),
    ("xuat huyet noi so", "I62.9"),
    ("xuat huyet duoi nhen", "I60.9"),
    ("viem tuy", "K85.9"),
    ("viem tui mat cap", "K81.0"),
    ("viem tui mat", "K81.9"),
    ("tang cholesterol mau", "E78.0"),
    ("ngung tho khi ngu", "G47.3"),
    ("dai thao duong", "E11.9"),
    ("su dung thuoc la", "Z72.0"),
    ("nang mang nhen", "G93.0"),
    ("cuong can giap nguyen phat", "E21.0"),
    ("tang calci mau", "E83.52"),
    ("con dau that nguc on dinh", "I20.9"),
    ("benh gut", "M10.9"),
    ("sacoit", "D86.9"),
    ("benh phoi ke", "J84.9"),
    ("suy giam mien dich", "D84.9"),
    ("benh phoi tac nghen man tinh", "J44.9"),
    ("viem khop nhiem trung", "M00.9"),
    ("boc tach dong mach chu", "I71.0"),
    ("tach thanh dong mach chu", "I71.0"),
    ("nhoi mau co tim", "I21.9"),
    ("tang huyet ap", "I10"),
    ("ang huyet ap", "I10"),
    ("tu mau duoi mang cung", "I62.0"),
    ("xuat huyet duoi mang cung", "I62.0"),
    ("phinh dong mach chu", "I71.9"),
    ("nhiem khuan huyet", "A41.9"),
    ("hep ong song", "M48.0"),
    ("benh than da nang", "Q61.3"),
    ("suy than cap", "N17.9"),
    ("suy than", "N19"),
    ("soi ong dan mat", "K80.5"),
    ("soi doan cuoi ong mat chu", "K80.5"),
    ("hoi chung ruot kich thich", "K58.9"),
    ("viem thuc quan", "K20.9"),
    ("loet ta trang", "K26.9"),
    ("hep van dong mach chu", "I35.0"),
    ("ung thu bieu mo te bao mat", "C22.1"),
    ("ung thu duong mat", "C24.9"),
    ("ung thu bieu mo te bao than", "C64.9"),
    ("rung cuong nhi", "I48.9"),
    ("benh graves", "E05.0"),
    ("hep dong mach canh", "I65.2"),
    ("thoat vi canh thuc quan", "K44.9"),
    ("thoat vi hoanh", "K44.9"),
    ("viem be than", "N12"),
    ("u ac cua dau tuy", "C25.0"),
    ("ap xe", "L02.9"),
    ("chen ep tim", "I31.4"),
    ("not tuyen giap", "E04.1"),
    ("u ac cua tuyen tien liet", "C61"),
    ("ho van hai la", "I34.0"),
    ("benh mach mau ngoai bien", "I73.9"),
    ("benh ly than kinh ngoai bien", "G62.9"),
    ("viem than kinh ngoai bien", "G62.9"),
    ("thuyen tac phoi", "I26.9"),
    ("viem gan virus c", "B19.2"),
    ("tang ap dong mach phoi", "I27.2"),
    ("u lympho khong hodgkin", "C85.9"),
    ("u co tron tu cung", "D25.9"),
    ("viem noi tam mac", "I38"),
    ("nhiem trung duong tiet nieu", "N39.0"),
    ("dai trang gian", "K59.3"),
    ("tran dich mang phoi", "J90"),
    ("bang quang than kinh", "N31.9"),
    ("liet hai chi duoi", "G82.2"),
    ("loet ti de", "L89.9"),
    ("nhip cham xoang", "R00.1"),
    ("da u tuy xuong", "C90.0"),
    ("benh than man", "N18.9"),
    ("xo gan do ruou", "K70.3"),
    ("xo gan mat bu", "K72.9"),
    ("tang lipid mau", "E78.5"),
    ("hep dong mach than", "I70.1"),
    ("ngat xiu do phan ung than kinh mach mau", "R55"),
    ("ngoai tam thu nhi", "I49.1"),
    ("ngoai tam thu that", "I49.3"),
    ("xep phoi", "J98.1"),
    ("viem phoi benh vien", "J18.9"),
    ("thuyen tac tinh mach sau", "I82.4"),
    ("ung thu phoi khong te bao nho", "C34.9"),
    ("ha kali mau", "E87.6"),
    ("nhiem trung duong ho hap tren cap", "J06.9"),
    ("bloc nhi that", "I44.2"),
    ("suy giam nhan thuc", "R41.8"),
    ("thieu mau co tim", "I25.9"),
    ("viem da day ruot do virus", "K52.9"),
    ("trao nguoc da day", "K21.9"),
    ("loet thuc quan", "K22.1"),
    ("ung thu vu di can", "C50.9"),
    ("tang men gan", "R74.8"),
    ("tang bilirubin mau", "E80.6"),
    ("tac mach huyet khoi tinh mach chu duoi", "I82.2"),
    ("gay co xuong dui", "S72.0"),
    ("u tuyen", "D36.9"),
    ("khoi u truc trang", "C20"),
    ("nhoi mau cu", "I63.9"),
    ("hoi chung khang enzym", "D89.89"),
    ("khoi mau tu duoi mang cung", "I62.0"),
    ("bam dap nhu mo", "S06.3"),
    ("tu mau ngoai mang cung", "S06.4"),
    ("ung thu vu trai", "C50.9"),
    ("ro dong tinh mach", "I77.0"),
    ("suy tim khong dac hieu", "I50.9"),
    ("benh ly than do bk", "B33.8"),
    ("viem phoi thuy", "J18.9"),
    ("roi loan can bang kiem toan", "E87.4"),
    ("thay doi thoai hoa", "M17.9"),
    ("ung thu bieu mo tuyen giat nhu", "C73"),
    ("ung thu bieu mo tuyen", "C80.1"),
    ("hoi chung nghien ruou", "F10.2"),
    ("benh ly chat trang", "R90.82"),
    ("gian duong dan mat", "K83.8"),
    ("hoi chung mach vanh cap", "I24.9"),
    ("nhiem trung duong tiet nieu", "N39.0"),
    ("ung thu di can", "C79.9"),
    ("ton thuong o tieu xuong", "M89.5"),
    ("roi loan lo au", "F41.9"),
)
CURATED_RX_PATTERNS: tuple[tuple[str, str], ...] = (
    ("natriclori", "9863"),
    ("vicodin", "214182"),
    ("levafloxacin", "82122"),
    ("torsemide", "38413"),
    ("insulin glargine", "274783"),
    ("isosorbide", "6057"),
    ("rosuvastatin", "301542"),
    ("carvedilol", "20352"),
    ("mucinex d", "214599"),
    ("combivent", "151539"),
    ("nitroglycerin", "4917"),
    ("lovenox", "67108"),
    ("heparin", "5224"),
    ("taxol", "56946"),
    ("cefepim", "20481"),
    ("yeu to ix", "4249"),
    ("albuterol va ipratropium", "214199"),
    ("albuterol ipratropium", "214199"),
    ("ns 0.9", "9863"),
    ("albuterol", "435"),
    ("z pack", "18631"),
    ("nac", "197"),
    ("klonopin", "2598"),
    ("clonidine", "2599"),
)


@dataclass(frozen=True)
class CandidateDecision:
    baseline: tuple[str, ...]
    proposed: tuple[str, ...]
    selected: tuple[str, ...]
    source: str
    matched_alias: str = ""
    tty: str = ""
    modifier_conflicts: tuple[str, ...] = ()
    override_reason: str = ""


class BaselineMapper:
    def __init__(
        self,
        kb: KnowledgeBase,
        config: dict[str, Any],
        searcher: LexicalIndexSearcher | None = None,
    ):
        self.kb = kb
        self.config = config
        self.searcher = searcher or LexicalIndexSearcher.from_config(config)
        self.retrieval_k = int(config.get("normalization", {}).get("lexical_retrieval_k", 25))
        self.curated_icd_patterns, self.curated_rx_patterns = _load_curated_patterns(config)
        self.cross_encoder = TransformerCandidateReranker(config)
        self.audit_counts: Counter[str] = Counter()

    def map_entities(
        self,
        entities: list[Entity],
        *,
        candidate_policy: str | None = None,
    ) -> None:
        policy = candidate_policy or str(
            self.config.get("normalization", {}).get("candidate_policy", "default")
        )
        if policy not in {
            "default",
            "preserve",
            "repair",
            "contradiction_repair",
            "safe_recompute",
        }:
            raise ValueError(f"Unsupported candidate policy: {policy}")
        for entity in entities:
            supplied_baseline = list(entity.candidates)
            if policy == "preserve":
                if entity.type not in {ENTITY_DIAGNOSIS, ENTITY_DRUG}:
                    entity.candidates = []
                self._record_decision(
                    entity,
                    supplied_baseline,
                    supplied_baseline,
                    "policy_preserve",
                )
                continue
            if policy == "repair":
                self._repair_entity_candidates(entity, supplied_baseline)
                continue
            if policy == "contradiction_repair":
                self._repair_entity_candidates(
                    entity,
                    supplied_baseline,
                    populate_empty=False,
                )
                continue
            if policy == "safe_recompute":
                self._map_entity_safely(entity, supplied_baseline)
                continue
            if entity.type == ENTITY_DIAGNOSIS:
                proposed = self.map_icd(entity)
                entity.candidates = supplied_baseline or proposed
                reason = "supplied_baseline" if supplied_baseline else "computed_baseline"
                self._record_decision(entity, supplied_baseline, proposed, reason)
            elif entity.type == ENTITY_DRUG:
                baseline = supplied_baseline or self._map_rxnorm_baseline(entity)
                baseline_verified = bool(
                    baseline and self._rx_baseline_is_verified(entity, baseline)
                )
                verified = [] if baseline_verified else self._map_rxnorm_verified(entity)
                if baseline_verified:
                    entity.candidates = baseline
                    reason = (
                        "verified_supplied_baseline"
                        if supplied_baseline
                        else "verified_computed_baseline"
                    )
                elif verified:
                    entity.candidates = verified
                    reason = str(verified[0].evidence.get("override_reason", "verified_rxnorm"))
                else:
                    entity.candidates = baseline
                    reason = "supplied_baseline" if supplied_baseline else "computed_baseline"
                self._record_decision(entity, baseline, verified, reason)
            else:
                entity.candidates = []

    def _repair_entity_candidates(
        self,
        entity: Entity,
        supplied_baseline: list[CandidateCode],
        *,
        populate_empty: bool = True,
    ) -> None:
        """Replace only candidates contradicted by explicit mention semantics."""

        if entity.type == ENTITY_DIAGNOSIS:
            if not supplied_baseline and not populate_empty:
                entity.candidates = []
                self._record_decision(
                    entity,
                    supplied_baseline,
                    [],
                    "contradiction_repair_preserved_empty_icd",
                )
                return
            if supplied_baseline and all(
                _icd_semantically_compatible(entity.text, candidate.code)
                for candidate in supplied_baseline
            ):
                entity.candidates = supplied_baseline
                self._record_decision(
                    entity, supplied_baseline, supplied_baseline, "repair_preserved_icd"
                )
                return
            proposed = self._map_icd_safe(entity)
            entity.candidates = proposed or supplied_baseline
            self._record_decision(
                entity,
                supplied_baseline,
                proposed,
                "repair_incompatible_icd" if proposed else "repair_no_safe_icd",
            )
            return
        if entity.type == ENTITY_DRUG:
            # The scored baseline already has very high RxNorm coverage.  In
            # repair mode, never replace a non-empty drug candidate set; only
            # populate candidates for entities newly retyped as medications.
            if supplied_baseline:
                entity.candidates = supplied_baseline
                self._record_decision(
                    entity, supplied_baseline, supplied_baseline, "repair_preserved_rxnorm"
                )
                return
            if not populate_empty:
                entity.candidates = []
                self._record_decision(
                    entity,
                    supplied_baseline,
                    [],
                    "contradiction_repair_preserved_empty_rxnorm",
                )
                return
            verified = self._map_rxnorm_verified(entity)
            entity.candidates = verified or supplied_baseline
            self._record_decision(
                entity,
                supplied_baseline,
                verified,
                "repair_verified_rxnorm" if verified else "repair_no_safe_rxnorm",
            )
            return
        entity.candidates = []

    def _map_entity_safely(
        self,
        entity: Entity,
        supplied_baseline: list[CandidateCode],
    ) -> None:
        if entity.type == ENTITY_DIAGNOSIS:
            proposed = self._map_icd_safe(entity)
            entity.candidates = proposed
            self._record_decision(
                entity,
                supplied_baseline,
                proposed,
                "safe_recompute_icd",
            )
            return
        if entity.type == ENTITY_DRUG:
            if supplied_baseline and self._rx_baseline_is_verified(entity, supplied_baseline):
                entity.candidates = supplied_baseline
                self._record_decision(
                    entity,
                    supplied_baseline,
                    supplied_baseline,
                    "safe_verified_supplied_rxnorm",
                )
                return
            verified = self._map_rxnorm_verified(entity)
            entity.candidates = verified
            self._record_decision(
                entity,
                supplied_baseline,
                verified,
                "safe_verified_rxnorm" if verified else "safe_empty_rxnorm",
            )
            return
        entity.candidates = []

    def _map_icd_safe(self, entity: Entity) -> list[CandidateCode]:
        candidates = self.map_icd(entity)
        safe: list[CandidateCode] = []
        for candidate in candidates:
            if not _icd_semantically_compatible(entity.text, candidate.code):
                continue
            if candidate.source == "curated_vi_clinical" and not _curated_icd_covers_mention(
                entity.text,
                candidate.code,
                self.curated_icd_patterns,
            ):
                continue
            if candidate.source == "fts5_bm25":
                lexical_score = float(candidate.evidence.get("lexical_score", 0.0))
                matched_alias = str(candidate.evidence.get("matched_alias", ""))
                if lexical_score < 0.92 or not _normalized_full_match(
                    entity.text,
                    matched_alias,
                ):
                    continue
            safe.append(candidate)
        normalization = self.config.get("normalization", {})
        return _select_dynamic_icd_candidates(
            safe,
            max_k=int(normalization.get("icd_dynamic_max_k", 2)),
            ambiguity_margin=float(normalization.get("icd_dynamic_margin", 0.01)),
        )

    def _record_decision(
        self,
        entity: Entity,
        baseline: list[CandidateCode],
        proposed: list[CandidateCode],
        reason: str,
    ) -> None:
        selected = tuple(item.code for item in entity.candidates)
        decision = CandidateDecision(
            baseline=tuple(item.code for item in baseline),
            proposed=tuple(item.code for item in proposed),
            selected=selected,
            source=entity.candidates[0].source if entity.candidates else "",
            matched_alias=(
                str(entity.candidates[0].evidence.get("matched_alias", ""))
                if entity.candidates
                else ""
            ),
            tty=(str(entity.candidates[0].metadata.get("tty", "")) if entity.candidates else ""),
            override_reason=reason,
        )
        entity.evidence["candidate_decision"] = decision
        transition = "override" if decision.proposed and decision.selected != decision.baseline else "fallback"
        self.audit_counts[f"{transition}/{reason}"] += 1

    def map_icd(self, entity: Entity) -> list[CandidateCode]:
        top_k = int(self.config.get("normalization", {}).get("icd_top_k", 3))
        if self.cross_encoder.enabled:
            top_k = max(top_k, self.cross_encoder.retrieval_pool)
        scored: dict[str, CandidateCode] = {}
        queries = _entity_queries(entity)
        exact_codes: set[str] = set()
        direct_exact_codes: set[str] = set()

        for query_index, query in enumerate(queries):
            for alias_norm in _norm_variants(query):
                for code in self.kb.icd_alias_to_codes.get(alias_norm, set()):
                    exact_codes.add(code)
                    if query_index == 0:
                        direct_exact_codes.add(code)
                    specificity = 1.0 if "." in code else 0.995
                    score = specificity if query_index == 0 else min(0.92, specificity)
                    self._upsert(
                        scored,
                        self._icd_candidate(
                            code,
                            score,
                            "exact_alias",
                            {
                                "exact": True,
                                "direct_mention": query_index == 0,
                                "query": query,
                                "specificity": specificity,
                            },
                        ),
                    )
        curated_code = _curated_icd_code(entity.text, self.kb, self.curated_icd_patterns)
        if not direct_exact_codes and curated_code:
            return [
                self._icd_candidate(
                    curated_code,
                    1.0,
                    "curated_vi_clinical",
                    {"exact": True},
                )
            ]

        hits: list[IndexHit] = []
        for query_index, query in enumerate(queries):
            query_hits = self._retrieve("ICD10", query)
            hits.extend(query_hits)
            for hit in query_hits:
                if hit.concept_id not in self.kb.icd:
                    continue
                lexical_score, evidence = _best_alias_score(query, [hit.alias])
                score = _retrieval_score(hit, lexical_score) - 0.08 * query_index
                evidence.update(_hit_evidence(hit))
                evidence["query"] = query
                self._upsert(
                    scored,
                    self._icd_candidate(hit.concept_id, score, "fts5_bm25", evidence),
                )

        challenge_exact_codes = {
            hit.concept_id
            for hit in hits
            if hit.source.startswith("challenge_spec")
            and normalize_for_match(hit.alias, fold_diacritics=True)
            == normalize_for_match(entity.text, fold_diacritics=True)
            and hit.concept_id in exact_codes
        }
        output_k = len(challenge_exact_codes) if len(challenge_exact_codes) > 1 else top_k
        selected = _top_candidates(scored.values(), max(output_k, top_k))
        return self.cross_encoder.rerank(entity, selected)

    def map_rxnorm(self, entity: Entity) -> list[CandidateCode]:
        verified = self._map_rxnorm_verified(entity)
        return verified or self._map_rxnorm_baseline(entity)

    def _map_rxnorm_baseline(self, entity: Entity) -> list[CandidateCode]:
        exact_top_k = int(self.config.get("normalization", {}).get("rxnorm_exact_top_k", 1))
        ambiguous_top_k = int(self.config.get("normalization", {}).get("rxnorm_ambiguous_top_k", 3))
        scored: dict[str, CandidateCode] = {}
        curated_code = _curated_rx_code(entity.text, self.kb, self.curated_rx_patterns)
        if curated_code:
            return [
                self._rx_candidate(
                    curated_code,
                    1.0,
                    "curated_clinical_alias",
                    {"exact": True},
                )
            ]
        exact_codes: set[str] = set()
        direct_exact_codes: set[str] = set()
        mention = parse_medication_mention(entity.text)
        public_code = public_spec_code(mention)
        if public_code and public_code in self.kb.rxnorm:
            return [
                self._rx_candidate(
                    public_code,
                    1.0,
                    "public_spec",
                    {"exact": True, "structured": mention.structured},
                )
            ]
        queries = mention.queries()
        queries.extend(query for query in _entity_queries(entity) if query not in queries)
        for query_index, query in enumerate(queries):
            for alias_norm in _norm_variants(query):
                matched = self.kb.rxnorm_alias_to_codes.get(alias_norm, set())
                exact_codes.update(matched)
                if query_index == 0:
                    direct_exact_codes.update(matched)
        for code in _rank_exact_rx_codes(mention, exact_codes, self.kb)[: self.retrieval_k]:
            concept = self.kb.rxnorm[code]
            structure_score = _rx_structure_score(mention, concept)
            score = (
                1.0
                if code in direct_exact_codes
                else min(0.95, 0.78 + min(0.17, structure_score))
            )
            self._upsert(
                scored,
                self._rx_candidate(
                    code,
                    score,
                    "exact_alias",
                    {"exact": True, "structure_score": structure_score},
                ),
            )

        for query_index, query in enumerate(queries):
            for hit in self._retrieve("RXNORM", query):
                if hit.concept_id not in self.kb.rxnorm:
                    continue
                concept = self.kb.rxnorm[hit.concept_id]
                lexical_score, evidence = _best_alias_score(query, [hit.alias])
                structure_score = _rx_structure_score(mention, concept)
                score = _retrieval_score(hit, lexical_score) + structure_score - 0.03 * query_index
                evidence.update(_hit_evidence(hit))
                evidence["structure_score"] = structure_score
                self._upsert(
                    scored,
                    self._rx_candidate(hit.concept_id, score, "fts5_bm25", evidence),
                )

        output_k = exact_top_k if exact_codes or mention.structured else ambiguous_top_k
        selected = _top_candidates(
            scored.values(),
            max(output_k, self.cross_encoder.retrieval_pool)
            if self.cross_encoder.enabled
            else output_k,
        )
        return self.cross_encoder.rerank(entity, selected)

    def _map_rxnorm_verified(self, entity: Entity) -> list[CandidateCode]:
        mention = parse_medication_mention(entity.text)
        public_code = public_spec_code(mention)
        if public_code and public_code in self.kb.rxnorm:
            return [
                self._rx_candidate(
                    public_code,
                    1.0,
                    "public_spec",
                    {"override_reason": "public_spec", "exact": True},
                )
            ]

        name_norm = normalize_for_match(mention.name, fold_diacritics=True)
        if not name_norm:
            return []
        queries = _verified_medication_queries(mention)
        hits: dict[str, tuple[IndexHit, str]] = {}
        for query in queries:
            for hit in self._retrieve("RXNORM", query):
                if hit.concept_id not in self.kb.rxnorm:
                    continue
                if hit.source != "official_normalized_name":
                    continue
                current = hits.get(hit.concept_id)
                if current is None or hit.priority > current[0].priority:
                    hits[hit.concept_id] = (hit, query)

        ranked: list[tuple[tuple[int, int, int, int, str], IndexHit, str, str]] = []
        for hit, query in hits.values():
            concept = self.kb.rxnorm[hit.concept_id]
            verification = _verify_rx_concept(mention, concept, query, hit.alias)
            if verification is None:
                continue
            reason, exact_name, identity_match, structure_match = verification
            tty = (concept.tty or "").upper()
            if mention.structured:
                tty_rank = 0 if tty == "SCD" else 1 if tty == "SBD" else 2
            else:
                tty_rank = 0 if tty in {"IN", "PIN", "MIN", "BN"} else 2
            key = (-exact_name, -identity_match, -structure_match, tty_rank, concept.rxcui)
            ranked.append((key, hit, query, reason))

        if not ranked:
            identity_fallbacks: list[tuple[int, str, IndexHit, str]] = []
            for hit, query in hits.values():
                concept = self.kb.rxnorm[hit.concept_id]
                concept_name = normalize_for_match(concept.name, fold_diacritics=True)
                tty = (concept.tty or "").upper()
                if concept_name != name_norm or tty not in {"IN", "PIN", "MIN", "BN"}:
                    continue
                tty_rank = 0 if tty in {"IN", "PIN", "MIN"} else 1
                identity_fallbacks.append((tty_rank, concept.rxcui, hit, query))
            if not identity_fallbacks:
                return []
            _, _, hit, query = min(identity_fallbacks, key=lambda item: (item[0], item[1]))
            return [
                self._rx_candidate(
                    hit.concept_id,
                    0.98,
                    "verified_rxnorm",
                    {
                        "override_reason": "canonical_identity_fallback",
                        "matched_alias": hit.alias,
                        "query": query,
                        "alias_source": hit.source,
                        "exact": True,
                    },
                )
            ]
        _, hit, query, reason = min(ranked, key=lambda item: item[0])
        concept = self.kb.rxnorm[hit.concept_id]
        return [
            self._rx_candidate(
                hit.concept_id,
                1.0,
                "verified_rxnorm",
                {
                    "override_reason": reason,
                    "matched_alias": hit.alias,
                    "query": query,
                    "alias_source": hit.source,
                    "exact": True,
                },
            )
        ]

    def _rx_baseline_is_verified(
        self,
        entity: Entity,
        baseline: list[CandidateCode],
    ) -> bool:
        if len(baseline) != 1 or baseline[0].code not in self.kb.rxnorm:
            return False
        mention = parse_medication_mention(entity.text)
        concept = self.kb.rxnorm[baseline[0].code]
        if not mention.structured:
            mention_name = normalize_for_match(mention.name, fold_diacritics=True)
            concept_name = normalize_for_match(concept.name, fold_diacritics=True)
            return concept_name == mention_name and (concept.tty or "").upper() in {
                "IN",
                "PIN",
                "MIN",
                "BN",
            }
        return _verify_rx_concept(mention, concept, concept.name, concept.name) is not None

    def _retrieve(self, system: CodeSystem, query: str) -> list[IndexHit]:
        if self.searcher is None or not self.config.get("normalization", {}).get("use_bm25", True):
            return []
        return self.searcher.search(system, query, self.retrieval_k)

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


def _curated_icd_code(
    text: str,
    kb: KnowledgeBase,
    patterns: tuple[tuple[str, str], ...],
) -> str | None:
    normalized = normalize_for_match(text, fold_diacritics=True)
    matches: list[tuple[int, str, str]] = []
    for phrase, code in patterns:
        if not _phrase_boundary_match(normalized, phrase):
            continue
        if code in kb.icd:
            matches.append((len(phrase.split()), phrase, code))
            continue
        parent = code.split(".", 1)[0]
        if parent in kb.icd:
            matches.append((len(phrase.split()), phrase, parent))
    if not matches:
        return None
    return max(matches, key=lambda item: (item[0], item[1], item[2]))[2]


def _curated_icd_covers_mention(
    text: str,
    code: str,
    patterns: tuple[tuple[str, str], ...],
) -> bool:
    return any(
        pattern_code == code and _normalized_full_match(text, phrase)
        for phrase, pattern_code in patterns
    )


def _normalized_full_match(text: str, alias: str) -> bool:
    mention = normalize_for_match(text, fold_diacritics=True).strip(" :*.-,()")
    candidate = normalize_for_match(alias, fold_diacritics=True).strip(" :*.-,()")
    if not mention or not candidate:
        return False
    if mention == candidate:
        return True
    removable_prefixes = ("benh ", "benh ly ", "hoi chung ")
    mention_variants = {mention}
    for prefix in removable_prefixes:
        if mention.startswith(prefix):
            mention_variants.add(mention[len(prefix) :])
    removable_suffixes = (
        " khong dac hieu",
        " khong xac dinh",
        " man tinh",
        " cap tinh",
    )
    mention_variants.update(
        value[: -len(suffix)]
        for value in tuple(mention_variants)
        for suffix in removable_suffixes
        if value.endswith(suffix)
    )
    return candidate in mention_variants


def _icd_semantically_compatible(text: str, code: str) -> bool:
    normalized = normalize_for_match(text, fold_diacritics=True)
    if re.search(
        r"(?:dai thao duong|tieu duong)\s+(?:type|loai|tip|tuyp)\s*1\b",
        normalized,
    ):
        return code.startswith("E10")
    if re.search(
        r"(?:dai thao duong|tieu duong)\s+(?:type|loai|tip|tuyp)\s*2\b",
        normalized,
    ):
        return code.startswith("E11")
    if "viem tuy xuong" in normalized:
        return code.startswith("M86")
    if "tang calci mau" in normalized:
        return code.startswith("E83.5")
    if (
        "u lympho" in normalized
        and "te bao b" in normalized
        and "lon" in normalized
        and "lan toa" in normalized
    ):
        return code.startswith("C83.3")
    if "xo vua dong mach" in normalized and not any(
        value in normalized for value in ("dong mach vanh", "tim mach", "mach vanh")
    ):
        return code.startswith("I70")
    return True


def _curated_rx_code(
    text: str,
    kb: KnowledgeBase,
    patterns: tuple[tuple[str, str], ...],
) -> str | None:
    normalized = normalize_for_match(text, fold_diacritics=True)
    for phrase, code in patterns:
        if _phrase_boundary_match(normalized, phrase) and code in kb.rxnorm:
            return code
    return None


def _load_curated_patterns(
    config: dict[str, Any],
) -> tuple[tuple[tuple[str, str], ...], tuple[tuple[str, str], ...]]:
    configured = config.get("paths", {}).get("clinical_aliases")
    if not configured:
        return CURATED_ICD_PATTERNS, CURATED_RX_PATTERNS
    path = Path(str(configured))
    if not path.is_file():
        raise FileNotFoundError(f"Curated clinical alias resource is missing: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("version") != "clinical_aliases_v1" or not isinstance(
        payload.get("aliases"), list
    ):
        raise ValueError(f"Invalid curated clinical alias resource: {path}")
    icd: list[tuple[str, str]] = []
    rxnorm: list[tuple[str, str]] = []
    for index, item in enumerate(payload["aliases"]):
        if not isinstance(item, dict):
            raise ValueError(f"Invalid alias row {index} in {path}")
        system = str(item.get("system", ""))
        alias = normalize_for_match(str(item.get("alias", "")), fold_diacritics=True)
        code = str(item.get("code", ""))
        source = str(item.get("source", ""))
        match_mode = str(item.get("match", ""))
        if not alias or not code or not source or match_mode != "phrase_boundary":
            raise ValueError(f"Invalid alias row {index} in {path}: {item}")
        if system == "ICD10":
            icd.append((alias, code))
        elif system == "RXNORM":
            rxnorm.append((alias, code))
        else:
            raise ValueError(f"Invalid alias system at row {index} in {path}: {system}")
    return tuple(icd), tuple(rxnorm)


def _phrase_boundary_match(normalized_text: str, normalized_phrase: str) -> bool:
    return re.search(
        rf"(?<!\w){re.escape(normalized_phrase)}(?!\w)",
        normalized_text,
        flags=re.UNICODE,
    ) is not None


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


def _verified_medication_queries(mention: MedicationMention) -> list[str]:
    values = [mention.name]
    if mention.name and mention.lower_strength:
        values.insert(0, f"{mention.name} {mention.lower_strength}")
    if mention.name and mention.strength:
        spaced_strength = re.sub(r"(?<=\d)(?=[A-Za-z])", " ", mention.strength)
        values.insert(0, f"{mention.name} {spaced_strength}")
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        normalized = normalize_for_match(value, fold_diacritics=True)
        if normalized and normalized not in seen:
            result.append(value)
            seen.add(normalized)
    return result


def _verify_rx_concept(
    mention: MedicationMention,
    concept: RxNormConcept,
    query: str,
    alias: str,
) -> tuple[str, int, int, int] | None:
    name_norm = normalize_for_match(mention.name, fold_diacritics=True)
    concept_name_norm = normalize_for_match(concept.name, fold_diacritics=True)
    alias_norm = normalize_for_match(alias, fold_diacritics=True)
    tty = (concept.tty or "").upper()
    exact_name = int(concept_name_norm == name_norm or alias_norm == name_norm)

    if not mention.structured:
        if concept_name_norm != name_norm or tty not in {"IN", "PIN", "MIN", "BN"}:
            return None
        return "canonical_bare_name", 1, 1, 0

    identity_values = [
        normalize_for_match(value or "", fold_diacritics=True)
        for value in (concept.ingredient, concept.brand)
        if value
    ]
    brand_norm = normalize_for_match(concept.brand or "", fold_diacritics=True)
    brand_parts = {
        part.strip()
        for part in re.split(r"[/+]", brand_norm)
        if part.strip()
    }
    brand_match = any(part == name_norm for part in brand_parts)
    identity_match = int(
        brand_match
        or any(
            value == name_norm
            or value in name_norm
            or name_norm in value
            for value in identity_values
        )
    )
    if not identity_match:
        return None

    ingredient_parts = {
        normalize_for_match(part, fold_diacritics=True)
        for part in re.split(r"[/+]", concept.ingredient or "")
        if part.strip()
    }
    if not brand_match and ingredient_parts and any(
        part not in name_norm and name_norm not in part for part in ingredient_parts
    ):
        return None

    mention_strengths = _strength_values(mention.lower_strength or mention.strength or "")
    concept_strengths = _strength_values(concept.strength or concept.name)
    if mention_strengths and not mention_strengths.issubset(concept_strengths):
        return None
    structure_match = int(bool(mention_strengths and concept_strengths))
    if not structure_match:
        return None

    query_norm = normalize_for_match(query, fold_diacritics=True)
    if query_norm not in alias_norm and alias_norm not in query_norm:
        return None
    if tty not in {"SCD", "SBD"}:
        return None
    if _route_conflict(mention, concept):
        return None
    if _dose_form_or_release_conflict(mention, concept):
        return None
    return "canonical_structured_match", exact_name, identity_match, structure_match


def _strength_values(text: str) -> set[tuple[float, str]]:
    values: set[tuple[float, str]] = set()
    for match in re.finditer(
        r"(\d+(?:[,.]\d+)?)\s*(mg/ml|mcg/ml|mg|mcg|g|ml|iu|%)\b",
        text,
        flags=re.IGNORECASE,
    ):
        value = float(match.group(1).replace(",", "."))
        unit = match.group(2).lower()
        if unit == "g":
            value *= 1000
            unit = "mg"
        values.add((value, unit))
    return values


def _route_conflict(mention: MedicationMention, concept: RxNormConcept) -> bool:
    sig = {value.lower() for value in mention.sig}
    route = normalize_for_match(concept.route or "", fold_diacritics=True)
    if "iv" in sig:
        return bool(route and "intraven" not in route and route != "iv")
    if "po" in sig or "oral" in sig:
        return bool(route and "oral" not in route and route != "po")
    return False


def _dose_form_or_release_conflict(
    mention: MedicationMention,
    concept: RxNormConcept,
) -> bool:
    mention_norm = normalize_for_match(mention.raw, fold_diacritics=True)
    concept_norm = normalize_for_match(
        " ".join(filter(None, (concept.name, concept.dose_form or ""))),
        fold_diacritics=True,
    )
    explicit_forms = (
        (("vien nang", "capsule"), ("capsule",)),
        (("vien nen", "tablet"), ("tablet",)),
        (("hon dich", "suspension"), ("suspension",)),
        (("dung dich", "solution"), ("solution",)),
    )
    for mention_terms, concept_terms in explicit_forms:
        if any(term in mention_norm for term in mention_terms) and not any(
            term in concept_norm for term in concept_terms
        ):
            return True
    mention_extended = bool(
        re.search(r"(?<!\w)(?:xl|xr|er)(?!\w)|extended release|phong thich keo dai", mention_norm)
    )
    concept_extended = "extended release" in concept_norm
    if mention_extended != concept_extended and (mention_extended or concept_extended):
        return True
    mention_delayed = "delayed release" in mention_norm or "giai phong cham" in mention_norm
    concept_delayed = "delayed release" in concept_norm
    return mention_delayed != concept_delayed and (mention_delayed or concept_delayed)


def _rx_structure_score(mention: MedicationMention, concept: RxNormConcept) -> float:
    mention_norm = normalize_for_match(
        " ".join(filter(None, (mention.raw, mention.name, mention.lower_strength or ""))),
        fold_diacritics=True,
    )
    mention_compact = mention_norm.replace(" ", "")
    score = 0.0
    for field_name, weight in (
        ("ingredient", 0.18),
        ("brand", 0.12),
        ("strength", 0.32),
        ("dose_form", 0.12),
    ):
        value = getattr(concept, field_name)
        value_norm = normalize_for_match(value or "", fold_diacritics=True)
        matches = bool(value_norm and value_norm in mention_norm)
        if field_name == "strength" and value_norm:
            matches = (
                value_norm.replace(" ", "") in mention_compact
                or _equivalent_strength(mention.lower_strength, value_norm)
            )
        if matches:
            score += weight
    tty = (concept.tty or "").upper()
    if mention.structured:
        if mention.has_brand_cue and tty == "SBD":
            score += 0.16
        elif not mention.has_brand_cue and tty == "SCD":
            score += 0.16
        elif tty in {"IN", "PIN", "MIN"}:
            score -= 0.12
    ingredient_norm = normalize_for_match(concept.ingredient or "", fold_diacritics=True)
    if "/" in ingredient_norm and not re.search(r"[/+]|\bva\b", mention_norm):
        score -= 0.18
    dose_form_norm = normalize_for_match(concept.dose_form or "", fold_diacritics=True)
    if mention.strength and "oral tablet" in dose_form_norm:
        score += 0.03
    concept_name_norm = normalize_for_match(concept.name, fold_diacritics=True)
    for modifier in (
        "effervescent",
        "chewable",
        "delayed release",
        "extended release",
        "rectal",
        "capsule",
        "powder",
        "suspension",
        "solution",
    ):
        if modifier in concept_name_norm and modifier not in mention_norm:
            score -= 0.06
    return score


def _equivalent_strength(mention_strength: str | None, concept_strength: str) -> bool:
    pattern = r"(\d+(?:[,.]\d+)?)\s*(mg|g)\b"
    mention_match = re.search(pattern, mention_strength or "", flags=re.IGNORECASE)
    concept_match = re.search(pattern, concept_strength, flags=re.IGNORECASE)
    if not mention_match or not concept_match:
        return False
    mention_value = float(mention_match.group(1).replace(",", "."))
    concept_value = float(concept_match.group(1).replace(",", "."))
    if mention_match.group(2).lower() == "g":
        mention_value *= 1000
    if concept_match.group(2).lower() == "g":
        concept_value *= 1000
    return abs(mention_value - concept_value) < 1e-9


def _retrieval_score(hit: IndexHit, lexical_score: float) -> float:
    priority_score = max(0.0, min(1.0, hit.priority / 100.0))
    return min(
        0.96,
        0.55 + 0.25 * lexical_score + 0.12 * hit.confidence + 0.04 * priority_score,
    )


def _hit_evidence(hit: IndexHit) -> dict[str, Any]:
    return {
        "matched_alias": hit.alias,
        "alias_source": hit.source,
        "alias_confidence": hit.confidence,
        "alias_priority": hit.priority,
        "bm25_rank": hit.bm25_rank,
    }


def _retrieval_queries(text: str, system: str) -> list[str]:
    queries = [text.strip()]
    if system == "RXNORM":
        cleaned = re.sub(
            r"\b\d+(?:[,.]\d+)?\s*(?:mg/ml|mg|mcg|g|ml|iu|%)\b",
            " ",
            text,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(
            r"\b(?:po|bid|tid|qid|qd|prn|uống|tiêm|truyền|dùng|sử\s+dụng)\b",
            " ",
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = " ".join(cleaned.split())
        if cleaned:
            queries.append(cleaned)
    result = []
    seen = set()
    for query in queries:
        normalized = normalize_for_match(query, fold_diacritics=False)
        if normalized and normalized not in seen:
            result.append(query)
            seen.add(normalized)
    return result


def _entity_queries(entity: Entity) -> list[str]:
    queries = [entity.text]
    for evidence in entity.evidence.get("candidates", []):
        if not isinstance(evidence, dict):
            continue
        query = str(evidence.get("normalization_query", "")).strip()
        if query:
            queries.append(query)
    result: list[str] = []
    seen: set[str] = set()
    for query in queries:
        normalized = normalize_for_match(query, fold_diacritics=True)
        if normalized and normalized not in seen:
            result.append(query)
            seen.add(normalized)
    return result


def _rank_exact_rx_codes(
    mention: MedicationMention,
    codes: set[str],
    kb: KnowledgeBase,
) -> list[str]:
    mention_norm = normalize_for_match(mention.raw, fold_diacritics=True)

    def key(code: str) -> tuple[float, int, int, str]:
        concept = kb.rxnorm[code]
        structure = _rx_structure_score(mention, concept)
        name_exact = int(normalize_for_match(concept.name, fold_diacritics=True) == mention_norm)
        ingredient_exact = int(
            bool(concept.ingredient)
            and normalize_for_match(concept.ingredient or "", fold_diacritics=True) == mention_norm
        )
        tty = (concept.tty or "").upper()
        preferred_tty = int(tty == ("SBD" if mention.has_brand_cue else "SCD"))
        return (-structure, -preferred_tty, -name_exact, -ingredient_exact, code)

    return sorted((code for code in codes if code in kb.rxnorm), key=key)


def _top_candidates(candidates: list[CandidateCode] | Any, top_k: int) -> list[CandidateCode]:
    unique = {candidate.code: candidate for candidate in candidates}
    return sorted(unique.values(), key=lambda item: (-item.score, item.code))[: max(0, top_k)]


def _select_dynamic_icd_candidates(
    candidates: list[CandidateCode],
    *,
    max_k: int,
    ambiguity_margin: float,
) -> list[CandidateCode]:
    """Keep an exact same-family ambiguity set; otherwise return only top-1.

    This is intentionally stricter than generic top-k because the official
    Jaccard metric penalizes speculative extra codes.
    """

    ranked = _top_candidates(candidates, max(1, max_k))
    if len(ranked) < 2 or max_k < 2:
        return ranked[:1]
    first = ranked[0]
    selected = [first]
    first_family = first.code.split(".", 1)[0]
    for candidate in ranked[1:max_k]:
        same_family = candidate.code.split(".", 1)[0] == first_family
        both_direct_exact = (
            first.source == candidate.source == "exact_alias"
            and bool(first.evidence.get("direct_mention"))
            and bool(candidate.evidence.get("direct_mention"))
        )
        if (
            same_family
            and both_direct_exact
            and first.score - candidate.score <= ambiguity_margin
        ):
            selected.append(candidate)
    return selected
