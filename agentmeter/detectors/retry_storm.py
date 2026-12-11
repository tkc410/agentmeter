"""Retry storm: the same tool keeps failing with the same error class.

Level = failures of this tool with this error class since the tool last succeeded, within the last
`window` tool calls. Error classes mask request ids and long numbers (similarity.error_class)."""
from __future__ import annotations

from agentmeter.detectors.base import Detector, tool_steps
from agentmeter.similarity import error_class


def _cls(s) -> str:
    return s.error_class or error_class(s.error)


class RetryStormDetector(Detector):
    name = "retry_storm"
    unit = "identical errors"

    def observe(self, step, steps, meter) -> bool:
        if step.kind != "tool":
            return False
        if not step.error:
            if self.details.get("tool") == step.name:   # the failing tool recovered
                self.level, self.evidence, self.details = 0, [], {}
            return True
        window = tool_steps(steps)[-int(self.cfg.get("window", 10)):]
        same = []
        for s in reversed(window):
            if s.name != step.name:
                continue
            if not s.error:
                break
            if _cls(s) == _cls(step):
                same.append(s)
        same.reverse()
        n = len(same)
        self.level = n
        self.evidence = [s.index for s in same]
        self.details = {"tool": step.name, "error_class": _cls(step), "count": n}
        short = step.error.split("(")[0].strip()
        self.reason = f"retry_storm: {step.name} → {short} ×{n}"
        self.note = (f"agentmeter: {step.name} has failed {n} times with the same error ({short}). "
                     "Retrying will not help; work with what you have or report the failure.")
        return True
