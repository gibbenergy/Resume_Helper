"""What the README says about data sent to an AI must match what is really sent."""
import json
from pathlib import Path

import litellm
import pytest

COMPLETION = "backend.core.infrastructure.providers.litellm_provider.completion"
README = (Path(__file__).parents[3] / "README.md").read_text(encoding="utf-8")

CONTACT = {
    "name_prefix": "Dr-secret", "full_name": "Name-secret", "email": "mail-secret@example.com", "phone": "555-secret",
    "current_address": "Street-secret", "location": "Town-secret", "citizenship": "Country-secret",
    "linkedin_url": "https://linkedin.example/secret", "github_url": "https://github.example/secret",
    "portfolio_url": "https://portfolio.example/secret", "expected_salary": "salary-secret",
}
RESUME = {
    "personal_info": {**CONTACT, "summary": "sent-summary"},
    "education": [{"institution": "sent-school", "degree": "BSc"}],
    "experience": [{"company": "sent-employer", "position": "Tester", "achievements": ["sent-achievement"]}],
    "projects": [{"name": "sent-project", "description": "x", "url": "https://example.com/sent-link"}],
    "certifications": [{"name": "sent-certificate", "issuer": "x", "credential_id": "sent-credential"}],
}


@pytest.mark.parametrize("route", ["analyze-job", "tailor-resume", "generate-cover-letter", "improvement-suggestions"])
def test_only_the_contact_details_are_removed(client, monkeypatch, route):
    sent = []

    def completion(**kwargs):
        sent.append(json.dumps(kwargs["messages"]))
        return litellm.ModelResponse(choices=[{"message": {"content": "{}"}, "finish_reason": "stop"}])

    monkeypatch.setattr(COMPLETION, completion)
    client.post(f"/api/ai/{route}", json={
        "resume_data": RESUME, "job_description": f"Privacy job {route}", "job_analysis_data": {"position_title": "Tester"}})
    assert len(sent) == 1
    assert "secret" not in sent[0]
    for word in ("summary", "school", "employer", "achievement", "project", "link", "certificate", "credential"):
        assert f"sent-{word}" in sent[0]


def test_readme_says_what_is_sent():
    section = README.split("### Privacy by Design")[1].split("\n### ")[0].lower()
    for word in ("summary", "employers", "schools", "achievements", "links", "credential ids", "job description", "name or phone number"):
        assert word in section
    assert "strips personally identifiable" not in section
