from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.config import load_config
from medical_kb_reasoning.assertion import AssertionRuleEngine
from medical_kb_reasoning.constants import (
    ASSERTION_ALLOWED_TYPES,
    ASSERTION_TYPES,
    ENTITY_DIAGNOSIS,
    ENTITY_DRUG,
    ENTITY_TYPES,
)
from medical_kb_reasoning.normalization import BaselineMapper, load_knowledge_base
from medical_kb_reasoning.schemas import Entity


SYSTEM = """Bạn là chuyên gia gán nhãn hồ sơ y khoa tiếng Việt. Hãy gán ĐẦY ĐỦ mọi
entity thuộc đúng năm loại TRIỆU_CHỨNG, TÊN_XÉT_NGHIỆM, KẾT_QUẢ_XÉT_NGHIỆM,
CHẨN_ĐOÁN và THUỐC. Không gán heading, metadata, thủ thuật, giải phẫu đứng riêng,
thời gian/tần suất đứng riêng hoặc hoàn cảnh xã hội. Span phải tối thiểu nhưng giữ
modifier nội tại: triệu chứng giữ vị trí/đặc điểm; thuốc giữ strength, dose form,
route và frequency liền kề. Tách tên xét nghiệm khỏi kết quả. Assertion được tính
bằng tầng ngữ cảnh riêng, vì vậy không xuất assertion trong response. Không suy diễn
entity không xuất hiện nguyên văn. Trả về toàn bộ danh sách, không chỉ các trường hợp
khó hoặc khác proposal."""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run two-pass local-LLM adjudication over a blinded review packet."
    )
    parser.add_argument("--packet", required=True)
    parser.add_argument("--baseline_dir", required=True)
    parser.add_argument("--output_dir", required=True)
    parser.add_argument("--config", default="configs/baseline.yaml")
    parser.add_argument("--base_url", default="http://127.0.0.1:8080")
    parser.add_argument("--model", default="qwen2.5-7b-instruct")
    parser.add_argument("--request_timeout", type=float, default=300.0)
    parser.add_argument("--max_tokens", type=int, default=8192)
    parser.add_argument(
        "--chunk_chars",
        type=int,
        default=4000,
        help=(
            "Maximum source characters per review request. The default keeps the "
            "current corpus records in one request, avoiding repeated prompt and "
            "decode overhead while remaining inside the local model context window."
        ),
    )
    parser.add_argument("--limit", type=int, default=None)
    return parser.parse_args()


def _entity_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "text": {"type": "string"},
            "position": {
                "type": "array",
                "items": {"type": "integer"},
                "minItems": 2,
                "maxItems": 2,
            },
            "type": {"type": "string", "enum": sorted(ENTITY_TYPES)},
        },
        "required": ["text", "position", "type"],
        "additionalProperties": False,
    }


def _response_schema() -> dict:
    return {
        "type": "object",
        "properties": {"entities": {"type": "array", "items": _entity_schema()}},
        "required": ["entities"],
        "additionalProperties": False,
    }


def _chunk_ranges(text: str, max_chars: int = 600) -> list[tuple[int, int]]:
    if len(text) <= max_chars:
        return [(0, len(text))]
    ranges: list[tuple[int, int]] = []
    start = 0
    while start < len(text):
        target = min(len(text), start + max_chars)
        if target < len(text):
            boundary = text.rfind("\n", start + max_chars // 2, target)
            if boundary > start:
                target = boundary + 1
        ranges.append((start, target))
        start = target
    return ranges


def _shift_entities(items: list[dict], offset: int) -> list[dict]:
    shifted = []
    for item in items:
        value = dict(item)
        position = list(value.get("position", [0, 0]))
        if len(position) == 2:
            value["position"] = [int(position[0]) + offset, int(position[1]) + offset]
        shifted.append(value)
    return shifted


def _local_suggestions(items: list[dict], start: int, end: int) -> list[dict]:
    selected = []
    for item in items:
        position = list(item.get("position", []))
        if len(position) != 2 or not start <= int(position[0]) < int(position[1]) <= end:
            continue
        value = dict(item)
        value["position"] = [int(position[0]) - start, int(position[1]) - start]
        selected.append(value)
    return _compact_entities(selected)


def _request(
    *,
    base_url: str,
    model: str,
    user_prompt: str,
    seed: int,
    temperature: float,
    timeout: float,
    max_tokens: int,
) -> list[dict]:
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
        "seed": seed,
        "max_tokens": max_tokens,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "medical_full_entity_review",
                "strict": True,
                "schema": _response_schema(),
            },
        },
    }
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/v1/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"llama.cpp returned HTTP {exc.code}: {detail}") from exc
    content = body["choices"][0]["message"]["content"]
    parsed = content if isinstance(content, dict) else json.loads(str(content))
    return list(parsed.get("entities", []))


