"""
Test Suite: Settings Isolation

Confirms that running the tests cannot change the real .env file, open the
real database, upgrade packages, or reach the internet.

Bug context: the tests used to post a fake API key to /api/ai/test-api-key,
which saved it to the project's .env file over the user's real key.
"""
import os
import socket

import pytest

from backend.core.infrastructure.config.env_loader import EnvLoader, resolve_env_file_path
from backend.core.infrastructure.repositories.db import init_database

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
REAL_ENV_FILE = os.path.join(PROJECT_ROOT, ".env")


def _contents(path):
    """Return the file's bytes, or None if it does not exist."""
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return f.read()


class TestSettingsIsolation:
    """The test run must stay away from real settings and data."""

    def test_saving_a_key_leaves_real_settings_alone(self, client):
        """A key saved during tests goes to the temporary settings file only."""
        before = _contents(REAL_ENV_FILE)

        response = client.post(
            "/api/ai/test-api-key",
            json={"provider": "OpenAI", "api_key": "sk-isolation-test", "model": "gpt-4"},
        )

        assert response.status_code == 200
        assert _contents(REAL_ENV_FILE) == before
        assert EnvLoader().load_env_vars()["OPENAI_API_KEY"] == "sk-isolation-test"

    def test_litellm_does_not_load_the_real_env_file(self):
        """LiteLLM only skips loading .env by itself in PRODUCTION mode."""
        import litellm
        assert litellm.litellm_mode == "PRODUCTION"

    def test_default_database_is_outside_the_project(self):
        """Code that asks for the default database gets the temporary one."""
        engine, _ = init_database()
        try:
            db_path = os.path.normcase(os.path.abspath(engine.url.database))
        finally:
            engine.dispose()
        assert not db_path.startswith(os.path.normcase(PROJECT_ROOT) + os.sep)

    def test_temp_folder_is_outside_the_project(self):
        """The app empties its temp folder at startup, so tests need their own."""
        from backend.api.dependencies import get_resume_helper
        from backend.core.infrastructure.generators import TEMP_DIR

        temp_dir = os.path.normcase(os.path.abspath(TEMP_DIR))
        assert not temp_dir.startswith(os.path.normcase(PROJECT_ROOT) + os.sep)
        assert get_resume_helper().resume_gen.temp_dir == TEMP_DIR

    def test_everything_lives_in_this_runs_own_folder(self):
        """Settings, database and temp files share one folder no other run uses."""
        run_folders = {
            os.path.dirname(os.environ[name])
            for name in ("RESUME_HELPER_ENV_FILE", "RESUME_HELPER_DB_PATH", "RESUME_HELPER_TEMP_DIR")
        }
        assert len(run_folders) == 1
        assert os.path.basename(run_folders.pop()).startswith("resume_helper_tests_")

    def test_internet_is_blocked(self):
        """Connections to anything but this computer are refused."""
        with pytest.raises(OSError, match="disabled during tests"):
            socket.create_connection(("example.com", 80), timeout=1)

    def test_package_upgrade_is_replaced(self, client):
        """The LiteLLM update route must not run a real upgrade."""
        response = client.post("/api/ai/update-litellm")
        assert response.status_code == 200
        assert response.json()["message"] == "LiteLLM update skipped in tests"

    def test_normal_use_still_reads_the_project_env_file(self, monkeypatch):
        """Without the override, the app keeps using <project root>/.env."""
        monkeypatch.delenv("RESUME_HELPER_ENV_FILE")
        assert os.path.normcase(resolve_env_file_path()) == os.path.normcase(REAL_ENV_FILE)
