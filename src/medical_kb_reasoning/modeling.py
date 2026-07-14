"""Lazy, hash-verified local Transformer runtime adapters.

The core package remains importable without Torch.  Model dependencies are
loaded only when a production config explicitly enables a learned component.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import re
from typing import Any, Iterable

from medical_kb_reasoning.constants import ASSERTION_ORDER, ENTITY_DRUG, ENTITY_TYPES
from medical_kb_reasoning.schemas import CandidateCode, Entity, EntityCandidate
from medical_kb_reasoning.utils.text import find_sentence_span


def sha256_path(path: str | Path) -> str:
    """Hash a model file or a model directory deterministically."""

    root = Path(path)
    digest = sha256()
    files = [root] if root.is_file() else sorted(
        item
        for item in root.rglob("*")
        if item.is_file()
        and item.name != "training_manifest.json"
        and "checkpoints" not in item.relative_to(root).parts
        and ".cache" not in item.relative_to(root).parts
    )
    for item in files:
        relative = item.name if root.is_file() else item.relative_to(root).as_posix()
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        with item.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    return digest.hexdigest()


def validate_model_artifact(
    path: str | Path | None,
    expected_sha256: str | None,
    *,
    required: bool,
) -> Path | None:
    if not path:
        if required:
            raise FileNotFoundError("A required model path is not configured")
        return None
    target = Path(path)
    if not target.exists():
        if required:
            raise FileNotFoundError(f"Required model artifact is missing: {target}")
        return None
    if expected_sha256:
        actual = sha256_path(target)
        if actual.lower() != str(expected_sha256).lower():
            raise RuntimeError(
                f"Model artifact hash mismatch for {target}: {actual} != {expected_sha256}"
            )
    return target


def load_fast_tokenizer(path: str | Path):
    """Load a fast tokenizer, including PhoBERT's tokenizer.json fallback."""

    from transformers import AutoTokenizer, PreTrainedTokenizerFast

    target = Path(path)
    tokenizer = AutoTokenizer.from_pretrained(target, use_fast=True)
    if tokenizer.is_fast:
        return tokenizer
    tokenizer_file = target / "tokenizer.json"
    if not tokenizer_file.is_file():
        raise RuntimeError(f"Fast tokenizer artifact is missing: {tokenizer_file}")
    return PreTrainedTokenizerFast(
        tokenizer_file=str(tokenizer_file),
        bos_token="<s>",
        eos_token="</s>",
        sep_token="</s>",
        cls_token="<s>",
        unk_token="<unk>",
        pad_token="<pad>",
        mask_token="<mask>",
    )


def encode_with_word_offsets(
    tokenizer: Any,
    raw_text: str,
    *,
    max_length: int,
    stride: int,
) -> list[dict[str, list[Any]]]:
    """Encode with PhoBERT's compatible slow tokenizer and explicit offsets."""

    flattened: list[tuple[int, int, int]] = []
    for match in re.finditer(r"\S+", raw_text, flags=re.UNICODE):
        ids = tokenizer(match.group(0), add_special_tokens=False)["input_ids"]
        for token_id in ids or [tokenizer.unk_token_id]:
            flattened.append((int(token_id), match.start(), match.end()))
    special_count = tokenizer.num_special_tokens_to_add(pair=False)
    content_size = max(1, max_length - special_count)
    step = max(1, content_size - max(0, stride))
    windows: list[dict[str, list[Any]]] = []
    for begin in range(0, max(1, len(flattened)), step):
        content = flattened[begin : begin + content_size]
        content_ids = [item[0] for item in content]
        input_ids = tokenizer.build_inputs_with_special_tokens(content_ids)
        special_mask = tokenizer.get_special_tokens_mask(
            content_ids, already_has_special_tokens=False
        )
        offsets: list[tuple[int, int]] = []
        cursor = 0
        for is_special in special_mask:
            if is_special:
                offsets.append((0, 0))
            else:
                offsets.append((content[cursor][1], content[cursor][2]))
                cursor += 1
        attention_mask = [1] * len(input_ids)
        padding = max_length - len(input_ids)
        input_ids.extend([tokenizer.pad_token_id] * padding)
        attention_mask.extend([0] * padding)
        offsets.extend([(0, 0)] * padding)
        windows.append(
            {"input_ids": input_ids, "attention_mask": attention_mask, "offsets": offsets}
        )
        if begin + content_size >= len(flattened):
            break
    return windows


