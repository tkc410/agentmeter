"""agentmeter: a circuit breaker for AI agents.

Budgets for tokens, dollars, tool calls and time; detectors for loops, retry storms, no-progress
runs, context blow-ups and ping-pong; a clean stop with a reason and a receipt."""
from agentmeter.meter import SUMMARY_PROMPT, Meter
from agentmeter.pricing import Pricing
from agentmeter.step import Decision, Step, Trip

__version__ = "0.1.0"
__all__ = ["Meter", "Step", "Trip", "Decision", "Pricing", "SUMMARY_PROMPT"]
