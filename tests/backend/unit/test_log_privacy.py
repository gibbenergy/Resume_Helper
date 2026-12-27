"""
Test Suite: Private Data Out of the Server Log

Company names, job links, API keys and AI answers must not be written to the
server window during normal use or when something fails.
"""
import logging
from types import SimpleNamespace
from unittest.mock import patch

import pytest

COMPLETION = "backend.core.infrastructure.providers.litellm_provider.completion"
RESUME = {
    "personal_info": {"full_name": "Sample Person"},
    "experience": [{"company": "Sample Co", "position": "Tester"}],
}


@pytest.fixture
def log(caplog):
    caplog.set_level(logging.DEBUG)
    return caplog


def _answer(content, finish_reason="stop", **message_fields):
    message = SimpleNamespace(content=content, **message_fields)
    choice = SimpleNamespace(message=message, finish_reason=finish_reason)
    return SimpleNamespace(choices=[choice], model="sample-model", usage={})


def _analyze(client):
    return client.post("/api/ai/analyze-job", json={"resume_data": RESUME, "job_description": "Sample job"})


def test_adding_an_application_twice(client, log):
    job = {"job_url": "https://example.com/SECRET-JOB", "company": "SECRET-COMPANY", "position": "SECRET-POSITION"}
    assert client.post("/api/applications", json=job).status_code == 200
    again = client.post("/api/applications", json=job)

    assert again.status_code == 400
    assert "SECRET-COMPANY" in again.json()["detail"]  # the user still sees why
    assert "Application creation failed" in log.text
    assert "SECRET" not in log.text


def test_provider_error_that_quotes_the_key(client, log):
    with patch(COMPLETION, side_effect=ValueError("Incorrect API key provided: SECRET-KEY")):
        client.post("/api/ai/test-api-key", json={"provider": "OpenAI", "api_key": "SECRET-KEY"})

    assert "LiteLLM completion failed: ValueError" in log.text
    assert "SECRET" not in log.text


def test_answer_in_the_wrong_format(client, log):
    with patch(COMPLETION, return_value=_answer("SECRET-ANSWER, not JSON. " * 10)):
        _analyze(client)

    assert "Response length: 250 chars" in log.text
    assert "SECRET" not in log.text


def test_suggestions_in_the_wrong_format(client, log):
    with patch(COMPLETION, return_value=_answer("SECRET-ANSWER, not JSON. " * 10)):
        client.post("/api/ai/improvement-suggestions", json={
            "resume_data": RESUME,
            "job_description": "Sample job",
            "job_analysis_data": {"position_title": "Tester", "company_name": "Sample Co"},
        })

    assert "Response length: 250 chars" in log.text
    assert "SECRET" not in log.text


def test_answer_cut_short(client, log):
    with patch(COMPLETION, return_value=_answer("SECRET-ANSWER", finish_reason="length")):
        _analyze(client)

    assert "truncated and incomplete (13 chars)" in log.text
    assert "SECRET" not in log.text


def test_refused_answer(client, log):
    refused = _answer("", provider_specific_fields={"refusal": "SECRET-REASON"})
    with patch(COMPLETION, return_value=refused):
        _analyze(client)

    assert "LLM refused to generate content" in log.text
    assert "SECRET" not in log.text
