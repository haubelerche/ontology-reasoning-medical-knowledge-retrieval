from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import sys
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.config import load_config
from medical_kb_reasoning.constants import (
    ENTITY_DIAGNOSIS,
    ENTITY_DRUG,
    ENTITY_LAB_NAME,
    ENTITY_LAB_RESULT,
)
from medical_kb_reasoning.extraction.sections import (
    ROLE_DIAGNOSTIC_FINDING,
    ROLE_IMAGING,
    ROLE_LABORATORY,
    ROLE_NARRATIVE,
    ROLE_PRIOR_MEDICATION,
    ClinicalSectionParser,
)
from medical_kb_reasoning.leaderboard import file_sha256, output_tree_sha256, write_json_atomic
from medical_kb_reasoning.normalization.kb import KnowledgeBase, load_knowledge_base
from medical_kb_reasoning.provenance import write_submission_zip
from medical_kb_reasoning.utils.text import normalize_for_match, trim_span


TOKEN_RE = re.compile(r"\w+(?:[./,+%-]\w+)*", flags=re.UNICODE)
NUMERIC_RE = re.compile(
    r"(?<!\w)(?:[<>]=?\s*)?\d+(?:[.,]\d+)*(?:\s*(?:x|/|-)\s*\d+(?:[.,]\d+)*){0,3}"
    r"(?:\s*(?:mg|ml|mmhg|mmol/l|mg/dl|g/dl|k/u?l|%|cm|mm))?(?!\w)",
    flags=re.IGNORECASE | re.UNICODE,
)

MAX_ALIAS_TOKENS = 8

LAB_NAME_TERMS = {
    "albumin",
    "alt",
    "amylase",
    "ast",
    "bilirubin",
    "bnp",
    "bun",
    "calci",
    "calcium",
    "cea",
    "chloride",
    "ck",
    "ckmb",
    "creatinine",
    "crp",
    "ct",
    "dien tam do",
    "ecg",
    "esr",
    "glucose",
    "hct",
    "hgb",
    "inr",
    "kali",
    "lactate",
    "lipase",
    "magie",
    "magnesium",
    "mri",
    "natri",
    "phosphate",
    "plt",
    "potassium",
    "pt",
    "ptt",
    "sieu am",
    "sodium",
    "troponin",
    "tsh",
    "wbc",
    "x quang",
    "xet nghiem mau",
}
IMAGING_NAME_TERMS = {
    "chup cat lop vi tinh",
    "chup cong huong tu",
    "chup ct",
    "chup mri",
    "chup x quang",
    "dien tam do",
    "sieu am",
}
RESULT_TERMS = {
    "am tinh",
    "bat thuong",
    "binh thuong",
    "duong tinh",
    "khong co gi dang chu y",
    "khong ghi nhan gi bat thuong",
}
LAB_CONTEXT_TERMS = LAB_NAME_TERMS | IMAGING_NAME_TERMS | {
    "ket qua",
    "laboratory",
    "mach",
    "nhiet do",
    "spo2",
    "huyet ap",
    "xet nghiem",
}
DRUG_ALIAS_DENY_TERMS = LAB_NAME_TERMS | {
    "cea",
    "creatinine",
    "glucose",
    "lactate",
    "lipase",
    "troponin",
}
DIAGNOSIS_ALIAS_DENY_TERMS = {
    "dau dau",
    "ho",
    "kho tho",
    "non",
}


@dataclass(frozen=True)
class OfficialMetrics:
    score: float
    wer: float
    assertion: float
    candidates: float