def _find_span(
    text: str, mention: str, claimed: list | tuple, used: set[tuple[int, int]]
) -> tuple[int, int] | None:
    try:
        claimed_start, claimed_end = (int(value) for value in claimed)
    except (TypeError, ValueError):
        claimed_start, claimed_end = 0, 0
    if (
        0 <= claimed_start < claimed_end <= len(text)
        and text[claimed_start:claimed_end] == mention
        and (claimed_start, claimed_end) not in used
    ):
        return claimed_start, claimed_end
    matches = [
        (match.start(), match.end())
        for match in re.finditer(re.escape(mention), text, flags=re.IGNORECASE)
        if (match.start(), match.end()) not in used
    ]
    if not matches:
        return None
    return min(matches, key=lambda span: (abs(span[0] - claimed_start), span[0]))


def _sanitize_entities(text: str, raw: list[dict]) -> tuple[list[dict], list[dict]]:
    candidates: list[dict] = []
    errors: list[dict] = []
    used: set[tuple[int, int]] = set()
    for index, item in enumerate(raw):
        mention = str(item.get("text", "")).strip()
        entity_type = str(item.get("type", ""))
        if not mention or entity_type not in ENTITY_TYPES:
            errors.append({"index": index, "reason": "empty_text_or_invalid_type"})
            continue
        span = _find_span(text, mention, item.get("position", [0, 0]), used)
        if span is None:
            errors.append({"index": index, "text": mention, "reason": "mention_not_found"})
            continue
        assertions = sorted(
            {
                str(value)
                for value in item.get("assertions", [])
                if str(value) in ASSERTION_TYPES
            }
        )
        if entity_type not in ASSERTION_ALLOWED_TYPES:
            assertions = []
        start, end = span
        candidates.append(
            {
                "text": text[start:end],
                "position": [start, end],
                "type": entity_type,
                "assertions": assertions,
                "candidates": [],
            }
        )
        used.add(span)

    candidates.sort(key=lambda item: (item["position"][0], item["position"][1]))
    accepted: list[dict] = []
    for item in candidates:
        start, end = item["position"]
        conflict = next(
            (
                previous
                for previous in accepted
                if max(start, previous["position"][0]) < min(end, previous["position"][1])
            ),
            None,
        )
        if conflict is not None:
            errors.append(
                {
                    "text": item["text"],
                    "position": item["position"],
                    "reason": "overlap_dropped",
                    "conflict": conflict["position"],
                }
            )
            continue
        accepted.append(item)
    return accepted, errors


def _enrich_entities(
    rows: list[dict], mapper: BaselineMapper, assertions: AssertionRuleEngine
) -> None:
    for row in rows:
        text = str(row["text"])
        entities = [
            Entity(
                text=item["text"],
                start=int(item["position"][0]),
                end=int(item["position"][1]),
                type=item["type"],
                assertions=[],
                confidence=1.0,
                sources=["qwen_ai_adjudication"],
            )
            for item in row["entities"]
        ]
        assertions.apply(entities, text)
        by_key = {
            (entity.start, entity.end, entity.type): entity for entity in entities
        }
        for item in row["entities"]:
            start, end = item["position"]
            entity = by_key[(start, end, item["type"])]
            item["assertions"] = list(entity.assertions)
            if item["type"] not in {ENTITY_DIAGNOSIS, ENTITY_DRUG}:
                item["candidates"] = []
                continue
            mapper.map_entities([entity], candidate_policy="default")
            item["candidates"] = [candidate.code for candidate in entity.candidates]


