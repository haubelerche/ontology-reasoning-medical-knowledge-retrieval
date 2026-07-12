"""Conservative context-aware entity refinement before assertions and mapping."""

from __future__ import annotations

from collections import Counter
import re

from medical_kb_reasoning.constants import (
    ENTITY_DIAGNOSIS,
    ENTITY_DRUG,
    ENTITY_LAB_NAME,
    ENTITY_LAB_RESULT,
    ENTITY_SYMPTOM,
)
from medical_kb_reasoning.normalization.kb import KnowledgeBase
from medical_kb_reasoning.normalization.medications import parse_medication_mention, public_spec_code
from medical_kb_reasoning.schemas import Entity
from medical_kb_reasoning.utils.text import normalize_for_match
from medical_kb_reasoning.extraction.sections import (
    ClinicalSectionMap,
    ClinicalSectionParser,
    ROLE_CHRONIC_DIAGNOSIS,
    ROLE_CURRENT_SYMPTOM,
    ROLE_DIAGNOSTIC_FINDING,
    ROLE_FAMILY_HISTORY,
    ROLE_IMAGING,
    ROLE_LABORATORY,
    ROLE_PRIOR_MEDICATION,
    ROLE_PROCEDURE,
)


BOUNDARY_TRAILING_RE = re.compile(r"(?:\s|[,:;.!?]|\*)+$")
BOUNDARY_LEADING_RE = re.compile(r"^(?:\s|[,:;.!?]|\*)+")
METADATA_SYMPTOM_PREFIXES = (
    "thoi diem khoi phat trieu chung",
    "thoi gian",
    "tan suat",
    "vi tri",
    "muc do nghiem trong",
    "muc do",
    "chieu xa",
    "cac yeu to lam nang them",
    "cac yeu to lam giam",
    "yeu to lam nang them",
    "yeu to lam giam",
    "trieu chung lien quan",
    "tinh trang luc vao vien",
    "tinh trang luc vao",
    "dieu tri tai benh vien",
)
METADATA_SYMPTOM_VALUES = {
    "hom qua",
    "hom nay",
    "ben trai",
    "ben phai",
    "lien tuc",
    "an uong",
    "noi soi",
}
CLINICAL_METADATA_VALUE_PREFIXES = (
    "dau",
    "kho tho",
    "ho",
    "sot",
    "non",
    "buon non",
    "yeu",
    "met",
    "phu",
    "ngat",
    "chong mat",
    "tieu chay",
    "tao bon",
    "danh trong nguc",
    "xuat huyet",
    "kho nuot",
)
GENERIC_DIAGNOSIS_VALUES = {
    "benh",
    "benh ly",
    "chan doan",
    "cac benh ly",
    "benh noi khoa",
}
TEMPORAL_ONLY_RE = re.compile(
    r"^(?:hom qua|hom nay|hom kia|(?:\d+|mot|vai)\s+"
    r"(?:gio|ngay|tuan|thang|nam)(?:\s+(?:truoc|qua|nay))?)$"
)
LAB_NAME_VALUE_RE = re.compile(
    r"^(?P<name>[^:;\d]{2,}?)\s*:?[ \t]+"
    r"(?P<value>[<>]?\s*[+-]?\d+(?:[,.]\d+)?(?:\s*[A-Za-z%/]+)?)$"
)


