"""Model lists come from LiteLLM or from the running local server, never from names in this app."""
import re
from pathlib import Path

import litellm
import pytest

from backend.core.infrastructure.config.env_loader import EnvLoader
from backend.core.infrastructure.providers import litellm_provider, model_catalog
from backend.core.infrastructure.providers.litellm_provider import LiteLLMProvider

HOSTED = ["openai", "anthropic", "google", "groq", "perplexity", "xai"]
PREFIX = {"google": "gemini/"}
HELLO = [{"role": "user", "content": "Hello"}]


def entry(provider="openai", price=2, **changes):
    return {"litellm_provider": provider, "mode": "chat", "input_cost_per_token": price / 1_000_000,
            "supports_response_schema": True, "max_output_tokens": 128000, **changes}


class TestHostedModels:
    def test_newest_first_with_the_provider_in_front(self, monkeypatch):
        monkeypatch.setattr(litellm, "model_cost", {
            "sample-4.20": entry(), "sample-5": entry(), "sample-4.7-big": entry(price=4), "sample-4.7-small": entry(price=1),
            "other-9": entry("anthropic"),
        })
        assert model_catalog.list_models("openai") == [
            "openai/sample-5", "openai/sample-4.7-big", "openai/sample-4.7-small", "openai/sample-4.20"]

    @pytest.mark.parametrize("name, changes", [
        ("sample-6-gone", {"deprecation_date": "2020-01-01"}),
        ("sample-6-embedding", {"mode": "embedding"}),
        ("sample-6-picture", {"supported_output_modalities": ["text", "image"]}),
        ("sample-6-voice", {"supports_audio_output": True}),
        ("sample-6-no-json", {"supports_response_schema": False}),
        ("ft:sample-6", {}),
        ("sample-6-latest", {}),
        ("sample-6-cyber", {}),
        ("sample-6-search-preview", {}),
        ("sample-5-2026-01-31", {}),
        ("sample-5-20260131", {}),
    ])
    def test_unusable_models_are_left_out(self, monkeypatch, name, changes):
        monkeypatch.setattr(litellm, "model_cost", {"sample-5": entry(), name: entry(**changes)})
        assert model_catalog.list_models("openai") == ["openai/sample-5"]

    def test_dated_model_is_kept_when_it_is_the_only_one(self, monkeypatch):
        monkeypatch.setattr(litellm, "model_cost", {"sample-5-20260131": entry("anthropic")})
        assert model_catalog.list_models("anthropic") == ["anthropic/sample-5-20260131"]

    def test_model_listed_with_and_without_provider_appears_once(self, monkeypatch):
        monkeypatch.setattr(litellm, "model_cost", {"sample-3": entry("gemini"), "gemini/sample-3": entry("gemini")})
        assert model_catalog.list_models("google") == ["gemini/sample-3"]

    def test_suggested_model_is_the_newest_at_a_moderate_price(self, monkeypatch):
        monkeypatch.setattr(litellm, "model_cost", {
            "sample-7-max": entry(price=8), "sample-7-preview": entry(price=2), "sample-6": entry(price=4), "sample-5": entry(price=1)})
        assert model_catalog.default_model("openai") == "openai/sample-6"

    def test_costly_model_is_suggested_when_there_is_no_other(self, monkeypatch):
        monkeypatch.setattr(litellm, "model_cost", {"sample-7-max": entry(price=8)})
        assert model_catalog.default_model("openai") == "openai/sample-7-max"

    @pytest.mark.parametrize("provider", HOSTED)
    def test_real_list_has_models_for_every_provider(self, client, provider):
        screen_name = next(name for name, value in EnvLoader.PROVIDER_MAPPING.items() if value == provider)
        answer = client.get("/api/ai/models", params={"provider": screen_name}).json()
        assert answer["success"] and answer["default"] in answer["models"]
        assert all(name.startswith(PREFIX.get(provider, provider + "/")) for name in answer["models"])
        for name in answer["models"]:
            model, found_provider, _, _ = litellm.get_llm_provider(name)
            assert found_provider == PREFIX.get(provider, provider + "/")[:-1]


    def test_waits_for_the_download_only_just_after_the_start(self, monkeypatch):
        """A saved new model must not look missing because the download is not finished yet."""
        state = {"source": "local", "is_env_forced": False, "fallback_reason": None}
        pauses = []

        def pause(seconds):
            pauses.append(seconds)
            if len(pauses) == 3:
                state["source"] = "remote"

        monkeypatch.setattr(model_catalog, "get_model_cost_map_source_info", lambda: state)
        monkeypatch.setattr(model_catalog.time, "sleep", pause)
        monkeypatch.setattr(model_catalog, "_DOWNLOAD_DEADLINE", model_catalog.time.monotonic() + 60)
        model_catalog.list_models("openai")
        assert len(pauses) == 3

        state["source"] = "local"
        monkeypatch.setattr(model_catalog, "_DOWNLOAD_DEADLINE", 0)
        model_catalog.list_models("openai")
        assert len(pauses) == 3


