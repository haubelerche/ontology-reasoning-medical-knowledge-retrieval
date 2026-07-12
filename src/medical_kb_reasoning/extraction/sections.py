"""Clinical section detection for structured and semi-structured notes."""

from __future__ import annotations

from dataclasses import dataclass
import re

from medical_kb_reasoning.utils.text import normalize_for_match


ROLE_CHRONIC_DIAGNOSIS = "chronic_diagnosis"
ROLE_PRIOR_MEDICATION = "prior_medication"
ROLE_CURRENT_SYMPTOM = "current_symptom"
ROLE_LABORATORY = "laboratory"
ROLE_IMAGING = "imaging"
ROLE_PROCEDURE = "procedure"
ROLE_DIAGNOSTIC_FINDING = "diagnostic_finding"
ROLE_FAMILY_HISTORY = "family_history"
ROLE_NARRATIVE = "narrative"

SECTION_ROLES = {
    ROLE_CHRONIC_DIAGNOSIS,
    ROLE_PRIOR_MEDICATION,
    ROLE_CURRENT_SYMPTOM,
    ROLE_LABORATORY,
    ROLE_IMAGING,
    ROLE_PROCEDURE,
    ROLE_DIAGNOSTIC_FINDING,
    ROLE_FAMILY_HISTORY,
    ROLE_NARRATIVE,
}


@dataclass(frozen=True)
class SectionSpan:
    start: int
    end: int
    role: str
    heading: str = ""

    def contains(self, offset: int) -> bool:
        return self.start <= offset < self.end


@dataclass(frozen=True)
class ClinicalSectionMap:
    spans: tuple[SectionSpan, ...]

    def role_at(self, offset: int) -> str:
        for span in self.spans:
            if span.contains(offset):
                return span.role
        return ROLE_NARRATIVE

    def span_at(self, offset: int) -> SectionSpan | None:
        for span in self.spans:
            if span.contains(offset):
                return span
        return None


class ClinicalSectionParser:
    def parse(self, text: str) -> ClinicalSectionMap:
        if not text:
            return ClinicalSectionMap(())
        events: dict[int, tuple[str, str]] = {}
        offset = 0
        for line in text.splitlines(keepends=True):
            detected = _heading_role(line)
            if detected is not None:
                events[offset] = (detected, line.strip())
            offset += len(line)
        for match in INLINE_HEADING_RE.finditer(text):
            label = match.group("label")
            normalized = normalize_for_match(label, fold_diacritics=True)
            events[match.start("label")] = (INLINE_HEADING_ROLES[normalized], label)
        spans: list[SectionSpan] = []
        current_role = ROLE_NARRATIVE
        current_heading = ""
        current_start = 0
        for event_start, (detected, heading) in sorted(events.items()):
            if current_start < event_start:
                spans.append(SectionSpan(current_start, event_start, current_role, current_heading))
            current_role = detected
            current_heading = heading
            current_start = event_start
        if current_start < len(text):
            spans.append(SectionSpan(current_start, len(text), current_role, current_heading))
        if not spans:
            spans.append(SectionSpan(0, len(text), ROLE_NARRATIVE, ""))
        return ClinicalSectionMap(tuple(spans))


INLINE_HEADING_ROLES = {
    "ket qua xet nghiem": ROLE_LABORATORY,
    "xet nghiem": ROLE_LABORATORY,
    "chan doan": ROLE_DIAGNOSTIC_FINDING,
    "thuoc": ROLE_NARRATIVE,
    "trieu chung": ROLE_CURRENT_SYMPTOM,
    "tien su gia dinh": ROLE_FAMILY_HISTORY,
}
INLINE_HEADING_RE = re.compile(
    r"(?P<label>Kết\s+quả\s+xét\s+nghiệm|Xét\s+nghiệm|Chẩn\s+đoán|"
    r"Thuốc|Triệu\s+chứng|Tiền\s+sử\s+gia\s+đình)\s*:",
    flags=re.IGNORECASE | re.UNICODE,
)


