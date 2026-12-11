"""Context blow-up: context grows super-linearly and the projected cost of carrying on busts the budget.

Armed once the last `window` model calls each grew the context by at least `min_growth` (×).
Level = (spent + projected cost of the next `horizon_model_calls` model calls at the observed cost
growth) / max_usd. Warn at `warn_fraction`, trip at `trip_fraction` (1.0: projected > remaining)."""
from __future__ import annotations

import math

from agentmeter.detectors.base import Detector


class ContextGrowthDetector(Detector):
    name = "context_growth"
    unit = "projected / budget"

    def __init__(self, cfg=None):
        super().__init__(cfg)
        self.warn_at = self.cfg.get("warn_fraction", 0.6)
        self.trip_at = self.cfg.get("trip_fraction", 1.0)
        self.armed = False

    def observe(self, step, steps, meter) -> bool:
        if step.kind != "model" or step.final:
            return False
        window = int(self.cfg.get("window", 3))
        min_growth = float(self.cfg.get("min_growth", 1.5))
        horizon = int(self.cfg.get("horizon_model_calls", 2))
        models = [s for s in steps if s.kind == "model" and not s.final]
        ctx_ratios = [b.context / a.context if a.context else 1.0 for a, b in zip(models, models[1:])]
        streak = 0
        for r in reversed(ctx_ratios):
            if r < min_growth:
                break
            streak += 1
        recent = models[-(window + 1):]
        cost_ratios = [b.cost_usd / a.cost_usd for a, b in zip(recent, recent[1:]) if a.cost_usd > 0]
        growth = math.prod(cost_ratios) ** (1 / len(cost_ratios)) if cost_ratios else 1.0
        growth = max(growth, 1.0)
        last = models[-1].cost_usd
        projected = sum(last * growth ** i for i in range(1, horizon + 1))
        spent = meter.spent_usd
        max_usd = meter.budgets.get("max_usd") or float("inf")
        self.armed = streak >= window
        self.level = (spent + projected) / max_usd if max_usd != float("inf") else 0.0
        self.evidence = [s.index for s in models[-(streak + 1):]] if streak else []
        self.details = {"growth": round(growth, 2), "streak": streak, "projected_usd": round(projected, 4),
                        "spent_usd": round(spent, 4), "max_usd": max_usd, "horizon_model_calls": horizon}
        self.reason = (f"context_growth: step cost ×{growth:.1f} per call; next {horizon} calls project "
                       f"${spent + projected:.2f} vs ${max_usd:.2f} budget")
        self.note = ("agentmeter: your context is growing fast and each step costs much more than the last. "
                     "Stop appending full tool output; summarise and answer.")
        return True
