"""Failure-shape detectors. Order matters: when several trip on one step, the first is the reason."""
from agentmeter.detectors.base import Detector
from agentmeter.detectors.context_growth import ContextGrowthDetector
from agentmeter.detectors.loop import LoopDetector
from agentmeter.detectors.no_progress import NoProgressDetector
from agentmeter.detectors.ping_pong import PingPongDetector
from agentmeter.detectors.retry_storm import RetryStormDetector

REGISTRY = {d.name: d for d in (RetryStormDetector, PingPongDetector, LoopDetector,
                                NoProgressDetector, ContextGrowthDetector)}


def build(cfg: dict) -> list[Detector]:
    """Instantiate every enabled detector in registry order from a detectors.yaml-shaped dict."""
    out = []
    for name, cls in REGISTRY.items():
        c = (cfg or {}).get(name)
        if c is None or not c.get("enabled", True):
            continue
        out.append(cls(c))
    return out


__all__ = ["Detector", "REGISTRY", "build"]
