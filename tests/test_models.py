"""Optional real-model adapters fail clearly without keys or servers; replies parse. No network."""
import pytest

from demo_agents import cli
from demo_agents.models import http
from demo_agents.models.base import ModelUnavailable


@pytest.mark.parametrize("provider,env", [("anthropic", "ANTHROPIC_API_KEY"), ("openai", "OPENAI_API_KEY")])
def test_missing_key_is_a_clear_error(provider, env, monkeypatch):
    monkeypatch.delenv(env, raising=False)
    with pytest.raises(ModelUnavailable, match=env):
        http.build(provider)


def test_ollama_unreachable(monkeypatch):
    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:9/api/chat")
    with pytest.raises(ModelUnavailable, match="Ollama server"):
        http.build("ollama")


def test_anthropic_default_model_id_overridable(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-not-a-key")
    monkeypatch.delenv("ANTHROPIC_MODEL", raising=False)
    assert http.build("anthropic").model_id == "claude-sonnet-5-5"
    monkeypatch.setenv("ANTHROPIC_MODEL", "some-other-id")
    assert http.build("anthropic").model_id == "some-other-id"


def test_unknown_provider():
    with pytest.raises(ModelUnavailable, match="unknown MODEL"):
        http.build("nope")


def test_parse_reply():
    assert http.parse_reply('{"tool": "search", "args": {"query": "x"}}') == ([("search", {"query": "x"})], None)
    assert http.parse_reply('Sure. {"final": "42"}') == ([], "42")
    assert http.parse_reply("no json here") == ([], "no json here")


def test_live_needs_a_real_model(monkeypatch, capsys):
    monkeypatch.setenv("MODEL", "mock")
    assert cli.main(["live"]) == 2
    monkeypatch.setenv("MODEL", "anthropic")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert cli.main(["live"]) == 2
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().err