def cleanup_entity_boundaries(
    entities: list[Entity],
    raw_text: str,
) -> tuple[list[Entity], dict[str, int]]:
    """Trim presentation-only Markdown/delimiters without changing entity semantics."""

    audit: Counter[str] = Counter()
    for entity in entities:
        original_start, original_end, original_text = entity.start, entity.end, entity.text
        leading = BOUNDARY_LEADING_RE.match(entity.text)
        trailing = BOUNDARY_TRAILING_RE.search(entity.text)
        start_delta = leading.end() if leading else 0
        end_delta = len(entity.text) - (trailing.start() if trailing else len(entity.text))
        new_start = entity.start + start_delta
        new_end = entity.end - end_delta
        if new_start >= new_end:
            continue
        if new_start == entity.start and new_end == entity.end:
            continue
        entity.start = new_start
        entity.end = new_end
        entity.text = raw_text[new_start:new_end]
        entity.validate_span(raw_text)
        _record_quality_rule(
            entity,
            stage="boundary",
            rule="trim_markdown_and_trailing_delimiters",
            before={
                "text": original_text,
                "position": [original_start, original_end],
            },
        )
        audit["boundary_trimmed"] += 1
    return entities, dict(audit)


def suppress_nonclinical_entities(
    entities: list[Entity],
    raw_text: str,
) -> tuple[list[Entity], dict[str, int]]:
    """Remove high-confidence template metadata and generic non-clinical mentions."""

    audit: Counter[str] = Counter()
    kept: list[Entity] = []
    for entity in entities:
        if entity.type == ENTITY_SYMPTOM and _trim_metadata_clinical_value(entity, raw_text):
            audit["metadata_value_trimmed"] += 1
        normalized = normalize_for_match(entity.text, fold_diacritics=True).strip(" :*.-")
        rule = ""
        if entity.type == ENTITY_DIAGNOSIS and normalized in GENERIC_DIAGNOSIS_VALUES:
            rule = "generic_diagnosis"
        elif entity.type == ENTITY_SYMPTOM:
            if any(
                normalized == prefix
                or re.match(rf"^{re.escape(prefix)}(?:\s*:|:|\s)", normalized)
                for prefix in METADATA_SYMPTOM_PREFIXES
            ):
                rule = "template_metadata"
            elif normalized in METADATA_SYMPTOM_VALUES or TEMPORAL_ONLY_RE.fullmatch(normalized):
                rule = "standalone_descriptor"
            elif re.fullmatch(
                r"tang dan trong (?:vai|\d+) (?:ngay|tuan|thang|nam) qua",
                normalized,
            ):
                rule = "course_descriptor"
            elif re.fullmatch(r"tung dot(?:,? khoang .+)?", normalized):
                rule = "frequency_descriptor"
        if rule:
            audit[f"suppressed_{rule}"] += 1
            entity.evidence.setdefault("quality_rules", []).append(
                {"stage": "suppression", "rule": rule}
            )
            continue
        kept.append(entity)
    return kept, dict(audit)


def _trim_metadata_clinical_value(entity: Entity, raw_text: str) -> bool:
    """Keep a clinical value after a template label instead of dropping the whole span."""

    match = re.match(
        r"^\s*(?:vị\s*trí|mức\s*độ(?:\s*nghiêm\s*trọng)?|tần\s*suất|"
        r"triệu\s*chứng\s*liên\s*quan)\s*:\s*(?P<value>.+?)\s*$",
        entity.text,
        flags=re.IGNORECASE,
    )
    if match is None:
        return False
    value = match.group("value").strip(" :*.-")
    normalized = normalize_for_match(value, fold_diacritics=True)
    if not any(
        normalized == prefix or normalized.startswith(f"{prefix} ")
        for prefix in CLINICAL_METADATA_VALUE_PREFIXES
    ):
        return False
    local_start = entity.text.find(value, match.start("value"))
    if local_start < 0:
        return False
    original = {"text": entity.text, "position": [entity.start, entity.end]}
    entity.start += local_start
    entity.end = entity.start + len(value)
    entity.text = raw_text[entity.start : entity.end]
    entity.validate_span(raw_text)
    _record_quality_rule(
        entity,
        stage="suppression",
        rule="trim_template_label_keep_clinical_value",
        before=original,
    )
    return True


