# Changelog

All notable changes to this project are documented here. Versions follow semver.

## 0.1.0 (2026-12-10)

First release.

### Added
- `Meter`: per-step accounting (tokens, cost, cumulative cost, simulated or real wall time),
  `allow_next()` decisions (`continue`, `warn`, `stop`, `stop_with_summary`), observe-only mode
  (`enforce=False`) that records where a run would have tripped.
- Budgets (`config/budgets.yaml`): `max_usd`, `max_tokens`, `max_tool_calls`, per-tool caps,
  `max_wall_seconds`, `max_context_tokens`, warn fraction, action on exceed; named profiles.
- Pricing from `config/pricing.yaml` (illustrative mock prices, fallback rate for unknown models).
- Five detectors with thresholds in `config/detectors.yaml`: loop (normalized token-set
  similarity), retry storm (masked error classes), no progress (result hashes), context growth
  (super-linear growth + projected cost vs budget), ping-pong (unchanged alternation).
- Receipts per run (`receipts/<run_id>.json`) with steps, detector levels per step, warnings,
  trip with evidence, totals, final answer, status and a one-line summary.
- Reference agent loop and eight deterministic scripted cases: `search_loop`, `retry_storm`,
  `context_blowup`, `ping_pong`, `no_progress`, `heeds_warning`, `healthy`, `healthy_long`.
- CLI (`make demo`, `make cases`, `make view`), `make bench` (metered vs unmetered, dollars
  saved, false trips; exits nonzero on a false trip).
- Browser view (`make ui`): progressive runs, detector and budget gauges, cumulative-cost chart
  with the unmetered projection and the trip point, trip card with evidence, bench tab.
- Optional stdlib-only real-model mode (`make live MODEL=anthropic|openai|ollama`) on a
  loop-prone task.
- 68 unit tests.
