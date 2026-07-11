from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from medical_kb_reasoning.config import load_config
from medical_kb_reasoning.normalization import LexicalIndexSearcher, load_knowledge_base


def test_required_kb_path_fails_fast(tmp_path: Path) -> None:
    config = {
        "normalization": {"require_kb": True},
        "paths": {
            "icd_kb": str(tmp_path / "missing-icd.jsonl"),
            "rxnorm_kb": str(tmp_path / "missing-rxnorm.jsonl"),
            "icd_aliases": str(tmp_path / "missing-icd-aliases.jsonl"),
            "rxnorm_aliases": str(tmp_path / "missing-rxnorm-aliases.jsonl"),
        },
    }

    with pytest.raises(FileNotFoundError, match="Required knowledge base files are missing"):
        load_knowledge_base(config)


def test_release_resources_load_nonempty() -> None:
    kb = load_knowledge_base(load_config("configs/baseline.yaml"))

    assert len(kb.icd) > 10_000
    assert len(kb.rxnorm) > 50_000
    assert kb.icd_alias_to_codes
    assert kb.rxnorm_alias_to_codes


def test_lexical_index_schema_and_search(tmp_path: Path) -> None:
    index_path = tmp_path / "index.sqlite"
    with sqlite3.connect(index_path) as connection:
        connection.execute(
            """
            CREATE VIRTUAL TABLE alias_fts USING fts5(
                system UNINDEXED,
                concept_id UNINDEXED,
                alias,
                alias_norm,
                source UNINDEXED,
                confidence UNINDEXED,
                priority UNINDEXED,
                tokenize='unicode61 remove_diacritics 2'
            )
            """
        )
        connection.execute(
            "INSERT INTO alias_fts VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("ICD10", "I10", "tăng huyết áp", "tang huyet ap", "manual_vi_seed", 0.9, 90),
        )

    searcher = LexicalIndexSearcher(index_path)
    assert searcher.validate() == 1
    hits = searcher.search("ICD10", "tăng huyết áp", 3)

    assert len(hits) == 1
    assert hits[0].concept_id == "I10"
    assert hits[0].alias == "tăng huyết áp"
    assert hits[0].confidence == pytest.approx(0.9)
    assert hits[0].priority == 90