def reconcile_entity_types(
    entities: list[Entity],
    raw_text: str,
    kb: KnowledgeBase,
    sections: ClinicalSectionMap | None = None,
) -> tuple[list[Entity], dict[str, int]]:
    """Apply occurrence-aware type fixes and split independently verified concepts."""

    sections = sections or ClinicalSectionParser().parse(raw_text)
    audit: Counter[str] = Counter()
    reconciled: list[Entity] = []
    for entity in entities:
        role = sections.role_at(entity.start)
        before_type = entity.type
        if entity.type == ENTITY_SYMPTOM and role in {
            ROLE_CHRONIC_DIAGNOSIS,
            ROLE_DIAGNOSTIC_FINDING,
        } and _has_icd_alias(entity.text, kb):
            entity.type = ENTITY_DIAGNOSIS
            audit["symptom_to_diagnosis"] += 1
        elif entity.type == ENTITY_DIAGNOSIS and role == ROLE_CURRENT_SYMPTOM:
            if not _has_explicit_diagnosis_cue(raw_text, entity.start):
                entity.type = ENTITY_SYMPTOM
                entity.candidates = []
                audit["diagnosis_to_symptom"] += 1
        elif entity.type == ENTITY_DIAGNOSIS and role not in {
            ROLE_CHRONIC_DIAGNOSIS,
            ROLE_FAMILY_HISTORY,
        }:
            medication_name = normalize_for_match(
                parse_medication_mention(entity.text).name,
                fold_diacritics=True,
            )
            if _is_rxnorm_name(medication_name, kb) and role != ROLE_LABORATORY:
                entity.type = ENTITY_DRUG
                audit["clinical_to_drug"] += 1
        if entity.type != before_type:
            _record_quality_rule(
                entity,
                stage="type",
                rule=f"{before_type}_to_{entity.type}",
                before={"type": before_type},
            )

        lab_split = _split_lab_name_value(entity, raw_text)
        if lab_split:
            reconciled.extend(lab_split)
            audit["lab_name_value_split"] += 1
            continue

        diagnosis_split = _split_atomic_diagnosis(entity, raw_text, kb)
        if diagnosis_split:
            reconciled.extend(diagnosis_split)
            audit["compound_diagnosis_split"] += 1
            continue
        reconciled.append(entity)
    return _deduplicate(reconciled, audit), dict(audit)


def _split_lab_name_value(entity: Entity, raw_text: str) -> list[Entity] | None:
    if entity.type != ENTITY_LAB_RESULT:
        return None
    match = LAB_NAME_VALUE_RE.fullmatch(entity.text.strip())
    if match is None:
        return None
    text_offset = len(entity.text) - len(entity.text.lstrip())
    name_start = entity.start + text_offset + match.start("name")
    name_end = entity.start + text_offset + match.end("name")
    value_start = entity.start + text_offset + match.start("value")
    value_end = entity.start + text_offset + match.end("value")
    name = Entity(
        text=raw_text[name_start:name_end],
        start=name_start,
        end=name_end,
        type=ENTITY_LAB_NAME,
        confidence=entity.confidence,
        sources=sorted(set(entity.sources) | {"lab_name_value_split"}),
        evidence=dict(entity.evidence),
    )
    result = Entity(
        text=raw_text[value_start:value_end],
        start=value_start,
        end=value_end,
        type=ENTITY_LAB_RESULT,
        confidence=entity.confidence,
        sources=sorted(set(entity.sources) | {"lab_name_value_split"}),
        evidence=dict(entity.evidence),
    )
    for item in (name, result):
        _record_quality_rule(
            item,
            stage="type",
            rule="split_lab_name_and_value",
            before={"text": entity.text, "position": [entity.start, entity.end]},
        )
        item.validate_span(raw_text)
    return [name, result]


