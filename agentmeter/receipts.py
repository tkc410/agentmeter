"""One JSON receipt per run: receipts/<run_id>.json (AGENTMETER_RECEIPTS overrides the directory)."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from agentmeter.config import ROOT


def receipts_dir() -> Path:
    d = Path(os.environ.get("AGENTMETER_RECEIPTS") or ROOT / "receipts")
    d.mkdir(parents=True, exist_ok=True)
    return d


def write(receipt: dict, name: str | None = None) -> Path:
    p = receipts_dir() / f"{name or receipt['run_id']}.json"
    p.write_text(json.dumps(receipt, indent=2, default=str) + "\n")
    return p


def list_runs() -> list[Path]:
    files = [p for p in receipts_dir().glob("*.json") if not p.stem.startswith("bench")]
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)


def load(run_id: str = "latest") -> dict:
    if run_id == "latest":
        runs = list_runs()
        if not runs:
            raise FileNotFoundError("no receipts yet; run `make demo` first")
        return json.loads(runs[0].read_text())
    safe = re.sub(r"[^\w.-]", "", run_id)
    p = receipts_dir() / f"{safe}.json"
    if not p.exists():
        raise FileNotFoundError(f"no receipt {safe!r} in {receipts_dir()}")
    return json.loads(p.read_text())
