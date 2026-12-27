"""
Test Suite: Files of Deleted Applications

Deleting an application must also delete the files saved for it, and nothing
else.
"""
import os
import uuid
from unittest.mock import patch

import pytest

from backend.core.infrastructure.repositories import application_files
from backend.core.infrastructure.repositories.application_files import (
    delete_application_files,
    get_documents_dir,
    get_job_description_files,
)

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))


def _new_application(client):
    response = client.post("/api/applications", json={
        "job_url": f"https://example.com/{uuid.uuid4()}",
        "company": "Sample Co",
        "position": "Tester",
        "description": "Sample job",
    })
    assert response.status_code == 200
    return response.json()["data"]["id"]


def _upload(client, app_id):
    response = client.post(
        f"/api/applications/{app_id}/documents",
        files={"file": ("resume.pdf", b"sample content", "application/pdf")},
    )
    assert response.status_code == 200
    return response.json()["data"]


def _save_job_description_pdf(client, app_id):
    def write_pdf(output_path, **kwargs):
        with open(output_path, "wb") as f:
            f.write(b"sample pdf")
        return output_path

    with patch(
        "backend.core.infrastructure.generators.analysis_pdf_generator.generate_job_analysis_pdf",
        side_effect=write_pdf,
    ):
        assert client.get(f"/api/pdf/job-description/{app_id}").status_code == 200


class TestDeleteApplication:
    def test_deletes_its_files_and_keeps_the_others(self, client):
        deleted_id, kept_id = _new_application(client), _new_application(client)
        paths = {}
        for app_id in (deleted_id, kept_id):
            _save_job_description_pdf(client, app_id)
            paths[app_id] = [_upload(client, app_id)["path"], *get_job_description_files(app_id)]
            assert all(os.path.isfile(p) for p in paths[app_id])

        assert client.delete(f"/api/applications/{deleted_id}").status_code == 200

        assert not any(os.path.exists(p) for p in paths[deleted_id])
        assert not os.path.exists(get_documents_dir(deleted_id))
        assert all(os.path.isfile(p) for p in paths[kept_id])

    def test_keeps_the_application_when_a_file_is_in_use(self, client):
        app_id = _new_application(client)
        document = _upload(client, app_id)

        with patch.object(application_files.shutil, "rmtree", side_effect=PermissionError("in use")):
            response = client.delete(f"/api/applications/{app_id}")
        assert response.status_code == 400
        assert "Close any that are open" in response.json()["detail"]
        assert client.get(f"/api/applications/{app_id}").status_code == 200

        # Trying again works once the file is free
        assert client.delete(f"/api/applications/{app_id}").status_code == 200
        assert not os.path.exists(document["path"])

    def test_uploaded_file_can_still_be_downloaded(self, client):
        app_id = _new_application(client)
        document = _upload(client, app_id)
        response = client.get(f"/api/applications/{app_id}/documents/{document['id']}/download")
        assert response.content == b"sample content"


class TestFileLocations:
    def test_default_folders_are_unchanged(self, monkeypatch):
        """Files saved by earlier versions must still be found."""
        monkeypatch.delenv(application_files.FILES_DIR_ENV_VAR)
        assert get_documents_dir("abc") == os.path.join(PROJECT_ROOT, "data", "documents", "abc")
        pdf, marker = get_job_description_files("abc")
        folder = os.path.join(PROJECT_ROOT, "backend", "data", "job_description_pdfs")
        assert pdf == os.path.join(folder, "abc_job_description.pdf")
        assert marker == os.path.join(folder, "abc_hash.txt")

    @pytest.mark.parametrize("app_id", ["", ".", "..", "../other", "a/b", os.path.join("a", "..", ".."), os.path.abspath(os.sep)])
    def test_refuses_ids_that_lead_to_other_folders(self, app_id):
        with patch.object(application_files.shutil, "rmtree") as rmtree:
            with pytest.raises(ValueError):
                delete_application_files(app_id)
        rmtree.assert_not_called()