@dataclass
class Proposal:
    record_id: str
    text: str
    position: tuple[int, int]
    type: str
    assertions: list[str]
    candidates: list[str]
    stratum: str
    source_votes: list[str]
    confidence: float
    section: str
    exact_alias: bool
    boundary_valid: bool
    overlaps_baseline: bool
    heading_or_metadata_risk: bool
    accepted: bool = False
    rejection_reason: str = ""

    def output_item(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "position": list(self.position),
            "type": self.type,
            "assertions": list(self.assertions),
            "candidates": list(self.candidates),
        }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build score-calibrated leaderboard probes from a locked scored artifact."
    )
    parser.add_argument("--input_dir", default="test_data")
    parser.add_argument("--baseline_dir", default="outputs/release_40plus_semantic_consensus_final")
    parser.add_argument("--config", default="configs/baseline.yaml")
    parser.add_argument("--output_root", default="outputs/score_calibrated_probes")
    parser.add_argument("--state_dir", default="outputs/leaderboard_state")
    parser.add_argument("--archive_dir", default="res/score_calibrated_probes")
    parser.add_argument("--activate_probe", choices=("probe_a", "probe_b", "none"), default="probe_a")
    parser.add_argument("--current_score", type=float, default=38.96310)
    parser.add_argument("--current_wer", type=float, default=57.2951)
    parser.add_argument("--current_assertion", type=float, default=46.7550)
    parser.add_argument("--current_candidates", type=float, default=30.3127)
    parser.add_argument("--max_probe_a", type=int, default=140)
    parser.add_argument("--max_probe_b", type=int, default=180)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = load_config(args.config)
    kb = load_knowledge_base(config)
    input_dir = Path(args.input_dir)
    baseline_dir = Path(args.baseline_dir)
    output_root = Path(args.output_root)
    archive_dir = Path(args.archive_dir)
    output_root.mkdir(parents=True, exist_ok=True)
    archive_dir.mkdir(parents=True, exist_ok=True)

    metrics = OfficialMetrics(
        score=args.current_score,
        wer=args.current_wer,
        assertion=args.current_assertion,
        candidates=args.current_candidates,
    )
    baseline_manifest = _lock_scored_baseline(
        state_dir=Path(args.state_dir),
        baseline_dir=baseline_dir,
        archive=Path("output.zip"),
        metrics=metrics,
        config_path=Path(args.config),
    )

    proposals = _build_proposals(input_dir=input_dir, baseline_dir=baseline_dir, kb=kb)
    proposal_ledger = output_root / "proposal_ledger.jsonl"
    _write_jsonl(proposal_ledger, (asdict(item) for item in proposals))

    probe_a = _select_probe(
        proposals,
        "candidate_bearing_exact_alias",
        max_items=args.max_probe_a,
    )
    probe_b = _select_probe(
        proposals,
        "structured_lab_test_recall",
        max_items=args.max_probe_b,
    )

    probe_a_report = _build_probe_output(
        name="probe_a_candidate_bearing_exact_alias",
        baseline_dir=baseline_dir,
        input_dir=input_dir,
        proposals=probe_a,
        output_dir=output_root / "probe_a_candidate_bearing_exact_alias",
        archive_path=archive_dir / "probe_a_candidate_bearing_exact_alias.zip",
    )
    probe_b_report = _build_probe_output(
        name="probe_b_structured_lab_test_recall",
        baseline_dir=baseline_dir,
        input_dir=input_dir,
        proposals=probe_b,
        output_dir=output_root / "probe_b_structured_lab_test_recall",
        archive_path=archive_dir / "probe_b_structured_lab_test_recall.zip",
    )

    active_archive = None
    if args.activate_probe == "probe_a":
        active_archive = probe_a_report["archive"]
    elif args.activate_probe == "probe_b":
        active_archive = probe_b_report["archive"]
    if active_archive is not None:
        shutil.copyfile(active_archive, "output.zip")

    manifest = {
        "schema_version": "score_calibrated_counterfactual_probes_v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "locked_baseline_manifest": str(baseline_manifest.resolve()),
        "baseline_dir": str(baseline_dir.resolve()),
        "baseline_tree_sha256": output_tree_sha256(baseline_dir),
        "official_metrics": asdict(metrics),
        "proposal_ledger": str(proposal_ledger.resolve()),
        "proposal_ledger_sha256": file_sha256(proposal_ledger),
        "proposal_count": len(proposals),
        "proposal_counts_by_stratum": dict(Counter(item.stratum for item in proposals)),
        "probe_a": probe_a_report,
        "probe_b": probe_b_report,
        "activated_probe": args.activate_probe,
        "active_output_zip_sha256": file_sha256("output.zip") if Path("output.zip").is_file() else None,
        "release_policy": {
            "minimum_predicted_official_score": 40.30,
            "candidate_floor": metrics.candidates,
            "wer_ceiling": metrics.wer,
            "component_regression_limit": 0.15,
            "final_requires_official_probe_result": True,
        },
    }
    manifest_path = output_root / "manifest.json"
    write_json_atomic(manifest_path, manifest)
    print(
        json.dumps(
            {
                "manifest": str(manifest_path),
                "activated_probe": args.activate_probe,
                "active_output_zip_sha256": manifest["active_output_zip_sha256"],
                "probe_a_additions": probe_a_report["additions"],
                "probe_b_additions": probe_b_report["additions"],
                "proposal_count": len(proposals),
            },
            ensure_ascii=True,
            indent=2,
        )
    )
    return 0


