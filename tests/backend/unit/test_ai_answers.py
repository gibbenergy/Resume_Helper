"""
Test Suite: Answers From the AI

Tailoring must accept every form an AI commonly answers in, and cover letters
must come through undamaged.
"""
import json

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
