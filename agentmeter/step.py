"""Data passed between the agent loop and the meter."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Step:
    """One model call or tool call, as reported by the agent loop. The meter fills the last block."""
    kind: str                       # "model" | "tool"
    name: str                       # model id or tool name
    args: dict | None = None        # tool arguments
    result: Any = None              # tool result (or model text)
    error: str | None = None        # tool error message, if the call failed
    error_class: str | None = None  # optional caller-supplied error class (else derived from `error`)
    tokens_in: int = 0
    tokens_out: int = 0
    context_tokens: int | None = None  # model calls: size of the context sent (defaults to tokens_in)
    latency_s: float = 0.0
    final: bool = False             # the closing "answer with what you have" call
    # filled in by the meter
    index: int = 0
    cost_usd: float = 0.0
    cumulative_usd: float = 0.0
    t: float = 0.0
    gauges: dict = field(default_factory=dict)
    events: list = field(default_factory=list)

    @property
    def context(self) -> int:
        return self.context_tokens if self.context_tokens is not None else self.tokens_in

    def to_dict(self) -> dict:
        d = asdict(self)
        if isinstance(d["result"], str) and len(d["result"]) > 240:
            d["result"] = d["result"][:240] + "…"
        d["cost_usd"] = round(d["cost_usd"], 6)
        d["cumulative_usd"] = round(d["cumulative_usd"], 6)
        d["t"] = round(d["t"], 3)
        return d


@dataclass
class Trip:
    """Why the meter acted: the detector (or budget), the action taken, evidence and spend so far."""
    detector: str
    action: str                     # warn | stop | stop_with_summary
    reason: str
    evidence: list[int]
    at_step: int
    spent_usd: float
    details: dict = field(default_factory=dict)
    also: list[str] = field(default_factory=list)   # other detectors that tripped on the same step

    def to_dict(self) -> dict:
        d = asdict(self)
        d["spent_usd"] = round(d["spent_usd"], 6)
        return d


@dataclass
class Decision:
    """Answer to `meter.allow_next()`."""
    allow: bool
    action: str = "continue"        # continue | warn | stop | stop_with_summary
    note: str | None = None         # warn: text to show the agent; stop_with_summary: the final prompt
    trip: Trip | None = None
