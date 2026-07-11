"""Knowledge-base ingestion for ICD and RxNorm concepts."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from medical_kb_reasoning.utils.text import normalize_for_match


@dataclass
class ICDConcept:
    code: str
    canonical_name: str = ""
    aliases: list[str] = field(default_factory=list)
    parent_code: str | None = None
    chapter: str | None = None
    description: str | None = None
    active: bool = True

    @property
    def all_aliases(self) -> list[str]:
        return _unique_nonempty([self.canonical_name, *(self.aliases or [])])


@dataclass
class RxNormConcept:
    rxcui: str
    name: str = ""
    aliases: list[str] = field(default_factory=list)
    tty: str | None = None
    ingredient: str | None = None
    brand: str | None = None
    strength: str | None = None
    dose_form: str | None = None
    route: str | None = None
    active: bool = True

    @property
    def all_aliases(self) -> list[str]:
        return _unique_nonempty(
            [
                self.name,
                self.ingredient or "",
                self.brand or "",
                *(self.aliases or []),
            ]
        )


@dataclass
class KnowledgeBase:
    icd: dict[str, ICDConcept] = field(default_factory=dict)
    rxnorm: dict[str, RxNormConcept] = field(default_factory=dict)
    icd_alias_to_codes: dict[str, set[str]] = field(default_factory=dict)
    rxnorm_alias_to_codes: dict[str, set[str]] = field(default_factory=dict)

    @property
    def icd_codes(self) -> set[str]:
        return set(self.icd)

    @property
    def rxnorm_codes(self) -> set[str]:
        return set(self.rxnorm)


def load_knowledge_base(config: dict[str, Any]) -> KnowledgeBase:
    paths = config.get("paths", {})
    normalization = config.get("normalization", {})
    require_kb = bool(normalization.get("require_kb", False))
    if require_kb:
        _require_paths(
            paths,
            ("icd_kb", "rxnorm_kb", "icd_aliases", "rxnorm_aliases"),
            resource_name="knowledge base",
        )
    kb = KnowledgeBase()

    for concept in _load_icd_concepts(paths.get("icd_kb")):
        if concept.active:
            kb.icd[concept.code] = concept

    for concept in _load_rxnorm_concepts(paths.get("rxnorm_kb")):
        if concept.active:
            kb.rxnorm[concept.rxcui] = concept

    _apply_alias_file(kb.icd, paths.get("icd_aliases"), code_field="code")
    _apply_alias_file(kb.rxnorm, paths.get("rxnorm_aliases"), code_field="rxcui")

    kb.icd_alias_to_codes = _build_icd_alias_index(kb.icd.values())
    kb.rxnorm_alias_to_codes = _build_rxnorm_alias_index(kb.rxnorm.values())
    if require_kb and (not kb.icd or not kb.rxnorm):
        raise RuntimeError(
            "Required knowledge base is empty after loading: "
            f"icd_concepts={len(kb.icd)} rxnorm_concepts={len(kb.rxnorm)}"
        )
    return kb


def _require_paths(
    paths: dict[str, Any],
    keys: tuple[str, ...],
    *,
    resource_name: str,
) -> None:
    missing = []
    for key in keys:
        value = paths.get(key)
        if not value or not Path(value).is_file():
            missing.append(f"{key}={value!r}")
    if missing:
        raise FileNotFoundError(
            f"Required {resource_name} files are missing: {', '.join(missing)}. "
            "Install the kb_20260710_v001 release payload into the repository root."
        )


def _load_icd_concepts(path_value: str | None) -> list[ICDConcept]:
    rows = _load_rows(path_value)
    concepts = []
    for row in rows:
        code = _str(row.get("code") or row.get("icd_code") or row.get("id"))
        if not code:
            continue
        concepts.append(
            ICDConcept(
                code=code,
                canonical_name=_str(
                    row.get("canonical_name")
                    or row.get("name")
                    or row.get("vi_name")
                    or row.get("en_name")
                ),
                aliases=_coerce_aliases(row.get("aliases") or row.get("alias")),
                parent_code=_nullable_str(row.get("parent_code")),
                chapter=_nullable_str(row.get("chapter")),
                description=_nullable_str(row.get("description")),
                active=_coerce_bool(row.get("active"), default=True),
            )
        )
    return concepts


def _load_rxnorm_concepts(path_value: str | None) -> list[RxNormConcept]:
    rows = _load_rows(path_value)
    concepts = []
    for row in rows:
        rxcui = _str(row.get("rxcui") or row.get("code") or row.get("id"))
        if not rxcui:
            continue
        concepts.append(
            RxNormConcept(
                rxcui=rxcui,
                name=_str(row.get("name") or row.get("canonical_name")),
                aliases=_coerce_aliases(row.get("aliases") or row.get("alias")),
                tty=_nullable_str(row.get("tty")),
                ingredient=_nullable_str(row.get("ingredient")),
                brand=_nullable_str(row.get("brand")),
                strength=_nullable_str(row.get("strength")),
                dose_form=_nullable_str(row.get("dose_form")),
                route=_nullable_str(row.get("route")),
                active=_coerce_bool(row.get("active"), default=True),
            )
        )
    return concepts


def _load_rows(path_value: str | None) -> list[dict[str, Any]]:
    if not path_value:
        return []
    path = Path(path_value)
    if not path.exists():
        return []
    suffix = path.suffix.lower()
    if suffix == ".jsonl":
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else list(data.values())
    if suffix == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle))
    if suffix == ".parquet":
        try:
            import pandas as pd
        except ImportError as exc:
            raise RuntimeError("Reading parquet KB files requires pandas/pyarrow") from exc
        return pd.read_parquet(path).to_dict(orient="records")
    raise ValueError(f"Unsupported KB file type: {path}")


def _apply_alias_file(concepts: dict[str, Any], path_value: str | None, *, code_field: str) -> None:
    for row in _load_rows(path_value):
        code = _str(row.get(code_field) or row.get("code") or row.get("rxcui"))
        alias = _str(row.get("alias") or row.get("name"))
        if code in concepts and alias:
            concepts[code].aliases.append(alias)


def _build_icd_alias_index(concepts: Iterable[ICDConcept]) -> dict[str, set[str]]:
    index: dict[str, set[str]] = {}
    for concept in concepts:
        for alias in concept.all_aliases:
            _add_alias(index, alias, concept.code)
    return index


def _build_rxnorm_alias_index(concepts: Iterable[RxNormConcept]) -> dict[str, set[str]]:
    index: dict[str, set[str]] = {}
    for concept in concepts:
        for alias in concept.all_aliases:
            _add_alias(index, alias, concept.rxcui)
    return index


def _add_alias(index: dict[str, set[str]], alias: str, code: str) -> None:
    for fold in (False, True):
        normalized = normalize_for_match(alias, fold_diacritics=fold)
        if normalized:
            index.setdefault(normalized, set()).add(code)


def _coerce_aliases(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [alias for item in value if (alias := _str(item))]
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return []
        if stripped.startswith("["):
            try:
                parsed = json.loads(stripped)
            except json.JSONDecodeError:
                parsed = None
            if isinstance(parsed, list):
                return [alias for item in parsed if (alias := _str(item))]
        return [part.strip() for part in stripped.split("|") if part.strip()]
    return [_str(value)]


def _coerce_bool(value: Any, *, default: bool) -> bool:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() not in {"0", "false", "no", "inactive"}


def _nullable_str(value: Any) -> str | None:
    text = _str(value)
    return text or None


def _str(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _unique_nonempty(values: Iterable[str]) -> list[str]:
    result = []
    seen = set()
    for value in values:
        text = _str(value)
        if text and text not in seen:
            result.append(text)
            seen.add(text)
    return result
