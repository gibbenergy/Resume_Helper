"""
Test Suite: Hidden PDF Data

Tailored resumes go to employers. They must not carry a hidden AI label or a
hidden copy of the resume data. Normal exports keep the hidden copy, because
the app reads it when a PDF is loaded back in.
"""
import io

import pytest
from pypdf import PdfReader, PdfWriter

from backend.api.dependencies import get_resume_helper

SAMPLE_RESUME = {
    "personal_info": {
        "full_name": "Sample Person",
        "email": "sample@example.com",
        "citizenship": "Sampleland",
    },
    "education": [],
    "experience": [],
    "skills": [],
    "projects": [],
    "certifications": [],
    "others": {},
}


@pytest.fixture
def blank_pdf(monkeypatch):
    """Replace the PDF browser with a stand-in that writes one blank page."""
    def write_blank_pdf(profile, output_path, template_style=None):
        writer = PdfWriter()
        writer.add_blank_page(width=595, height=842)
        writer.add_metadata({"/Creator": "Stand-in browser"})
        with open(output_path, "wb") as f:
            writer.write(f)
        return True

    monkeypatch.setattr(get_resume_helper().resume_gen, "generate_pdf", write_blank_pdf)


def _hidden_fields(response):
    assert response.status_code == 200
    return dict(PdfReader(io.BytesIO(response.content)).metadata)


class TestTailoredResumePdf:
    """What an employer could find inside a tailored resume."""

    def test_has_no_ai_label_or_hidden_resume_data(self, client, blank_pdf):
        fields = _hidden_fields(client.post(
            "/api/pdf/generate-tailored-resume",
            json={"tailored_resume_data": SAMPLE_RESUME},
        ))

        assert fields["/Creator"] == "Resume Helper App"
        assert set(fields) <= {"/Creator", "/Producer"}
        assert "Sampleland" not in str(fields)


class TestNormalResumePdf:
    """Normal exports must still load back into the app."""

    def test_can_be_loaded_back_in(self, client, blank_pdf):
        response = client.post(
            "/api/pdf/generate-resume",
            json={"resume_data": SAMPLE_RESUME, "pdf_type": "resume"},
        )
        assert "/ResumeData" in _hidden_fields(response)

        loaded = client.post(
            "/api/resume/load-from-pdf",
            files={"file": ("resume.pdf", response.content, "application/pdf")},
        )
        assert loaded.status_code == 200
        assert loaded.json()["data"]["personal_info"]["full_name"] == "Sample Person"
