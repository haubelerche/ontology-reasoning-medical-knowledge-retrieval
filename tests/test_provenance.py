from __future__ import annotations

import json
from pathlib import Path

from medical_kb_reasoning.provenance import sha256_file, write_submission_zip


def test_submission_zip_is_byte_reproducible(tmp_path: Path) -> None:
    output = tmp_path / "output"
    output.mkdir()
    one = output / "1.json"
    two = output / "2.json"
    one.write_text(json.dumps([], ensure_ascii=False), encoding="utf-8")
    two.write_text(json.dumps([{"text": "ho"}], ensure_ascii=False), encoding="utf-8")
    files = {"2": two, "1": one}

    first = write_submission_zip(tmp_path / "first.zip", files)
    first_hash = sha256_file(first)
    one.touch()
    two.touch()
    second = write_submission_zip(tmp_path / "second.zip", files)

    assert sha256_file(second) == first_hash