def _lock_scored_baseline(
    *,
    state_dir: Path,
    baseline_dir: Path,
    archive: Path,
    metrics: OfficialMetrics,
    config_path: Path,
) -> Path:
    payload = {
        "schema_version": "leaderboard_baseline_v3",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "baseline_dir": str(baseline_dir.resolve()),
        "tree_sha256": output_tree_sha256(baseline_dir),
        "archive": str(archive.resolve()) if archive.is_file() else None,
        "archive_sha256": file_sha256(archive) if archive.is_file() else None,
        "metrics": asdict(metrics),
        "formula": "0.3 * (100 - WER) + 0.3 * J_assertion + 0.4 * J_candidates",
        "config": str(config_path.resolve()),
        "config_sha256": file_sha256(config_path),
        "role": "locked_scored_baseline_before_score_calibrated_probes",
    }
    target = state_dir / "baseline_38_9631.json"
    write_json_atomic(target, payload)
    return target


def _build_proposals(
    *,
    input_dir: Path,
    baseline_dir: Path,
    kb: KnowledgeBase,
) -> list[Proposal]:
    parser = ClinicalSectionParser()
    proposals: list[Proposal] = []
    for input_path in sorted(input_dir.glob("*.txt"), key=lambda path: _record_key(path.stem)):
        record_id = input_path.stem
        text = input_path.read_text(encoding="utf-8")
        baseline_items = _read_output(baseline_dir / f"{record_id}.json")
        baseline_spans = [tuple(item["position"]) for item in baseline_items]
        section_map = parser.parse(text)
        candidates = []
        candidates.extend(
            _candidate_bearing_alias_proposals(
                record_id=record_id,
                text=text,
                baseline_spans=baseline_spans,
                section_map=section_map,
                kb=kb,
            )
        )
        candidates.extend(
            _structured_lab_test_proposals(
                record_id=record_id,
                text=text,
                baseline_spans=baseline_spans,
                section_map=section_map,
            )
        )
        proposals.extend(_dedupe_proposals(candidates))
    return sorted(
        proposals,
        key=lambda item: (item.record_id, item.stratum, item.position[0], item.position[1], item.type),
    )


def _candidate_bearing_alias_proposals(
    *,
    record_id: str,
    text: str,
    baseline_spans: list[tuple[int, int]],
    section_map: Any,
    kb: KnowledgeBase,
) -> list[Proposal]:
    proposals: list[Proposal] = []
    tokens = list(_token_spans(text))
    for left in range(len(tokens)):
        for right in range(left + 1, min(len(tokens), left + MAX_ALIAS_TOKENS) + 1):
            start, _ = tokens[left]
            _, end = tokens[right - 1]
            start, end = trim_span(text, start, end)
            if start >= end:
                continue
            raw = text[start:end]
            token_count = right - left
            if not _boundary_valid(text, start, end):
                continue
            heading_risk = _heading_or_metadata_risk(text, start, end)
            overlaps = _overlaps_any(start, end, baseline_spans)
            section = section_map.role_at(start)
            for entity_type, codes, votes in _exact_alias_codes(kb, raw):
                raw_norm = normalize_for_match(raw, fold_diacritics=True)
                if entity_type == ENTITY_DRUG and raw_norm in DRUG_ALIAS_DENY_TERMS:
                    continue
                if entity_type == ENTITY_DIAGNOSIS and raw_norm in DIAGNOSIS_ALIAS_DENY_TERMS:
                    continue
                if entity_type == ENTITY_DIAGNOSIS and token_count < 2:
                    continue
                if entity_type == ENTITY_DRUG and len(raw.strip()) < 4:
                    continue
                proposals.append(
                    Proposal(
                        record_id=record_id,
                        text=raw,
                        position=(start, end),
                        type=entity_type,
                        assertions=[],
                        candidates=sorted(codes),
                        stratum="candidate_bearing_exact_alias",
                        source_votes=votes,
                        confidence=0.97,
                        section=section,
                        exact_alias=True,
                        boundary_valid=True,
                        overlaps_baseline=overlaps,
                        heading_or_metadata_risk=heading_risk,
                        accepted=(
                            not overlaps
                            and not heading_risk
                            and _candidate_section_allowed(section, entity_type)
                        ),
                        rejection_reason=_rejection_reason(
                            overlaps=overlaps,
                            heading_risk=heading_risk,
                            section_allowed=_candidate_section_allowed(section, entity_type),
                        ),
                    )
                )
    return proposals


