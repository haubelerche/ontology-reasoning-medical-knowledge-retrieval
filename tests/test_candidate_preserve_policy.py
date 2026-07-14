from __future__ import annotations

from medical_kb_reasoning.normalization.kb import ICDConcept, KnowledgeBase, RxNormConcept
from scripts.build_ai_adjudicated_probe import select_candidates


def _kb() -> KnowledgeBase:
    return KnowledgeBase(
        icd={"D89": ICDConcept(code="D89", canonical_name="immune mechanism disorder")},
        rxnorm={
            "151399": RxNormConcept(rxcui="151399", name="Bactrim", tty="BN", brand="Bactrim"),
            "202866": RxNormConcept(rxcui="202866", name="Flagyl", tty="BN", brand="Flagyl"),
            "6922": RxNormConcept(rxcui="6922", name="metronidazole", tty="IN"),
        },
    )


def _entity(text: str, entity_type: str, candidates: list[str]) -> dict:
    return {
        "text": text,
        "position": [10, 10 + len(text)],
        "type": entity_type,
        "assertions": [],
        "candidates": candidates,
    }


def test_empty_candidate_preserves_exact_existing_candidate() -> None:
    item = _entity("hội chứng", "CHẨN_ĐOÁN", [])
    existing = {**item, "candidates": ["D89"]}

    selected, reason = select_candidates(item, existing, _kb(), policy="preserve_existing")

    assert selected == ["D89"]
    assert reason == "restore_nonempty_existing"


def test_bare_brand_preserves_bn_instead_of_ingredient() -> None:
    item = _entity("Flagyl", "THUỐC", ["6922"])
    existing = {**item, "candidates": ["202866"]}

    selected, reason = select_candidates(item, existing, _kb(), policy="preserve_existing")

    assert selected == ["202866"]
    assert reason == "preserve_bare_brand_bn"


def test_nonempty_icd_replacement_is_not_implicitly_reverted() -> None:
    kb = _kb()
    kb.icd["J40"] = ICDConcept(code="J40", canonical_name="bronchitis")
    item = _entity("viêm phế quản", "CHẨN_ĐOÁN", ["J40"])
    existing = {**item, "candidates": ["D89"]}

    selected, reason = select_candidates(item, existing, kb, policy="preserve_existing")

    assert selected == ["J40"]
    assert reason == "ai_selected"


def test_invalid_code_falls_back_only_for_exact_existing_entity() -> None:
    item = _entity("hội chứng", "CHẨN_ĐOÁN", ["ICD-OUTSIDE-RELEASE"])
    existing = {**item, "candidates": ["D89"]}

    selected_existing, existing_reason = select_candidates(
        item, existing, _kb(), policy="preserve_existing"
    )
    selected_new, new_reason = select_candidates(
        item, None, _kb(), policy="preserve_existing"
    )

    assert selected_existing == ["D89"]
    assert existing_reason == "invalid_ai_fallback_existing"
    assert selected_new == []
    assert new_reason == "invalid_ai_drop_new"


def test_ai_replace_drops_invalid_code_without_preservation() -> None:
    item = _entity("Bactrim", "THUỐC", ["RX-OUTSIDE-RELEASE"])
    existing = {**item, "candidates": ["151399"]}

    selected, reason = select_candidates(item, existing, _kb(), policy="ai_replace")

    assert selected == []
    assert reason == "invalid_ai_drop"