class TestLocalModels:
    def reply(self, monkeypatch, data):
        class Reply:
            raise_for_status = staticmethod(lambda: None)
            json = staticmethod(lambda: data)
        asked = []
        monkeypatch.setattr(model_catalog.requests, "get", lambda url, timeout: asked.append(url) or Reply())
        return asked

    def test_ollama(self, client, monkeypatch):
        asked = self.reply(monkeypatch, {"models": [{"name": "sample:7b"}, {"name": "sample-embed"}]})
        answer = client.get("/api/ai/models", params={"provider": "Ollama (Local)"}).json()
        assert answer == {"success": True, "models": ["ollama/sample:7b"], "default": "ollama/sample:7b"}
        assert asked == ["http://localhost:11434/api/tags"]

    def test_lm_studio_at_a_changed_address(self, client, monkeypatch):
        monkeypatch.setenv("LMSTUDIO_API_BASE", "http://localhost:4321/v1")
        asked = self.reply(monkeypatch, {"data": [{"id": "openai/sample"}, {"id": "whisper-1"}]})
        answer = client.get("/api/ai/models", params={"provider": "LM Studio"}).json()
        assert answer["models"] == ["openai/openai/sample"]
        assert asked == ["http://localhost:4321/v1/models"]

    def test_nothing_is_offered_when_the_server_is_not_running(self, client, monkeypatch):
        def refuse(url, timeout):
            raise ConnectionError("refused")
        monkeypatch.setattr(model_catalog.requests, "get", refuse)
        answer = client.get("/api/ai/models", params={"provider": "Ollama (Local)"}).json()
        assert answer == {"success": True, "models": [], "default": None}


class TestRequests:
    @pytest.fixture
    def sent(self, monkeypatch):
        calls = []

        def record(**kwargs):
            calls.append(kwargs)
            return litellm.ModelResponse(choices=[{"message": {"content": "ok"}, "finish_reason": "stop"}])

        monkeypatch.setattr(litellm_provider, "completion", record)
        return calls

    @pytest.mark.parametrize("provider, saved, expected", [
        ("google", "sample-3", "gemini/sample-3"),
        ("xai", "sample-3", "xai/sample-3"),
        ("groq", "openai/sample-3", "groq/openai/sample-3"),
        ("openai", "openai/sample-3", "openai/sample-3"),
        ("ollama", "sample:7b", "ollama_chat/sample:7b"),
        # A model of another provider must not take this provider's key to that provider
        ("anthropic", "openai/sample-3", "anthropic/openai/sample-3"),
    ])
    def test_old_saved_names_reach_the_right_provider(self, sent, provider, saved, expected):
        assert LiteLLMProvider(provider, saved, "key").prompt_function(HELLO)["success"]
        assert sent[0]["model"] == expected

    def test_suggested_model_is_used_when_none_was_chosen(self, sent, monkeypatch):
        monkeypatch.setattr(litellm, "model_cost", {"sample-5": entry()})
        LiteLLMProvider("openai", None, "key").prompt_function(HELLO)
        assert sent[0]["model"] == "openai/sample-5"

    def test_answer_length_stays_within_the_models_limit(self, sent, monkeypatch):
        monkeypatch.setattr(litellm, "model_cost", {"sample-5": entry(max_output_tokens=8000)})
        provider = LiteLLMProvider("openai", "sample-5", "key")
        provider.prompt_function(HELLO, max_tokens=25000)
        provider.prompt_function(HELLO, max_tokens=500)
        assert [call["max_tokens"] for call in sent] == [8000, 500]


def test_no_model_names_in_the_app():
    names = re.compile(r"""["'][\w/]*(gpt-\d|claude-[a-z0-9]|gemini-\d|grok-\d|llama-?\d|sonar-)""")
    backend = Path(__file__).parents[3] / "backend"
    found = [f"{path.name}: {line.strip()}" for path in backend.rglob("*.py")
             for line in path.read_text(encoding="utf-8").splitlines() if names.search(line)]
    assert found == []