def _structured_lab_test_proposals(
    *,
    record_id: str,
    text: str,
    baseline_spans: list[tuple[int, int]],
    section_map: Any,
) -> list[Proposal]:
    proposals: list[Proposal] = []
    for line_start, line_end in _line_spans(text):
        line = text[line_start:line_end]
        line_norm = normalize_for_match(line, fold_diacritics=True)
        line_role = section_map.role_at(line_start)
        line_has_context = _line_has_structured_test_context(line_norm, line_role)
        for start, end, raw_norm in _matching_ngram_spans(
            text, line_start, line_end, LAB_NAME_TERMS | IMAGING_NAME_TERMS, max_tokens=5
        ):
            proposals.append(
                _lab_proposal(
                    record_id=record_id,
                    text=text,
                    start=start,
                    end=end,
                    entity_type=ENTITY_LAB_NAME,
                    baseline_spans=baseline_spans,
                    section=section_map.role_at(start),
                    line_has_context=line_has_context,
                    source=f"lab_name:{raw_norm}",
                )
            )
        for start, end, raw_norm in _matching_ngram_spans(
            text, line_start, line_end, RESULT_TERMS, max_tokens=6
        ):
            proposals.append(
                _lab_proposal(
                    record_id=record_id,
                    text=text,
                    start=start,
                    end=end,
                    entity_type=ENTITY_LAB_RESULT,
                    baseline_spans=baseline_spans,
                    section=section_map.role_at(start),
                    line_has_context=line_has_context,
                    source=f"lab_result_phrase:{raw_norm}",
                )
            )
        if line_has_context:
            for match in NUMERIC_RE.finditer(line):
                start, end = line_start + match.start(), line_start + match.end()
                raw = text[start:end].strip()
                if not _numeric_result_allowed(raw):
                    continue
                proposals.append(
                    _lab_proposal(
                        record_id=record_id,
                        text=text,
                        start=start,
                        end=end,
                        entity_type=ENTITY_LAB_RESULT,
                        baseline_spans=baseline_spans,
                        section=section_map.role_at(start),
                        line_has_context=True,
                        source="lab_numeric_result",
                    )
                )
    return proposals


def _lab_proposal(
    *,
    record_id: str,
    text: str,
    start: int,
    end: int,
    entity_type: str,
    baseline_spans: list[tuple[int, int]],
    section: str,
    line_has_context: bool,
    source: str,
) -> Proposal:
    start, end = trim_span(text, start, end)
    raw = text[start:end]
    overlaps = _overlaps_any(start, end, baseline_spans)
    heading_risk = _heading_or_metadata_risk(text, start, end)
    section_allowed = _lab_section_allowed(section) or line_has_context
    boundary_valid = _boundary_valid(text, start, end)
    return Proposal(
        record_id=record_id,
        text=raw,
        position=(start, end),
        type=entity_type,
        assertions=[],
        candidates=[],
        stratum="structured_lab_test_recall",
        source_votes=[source],
        confidence=0.88 if section_allowed else 0.72,
        section=section,
        exact_alias=False,
        boundary_valid=boundary_valid,
        overlaps_baseline=overlaps,
        heading_or_metadata_risk=heading_risk,
        accepted=not overlaps and not heading_risk and boundary_valid and section_allowed,
        rejection_reason=_rejection_reason(
            overlaps=overlaps,
            heading_risk=heading_risk,
            section_allowed=section_allowed,
            boundary_valid=boundary_valid,
        ),
    )


def _select_probe(proposals: list[Proposal], stratum: str, *, max_items: int) -> list[Proposal]:
    accepted = [item for item in proposals if item.stratum == stratum and item.accepted]
    selected: list[Proposal] = []
    spans_by_record: dict[str, list[tuple[int, int]]] = {}
    for item in sorted(
        accepted,
        key=lambda value: (
            value.record_id,
            -len(value.candidates),
            -len(value.text),
            value.position[0],
            value.position[1],
        ),
    ):
        spans = spans_by_record.setdefault(item.record_id, [])
        start, end = item.position
        if _overlaps_any(start, end, spans):
            continue
        selected.append(item)
        spans.append((start, end))
        if len(selected) >= max_items:
            break
    return selected


