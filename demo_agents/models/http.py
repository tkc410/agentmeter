"""Optional real-model adapters using only the standard library (urllib). No SDKs.

Nothing in tests or the default demo needs them. Each one fails fast with a clear message when its
key or server is missing. The model is asked to reply with one JSON object per turn:
  {"tool": "<name>", "args": {...}}   or   {"final": "<answer>"}
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request

from agentmeter.config import load_yaml
from demo_agents.models.base import ModelError, ModelUnavailable, Reply

PROTOCOL = ('Reply with exactly one JSON object and nothing else: {"tool": "<tool name>", "args": {...}} '
            'to call a tool, or {"final": "<your answer>"} to answer.')


def _post(url: str, headers: dict, body: dict, timeout: float = 60.0) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"content-type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        raise ModelError(f"HTTP {e.code} from {url}: {detail}") from None
    except urllib.error.URLError as e:
        raise ModelUnavailable(f"cannot reach {url}: {e.reason}") from None


def parse_reply(text: str) -> tuple[list, str | None]:
    """(calls, final) from the model's text. Unparseable text is treated as a final answer."""
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        obj = json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        obj = None
    if isinstance(obj, dict) and isinstance(obj.get("tool"), str):
        return [(obj["tool"], obj.get("args") or {})], None
    if isinstance(obj, dict) and "final" in obj:
        return [], str(obj["final"])
    return [], (text or "").strip() or "(empty reply)"


def _chat(conv) -> tuple[str, list[dict]]:
    """System text + alternating user/assistant messages (tool results and notes become user turns)."""
    system = conv.messages[0]["content"] + "\n\n" + PROTOCOL
    out: list[dict] = []
    for m in conv.messages[1:]:
        role = "assistant" if m["role"] == "assistant" else "user"
        content = f"Tool result: {m['content']}" if m["role"] == "tool" else str(m["content"])
        if out and out[-1]["role"] == role:
            out[-1]["content"] += "\n\n" + content
        else:
            out.append({"role": role, "content": content})
    return system, out


class _HTTPModel:
    provider = ""

    def __init__(self, cfg: dict):
        self.model_id = os.environ.get(cfg.get("model_id_env", ""), "") or cfg["model_id"]
        self.cfg = cfg

    def _call(self, conv) -> tuple[str, int, int]:
        raise NotImplementedError

    def complete(self, conv) -> Reply:
        t = time.monotonic()
        text, tin, tout = self._call(conv)
        calls, final = parse_reply(text)
        return Reply(self.model_id, text, tin, tout, calls=calls, final=final, latency_s=time.monotonic() - t)

    def summarize(self, conv) -> Reply:
        r = self.complete(conv)
        if r.final is None:                      # it asked for a tool anyway; take its text as the answer
            r.final, r.calls = r.text, []
        return r


class AnthropicModel(_HTTPModel):
    """Messages API over raw HTTP. Model id defaults to claude-sonnet-5-5 (ANTHROPIC_MODEL overrides)."""
    provider = "anthropic"

    def __init__(self, cfg: dict):
        super().__init__(cfg)
        self.key = os.environ.get(cfg["key_env"])
        if not self.key:
            raise ModelUnavailable(f"MODEL=anthropic needs {cfg['key_env']} in the environment. "
                                   "The default scripted mock agents need no key.")

    def _call(self, conv):
        system, msgs = _chat(conv)
        body = {"model": self.model_id, "max_tokens": 1024, "system": system, "messages": msgs}
        data = _post(self.cfg["url"], {"x-api-key": self.key, "anthropic-version": "2023-06-01"}, body)
        if data.get("stop_reason") == "refusal":
            raise ModelError("model declined the request")
        text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        u = data.get("usage") or {}
        return text, int(u.get("input_tokens", 0)), int(u.get("output_tokens", 0))


class OpenAIModel(_HTTPModel):
    provider = "openai"

    def __init__(self, cfg: dict):
        super().__init__(cfg)
        self.key = os.environ.get(cfg["key_env"])
        if not self.key:
            raise ModelUnavailable(f"MODEL=openai needs {cfg['key_env']} in the environment. "
                                   "The default scripted mock agents need no key.")

    def _call(self, conv):
        system, msgs = _chat(conv)
        body = {"model": self.model_id, "messages": [{"role": "system", "content": system}, *msgs],
                "response_format": {"type": "json_object"}}
        data = _post(self.cfg["url"], {"authorization": f"Bearer {self.key}"}, body)
        u = data.get("usage") or {}
        return data["choices"][0]["message"]["content"], int(u.get("prompt_tokens", 0)), int(u.get("completion_tokens", 0))


class OllamaModel(_HTTPModel):
    provider = "ollama"

    def __init__(self, cfg: dict):
        super().__init__(cfg)
        self.url = os.environ.get(cfg.get("url_env", ""), "") or cfg["url"]
        base = self.url.split("/api/")[0]
        try:
            urllib.request.urlopen(base + "/api/tags", timeout=2).read()
        except Exception:
            raise ModelUnavailable(f"MODEL=ollama needs an Ollama server at {base} (run `ollama serve` and "
                                   f"`ollama pull {self.model_id}`). The default scripted mock agents need no server.") from None

    def _call(self, conv):
        system, msgs = _chat(conv)
        body = {"model": self.model_id, "stream": False, "format": "json",
                "messages": [{"role": "system", "content": system}, *msgs]}
        data = _post(self.url, {}, body, 120.0)
        return data["message"]["content"], int(data.get("prompt_eval_count", 0)), int(data.get("eval_count", 0))


ADAPTERS = {"anthropic": AnthropicModel, "openai": OpenAIModel, "ollama": OllamaModel}


def build(provider: str):
    if provider not in ADAPTERS:
        raise ModelUnavailable(f"unknown MODEL={provider!r}; use mock (default), anthropic, openai or ollama")
    cfg = load_yaml("models.yaml")["providers"][provider]
    return ADAPTERS[provider](cfg)