def section_compatible(role: str, entity_type: str) -> bool:
    allowed = {
        ROLE_CHRONIC_DIAGNOSIS: {"CHẨN_ĐOÁN"},
        ROLE_PRIOR_MEDICATION: {"THUỐC", "TRIỆU_CHỨNG"},
        ROLE_CURRENT_SYMPTOM: {"TRIỆU_CHỨNG"},
        ROLE_LABORATORY: {"TÊN_XÉT_NGHIỆM", "KẾT_QUẢ_XÉT_NGHIỆM"},
        ROLE_IMAGING: {"TÊN_XÉT_NGHIỆM", "KẾT_QUẢ_XÉT_NGHIỆM", "CHẨN_ĐOÁN"},
        ROLE_PROCEDURE: {"THUỐC"},
        ROLE_DIAGNOSTIC_FINDING: {"CHẨN_ĐOÁN"},
        ROLE_FAMILY_HISTORY: {"CHẨN_ĐOÁN", "TRIỆU_CHỨNG", "THUỐC"},
        ROLE_NARRATIVE: {
            "TRIỆU_CHỨNG",
            "TÊN_XÉT_NGHIỆM",
            "KẾT_QUẢ_XÉT_NGHIỆM",
            "CHẨN_ĐOÁN",
            "THUỐC",
        },
    }
    return entity_type in allowed.get(role, allowed[ROLE_NARRATIVE])


def _heading_role(line: str) -> str | None:
    raw = line.strip()
    if not raw:
        return None
    normalized = normalize_for_match(raw, fold_diacritics=True)
    normalized = re.sub(r"^[*#.\s]*\d+\s*[.)-]?\s*", "", normalized)
    normalized = normalized.strip(" .:*-\t")

    if _contains_any(normalized, ("tien su gia dinh", "benh su gia dinh")):
        return ROLE_FAMILY_HISTORY
    if _contains_any(
        normalized,
        (
            "cac benh ly man tinh",
            "cac benh ly man",
            "benh ly man tinh",
            "benh ly man tinh",
            "cac benh man tinh",
            "cac benh ly noi khoa man tinh",
        ),
    ):
        return ROLE_CHRONIC_DIAGNOSIS
    prior_medication_headings = (
        "thuoc truoc khi nhap vien",
        "thuoc truoc nhap vien",
        "thuoc truoc khi nhap vien lan nay",
        "danh sach thuoc truoc nhap vien",
    )
    if _contains_any(normalized, prior_medication_headings) or any(
        normalized.startswith(phrase) for phrase in prior_medication_headings
    ):
        return ROLE_PRIOR_MEDICATION
    if _contains_any(
        normalized,
        (
            "trieu chung hien tai",
            "cac trieu chung hien tai",
            "trieu chung khi nhap vien",
            "dac diem trieu chung",
            "dac diem cua trieu chung",
            "dau hieu lam sang",
            "tinh trang luc vao vien",
            "tinh trang luc vao",
        ),
    ):
        return ROLE_CURRENT_SYMPTOM
    if _contains_any(
        normalized,
        (
            "ket qua xet nghiem",
            "ket qua xet nghiem mau",
            "ket qua laboratory",
            "can lam sang",
        ),
    ):
        return ROLE_LABORATORY
    if _contains_any(
        normalized,
        ("ket qua chan doan hinh anh", "ket qua hinh anh", "ket qua imaging"),
    ):
        return ROLE_IMAGING
    if _contains_any(
        normalized,
        (
            "cac thu thuat da thuc hien",
            "thu thuat da thuc hien",
            "thu thuat thuc hien",
            "cac thuoc da thuc hien",
        ),
    ):
        return ROLE_PROCEDURE
    if _contains_any(
        normalized,
        (
            "cac phat hien chan doan khac",
            "cac ket qua chan doan khac",
            "phat hien chan doan khac",
        ),
    ):
        return ROLE_DIAGNOSTIC_FINDING
    if _is_major_or_narrative_heading(normalized):
        return ROLE_NARRATIVE
    return None


def _contains_any(value: str, phrases: tuple[str, ...]) -> bool:
    return any(value == phrase or value.startswith(f"{phrase}:") for phrase in phrases)


def _is_major_or_narrative_heading(value: str) -> bool:
    exact = (
        "tien su benh",
        "tien su benh noi khoa",
        "tien su benh ly",
        "tien su benh noi",
        "tien su benh hien tai",
        "tien su benh benh hien tai",
        "benh su hien tai",
        "lich su benh hien tai",
        "benh su",
        "danh gia tai benh vien",
        "kham tai benh vien",
        "kham tai benh vien",
        "kham lam sang",
        "dien bien benh",
        "dien bien",
        "cac su kien truoc khi nhap vien",
        "su kien truoc khi nhap vien",
        "cac dien bien truoc khi nhap vien",
        "ly do nhap vien",
        "thoi diem khoi phat trieu chung",
        "tinh trang ngay truoc khi nhap vien",
        "tien su phau thuat / thu thuat",
        "cac yeu to nguy co lien quan",
        "dieu tri",
    )
    return any(value == phrase or value.startswith(f"{phrase}:") for phrase in exact)
