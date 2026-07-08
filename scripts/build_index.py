from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.config import load_config
from medical_kb_reasoning.normalization import load_knowledge_base


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Placeholder index build command for full mode.")
    parser.add_argument("--config", default="configs/full.yaml")
    return parser.parse_args()


def main() -> int:
    config = load_config(parse_args().config)
    kb = load_knowledge_base(config)
    print(
        "index_build_placeholder "
        f"icd_concepts={len(kb.icd)} rxnorm_concepts={len(kb.rxnorm)} "
        "dense_indexing_not_required_for_baseline=true"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

