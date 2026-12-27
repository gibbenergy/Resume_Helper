"""
Test Suite: Answers From the AI

Tailoring must accept every form an AI commonly answers in, and cover letters
must come through undamaged.
"""
import json

import litellm
import pytest

from backend.core.workflows.kept_entries import keep_entries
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


def _job(company, position, start="", end="", achievements=("Old point",)):
    return {"company": company, "position": position, "location": "Town", "start_date": start, "end_date": end,
            "description": "What I did", "achievements": list(achievements)}


FULL = {
    "personal_info": {"full_name": "Sample Person", "summary": "Old summary"},
    "experience": [_job("Alpha Co", "Lead Tester", "2020-01", "2023-01"), _job("Alpha Co", "Tester", "2017-01", "2020-01"),
                   _job("Beta Ltd", "Trainee", "2015-01", "2017-01")],
    "education": [{"institution": "Sample University", "degree": "MSc", "field_of_study": "Physics", "gpa": "3.9",
                   "start_date": "2012", "end_date": "2014", "description": "Thesis"},
                  {"institution": "Sample University", "degree": "BSc", "field_of_study": "Physics", "gpa": "3.8",
                   "start_date": "2009", "end_date": "2012", "description": "Honors"}],
    "skills": [{"category": "Tools", "name": "Python", "proficiency": "Expert"}, {"category": "Tools", "name": "Excel", "proficiency": "Good"}],
    "projects": [{"name": "Test Reporter", "description": "Pages for managers", "technologies": "Python", "url": "https://example.com/a",
                  "start_date": "2021", "end_date": "2022"},
                 {"name": "Garden Planner", "description": "Plans beds", "technologies": "SQL", "url": "https://example.com/b",
                  "start_date": "2022", "end_date": "2023"}],
    "certifications": [{"name": "Tester Certificate", "issuer": "Board A", "date_obtained": "2018-05", "credential_id": "A1", "url": "https://example.com/c"}],
    "others": {"Awards": [{"title": "First Prize", "organization": "Fair", "date": "2019"}],
               "Languages": [{"title": "Spanish"}, {"title": "French"}]},
}


class TestNothingIsLeftOut:
    """An AI sometimes leaves out a job or another entry. The resume must keep it, and you must know about it."""

    def tailor(self, change):
        """Let the AI return the resume with this change, and with new achievements in every job."""
        answer = json.loads(json.dumps({key: value for key, value in FULL.items() if key != "personal_info"}))
        for job in answer["experience"]:
            job["achievements"] = ["New point"]
        change(answer)
        result = ResumeAIWorkflows(FakeProvider(json.dumps(answer))).tailor_resume(
            FULL, "Sample job", job_analysis_data={"position_title": "Tester"})
        assert result["success"], result
        return result["tailored_resume"], result["put_back"]

    @staticmethod
    def jobs(resume):
        return [(job["position"], job["achievements"]) for job in resume["experience"]]

    def test_complete_answer_is_not_changed(self):
        resume, put_back = self.tailor(lambda answer: None)
        assert self.jobs(resume) == [("Lead Tester", "- New point"), ("Tester", "- New point"), ("Trainee", "- New point")]
        assert put_back == []

    @pytest.mark.parametrize("number, name", [(0, "Alpha Co, Lead Tester"), (1, "Alpha Co, Tester"), (2, "Beta Ltd, Trainee")])
    def test_job_comes_back_in_its_place(self, number, name):
        resume, put_back = self.tailor(lambda answer: answer["experience"].pop(number))
        expected = [("Lead Tester", "- New point"), ("Tester", "- New point"), ("Trainee", "- New point")]
        expected[number] = (expected[number][0], "- Old point")
        assert self.jobs(resume) == expected
        assert put_back == [name]

    def test_only_one_job_left(self):
        def change(answer):
            answer["experience"] = answer["experience"][1:2]
        resume, put_back = self.tailor(change)
        assert self.jobs(resume) == [("Lead Tester", "- Old point"), ("Tester", "- New point"), ("Trainee", "- Old point")]
        assert put_back == ["Alpha Co, Lead Tester", "Beta Ltd, Trainee"]

    def test_job_written_twice_does_not_replace_another_one(self):
        def change(answer):
            answer["experience"][2] = dict(answer["experience"][0])
        resume, put_back = self.tailor(change)
        assert ("Trainee", "- Old point") in self.jobs(resume) and put_back == ["Beta Ltd, Trainee"]

    @pytest.mark.parametrize("changes", [
        {"company": "Beta Limited"}, {"company": "BETA LTD."}, {"company": "The Beta Holding"}, {"position": "Junior Quality Assistant"},
        {"start_date": "January 2015"}, {"start_date": ""}, {"company": "Another Name", "position": "Junior Tester"},
    ])
    def test_reworded_job_is_not_doubled(self, changes):
        resume, put_back = self.tailor(lambda answer: answer["experience"][2].update(changes))
        assert len(resume["experience"]) == 3 and put_back == []

    def test_new_order_is_kept(self):
        resume, put_back = self.tailor(lambda answer: answer["experience"].reverse())
        assert [job["position"] for job in resume["experience"]] == ["Trainee", "Tester", "Lead Tester"] and put_back == []

    def test_dates_and_achievements_of_a_job_come_back(self):
        def change(answer):
            answer["experience"][0] = {"company": "Alpha Co", "position": "Lead Tester", "description": "New text"}
        resume, _ = self.tailor(change)
        job = resume["experience"][0]
        assert (job["start_date"], job["end_date"], job["achievements"], job["description"]) == ("2020-01", "2023-01", "- Old point", "New text")

    @pytest.mark.parametrize("section, name", [
        ("education", "Sample University, BSc"), ("projects", "Garden Planner"), ("certifications", "Tester Certificate, Board A")])
    def test_other_entries_come_back_too(self, section, name):
        resume, put_back = self.tailor(lambda answer: answer[section].pop())
        assert resume[section] == FULL[section] and put_back == [name]

    def test_others(self):
        def change(answer):
            answer["others"] = {"Languages": [{"title": "Spanish"}], "New section": [{"title": "From the AI"}]}
        resume, put_back = self.tailor(change)
        assert resume["others"] == {**FULL["others"], "New section": [{"title": "From the AI"}]}
        assert put_back == ["First Prize, Fair", "French"]

    def test_whole_sections(self):
        def change(answer):
            for section in ("education", "projects", "certifications", "others", "skills"):
                answer.pop(section)
        resume, put_back = self.tailor(change)
        for section in ("education", "projects", "certifications", "others", "skills"):
            assert resume[section] == FULL[section], section
        assert len(put_back) == 8

    def test_entry_without_a_name(self):
        put_back = []
        entry = {"name": "", "description": "Sample text"}
        assert keep_entries("projects", [entry], [], put_back) == [entry]
        assert put_back == ["an entry without a name in projects"]

    def test_the_ai_may_choose_skills(self):
        resume, put_back = self.tailor(lambda answer: answer["skills"].pop())
        assert [skill["name"] for skill in resume["skills"]] == ["Python"] and put_back == []

    @pytest.mark.parametrize("junk", [None, "text", 5, [None], ["text"], {"a": 1}])
    def test_strange_answers(self, junk):
        def change(answer):
            answer.update(experience=junk, projects=junk, others={"Awards": junk})
        resume, _ = self.tailor(change)
        assert len(resume["experience"]) == 3 and resume["projects"] == FULL["projects"] and resume["others"] == FULL["others"]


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
