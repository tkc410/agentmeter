#!/usr/bin/env python3
"""Browser view for agentmeter.

  make ui      -> http://127.0.0.1:8768

Run a scripted case and watch its steps arrive (the page polls the run), with detector and budget
gauges, the cumulative-cost chart (metered vs the unmetered projection, trip point marked) and a
trip card with the evidence steps. A second tab runs the bench. Standard library server, binds to
127.0.0.1; the cases run in-process on the scripted mock agents, exactly as the CLI does.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import threading
import time
import uuid
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
UI = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from agentmeter import config, receipts  # noqa: E402
from bench.run_bench import run_bench  # noqa: E402
from demo_agents.runner import list_cases, load_case, run_case  # noqa: E402

DEFAULT_DELAY = 0.35        # seconds between steps, so you can watch a run unfold
MAX_RUNS = 30
RUNS: "OrderedDict[str, dict]" = OrderedDict()
_lock = threading.Lock()
_bench_lock = threading.Lock()


def _new_run(case: dict, projection: dict, delay: float) -> str:
    rid = uuid.uuid4().hex[:10]
    with _lock:
        RUNS[rid] = {"id": rid, "case": case, "status": "running", "done": False, "steps": [], "snapshot": None,
                     "warnings": [], "trip": None, "receipt": None, "error": None, "delay": delay,
                     "projection": [s["cumulative_usd"] for s in projection["steps"]],
                     "projection_status": projection["status"], "projection_would_trip": projection.get("would_trip")}
        while len(RUNS) > MAX_RUNS:
            RUNS.popitem(last=False)
    return rid


def start_run(case_id: str, delay: float = DEFAULT_DELAY) -> str:
    case = load_case(case_id)                                        # raises LookupError
    projection = run_case(case["id"], enforce=False, write=False)    # the unmetered run, instantly
    rid = _new_run(case, projection, delay)

    def on_event(kind, payload, meter):
        with _lock:
            st = RUNS.get(rid)
            if st is None:
                return
            if kind == "step":
                st["steps"].append(payload)
                st["snapshot"] = meter.snapshot()
            elif kind == "warn":
                st["warnings"].append(payload)
            elif kind == "trip":
                st["trip"] = payload
        if kind == "step" and delay:
            time.sleep(delay)

    def work():
        try:
            r = run_case(case["id"], on_event=on_event)
            with _lock:
                if rid in RUNS:
                    RUNS[rid].update(status=r["status"], receipt=r, done=True)
        except Exception as e:  # noqa: BLE001
            with _lock:
                if rid in RUNS:
                    RUNS[rid].update(status="error", error=f"{type(e).__name__}: {e}", done=True)

    threading.Thread(target=work, daemon=True).start()
    return rid


def run_view(rid: str, since: int) -> dict | None:
    with _lock:
        st = RUNS.get(rid)
        if st is None:
            return None
        r = st["receipt"]
        return {"id": rid, "case": st["case"], "status": st["status"], "done": st["done"], "error": st["error"],
                "total_steps": len(st["steps"]), "steps": st["steps"][since:], "snapshot": st["snapshot"],
                "warnings": list(st["warnings"]), "trip": st["trip"], "projection": st["projection"],
                "projection_status": st["projection_status"], "projection_would_trip": st["projection_would_trip"],
                "final_answer": r["final_answer"] if r else None, "summary": r["summary"] if r else None,
                "totals": r["totals"] if r else None, "run_id": r["run_id"] if r else None,
                "receipt_path": r.get("receipt_path") if r else None}


def cfg_view() -> dict:
    budgets = config.budgets()
    return {"budgets": budgets, "detectors": config.detectors(), "pricing_label": config.pricing().get("label")}


def last_bench() -> dict | None:
    p = receipts.receipts_dir() / "bench.json"
    return json.loads(p.read_text()) if p.exists() else None


class Handler(BaseHTTPRequestHandler):
    server_version = "agentmeter-ui"

    def log_message(self, fmt, *args):
        pass

    def _send(self, status: int, body: bytes, ctype: str):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, obj) -> None:
        self._send(status, json.dumps(obj, default=str).encode(), "application/json; charset=utf-8")

    def do_GET(self):
        url = urlparse(self.path)
        q = parse_qs(url.query)
        if url.path in ("/", "/index.html"):
            return self._send(200, (UI / "index.html").read_bytes(), "text/html; charset=utf-8")
        if url.path == "/app.js":
            return self._send(200, (UI / "app.js").read_bytes(), "text/javascript; charset=utf-8")
        if url.path == "/api/cases":
            return self._json(200, list_cases())
        if url.path == "/api/config":
            return self._json(200, cfg_view())
        if url.path == "/api/run":
            rid = re.sub(r"[^0-9a-f]", "", q.get("id", [""])[0])
            try:
                since = max(0, int(q.get("since", ["0"])[0]))
            except ValueError:
                return self._json(400, {"error": "since must be an integer"})
            v = run_view(rid, since) if rid else None
            return self._json(200, v) if v else self._json(404, {"error": "unknown run id"})
        if url.path == "/api/bench":
            return self._json(200, last_bench() or {})
        self._json(404, {"error": "not found"})

    def do_POST(self):
        path = urlparse(self.path).path
        length = int(self.headers.get("Content-Length") or 0)
        if length > 4096:
            return self._json(413, {"error": "request too large"})
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._json(400, {"error": "invalid JSON"})
        if not isinstance(body, dict):
            return self._json(400, {"error": "expected a JSON object"})
        try:
            if path == "/api/run":
                delay = body.get("delay", DEFAULT_DELAY)
                if not isinstance(delay, (int, float)) or not 0 <= delay <= 2:
                    return self._json(400, {"error": "delay must be a number of seconds between 0 and 2"})
                return self._json(200, {"id": start_run(str(body.get("case", "")), float(delay))})
            if path == "/api/bench":
                with _bench_lock:
                    b = run_bench()
                    receipts.write(b, "bench")
                return self._json(200, b)
        except LookupError as e:
            return self._json(400, {"error": str(e)})
        except Exception as e:  # noqa: BLE001
            return self._json(500, {"error": f"{type(e).__name__}: {e}"})
        self._json(404, {"error": "not found"})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8768)
    args = ap.parse_args()
    httpd = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"agentmeter view: http://127.0.0.1:{args.port}  (Ctrl-C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
