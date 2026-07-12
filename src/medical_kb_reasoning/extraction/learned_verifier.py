"""Optional learned proposal verifier backed by a local scikit-learn artifact."""

from __future__ import annotations

from collections import Counter
from hashlib import sha256
import math
from pathlib import Path
import pickle
import re
from typing import Any, Iterable

from medical_kb_reasoning.constants import ENTITY_LAB_RESULT
from medical_kb_reasoning.schemas import Entity
from medical_kb_reasoning.utils.text import normalize_for_match

REJECT_LABEL = "__REJECT__"
_COMPLETE_LAB_VALUE = re.compile(
    r"^\s*(?:[<>]=?|=)?\s*[-+]?\d+(?:[.,]\d+)?"
    r"(?:\s*(?:%|[a-zA-Zµμ][a-zA-Z0-9µμ/^.-]*))?\s*$"
)
_TRUSTED_KEEP_SOURCES = frozenset(
    {"gold_span", "exact_alias", "medication_parser", "lab_parser"}
)


def should_abstain_from_change(
    proposed_type: str,
    mention_text: str,
    predicted_label: str,
    sources: Iterable[str] = (),
) -> bool:
    """Preserve high-precision structural proposals when the model contradicts them."""
    if predicted_label == proposed_type:
        return False
    normalized_sources = {
        normalize_for_match(str(source), fold_diacritics=True) for source in sources
    }
    if normalized_sources & _TRUSTED_KEEP_SOURCES:
        return True
    return bool(
        proposed_type == ENTITY_LAB_RESULT
        and _COMPLETE_LAB_VALUE.fullmatch(mention_text)
    )


def proposal_feature_text(entity: Entity, raw_text: str, section_role: str) -> str:
    left = raw_text[max(0, entity.start - 100) : entity.start]
    right = raw_text[entity.end : min(len(raw_text), entity.end + 100)]
    sources = " ".join(sorted(entity.sources))
    return normalize_for_match(
        f"[TYPE] {entity.type} [SECTION] {section_role} [SOURCE] {sources} "
        f"[LEFT] {left} [MENTION] {entity.text} [RIGHT] {right}",
        fold_diacritics=True,
    )


class LearnedProposalVerifier:
    def __init__(self, config: dict[str, Any]):
        settings = config.get("entity_verification", {})
        value = settings.get("model_path")
        expected_sha256 = str(settings.get("model_sha256") or "").lower()
        self.required = bool(settings.get("model_required", False))
        self.threshold = float(settings.get("model_threshold", 0.75))
        self.thresholds = settings.get("thresholds", {})
        self.path = Path(str(value)) if value else None
        self.pipeline = None
        self.naive_bayes: dict[str, Any] | None = None
        if self.path is None:
            if self.required:
                raise FileNotFoundError("entity_verification.model_path is required")
            return
        if not self.path.is_file():
            if self.required:
                raise FileNotFoundError(f"Proposal verifier model is missing: {self.path}")
            return
        if self.required and not expected_sha256:
            raise ValueError("entity_verification.model_sha256 is required in fail-closed mode")
        if expected_sha256:
            actual_sha256 = sha256(self.path.read_bytes()).hexdigest()
            if actual_sha256 != expected_sha256:
                raise RuntimeError(
                    "Proposal verifier SHA-256 mismatch: "
                    f"expected={expected_sha256} actual={actual_sha256}"
                )
        with self.path.open("rb") as handle:
            artifact = pickle.load(handle)  # noqa: S301 - trusted local model artifact only.
        if isinstance(artifact, dict) and artifact.get("model_type") == "char_ngram_nb":
            self.naive_bayes = artifact
        else:
            self.pipeline = artifact.get("pipeline") if isinstance(artifact, dict) else artifact
        if self.pipeline is None and self.naive_bayes is None:
            raise ValueError(f"Invalid proposal verifier artifact: {self.path}")

    @property
    def enabled(self) -> bool:
        return self.pipeline is not None or self.naive_bayes is not None

    def predict(
        self, entity: Entity, raw_text: str, section_role: str
    ) -> tuple[str, float] | None:
        if not self.enabled:
            return None
        feature = proposal_feature_text(entity, raw_text, section_role)
        if self.naive_bayes is not None:
            label, confidence = predict_char_ngram_nb(self.naive_bayes, feature)
        else:
            probabilities = self.pipeline.predict_proba([feature])[0]
            index = max(range(len(probabilities)), key=probabilities.__getitem__)
            confidence = float(probabilities[index])
            label = str(self.pipeline.classes_[index])
        if should_abstain_from_change(entity.type, entity.text, label, entity.sources):
            return None
        threshold = self._threshold_for(entity)
        if confidence < threshold:
            return None
        return label, confidence

    def _threshold_for(self, entity: Entity) -> float:
        """Resolve source-specific threshold before the entity-type fallback."""

        values = self.thresholds if isinstance(self.thresholds, dict) else {}
        type_value = values.get(entity.type)
        if isinstance(type_value, dict):
            for source in sorted(entity.sources):
                if source in type_value:
                    return float(type_value[source])
            if "default" in type_value:
                return float(type_value["default"])
        elif type_value is not None:
            return float(type_value)
        for source in sorted(entity.sources):
            source_value = values.get(source)
            if source_value is not None and not isinstance(source_value, dict):
                return float(source_value)
        if self.naive_bayes is not None and "selected_threshold" in self.naive_bayes:
            selected = self.naive_bayes.get("selected_thresholds", {})
            if isinstance(selected, dict) and entity.type in selected:
                return float(selected[entity.type])
            return float(self.naive_bayes["selected_threshold"])
        return self.threshold


