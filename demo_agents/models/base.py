"""What a model returns to the reference loop."""
from __future__ import annotations

from dataclasses import dataclass, field


class ModelUnavailable(RuntimeError):
    """Key or server missing for an optional real model."""


class ModelError(RuntimeError):
    """The model call failed."""


@dataclass
class Reply:
    model_id: str
    text: str
    tokens_in: int
    tokens_out: int
    calls: list = field(default_factory=list)   # [(tool_name, args)]
    final: str | None = None                    # set when the model answers instead of calling tools
    latency_s: float = 0.0


def estimate_tokens(text: str) -> int:
    return max(1, len(str(text)) // 4)
