"""
Application Files - where the files that belong to a job application are saved.

Saving and deleting both use this module, so they always look in the same place.
"""

import os
import shutil
from typing import Tuple

# Tests set this to keep their files away from real ones
FILES_DIR_ENV_VAR = "RESUME_HELPER_FILES_DIR"

_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))


def _folder(name: str, default_parent: str) -> str:
    parent = os.environ.get(FILES_DIR_ENV_VAR) or default_parent
    return os.path.abspath(os.path.join(parent, name))


def _inside(folder: str, name: str) -> str:
    """Join a name to a folder, refusing names such as '..' that lead elsewhere."""
    path = os.path.abspath(os.path.join(folder, name))
    if os.path.split(path) != (folder, name):
        raise ValueError("Invalid application ID")
    return path


def get_documents_dir(app_id: str) -> str:
    """Folder with the documents uploaded for one application."""
    return _inside(_folder("documents", os.path.join(_PROJECT_ROOT, "data")), app_id)


def get_job_description_files(app_id: str) -> Tuple[str, str]:
    """Saved job description PDF of one application, and its change marker."""
    folder = _folder("job_description_pdfs", os.path.join(_PROJECT_ROOT, "backend", "data"))
    return (
        _inside(folder, f"{app_id}_job_description.pdf"),
        _inside(folder, f"{app_id}_hash.txt"),
    )


def delete_application_files(app_id: str) -> None:
    """Delete every saved file of one application. Raises OSError if one is in use."""
    documents_dir = get_documents_dir(app_id)
    if os.path.isdir(documents_dir):
        shutil.rmtree(documents_dir)
    for path in get_job_description_files(app_id):
        if os.path.exists(path):
            os.remove(path)
