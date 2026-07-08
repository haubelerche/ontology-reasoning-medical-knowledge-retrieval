from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medical_kb_reasoning.config import load_config
from medical_kb_reasoning.normalization import load_knowledge_base


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate that configured KB files can be loaded.")
    parser.add_argument("--config", default="configs/baseline.yaml")
    return parser.parse_args()


def main() -> int:
    config = load_config(parse_args().config)
    kb = load_knowledge_base(config)
    print(
        "kb_loaded "
        f"icd={len(kb.icd)} rxnorm={len(kb.rxnorm)} "
        f"icd_aliases={len(kb.icd_alias_to_codes)} rxnorm_aliases={len(kb.rxnorm_alias_to_codes)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

