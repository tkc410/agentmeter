"""A tiny reference agent loop with meter hooks. Framework-agnostic on purpose: any loop that can
report a step and ask `allow_next()` can be metered the same way.

    for each iteration:
        reply = model.complete(conversation)      -> meter.model_call(...)
        if reply is a final answer: done
        ask meter.allow_next()                    (warn: add the note; stop: end; summary: one last call)
        for each tool call in reply:
            run the tool                          -> meter.tool_call(...)
            ask meter.allow_next()
"""
from __future__ import annotations

import time

from demo_agents.models.base import estimate_tokens


class SimClock:
    """Deterministic clock for scripted runs: advances by each step's simulated latency."""

    def __init__(self):
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class RealClock:
    def __call__(self) -> float:
        return time.monotonic()

    def advance(self, seconds: float) -> None:
        pass


class Conversation:
    """Messages plus a running token count (the context the next model call will carry)."""

    def __init__(self, system: str, task: str, system_tokens: int | None = None):
        self.messages = [{"role": "system", "content": system, "tokens": system_tokens or estimate_tokens(system)},
                         {"role": "user", "content": task, "tokens": estimate_tokens(task)}]
        self.notes: list[str] = []

    @property
    def tokens(self) -> int:
        return sum(m["tokens"] for m in self.messages)

    def add(self, role: str, content: str, tokens: int | None = None) -> None:
        self.messages.append({"role": role, "content": content, "tokens": tokens if tokens is not None else estimate_tokens(content)})

    def add_note(self, note: str) -> None:
        self.notes.append(note)
        self.add("user", note)

    def tool_results(self) -> list[dict]:
        return [m for m in self.messages if m["role"] == "tool"]


def run(model, call_tool, conv: Conversation, meter, *, max_iterations: int = 25, clock=None,
        write: bool = True, extra: dict | None = None) -> dict:
    """Run the agent until it answers, the meter stops it, or max_iterations. Returns the receipt."""
    clock = clock or RealClock()
    answer = None
    status = None

    def gate() -> bool:
        nonlocal answer
        d = meter.allow_next()
        if d.action == "warn":
            conv.add_note(d.note)
            return True
        if d.allow:
            return True
        if d.action == "stop_with_summary":
            conv.add("user", d.note)
            r = model.summarize(conv)
            clock.advance(r.latency_s)
            meter.model_call(r.model_id, r.tokens_in, r.tokens_out, context_tokens=r.tokens_in, text=r.final, final=True)
            answer = r.final
        return False

    for _ in range(max_iterations):
        r = model.complete(conv)
        clock.advance(r.latency_s)
        meter.model_call(r.model_id, r.tokens_in, r.tokens_out, context_tokens=r.tokens_in, text=r.text)
        conv.add("assistant", r.text, r.tokens_out)
        if r.final is not None:
            answer = r.final
            break
        if not gate():
            break
        stopped = False
        for name, args in r.calls:
            res = call_tool(name, args, conv)
            clock.advance(res.latency_s)
            meter.tool_call(name, args, result=None if res.error else res.content, error=res.error, latency_s=res.latency_s)
            conv.add("tool", res.error or res.content, res.tokens)
            if not gate():
                stopped = True
                break
        if stopped:
            break
    else:
        status = "stopped:max_iterations"
    return meter.finish(answer, status, write=write, extra=extra)
