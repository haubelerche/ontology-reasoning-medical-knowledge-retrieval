from __future__ import annotations

from hashlib import sha256
import pickle

from medical_kb_reasoning.constants import (
    ENTITY_DIAGNOSIS,
    ENTITY_DRUG,
    ENTITY_LAB_NAME,
    ENTITY_LAB_RESULT,
    ENTITY_SYMPTOM,
)
from medical_kb_reasoning.extraction import ClinicalSectionParser, EntityVerifier
from medical_kb_reasoning.extraction.learned_verifier import (
    LearnedProposalVerifier,
    predict_char_ngram_nb,
    should_abstain_from_change,
    train_char_ngram_nb,
)
from medical_kb_reasoning.normalization.kb import KnowledgeBase, RxNormConcept
from medical_kb_reasoning.schemas import Entity


def test_learned_verifier_abstains_on_complete_numeric_lab_value() -> None:
    assert should_abstain_from_change(
        ENTITY_LAB_RESULT, "7.5000 mg/dL", "__REJECT__"
    )
    assert not should_abstain_from_change(
        ENTITY_DRUG, "treated with metoprolol 50mg daily", "__REJECT__"
    )
    assert should_abstain_from_change(
        ENTITY_DIAGNOSIS, "suy thận mạn", "__REJECT__", ["exact_alias"]
    )


def _entity(text: str, raw_text: str, entity_type: str, occurrence: int = 0) -> Entity:
    cursor = 0
    start = -1
    for _ in range(occurrence + 1):
        start = raw_text.index(text, cursor)
        cursor = start + len(text)
    return Entity(
        text=text,
        start=start,
        end=start + len(text),
        type=entity_type,
        confidence=0.84,
        sources=["llm_extractor"],
    )


def _verify(entities: list[Entity], raw_text: str, kb: KnowledgeBase | None = None):
    kb = kb or KnowledgeBase()
    return EntityVerifier(kb, {"entity_verification": {"enabled": True}}).apply(
        entities,
        raw_text,
        ClinicalSectionParser().parse(raw_text),
    )


def test_rejects_template_and_social_false_positive() -> None:
    raw_text = "Hôm qua\nMất việc làm\nđau ngực"
    entities = [
        _entity("Hôm qua", raw_text, ENTITY_SYMPTOM),
        _entity("Mất việc làm", raw_text, ENTITY_SYMPTOM),
        _entity("đau ngực", raw_text, ENTITY_SYMPTOM),
    ]

    verified, audit = _verify(entities, raw_text)

    assert [entity.text for entity in verified] == ["đau ngực"]
    assert audit["rejected_symptom"] == 2


def test_lab_term_next_to_numeric_value_is_name_not_result_or_drug() -> None:
    raw_text = "creatinine 1.2; kali: 6.3"
    entities = [
        _entity("creatinine", raw_text, ENTITY_LAB_RESULT),
        _entity("kali", raw_text, ENTITY_DRUG),
    ]

    verified, audit = _verify(entities, raw_text)

    assert [entity.type for entity in verified] == [ENTITY_LAB_NAME, ENTITY_LAB_NAME]
    assert sum(value for key, value in audit.items() if key.startswith("retyped_")) == 2


def test_rxnorm_surface_is_consistent_drug_when_one_occurrence_has_medication_context() -> None:
    raw_text = "Tiền sử klonopin. Bệnh nhân đang dùng klonopin 0.5 mg."
    kb = KnowledgeBase(
        rxnorm={"202585": RxNormConcept(rxcui="202585", name="Klonopin", brand="Klonopin")},
        rxnorm_alias_to_codes={"klonopin": {"202585"}},
    )
    entities = [
        _entity("klonopin", raw_text, ENTITY_DIAGNOSIS, occurrence=0),
        _entity("klonopin", raw_text, ENTITY_DRUG, occurrence=1),
    ]

    verified, audit = _verify(entities, raw_text, kb)

    assert [entity.type for entity in verified] == [ENTITY_DRUG, ENTITY_DRUG]
    assert audit["consistent_diagnosis_to_drug"] == 1


def test_resolves_same_type_overlap_in_favor_of_complete_drug_span() -> None:
    raw_text = "prograf dose decreased from 5mg bid to 1mg bid"
    entities = [
        _entity("prograf dose decreased from 5mg bid", raw_text, ENTITY_DRUG),
        _entity("bid to 1mg bid", raw_text, ENTITY_DRUG),
    ]

    verified, audit = _verify(entities, raw_text)

    assert [entity.text for entity in verified] == ["prograf dose decreased from 5mg bid"]
    assert audit["overlap_rejected"] == 1


def test_required_learned_verifier_fails_closed_when_model_is_missing(tmp_path) -> None:
    missing = tmp_path / "missing.joblib"

    try:
        LearnedProposalVerifier(
            {
                "entity_verification": {
                    "model_path": str(missing),
                    "model_required": True,
                }
            }
        )
    except FileNotFoundError as exc:
        assert str(missing) in str(exc)
    else:  # pragma: no cover - explicit assertion without pytest dependency in module.
        raise AssertionError("missing required model must fail closed")


def test_required_learned_verifier_requires_hash(tmp_path) -> None:
    model = tmp_path / "verifier.pkl"
    model.write_bytes(pickle.dumps({"model_type": "char_ngram_nb"}))
    try:
        LearnedProposalVerifier(
            {
                "entity_verification": {
                    "model_path": str(model),
                    "model_required": True,
                }
            }
        )
    except ValueError as exc:
        assert "model_sha256" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("required verifier must require an artifact hash")


def test_learned_verifier_rejects_hash_mismatch(tmp_path) -> None:
    model = tmp_path / "verifier.pkl"
    model.write_bytes(pickle.dumps({"model_type": "char_ngram_nb"}))
    wrong = sha256(b"different").hexdigest()
    try:
        LearnedProposalVerifier(
            {
                "entity_verification": {
                    "model_path": str(model),
                    "model_sha256": wrong,
                }
            }
        )
    except RuntimeError as exc:
        assert "SHA-256 mismatch" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("hash mismatch must fail closed")


def test_character_ngram_verifier_learns_separable_hard_negative() -> None:
    model = train_char_ngram_nb(
        [
            "[mention] đau ngực [section] current symptom",
            "[mention] khó thở [section] current symptom",
            "[mention] hôm qua [section] narrative",
            "[mention] tình trạng lúc vào viện [section] narrative",
        ],
        [ENTITY_SYMPTOM, ENTITY_SYMPTOM, "__REJECT__", "__REJECT__"],
    )

    positive, _ = predict_char_ngram_nb(
        model, "[mention] đau ngực [section] current symptom"
    )
    negative, _ = predict_char_ngram_nb(model, "[mention] hôm qua [section] narrative")

    assert positive == ENTITY_SYMPTOM
    assert negative == "__REJECT__"


def test_proposal_only_source_is_rejected_when_selector_abstains() -> None:
    raw_text = "đau ngực"
    entity = _entity("đau ngực", raw_text, ENTITY_SYMPTOM)
    entity.sources = ["phobert_bio"]
    verifier = EntityVerifier(
        KnowledgeBase(),
        {
            "entity_verification": {
                "enabled": True,
                "proposal_only_sources": ["phobert_bio"],
            }
        },
    )

    verified, audit = verifier.apply(
        [entity], raw_text, ClinicalSectionParser().parse(raw_text)
    )

    assert verified == []
    assert audit["proposal_only_rejected_low_confidence"] == 1
