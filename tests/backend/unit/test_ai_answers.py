"""
Test Suite: Answers From the AI

Tailoring must accept every form an AI commonly answers in, and cover letters
must come through undamaged.
"""
import json

import litellm
import pytest

from backend.core.workflows.resume_workflows import ResumeAIWorkflows

RESUME = {
    "personal_info": {"full_name": "Sample Person", "summary": "Old summary"},
    "experience": [{"company": "Sample Co", "position": "Tester", "achievements": ["Old point"]}],
}
ANSWER = json.dumps({
    "summary": "New summary",
    "experience": [{"company": "Sample Co", "position": "Tester", "achievements": ["New point"]}],
})


class FakeProvider:
    provider = "openai"

    def __init__(self, content):
        self.content = content

    def prompt_function(self, messages, **kwargs):
        return {"success": True, "content": self.content, "usage": {}, "request_id": "1"}


def _tailor(content):
    return ResumeAIWorkflows(FakeProvider(content)).tailor_resume(
        RESUME, "Sample job", job_analysis_data={"position_title": "Tester"}
    )


class TestTailoring:
    @pytest.mark.parametrize("content", [
        ANSWER,
        f"```json\n{ANSWER}\n```",
        f"```\n{ANSWER}\n```\n",
    ])
    def test_accepts_plain_and_wrapped_answers(self, content):
        result = _tailor(content)
        assert result["success"] is True
        assert result["tailored_resume"]["experience"][0]["achievements"] == "- New point"

    @pytest.mark.parametrize("achievements", [["- New point", "\u2022 -5% scrap"], "\u2022 New point\n- -5% scrap"])
    def test_bullets_from_the_ai_are_not_doubled(self, achievements):
        answer = {"experience": [{"company": "Sample Co", "position": "Tester", "achievements": achievements}]}
        result = _tailor(json.dumps(answer))
        assert result["tailored_resume"]["experience"][0]["achievements"] == "- New point\n- -5% scrap"

    @pytest.mark.parametrize("content", ["Sorry, I cannot do that.", "[1, 2]", ""])
    def test_reports_unusable_answers(self, content):
        result = _tailor(content)
        assert result["success"] is False
        assert "expected format" in result["error"]


def _clean(letter):
    return ResumeAIWorkflows(FakeProvider("")).post_process_cover_letter(letter, "1")


BODY = "I am excited to apply.\n\nI look forward to hearing from you."


class TestCoverLetter:
    @pytest.mark.parametrize("letter", [
        "Highly motivated testers are rare.\n\nHiring me would help.",
        "Hello Fresh is a company I admire, and I want to join.",
        "Hi-tech manufacturing is my field.",
        "Dearly held values guide my work, every day.",
        "I started early.\n\nHighly regarded teams taught me a lot.\n\nHi there was the first thing I said.",
        "I write tests.\n\nI warmly welcome the chance to talk.",
        "I write tests.\n\nI would respectfully ask for a meeting with regards to this role.",
        "I write tests.\n\nThank you for your time.",
    ])
    def test_ordinary_text_is_left_alone(self, letter):
        assert _clean(letter) == letter

    @pytest.mark.parametrize("greeting", [
        "Dear Hiring Manager,\n\n", "Dear Hiring Manager\n\n", "Dear Dr. Sample: ", "To Whom It May Concern,\n",
        "Hello,\n\n", "Hi there!\n", "Hello Hiring Team,\n",
    ])
    def test_greeting_is_removed(self, greeting):
        assert _clean(greeting + BODY) == BODY

    @pytest.mark.parametrize("sign_off", [
        "Sincerely,", "Sincerely,\nSample Person", "Best regards,\n\nSample Person\n555-0100\nsample@example.com",
        "Yours truly, Sample Person", "**Sincerely,**\n[Your Name]", "Warmly,\nSample", "With kind regards,\nSample Person",
        "Respectfully submitted,\nSample Person",
    ])
    def test_sign_off_is_removed_with_the_name(self, sign_off):
        assert _clean(f"{BODY}\n\n{sign_off}\n") == BODY


JOB = {"position_title": "Tester", "company_name": "Sample Co"}
ROUTES = {
    "analysis": "/api/ai/analyze-job",
    "tailoring": "/api/ai/tailor-resume",
    "cover letter": "/api/ai/generate-cover-letter",
    "suggestions": "/api/ai/improvement-suggestions",
}


class TestFailuresAreReported:
    """A failure must never look like a finished letter, resume or list of suggestions."""

    def ask(self, client, monkeypatch, task, content=None, error=None, job=JOB):
        def completion(**kwargs):
            if error:
                raise ValueError(error)
            return litellm.ModelResponse(choices=[{"message": {"content": content}, "finish_reason": "stop"}])
        monkeypatch.setattr("backend.core.infrastructure.providers.litellm_provider.completion", completion)
        return client.post(ROUTES[task], json={
            "resume_data": RESUME, "job_description": f"Sample job {task}", "job_analysis_data": job}).json()

    def assert_failed(self, result, reason):
        assert result["success"] is False
        assert reason in result["error"]
        assert not result.get("content") and not result.get("body_content") and not result.get("tailored_resume")

    @pytest.mark.parametrize("task", ROUTES)
    def test_provider_error(self, client, monkeypatch, task):
        self.assert_failed(self.ask(client, monkeypatch, task, error="Sample outage"), "Sample outage")

    @pytest.mark.parametrize("task", ["analysis", "tailoring", "suggestions"])
    @pytest.mark.parametrize("content", ["Sorry, I cannot do that.", None])
    def test_unusable_answer(self, client, monkeypatch, task, content):
        self.assert_failed(self.ask(client, monkeypatch, task, content), "expected format")

    @pytest.mark.parametrize("content", ["{}", "[]", '{"skills_enhancement": []}'])
    def test_suggestions_without_any_suggestion(self, client, monkeypatch, content):
        self.assert_failed(self.ask(client, monkeypatch, "suggestions", content), "expected format")

    @pytest.mark.parametrize("content", ["", None, "Dear Hiring Manager,\n\nSincerely,\nSample Person"])
    def test_empty_letter(self, client, monkeypatch, content):
        self.assert_failed(self.ask(client, monkeypatch, "cover letter", content), "empty letter")

    @pytest.mark.parametrize("task", ["tailoring", "cover letter", "suggestions"])
    def test_missing_analysis(self, client, monkeypatch, task):
        self.assert_failed(self.ask(client, monkeypatch, task, "Unused", job=None), "analyze the job first")

    def test_good_answers_are_marked_as_success(self, client, monkeypatch):
        letter = self.ask(client, monkeypatch, "cover letter", "I write tests.")
        assert (letter["success"], letter["body_content"], letter["company_name"]) == (True, "I write tests.", "Sample Co")
        ideas = self.ask(client, monkeypatch, "suggestions", '{"skills_enhancement": ["Learn X", null], "cultural_fit": ["Show Y"]}')
        assert ideas["success"] is True
        assert ideas["content"] == "**SKILLS ENHANCEMENT:**\n\n- Learn X\n\n**CULTURAL FIT:**\n\n- Show Y"