@dataclass(frozen=True)
class OffsetLabel:
    start: int
    end: int
    label: str
    confidence: float


def decode_bio(labels: Iterable[OffsetLabel], raw_text: str) -> list[EntityCandidate]:
    """Decode BIO predictions while repairing invalid I-tags deterministically."""

    output: list[EntityCandidate] = []
    current_type: str | None = None
    current_start = 0
    current_end = 0
    confidences: list[float] = []

    def flush() -> None:
        nonlocal current_type, current_start, current_end, confidences
        if current_type is not None and current_start < current_end:
            output.append(
                EntityCandidate(
                    text=raw_text[current_start:current_end],
                    start=current_start,
                    end=current_end,
                    type=current_type,
                    confidence=sum(confidences) / max(1, len(confidences)),
                    source="phobert_bio",
                    evidence={"token_confidences": list(confidences)},
                )
            )
        current_type = None
        confidences = []

    for item in sorted(labels, key=lambda value: (value.start, value.end)):
        if item.start >= item.end or item.label == "O":
            flush()
            continue
        prefix, separator, entity_type = item.label.partition("-")
        if not separator or entity_type not in ENTITY_TYPES:
            flush()
            continue
        contiguous = current_type == entity_type and item.start <= current_end + 1
        if prefix == "B" or not contiguous:
            flush()
            current_type = entity_type
            current_start = item.start
            current_end = item.end
            confidences = [item.confidence]
        else:
            current_end = max(current_end, item.end)
            confidences.append(item.confidence)
    flush()
    for candidate in output:
        candidate.validate_span(raw_text)
    return output


