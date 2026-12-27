"""
Test Suite: Personal Files Stay Out of Git

Every place the app saves personal files must be ignored by git, so they can
never be committed and uploaded by accident.
"""
import os
import shutil
import subprocess

import pytest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None or not os.path.exists(os.path.join(PROJECT_ROOT, ".git")),
    reason="needs git and a git checkout",
)


def _is_ignored(path):
    result = subprocess.run(["git", "check-ignore", "-q", path], cwd=PROJECT_ROOT)
    assert result.returncode in (0, 1), "git check-ignore failed"
    return result.returncode == 0


@pytest.mark.parametrize("path", [
    "data/documents/abc123/resume.pdf",
    "backend/core/data/applications.db",
    "backend/core/data/export.json",
    "backend/data/job_description_pdfs/abc123_job_description.pdf",
    "backend/core/temp/company_resume.pdf",
    ".env",
])
def test_personal_files_are_ignored(path):
    assert _is_ignored(path)


@pytest.mark.parametrize("path", [
    "backend/core/models/resume.py",
    "backend/core/fixtures/sample_resume_software_engineer.json",
    "frontend/src/lib/types.ts",
])
def test_source_files_are_not_ignored(path):
    assert not _is_ignored(path)
