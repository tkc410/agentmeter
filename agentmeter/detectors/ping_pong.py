"""Ping-pong: two calls alternating (A, B, A, B, ...) while their results do not change.

Level = length of the current alternating run. A call extends the run only if it is identical
(tool + arguments) to the call two back *and* returns the same result as it did then."""
from __future__ import annotations

from agentmeter.detectors.base import Detector
from agentmeter.similarity import result_hash, signature


class PingPongDetector(Detector):
    name = "ping_pong"
    unit = "alternating calls"

    def __init__(self, cfg=None):
        super().__init__(cfg)
        self.run: list = []         # [(step, sig, result_hash)]

    def observe(self, step, steps, meter) -> bool:
        if step.kind != "tool":
            return False
        if step.error:
            self.run = []
        else:
            cur = (step, signature(step.name, step.args), result_hash(step.result))
            if not self.run or self.run[-1][1] == cur[1]:
                self.run = [cur]
            elif len(self.run) == 1:
                self.run.append(cur)
            elif self.run[-2][1] == cur[1] and self.run[-2][2] == cur[2]:
                self.run.append(cur)
            else:
                self.run = [self.run[-1], cur]
        n = len(self.run)
        self.level = n if n >= 3 else 0
        self.evidence = [s.index for s, _, _ in self.run] if n >= 3 else []
        names = sorted({s.name for s, _, _ in self.run[-2:]}) if self.run else []
        pair = " ↔ ".join(names) if len(names) == 2 else (names[0] + " ↔ " + names[0] if names else "")
        self.details = {"pair": pair, "count": n}
        self.reason = f"ping_pong: {pair} ×{n}, state unchanged"
        self.note = (f"agentmeter: you are alternating {pair} and nothing changes between calls. "
                     "Stop and report what is blocking you.")
        return True