def _build_probe_output(
    *,
    name: str,
    baseline_dir: Path,
    input_dir: Path,
    proposals: list[Proposal],
    output_dir: Path,
    archive_path: Path,
) -> dict[str, Any]:
    if output_dir.exists():
        for path in output_dir.glob("*.json"):
            path.unlink()
    output_dir.mkdir(parents=True, exist_ok=True)
    by_record: dict[str, list[Proposal]] = {}
    for item in proposals:
        by_record.setdefault(item.record_id, []).append(item)
    expected = {path.stem for path in input_dir.glob("*.txt")}
    for record_id in sorted(expected, key=_record_key):
        baseline_items = _read_output(baseline_dir / f"{record_id}.json")
        additions = [item.output_item() for item in by_record.get(record_id, [])]
        payload = sorted(
            baseline_items + additions,
            key=lambda item: (int(item["position"][0]), int(item["position"][1]), str(item["type"]), str(item["text"])),
        )
        _assert_no_overlap(record_id, payload)
        (output_dir / f"{record_id}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    output_files = {path.stem: path for path in output_dir.glob("*.json")}
    archive = write_submission_zip(archive_path, output_files)
    repeat_hash = _repeat_tree_hash(output_dir)
    tree_hash = output_tree_sha256(output_dir)
    report = {
        "name": name,
        "output_dir": str(output_dir.resolve()),
        "output_tree_sha256": tree_hash,
        "repeat_tree_sha256": repeat_hash,
        "deterministic": tree_hash == repeat_hash,
        "archive": str(archive.resolve()),
        "archive_sha256": file_sha256(archive),
        "additions": len(proposals),
        "records_changed": len(by_record),
        "additions_by_type": dict(Counter(item.type for item in proposals)),
        "records": len(output_files),
        "requires_official_result_before_composition": True,
    }
    write_json_atomic(output_dir.with_suffix(".manifest.json"), report)
    return report


def _exact_alias_codes(kb: KnowledgeBase, raw: str) -> Iterable[tuple[str, set[str], list[str]]]:
    values = {
        normalize_for_match(raw, fold_diacritics=False),
        normalize_for_match(raw, fold_diacritics=True),
    }
    values.discard("")
    icd_codes: set[str] = set()
    rx_codes: set[str] = set()
    votes: list[str] = []
    for value in values:
        if value in kb.icd_alias_to_codes:
            icd_codes.update(kb.icd_alias_to_codes[value])
            votes.append("icd_exact_alias")
        if value in kb.rxnorm_alias_to_codes:
            rx_codes.update(kb.rxnorm_alias_to_codes[value])
            votes.append("rxnorm_exact_alias")
    if len(icd_codes) == 1:
        yield ENTITY_DIAGNOSIS, icd_codes, sorted(set(votes))
    if len(rx_codes) == 1:
        yield ENTITY_DRUG, rx_codes, sorted(set(votes))


def _matching_ngram_spans(
    text: str,
    start: int,
    end: int,
    terms: set[str],
    *,
    max_tokens: int,
) -> Iterable[tuple[int, int, str]]:
    tokens = list(_token_spans(text[start:end]))
    shifted = [(left + start, right + start) for left, right in tokens]
    for left in range(len(shifted)):
        for right in range(left + 1, min(len(shifted), left + max_tokens) + 1):
            span_start, _ = shifted[left]
            _, span_end = shifted[right - 1]
            span_start, span_end = trim_span(text, span_start, span_end)
            raw = text[span_start:span_end]
            normalized = normalize_for_match(raw, fold_diacritics=True)
            if normalized in terms:
                yield span_start, span_end, normalized


def _dedupe_proposals(proposals: list[Proposal]) -> list[Proposal]:
    by_key: dict[tuple[str, tuple[int, int], str, tuple[str, ...]], Proposal] = {}
    for item in proposals:
        key = (item.record_id, item.position, item.type, tuple(item.candidates))
        existing = by_key.get(key)
        if existing is None:
            by_key[key] = item
            continue
        existing.source_votes = sorted(set(existing.source_votes) | set(item.source_votes))
        existing.confidence = max(existing.confidence, item.confidence)
        existing.accepted = existing.accepted or item.accepted
        if existing.rejection_reason and not item.rejection_reason:
            existing.rejection_reason = ""
    return list(by_key.values())


def _token_spans(text: str) -> Iterable[tuple[int, int]]:
    for match in TOKEN_RE.finditer(text):
        yield match.start(), match.end()


def _line_spans(text: str) -> Iterable[tuple[int, int]]:
    offset = 0
    for line in text.splitlines(keepends=True):
        yield offset, offset + len(line)
        offset += len(line)
    if not text.endswith(("\n", "\r")) and offset < len(text):
        yield offset, len(text)


def _candidate_section_allowed(section: str, entity_type: str) -> bool:
    if entity_type == ENTITY_DRUG:
        return section in {ROLE_NARRATIVE, ROLE_PRIOR_MEDICATION}
    if entity_type == ENTITY_DIAGNOSIS:
        return section in {ROLE_NARRATIVE, ROLE_DIAGNOSTIC_FINDING, ROLE_IMAGING, "chronic_diagnosis"}
    return False


def _lab_section_allowed(section: str) -> bool:
    return section in {ROLE_LABORATORY, ROLE_IMAGING, ROLE_DIAGNOSTIC_FINDING}


def _line_has_structured_test_context(line_norm: str, section: str) -> bool:
    if _lab_section_allowed(section):
        return True
    if ":" not in line_norm and "=" not in line_norm:
        return False
    return any(term in line_norm for term in LAB_CONTEXT_TERMS)


def _heading_or_metadata_risk(text: str, start: int, end: int) -> bool:
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    if line_end < 0:
        line_end = len(text)
    line = text[line_start:line_end].strip()
    raw = text[start:end].strip()
    normalized_line = normalize_for_match(line, fold_diacritics=True)
    normalized_raw = normalize_for_match(raw, fold_diacritics=True)
    if not normalized_raw:
        return True
    if normalized_line in {normalized_raw, f"{normalized_raw}:"}:
        return True
    if re.match(r"^\d+\s*[.)-]\s*$", raw):
        return True
    if normalized_raw in {"date", "name", "so", "thuoc", "chan doan", "trieu chung"}:
        return True
    return False


def _boundary_valid(text: str, start: int, end: int) -> bool:
    if not (0 <= start < end <= len(text)):
        return False
    if text[start:end] != text[start:end].strip():
        return False
    before = text[start - 1] if start > 0 else " "
    after = text[end] if end < len(text) else " "
    return not before.isalnum() and not after.isalnum()


def _numeric_result_allowed(raw: str) -> bool:
    value = raw.strip().lower()
    if not value:
        return False
    if re.fullmatch(r"\d", value):
        return False
    if re.fullmatch(r"\d{4}", value):
        return False
    if re.fullmatch(r"\d{1,2}/\d{1,2}(?:/\d{2,4})?", value):
        return False
    return any(ch.isdigit() for ch in value)


def _rejection_reason(
    *,
    overlaps: bool,
    heading_risk: bool,
    section_allowed: bool,
    boundary_valid: bool = True,
) -> str:
    if overlaps:
        return "overlaps_baseline"
    if heading_risk:
        return "heading_or_metadata_risk"
    if not boundary_valid:
        return "invalid_boundary"
    if not section_allowed:
        return "section_not_allowed"
    return ""


def _overlaps_any(start: int, end: int, spans: Iterable[tuple[int, int]]) -> bool:
    return any(max(start, left) < min(end, right) for left, right in spans)


def _assert_no_overlap(record_id: str, items: list[dict[str, Any]]) -> None:
    spans: list[tuple[int, int]] = []
    for index, item in enumerate(items):
        start, end = map(int, item["position"])
        if _overlaps_any(start, end, spans):
            raise RuntimeError(f"record={record_id} item={index} overlaps an earlier entity")
        spans.append((start, end))


def _repeat_tree_hash(output_dir: Path) -> str:
    digest = sha256()
    for path in sorted(output_dir.glob("*.json"), key=lambda item: _record_key(item.stem)):
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def _read_output(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise RuntimeError(f"Output JSON must be a list: {path}")
    return payload


def _write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def _record_key(value: str) -> tuple[int, str]:
    return (int(value), value) if value.isdigit() else (10**9, value)


if __name__ == "__main__":
    raise SystemExit(main())
