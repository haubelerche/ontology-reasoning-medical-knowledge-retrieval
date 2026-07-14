"""Hash-locked offline proposal provider for release-time structured selection."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from medical_kb_reasoning.constants import ENTITY_TYPES
from medical_kb_reasoning.modeling import sha256_path
from medical_kb_reasoning.schemas import EntityCandidate, Record


class OfflineProposalProvider:
    def __init__(self, config: dict[str, Any]):
        settings = config.get("offline_proposals", {})
        self.enabled = bool(settings.get("enabled", False))
        self.sources: list[tuple[str, Path]] = []
        if not self.enabled:
            return
        configured = settings.get("sources", [])
        if not isinstance(configured, list) or not configured:
            raise ValueError("offline_proposals.sources is required when enabled")
        for item in configured:
            if not isinstance(item, dict):
                raise ValueError("Each offline proposal source must be a mapping")
            name = str(item.get("name", "")).strip()
            path = Path(str(item.get("path", "")))
            expected = str(item.get("sha256", "")).lower()
            if not name or not path.is_dir():
                raise FileNotFoundError(f"Offline proposal source is missing: {name} {path}")
            if not expected or expected == "__unmaterialized__":
                raise ValueError(f"Offline proposal source hash is not materialized: {name}")
            actual = sha256_path(path)
            if actual.lower() != expected:
                raise RuntimeError(
                    f"Offline proposal source hash mismatch for {name}: {actual} != {expected}"
                )
            self.sources.append((name, path))

    def extract(self, record: Record) -> list[EntityCandidate]:
        if not self.enabled:
            return []
        proposals: dict[tuple[int, int, str, str], EntityCandidate] = {}
        for configured_name, root in self.sources:
            path = root / f"{record.record_id}.json"
            if not path.is_file():
                raise FileNotFoundError(
                    f"Offline proposal source {configured_name} lacks record {record.record_id}"
                )
            payload = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(payload, list):
                raise ValueError(f"Offline proposal payload must be a list: {path}")
            for item in payload:
                start, end = (int(value) for value in item["position"])
                entity_type = str(item.get("type", ""))
                if entity_type not in ENTITY_TYPES:
                    continue
                text = str(item.get("text", ""))
                if not 0 <= start < end <= len(record.text) or record.text[start:end] != text:
                    raise ValueError(
                        f"Offline proposal span mismatch: source={configured_name} record={record.record_id}"
                    )
                source = str(item.get("proposal_source") or configured_name)
                key = (start, end, entity_type, source)
                proposals[key] = EntityCandidate(
                    text=text,
                    start=start,
                    end=end,
                    type=entity_type,
                    confidence=float(item.get("confidence", 0.5)),
                    source=source,
                    evidence={
                        "offline_proposal": True,
                        "offline_source": configured_name,
                    },
                )
        return sorted(
            proposals.values(), key=lambda item: (item.start, item.end, item.type, item.source)
        )