def _split_atomic_diagnosis(
    entity: Entity,
    raw_text: str,
    kb: KnowledgeBase,
) -> list[Entity] | None:
    if entity.type != ENTITY_DIAGNOSIS:
        return None
    matches = list(re.finditer(r"\s+(?:và|va)\s+", entity.text, flags=re.IGNORECASE))
    if len(matches) != 1:
        return None
    separator = matches[0]
    spans = ((0, separator.start()), (separator.end(), len(entity.text)))
    pieces: list[Entity] = []
    for local_start, local_end in spans:
        while local_start < local_end and entity.text[local_start].isspace():
            local_start += 1
        while local_end > local_start and entity.text[local_end - 1].isspace():
            local_end -= 1
        text = entity.text[local_start:local_end]
        if not text or not _has_icd_alias(text, kb):
            return None
        start, end = entity.start + local_start, entity.start + local_end
        piece = Entity(
            text=raw_text[start:end],
            start=start,
            end=end,
            type=ENTITY_DIAGNOSIS,
            assertions=list(entity.assertions),
            confidence=entity.confidence,
            sources=sorted(set(entity.sources) | {"compound_diagnosis_split"}),
            evidence=dict(entity.evidence),
        )
        _record_quality_rule(
            piece,
            stage="type",
            rule="split_verified_compound_diagnosis",
            before={"text": entity.text, "position": [entity.start, entity.end]},
        )
        piece.validate_span(raw_text)
        pieces.append(piece)
    return pieces


def _record_quality_rule(
    entity: Entity,
    *,
    stage: str,
    rule: str,
    before: dict,
) -> None:
    entity.evidence.setdefault("quality_rules", []).append(
        {"stage": stage, "rule": rule, "before": before}
    )


