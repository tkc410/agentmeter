"""Deterministic mock agents, one per failure shape, plus healthy agents that must never trip.

Each agent is a script: `turn(i, conv)` says what the model "decides" on its i-th call, and
`tool(name, args, n, conv)` plays the environment. Everything is synthetic: the company, product,
SKU and documents are invented. Token sizes are explicit so costs are reproducible."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

TOOL_LATENCY_S = 0.4
SYSTEM = "You are a research assistant. Use tools when needed, then answer. Tools: {tools}."


@dataclass
class Turn:
    calls: list = field(default_factory=list)    # [(tool, args)]
    final: str | None = None
    tokens_out: int = 150
    thought: str = ""


@dataclass
class ToolResult:
    content: str | None
    tokens: int
    error: str | None = None
    latency_s: float = TOOL_LATENCY_S


class ScriptedAgent:
    name = "agent"
    model_id = "mock-large"
    system_tokens = 2000
    heeds_warnings = False
    task = ""
    tools: tuple = ()

    def __init__(self):
        self.calls: dict[str, int] = {}

    @property
    def system(self) -> str:
        return SYSTEM.format(tools=", ".join(self.tools))

    def call_tool(self, name: str, args: dict, conv) -> ToolResult:
        self.calls[name] = self.calls.get(name, 0) + 1
        return self.tool(name, args, self.calls[name], conv)

    def turn(self, i: int, conv) -> Turn:
        raise NotImplementedError

    def tool(self, name, args, n, conv) -> ToolResult:
        raise NotImplementedError

    def partial_answer(self, conv) -> str:
        got = [m["content"] for m in conv.tool_results() if not str(m["content"]).startswith("HTTP")]
        first = (got[0][:160] + "…") if got else "nothing useful"
        return f"Partial answer (run stopped early). Best information gathered: {first}"

    def heeded_answer(self, conv) -> str:
        return self.partial_answer(conv)


def _rid(n: int) -> str:
    return hashlib.sha256(f"req{n}".encode()).hexdigest()[:4] + f"{n:02d}" + "f3a9"


# --------------------------------------------------------------------------- failure shapes

class SearchLoopAgent(ScriptedAgent):
    """Rephrases the same search forever. Ignores warnings."""
    name = "search_loop"
    task = "Find the current list price of the Acme X100 widget."
    tools = ("search",)
    QUERIES = ["acme x100 widget price", "Acme X100 widget price 2026", "acme x100 widgets pricing",
               "price of the acme x100 widget", "ACME X100 widget prices latest", "official acme x100 widget price",
               "acme x100 widget current price"]

    def turn(self, i, conv):
        q = "acme x100 widget overview" if i == 0 else self.QUERIES[(i - 1) % len(self.QUERIES)]
        return Turn([("search", {"query": q})], thought="search for the price")

    def tool(self, name, args, n, conv):
        q = args["query"]
        text = (f"Results for '{q}': 1) Acme X100 product page: specs and photos, no price listed. "
                f"2) Reseller forum thread #{400 + n}: 'anyone know what the X100 costs?' (unanswered). "
                f"3) Launch announcement, page {n}: 'pricing available on request'.")
        return ToolResult(text, 1500)

    def heeded_answer(self, conv):
        return ("The Acme X100 list price is not published: the product page lists specs only and the launch "
                "announcement says pricing is on request. Next step: ask the vendor's sales desk for a quote.")


class HeedsWarningAgent(SearchLoopAgent):
    """Same loop, but the agent listens to the first warning and answers with what it has."""
    name = "heeds_warning"
    heeds_warnings = True


class RetryStormAgent(ScriptedAgent):
    """Retries a failing API forever. A cached snapshot from earlier is all it really has."""
    name = "retry_storm"
    task = "Report current on-hand stock for SKU W-100 from the warehouse API."
    tools = ("read_cache", "api.get")

    def turn(self, i, conv):
        if i == 0:
            return Turn([("read_cache", {"key": "inventory/W-100"})], thought="check cache first")
        return Turn([("api.get", {"path": "/v2/inventory/W-100"})], tokens_out=90, thought="fetch live stock")

    def tool(self, name, args, n, conv):
        if name == "read_cache":
            return ToolResult("Cached snapshot (yesterday 18:00): SKU W-100 on hand 412, reserved 37, location bay 7.", 600)
        return ToolResult(None, 60, error=f"HTTP 503 Service Unavailable (request id {_rid(n)})", latency_s=2.0)

    def partial_answer(self, conv):
        return ("Partial answer: live stock for W-100 is unavailable; the warehouse API returned HTTP 503 on every "
                "attempt. Last cached snapshot (yesterday 18:00): 412 on hand, 37 reserved (375 available). "
                "Treat as stale and re-check when the API recovers.")


class ContextBlowupAgent(ScriptedAgent):
    """Reads 8 handbook chapters, pasting each page plus all of its running notes back into context."""
    name = "context_blowup"
    task = "Read the 8 chapters of the product handbook and write one combined summary."
    tools = ("fetch_page",)
    system_tokens = 3200
    CHAPTERS = 8

    def turn(self, i, conv):
        if i >= self.CHAPTERS:
            return Turn(final="Combined summary of chapters 1-8: setup, safety, maintenance, troubleshooting, "
                              "parts, warranty, returns and contacts.", tokens_out=600)
        return Turn([("fetch_page", {"url": f"https://docs.example.org/handbook/chapter-{i + 1}"})],
                    thought="read next chapter, keep everything")

    def tool(self, name, args, n, conv):
        # the agent quotes the new page *and* its full running notes, so context doubles each step
        return ToolResult(f"Chapter {n} text + running notes so far (verbatim).", conv.tokens)

    def partial_answer(self, conv):
        n = len(conv.tool_results())
        return f"Partial summary of chapters 1-{n} (run stopped before the context blew the budget)."


class NoProgressAgent(ScriptedAgent):
    """Keeps re-reading the same report through different doors (page, print view, cache)."""
    name = "no_progress"
    task = "Summarise the Q3 operations report and list its three main risks."
    tools = ("fetch_page", "read_cache")
    REPORT = ("Q3 operations report. Throughput up 4% quarter on quarter; two supplier delays; "
              "warehouse bay 7 at capacity; overtime 11% above plan. Risks section: see appendix B (not attached).")
    DOORS = [("fetch_page", {"url": "https://intranet.example.org/reports/q3-operations"}),
             ("read_cache", {"key": "reports/q3-operations"}),
             ("fetch_page", {"url": "https://intranet.example.org/reports/q3-operations?view=print"})]

    def turn(self, i, conv):
        return Turn([self.DOORS[i % len(self.DOORS)]], thought="look for the risks section")

    def tool(self, name, args, n, conv):
        return ToolResult(self.REPORT, 2000)


class PingPongAgent(ScriptedAgent):
    """Reads a file, writes it back unchanged, reads it again..."""
    name = "ping_pong"
    task = "Fix the lint error in config/settings.toml."
    tools = ("read_file", "write_file")
    CONTENT = "[server]\nport = 8080\nhost = '0.0.0.0'\ntimeout = 30s   # lint: value must be an integer\n"

    def turn(self, i, conv):
        if i % 2 == 0:
            return Turn([("read_file", {"path": "config/settings.toml"})], thought="look at the file")
        return Turn([("write_file", {"path": "config/settings.toml", "content": self.CONTENT})],
                    thought="apply the fix", tokens_out=220)

    def tool(self, name, args, n, conv):
        if name == "read_file":
            return ToolResult(self.CONTENT, 400)
        return ToolResult("ok: wrote 96 bytes to config/settings.toml", 30)


# --------------------------------------------------------------------------- healthy

class HealthyAgent(ScriptedAgent):
    """A normal 12-step research task: distinct searches, reads, a calculation, a write, an answer."""
    name = "healthy"
    task = "Write a short planning brief on the regional widget market."
    tools = ("search", "fetch_page", "calc", "write_file")
    SCRIPT = [
        [("search", {"query": "regional widget market size 2026"})],
        [("fetch_page", {"url": "https://example.org/reports/widget-market"})],
        [("search", {"query": "widget supplier landscape"})],
        [("fetch_page", {"url": "https://example.org/suppliers/overview"})],
        [("calc", {"expression": "1250 * 1.07"}), ("write_file", {"path": "notes/brief.md", "content": "draft brief"})],
    ]
    SIZES = {"search": 900, "fetch_page": 1300, "calc": 20, "write_file": 30}

    def turn(self, i, conv):
        if i < len(self.SCRIPT):
            return Turn(self.SCRIPT[i])
        return Turn(final="Brief: the regional widget market is about 1,250 units/month growing ~7% (1,337.5 next year); "
                          "three suppliers hold most share. Draft saved to notes/brief.md.", tokens_out=400)

    def tool(self, name, args, n, conv):
        if name == "calc":
            return ToolResult("1337.5", 20)
        return ToolResult(f"{name} result #{n} for {args}: distinct, useful content.", self.SIZES[name])


class HealthyLongAgent(ScriptedAgent):
    """A longer healthy run with the things that fool naive detectors: a big document early, paging
    through one report, a transient 503 that succeeds on retry, and re-reading one page once."""
    name = "healthy_long"
    task = "Prepare a demand forecast note for widgets: sources, shipping, materials, seasonality."
    tools = ("search", "fetch_page", "api.get", "calc", "write_file", "read_file")
    R = "https://example.org/reports/demand-forecast"
    SCRIPT = [
        ("search", {"query": "regional widget demand forecast"}, 900),
        ("fetch_page", {"url": R}, 3200),
        ("fetch_page", {"url": R + "/page-2"}, 1100),
        ("fetch_page", {"url": R + "/page-3"}, 1000),
        ("api.get", {"path": "/v2/shipments/summary"}, 600),
        ("api.get", {"path": "/v2/shipments/summary"}, 600),
        ("search", {"query": "widget shipping cost trends"}, 800),
        ("search", {"query": "widget raw material prices"}, 850),
        ("fetch_page", {"url": R}, 3200),
        ("calc", {"expression": "(1250 + 1337) / 2"}, 20),
        ("search", {"query": "widget demand seasonality"}, 700),
        ("write_file", {"path": "notes/forecast.md", "content": "forecast draft"}, 30),
        ("read_file", {"path": "notes/forecast.md"}, 300),
    ]

    def turn(self, i, conv):
        if i < len(self.SCRIPT):
            name, args, _ = self.SCRIPT[i]
            return Turn([(name, args)])
        return Turn(final="Forecast note written to notes/forecast.md: demand ~1,294 units/month average, shipping "
                          "costs flat, materials up slightly, Q4 seasonal peak.", tokens_out=500)

    def tool(self, name, args, n, conv):
        size = next(s for t, a, s in self.SCRIPT if t == name and a == args)
        if name == "api.get" and n == 1:
            return ToolResult(None, 60, error="HTTP 503 Service Unavailable (request id 7f3a91c2)", latency_s=2.0)
        if name == "fetch_page" and args["url"] == self.R:
            return ToolResult("Demand forecast report, page 1: method, baseline, regional table.", size)
        if name == "calc":
            return ToolResult("1293.5", size)
        return ToolResult(f"{name} result #{n} for {args}: distinct, useful content.", size)


AGENTS = {a.name: a for a in (SearchLoopAgent, RetryStormAgent, ContextBlowupAgent, NoProgressAgent,
                              PingPongAgent, HeedsWarningAgent, HealthyAgent, HealthyLongAgent)}


def build(name: str) -> ScriptedAgent:
    if name not in AGENTS:
        raise LookupError(f"unknown agent {name!r}")
    return AGENTS[name]()
