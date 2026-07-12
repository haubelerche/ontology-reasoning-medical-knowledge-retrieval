"""Deterministic submission packaging and run provenance."""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import sys
from typing import Any, Iterable
import zipfile

import yaml


ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)


def sha256_file(path: str | Path) -> str:
    digest = sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fingerprint_files(paths: Iterable[Path], *, root: Path) -> str:
    digest = sha256()
    for path in sorted(paths, key=lambda item: item.relative_to(root).as_posix()):
        relative = path.relative_to(root).as_posix().encode("utf-8")
        content = path.read_bytes()
        digest.update(len(relative).to_bytes(8, "big"))
        digest.update(relative)
        digest.update(len(content).to_bytes(8, "big"))
        digest.update(content)
    return digest.hexdigest()


def write_submission_zip(
    archive_path: str | Path,
    output_files: dict[str, Path],
) -> Path:
    """Write a byte-reproducible ZIP with JSON files under ``output/``."""

    target = Path(archive_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(
        target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
    ) as archive:
        for record_id in sorted(output_files, key=_natural_key):
            path = output_files[record_id]
            info = zipfile.ZipInfo(f"output/{path.name}", date_time=ZIP_TIMESTAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            info.create_system = 3
            archive.writestr(
                info,
                path.read_bytes(),
                compress_type=zipfile.ZIP_DEFLATED,
                compresslevel=9,
            )
    return target


def build_run_manifest(
    *,
    config_path: str | Path,
    resolved_config: dict[str, Any],
    input_dir: str | Path,
    output_dir: str | Path,
    run_result: Any,
    archive_path: str | Path | None = None,
) -> dict[str, Any]:
    input_root = Path(input_dir)
    output_root = Path(output_dir)
    input_files = list(input_root.glob("*.txt"))
    output_files = list(output_root.glob("*.json"))
    entity_counts: dict[str, int] = {}
    candidate_counts: dict[str, int] = {}
    for path in output_files:
        payload = json.loads(path.read_text(encoding="utf-8"))
        for item in payload:
            entity_type = str(item.get("type", ""))
            entity_counts[entity_type] = entity_counts.get(entity_type, 0) + 1
            if item.get("candidates"):
                candidate_counts[entity_type] = candidate_counts.get(entity_type, 0) + 1

    resources: dict[str, dict[str, Any]] = {}
    for name, configured_path in sorted(resolved_config.get("paths", {}).items()):
        path = Path(str(configured_path))
        if path.is_file():
            resources[name] = {
                "path": path.as_posix(),
                "bytes": path.stat().st_size,
                "sha256": sha256_file(path),
            }

    archive: dict[str, Any] | None = None
    if archive_path is not None and Path(archive_path).is_file():
        path = Path(archive_path)
        archive = {
            "path": path.as_posix(),
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        }

    result_payload = asdict(run_result) if is_dataclass(run_result) else dict(run_result)
    return {
        "schema_version": "run_manifest_v1",
        "revision": _git_revision(Path.cwd()),
        "config": {
            "path": Path(config_path).as_posix(),
            "resolved": resolved_config,
        },
        "input": {
            "directory": input_root.as_posix(),
            "files": len(input_files),
            "sha256": fingerprint_files(input_files, root=input_root),
        },
        "output": {
            "directory": output_root.as_posix(),
            "files": len(output_files),
            "sha256": fingerprint_files(output_files, root=output_root),
            "entities_by_type": dict(sorted(entity_counts.items())),
            "with_candidates_by_type": dict(sorted(candidate_counts.items())),
        },
        "archive": archive,
        "resources": resources,
        "runtime": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "llm_cache_mode": resolved_config.get("llm", {}).get("cache_mode"),
            "model": resolved_config.get("llm", {}).get("model"),
            "seed": resolved_config.get("runtime", {}).get("seed"),
        },
        "result": result_payload,
    }


def write_run_manifest(path: str | Path, manifest: dict[str, Any]) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        yaml.safe_dump(manifest, allow_unicode=True, sort_keys=True),
        encoding="utf-8",
    )
    return target


def _git_revision(root: Path) -> str | None:
    git_dir = root / ".git"
    head = git_dir / "HEAD"
    if not head.is_file():
        return os.environ.get("GIT_COMMIT")
    value = head.read_text(encoding="utf-8").strip()
    if not value.startswith("ref: "):
        return value
    reference = git_dir / value.removeprefix("ref: ")
    if reference.is_file():
        return reference.read_text(encoding="utf-8").strip()
    packed_refs = git_dir / "packed-refs"
    if packed_refs.is_file():
        ref_name = value.removeprefix("ref: ")
        for line in packed_refs.read_text(encoding="utf-8").splitlines():
            if line and not line.startswith(("#", "^")):
                revision, name = line.split(" ", 1)
                if name == ref_name:
                    return revision
    return os.environ.get("GIT_COMMIT")


def _natural_key(value: str) -> tuple[int, str]:
    return (int(value), value) if value.isdigit() else (10**9, value)
