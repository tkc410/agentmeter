"""Detector base class. A detector watches steps and keeps one number, `level`, which the meter
compares with `warn_at` and `trip_at`. Evidence is the list of step indices behind the level."""
from __future__ import annotations


class Detector:
    name = "detector"
    unit = ""                       # what `level` counts, for gauges

    def __init__(self, cfg: dict | None = None):
        cfg = dict(cfg or {})
        self.cfg = cfg
        self.enabled = cfg.get("enabled", True)
        self.warn_at = cfg.get("warn_at")
        self.trip_at = cfg.get("trip_at")
        self.action = cfg.get("action", "stop")
        self.level = 0.0
        self.armed = True           # some detectors need a precondition before level counts
        self.evidence: list[int] = []
        self.reason = ""
        self.note = ""
        self.details: dict = {}

    def observe(self, step, steps, meter) -> bool:
        """Update state with a newly recorded step. Return True if `level` was re-evaluated."""
        raise NotImplementedError

    def gauge(self) -> dict:
        frac = (self.level / self.trip_at) if self.trip_at else 0.0
        return {"name": self.name, "level": round(self.level, 3), "warn_at": self.warn_at, "trip_at": self.trip_at,
                "fraction": round(min(frac, 1.5), 3), "armed": self.armed, "action": self.action,
                "unit": self.unit, "enabled": self.enabled}


def tool_steps(steps, *, ok_only: bool = False):
    return [s for s in steps if s.kind == "tool" and not (ok_only and s.error)]
