"""Budgets: dollars, tokens, tool calls, per-tool caps, wall time, context size; pricing math."""
import pytest

from agentmeter import Pricing, config
from tests.conftest import FakeClock, make_meter


def test_pricing_math_and_label():
    p = Pricing()
    assert p.model_cost("mock-large", 1_000_000, 0) == pytest.approx(3.00)
    assert p.model_cost("mock-large", 0, 1_000_000) == pytest.approx(15.00)
    assert p.model_cost("some-unlisted-model", 1_000_000, 0) == pytest.approx(3.00)   # fallback
    assert p.tool_cost("search") == pytest.approx(0.005) and p.tool_cost("calc") == 0.0
    assert "illustrative" in p.label and "not real" in p.label


def test_budget_profiles_inherit_default():
    tight = config.budgets("tight")
    assert tight["max_usd"] == 0.25 and tight["max_tool_calls"] == 10
    assert tight["max_tokens"] == config.budgets()["max_tokens"]
    with pytest.raises(KeyError):
        config.budgets("nope")


def test_cumulative_cost_is_tracked_per_step():
    m = make_meter()
    a = m.model_call("mock-large", 10_000, 1_000)
    b = m.tool_call("search", {"query": "x"}, result="r")
    assert a.cost_usd == pytest.approx(0.045) and b.cost_usd == pytest.approx(0.005)
    assert b.cumulative_usd == pytest.approx(0.05) and m.spent_usd == pytest.approx(0.05)


def test_usd_budget_warns_then_stops():
    m = make_meter({"max_usd": 0.10, "on_exceed": "stop"})
    m.model_call("mock-large", 27_000, 0)                     # $0.081 -> 81%
    d = m.allow_next()
    assert d.action == "warn" and "max_usd" in d.note
    m.model_call("mock-large", 7_000, 0)                      # $0.102
    d = m.allow_next()
    assert not d.allow and d.action == "stop" and d.trip.detector == "budget.max_usd"
    assert "$0.10 of $0.10" in d.trip.reason


def test_token_budget():
    m = make_meter({"max_tokens": 5_000})
    m.model_call("mock-small", 4_000, 1_000)
    assert m.trip.detector == "budget.max_tokens"


def test_tool_call_budget_and_per_tool_cap():
    m = make_meter({"max_tool_calls": 3})
    for i, t in enumerate(["calc", "fetch_page", "read_file"]):
        m.tool_call(t, {"x": i}, result=str(i))
    assert m.trip.detector == "budget.max_tool_calls"

    m = make_meter({"per_tool": {"search": 2}})
    m.tool_call("search", {"query": "alpha"}, result="a")
    assert m.allow_next().allow
    m.tool_call("search", {"query": "beta"}, result="b")
    d = m.allow_next()
    assert d.trip.detector == "budget.per_tool.search" and d.trip.evidence == [1, 2]


def test_wall_time_budget_uses_the_clock():
    clock = FakeClock()
    m = make_meter({"max_wall_seconds": 10}, clock=clock)
    clock.now = 5
    m.tool_call("calc", {"e": "1"}, result="1")
    assert m.allow_next().allow
    clock.now = 10.5
    m.tool_call("calc", {"e": "2"}, result="2")
    assert m.trip.detector == "budget.max_wall_seconds"


def test_context_budget():
    m = make_meter({"max_context_tokens": 50_000})
    m.model_call("mock-small", 60_000, 10)
    assert m.trip.detector == "budget.max_context_tokens"


def test_under_budget_no_events():
    m = make_meter()
    m.model_call("mock-large", 2_000, 100)
    assert m.allow_next().action == "continue" and not m.warnings and m.trip is None