def _compact_entities(items: list[dict]) -> list[dict]:
    return [
        {
            "text": item.get("text", ""),
            "position": item.get("position", []),
            "type": item.get("type", ""),
        }
        for item in items
    ]


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def _read_jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def main() -> int:
    args = parse_args()
    packet_path = Path(args.packet)
    packet = [
        json.loads(line)
        for line in packet_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if args.limit is not None:
        packet = packet[: args.limit]
    baseline = Path(args.baseline_dir)
    config = load_config(args.config)
    config.setdefault("normalization", {})["use_cross_encoder"] = False
    mapper = BaselineMapper(load_knowledge_base(config), config)
    assertion_engine = AssertionRuleEngine(config)
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    partial_a = output / "reviewer_a_ai_expert.partial.jsonl"
    partial_b = output / "reviewer_b_ai_expert.partial.jsonl"
    partial_adjudication = output / "adjudication_ai_expert.partial.jsonl"
    partial_errors = output / "adjudication_error_ledger.partial.jsonl"
    reviewer_a: list[dict] = _read_jsonl(partial_a)
    reviewer_b: list[dict] = _read_jsonl(partial_b)
    adjudicated: list[dict] = _read_jsonl(partial_adjudication)
    error_ledger: list[dict] = _read_jsonl(partial_errors)
    completed_ids = {str(row["record_id"]) for row in adjudicated}

    for ordinal, row in enumerate(packet, start=1):
        record_id = str(row["record_id"])
        if record_id in completed_ids:
            print(
                f"record={record_id} progress={ordinal}/{len(packet)} status=resume_skip",
                flush=True,
            )
            continue
        text = str(row["text"])
        if args.chunk_chars <= 0:
            raise ValueError("--chunk_chars must be positive")
        ranges = _chunk_ranges(text, max_chars=args.chunk_chars)
        pass_one_raw = []
        for chunk_index, (chunk_start, chunk_end) in enumerate(ranges):
            chunk = text[chunk_start:chunk_end]
            raw = _request(
                base_url=args.base_url,
                model=args.model,
                user_prompt=(
                    "LƯỢT 1 BLINDED HIGH-RECALL. Đọc source chunk và trả về toàn bộ entity. "
                    "Không có prediction hay proposal để tham khảo. Position tính từ 0 trong "
                    "SOURCE_CHUNK này.\n\nSOURCE_CHUNK:\n" + chunk
                ),
                seed=5100 + int(record_id) * 10 + chunk_index,
                temperature=0.15,
                timeout=args.request_timeout,
                max_tokens=args.max_tokens,
            )
            pass_one_raw.extend(_shift_entities(raw, chunk_start))
        pass_one, pass_one_errors = _sanitize_entities(text, pass_one_raw)
        baseline_path = baseline / f"{record_id}.json"
        baseline_items = json.loads(baseline_path.read_text(encoding="utf-8"))
        pass_two_raw = []
        for chunk_index, (chunk_start, chunk_end) in enumerate(ranges):
            chunk = text[chunk_start:chunk_end]
            raw = _request(
                base_url=args.base_url,
                model=args.model,
                user_prompt=(
                    "LƯỢT 2 OMISSION/ERROR AUDIT. Kiểm tra source chunk từ đầu. Hai danh sách "
                    "chỉ là gợi ý có thể sai hoặc thiếu. Trả về danh sách đầy đủ đã sửa: bổ sung "
                    "false negative, bỏ heading/procedure/metadata, sửa boundary và type. Position "
                    "tính từ 0 trong SOURCE_CHUNK. Không sao chép máy móc.\n\nSOURCE_CHUNK:\n"
                    + chunk
                    + "\n\nBLINDED_PASS:\n"
                    + json.dumps(
                        _local_suggestions(pass_one, chunk_start, chunk_end),
                        ensure_ascii=False,
                    )
                    + "\n\nBASELINE_SUGGESTIONS:\n"
                    + json.dumps(
                        _local_suggestions(baseline_items, chunk_start, chunk_end),
                        ensure_ascii=False,
                    )
                ),
                seed=9100 + int(record_id) * 10 + chunk_index,
                temperature=0.05,
                timeout=args.request_timeout,
                max_tokens=args.max_tokens,
            )
            pass_two_raw.extend(_shift_entities(raw, chunk_start))
        pass_two, pass_two_errors = _sanitize_entities(text, pass_two_raw)
        common = {
            (item["text"], tuple(item["position"]), item["type"]) for item in pass_one
        } & {(item["text"], tuple(item["position"]), item["type"]) for item in pass_two}
        base = {
            key: value
            for key, value in row.items()
            if key not in {"entities", "reviewer_a_entities", "reviewer_b_entities"}
        }
        reviewer_a.append(
            {
                **base,
                "entities": pass_one,
                "review_status": "ai_review_pass_1_complete",
                "reviewer": "local_qwen_blinded_pass",
                "annotation_provenance": "ai_expert_review_pass",
            }
        )
        reviewer_b.append(
            {
                **base,
                "entities": pass_two,
                "review_status": "ai_review_pass_2_complete",
                "reviewer": "local_qwen_omission_audit",
                "annotation_provenance": "ai_expert_review_pass",
            }
        )
        adjudicated.append(
            {
                **base,
                "entities": pass_two,
                "review_status": "adjudicated",
                "reviewer": "two_pass_local_qwen_ai_adjudicator",
                "annotation_provenance": "ai_expert_adjudicated",
                "risk_tier": "ai_adjudicated_weak_gold",
                "release_gate_eligible": False,
                "reviewer_a_entities": pass_one,
                "reviewer_b_entities": pass_two,
                "review_agreement": {
                    "pass_1_entities": len(pass_one),
                    "pass_2_entities": len(pass_two),
                    "exact_span_type_agreement": len(common),
                },
            }
        )
        for pass_name, errors in (("pass_1", pass_one_errors), ("pass_2", pass_two_errors)):
            error_ledger.extend(
                {"record_id": record_id, "pass": pass_name, **error} for error in errors
            )
        print(
            f"record={record_id} progress={ordinal}/{len(packet)} "
            f"pass1={len(pass_one)} pass2={len(pass_two)} agreement={len(common)}",
            flush=True,
        )
        _write_jsonl(partial_a, reviewer_a)
        _write_jsonl(partial_b, reviewer_b)
        _write_jsonl(partial_adjudication, adjudicated)
        _write_jsonl(partial_errors, error_ledger)

    _enrich_entities(adjudicated, mapper, assertion_engine)
    _enrich_entities(reviewer_a, mapper, assertion_engine)
    _enrich_entities(reviewer_b, mapper, assertion_engine)
    _write_jsonl(output / "reviewer_a_ai_expert.jsonl", reviewer_a)
    _write_jsonl(output / "reviewer_b_ai_expert.jsonl", reviewer_b)
    adjudication_path = output / "adjudication_ai_expert.jsonl"
    _write_jsonl(adjudication_path, adjudicated)
    _write_jsonl(output / "adjudication_error_ledger.jsonl", error_ledger)
    distribution = Counter(
        item["type"] for row in adjudicated for item in row.get("entities", [])
    )
    manifest = {
        "schema_version": "ai_expert_adjudication_bundle_v2",
        "records": len(adjudicated),
        "source_packet": str(packet_path.resolve()),
        "source_packet_sha256": sha256(packet_path.read_bytes()).hexdigest(),
        "baseline_dir": str(baseline.resolve()),
        "review_method": "blinded_high_recall_then_baseline_aware_omission_audit",
        "review_model": args.model,
        "annotation_provenance": "ai_expert_adjudicated",
        "human_reviewed": False,
        "risk_tier": "ai_adjudicated_weak_gold",
        "release_gate_eligible": False,
        "entities": sum(distribution.values()),
        "entity_distribution": dict(sorted(distribution.items())),
        "repair_or_overlap_errors": len(error_ledger),
        "adjudication_sha256": sha256(adjudication_path.read_bytes()).hexdigest(),
    }
    (output / "manifest_ai_expert.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise SystemExit(f"AI adjudication request failed: {type(exc).__name__}: {exc}") from exc