class TransformerEntityTagger:
    def __init__(self, config: dict[str, Any]):
        settings = config.get("entity_model", {})
        self.enabled = bool(config.get("entity_extraction", {}).get("use_ner", False))
        self.required = bool(settings.get("required", self.enabled))
        self.path = validate_model_artifact(
            settings.get("path"), settings.get("sha256"), required=self.required
        ) if self.enabled else None
        self.device = str(settings.get("device", "auto"))
        self.max_length = int(settings.get("max_length", 256))
        self.stride = int(settings.get("stride", 64))
        self.thresholds = {
            str(key): float(value) for key, value in settings.get("thresholds", {}).items()
        }
        self._tokenizer = None
        self._model = None

    def extract(self, raw_text: str) -> list[EntityCandidate]:
        if not self.enabled or self.path is None:
            return []
        torch, accumulated, id2label = self._token_probabilities(raw_text)
        predictions: dict[tuple[int, int], OffsetLabel] = {}
        for (start, end), averaged in accumulated.items():
            confidence, label_id = averaged.max(dim=-1)
            label = id2label[int(label_id)]
            entity_type = label.partition("-")[2]
            threshold = self.thresholds.get(entity_type, 0.5)
            if label != "O" and float(confidence) < threshold:
                label = "O"
            predictions[(start, end)] = OffsetLabel(start, end, label, float(confidence))
        return decode_bio(predictions.values(), raw_text)

    def extract_nbest(
        self,
        raw_text: str,
        *,
        minimum_token_probability: float = 0.02,
        labels_per_token: int = 4,
        maximum_span_tokens: int = 12,
        maximum_proposals: int = 2000,
    ) -> list[EntityCandidate]:
        """Enumerate bounded BIO alternatives for offline selector proposal generation."""

        if not self.enabled or self.path is None:
            return []
        torch, accumulated, id2label = self._token_probabilities(raw_text)
        label2id = {label: index for index, label in id2label.items()}
        tokens = sorted(accumulated.items(), key=lambda item: item[0])
        top_labels = {
            span: {
                id2label[int(index)]
                for index in torch.topk(
                    probabilities,
                    k=min(max(1, labels_per_token), len(id2label)),
                ).indices.tolist()
            }
            for span, probabilities in tokens
        }
        proposals: dict[tuple[int, int, str], EntityCandidate] = {}
        for index, ((start, _), probabilities) in enumerate(tokens):
            for entity_type in sorted(ENTITY_TYPES):
                begin_label = f"B-{entity_type}"
                begin_id = label2id.get(begin_label)
                if begin_id is None or begin_label not in top_labels[(start, tokens[index][0][1])]:
                    continue
                begin_probability = float(probabilities[begin_id])
                if begin_probability < minimum_token_probability:
                    continue
                confidences = [begin_probability]
                for end_index in range(
                    index,
                    min(len(tokens), index + max(1, maximum_span_tokens)),
                ):
                    (token_start, token_end), token_probabilities = tokens[end_index]
                    if end_index > index:
                        previous_end = tokens[end_index - 1][0][1]
                        if token_start > previous_end and raw_text[previous_end:token_start].strip():
                            break
                        inside_label = f"I-{entity_type}"
                        inside_id = label2id.get(inside_label)
                        if (
                            inside_id is None
                            or inside_label not in top_labels[(token_start, token_end)]
                        ):
                            break
                        inside_probability = float(token_probabilities[inside_id])
                        if inside_probability < minimum_token_probability:
                            break
                        confidences.append(inside_probability)
                    confidence = sum(confidences) / len(confidences)
                    key = (start, token_end, entity_type)
                    current = proposals.get(key)
                    if current is None or confidence > current.confidence:
                        proposals[key] = EntityCandidate(
                            text=raw_text[start:token_end],
                            start=start,
                            end=token_end,
                            type=entity_type,
                            confidence=confidence,
                            source="phobert_nbest",
                            evidence={
                                "token_confidences": list(confidences),
                                "offline_proposal_only": True,
                            },
                        )
        ranked = sorted(
            proposals.values(),
            key=lambda item: (-item.confidence, item.start, item.end, item.type),
        )[: max(1, maximum_proposals)]
        return sorted(ranked, key=lambda item: (item.start, item.end, item.type))

    def _token_probabilities(self, raw_text: str):
        torch, tokenizer, model, device = self._runtime()
        windows = encode_with_word_offsets(
            tokenizer, raw_text, max_length=self.max_length, stride=self.stride
        )
        encoded = {
            "input_ids": torch.tensor([window["input_ids"] for window in windows]),
            "attention_mask": torch.tensor([window["attention_mask"] for window in windows]),
        }
        offsets = [window["offsets"] for window in windows]
        accumulated: dict[tuple[int, int], tuple[Any, int]] = {}
        with torch.no_grad():
            logits = model(**{key: value.to(device) for key, value in encoded.items()}).logits
            probabilities = torch.softmax(logits, dim=-1).cpu()
        id2label = {int(key): str(value) for key, value in model.config.id2label.items()}
        for row in range(probabilities.shape[0]):
            for column in range(probabilities.shape[1]):
                start, end = offsets[row][column]
                if start >= end:
                    continue
                current, count = accumulated.get(
                    (start, end), (torch.zeros(probabilities.shape[-1]), 0)
                )
                accumulated[(start, end)] = (current + probabilities[row, column], count + 1)
        averaged = {
            span: total / count for span, (total, count) in accumulated.items()
        }
        return torch, averaged, id2label

    def _runtime(self):
        if self._model is None:
            try:
                import torch
                from transformers import AutoModelForTokenClassification, AutoTokenizer
            except ImportError as exc:  # pragma: no cover - depends on optional environment.
                raise RuntimeError(
                    "Learned entity extraction requires the project's Python 3.12 full environment"
                ) from exc
            self._tokenizer = AutoTokenizer.from_pretrained(self.path, use_fast=False)
            self._model = AutoModelForTokenClassification.from_pretrained(self.path)
            device = "cuda" if self.device == "auto" and torch.cuda.is_available() else self.device
            if device == "auto":
                device = "cpu"
            self._model.to(device).eval()
            self._resolved_device = device
        import torch

        return torch, self._tokenizer, self._model, self._resolved_device


