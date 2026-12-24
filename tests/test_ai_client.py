import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from isekai_dm.ai.client import (
    OFFLINE_TEXT,
    AnthropicClient,
    DMClientError,
    DMRequest,
    OfflineClient,
    ScriptedClient,
    Usage,
    text_result,
    tool_result,
)
from isekai_dm.bot.config import Settings

ROOT = Path(__file__).resolve().parents[1]


def _request(**kw):
    base = {"model": "claude-sonnet-5-5", "max_tokens": 1500, "effort": "low", "tools": [{"name": "request_check"}],
            "system": [{"type": "text", "text": "rules"}], "messages": [{"role": "user", "content": "hi"}]}
    return DMRequest(**{**base, **kw})


def test_ai_settings_and_defaults():
    s = Settings.from_env({})
    assert (s.dm_model, s.helper_model, s.dm_effort) == ("claude-sonnet-5-5", "claude-haiku-5-5", "low")
    assert (s.dm_max_tokens, s.session_token_budget, s.dm_log_lines) == (1500, 1_000_000, 40)
    assert s.world_primer == "lore/aetheris.md" and s.anthropic_api_key == ""
    s = Settings.from_env({"ANTHROPIC_API_KEY": "sk-secret", "DM_MODEL": "claude-opus-5-5", "DM_EFFORT": "medium",
                           "SESSION_TOKEN_BUDGET": "1000", "WORLD_PRIMER": "lore/x.md"})
    assert s.anthropic_api_key == "sk-secret" and s.dm_model == "claude-opus-5-5" and s.dm_effort == "medium"
    assert s.session_token_budget == 1000 and s.world_primer == "lore/x.md"
    assert "sk-secret" not in repr(s)


def test_env_example_lists_ai_keys():
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    for key in ("ANTHROPIC_API_KEY", "DM_MODEL", "DM_EFFORT", "SESSION_TOKEN_BUDGET", "WORLD_PRIMER"):
        assert f"{key}=" in lines


def test_result_helpers():
    r = text_result("The gate opens.", Usage(100, 20))
    assert r.text == "The gate opens." and r.tool_calls == [] and r.stop_reason == "end_turn"
    r = tool_result("Roll!", ("t1", {"character": "Kaito"}), usage=Usage(10, 5, cache_read_tokens=7))
    assert r.stop_reason == "tool_use" and r.tool_calls == [{"type": "tool_use", "id": "t1", "name": "request_check",
                                                             "input": {"character": "Kaito"}}]
    assert r.text == "Roll!" and r.usage.total == 22


def test_scripted_client_plays_in_order_and_records():
    client = ScriptedClient([text_result("one"), text_result("two")])
    assert client.respond(_request()).text == "one"
    assert client.respond(_request(max_tokens=9)).text == "two"
    assert [r.max_tokens for r in client.requests] == [1500, 9]
    with pytest.raises(AssertionError, match="more calls than scripted"):
        client.respond(_request())


def test_offline_client_spends_nothing():
    r = OfflineClient().respond(_request())
    assert r.text == OFFLINE_TEXT and r.usage.total == 0 and r.model == "offline"


class _StubMessages:
    def __init__(self, response=None, error=None):
        self.calls, self.response, self.error = [], response, error

    def create(self, **kw):
        self.calls.append(kw)
        if self.error:
            raise self.error
        return self.response


def _stub_sdk(messages):
    return SimpleNamespace(beta=SimpleNamespace(messages=messages))


def _block(**kw):
    return SimpleNamespace(**kw, to_dict=lambda: dict(kw))


def test_anthropic_client_builds_the_call_and_reads_the_reply():
    response = SimpleNamespace(
        content=[_block(type="thinking", thinking="", signature="s"), _block(type="text", text="Mist rolls in."),
                 _block(type="tool_use", id="t1", name="request_check", input={"character": "Kaito"})],
        stop_reason="tool_use", model="claude-sonnet-5-5",
        usage=SimpleNamespace(input_tokens=120, output_tokens=40, cache_creation_input_tokens=None,
                              cache_read_input_tokens=3000))
    messages = _StubMessages(response)
    client = AnthropicClient("sk-x", sdk=_stub_sdk(messages))
    r = client.respond(_request())
    call = messages.calls[0]
    assert call["model"] == "claude-sonnet-5-5" and call["max_tokens"] == 1500
    assert call["output_config"] == {"effort": "low"}
    assert call["fallbacks"] == "default" and call["betas"] == ["server-side-fallback-2026-07-01"]
    assert call["tools"] == [{"name": "request_check"}] and call["system"][0]["text"] == "rules"
    assert "tool_choice" not in call
    assert r.text == "Mist rolls in." and r.tool_calls[0]["id"] == "t1"
    assert r.content[0]["type"] == "thinking"           # kept whole, to send back unchanged
    assert r.usage == Usage(120, 40, 0, 3000)


def test_anthropic_client_no_fallback_for_models_without_it():
    response = SimpleNamespace(content=[], stop_reason="end_turn", model="claude-haiku-5-5",
                               usage=SimpleNamespace(input_tokens=1, output_tokens=1, cache_creation_input_tokens=0,
                                                     cache_read_input_tokens=0))
    messages = _StubMessages(response)
    AnthropicClient("sk-x", sdk=_stub_sdk(messages)).respond(_request(model="claude-haiku-5-5"))
    assert "fallbacks" not in messages.calls[0] and "betas" not in messages.calls[0]


def test_anthropic_client_wraps_api_errors():
    anthropic = pytest.importorskip("anthropic")
    messages = _StubMessages(error=anthropic.APIConnectionError(request=SimpleNamespace(method="POST", url="x")))
    with pytest.raises(DMClientError):
        AnthropicClient("sk-x", sdk=_stub_sdk(messages)).respond(_request())


def test_importing_the_client_does_not_import_anthropic():
    code = "import sys, isekai_dm.ai.client, isekai_dm.bot.core; print('anthropic' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT, check=True)
    assert out.stdout.strip() == "False"


def test_structured_output_request():
    from isekai_dm.ai.client import json_result
    response = SimpleNamespace(content=[_block(type="text", text='{"summary": "ok"}')], stop_reason="end_turn",
                               model="claude-haiku-5-5",
                               usage=SimpleNamespace(input_tokens=1, output_tokens=1, cache_creation_input_tokens=0,
                                                     cache_read_input_tokens=0))
    messages = _StubMessages(response)
    schema = {"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"],
              "additionalProperties": False}
    r = AnthropicClient("sk-x", sdk=_stub_sdk(messages)).respond(
        _request(model="claude-haiku-5-5", tools=[], output_schema=schema))
    call = messages.calls[0]
    assert call["output_config"] == {"effort": "low", "format": {"type": "json_schema", "schema": schema}}
    assert "tools" not in call
    assert r.json() == {"summary": "ok"}
    assert json_result({"a": 1}, Usage(3, 4)).json() == {"a": 1}


def test_bad_json_is_a_client_error():
    with pytest.raises(DMClientError, match="not valid JSON"):
        text_result("{not json").json()


def test_bible_setting():
    assert Settings.from_env({}).bible_max_chars == 12_000
    assert Settings.from_env({"BIBLE_MAX_CHARS": "500"}).bible_max_chars == 500