HEADING_PREFIXES = (
    "tien su benh",
    "tien su gia dinh",
    "ket qua kham",
    "ket qua phong thi nghiem",
    "ket qua xet nghiem",
    "kham thuc the",
    "danh sach thuoc",
    "chan doan",
    "danh gia",
    "cac trieu chung hien tai",
    "trieu chung hien tai",
)
INVALID_DIAGNOSIS_PHRASES = (
    "tien su benh noi khoa",
    "tien su benh ly",
    "catheter picc",
    "tran thai duong phai",
    "noi soi thuc quan",
    "cong huong tu mat tuy",
    "noi soi",
    "thu thuat dien chon",
    "choc do dich nao tuy",
    "dinh ky chuyen khoa",
    "can thiep tai thong",
    "tien su phau thuat",
    "ly do nhap vien",
    "sinh thiet",
    "ercp",
    "sp cabg",
    "dced",
    "duoc lay tai co so",
    "tu cung do",
    "buong trung deu co ve binh thuong",
    "dai noi mac tu cung khong the",
    "phim chup ct hinh anh",
    "chup x quang nguc",
    "va danh gia ket qua",
    "cac phat hien chan doan khac",
    "cac ket qua chan doan khac",
    "chup x quang",
    "chup ct",
    "chup cat lop",
    "mri",
    "sieu am",
    "xa hinh",
    "phau thuat",
    "can thiep",
    "cat bo",
    "thu thuat",
    "dat stent",
    "dat shunt",
    "turp",
    "lhc",
    "cabg",
    "coumadin",
    "khoa cap cuu",
    "cam thay khoe",
    "benh ly man tinh",
    "laxis",
    "hr 140",
    "chup x-quang",
    "nhip xoang",
    "benh noi khoa",
    "chua phat hien benh ly bat thuong",
    "lay u di can",
    "da dat",
    "tran thai duong",
    "lo ngai ve",
    "r bk-pop",
    "r bkpop",
    "noi mat tuy",
    "stent",
    "dc cardioversion",
    "bypass",
    "fna",
    "nhap chi dinh",
    "nhap vien gan day",
    "dong mach lien that",
    "dong mach cheo",
    "doan giua dong mach",
    "nong bong",
    "tai nhanh sau ben",
    "song st",
    "dien tam do",
    "cay mau",
    "cay nuoc tieu",
    "dieu tri bao ton",
    "dieu tri noi khoa",
    "dieu tri ngoai khoa",
    "phat hien bat thuong",
    "theo duong bach huyet",
    "hai phoi",
    "dat luu sonde",
    "ket qua chan doan hinh anh",
)
INVALID_DRUG_PHRASES = (
    "cat bo tuyen",
    "thu thuat nao hach",
    "dat shunt",
    "truyen dich tinh mach",
    "xong khi dung",
    "lieu phap loi tieu",
    "ngung uong cach nhap vien",
    "reduced from",
    "thuoc giam dau",
    "nuoc tieu tu",
    "dich tu ong thong",
    "phau thuat tai tao",
    "them 80mg",
    "nhan 80mg",
    "nhan 8mg",
    "nhan 1mg",
    "chup mach mau",
    "stent",
    "sau do 30 mg",
    "total of 60 mg",
    "cat bo mot phan than",
    "thay the bicarbonate",
    "ciproflagyl",
    "chong dong mau",
    "sinh thiet",
    "noi soi",
    "chai thuoc an than",
    "nitrates",
    "nitro va dilaudid",
    "ure tang tu",
    "chay than nhan tao",
    "loi tieu",
    "cay mau",
    "khang sinh tinh mach",
    "phau thuat thay",
    "vancozosyn",
    "tieu cau la",
    "bach cau la",
    "guaifenesin va furosemide",
    "len 6.3 mg",
    "vien/ngay",
    "don vi x",
    "ba ngay",
    "3 ngay",
    "bo lo",
    "tho oxy",
    "khong tuan thu dieu tri",
    "khang sinh",
    "corticoid lieu cao",
    "2 vien",
    "80meq",
    "doxycyclinebactrim",
    "morphineiv",
    "choi",
    "truyen dich",
    "nsaid",
)
INVALID_SYMPTOM_PREFIXES = (
    "thoi gian",
    "tan suat",
    "muc do nghiem trong",
    "cac yeu to lam",
    "yeu to lam",
    "xay ra",
    "chi so huyet ap",
    "tro lai trang thai",
    "giam khi dung",
    "thay doi tinh chat",
    "trieu chung lien quan den",
    "sau do da duoc su dung",
    "co the tu di lai",
    "benh nhan dang co di tieu",
    "tien su phau thuat",
)
COMMON_SYMPTOM_TERMS = (
    "kho tho",
    "dau nguc",
    "dau bung",
    "dau dau",
    "ho",
    "sot",
    "buon non",
    "non",
    "chong mat",
    "met moi",
    "danh trong nguc",
    "tao bon",
    "tieu chay",
    "ngat xiu",
    "ao giac",
    "phu",
    "ha huyet ap",
    "tang kali mau",
    "sung",
)
COMMON_DRUG_ALIASES = (
    "klonopin",
    "clonidine",
    "suboxone",
    "ceftriaxone",
    "tylenol",
    "coumadin",
)
TIME_OR_NUMBER_RE = re.compile(
    r"^\s*[+-]?\d+(?:[,.]\d+)?(?:\s*(?:gio|ngay|tuan|thang|nam)(?:\s+(?:qua|truoc))?)?\s*$",
    flags=re.IGNORECASE,
)
SIG_ONLY_RE = re.compile(
    r"^(?:(?:\d+(?:[,.]\d+)?\s*(?:mg|mcg|g|ml))|(?:po|iv|im|sc|qd|bid|tid|qid|qam|qhs|prn|to))\s*"
    r"(?:(?:\d+(?:[,.]\d+)?\s*(?:mg|mcg|g|ml))|(?:po|iv|im|sc|qd|bid|tid|qid|qam|qhs|prn|to)\s*)*$",
    flags=re.IGNORECASE,
)


