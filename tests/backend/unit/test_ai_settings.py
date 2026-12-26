"""Testing and saving the AI provider, its key and the model."""
import litellm
import pytest

from backend.api.dependencies import get_resume_helper
from backend.core.infrastructure.config.env_loader import EnvLoader
from backend.core.infrastructure.providers import litellm_provider

GOOD, BAD = "sk-good-key", "sk-bad-key"


def answer(content="Hi", finish_reason="stop"):
    return litellm.ModelResponse(choices=[{"message": {"content": content}, "finish_reason": finish_reason}])


@pytest.fixture
def service(client, monkeypatch, tmp_path):
    """The app with empty settings, and an AI that accepts only the good key."""
    for names in EnvLoader.KEY_NAMES.values():
        for name in names:
            monkeypatch.setenv(name, "")
    for name in ("RESUME_HELPER_LAST_PROVIDER", "RESUME_HELPER_LAST_MODEL"):
        monkeypatch.setenv(name, "")
    service = get_resume_helper()
    monkeypatch.setattr(service, "litellm_provider", service.litellm_provider)
    monkeypatch.setattr(service, "ai_workflows", service.ai_workflows)
    monkeypatch.setattr(service.env_loader, "env_file_path", str(tmp_path / "settings.env"))
    service.calls = []

    def completion(**kwargs):
        service.calls.append(kwargs)
        if kwargs["api_key"] == BAD:
            raise ValueError("Incorrect API key provided")
        return answer()

    monkeypatch.setattr(litellm_provider, "completion", completion)
    return service


@pytest.fixture
def test_key(client):
    def send(provider="OpenAI", api_key="", model="openai/sample"):
        return client.post("/api/ai/test-api-key", json={"provider": provider, "api_key": api_key, "model": model}).json()
    return send


class TestKeyCheck:
    def test_working_key_is_saved_and_used(self, service, test_key):
        assert test_key(api_key=f" {GOOD}\n")["success"]
        assert service.env_loader.get_saved_provider_config() == ("openai", "openai/sample", GOOD)
        assert service.litellm_provider.api_key == GOOD
        assert service.ai_workflows.llm_provider is service.litellm_provider

    def test_wrong_key_is_reported_and_changes_nothing(self, service, test_key):
        test_key(api_key=GOOD)
        settings, provider = service.env_loader.load_env_vars(), service.litellm_provider

        result = test_key(provider="Anthropic (Claude)", api_key=BAD)
        assert result["success"] is False
        assert "Incorrect API key provided" in result["message"]
        assert service.env_loader.load_env_vars() == settings
        assert service.litellm_provider is provider

    def test_word_valid_in_an_error_is_not_a_yes(self, service, test_key, monkeypatch):
        def refuse(**kwargs):
            raise ValueError("invalid x-api-key; max_tokens was not successful")
        monkeypatch.setattr(litellm_provider, "completion", refuse)
        assert test_key(api_key=GOOD)["success"] is False
        assert service.env_loader.load_env_vars() == {}

    def test_empty_key_tests_the_saved_one(self, service, test_key):
        test_key(api_key=GOOD)
        assert test_key(api_key="")["success"]
        assert service.calls[-1]["api_key"] == GOOD
        assert service.env_loader.load_env_vars()["OPENAI_API_KEY"] == GOOD

    def test_missing_key_is_reported_without_asking_the_provider(self, service, test_key):
        result = test_key(api_key="  ")
        assert (result["success"], result["message"]) == (False, "Please enter an API key first.")
        assert service.calls == []

    @pytest.mark.parametrize("content", ["Hel", "", None])
    def test_answer_cut_off_by_the_short_limit_counts_as_yes(self, service, test_key, monkeypatch, content):
        monkeypatch.setattr(litellm_provider, "completion", lambda **kwargs: answer(content, "length"))
        assert test_key(api_key=GOOD)["success"]

    def test_google_key_is_found_again_after_a_restart(self, service, test_key):
        assert test_key("Google (Gemini)", GOOD, "gemini/sample")["success"]
        assert service.env_loader.get_saved_provider_config() == ("google", "gemini/sample", GOOD)

    def test_local_ai_needs_no_key_and_keeps_the_real_one(self, service, test_key):
        test_key(api_key=GOOD)
        assert test_key("LM Studio", "", "openai/local")["success"]
        saved = service.env_loader.load_env_vars()
        assert saved["OPENAI_API_KEY"] == GOOD
        assert saved["RESUME_HELPER_LAST_PROVIDER"] == "LM Studio"

    def test_unknown_provider_is_refused(self, client, service):
        reply = client.post("/api/ai/test-api-key", json={"provider": "Nobody", "api_key": GOOD})
        assert reply.status_code == 400


class TestRememberedChoice:
    def choose(self, client, provider, model=None):
        return client.post("/api/ai/settings", json={"provider": provider, "model": model}).json()

    def test_choice_is_kept_and_the_key_is_never_shown(self, client, service, test_key):
        test_key(api_key=GOOD)
        assert self.choose(client, "Ollama (Local)", "ollama/sample")["has_key"]
        chosen = self.choose(client, "OpenAI", "openai/other")
        assert chosen == {"success": True, "provider": "OpenAI", "model": "openai/other", "has_key": True}

        reply = client.get("/api/ai/settings")
        assert reply.json() == chosen
        assert GOOD not in reply.text
        assert service.env_loader.get_saved_provider_config() == ("openai", "openai/other", GOOD)

    def test_requests_use_the_new_choice_at_once(self, client, service, test_key):
        test_key(api_key=GOOD)
        self.choose(client, "LM Studio", "openai/local")
        assert service.ai_workflows.llm_provider.provider == "lmstudio"

    def test_choosing_does_not_contact_the_provider(self, client, service):
        assert self.choose(client, "OpenAI", "openai/sample")["has_key"] is False
        assert service.calls == []

    def test_model_of_the_previous_provider_is_forgotten(self, client, service):
        self.choose(client, "Ollama (Local)", "ollama/sample")
        assert self.choose(client, "LM Studio")["model"] is None
        assert service.env_loader.get_saved_provider_config()[:2] == ("lmstudio", None)

    def test_first_start_uses_the_local_ai(self, service):
        assert service.env_loader.get_saved_provider_config()[0] == "ollama"

    def test_unknown_provider_is_refused(self, client, service):
        assert client.post("/api/ai/settings", json={"provider": "Nobody"}).status_code == 400
