"""Loop: the same tool called with near-identical arguments again and again.

Level = number of successful calls to this tool, among the last `window` successful tool calls,
whose normalized arguments have token-set similarity >= `similarity` with the current call
(the current call included). Failed calls are left to the retry-storm detector."""
from __future__ import annotations

from agentmeter.detectors.base import Detector, tool_steps
from agentmeter.similarity import similarity


class LoopDetector(Detector):
    name = "loop"
    unit = "similar calls"

    def observe(self, step, steps, meter) -> bool:
        if step.kind != "tool" or step.error:
            return False
        window = tool_steps(steps, ok_only=True)[-int(self.cfg.get("window", 8)):]
        thr = float(self.cfg.get("similarity", 0.9))
        similar = [(s, similarity(s.args, step.args)) for s in window if s.name == step.name]
        similar = [(s, v) for s, v in similar if v >= thr]
        others = [v for s, v in similar if s is not step]
        sim = sum(others) / len(others) if others else 1.0
        n = len(similar)
        self.level = n
        self.evidence = [s.index for s, _ in similar]
        self.details = {"tool": step.name, "count": n, "similarity": round(sim, 2)}
        self.reason = f"loop: {step.name} ×{n} (similarity {sim:.2f})"
        self.note = (f"agentmeter: you have called {step.name} {n} times with near-identical arguments. "
                     "Use what you already have, or change approach.")
        return True
