"""Run a demo case (demo/cases/<id>.json) with or without the meter."""
from __future__ import annotations

import json
from pathlib import Path

from agentmeter import Meter
from agentmeter.config import ROOT
from demo_agents import loop, scripted
from demo_agents.models.mock import MockModel

CASES = ROOT / "demo" / "cases"
ORDER = ["search_loop", "retry_storm", "context_blowup", "healthy", "ping_pong", "no_progress",
         "heeds_warning", "healthy_long"]


def list_cases() -> list[dict]:
    cases = [json.loads(p.read_text()) for p in CASES.glob("*.json")]
    rank = {c: i for i, c in enumerate(ORDER)}
    return sorted(cases, key=lambda c: (rank.get(c["id"], 99), c["id"]))


def load_case(case_id: str) -> dict:
    p = CASES / f"{Path(str(case_id)).name}.json"
    if not case_id or not p.exists():
        raise LookupError(f"unknown case {case_id!r}")
    return json.loads(p.read_text())


def run_case(case_id: str, *, enforce: bool = True, write: bool = True, on_event=None) -> dict:
    """Run one scripted case. enforce=False runs the same agent unmetered (the meter only observes)."""
    case = load_case(case_id)
    agent = scripted.build(case["agent"])
    clock = loop.SimClock()
    meter = Meter.from_config(case.get("budget", "default"), task=agent.task, scenario=case["id"],
                              model=agent.model_id, enforce=enforce, clock=clock, on_event=on_event,
                              run_id=None if enforce else f"{case['id']}-unmetered")
    conv = loop.Conversation(agent.system, agent.task, agent.system_tokens)
    extra = {"case": {k: case.get(k) for k in ("id", "title", "expect", "max_iterations")}}
    return loop.run(MockModel(agent), agent.call_tool, conv, meter, max_iterations=case["max_iterations"],
                    clock=clock, write=write, extra=extra)


def outcome_matches(case: dict, receipt: dict) -> bool:
    """Did the metered run end the way the case says it should (`expect`)?"""
    exp = case["expect"]
    if exp.startswith("trip:"):
        return receipt["status"] == f"stopped:{exp[5:]}"
    return receipt["status"] == exp
