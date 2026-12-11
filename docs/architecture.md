# Architecture

One run = one agent task. The agent loop owns the model and the tools; the meter owns the
accounting and the decision about whether the next step may run. They meet at three calls:
`model_call` / `tool_call` (report what happened) and `allow_next()` (ask before the next step).

```mermaid
flowchart LR
    subgraph Loop["Agent loop (yours, or demo_agents/loop.py)"]
        M[Model call] --> TC[Tool calls]
        TC --> M
    end

    subgraph Meter["agentmeter.Meter"]
        R[record step<br/>price it · cumulative $ · wall time]
        P[(config/pricing.yaml<br/>illustrative)]
        B[Budgets<br/>usd · tokens · tool calls ·<br/>per tool · wall · context]
        D[Detectors<br/>loop · retry_storm · no_progress ·<br/>context_growth · ping_pong]
        DEC{allow_next}
        P --> R
        R --> B & D
        B & D -->|warn_at / trip_at| DEC
    end

    M -->|model_call| R
    TC -->|tool_call| R
    DEC -->|continue| Loop
    DEC -->|warn + note| Loop
    DEC -->|stop| END[finish]
    DEC -->|stop_with_summary| S[one final model call<br/>answer with what you have] --> END
    END --> RC[(receipts/run_id.json)]
    RC --> UI[ui/ browser view]
    RC --> CLI[make view]
```

## A step through the meter

| Stage | What happens | Where |
|---|---|---|
| record | step gets an index, a cost from the pricing table, the cumulative cost and elapsed time | `meter.record` |
| observe | every enabled detector updates its level and evidence from the new step | `detectors/*.py` |
| budgets | usage vs every budget; warn at `warn_fraction`, trip at 100% | `meter.budget_gauges` |
| decide | trips (non-`warn` actions) stop the run, first in detector order wins, the rest are listed as `also`; warnings queue a note, once per source | `meter._evaluate` |
| ask | `allow_next()` returns the warning note once, or stop / stop_with_summary; after a summary call, only stop | `meter.allow_next` |
| finish | status (`completed`, `warned_then_completed`, `stopped:<detector>`), receipt written | `meter.finish`, `receipts.py` |

## Unmetered projection

`Meter(enforce=False)` runs every detector and budget but never stops and never delivers
warnings. The bench and the browser chart run each scripted agent this way to show what the same
run costs with no meter: until it answers or reaches the case's `max_iterations`.

## Scripted agents

`demo_agents/scripted.py` defines each agent as a script (what the "model" decides on call *i*)
plus a fake environment (what each tool returns). Token sizes are explicit, so every number is
reproducible. Simulated latency drives a simulated clock, so the wall-time budget is
deterministic too. `demo_agents/models/mock.py` plays the script; the HTTP adapters in
`demo_agents/models/http.py` speak to real models for `make live`.
