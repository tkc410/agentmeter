"""Config loading. Everything lives in config/*.yaml; AGENTMETER_CONFIG points elsewhere."""
from __future__ import annotations

import copy
import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def config_dir() -> Path:
    return Path(os.environ.get("AGENTMETER_CONFIG") or ROOT / "config")


def load_yaml(name: str) -> dict:
    p = config_dir() / name
    with p.open() as f:
        return yaml.safe_load(f) or {}


def budgets(profile: str = "default") -> dict:
    """The `default` profile with `profile`'s overrides applied (per_tool merged key by key)."""
    table = load_yaml("budgets.yaml")
    if profile not in table:
        raise KeyError(f"unknown budget profile {profile!r} (have: {', '.join(table)})")
    out = copy.deepcopy(table["default"])
    for k, v in (table.get(profile) or {}).items():
        if k == "per_tool":
            out.setdefault("per_tool", {}).update(v or {})
        else:
            out[k] = v
    return out


def detectors() -> dict:
    return load_yaml("detectors.yaml")


def pricing() -> dict:
    return load_yaml("pricing.yaml")
