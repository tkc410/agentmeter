"""Every case, with and without the meter: dollars saved, runs stopped, false trips.

    make bench        (python -m bench.run_bench [--json])

"Unmetered" runs the same scripted agent with the meter in observe mode: it never stops the run,
so the agent goes on until it answers or hits the case's max_iterations (the framework cap).
A false trip is any stop (or warning) on a case whose expected outcome is `completed`.
Exits 1 if there is a false trip or a failure case is not stopped by its expected detector.
"""
from __future__ import annotations

import argparse
import json
import sys

from agentmeter import receipts
from demo_agents.runner import list_cases, outcome_matches, run_case


def run_bench() -> dict:
    rows = []
    for c in list_cases():
        m = run_case(c["id"], write=False)
        u = run_case(c["id"], enforce=False, write=False)
        t = m["trip"]
        healthy = c["expect"] == "completed"
        rows.append({
            "scenario": c["id"], "expect": c["expect"], "healthy": healthy,
            "unmetered_usd": round(u["totals"]["usd"], 4), "unmetered_steps": u["totals"]["steps"],
            "unmetered_status": u["status"],
            "metered_usd": round(m["totals"]["usd"], 4), "metered_steps": m["totals"]["steps"],
            "saved_usd": round(u["totals"]["usd"] - m["totals"]["usd"], 4),
            "stopped_at": t["at_step"] if t else None,
            "status": m["status"], "reason": t["reason"] if t else m["status"], "action": t["action"] if t else None,
            "warnings": [w["source"] for w in m["warnings"]],
            "as_expected": outcome_matches(c, m),
            "false_trip": healthy and (bool(t) or bool(m["warnings"])),
            "metered_series": [s["cumulative_usd"] for s in m["steps"]],
            "unmetered_series": [s["cumulative_usd"] for s in u["steps"]],
        })
    failures = [r for r in rows if r["expect"].startswith("trip:")]
    return {
        "rows": rows,
        "unmetered_usd": round(sum(r["unmetered_usd"] for r in rows), 4),
        "metered_usd": round(sum(r["metered_usd"] for r in rows), 4),
        "saved_usd": round(sum(r["saved_usd"] for r in rows), 4),
        "runs_stopped": sum(1 for r in rows if r["stopped_at"]),
        "failure_cases": len(failures),
        "failures_stopped_as_expected": sum(1 for r in failures if r["as_expected"]),
        "healthy_cases": sum(1 for r in rows if r["healthy"]),
        "false_trips": sum(1 for r in rows if r["false_trip"]),
        "all_as_expected": all(r["as_expected"] for r in rows),
    }


def format_table(b: dict) -> str:
    head = f"{'scenario':15} {'unmetered':>10} {'metered':>9} {'saved':>8}  {'stopped at':11} reason"
    lines = [head, "-" * 104]
    for r in b["rows"]:
        at = f"step {r['stopped_at']}" if r["stopped_at"] else "—"
        lines.append(f"{r['scenario']:15} {'$%.2f' % r['unmetered_usd']:>10} {'$%.2f' % r['metered_usd']:>9} "
                     f"{'$%.2f' % r['saved_usd']:>8}  {at:11} {r['reason']}")
    lines.append("-" * 104)
    pct = 100 * b["saved_usd"] / b["unmetered_usd"] if b["unmetered_usd"] else 0
    lines.append(f"dollars saved: ${b['saved_usd']:.2f} of ${b['unmetered_usd']:.2f} unmetered ({pct:.0f}%)   "
                 f"runs stopped: {b['runs_stopped']}/{len(b['rows'])} "
                 f"({b['failures_stopped_as_expected']}/{b['failure_cases']} failure cases by the expected detector)")
    lines.append(f"false trips: {b['false_trips']} (healthy runs: {b['healthy_cases']})   "
                 f"all outcomes as expected: {'yes' if b['all_as_expected'] else 'NO'}")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    b = run_bench()
    receipts.write(b, "bench")
    if a.json:
        print(json.dumps({k: v for k, v in b.items()}, indent=2))
    else:
        print("agentmeter bench · scripted mock agents · budget $1.00/run · illustrative mock prices\n")
        print(format_table(b))
        print("\nwritten: receipts/bench.json")
    return 0 if b["false_trips"] == 0 and b["all_as_expected"] else 1


if __name__ == "__main__":
    sys.exit(main())
