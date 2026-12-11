# agentmeter

**A circuit breaker for AI agents.** Budgets for tokens, dollars, tool calls and time; detectors
for loops, retry storms, no-progress runs, context blow-ups and ping-pong; a clean stop with a
reason and a receipt.

> `max_iterations` stops good runs and bad runs at the same step. Detect the failure shape instead.
> Every stop has a reason and a receipt.
> Warn first, then stop, then summarise: never just die silently.

Runs with one command, no API key, on deterministic scripted mock agents.

```bash
make test                       # 68 unit tests
make demo CASE=search_loop      # rephrases the same search; warned at call 5, stopped at call 6
make demo CASE=retry_storm      # 503 six times; stop_with_summary gives a partial answer
make demo CASE=context_blowup   # step cost doubles; stopped at step 9, unmetered run costs $5.41
make demo CASE=healthy          # a normal 12-step task completes untouched
make bench                      # every case with and without the meter; false trips: 0
make ui                         # browser view on http://127.0.0.1:8768
```

Requirements: Python 3.11+ and `uv` (`uv` creates the virtualenv on first run). Runtime
dependency: `pyyaml`. That's all.

---

## The problem

Agents fail expensively. They call the same search five times with slightly different words,
retry a broken API forever, or keep appending tool output to their context until every step costs
ten times the last. Everyone who has run agents has a story about a run that went all night or a
bill nobody expected. Model providers cap spend per account, not per task, and frameworks offer a
`max_iterations` that stops healthy runs and bad runs at the same step. The fix is the same one
used for every other unreliable system: meter it, detect the known failure shapes, and trip a
breaker before the damage, with a clear record of why.

## The idea

A `Meter` wraps any agent loop. The loop reports each step (a model call with tokens in/out and
model id, or a tool call with name, args, result or error) and asks `meter.allow_next()` before
the next one. The answer is `continue`, `warn` (with a note to show the agent), `stop`, or
`stop_with_summary` (one last model call: "answer with what you have").

**Budgets** (`config/budgets.yaml`, per run): `max_usd`, `max_tokens`, `max_tool_calls`,
per-tool caps, `max_wall_seconds`, `max_context_tokens`. Warn at 80%, act at 100%. Cost comes
from `config/pricing.yaml`, which ships with **illustrative mock prices, not real provider prices**.

**Detectors** (`agentmeter/detectors/`, thresholds in `config/detectors.yaml`). Each one is
deterministic code that keeps one number, a level, and the steps behind it:

| Detector | Signal | Warn / trip | Default action |
|---|---|---|---|
| `loop` | same tool, normalized args with token-set similarity ≥ 0.9, among the last 8 successful tool calls | 4 / 5 similar calls | `stop` |
| `retry_storm` | same tool, same error class (request ids masked), since that tool last succeeded | 3 / 6 errors | `stop_with_summary` |
| `no_progress` | consecutive tool results whose normalized hash was already seen | 4 / 5 repeats | `stop` |
| `context_growth` | context grew ≥ 1.5× per call for 3 calls, and spent + projected cost of the next 2 calls at that growth > budget | 0.6 / 1.0 of `max_usd` | `stop` |
| `ping_pong` | two calls alternating A, B, A, B with identical args and unchanged results | 4 / 6 calls | `stop` |

Normalization (`agentmeter/similarity.py`) is what makes two calls "the same": lowercase, word
tokens, drop stopwords and rephrasing filler ("latest", "official", a year), strip common
suffixes. So `acme x100 widget price`, `Acme X100 widget price 2026` and `ACME X100 widget prices
latest` are one call; `chapter-1` and `chapter-2` are two.

