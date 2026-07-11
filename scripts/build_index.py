from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.config import config_get, load_config
from medical_kb_reasoning.normalization import LexicalIndexSearcher, load_knowledge_base
from medical_kb_reasoning.normalization.lexical import CodeSystem


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate and smoke-test the release FTS5 index.")
    parser.add_argument("--config", default="configs/baseline.yaml")
    return parser.parse_args()


def main() -> int:
    config = load_config(parse_args().config)
    kb = load_knowledge_base(config)
    index_path = config_get(config, "paths.lexical_index")
    if not index_path:
        print("Config does not define paths.lexical_index", file=sys.stderr)
        return 2
    searcher = LexicalIndexSearcher(index_path)
    row_count = searcher.validate()
    smoke_queries: tuple[tuple[CodeSystem, str], ...] = (
        ("ICD10", "hypertension"),
        ("RXNORM", "metoprolol"),
    )
    smoke_counts = {}
    for system, query in smoke_queries:
        hits = searcher.search(system, query, 3)
        if not hits:
            print(f"Smoke query returned no hits: system={system} query={query!r}", file=sys.stderr)
            return 1
        smoke_counts[system] = len(hits)
    print(
        "index_valid "
        f"path={index_path} rows={row_count} "
        f"icd_concepts={len(kb.icd)} rxnorm_concepts={len(kb.rxnorm)} "
        f"icd_smoke_hits={smoke_counts['ICD10']} "
        f"rxnorm_smoke_hits={smoke_counts['RXNORM']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