def refine_entities(
    entities: list[Entity],
    raw_text: str,
    kb: KnowledgeBase,
    sections: ClinicalSectionMap | None = None,
) -> tuple[list[Entity], dict[str, int]]:
    sections = sections or ClinicalSectionParser().parse(raw_text)
    audit: Counter[str] = Counter()
    refined: list[Entity] = []
    for entity in entities:
        role = sections.role_at(entity.start)
        entity.evidence["section_role"] = role
        if entity.type == ENTITY_SYMPTOM:
            _trim_leading_negation(entity, raw_text)
        elif entity.type == ENTITY_DIAGNOSIS:
            _trim_leading_diagnosis_context(entity, raw_text)
        normalized = normalize_for_match(entity.text, fold_diacritics=True).strip(" :-.")
        if entity.type == ENTITY_DIAGNOSIS and role not in {
            ROLE_CHRONIC_DIAGNOSIS,
            ROLE_FAMILY_HISTORY,
        }:
            medication_name = normalize_for_match(
                parse_medication_mention(entity.text).name,
                fold_diacritics=True,
            )
            if _is_rxnorm_name(medication_name, kb) or any(
                normalized == alias or normalized.startswith(f"{alias} ")
                for alias in COMMON_DRUG_ALIASES
            ):
                entity.type = ENTITY_DRUG
                entity.sources = sorted(set(entity.sources) | {"diagnosis_to_drug"})
                audit["diagnosis_to_drug"] += 1
            elif any(
                normalized == term or normalized.startswith(f"{term} ")
                for term in COMMON_SYMPTOM_TERMS
            ) and not _has_explicit_diagnosis_cue(raw_text, entity.start):
                entity.type = ENTITY_SYMPTOM
                entity.candidates = []
                entity.sources = sorted(set(entity.sources) | {"diagnosis_to_symptom"})
                audit["diagnosis_to_symptom"] += 1
        if entity.type == ENTITY_SYMPTOM and _invalid_symptom(normalized):
            audit["invalid_symptom"] += 1
            continue
        if entity.type in {ENTITY_SYMPTOM, ENTITY_DIAGNOSIS} and _looks_like_heading(normalized):
            audit["heading"] += 1
            continue
        if entity.type == ENTITY_DIAGNOSIS and any(
            normalized == phrase or normalized.startswith(f"{phrase} ")
            for phrase in INVALID_DIAGNOSIS_PHRASES
        ):
            audit["invalid_diagnosis"] += 1
            continue
        if entity.type == ENTITY_SYMPTOM and TIME_OR_NUMBER_RE.fullmatch(normalized):
            audit["numeric_or_time_symptom"] += 1
            continue
        if role == ROLE_LABORATORY:
            if entity.type in {ENTITY_DIAGNOSIS, ENTITY_DRUG, ENTITY_SYMPTOM}:
                audit[f"laboratory_suppressed_{entity.type}"] += 1
                continue
            if entity.type == ENTITY_LAB_RESULT and not _looks_like_lab_result(entity.text):
                entity.type = ENTITY_LAB_NAME
                entity.sources = sorted(set(entity.sources) | {"section_lab_retype"})
                audit["laboratory_result_to_name"] += 1
        elif role == ROLE_PROCEDURE:
            if entity.type != ENTITY_DRUG:
                audit[f"procedure_suppressed_{entity.type}"] += 1
                continue
        elif role == ROLE_IMAGING and entity.type == ENTITY_LAB_RESULT:
            if not _looks_like_lab_result(entity.text):
                audit["imaging_text_result_suppressed"] += 1
                continue
        elif role == ROLE_FAMILY_HISTORY and entity.type == ENTITY_SYMPTOM:
            if _has_icd_alias(entity.text, kb):
                entity.type = ENTITY_DIAGNOSIS
                entity.sources = sorted(set(entity.sources) | {"family_section_retype"})
                audit["family_symptom_to_diagnosis"] += 1
        elif role == ROLE_CHRONIC_DIAGNOSIS and entity.type == ENTITY_SYMPTOM:
            if _has_icd_alias(entity.text, kb):
                entity.type = ENTITY_DIAGNOSIS
                entity.sources = sorted(set(entity.sources) | {"chronic_section_retype"})
                audit["chronic_symptom_to_diagnosis"] += 1
            else:
                audit["chronic_symptom_suppressed"] += 1
                continue
        elif role == ROLE_CURRENT_SYMPTOM and entity.type == ENTITY_DIAGNOSIS:
            if not _has_explicit_diagnosis_cue(raw_text, entity.start):
                entity.type = ENTITY_SYMPTOM
                entity.candidates = []
                entity.sources = sorted(set(entity.sources) | {"symptom_section_retype"})
                audit["current_diagnosis_to_symptom"] += 1
        elif role == ROLE_DIAGNOSTIC_FINDING and entity.type == ENTITY_SYMPTOM:
            if not any(
                normalized == term or normalized.startswith(f"{term} ")
                for term in COMMON_SYMPTOM_TERMS
            ):
                entity.type = ENTITY_DIAGNOSIS
                entity.sources = sorted(set(entity.sources) | {"diagnostic_section_retype"})
                audit["diagnostic_symptom_to_diagnosis"] += 1
        elif role == ROLE_PRIOR_MEDICATION and entity.type in {ENTITY_DIAGNOSIS, ENTITY_SYMPTOM}:
            if not _is_medication_indication(raw_text, entity.start):
                audit[f"prior_medication_suppressed_{entity.type}"] += 1
                continue
            if entity.type == ENTITY_DIAGNOSIS:
                entity.type = ENTITY_SYMPTOM
                entity.candidates = []
                audit["prior_medication_diagnosis_to_symptom"] += 1
        elif role == "narrative" and entity.type == ENTITY_SYMPTOM:
            if _has_icd_alias(entity.text, kb) and _has_local_history_context(raw_text, entity.start):
                entity.type = ENTITY_DIAGNOSIS
                entity.sources = sorted(set(entity.sources) | {"historical_diagnosis_retype"})
                audit["historical_symptom_to_diagnosis"] += 1
        normalized = normalize_for_match(entity.text, fold_diacritics=True).strip(" :-.")
        if entity.type == ENTITY_SYMPTOM and _invalid_symptom(normalized):
            audit["invalid_symptom_after_retype"] += 1
            continue
        if entity.type == ENTITY_DIAGNOSIS and _is_medication_indication(raw_text, entity.start):
            entity.type = ENTITY_SYMPTOM
            entity.candidates = []
            entity.sources = sorted(set(entity.sources) | {"indication_context"})
            audit["diagnosis_to_symptom"] += 1
        if entity.type == ENTITY_LAB_NAME and _is_rxnorm_name(normalized, kb):
            audit["drug_as_lab"] += 1
            continue
        if entity.type == ENTITY_DRUG and _invalid_drug(entity.text, kb):
            audit["invalid_drug"] += 1
            continue
        if entity.type == ENTITY_DIAGNOSIS and len(entity.text.split()) > 24:
            audit["overlong_diagnosis"] += 1
            continue
        refined.append(entity)
    return _deduplicate(refined, audit), dict(audit)


