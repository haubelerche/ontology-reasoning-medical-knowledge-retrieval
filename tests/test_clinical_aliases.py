import json
from pathlib import Path

from medical_kb_reasoning.config import load_config
from medical_kb_reasoning.normalization import load_knowledge_base


def test_curated_alias_resource_has_provenance_and_known_codes() -> None:
    path = Path("configs/clinical_aliases.json")
    payload = json.loads(path.read_text(encoding="utf-8"))
    kb = load_knowledge_base(load_config("configs/hybrid.yaml"))

    assert payload["version"] == "clinical_aliases_v1"
    assert len(payload["aliases"]) >= 150
    assert all(item["match"] == "phrase_boundary" for item in payload["aliases"])
    assert all(item["source"] for item in payload["aliases"])
    for item in payload["aliases"]:
        if item["system"] == "ICD10":
            assert item["code"] in kb.icd or item["code"].split(".", 1)[0] in kb.icd
        else:
            assert item["system"] == "RXNORM"
            assert item["code"] in kb.rxnorm
