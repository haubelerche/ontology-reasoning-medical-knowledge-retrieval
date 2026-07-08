"""Batch record loading and JSON writing."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from medical_kb_reasoning.schemas import Record


def load_record(path: str | Path, *, encoding: str = "utf-8") -> Record:
    input_path = Path(path)
    text = input_path.read_text(encoding=encoding)
    return Record(record_id=input_path.stem, text=text, path=input_path)


def load_records(input_dir: str | Path, *, encoding: str = "utf-8") -> list[Record]:
    root = Path(input_dir)
    if not root.exists():
        raise FileNotFoundError(f"Input directory does not exist: {root}")
    files = sorted(root.glob("*.txt"), key=lambda item: natural_record_key(item.stem))
    return [load_record(path, encoding=encoding) for path in files]


def natural_record_key(record_id: str) -> tuple[int, str]:
    return (0, f"{int(record_id):012d}") if record_id.isdigit() else (1, record_id)


def write_json(path: str | Path, payload: Any, *, pretty: bool = True) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        if pretty:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        else:
            json.dump(payload, handle, ensure_ascii=False, separators=(",", ":"))
        handle.write("\n")


def read_json(path: str | Path) -> Any:
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)