def _looks_like_heading(normalized: str) -> bool:
    return any(normalized == heading or normalized.startswith(f"{heading} ") for heading in HEADING_PREFIXES)


def _is_medication_indication(raw_text: str, start: int) -> bool:
    before = raw_text[max(0, start - 32) : start]
    normalized = normalize_for_match(before, fold_diacritics=True)
    boundary = max(normalized.rfind("."), normalized.rfind(";"), normalized.rfind("\n"))
    scope = normalized[boundary + 1 :]
    return re.search(r"(?<!\w)dieu tri(?!\w)(?:\s+\w+){0,2}\s*$", scope) is not None


def _is_rxnorm_name(normalized: str, kb: KnowledgeBase) -> bool:
    return bool(normalized and normalized in kb.rxnorm_alias_to_codes)


def _has_icd_alias(text: str, kb: KnowledgeBase) -> bool:
    values = {
        normalize_for_match(text, fold_diacritics=False),
        normalize_for_match(text, fold_diacritics=True),
    }
    return any(value in kb.icd_alias_to_codes for value in values)


def _looks_like_lab_result(text: str) -> bool:
    normalized = normalize_for_match(text, fold_diacritics=True)
    return bool(
        re.search(r"\d", text)
        or normalized in {"am tinh", "duong tinh", "binh thuong", "tang", "giam", "dang cho"}
    )