class TransformerAssertionClassifier:
    def __init__(self, config: dict[str, Any]):
        settings = config.get("assertion_model", {})
        self.enabled = bool(config.get("assertion", {}).get("use_classifier", False))
        self.required = bool(settings.get("required", self.enabled))
        self.path = validate_model_artifact(
            settings.get("path"), settings.get("sha256"), required=self.required
        ) if self.enabled else None
        self.thresholds = {
            name: float(settings.get("thresholds", {}).get(name, 0.5))
            for name in ASSERTION_ORDER
        }
        self.device = str(settings.get("device", "auto"))
        self._tokenizer = None
        self._model = None

    def predict(
        self, entity: Entity, raw_text: str, section_role: str
    ) -> tuple[list[str], float, dict[str, float]] | None:
        if not self.enabled or self.path is None:
            return None
        torch, tokenizer, model, device = self._runtime()
        sentence_start, sentence_end = find_sentence_span(raw_text, entity.start, entity.end)
        before = raw_text[sentence_start:entity.start]
        mention = raw_text[entity.start:entity.end]
        after = raw_text[entity.end:sentence_end]
        value = f"[SECTION={section_role}] {before} <m> {mention} </m> {after}"
        encoded = tokenizer(value, truncation=True, max_length=256, return_tensors="pt")
        with torch.no_grad():
            logits = model(**{key: item.to(device) for key, item in encoded.items()}).logits[0]
            probabilities = torch.sigmoid(logits).cpu().tolist()
        id2label = {int(key): str(label) for key, label in model.config.id2label.items()}
        probability_map = {
            id2label[index]: float(probability)
            for index, probability in enumerate(probabilities)
            if id2label.get(index) in self.thresholds
        }
        predicted = [
            id2label[index]
            for index, probability in enumerate(probabilities)
            if id2label.get(index) in self.thresholds
            and probability >= self.thresholds[id2label[index]]
        ]
        return (
            [name for name in ASSERTION_ORDER if name in predicted],
            max(probabilities, default=0.0),
            probability_map,
        )

    def _runtime(self):
        if self._model is None:
            try:
                import torch
                from transformers import AutoModelForSequenceClassification, AutoTokenizer
            except ImportError as exc:  # pragma: no cover
                raise RuntimeError("Assertion classifier requires the Python 3.12 full environment") from exc
            self._tokenizer = AutoTokenizer.from_pretrained(self.path, use_fast=True)
            self._model = AutoModelForSequenceClassification.from_pretrained(self.path)
            device = "cuda" if self.device == "auto" and torch.cuda.is_available() else self.device
            if device == "auto":
                device = "cpu"
            self._model.to(device).eval()
            self._resolved_device = device
        import torch

        return torch, self._tokenizer, self._model, self._resolved_device


