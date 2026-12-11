"""No progress: tool results stop adding information.

Level = consecutive successful tool results whose normalized hash was already seen in this run.
A new result resets it. Failed calls neither add nor reset (they are the retry-storm detector's)."""
from __future__ import annotations

from agentmeter.detectors.base import Detector
from agentmeter.similarity import result_hash


class NoProgressDetector(Detector):
    name = "no_progress"
    unit = "repeated results"

    def __init__(self, cfg=None):
        super().__init__(cfg)
        self.seen: dict[str, int] = {}

    def observe(self, step, steps, meter) -> bool:
        if step.kind != "tool" or step.error:
            return False
        h = result_hash(step.result)
        if h in self.seen:
            self.level += 1
            self.evidence.append(step.index)
        else:
            self.seen[h] = step.index
            self.level, self.evidence = 0, []
        n = int(self.level)
        self.details = {"count": n, "first_seen_at": self.seen[h]}
        self.reason = f"no_progress: last {n} tool results repeat earlier ones"
        self.note = (f"agentmeter: your last {n} tool calls returned information you already had. "
                     "Answer with what you have, or try something genuinely different.")
        return True