def _has_explicit_diagnosis_cue(raw_text: str, start: int) -> bool:
    line_start = max(raw_text.rfind("\n", 0, start), raw_text.rfind(".", 0, start)) + 1
    before = normalize_for_match(raw_text[line_start:start], fold_diacritics=True)
    return bool(re.search(r"(?:chan doan|ket luan|nghi ngo|theo doi)\s*$", before))


def _trim_leading_negation(entity: Entity, raw_text: str) -> None:
    match = re.match(
        r"^(?:không\s+có|không\s+ghi\s+nhận|chưa\s+ghi\s+nhận|phủ\s+nhận|không|chưa)\s+",
        entity.text,
        flags=re.IGNORECASE,
    )
    if match is None:
        return
    new_start = entity.start + match.end()
    if new_start < entity.end:
        entity.start = new_start
        entity.text = raw_text[new_start : entity.end]
        entity.sources = sorted(set(entity.sources) | {"negation_span_trim"})


def _trim_leading_diagnosis_context(entity: Entity, raw_text: str) -> None:
    match = re.match(
        r"^(?:tiền\s+sử|theo\s+dõi|chẩn\s+đoán|kết\s+luận|nghi\s+ngờ)\s+",
        entity.text,
        flags=re.IGNORECASE,
    )
    if match is None:
        return
    new_start = entity.start + match.end()
    if new_start < entity.end:
        entity.start = new_start
        entity.text = raw_text[new_start : entity.end]
        entity.sources = sorted(set(entity.sources) | {"diagnosis_context_trim"})


def _has_local_history_context(raw_text: str, start: int) -> bool:
    before = normalize_for_match(raw_text[max(0, start - 80) : start], fold_diacritics=True)
    return bool(
        re.search(
            r"(?:tien su|truoc day|da tung|tung bi|tung mac)\b[^.;\n]{0,50}$",
            before,
        )
    )


def _invalid_symptom(normalized: str) -> bool:
    return bool(
        any(
            normalized == phrase or normalized.startswith(f"{phrase} ")
            for phrase in INVALID_SYMPTOM_PREFIXES
        )
        or normalized
        in {
            "spo2",
            "thai may tot",
            "1 tuan truoc khi nhap vien",
            "phau thuat",
        }
    )


def _invalid_drug(text: str, kb: KnowledgeBase) -> bool:
    normalized = normalize_for_match(text, fold_diacritics=True)
    if any(phrase in normalized for phrase in INVALID_DRUG_PHRASES):
        return True
    if re.fullmatch(r"\d+(?:[,.]\d+)?\s*(?:cc|ml|mg|g)", normalized):
        return True
    if SIG_ONLY_RE.fullmatch(normalized):
        return True
    mention = parse_medication_mention(text)
    if public_spec_code(mention):
        return False
    name_norm = normalize_for_match(mention.name, fold_diacritics=True)
    return not name_norm or not re.search(r"[a-zA-Z]", name_norm)


def _deduplicate(entities: list[Entity], audit: Counter[str]) -> list[Entity]:
    by_key: dict[tuple[int, int, str], Entity] = {}
    for entity in entities:
        key = (entity.start, entity.end, entity.type)
        existing = by_key.get(key)
        if existing is None:
            by_key[key] = entity
            continue
        existing.sources = sorted(set(existing.sources) | set(entity.sources))
        existing.confidence = max(existing.confidence, entity.confidence)
        audit["duplicate_after_refine"] += 1
    return sorted(by_key.values(), key=lambda item: (item.start, item.end, item.type))
