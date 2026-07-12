from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import random
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.config import load_config
from medical_kb_reasoning.constants import (
    ENTITY_DIAGNOSIS,
    ENTITY_DRUG,
    ENTITY_LAB_NAME,
    ENTITY_LAB_RESULT,
    ENTITY_SYMPTOM,
)
from medical_kb_reasoning.io.records import load_records
from medical_kb_reasoning.pipeline import BaselinePipeline
from medical_kb_reasoning.review_contract import audit_split_leakage, enforce_split_contract


HEADINGS = {
    "diagnosis": "Cac benh ly man tinh",
    "drug": "Thuoc truoc khi nhap vien",
    "lab": "Ket qua xet nghiem",
    "symptom": "Trieu chung hien tai",
    "mixed": "Benh su hien tai",
}
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build long synthetic records and an active proposal review packet."
    )
    parser.add_argument(
        "--teacher_candidates",
        default="data/dev/teacher_review_v1/teacher_candidates.jsonl",
    )
    parser.add_argument("--public_input_dir", default="test_data")
    parser.add_argument("--output_dir", default="data/dev/teacher_review_v2")
    parser.add_argument("--config", default="configs/baseline.yaml")
    parser.add_argument("--records", type=int, default=60)
    parser.add_argument("--locked_records", type=int, default=12)
    parser.add_argument("--min_chars", type=int, default=1000)
    parser.add_argument("--max_chars", type=int, default=3000)
    parser.add_argument("--max_review_spans", type=int, default=250)
    parser.add_argument("--maximum_mention_overlap", type=float, default=0.20)
    parser.add_argument("--seed", type=int, default=4207)
    return parser.parse_args()


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _ngrams(text: str, size: int = 8) -> set[str]:
    import re

    tokens = re.findall(r"\w+", text.lower(), flags=re.UNICODE)
    return {" ".join(tokens[index : index + size]) for index in range(len(tokens) - size + 1)}


def _role(row: dict) -> str:
    counts = Counter(str(item.get("type", "")) for item in row.get("entities", []))
    total = sum(counts.values())
    if not total:
        return "mixed"
    groups = {
        "diagnosis": counts.get(ENTITY_DIAGNOSIS, 0),
        "drug": counts.get(ENTITY_DRUG, 0),
        "lab": counts.get(ENTITY_LAB_NAME, 0) + counts.get(ENTITY_LAB_RESULT, 0),
        "symptom": counts.get(ENTITY_SYMPTOM, 0),
    }
    role, count = max(groups.items(), key=lambda item: (item[1], item[0]))
    return role if count / total >= 0.6 else "mixed"


def _compose(rows: list[dict], rng: random.Random, minimum: int, maximum: int) -> dict:
    text_parts: list[str] = []
    entities: list[dict] = []
    used: set[int] = set()
    source_record_ids: set[str] = set()
    while sum(len(value) for value in text_parts) < minimum:
        choices = [index for index in range(len(rows)) if index not in used]
        if not choices:
            used.clear()
            choices = list(range(len(rows)))
        index = rng.choice(choices)
        used.add(index)
        row = rows[index]
        source_record_ids.add(str(row["source_record_id"]))
        heading = HEADINGS[_role(row)]
        prefix = ("\n\n" if text_parts else "") + f"{heading}:\n"
        projected = sum(len(value) for value in text_parts) + len(prefix) + len(str(row["text"]))
        if projected > maximum and text_parts:
            continue
        start = sum(len(value) for value in text_parts) + len(prefix)
        text_parts.append(prefix + str(row["text"]))
        for item in row.get("entities", []):
            left, right = (int(value) for value in item["position"])
            copied = dict(item)
            copied["position"] = [start + left, start + right]
            entities.append(copied)
    return {
        "text": "".join(text_parts),
        "entities": entities,
        "source_record_ids": sorted(source_record_ids),
    }


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def _proposal_groups(weak: dict, deterministic: list[dict]) -> list[dict]:
    groups: dict[tuple[int, int], dict[str, object]] = {}
    for source, items in (("qwen_teacher", weak.get("entities", [])), ("deterministic", deterministic)):
        for item in items:
            start, end = (int(value) for value in item["position"])
            group = groups.setdefault(
                (start, end),
                {"position": [start, end], "source_types": {}, "sources": []},
            )
            group["source_types"][source] = str(item["type"])  # type: ignore[index]
            group["sources"].append(source)  # type: ignore[union-attr]
    proposals: list[dict] = []
    raw_text = str(weak["text"])
    for index, ((start, end), group) in enumerate(sorted(groups.items()), start=1):
        source_types = dict(group["source_types"])
        if len(source_types) == 2 and len(set(source_types.values())) == 1:
            continue
        proposed_type = source_types.get("deterministic") or source_types.get("qwen_teacher")
        origin = (
            "type_conflict"
            if len(source_types) == 2
            else "deterministic_only"
            if "deterministic" in source_types
            else "qwen_only"
        )
        proposals.append(
            {
                "proposal_id": f"p{index:04d}",
                "text": raw_text[start:end],
                "position": [start, end],
                "proposed_type": proposed_type,
                "source_types": source_types,
                "origin": origin,
                "decision": "pending_review",
                "corrected_type": None,
                "reviewer_note": "",
            }
        )
    return proposals


