"""Each AI provider must use its own key and address, whatever was used before it."""
import os

import litellm
import pytest

from backend.core.infrastructure.providers import litellm_provider
from backend.core.infrastructure.providers.litellm_provider import LiteLLMProvider

REAL_KEY = "sk-real-openai-key"
PLACEHOLDER = "sk-no-key-required"
HELLO = [{"role": "user", "content": "Hello"}]


@pytest.fixture
def sent(monkeypatch):
    """Record what is sent to LiteLLM."""
    calls = []

    def record(**kwargs):
        calls.append(kwargs)
        return litellm.ModelResponse(choices=[{"message": {"content": "ok"}, "finish_reason": "stop"}])

    monkeypatch.setattr(litellm_provider, "completion", record)
    monkeypatch.setenv("OPENAI_API_KEY", REAL_KEY)
    monkeypatch.setattr(litellm, "api_base", None)
    return calls


def test_local_ai_does_not_replace_the_real_key(sent):
    before = dict(os.environ)
    for provider in ("openai", "lmstudio", "llamacpp", "ollama", "openai"):
        assert LiteLLMProvider(provider, "some-model").prompt_function(HELLO)["success"]

    assert [call["api_key"] for call in sent] == [REAL_KEY, PLACEHOLDER, PLACEHOLDER, PLACEHOLDER, REAL_KEY]
    assert [call.get("api_base") for call in sent] == [
        None, "http://localhost:1234/v1", "http://localhost:8080/v1", "http://localhost:11434", None]
    assert dict(os.environ) == before
    assert litellm.api_base is None


def test_two_providers_can_be_used_side_by_side(sent):
    local, hosted = LiteLLMProvider("lmstudio", "a"), LiteLLMProvider("openai", "b")
    hosted.prompt_function(HELLO)
    local.prompt_function(HELLO)
    assert (sent[0]["api_key"], sent[0].get("api_base")) == (REAL_KEY, None)
    assert (sent[1]["api_key"], sent[1]["api_base"]) == (PLACEHOLDER, "http://localhost:1234/v1")


def test_lemonade_request_does_not_contain_a_key(sent, monkeypatch):
    posted = {}

    class Reply:
        status_code = 200
        raise_for_status = staticmethod(lambda: None)
        json = staticmethod(lambda: {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]})

    monkeypatch.setattr("requests.post", lambda url, json, timeout: posted.update(url=url, json=json) or Reply())
    assert LiteLLMProvider("lemonade", "openai/some-model").prompt_function(HELLO)["success"]
    assert posted == {"url": "http://localhost:13305/api/v1/chat/completions",
                      "json": {"model": "some-model", "messages": HELLO, "enable_thinking": False}}


@pytest.mark.parametrize("name", ["GOOGLE_API_KEY", "GEMINI_API_KEY"])
def test_google_key_is_found_under_both_names(sent, monkeypatch, name):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv(name, "google-key")
    LiteLLMProvider("google", "gemini/some-model").prompt_function(HELLO)
    assert sent[0]["api_key"] == "google-key"
