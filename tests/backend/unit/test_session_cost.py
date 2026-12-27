"""The AI cost is one total for the whole session, and counts every paid answer exactly once."""
import json
import threading

import litellm
import pytest

from backend.api.dependencies import get_resume_helper
from backend.core.infrastructure.config.env_loader import EnvLoader
from backend.core.infrastructure.providers import cost_tracker, litellm_provider, model_catalog

ANALYSIS_FIELDS = ("position_title", "company_name", "required_skills", "keywords_for_ats", "strategic_application_tips",
                   "match_score", "skills_match", "experience_match", "education_match", "match_summary")


def price(model, tokens_in=5000, tokens_out=3000):
    info = litellm.model_cost.get(model) or litellm.model_cost[model.split("/", 1)[1]]
    return tokens_in * info["input_cost_per_token"] + tokens_out * info["output_cost_per_token"]


@pytest.fixture
def app(client, monkeypatch, tmp_path):
    """The app with a new session, and an AI that uses 5,000 + 3,000 tokens for every answer."""
    for name in ("RESUME_HELPER_LAST_PROVIDER", "RESUME_HELPER_LAST_MODEL", "OPENAI_API_KEY"):
        monkeypatch.setenv(name, "")
    service = get_resume_helper()
    monkeypatch.setattr(service, "litellm_provider", service.litellm_provider)
    monkeypatch.setattr(service, "ai_workflows", service.ai_workflows)
    monkeypatch.setattr(service, "_job_analysis_cache", {})
    monkeypatch.setattr(service.env_loader, "env_file_path", str(tmp_path / "settings.env"))
    monkeypatch.setattr(cost_tracker, "session_cost", cost_tracker.SessionCost())

    class App:
        openai, claude = model_catalog.default_model("openai"), model_catalog.default_model("anthropic")
        calls = 0
        text = None
        usage = {}

        def choose(self, provider, model):
            assert client.post("/api/ai/settings", json={"provider": provider, "model": model}).json()["success"]
            self.model = model

        def ask(self, task, job="Job 1", resume="Resume 1"):
            return client.post(f"/api/ai/{task}", json={
                "resume_data": {"personal_info": {"summary": resume}}, "job_description": job, "model": self.model,
                "job_analysis_data": {"position_title": "Tester"}}).json()

        @property
        def total(self):
            return client.get("/api/ai/cost").json()["cost"]

        @property
        def display(self):
            return client.get("/api/ai/cost").json()["display"]

    app = App()

    def completion(**kwargs):
        app.calls += 1
        text = app.text or json.dumps({field: kwargs["model"] for field in ANALYSIS_FIELDS})
        usage = litellm.Usage(**{"prompt_tokens": 5000, "completion_tokens": 3000, "total_tokens": 8000, **app.usage})
        return litellm.ModelResponse(
            model=kwargs["model"].split("/", 1)[1], choices=[{"message": {"content": text}, "finish_reason": "stop"}], usage=usage)

    monkeypatch.setattr(litellm_provider, "completion", completion)
    app.choose("OpenAI", app.openai)
    return app


def test_total_adds_up_across_models_resumes_and_jobs(app):
    assert app.display == "$0.000000"
    app.ask("analyze-job")
    app.ask("generate-cover-letter")
    app.choose("Anthropic (Claude)", app.claude)
    app.ask("analyze-job", job="Job 2")
    app.choose("LM Studio", "openai/local-model")
    app.ask("generate-cover-letter", job="Job 2")
    app.choose("OpenAI", app.openai)
    app.ask("analyze-job", job="Job 2", resume="Resume 2")
    assert app.calls == 5
    assert app.total == pytest.approx(3 * price(app.openai) + price(app.claude))


def test_same_analysis_again_is_free_also_after_changing_models(app):
    first = app.ask("analyze-job")
    app.ask("analyze-job")
    app.choose("Anthropic (Claude)", app.claude)
    app.choose("OpenAI", app.openai)
    assert app.ask("analyze-job")["analysis"] == first["analysis"]
    assert app.calls == 1
    assert app.total == pytest.approx(price(app.openai))


def test_another_model_gives_its_own_analysis(app):
    app.ask("analyze-job")
    app.model = other = model_catalog.list_models("openai")[-1]
    assert app.ask("analyze-job")["analysis"]["match_summary"] == other
    assert app.total == pytest.approx(price(app.openai) + price(other))


@pytest.mark.parametrize("task", ["analyze-job", "tailor-resume", "improvement-suggestions"])
def test_unusable_answer_is_counted(app, task):
    app.text = "Sorry, no."
    assert app.ask(task, job="Bad answer")["success"] is False
    assert app.total == pytest.approx(price(app.openai))


@pytest.mark.parametrize("provider", ["LM Studio", "llama.cpp", "Ollama (Local)"])
def test_local_ai_is_free_even_with_the_name_of_a_paid_model(app, provider):
    app.choose(provider, app.openai)
    assert app.ask("generate-cover-letter")["success"]
    assert (app.calls, app.total) == (1, 0)


def test_discount_for_reused_input_is_included(app):
    app.usage = {"prompt_tokens_details": {"cached_tokens": 4000}}
    app.ask("generate-cover-letter")
    assert 0 < app.total < price(app.openai)


def test_perplexity_search_fee_is_included(app):
    model = model_catalog.default_model("perplexity")
    app.choose("Perplexity (Search)", model)
    app.usage = {"cost": 0.25}
    app.ask("generate-cover-letter")
    assert app.total == pytest.approx(0.25)


def test_unknown_price_is_not_shown_as_free(app, monkeypatch):
    app.ask("generate-cover-letter")
    monkeypatch.setitem(litellm.model_cost, "sample-no-price", {"litellm_provider": "openai", "mode": "chat"})
    app.model = "openai/sample-no-price"
    app.ask("generate-cover-letter")
    assert app.display == f"${price(app.openai):.6f} + 1 answer with unknown price"
    app.model = "openai/sample-not-in-the-list"
    app.ask("generate-cover-letter")
    assert app.display == f"${price(app.openai):.6f} + 2 answers with unknown price"


def test_model_with_another_provider_in_its_name_has_its_own_price(app, monkeypatch):
    """Groq offers models such as "openai/gpt-oss-120b", which LiteLLM took for OpenAI models."""
    info = {"litellm_provider": "groq", "mode": "chat", "input_cost_per_token": 1e-06, "output_cost_per_token": 2e-06}
    monkeypatch.setitem(litellm.model_cost, "groq/openai/sample-model", info)
    app.choose("Groq (High-Speed)", "groq/openai/sample-model")
    app.ask("generate-cover-letter")
    assert app.display == "$0.011000"


def test_key_test_is_counted(app, client):
    client.post("/api/ai/test-api-key", json={"provider": "OpenAI", "api_key": "sk-made-up", "model": app.openai})
    assert app.total == pytest.approx(price(app.openai))


def test_answers_at_the_same_time_are_all_counted(app):
    answer = litellm.ModelResponse(choices=[{"message": {"content": "x"}}], usage=litellm.Usage(prompt_tokens=5000, completion_tokens=3000, total_tokens=8000))
    add = lambda: [cost_tracker.session_cost.add("openai", app.openai, answer) for _ in range(25)]
    threads = [threading.Thread(target=add) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert app.total == pytest.approx(200 * price(app.openai))
