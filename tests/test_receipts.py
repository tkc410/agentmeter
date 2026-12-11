"""A receipt has every step, tokens, cost, detector states, the trip, and the final status."""
import json

from agentmeter import receipts
from demo_agents import cli
from demo_agents.runner import run_case


def test_receipt_written_and_complete(isolated_receipts):
    r = run_case("search_loop")
    p = isolated_receipts / f"{r['run_id']}.json"
    assert p.exists() and r["receipt_path"] == str(p)
    saved = json.loads(p.read_text())
    for key in ("run_id", "scenario", "task", "model", "created_at", "status", "stop_reason", "trip", "warnings",
                "final_answer", "totals", "budgets", "pricing", "detectors", "steps", "summary"):
        assert key in saved, key
    assert saved["status"] == "stopped:loop"
    assert saved["trip"]["evidence"] == [4, 6, 8, 10, 12] and saved["trip"]["spent_usd"] > 0
    assert "illustrative" in saved["pricing"]["label"]
    s = saved["steps"]
    assert [x["index"] for x in s] == list(range(1, len(s) + 1))
    assert all({"tokens_in", "tokens_out", "cost_usd", "cumulative_usd", "gauges", "events"} <= set(x) for x in s)
    assert abs(s[-1]["cumulative_usd"] - saved["totals"]["usd"]) < 1e-6
    assert s[9]["events"] == ["warn:loop"] and s[11]["events"] == ["trip:loop"]
    assert saved["detectors"]["loop"]["level"] == 5 and saved["detectors"]["loop"]["trip_at"] == 5
    assert saved["summary"].startswith("stopped:loop at step 12: loop: search ×5")


def test_load_latest_and_by_id(isolated_receipts):
    a = run_case("healthy")
    assert receipts.load(a["run_id"])["run_id"] == a["run_id"]
    assert receipts.load("latest")["run_id"] == a["run_id"]


def test_cli_demo_and_view(capsys):
    assert cli.main(["demo", "retry_storm"]) == 0
    out = capsys.readouterr().out
    assert "STOPPED  retry_storm: api.get → HTTP 503 Service Unavailable ×6" in out
    assert "action: stop_with_summary" in out and "unmetered" in out
    assert cli.main(["view", "latest"]) == 0
    assert "stopped:retry_storm" in capsys.readouterr().out
    assert cli.main(["demo", "nope"]) == 2
