from __future__ import annotations

from medical_kb_reasoning.config import load_config


def test_hybrid_config_resolves_nested_defaults() -> None:
    config = load_config("configs/hybrid.yaml")

    assert config["runtime"]["mode"] == "hybrid"
    assert config["llm"]["enabled"] is True
    assert config["normalization"]["require_kb"] is True
    assert config["paths"]["icd_kb"].endswith("icd_concepts.jsonl")
