from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import random
import re
import sys
import urllib.request
import urllib.error

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.config import load_config
from medical_kb_reasoning.constants import ASSERTION_TYPES, ENTITY_DIAGNOSIS, ENTITY_DRUG, ENTITY_TYPES
from medical_kb_reasoning.io.records import load_records
from medical_kb_reasoning.normalization import BaselineMapper, load_knowledge_base
from medical_kb_reasoning.schemas import Entity


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate non-test clinical review data with the self-hosted Qwen teacher."
    )
    parser.add_argument("--output_dir", default="data/dev/teacher_review_v1")
    parser.add_argument("--public_input_dir", default="test_data")
    parser.add_argument("--config", default="configs/baseline.yaml")
    parser.add_argument("--base_url", default="http://127.0.0.1:8080")
    parser.add_argument("--model", default="qwen2.5-7b-instruct")
    parser.add_argument("--generated_records", type=int, default=200)
    parser.add_argument("--review_records", type=int, default=40)
    parser.add_argument("--holdout_records", type=int, default=10)
    parser.add_argument("--batch_size", type=int, default=4)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--request_timeout", type=float, default=60.0)
    return parser.parse_args()


SYSTEM = """Bạn tạo dữ liệu huấn luyện hồ sơ y khoa tiếng Việt hoàn toàn mới.
Không sao chép ví dụ, tên người hoặc câu có sẵn. Mỗi record phải có văn bản tự nhiên và annotation
đầy đủ cho đúng năm nhãn TRIỆU_CHỨNG, TÊN_XÉT_NGHIỆM, KẾT_QUẢ_XÉT_NGHIỆM, CHẨN_ĐOÁN, THUỐC.
Không gán heading, thủ thuật, giải phẫu đứng riêng, thời gian/tần suất đứng riêng hay hoàn cảnh xã hội.
Span dùng [start,end), và text phải bằng chính xác record text[start:end]. Tên xét nghiệm và kết quả
phải tách riêng. Assertion chỉ gồm isNegated, isFamily, isHistorical. Candidate luôn để rỗng vì hệ
thống sẽ ánh xạ bằng KB cục bộ. Tạo cả metadata hard negative nhưng không annotation chúng."""


