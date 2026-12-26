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