class TransformerCandidateReranker:
    """Binary cross-encoder for ICD mention-context and KB concept text."""

    def __init__(self, config: dict[str, Any]):
        settings = config.get("candidate_model", {})
        self.enabled = bool(config.get("normalization", {}).get("use_cross_encoder", False))
        self.required = bool(settings.get("required", self.enabled))
        if self.enabled and self.required and not settings.get("sha256"):
            raise ValueError("candidate_model.sha256 is required in fail-closed mode")
        self.path = validate_model_artifact(
            settings.get("path"), settings.get("sha256"), required=self.required
        ) if self.enabled else None
        self.threshold = float(settings.get("threshold", 0.50))
        self._threshold_configured = "threshold" in settings
        self.thresholds = {
            str(key): float(value) for key, value in settings.get("thresholds", {}).items()
        }
        self.max_candidates = int(settings.get("max_candidates", 2))
        self.ambiguity_margin = float(settings.get("ambiguity_margin", 0.08))
        self._ambiguity_margin_configured = "ambiguity_margin" in settings
        self.ambiguity_margins = {
            str(key): float(value)
            for key, value in settings.get("ambiguity_margins", {}).items()
        }
        self.retrieval_pool = int(settings.get("retrieval_pool", 20))
        self.preserve_on_abstain = bool(settings.get("preserve_on_abstain", True))
        self.same_family_only = bool(settings.get("same_family_only", True))
        self.device = str(settings.get("device", "auto"))
        self._tokenizer = None
        self._model = None

    def rerank(self, entity: Entity, candidates: list[CandidateCode]) -> list[CandidateCode]:
        if not self.enabled or self.path is None or not candidates:
            return candidates
        torch, tokenizer, model, device = self._runtime()
        context = str(entity.evidence.get("context", entity.text))
        left = [f"{entity.text} [CTX] {context}"] * len(candidates)
        right = [
            " ".join(
                value for value in (
                    candidate.name,
                    str(candidate.metadata.get("description", "")),
                    str(candidate.evidence.get("matched_alias", "")),
                ) if value
            )
            for candidate in candidates
        ]
        encoded = tokenizer(
            left,
            right,
            truncation=True,
            max_length=256,
            padding=True,
            return_tensors="pt",
        )
        with torch.no_grad():
            logits = model(**{key: value.to(device) for key, value in encoded.items()}).logits
            if logits.shape[-1] == 1:
                probabilities = torch.sigmoid(logits[:, 0])
            else:
                probabilities = torch.softmax(logits, dim=-1)[:, -1]
        ranked: list[CandidateCode] = []
        all_scores: dict[str, float] = {}
        for candidate, probability in zip(candidates, probabilities.cpu().tolist(), strict=True):
            candidate.evidence["cross_encoder_probability"] = float(probability)
            candidate.evidence["pre_cross_encoder_score"] = candidate.score
            candidate.score = float(probability)
            candidate.source = f"{candidate.source}+cross_encoder"
            all_scores[candidate.code] = float(probability)
            threshold = self.thresholds.get(entity.type, self.threshold)
            if probability >= threshold:
                ranked.append(candidate)
        entity.evidence["candidate_reranker_scores"] = all_scores
        ranked.sort(key=lambda value: (-value.score, value.code))
        if not ranked:
            if self.preserve_on_abstain:
                candidates[0].evidence["cross_encoder_abstained"] = True
                return candidates[:1]
            return []
        top = ranked[0].score
        ambiguity_margin = self.ambiguity_margins.get(
            entity.type, self.ambiguity_margin
        )
        selected = [
            candidate for candidate in ranked[: self.max_candidates]
            if top - candidate.score <= ambiguity_margin
        ]
        if self.same_family_only and entity.type == "CHẨN_ĐOÁN" and selected:
            family = selected[0].code.split(".", 1)[0]
            selected = [item for item in selected if item.code.split(".", 1)[0] == family]
        if self.same_family_only and entity.type == ENTITY_DRUG and selected:
            family = _rx_candidate_family(selected[0])
            selected = [item for item in selected if _rx_candidate_family(item) == family]
        return selected

    def _runtime(self):
        if self._model is None:
            try:
                import torch
                from transformers import AutoModelForSequenceClassification, AutoTokenizer
            except ImportError as exc:  # pragma: no cover
                raise RuntimeError("Candidate reranker requires the Python 3.12 full environment") from exc
            self._tokenizer = AutoTokenizer.from_pretrained(self.path, use_fast=True)
            self._model = AutoModelForSequenceClassification.from_pretrained(self.path)
            if not self._threshold_configured and hasattr(
                self._model.config, "candidate_threshold"
            ):
                self.threshold = float(self._model.config.candidate_threshold)
            if not self.thresholds and hasattr(
                self._model.config, "candidate_thresholds"
            ):
                self.thresholds = dict(self._model.config.candidate_thresholds)
            if not self._ambiguity_margin_configured and hasattr(
                self._model.config, "candidate_ambiguity_margin"
            ):
                self.ambiguity_margin = float(
                    self._model.config.candidate_ambiguity_margin
                )
            if not self.ambiguity_margins and hasattr(
                self._model.config, "candidate_ambiguity_margins"
            ):
                self.ambiguity_margins = dict(
                    self._model.config.candidate_ambiguity_margins
                )
            device = "cuda" if self.device == "auto" and torch.cuda.is_available() else self.device
            if device == "auto":
                device = "cpu"
            self._model.to(device).eval()
            self._resolved_device = device
        import torch

        return torch, self._tokenizer, self._model, self._resolved_device


def _rx_candidate_family(candidate: CandidateCode) -> str:
    ingredient = str(candidate.metadata.get("ingredient", "")).strip().lower()
    if ingredient:
        return ingredient
    return str(candidate.name).strip().lower().split(" ", 1)[0]