def _schema(batch_size: int) -> dict:
    entity = {
        "type": "object",
        "properties": {
            "text": {"type": "string"},
            "position": {
                "type": "array", "items": {"type": "integer"}, "minItems": 2, "maxItems": 2
            },
            "type": {"type": "string", "enum": sorted(ENTITY_TYPES)},
            "assertions": {
                "type": "array", "items": {"type": "string", "enum": sorted(ASSERTION_TYPES)}
            },
            "candidates": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["text", "position", "type", "assertions", "candidates"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {
            "records": {
                "type": "array",
                "minItems": batch_size,
                "maxItems": batch_size,
                "items": {
                    "type": "object",
                    "properties": {"text": {"type": "string"}, "entities": {"type": "array", "items": entity}},
                    "required": ["text", "entities"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["records"],
        "additionalProperties": False,
    }


def _request(
    base_url: str, model: str, batch_size: int, seed: int, request_timeout: float
) -> list[dict]:
    themes = (
        "tim mạch", "hô hấp", "tiêu hóa", "thận-tiết niệu", "nội tiết", "thần kinh",
        "tâm thần", "cơ-xương-khớp", "nhiễm trùng", "huyết học",
    )
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {
                "role": "user",
                "content": (
                    f"Tạo {batch_size} hồ sơ khác nhau, seed {seed}. Phối hợp chuyên khoa "
                    f"{themes[seed % len(themes)]}; bắt buộc có phủ định hoặc tiền sử/gia đình, "
                    "ít nhất một lab name/value hoặc thuốc có hàm lượng, và một hard negative metadata. "
                    "Mỗi hồ sơ dài 120-300 ký tự và có 3-7 entity."
                ),
            },
        ],
        "temperature": 0.6,
        "seed": seed,
        "max_tokens": max(768, 768 * batch_size),
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "teacher_records", "strict": True, "schema": _schema(batch_size)},
        },
    }
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/v1/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=request_timeout) as response:
        value = json.loads(response.read().decode("utf-8"))["choices"][0]["message"]["content"]
    parsed = value if isinstance(value, dict) else json.loads(str(value))
    return list(parsed["records"])


def _ngrams(text: str, size: int = 8) -> set[str]:
    tokens = re.findall(r"\w+", text.lower(), flags=re.UNICODE)
    return {" ".join(tokens[index:index + size]) for index in range(len(tokens) - size + 1)}


def _valid_record(row: dict, public_ngrams: set[str]) -> bool:
    text = str(row.get("text", ""))
    entities = list(row.get("entities", []))
    if len(text) < 80 or not entities or _ngrams(text) & public_ngrams:
        return False
    occupied: list[tuple[int, int]] = []
    for item in entities:
        try:
            start, end = (int(value) for value in item["position"])
        except (KeyError, TypeError, ValueError):
            return False
        if not 0 <= start < end <= len(text) or text[start:end] != item.get("text"):
            return False
        if str(item.get("type")) not in ENTITY_TYPES:
            return False
        if any(value not in ASSERTION_TYPES for value in item.get("assertions", [])):
            return False
        if any(max(start, left) < min(end, right) for left, right in occupied):
            return False
        occupied.append((start, end))
    return True


def _repair_offsets(row: dict) -> dict:
    """Repair teacher offsets from verbatim mention text before strict validation."""

    text = str(row.get("text", ""))
    used: set[tuple[int, int]] = set()
    for item in row.get("entities", []):
        mention = str(item.get("text", ""))
        if not mention:
            continue
        claimed = item.get("position", [0, 0])
        claimed_start = int(claimed[0]) if isinstance(claimed, list) and claimed else 0
        matches = [match for match in re.finditer(re.escape(mention), text, flags=re.IGNORECASE)]
        available = [match for match in matches if (match.start(), match.end()) not in used]
        if not available:
            continue
        selected = min(available, key=lambda match: (abs(match.start() - claimed_start), match.start()))
        item["text"] = text[selected.start() : selected.end()]
        item["position"] = [selected.start(), selected.end()]
        used.add((selected.start(), selected.end()))
    return row


def _prefill_candidates(row: dict, mapper: BaselineMapper) -> dict:
    text = str(row["text"])
    for item in row["entities"]:
        start, end = (int(value) for value in item["position"])
        entity = Entity(
            text=text[start:end], start=start, end=end, type=str(item["type"]),
            assertions=list(item.get("assertions", [])), confidence=1.0, sources=["qwen_teacher"],
        )
        if entity.type in {ENTITY_DIAGNOSIS, ENTITY_DRUG}:
            # These are review suggestions, not final labels.  Use the broad
            # mapper so the reviewer can accept/reject likely codes; the
            # finalizer still validates every accepted code against the KB.
            mapper.map_entities([entity], candidate_policy="default")
            item["candidates"] = [candidate.code for candidate in entity.candidates]
        else:
            item["candidates"] = []
    return row


def _signature(row: dict) -> tuple:
    entities = row["entities"]
    return (
        tuple(sorted({item["type"] for item in entities})),
        tuple(sorted({value for item in entities for value in item.get("assertions", [])})),
        len(entities) >= 5,
    )


def _select(rows: list[dict], count: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    buckets: dict[tuple, list[dict]] = {}
    for row in rows:
        buckets.setdefault(_signature(row), []).append(row)
    for values in buckets.values():
        rng.shuffle(values)
    selected: list[dict] = []
    while len(selected) < min(count, len(rows)):
        progressed = False
        for key in sorted(buckets, key=repr):
            if buckets[key] and len(selected) < count:
                selected.append(buckets[key].pop())
                progressed = True
        if not progressed:
            break
    return selected


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8"
    )


def main() -> int:
    args = parse_args()
    public_ngrams = set().union(*(_ngrams(record.text) for record in load_records(args.public_input_dir)))
    config = load_config(args.config)
    config.setdefault("normalization", {})["use_cross_encoder"] = False
    mapper = BaselineMapper(load_knowledge_base(config), config)
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    partial = output / "teacher_candidates.partial.jsonl"
    completed = output / "teacher_candidates.jsonl"
    resume_source = partial if partial.is_file() else completed if completed.is_file() else None
    generated: list[dict] = (
        [json.loads(line) for line in resume_source.read_text(encoding="utf-8").splitlines() if line]
        if resume_source is not None
        else []
    )
    hashes: set[str] = {
        sha256(str(row.get("text", "")).encode("utf-8")).hexdigest() for row in generated
    }
    attempt = len(generated)
    while len(generated) < args.generated_records and attempt < args.generated_records * 3:
        batch = min(args.batch_size, args.generated_records - len(generated))
        try:
            received = _request(
                args.base_url, args.model, batch, args.seed + attempt, args.request_timeout
            )
        except (TimeoutError, urllib.error.URLError, ValueError, KeyError, json.JSONDecodeError) as exc:
            print(
                f"teacher_batch={attempt + 1} error={type(exc).__name__}: {exc}",
                flush=True,
            )
            attempt += 1
            continue
        accepted = 0
        for row in received:
            row = _repair_offsets(row)
            digest = sha256(str(row.get("text", "")).encode("utf-8")).hexdigest()
            if digest in hashes or not _valid_record(row, public_ngrams):
                continue
            hashes.add(digest)
            generated.append(_prefill_candidates(row, mapper))
            accepted += 1
        print(
            f"teacher_batch={attempt + 1} received={len(received)} "
            f"accepted={accepted} total={len(generated)}/{args.generated_records}",
            flush=True,
        )
        _write_jsonl(partial, generated)
        attempt += 1
    if len(generated) < args.generated_records:
        raise RuntimeError(f"Teacher produced only {len(generated)}/{args.generated_records} valid records")
    generated = [_prefill_candidates(row, mapper) for row in generated]
    selected = _select(generated, args.review_records, args.seed)
    for index, row in enumerate(selected, start=1):
        row["record_id"] = f"teacher_{index:03d}"
        row["review_status"] = "pending_human_review"
        row["source"] = "qwen_teacher_self_hosted"
    holdout_ids = {
        row["record_id"]
        for row in sorted(selected, key=lambda item: sha256(f"{args.seed}:{item['record_id']}".encode()).hexdigest())[
            : args.holdout_records
        ]
    }
    for row in selected:
        row["split"] = "holdout" if row["record_id"] in holdout_ids else "train_calibration"
    _write_jsonl(output / "teacher_candidates.jsonl", generated)
    _write_jsonl(output / "review_packet.jsonl", selected)
    manifest = {
        "schema_version": "teacher_review_manifest_v1",
        "generated_records": len(generated),
        "review_records": len(selected),
        "train_calibration_records": len(selected) - len(holdout_ids),
        "holdout_records": len(holdout_ids),
        "seed": args.seed,
        "public_text_copied": False,
        "minimum_public_overlap_ngram": 8,
        "holdout_ids": sorted(holdout_ids),
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    partial.unlink(missing_ok=True)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
