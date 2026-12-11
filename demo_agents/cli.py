"""Command line: run a case, list cases, print a receipt, or run the loop-prone task on a real model.

    python -m demo_agents.cli demo search_loop
    python -m demo_agents.cli cases
    python -m demo_agents.cli view latest
    MODEL=anthropic python -m demo_agents.cli live
"""
from __future__ import annotations

import argparse
import os
import sys

from agentmeter import receipts
from demo_agents.models.base import ModelError, ModelUnavailable
from demo_agents.runner import list_cases, load_case, outcome_matches, run_case


def _short_args(args: dict | None, width: int = 48) -> str:
    if not args:
        return ""
    s = ", ".join(str(v) for v in args.values())
    return s if len(s) <= width else s[: width - 1] + "…"


def print_steps(r: dict) -> None:
    print(f"{'step':>4}  {'kind':5}  {'call':62} {'tokens in/out':>15} {'cost':>9} {'total':>9}  meter")
    for s in r["steps"]:
        if s["kind"] == "model":
            call = s["name"] + (" (final answer, summary)" if s["final"] else "")
            tok = f"{s['tokens_in']:,}/{s['tokens_out']:,}"
        else:
            call = f"{s['name']}({_short_args(s['args'])})" + ("  ✗ " + " ".join(s["error"].split()[:2]) if s["error"] else "")
            tok = ""
        ev = " ".join(e.upper().replace(":", " ", 1) for e in s["events"])
        print(f"{s['index']:>4}  {s['kind']:5}  {call[:62]:62} {tok:>15} {'$%.4f' % s['cost_usd']:>9} {'$%.4f' % s['cumulative_usd']:>9}  {ev}")


def print_outcome(r: dict, unmetered: dict | None = None) -> None:
    print("-" * 122)
    for w in r["warnings"]:
        print(f"WARN   step {w['at_step']:>3}  {w['reason']}")
        print(f"       note to agent: \"{w['note']}\"")
    t = r["trip"]
    limit = r["budgets"].get("max_usd")
    if t:
        print(f"STOPPED  {t['reason']}  ·  ${t['spent_usd']:.2f} of ${limit:.2f}  ·  at step {t['at_step']}"
              f" (tool call {sum(1 for s in r['steps'][:t['at_step']] if s['kind'] == 'tool')})")
        print(f"         action: {t['action']}  ·  evidence: steps {', '.join(map(str, t['evidence']))}"
              + (f"  ·  also tripped: {', '.join(t['also'])}" if t["also"] else ""))
    else:
        print(f"{r['status'].upper()}  in {r['totals']['steps']} steps  ·  ${r['totals']['usd']:.2f} of ${limit:.2f}")
    if r["final_answer"]:
        print(f"answer:  {r['final_answer']}")
    print(f"status:  {r['status']}   (total ${r['totals']['usd']:.4f}, {r['totals']['tokens']:,} tokens, "
          f"{r['totals']['tool_calls']} tool calls, {r['totals']['wall_seconds']:.1f} s simulated)")
    if unmetered:
        saved = unmetered["totals"]["usd"] - r["totals"]["usd"]
        mi = (unmetered.get("case") or {}).get("max_iterations")
        print(f"unmetered (same agent, no meter, max_iterations={mi}): ${unmetered['totals']['usd']:.2f} in "
              f"{unmetered['totals']['steps']} steps ({unmetered['status']})  →  saved ${saved:.2f}")
    if r.get("receipt_path"):
        print(f"receipt: {os.path.relpath(r['receipt_path'])}")


def cmd_demo(case_id: str) -> int:
    case = load_case(case_id)
    r = run_case(case_id)
    u = run_case(case_id, enforce=False, write=False)
    b = r["budgets"]
    print(f"agentmeter · case {case['id']} · {case['title']}")
    print(f"task:    {r['task']}")
    print(f"budget:  ${b['max_usd']:.2f} · {b['max_tokens']:,} tokens · {b['max_tool_calls']} tool calls · "
          f"{b['max_wall_seconds']} s · context {b['max_context_tokens']:,} tokens   [{r['pricing']['label']}]")
    print()
    print_steps(r)
    print_outcome(r, u)
    ok = outcome_matches(case, r)
    print(f"expected: {case['expect']}  →  {'as expected' if ok else 'UNEXPECTED'}")
    return 0 if ok else 1


def cmd_cases() -> int:
    for c in list_cases():
        print(f"{c['id']:16} {c['expect']:24} {c['title']}")
    return 0


def cmd_view(run_id: str) -> int:
    r = receipts.load(run_id)
    print(f"{r['run_id']} · {r.get('scenario')} · {r['created_at']}")
    print(f"task: {r['task']}")
    print_steps(r)
    print_outcome(r)
    print(f"summary: {r['summary']}")
    return 0


def cmd_live() -> int:
    provider = os.environ.get("MODEL", "mock")
    if provider == "mock":
        print("MODEL=mock: the live task needs a real model. Set MODEL=anthropic|openai|ollama, "
              "or run `make demo CASE=search_loop` for the scripted version.")
        return 2
    from demo_agents import live
    try:
        r = live.run(provider)
    except ModelUnavailable as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except ModelError as e:
        print(f"model error: {e}", file=sys.stderr)
        return 1
    print(f"agentmeter · live · MODEL={provider} ({r['model']}) · {r['task']}")
    print_steps(r)
    print_outcome(r)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="agentmeter-demo")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("demo")
    d.add_argument("case")
    sub.add_parser("cases")
    v = sub.add_parser("view")
    v.add_argument("run_id", nargs="?", default="latest")
    sub.add_parser("live")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "demo":
            return cmd_demo(a.case)
        if a.cmd == "cases":
            return cmd_cases()
        if a.cmd == "view":
            return cmd_view(a.run_id)
        return cmd_live()
    except (LookupError, FileNotFoundError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
