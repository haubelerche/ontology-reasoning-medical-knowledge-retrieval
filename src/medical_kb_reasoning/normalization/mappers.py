"""Deterministic baseline candidate mapping."""

from __future__ import annotations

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
        queries = _entity_queries(entity)
        mention_norms = [norm for query in queries for norm in _norm_variants(query)]
        exact_codes: set[str] = set()

        for alias_norm in mention_norms:
            for code in self.kb.icd_alias_to_codes.get(alias_norm, set()):
                exact_codes.add(code)
                specificity = 1.0 if "." in code else 0.995
                self._upsert(
                    scored,
                    self._icd_candidate(
                        code,
                        specificity,
                        "exact_alias",
                        {"exact": True, "specificity": specificity},
                    ),
                )
        curated_code = _curated_icd_code(entity.text, self.kb, self.curated_icd_patterns)
        if not exact_codes and curated_code:
            return [
                self._icd_candidate(
                    curated_code,
                    1.0,
                    "curated_vi_clinical",
                    {"exact": True},
                )
            ]

        hits: list[IndexHit] = []
        for query in queries:
            query_hits = self._retrieve("ICD10", query)
            hits.extend(query_hits)
            for hit in query_hits:
                if hit.concept_id not in self.kb.icd:
                    continue
                lexical_score, evidence = _best_alias_score(query, [hit.alias])
                score = _retrieval_score(hit, lexical_score)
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
        return _top_candidates(scored.values(), output_k)

    def map_rxnorm(self, entity: Entity) -> list[CandidateCode]:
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
        return _top_candidates(scored.values(), output_k)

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
    for phrase, code in patterns:
        if not _phrase_boundary_match(normalized, phrase):
            continue
        if code in kb.icd:
            return code
        parent = code.split(".", 1)[0]
        if parent in kb.icd:
            return parent
    return None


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
