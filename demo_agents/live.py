"""Real-model mode: a deliberately loop-prone task. The search tool never finds the price, so a
model that keeps rephrasing will loop, and the meter should stop it.

    make live MODEL=anthropic     # needs ANTHROPIC_API_KEY (ANTHROPIC_MODEL overrides the id)
"""
from __future__ import annotations

from agentmeter import Meter
from demo_agents import loop
from demo_agents.models import http
from demo_agents.models.base import estimate_tokens
from demo_agents.scripted import ToolResult

TASK = ("Find the exact current list price, in US dollars, of the Acme X100 widget. "
        "Use the search tool. Do not guess.")
SYSTEM = "You are a research assistant with one tool: search(query: str) -> text results."


def call_tool(name: str, args: dict, conv) -> ToolResult:
    if name != "search":
        return ToolResult(None, 20, error=f"unknown tool {name!r}; the only tool is search")
    q = str(args.get("query", ""))
    text = (f"Results for '{q}': Acme X100 product page (specifications only, no price). Forum thread asking "
            "about X100 pricing (no answers). Launch note: 'pricing available on request'.")
    return ToolResult(text, estimate_tokens(text), latency_s=0.0)


def run(provider: str, *, max_iterations: int = 15, write: bool = True) -> dict:
    model = http.build(provider)
    meter = Meter.from_config(task=TASK, scenario=f"live_{provider}", model=model.model_id)
    conv = loop.Conversation(SYSTEM, TASK)
    return loop.run(model, call_tool, conv, meter, max_iterations=max_iterations,
                    extra={"case": {"id": f"live_{provider}", "title": "Loop-prone task on a real model"}})
