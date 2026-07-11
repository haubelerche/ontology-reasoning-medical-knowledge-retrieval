from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.extraction.sections import ClinicalSectionParser
from medical_kb_reasoning.io.records import load_records


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit final predictions by section and type.")
    parser.add_argument("--input_dir", default="test_data")
    parser.add_argument("--output_dir", required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    output_root = Path(args.output_dir)
    section_parser = ClinicalSectionParser()
    types: Counter[str] = Counter()
    section_types: Counter[str] = Counter()
    assertions: Counter[str] = Counter()
    with_candidates: Counter[str] = Counter()
    span_errors = 0
    containments = 0
    files = 0
    for record in load_records(args.input_dir):
        path = output_root / f"{record.record_id}.json"
        items = json.loads(path.read_text(encoding="utf-8"))
        sections = section_parser.parse(record.text)
        files += 1
        for index, item in enumerate(items):
            entity_type = str(item["type"])
            types[entity_type] += 1
            role = sections.role_at(int(item["position"][0]))
            section_types[f"{role}/{entity_type}"] += 1
            for assertion in item.get("assertions", []):
                assertions[str(assertion)] += 1
            if item.get("candidates"):
                with_candidates[entity_type] += 1
            start, end = item["position"]
            span_errors += int(record.text[start:end] != item["text"])
            for other in items[index + 1 :]:
                if entity_type != other["type"]:
                    continue
                other_start, other_end = other["position"]
                containments += int(
                    (start <= other_start and other_end <= end)
                    or (other_start <= start and end <= other_end)
                )
    report = {
        "files": files,
        "entities": sum(types.values()),
        "types": dict(sorted(types.items())),
        "section_types": dict(sorted(section_types.items())),
        "assertions": dict(sorted(assertions.items())),
        "candidate_coverage": {
            entity_type: {
                "with_candidates": with_candidates[entity_type],
                "total": types[entity_type],
                "rate": (
                    with_candidates[entity_type] / types[entity_type]
                    if types[entity_type]
                    else 0.0
                ),
            }
            for entity_type in ("CHẨN_ĐOÁN", "THUỐC")
        },
        "span_errors": span_errors,
        "same_type_containments": containments,
    }
    print(json.dumps(report, ensure_ascii=True, indent=2, sort_keys=True))
    return int(span_errors > 0 or containments > 0)


if __name__ == "__main__":
    raise SystemExit(main())
