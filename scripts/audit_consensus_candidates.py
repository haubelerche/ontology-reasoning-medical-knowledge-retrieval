from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import urllib.request


SYSTEM = """Bạn là adjudicator y khoa tiếng Việt, kiểm tra từng candidate entity đã được hai lượt
annotation đề xuất. Chỉ ACCEPT khi span nguyên văn và type đều đúng theo năm nhãn TRIỆU_CHỨNG,
TÊN_XÉT_NGHIỆM, KẾT_QUẢ_XÉT_NGHIỆM, CHẨN_ĐOÁN, THUỐC. REJECT heading, metadata, thủ thuật
không phải xét nghiệm, giải phẫu đứng riêng, thời gian/tần suất/vị trí/modifier đứng riêng, câu
đánh giá bình thường bị gán TRIỆU_CHỨNG, chỉ định điều trị bị gán THUỐC, và boundary chứa động
từ/câu dẫn không cần thiết. Không sửa candidate, không bổ sung candidate mới. Khi không chắc,
REJECT để bảo vệ precision."""


REASONS = (
    "valid_entity",
    "heading_or_metadata",
    "procedure_or_treatment",
    "anatomy_or_modifier_only",
    "wrong_type",
    "wrong_boundary",
    "not_medical_entity",
    "uncertain",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run a fail-closed semantic audit over two-pass consensus additions."
    )
    parser.add_argument("--reviewed_gold", required=True)
    parser.add_argument("--baseline_dir", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--base_url", default="http://127.0.0.1:8080")
    parser.add_argument("--model", default="qwen2.5-7b-instruct")
    parser.add_argument("--request_timeout", type=float, default=300.0)
    parser.add_argument("--max_tokens", type=int, default=4096)
    return parser.parse_args()


def _key(item: dict) -> tuple[str, tuple[int, int], str]:
    return (
        str(item["text"]),
        tuple(int(value) for value in item["position"]),
        str(item["type"]),
    )


def _overlaps(item: dict, others: list[dict]) -> bool:
    start, end = (int(value) for value in item["position"])
    return any(
        max(start, int(other["position"][0]))
        < min(end, int(other["position"][1]))
        for other in others
    )


def _schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "decisions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "index": {"type": "integer"},
                        "accept": {"type": "boolean"},
                        "reason": {"type": "string", "enum": list(REASONS)},
                    },
                    "required": ["index", "accept", "reason"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["decisions"],
        "additionalProperties": False,
    }


def _request(args: argparse.Namespace, record_id: str, text: str, candidates: list[dict]) -> list[dict]:
    compact = [
        {
            "index": index,
            "text": item["text"],
            "position": item["position"],
            "type": item["type"],
        }
        for index, item in enumerate(candidates)
    ]
    payload = {
        "model": args.model,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {
                "role": "user",
                "content": (
                    "Đọc toàn bộ SOURCE rồi quyết định độc lập cho MỌI candidate. "
                    "Trả đúng một decision cho mỗi index; accept=true chỉ đi với "
                    "reason=valid_entity.\n\nSOURCE:\n"
                    + text
                    + "\n\nCANDIDATES:\n"
                    + json.dumps(compact, ensure_ascii=False)
                ),
            },
        ],
        "temperature": 0.0,
        "seed": 17000 + int(record_id),
        "max_tokens": args.max_tokens,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "consensus_candidate_audit",
                "strict": True,
                "schema": _schema(),
            },
        },
    }
    request = urllib.request.Request(
        f"{args.base_url.rstrip('/')}/v1/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=args.request_timeout) as response:
        body = json.loads(response.read().decode("utf-8"))
    content = body["choices"][0]["message"]["content"]
    parsed = content if isinstance(content, dict) else json.loads(str(content))
    decisions = list(parsed.get("decisions", []))
    by_index = {int(item["index"]): item for item in decisions}
    expected = set(range(len(candidates)))
    if set(by_index) != expected or len(decisions) != len(expected):
        raise RuntimeError(
            f"record={record_id} incomplete audit indexes: {sorted(by_index)} != {sorted(expected)}"
        )
    for item in decisions:
        if bool(item["accept"]) != (str(item["reason"]) == "valid_entity"):
            # Fail closed: contradictory semantic output can only become a rejection.
            item["accept"] = False
            item["reason"] = "uncertain"
    return [by_index[index] for index in range(len(candidates))]


def _write(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def main() -> int:
    args = parse_args()
    source = Path(args.reviewed_gold)
    rows = [
        json.loads(line)
        for line in source.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    baseline = Path(args.baseline_dir)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    partial = output.with_suffix(".partial.jsonl")
    audited = (
        [json.loads(line) for line in partial.read_text(encoding="utf-8").splitlines() if line]
        if partial.is_file()
        else []
    )
    completed = {str(row["record_id"]) for row in audited}
    for ordinal, row in enumerate(rows, start=1):
        record_id = str(row["record_id"])
        if record_id in completed:
            print(f"record={record_id} progress={ordinal}/{len(rows)} status=resume_skip", flush=True)
            continue
        baseline_items = json.loads(
            (baseline / f"{record_id}.json").read_text(encoding="utf-8")
        )
        baseline_keys = {_key(item) for item in baseline_items}
        first = {_key(item): item for item in row.get("reviewer_a_entities", [])}
        second = {_key(item): item for item in row.get("entities", [])}
        candidates = [
            second[key]
            for key in sorted(set(first) & set(second), key=lambda value: value[1])
            if key not in baseline_keys and not _overlaps(second[key], baseline_items)
        ]
        decisions = _request(args, record_id, str(row["text"]), candidates) if candidates else []
        audited.append(
            {
                "record_id": record_id,
                "source_sha256": row.get("source_sha256"),
                "candidates": [
                    {**candidate, "semantic_audit": decision}
                    for candidate, decision in zip(candidates, decisions, strict=True)
                ],
                "accepted": sum(bool(item["accept"]) for item in decisions),
                "rejected": sum(not bool(item["accept"]) for item in decisions),
                "audit_model": args.model,
                "audit_provenance": "candidate_focused_local_qwen_semantic_audit",
            }
        )
        _write(partial, audited)
        print(
            f"record={record_id} progress={ordinal}/{len(rows)} candidates={len(candidates)} "
            f"accepted={audited[-1]['accepted']}",
            flush=True,
        )
    _write(output, audited)
    manifest = {
        "schema_version": "consensus_candidate_semantic_audit_v1",
        "records": len(audited),
        "candidates": sum(len(row["candidates"]) for row in audited),
        "accepted": sum(int(row["accepted"]) for row in audited),
        "rejected": sum(int(row["rejected"]) for row in audited),
        "reviewed_gold_sha256": sha256(source.read_bytes()).hexdigest(),
        "audit_sha256": sha256(output.read_bytes()).hexdigest(),
        "model": args.model,
        "human_reviewed": False,
        "release_gate_eligible": False,
    }
    output.with_suffix(".manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
