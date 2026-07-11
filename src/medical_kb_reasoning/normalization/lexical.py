"""Read-only retrieval against the release SQLite FTS5 alias index."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from medical_kb_reasoning.utils.text import normalize_for_match

CodeSystem = Literal["ICD10", "RXNORM"]
_FTS_TOKEN_RE = re.compile(r"\w+", flags=re.UNICODE)


@dataclass(frozen=True)
class IndexHit:
    concept_id: str
    alias: str
    source: str
    confidence: float
    priority: int
    bm25_rank: float


class LexicalIndexSearcher:
    """Small deterministic adapter around the release's ``alias_fts`` table."""

    def __init__(self, index_path: str | Path):
        self.path = Path(index_path)
        if not self.path.is_file():
            raise FileNotFoundError(f"Lexical index does not exist: {self.path}")

    @classmethod
    def from_config(
        cls,
        config: dict[str, Any],
        *,
        required: bool | None = None,
    ) -> "LexicalIndexSearcher | None":
        normalization = config.get("normalization", {})
        is_required = (
            bool(normalization.get("require_lexical_index", False))
            if required is None
            else required
        )
        value = config.get("paths", {}).get("lexical_index")
        if not value or not Path(value).is_file():
            if is_required:
                raise FileNotFoundError(
                    f"Required lexical index is missing: lexical_index={value!r}. "
                    "Install the kb_20260710_v001 release payload into the repository root."
                )
            return None
        searcher = cls(value)
        searcher.validate()
        return searcher

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def validate(self) -> int:
        with self.connect() as connection:
            schema = connection.execute(
                "SELECT sql FROM sqlite_master WHERE name = 'alias_fts'"
            ).fetchone()
            if schema is None or "fts5" not in str(schema["sql"]).lower():
                raise RuntimeError(
                    f"Lexical index has no FTS5 alias_fts table: {self.path}"
                )
            row_count = int(connection.execute("SELECT COUNT(*) FROM alias_fts").fetchone()[0])
        if row_count <= 0:
            raise RuntimeError(f"Lexical index is empty: {self.path}")
        return row_count

    def search(self, system: CodeSystem, query: str, top_k: int) -> list[IndexHit]:
        if system not in {"ICD10", "RXNORM"}:
            raise ValueError(f"Unsupported code system: {system}")
        if top_k <= 0:
            return []
        match_query = _as_fts_phrase(query)
        if not match_query:
            return []
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT concept_id, alias, source, confidence, priority,
                       bm25(alias_fts) AS bm25_rank
                FROM alias_fts
                WHERE alias_fts MATCH ? AND system = ?
                ORDER BY priority DESC, confidence DESC, bm25_rank ASC, concept_id ASC
                LIMIT ?
                """,
                (match_query, system, int(top_k)),
            ).fetchall()
        return [
            IndexHit(
                concept_id=str(row["concept_id"]),
                alias=str(row["alias"]),
                source=str(row["source"]),
                confidence=float(row["confidence"]),
                priority=int(row["priority"]),
                bm25_rank=float(row["bm25_rank"]),
            )
            for row in rows
        ]


def _as_fts_phrase(query: str) -> str:
    normalized = normalize_for_match(query, fold_diacritics=False)
    tokens = _FTS_TOKEN_RE.findall(normalized)
    if not tokens:
        return ""
    return '"' + " ".join(tokens).replace('"', " ") + '"'
