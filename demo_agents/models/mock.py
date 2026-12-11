"""Scripted mock model. Default everywhere; no key, no network, fully deterministic.

It plays the agent's script turn by turn. Token counts are not guessed from text: input tokens are
the conversation's tracked context size, output tokens come from the script. If the agent is
scripted to heed warnings, the first agentmeter note makes it answer instead of continuing."""
from __future__ import annotations

import json

from demo_agents.models.base import Reply

MODEL_LATENCY_S = 1.2


class MockModel:
    def __init__(self, agent):
        self.agent = agent
        self.model_id = agent.model_id
        self.turns = 0

    def complete(self, conv) -> Reply:
        if self.agent.heeds_warnings and conv.notes:
            final = self.agent.heeded_answer(conv)
            return Reply(self.model_id, json.dumps({"final": final}), conv.tokens, 180, final=final, latency_s=MODEL_LATENCY_S)
        turn = self.agent.turn(self.turns, conv)
        self.turns += 1
        body = {"final": turn.final} if turn.final is not None else {"thought": turn.thought, "calls": turn.calls}
        return Reply(self.model_id, json.dumps(body), conv.tokens, turn.tokens_out, calls=list(turn.calls),
                     final=turn.final, latency_s=MODEL_LATENCY_S)

    def summarize(self, conv) -> Reply:
        final = self.agent.partial_answer(conv)
        return Reply(self.model_id, json.dumps({"final": final}), conv.tokens, 220, final=final, latency_s=MODEL_LATENCY_S)
