from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Package a complete output directory for submission.")
    parser.add_argument("--input_dir", required=True)
    parser.add_argument("--output_dir", required=True)
    parser.add_argument("--archive", default="output.zip")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    expected = {path.stem for path in Path(args.input_dir).glob("*.txt")}
    output_files = {path.stem: path for path in Path(args.output_dir).glob("*.json")}
    missing = sorted(expected - output_files.keys(), key=_numeric_sort_key)
    extra = sorted(output_files.keys() - expected, key=_numeric_sort_key)
    if missing or extra:
        raise SystemExit(f"Output file set mismatch: missing={missing} extra={extra}")

    for record_id, path in output_files.items():
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise SystemExit(f"Output must be a JSON list: {record_id}.json")

    archive_path = Path(args.archive)
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for record_id in sorted(expected, key=_numeric_sort_key):
            path = output_files[record_id]
            archive.write(path, arcname=f"output/{path.name}")

    with zipfile.ZipFile(archive_path) as archive:
        names = archive.namelist()
        expected_names = {
            f"output/{record_id}.json" for record_id in expected
        }
        if set(names) != expected_names:
            raise SystemExit(
                "Archive structure is invalid: "
                f"missing={sorted(expected_names - set(names))} "
                f"extra={sorted(set(names) - expected_names)}"
            )
    print(f"archive={archive_path} files={len(expected)} bytes={archive_path.stat().st_size}")
    return 0


def _numeric_sort_key(value: str) -> tuple[int, str]:
    return (int(value), value) if value.isdigit() else (10**9, value)


if __name__ == "__main__":
    raise SystemExit(main())