def main() -> int:
    args = parse_args()
    if args.locked_records * 5 != args.records:
        raise ValueError("locked_records must be exactly 20% of records")
    rows = [
        row
        for row in _read_jsonl(Path(args.teacher_candidates))
        if not CJK_RE.search(str(row.get("text", "")))
    ]
    if len(rows) < 20:
        raise RuntimeError("At least 20 teacher candidates are required")
    for index, row in enumerate(rows):
        row["source_record_id"] = str(
            row.get("source_record_id") or row.get("record_id") or f"teacher_source_{index:04d}"
        )
    ordered_sources = sorted(
        rows,
        key=lambda item: sha256(
            f"{args.seed}:source:{item['source_record_id']}".encode("utf-8")
        ).hexdigest(),
    )
    locked_source_count = max(1, int(round(0.20 * len(ordered_sources))))
    locked_source_ids = {
        str(row["source_record_id"]) for row in ordered_sources[:locked_source_count]
    }
    locked_source_rows = [
        row for row in rows if str(row["source_record_id"]) in locked_source_ids
    ]
    train_source_rows = [
        row for row in rows if str(row["source_record_id"]) not in locked_source_ids
    ]
    if not locked_source_rows or not train_source_rows:
        raise RuntimeError("Unable to create disjoint train and locked source groups")
    public_ngrams = set().union(*(_ngrams(record.text) for record in load_records(args.public_input_dir)))
    rng = random.Random(args.seed)
    generated: list[dict] = []
    signatures: set[str] = set()
    targets = (
        ("locked_validation", locked_source_rows, args.locked_records),
        ("train", train_source_rows, args.records - args.locked_records),
    )
    for split, source_rows, target_count in targets:
        produced = 0
        attempts = 0
        while produced < target_count and attempts < target_count * 40:
            attempts += 1
            row = _compose(source_rows, rng, args.min_chars, args.max_chars)
            digest = sha256(str(row["text"]).encode("utf-8")).hexdigest()
            if digest in signatures or _ngrams(str(row["text"])) & public_ngrams:
                continue
            signatures.add(digest)
            row["record_id"] = f"long_teacher_{len(generated) + 1:03d}"
            row["source_record_id"] = row["record_id"]
            row["split"] = split
            generated.append(row)
            produced += 1
    if len(generated) != args.records:
        raise RuntimeError(f"Generated only {len(generated)}/{args.records} long records")

    locked_ids = {
        str(row["record_id"]) for row in generated if row["split"] == "locked_validation"
    }

    output = Path(args.output_dir)
    input_dir = output / "input"
    proposal_dir = output / "deterministic_proposals"
    output.mkdir(parents=True, exist_ok=True)
    input_dir.mkdir(parents=True, exist_ok=True)
    for row in generated:
        (input_dir / f"{row['record_id']}.txt").write_text(str(row["text"]), encoding="utf-8")
    _write_jsonl(output / "weak_gold.jsonl", generated)

    config = load_config(args.config)
    config.setdefault("entity_extraction", {})["use_ner"] = False
    config.setdefault("assertion", {})["use_classifier"] = False
    config.setdefault("normalization", {})["use_cross_encoder"] = False
    config.setdefault("llm", {})["enabled"] = False
    result = BaselinePipeline(config).run_batch(input_dir, proposal_dir)
    if result.errors or result.written != args.records:
        raise RuntimeError(f"Proposal inference failed: {result.errors}")

    packet_rows: list[dict] = []
    for row in generated:
        deterministic = json.loads(
            (proposal_dir / f"{row['record_id']}.json").read_text(encoding="utf-8")
        )
        proposals = _proposal_groups(row, deterministic)
        if proposals:
            packet_rows.append(
                {
                    "record_id": row["record_id"],
                    "source_record_id": row["source_record_id"],
                    "source_record_ids": row["source_record_ids"],
                    "split": row["split"],
                    "text": row["text"],
                    "annotation_provenance": "weak_teacher_composite",
                    "proposals": proposals,
                }
            )

    priority = {"type_conflict": 0, "deterministic_only": 1, "qwen_only": 2}
    locked = [row for row in packet_rows if row["split"] == "locked_validation"]
    training = [row for row in packet_rows if row["split"] == "train"]
    selected: dict[str, set[str]] = {}
    locked_quota = min(
        sum(len(row["proposals"]) for row in locked),
        max(1, int(round(args.max_review_spans * 0.4))),
    )
    quotas = (locked_quota, args.max_review_spans - locked_quota)
    selected_count = 0
    for collection, quota in zip((locked, training), quotas, strict=True):
        candidates = sorted(
            (
                (priority[item["origin"]], row["record_id"], item["proposal_id"])
                for row in collection
                for item in row["proposals"]
                if item["origin"] != "qwen_only"
            )
        )
        used = 0
        for _, record_id, proposal_id in candidates:
            if used >= quota:
                break
            selected.setdefault(record_id, set()).add(proposal_id)
            used += 1
            selected_count += 1
    review_packet: list[dict] = []
    for row in packet_rows:
        chosen = selected.get(row["record_id"], set())
        proposals = [item for item in row["proposals"] if item["proposal_id"] in chosen]
        if proposals:
            review_packet.append({**row, "proposals": proposals})
    _write_jsonl(output / "proposal_review_packet.jsonl", review_packet)
    split_audit = audit_split_leakage(review_packet)
    enforce_split_contract(
        split_audit,
        maximum_mention_overlap=args.maximum_mention_overlap,
    )
    manifest = {
        "schema_version": "long_proposal_review_v2",
        "records": len(generated),
        "locked_records": len(locked_ids),
        "review_spans": selected_count,
        "locked_review_spans": sum(
            len(row["proposals"])
            for row in review_packet
            if row["split"] == "locked_validation"
        ),
        "train_review_spans": sum(
            len(row["proposals"])
            for row in review_packet
            if row["split"] == "train"
        ),
        "seed": args.seed,
        "min_chars": min(len(str(row["text"])) for row in generated),
        "max_chars": max(len(str(row["text"])) for row in generated),
        "public_text_copied": False,
        "public_overlap_ngram": 8,
        "locked_ids": sorted(locked_ids),
        "train_source_ids": sorted(
            str(row["source_record_id"]) for row in train_source_rows
        ),
        "locked_source_ids": sorted(locked_source_ids),
        "split_audit": split_audit.to_dict(),
        "weak_gold_sha256": sha256((output / "weak_gold.jsonl").read_bytes()).hexdigest(),
        "review_packet_sha256": sha256(
            (output / "proposal_review_packet.jsonl").read_bytes()
        ).hexdigest(),
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
