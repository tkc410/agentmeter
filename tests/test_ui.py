"""Browser view API: runs stream steps progressively, finish with a trip, reject bad input."""
import json
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ui"))
import server  # noqa: E402


@pytest.fixture
def base():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def call(base, path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def wait_done(base, rid, timeout=10):
    t0 = time.time()
    while time.time() - t0 < timeout:
        _, v = call(base, f"/api/run?id={rid}&since=0")
        if v["done"]:
            return v
        time.sleep(0.02)
    raise AssertionError("run did not finish")


def test_index_has_strict_csp(base):
    with urllib.request.urlopen(base + "/") as r:
        assert "script-src 'self'" in r.headers["Content-Security-Policy"]
        html = r.read().decode()
    assert '<script src="/app.js"></script>' in html
    assert "https://" not in html and "cdn" not in html.lower()          # no external scripts or styles


def test_run_streams_then_trips(base):
    status, r = call(base, "/api/run", {"case": "search_loop", "delay": 0.05})
    assert status == 200
    time.sleep(0.12)
    _, partial = call(base, f"/api/run?id={r['id']}&since=0")
    assert not partial["done"] and 0 < partial["total_steps"] < 12
    assert len(partial["projection"]) == 50                     # the unmetered run is there from the start
    v = wait_done(base, r["id"])
    assert v["status"] == "stopped:loop" and v["trip"]["evidence"] == [4, 6, 8, 10, 12]
    assert [w["source"] for w in v["warnings"]] == ["loop"]
    names = [g["name"] for g in v["snapshot"]["detectors"]]
    assert {"loop", "retry_storm", "no_progress", "context_growth", "ping_pong"} == set(names)
    assert any(b["name"] == "max_usd" for b in v["snapshot"]["budgets"])
    _, tail = call(base, f"/api/run?id={r['id']}&since=10")
    assert [s["index"] for s in tail["steps"]] == [11, 12]


def test_healthy_run_completes_in_browser(base):
    _, r = call(base, "/api/run", {"case": "healthy", "delay": 0})
    v = wait_done(base, r["id"])
    assert v["status"] == "completed" and v["trip"] is None and v["final_answer"]


@pytest.mark.parametrize("body", [{"case": "../../etc/passwd"}, {"case": ""}, {"case": "healthy", "delay": 99}])
def test_rejects_bad_runs(base, body):
    status, r = call(base, "/api/run", body)
    assert status == 400 and r["error"]


def test_unknown_run_id(base):
    assert call(base, "/api/run?id=deadbeef")[0] == 404
    assert call(base, "/api/run?id=<script>")[0] == 404


def test_bench_endpoint(base):
    status, b = call(base, "/api/bench", {})
    assert status == 200 and b["false_trips"] == 0 and len(b["rows"]) == 8
    status, last = call(base, "/api/bench")
    assert status == 200 and last["saved_usd"] == b["saved_usd"]


def test_config_endpoint(base):
    _, cfg = call(base, "/api/config")
    assert cfg["budgets"]["max_usd"] == 1.0 and cfg["detectors"]["loop"]["trip_at"] == 5
    assert "illustrative" in cfg["pricing_label"]
