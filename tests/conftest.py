import copy

import pytest

from agentmeter import Meter, config


@pytest.fixture(autouse=True)
def isolated_receipts(tmp_path, monkeypatch):
    """Receipts go to a temp dir during tests; no real-model env leaks in."""
    rdir = tmp_path / "receipts"
    monkeypatch.setenv("AGENTMETER_RECEIPTS", str(rdir))
    monkeypatch.delenv("MODEL", raising=False)
    return rdir


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def make_meter(budgets=None, detectors=None, **kw):
    """A meter on the shipped config, with budget/detector overrides merged in."""
    b = config.budgets()
    b.update(budgets or {})
    d = copy.deepcopy(config.detectors())
    for name, over in (detectors or {}).items():
        d[name] = {**d.get(name, {}), **over}
    kw.setdefault("clock", FakeClock())
    return Meter(b, d, None, **kw)


def search(meter, q, result=None):
    meter.tool_call("search", {"query": q}, result=result if result is not None else f"results for {q}")
    return meter.allow_next()
