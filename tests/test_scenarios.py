"""The scripted cases end to end: each failure shape trips its own detector; healthy runs never trip."""
import pytest

from demo_agents.runner import list_cases, load_case, outcome_matches, run_case

FAILURES = {"search_loop": "loop", "retry_storm": "retry_storm", "context_blowup": "context_growth",
            "ping_pong": "ping_pong", "no_progress": "no_progress"}


@pytest.mark.parametrize("case,detector", FAILURES.items())
def test_each_failure_shape_trips_its_own_detector(case, detector):
    r = run_case(case, write=False)
    assert r["status"] == f"stopped:{detector}"
    assert r["trip"]["also"] == []
    assert r["totals"]["usd"] < r["budgets"]["max_usd"]
    u = run_case(case, enforce=False, write=False)
    assert u["totals"]["usd"] > r["totals"]["usd"] * 2
    assert u["would_trip"]["detector"] == detector


@pytest.mark.parametrize("case", ["healthy", "healthy_long"])
def test_healthy_runs_never_trip_or_warn(case):
    r = run_case(case, write=False)
    assert r["status"] == "completed" and r["trip"] is None and r["warnings"] == []
    assert r["final_answer"]
    assert all(not s["events"] for s in r["steps"])
    u = run_case(case, enforce=False, write=False)
    assert u["would_trip"] is None and u["totals"]["usd"] == r["totals"]["usd"]


def test_healthy_is_a_12_step_task():
    assert run_case("healthy", write=False)["totals"]["steps"] == 12


def test_demo_script_numbers():
    s = run_case("search_loop", write=False)
    assert s["warnings"][0]["source"] == "loop" and s["warnings"][0]["at_step"] == 10   # 4th similar call
    tool_calls_at_trip = sum(1 for x in s["steps"][: s["trip"]["at_step"]] if x["kind"] == "tool")
    assert tool_calls_at_trip == 6 and "search ×5" in s["trip"]["reason"]

    r = run_case("retry_storm", write=False)
    assert r["trip"]["action"] == "stop_with_summary" and len(r["trip"]["evidence"]) == 6
    assert "412 on hand" in r["final_answer"] and r["steps"][-1]["final"] is True

    c = run_case("context_blowup", write=False)
    assert c["trip"]["at_step"] == 9
    u = run_case("context_blowup", enforce=False, write=False)
    assert u["totals"]["usd"] > 5 and c["totals"]["usd"] < 0.5


def test_heeding_agent_is_warned_then_completes():
    r = run_case("heeds_warning", write=False)
    assert r["status"] == "warned_then_completed" and "not published" in r["final_answer"]


def test_every_case_matches_its_expectation_and_is_deterministic():
    for c in list_cases():
        a, b = run_case(c["id"], write=False), run_case(c["id"], write=False)
        assert outcome_matches(c, a), c["id"]
        assert [s["cumulative_usd"] for s in a["steps"]] == [s["cumulative_usd"] for s in b["steps"]]


def test_unknown_case_rejected():
    for bad in ["nope", "../config/budgets", ""]:
        with pytest.raises(LookupError):
            load_case(bad)
