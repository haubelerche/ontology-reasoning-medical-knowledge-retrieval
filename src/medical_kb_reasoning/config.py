"""Configuration loading with lightweight support for Hydra-style defaults."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge dictionaries without mutating inputs."""

    result = deepcopy(base)
    for key, value in override.items():
        if key == "defaults":
            continue
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result


def load_yaml(path: str | Path) -> dict[str, Any]:
    with Path(path).open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Config file must contain a mapping: {path}")
    return data


def load_config(config_path: str | Path = "configs/baseline.yaml") -> dict[str, Any]:
    return _load_with_defaults(Path(config_path), seen=set())


def _load_with_defaults(path: Path, *, seen: set[Path]) -> dict[str, Any]:
    resolved = path.resolve()
    if resolved in seen:
        chain = " -> ".join(str(item) for item in [*seen, resolved])
        raise ValueError(f"Circular config defaults detected: {chain}")
    seen = {*seen, resolved}
    config = load_yaml(path)
    merged: dict[str, Any] = {}
    for default in config.get("defaults", []) or []:
        if isinstance(default, str):
            default_path = path.parent / f"{default}.yaml"
            merged = deep_merge(merged, _load_with_defaults(default_path, seen=seen))
        elif isinstance(default, dict):
            for _, value in default.items():
                default_path = path.parent / f"{value}.yaml"
                merged = deep_merge(merged, _load_with_defaults(default_path, seen=seen))

    return deep_merge(merged, config)


def config_get(config: dict[str, Any], dotted_key: str, default: Any = None) -> Any:
    current: Any = config
    for part in dotted_key.split("."):
        if not isinstance(current, dict) or part not in current:
            return default
        current = current[part]
    return current
