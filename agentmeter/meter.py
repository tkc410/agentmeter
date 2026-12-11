"""The Meter: budgets, step accounting, detectors, allow_next(), trip handling.

    meter = Meter.from_config()                       # config/budgets.yaml, detectors.yaml, pricing.yaml
    meter.model_call("mock-large", tokens_in, tokens_out)
    meter.tool_call("search", {"query": q}, result=r)  # or error="HTTP 503 ..."
    d = meter.allow_next()                            # continue | warn (d.note) | stop | stop_with_summary
    receipt = meter.finish(answer)

The loop reports what happened; the meter decides whether the next step may run. With
enforce=False the meter only observes: it records where it *would* have tripped and never stops.
"""
from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone

from agentmeter import config, detectors as det_mod, receipts
from agentmeter.pricing import Pricing
from agentmeter.step import Decision, Step, Trip

SUMMARY_PROMPT = ("agentmeter stopped this run: {reason}. Do not call any more tools. "
                  "Answer now with what you have, and say what is missing.")
ACTIONS = ("warn", "stop", "stop_with_summary")


class Meter:
    def __init__(self, budgets: dict | None = None, detectors: dict | None = None, pricing: Pricing | dict | None = None,
                 *, run_id: str | None = None, task: str = "", scenario: str | None = None, model: str | None = None,
                 enforce: bool = True, clock=None, on_event=None, budget_profile: str = "default"):
        self.budgets = dict(budgets if budgets is not None else config.budgets(budget_profile))
        self.budget_profile = budget_profile
        self.detector_cfg = detectors if detectors is not None else config.detectors()
        self.detectors = det_mod.build(self.detector_cfg)
        for d in self.detectors:
            if d.action not in ACTIONS:
                raise ValueError(f"{d.name}: action must be one of {ACTIONS}, got {d.action!r}")
        self.pricing = pricing if isinstance(pricing, Pricing) else Pricing(pricing)
        self.run_id = run_id or f"{scenario or 'run'}-{uuid.uuid4().hex[:8]}"
        self.task, self.scenario, self.model = task, scenario, model
        self.enforce = enforce
        self.clock = clock or time.monotonic
        self.t0 = self.clock()
        self.on_event = on_event
        self.created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.steps: list[Step] = []
        self.warnings: list[dict] = []
        self.trip: Trip | None = None          # the enforced trip
        self.would_trip: Trip | None = None    # observe mode: first trip that would have stopped the run
        self.state = "running"                 # running | stopped | finalizing | done
        self._pending_notes: list[str] = []
        self._warned: set[str] = set()
        self.final_answer = None
        self.status = None

    @classmethod
    def from_config(cls, budget_profile: str = "default", **kw) -> "Meter":
        return cls(config.budgets(budget_profile), config.detectors(), Pricing(), budget_profile=budget_profile, **kw)

    # ---- accounting ----
    @property
    def spent_usd(self) -> float:
        return self.steps[-1].cumulative_usd if self.steps else 0.0

    def usage(self) -> dict:
        per_tool: dict[str, int] = {}
        for s in self.steps:
            if s.kind == "tool":
                per_tool[s.name] = per_tool.get(s.name, 0) + 1
        models = [s for s in self.steps if s.kind == "model"]
        return {
            "usd": self.spent_usd,
            "tokens_in": sum(s.tokens_in for s in models),
            "tokens_out": sum(s.tokens_out for s in models),
            "tokens": sum(s.tokens_in + s.tokens_out for s in models),
            "model_calls": len(models),
            "tool_calls": sum(per_tool.values()),
            "per_tool": per_tool,
            "wall_seconds": self.clock() - self.t0,
            "context_tokens": max((s.context for s in models), default=0),
            "steps": len(self.steps),
        }

    def budget_gauges(self) -> list[dict]:
        u = self.usage()
        b = self.budgets
        rows = [("max_usd", u["usd"], "$"), ("max_tokens", u["tokens"], "tokens"),
                ("max_tool_calls", u["tool_calls"], "calls"), ("max_wall_seconds", u["wall_seconds"], "s"),
                ("max_context_tokens", u["context_tokens"], "tokens")]
        out = [{"name": n, "used": round(v, 6), "limit": b[n], "unit": unit, "fraction": round(v / b[n], 4)}
               for n, v, unit in rows if b.get(n)]
        for tool, cap in (b.get("per_tool") or {}).items():
            v = u["per_tool"].get(tool, 0)
            if v:
                out.append({"name": f"per_tool.{tool}", "used": v, "limit": cap, "unit": "calls", "fraction": round(v / cap, 4)})
        return out

    def snapshot(self) -> dict:
        return {"detectors": [d.gauge() for d in self.detectors], "budgets": self.budget_gauges()}

    # ---- reporting steps ----
    def model_call(self, model: str, tokens_in: int, tokens_out: int, *, context_tokens: int | None = None,
                   text: str | None = None, latency_s: float = 0.0, final: bool = False) -> Step:
        return self.record(Step("model", model, tokens_in=int(tokens_in), tokens_out=int(tokens_out),
                                context_tokens=context_tokens, result=text, latency_s=latency_s, final=final))

    def tool_call(self, name: str, args: dict | None = None, *, result=None, error: str | None = None,
                  error_class: str | None = None, latency_s: float = 0.0) -> Step:
        return self.record(Step("tool", name, args=args or {}, result=result, error=error,
                                error_class=error_class, latency_s=latency_s))

    def record(self, step: Step) -> Step:
        if self.state == "done":
            raise RuntimeError("meter already finished")
        step.index = len(self.steps) + 1
        if step.kind == "model":
            step.cost_usd = self.pricing.model_cost(step.name, step.tokens_in, step.tokens_out)
        else:
            step.cost_usd = self.pricing.tool_cost(step.name)
        step.cumulative_usd = self.spent_usd + step.cost_usd
        step.t = self.clock() - self.t0
        self.steps.append(step)
        if self.state == "running":
            self._evaluate(step)
        step.gauges = {d.name: round(d.level, 3) for d in self.detectors}
        self._emit("step", step.to_dict())
        return step

    # ---- decisions ----
    def _evaluate(self, step: Step) -> None:
        trips: list[Trip] = []
        warns: list[tuple[str, str, str]] = []     # (source, reason, note)
        for d in self.detectors:
            if not d.observe(step, self.steps, self) or not d.armed:
                continue
            if d.trip_at is not None and d.level >= d.trip_at:
                trips.append(Trip(d.name, d.action, d.reason, list(d.evidence), step.index, self.spent_usd, dict(d.details)))
            elif d.warn_at is not None and d.level >= d.warn_at and d.name not in self._warned:
                warns.append((d.name, d.reason, d.note))
        for g in self.budget_gauges():
            name = g["name"]
            reason = self._budget_reason(g)
            if g["fraction"] >= 1.0:
                evidence = [s.index for s in self.steps if s.kind == "tool" and s.name == name.split(".", 1)[1]] \
                    if name.startswith("per_tool.") else [step.index]
                trips.append(Trip(f"budget.{name}", self.budgets.get("on_exceed", "stop"), reason, evidence,
                                  step.index, self.spent_usd, {"used": g["used"], "limit": g["limit"]}))
            elif g["fraction"] >= self.budgets.get("warn_fraction", 0.8) and f"budget.{name}" not in self._warned:
                warns.append((f"budget.{name}", reason, f"agentmeter: {reason}. Wrap up soon."))

        # a detector configured with action=warn never stops; it just warns (again) when it trips
        stops = [t for t in trips if t.action != "warn"]
        for t in trips:
            if t.action == "warn":
                warns.append((t.detector, t.reason, self._note_for(t.detector) or t.reason))
        if stops:
            first = stops[0]
            first.also = [t.detector for t in stops[1:]]
            if self.enforce:
                step.events.append(f"trip:{first.detector}")
                self.trip = first
                self.state = "stopped"
                self._emit("trip", first.to_dict())
                return                      # warnings on the stopping step are moot
            if self.would_trip is None:     # observe mode: remember the first, keep going
                step.events.append(f"would_trip:{first.detector}")
                self.would_trip = first
        for source, reason, note in warns:
            self._warned.add(source)
            step.events.append(f"warn:{source}")
            w = {"source": source, "at_step": step.index, "reason": reason, "note": note, "spent_usd": round(self.spent_usd, 6)}
            self.warnings.append(w)
            if self.enforce:
                self._pending_notes.append(note)
            self._emit("warn", w)

    def _note_for(self, name: str) -> str:
        return next((d.note for d in self.detectors if d.name == name), "")

    def _budget_reason(self, g: dict) -> str:
        if g["unit"] == "$":
            return f"budget: {g['name']} ${g['used']:.2f} of ${g['limit']:.2f}"
        return f"budget: {g['name']} {g['used']:,.0f} of {g['limit']:,} {g['unit']}"

    def allow_next(self) -> Decision:
        """Ask before the next step. Warnings come back once as action="warn" with a note for the agent."""
        if self.state == "stopped":
            t = self.trip
            if t.action == "stop_with_summary":
                self.state = "finalizing"
                return Decision(False, "stop_with_summary", SUMMARY_PROMPT.format(reason=t.reason), t)
            return Decision(False, "stop", None, t)
        if self.state in ("finalizing", "done"):
            return Decision(False, "stop", None, self.trip)
        if self._pending_notes:
            note = "\n".join(self._pending_notes)
            self._pending_notes = []
            return Decision(True, "warn", note)
        return Decision(True)

    # ---- the end ----
    def finish(self, answer: str | None = None, status: str | None = None, *, write: bool = True,
               extra: dict | None = None) -> dict:
        """Close the run and build (and by default write) its receipt."""
        self.final_answer = answer
        if self.trip:
            self.status = f"stopped:{self.trip.detector}"
        elif status:
            self.status = status
        elif self.warnings and self.enforce:    # unmetered runs never deliver the warnings
            self.status = "warned_then_completed"
        else:
            self.status = "completed"
        self.state = "done"
        r = self.receipt(extra)
        if write:
            r["receipt_path"] = str(receipts.write(r))
        self._emit("finish", r)
        return r

    def receipt(self, extra: dict | None = None) -> dict:
        u = self.usage()
        trip = self.trip or self.would_trip
        r = {
            "run_id": self.run_id,
            "scenario": self.scenario,
            "task": self.task,
            "model": self.model,
            "created_at": self.created_at,
            "enforced": self.enforce,
            "status": self.status,
            "stop_reason": self.trip.reason if self.trip else None,
            "trip": self.trip.to_dict() if self.trip else None,
            "would_trip": self.would_trip.to_dict() if (self.would_trip and not self.enforce) else None,
            "warnings": self.warnings,
            "final_answer": self.final_answer,
            "totals": {k: (round(v, 6) if isinstance(v, float) else v) for k, v in u.items()},
            "budget_profile": self.budget_profile,
            "budgets": self.budgets,
            "pricing": {"label": self.pricing.label, "currency": self.pricing.currency},
            "detectors": {d.name: {**d.gauge(), "evidence": d.evidence, "details": d.details} for d in self.detectors},
            "steps": [s.to_dict() for s in self.steps],
        }
        r["summary"] = summary_line(r, trip)
        if extra:
            r.update(extra)
        return r

    def _emit(self, kind: str, payload) -> None:
        if self.on_event:
            self.on_event(kind, payload, self)


def summary_line(r: dict, trip: dict | Trip | None = None) -> str:
    t = trip.to_dict() if isinstance(trip, Trip) else trip
    spent = r["totals"]["usd"]
    limit = r["budgets"].get("max_usd")
    of = f" of ${limit:.2f}" if limit else ""
    if r["status"] and r["status"].startswith("stopped:") and r.get("trip"):
        t = r["trip"]
        return f"{r['status']} at step {t['at_step']}: {t['reason']}, ${t['spent_usd']:.2f}{of} (action: {t['action']})"
    tail = f"; would have tripped at step {t['at_step']}: {t['reason']}" if (t and not r["enforced"]) else ""
    return f"{r['status']} in {r['totals']['steps']} steps, ${spent:.2f}{of}{tail}"