def train_char_ngram_nb(
    features: list[str], labels: list[str], *, alpha: float = 1.0
) -> dict[str, Any]:
    class_documents: Counter[str] = Counter(labels)
    class_features: dict[str, Counter[str]] = {
        label: Counter() for label in class_documents
    }
    vocabulary: set[str] = set()
    for feature, label in zip(features, labels, strict=True):
        counts = _char_ngrams(feature)
        class_features[label].update(counts)
        vocabulary.update(counts)
    return {
        "schema_version": "proposal_verifier_v1",
        "model_type": "char_ngram_nb",
        "alpha": alpha,
        "class_documents": dict(class_documents),
        "class_features": {label: dict(values) for label, values in class_features.items()},
        "class_totals": {
            label: sum(values.values()) for label, values in class_features.items()
        },
        "vocabulary": sorted(vocabulary),
        "training_examples": len(labels),
    }


def predict_char_ngram_nb(model: dict[str, Any], feature: str) -> tuple[str, float]:
    alpha = float(model.get("alpha", 1.0))
    documents = {str(key): int(value) for key, value in model["class_documents"].items()}
    feature_tables = model["class_features"]
    totals = {str(key): int(value) for key, value in model["class_totals"].items()}
    vocabulary = set(model["vocabulary"])
    counts = Counter(
        {key: value for key, value in _char_ngrams(feature).items() if key in vocabulary}
    )
    all_documents = sum(documents.values())
    class_count = max(1, len(documents))
    vocab_size = max(1, len(vocabulary))
    scores: dict[str, float] = {}
    for label, document_count in documents.items():
        score = math.log((document_count + alpha) / (all_documents + alpha * class_count))
        denominator = totals[label] + alpha * vocab_size
        table = feature_tables[label]
        for ngram, count in counts.items():
            score += count * math.log((int(table.get(ngram, 0)) + alpha) / denominator)
        scores[label] = score
    best = max(scores, key=scores.get)
    maximum = scores[best]
    normalizer = sum(math.exp(score - maximum) for score in scores.values())
    confidence = 1.0 / normalizer
    return best, confidence


def _char_ngrams(text: str) -> Counter[str]:
    compact = f" {text.strip()} "
    values: Counter[str] = Counter()
    for size in range(2, 6):
        values.update(compact[index : index + size] for index in range(len(compact) - size + 1))
    return values
