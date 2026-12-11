"""Each detector trips on its failure shape and stays quiet on the near-miss."""
from tests.conftest import make_meter, search

LOOP_QUERIES = ["acme x100 widget price", "Acme X100 widget price 2026", "acme x100 widgets pricing",
                "price of the acme x100 widget", "ACME X100 widget prices latest"]


# ---- loop
def test_loop_warns_at_4th_and_trips_at_5th_similar_call():
    m = make_meter()
    actions = [search(m, q).action for q in LOOP_QUERIES]
    assert actions == ["continue", "continue", "continue", "warn", "stop"]
    t = m.trip
    assert t.detector == "loop" and t.evidence == [1, 2, 3, 4, 5]
    assert t.reason == "loop: search ×5 (similarity 1.00)"


def test_loop_no_trip_on_distinct_queries():
    m = make_meter()
    for q in ["widget market size", "widget supplier landscape", "widget shipping costs", "raw material outlook",
              "regional demand seasonality", "competitor product launches", "warehouse capacity plan"]:
        assert search(m, q).action == "continue"
    assert m.trip is None and not m.warnings


def test_loop_window_forgets_old_calls():
    m = make_meter({"max_tool_calls": 100}, {"loop": {"window": 4}})
    for i, q in enumerate(LOOP_QUERIES * 2):
        search(m, q)
        for j in range(3):                       # three unrelated calls between each repeat
            m.tool_call("calc", {"expression": f"{i} + {j}"}, result=f"{i + j}-{i}")
            m.allow_next()
    assert m.trip is None


def test_loop_ignores_failed_calls():
    m = make_meter()
    for _ in range(5):
        m.tool_call("search", {"query": "same"}, error=f"timeout after 30s")
    assert all(s.gauges["loop"] == 0 for s in m.steps)


# ---- retry storm
def test_retry_storm_trips_on_6th_identical_error():
    m = make_meter()
    acts = []
    for i in range(6):
        m.tool_call("api.get", {"path": "/v2/x"}, error=f"HTTP 503 Service Unavailable (request id {i:02d}ab12cd)")
        acts.append(m.allow_next().action)
    assert acts == ["continue", "continue", "warn", "continue", "continue", "stop_with_summary"]
    assert m.trip.detector == "retry_storm" and len(m.trip.evidence) == 6


def test_retry_storm_resets_on_success_and_ignores_other_errors():
    m = make_meter()
    for i in range(10):
        if i % 3 == 2:
            m.tool_call("api.get", {"path": "/v2/x"}, result=f"ok {i}")
        else:
            m.tool_call("api.get", {"path": "/v2/x"}, error="HTTP 503 Service Unavailable")
        m.allow_next()
    m.tool_call("api.get", {"path": "/v2/x"}, error="HTTP 404 Not Found")
    assert m.trip is None and max(s.gauges["retry_storm"] for s in m.steps) == 2


# ---- no progress
def test_no_progress_trips_after_5_repeated_results():
    m = make_meter()
    same = "Q3 report: throughput up 4%."
    calls = [("fetch_page", {"url": "a"}), ("read_cache", {"key": "b"}), ("fetch_page", {"url": "c"})]
    acts = []
    for i in range(6):
        name, args = calls[i % 3]
        m.tool_call(name, args, result=same)
        acts.append(m.allow_next().action)
    assert acts[-2:] == ["warn", "stop"] and m.trip.detector == "no_progress"
    assert m.trip.evidence == [2, 3, 4, 5, 6]


def test_no_progress_resets_on_new_information():
    m = make_meter()
    for i in range(12):
        m.tool_call("fetch_page", {"url": f"u{i}"}, result="same page" if i % 2 else f"new page {i}")
        m.allow_next()
    assert m.trip is None and max(s.gauges["no_progress"] for s in m.steps) == 1


# ---- ping pong
def test_ping_pong_trips_on_unchanged_alternation():
    m = make_meter()
    acts = []
    for i in range(6):
        if i % 2 == 0:
            m.tool_call("read_file", {"path": "f.toml"}, result="x = 1")
        else:
            m.tool_call("write_file", {"path": "f.toml", "content": "x = 1"}, result="ok")
        acts.append(m.allow_next().action)
    assert acts == ["continue", "continue", "continue", "warn", "continue", "stop"]
    assert m.trip.detector == "ping_pong" and m.trip.evidence == [1, 2, 3, 4, 5, 6]
    assert "read_file ↔ write_file" in m.trip.reason


def test_ping_pong_no_trip_when_state_changes():
    m = make_meter()
    for i in range(10):
        if i % 2 == 0:
            m.tool_call("read_file", {"path": "f.toml"}, result=f"x = {i}")   # the file actually changes
        else:
            m.tool_call("write_file", {"path": "f.toml", "content": f"x = {i + 1}"}, result="ok")
        m.allow_next()
    assert m.trip is None and all(s.gauges["ping_pong"] < 4 for s in m.steps)


# ---- context growth
def _grow(m, contexts, out=100):
    acts = []
    for c in contexts:
        m.model_call("mock-large", c, out)
        acts.append(m.allow_next().action)
    return acts


def test_context_growth_trips_when_projection_busts_budget():
    m = make_meter()
    acts = _grow(m, [3_000, 6_000, 12_000, 24_000, 48_000, 96_000])
    assert m.trip.detector == "context_growth"
    assert acts == ["continue"] * 4 + ["stop", "stop"] and m.trip.at_step == 5
    assert m.trip.details["growth"] >= 1.9 and m.trip.spent_usd < 1.0
    assert m.trip.evidence == [1, 2, 3, 4, 5]   # the whole growth streak


def test_context_growth_quiet_on_linear_growth_and_one_big_jump():
    m = make_meter()
    _grow(m, [2_000, 9_000, 10_000, 11_000, 12_000, 13_000, 14_000, 15_000, 16_000, 17_000])
    assert m.trip is None and not m.warnings
    assert not [d for d in m.detectors if d.name == "context_growth"][0].armed


def test_context_growth_warns_before_it_trips():
    m = make_meter()
    acts = _grow(m, [5_000, 10_000, 20_000, 40_000, 80_000])
    assert acts[3] == "warn" and acts[4] == "stop"


def test_context_growth_needs_budget_pressure_not_just_growth():
    m = make_meter()
    _grow(m, [100, 200, 400, 800, 1_600])          # doubling, but pennies
    assert m.trip is None


def test_disabled_detector_does_not_run():
    m = make_meter(detectors={"loop": {"enabled": False}})
    for q in LOOP_QUERIES:
        search(m, q)
    assert m.trip is None and "loop" not in [d.name for d in m.detectors]
