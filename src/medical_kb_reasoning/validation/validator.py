"""Strict final output validation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from medical_kb_reasoning.constants import (
    ASSERTION_ALLOWED_TYPES,
    ASSERTION_ORDER,
    ASSERTION_TYPES,
    ENTITY_DIAGNOSIS,
    ENTITY_DRUG,
    ENTITY_TYPES,
    FINAL_OUTPUT_FIELDS,
)


class ValidationError(ValueError):
    """Raised when final JSON output violates the submission contract."""


@dataclass(frozen=True)
class CodeSets:
    icd_codes: set[str]
    rxnorm_codes: set[str]


def validate_output_items(
    raw_text: str,
    items: list[dict],
    *,
    icd_codes: Iterable[str] | None = None,
    rxnorm_codes: Iterable[str] | None = None,
    output_position_mode: str = "end_inclusive",
    strict_fields: bool = True,
) -> None:
    if not isinstance(items, list):
        raise ValidationError("Output root must be a list")

    codes = CodeSets(set(icd_codes or []), set(rxnorm_codes or []))
    seen: set[tuple[str, int, int, str]] = set()

    for index, item in enumerate(items):
        _validate_item_type(item, index)
        if strict_fields and set(item) != FINAL_OUTPUT_FIELDS:
            raise ValidationError(f"Item {index} has invalid fields: {sorted(item)}")
        missing = FINAL_OUTPUT_FIELDS - set(item)
        if missing:
            raise ValidationError(f"Item {index} is missing fields: {sorted(missing)}")

        text = _expect_type(item["text"], str, index, "text")
        position = _expect_type(item["position"], list, index, "position")
        entity_type = _expect_type(item["type"], str, index, "type")
        assertions = _expect_type(item["assertions"], list, index, "assertions")
        candidates = _expect_type(item["candidates"], list, index, "candidates")

        start, end = _validate_position(raw_text, text, position, index, output_position_mode)
        _validate_entity_type(entity_type, index)
        _validate_assertions(assertions, entity_type, index)
        _validate_candidates(candidates, entity_type, codes, index)

        key = (text, start, end, entity_type)
        if key in seen:
            raise ValidationError(f"Duplicate item at index {index}: {key}")
        seen.add(key)


def _validate_item_type(item: object, index: int) -> None:
    if not isinstance(item, dict):
        raise ValidationError(f"Item {index} must be a dict")


def _expect_type(value: object, expected_type: type, index: int, field: str):
    if not isinstance(value, expected_type):
        raise ValidationError(f"Item {index}.{field} must be {expected_type.__name__}")
    return value


def _validate_position(
    raw_text: str,
    text: str,
    position: list,
    index: int,
    output_position_mode: str,
) -> tuple[int, int]:
    if len(position) != 2 or not all(isinstance(item, int) for item in position):
        raise ValidationError(f"Item {index}.position must be a list of two integers")
    start, end = position

    if output_position_mode == "end_inclusive":
        if not (0 <= start <= end < len(raw_text)):
            raise ValidationError(f"Item {index}.position is out of bounds: {position}")
        substring = raw_text[start : end + 1]
    elif output_position_mode == "end_exclusive":
        if not (0 <= start < end <= len(raw_text)):
            raise ValidationError(f"Item {index}.position is out of bounds: {position}")
        substring = raw_text[start:end]
    else:
        raise ValidationError(f"Unsupported output position mode: {output_position_mode}")

    if substring != text:
        raise ValidationError(
            f"Item {index}.text does not match raw text at {position}: {substring!r} != {text!r}"
        )
    return start, end


def _validate_entity_type(entity_type: str, index: int) -> None:
    if entity_type not in ENTITY_TYPES:
        raise ValidationError(f"Item {index}.type is invalid: {entity_type}")


def _validate_assertions(assertions: list, entity_type: str, index: int) -> None:
    if not all(isinstance(item, str) for item in assertions):
        raise ValidationError(f"Item {index}.assertions must contain strings only")
    if len(assertions) != len(set(assertions)):
        raise ValidationError(f"Item {index}.assertions contains duplicates")
    invalid = set(assertions) - ASSERTION_TYPES
    if invalid:
        raise ValidationError(f"Item {index}.assertions contains invalid values: {sorted(invalid)}")
    if entity_type not in ASSERTION_ALLOWED_TYPES and assertions:
        raise ValidationError(f"Item {index}.assertions is not allowed for type {entity_type}")
    order = {name: idx for idx, name in enumerate(ASSERTION_ORDER)}
    if assertions != sorted(assertions, key=lambda item: order.get(item, 999)):
        raise ValidationError(f"Item {index}.assertions is not sorted deterministically")


def _validate_candidates(candidates: list, entity_type: str, codes: CodeSets, index: int) -> None:
    if not all(isinstance(item, str) for item in candidates):
        raise ValidationError(f"Item {index}.candidates must contain strings only")
    if len(candidates) != len(set(candidates)):
        raise ValidationError(f"Item {index}.candidates contains duplicates")

    if entity_type == ENTITY_DIAGNOSIS:
        invalid = [code for code in candidates if code not in codes.icd_codes]
        if invalid:
            raise ValidationError(f"Item {index}.candidates contains non-ICD codes: {invalid}")
    elif entity_type == ENTITY_DRUG:
        invalid = [code for code in candidates if code not in codes.rxnorm_codes]
        if invalid:
            raise ValidationError(f"Item {index}.candidates contains non-RxNorm codes: {invalid}")
    elif candidates:
        raise ValidationError(f"Item {index}.candidates must be empty for type {entity_type}")

