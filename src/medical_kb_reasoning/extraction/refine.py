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