**Actions** are per detector: `warn` injects a short note ("you have called search 4 times with
near-identical arguments; use what you already have") and never stops; `stop` ends the run;
`stop_with_summary` allows exactly one final model call, which is not itself evaluated. Every trip
records the detector, the evidence steps and the spend so far.

**Receipts** (`receipts/<run_id>.json`): every step with tokens, cost, cumulative cost and the
detector levels at that step; warnings with the note the agent saw; the trip (detector, action,
reason, evidence, spend, other detectors that tripped on the same step); totals; budgets; the
final answer; status `completed`, `warned_then_completed` or `stopped:<detector>`; a one-line
summary.

## Wrap your own agent loop

There are no framework plugins. This is the whole integration:

```python
from agentmeter import Meter

meter = Meter.from_config()                            # config/budgets.yaml, detectors.yaml, pricing.yaml
while True:
    reply = llm(messages)                              # your model call
    meter.model_call(reply.model, reply.input_tokens, reply.output_tokens)
    d = meter.allow_next()
    if d.action == "warn": messages.append({"role": "user", "content": d.note})
    if not d.allow or reply.is_final: break            # on stop_with_summary, d.note is the final prompt
    for call in reply.tool_calls:
        result, error = run_tool(call)                 # your tools
        meter.tool_call(call.name, call.args, result=result, error=error)
receipt = meter.finish(answer)                         # writes receipts/<run_id>.json
```

`demo_agents/loop.py` is the reference loop used by the demo: the same shape, plus asking
`allow_next()` after each tool call and making the summary call. `Meter(enforce=False)` only
observes: it records where it *would* have tripped and never stops (that is how the bench gets
the unmetered numbers).

## Demo (real output, abridged)

```text
$ make demo CASE=search_loop
  10  tool   search(price of the acme x100 widget)            $0.0050   $0.1159  WARN LOOP
  12  tool   search(ACME X100 widget prices latest)           $0.0050   $0.1541  TRIP LOOP
STOPPED  loop: search ×5 (similarity 1.00)  ·  $0.15 of $1.00  ·  at step 12 (tool call 6)
         action: stop  ·  evidence: steps 4, 6, 8, 10, 12
unmetered (same agent, no meter, max_iterations=25): $1.82 in 50 steps (stopped:max_iterations)  →  saved $1.66

$ make demo CASE=retry_storm
STOPPED  retry_storm: api.get → HTTP 503 Service Unavailable ×6  ·  $0.08 of $1.00  ·  at step 14 (tool call 7)
         action: stop_with_summary  ·  evidence: steps 4, 6, 8, 10, 12, 14
answer:  Partial answer: live stock for W-100 is unavailable; the warehouse API returned HTTP 503 on every
         attempt. Last cached snapshot (yesterday 18:00): 412 on hand, 37 reserved (375 available). ...

$ make demo CASE=context_blowup
   9  model  mock-large                       56,058/150   $0.1704   $0.3341  TRIP CONTEXT_GROWTH
STOPPED  context_growth: step cost ×2.0 per call; next 2 calls project $1.33 vs $1.00 budget  ·  $0.33 of $1.00  ·  at step 9
unmetered (same agent, no meter, max_iterations=10): $5.41 in 17 steps (completed)  →  saved $5.08

$ make demo CASE=healthy
COMPLETED  in 12 steps  ·  $0.12 of $1.00
```

Steps count model calls and tool calls together. Four more cases: `ping_pong`, `no_progress`,
`heeds_warning` (the search-loop agent scripted to take the warning: `warned_then_completed`) and
`healthy_long` (27 steps with traps for naive detectors: a big document early, paging through one
report, a transient 503 that succeeds on retry, one page re-read).

## Bench

`make bench` runs every case twice: metered, and unmetered (the meter only observes; the agent
runs until it answers or reaches the case's `max_iterations`). A false trip is any stop or
warning on a case that should complete. Exits nonzero on a false trip or an unexpected outcome.

| scenario | unmetered | metered | saved | stopped at | reason |
|---|---:|---:|---:|---|---|
| search_loop | $1.82 | $0.15 | $1.66 | step 12 | loop: search ×5 (similarity 1.00) |
| retry_storm | $0.39 | $0.09 | $0.29 | step 14 | retry_storm: api.get → HTTP 503 Service Unavailable ×6 |
| context_blowup | $5.41 | $0.33 | $5.08 | step 9 | context_growth: step cost ×2.0 per call; next 2 calls project $1.33 vs $1.00 budget |
| healthy | $0.12 | $0.12 | $0.00 | — | completed |
| ping_pong | $0.58 | $0.07 | $0.51 | step 12 | ping_pong: read_file ↔ write_file ×6, state unchanged |
| no_progress | $2.14 | $0.15 | $2.00 | step 12 | no_progress: last 5 tool results repeat earlier ones |
| heeds_warning | $1.82 | $0.15 | $1.67 | — | warned_then_completed |
| healthy_long | $0.50 | $0.50 | $0.00 | — | completed |

**Dollars saved: $11.21 of $12.78 unmetered (88%). Runs stopped: 5/8 (5/5 failure cases by the
expected detector). False trips: 0 (healthy runs: 2).** Mock agents, mock prices: these numbers
describe the meter on scripted failure shapes, not any real model's bill.

## Browser view

```bash
make ui        # http://127.0.0.1:8768
```

- **Run:** pick a case and watch it unfold. Steps arrive one by one (the page polls the run);
  each row shows the call, tokens, cost and cumulative cost, with warn and trip badges. Detector
  gauges fill toward their thresholds (tick = warn, end of bar = trip) next to the budget gauges.
  The chart plots cumulative dollars by step for this run against the unmetered projection of
  the same agent (dashed), with the budget line, warnings and the trip point marked. When it
  trips, a trip card shows the detector, action, spend and evidence steps (highlighted in the
  table); `stop_with_summary` runs show the partial answer.
- **Bench:** run the bench; dollars saved, runs stopped, false trips and the per-case table.

Standard library HTTP server bound to 127.0.0.1, one HTML page, vanilla JS, hand-drawn SVG, a
strict CSP, no CDN, light and dark via `prefers-color-scheme`.

## Real models (optional)

```bash
make live MODEL=anthropic     # needs ANTHROPIC_API_KEY; ANTHROPIC_MODEL overrides (default claude-sonnet-5-5)
make live MODEL=openai        # needs OPENAI_API_KEY; OPENAI_MODEL overrides
make live MODEL=ollama        # needs `ollama serve`; OLLAMA_MODEL / OLLAMA_URL override
```

A deliberately loop-prone task: find a price that the search tool never returns. The adapters
(`demo_agents/models/http.py`) use only `urllib`, no SDKs, take token counts from each API's usage
field, and stop with a clear message (exit 2) when a key or server is missing. Real model ids are
priced at the `fallback` rate in `config/pricing.yaml`, which is illustrative too. Not run for
this release; nothing in the tests or the demo needs them.

## Layout

```
agentmeter/            the library: Meter, Step, Trip, Decision, pricing, receipts, similarity
  detectors/           loop, retry_storm, no_progress, context_growth, ping_pong
demo_agents/           reference loop, scripted agents, CLI, live task
  models/              mock (scripted) and stdlib HTTP adapters
config/                budgets.yaml, detectors.yaml, pricing.yaml (illustrative), models.yaml
demo/cases/*.json      the eight cases and their expected outcomes
bench/run_bench.py     metered vs unmetered, false trips
ui/                    server.py, index.html, app.js
docs/architecture.md   diagram
```

See [docs/architecture.md](docs/architecture.md) for the flow.

## What this is not

- **Not a guarantee.** Detectors are heuristics with thresholds. They will sometimes stop a run
  that would have recovered, and they will miss loops that vary their arguments more than the
  similarity threshold allows.
- **Not an invoice.** Costs are estimates from a pricing table, and the shipped table is
  illustrative mock prices, not any provider's real prices.
- **Not real agents.** The scripted mock agents reproduce failure shapes deterministically. Real
  agents are messier, and the real-model mode has not been benchmarked here.
- **Not a replacement for provider-side spend limits.** It is a complement at the task level.
- **Not a framework plugin or a tracing backend.** No billing integrations, no distributed
  tracing. OpenTelemetry export of receipts is future work.
- **Synthetic data only.** The company, product, SKU, documents and prices in the demo are invented.

## License

MIT. See [LICENSE](LICENSE).
