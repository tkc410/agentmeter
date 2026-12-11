"""Cost from a pricing table. The shipped table (config/pricing.yaml) is illustrative mock prices."""
from __future__ import annotations

from agentmeter import config


class Pricing:
    def __init__(self, table: dict | None = None):
        self.table = table if table is not None else config.pricing()
        self.label = self.table.get("label", "")
        self.currency = self.table.get("currency", "USD")

    def rates(self, model: str) -> dict:
        models = self.table.get("models") or {}
        return models.get(model) or self.table.get("fallback") or {"input_per_mtok": 0.0, "output_per_mtok": 0.0}

    def model_cost(self, model: str, tokens_in: int, tokens_out: int) -> float:
        r = self.rates(model)
        return (tokens_in * r["input_per_mtok"] + tokens_out * r["output_per_mtok"]) / 1_000_000

    def tool_cost(self, tool: str) -> float:
        return float((self.table.get("tools") or {}).get(tool, 0.0))
