# One command per thing. Everything runs on deterministic scripted mock agents (no API key).
UV    ?= $(shell command -v uv 2>/dev/null || echo /opt/homebrew/bin/uv)
CASE  ?= search_loop
RUN   ?= latest
MODEL ?= mock
export MODEL

.PHONY: help demo cases view bench live ui test clean

help:
	@echo "make demo CASE=search_loop|retry_storm|context_blowup|healthy|ping_pong|no_progress|heeds_warning|healthy_long"
	@echo "make cases                    list the scripted cases"
	@echo "make view RUN=<run_id>|latest print a receipt"
	@echo "make bench                    every case with and without the meter; dollars saved, false trips"
	@echo "make live MODEL=anthropic|openai|ollama   loop-prone task on a real model (needs a key or server)"
	@echo "make ui                       browser view on http://127.0.0.1:8768"
	@echo "make test                     unit tests"
	@echo "make clean                    delete receipts"

demo:
	$(UV) run python -m demo_agents.cli demo $(CASE)

cases:
	$(UV) run python -m demo_agents.cli cases

view:
	$(UV) run python -m demo_agents.cli view $(RUN)

bench:
	$(UV) run python -m bench.run_bench

live:
	$(UV) run python -m demo_agents.cli live

ui:
	$(UV) run python ui/server.py --port 8768

test:
	$(UV) run pytest -q

clean:
	rm -f receipts/*.json
