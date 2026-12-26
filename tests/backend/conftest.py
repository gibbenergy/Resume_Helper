"""
Shared fixtures for Resume Helper backend tests.

IMPORTANT: Every test run gets its own new folder for settings, database and
temporary files. Real data is never touched, and several runs can happen at
the same time. The folder is deleted when the run ends.
"""
import os
import shutil
import tempfile

# Isolate tests from the real .env file and from network access.
# These must be set before importing backend modules, because EnvLoader and
# LiteLLM read them at import/initialization time.
_TEST_DATA_DIR = tempfile.mkdtemp(prefix="resume_helper_tests_")
_TEST_ENV_FILE = os.path.join(_TEST_DATA_DIR, "test.env")
_TEST_DB_FILE = os.path.join(_TEST_DATA_DIR, "test_applications.db")
_TEST_TEMP_DIR = os.path.join(_TEST_DATA_DIR, "temp")
# A hosted provider, because the default is a local AI that may be running on this computer
with open(_TEST_ENV_FILE, "w", encoding="utf-8") as _f:
    _f.write("RESUME_HELPER_LAST_PROVIDER=OpenAI\nRESUME_HELPER_LAST_MODEL=openai/test-model\n")
os.environ["RESUME_HELPER_ENV_FILE"] = _TEST_ENV_FILE
os.environ["RESUME_HELPER_DB_PATH"] = _TEST_DB_FILE
os.environ["RESUME_HELPER_TEMP_DIR"] = _TEST_TEMP_DIR
os.environ["RESUME_HELPER_FILES_DIR"] = os.path.join(_TEST_DATA_DIR, "files")
os.environ["RESUME_HELPER_LOCAL_AI_DIR"] = os.path.join(_TEST_DATA_DIR, "local_ai")
os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
os.environ["LITELLM_OFFLINE_MODE"] = "true"
# In its default "DEV" mode LiteLLM loads the project's real .env by itself.
os.environ["LITELLM_MODE"] = "PRODUCTION"

import socket
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.engine import Engine
from backend.api.main import app
from backend.api.routers.applications import get_app_workflows
from backend.core.workflows.application_workflows import ApplicationWorkflows
from backend.core.infrastructure.repositories.sql_application_repository import SQLApplicationRepository

# Windows cannot delete a database file that is still open, so remember every
# database the run opens and close them all at the end.
_opened_engines = set()


@event.listens_for(Engine, "engine_connect")
def _remember_engine(connection):
    _opened_engines.add(connection.engine)


class _FakeMessage:
    def __init__(self, content: str):
        self.content = content


class _FakeChoice:
    def __init__(self, content: str):
        self.message = _FakeMessage(content)
        self.finish_reason = "stop"


class _FakeCompletionResponse:
    def __init__(self, content: str = "stub response"):
        self.choices = [_FakeChoice(content)]
        self.model = "stub-model"
        self.usage = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}


def _fake_completion(*args, **kwargs):
    return _FakeCompletionResponse()


_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}


def _is_loopback(address) -> bool:
    if isinstance(address, tuple) and address:
        return str(address[0]) in _LOOPBACK_HOSTS
    return False


@pytest.fixture(scope="session", autouse=True)
def block_network():
    """Fail fast if any test tries to open a non-loopback network connection."""
    orig_connect = socket.socket.connect
    orig_connect_ex = socket.socket.connect_ex
    orig_create_connection = socket.create_connection
    orig_getaddrinfo = socket.getaddrinfo

    def _guarded_connect(self, address):
        if _is_loopback(address):
            return orig_connect(self, address)
        raise OSError(f"Network access is disabled during tests: {address}")

    def _guarded_connect_ex(self, address):
        if _is_loopback(address):
            return orig_connect_ex(self, address)
        raise OSError(f"Network access is disabled during tests: {address}")

    def _guarded_create_connection(address, *args, **kwargs):
        if _is_loopback(address):
            return orig_create_connection(address, *args, **kwargs)
        raise OSError(f"Network access is disabled during tests: {address}")

    def _guarded_getaddrinfo(host, *args, **kwargs):
        if str(host) in _LOOPBACK_HOSTS:
            return orig_getaddrinfo(host, *args, **kwargs)
        raise OSError(f"DNS lookup is disabled during tests: {host}")

    with patch.object(socket.socket, "connect", _guarded_connect), \
         patch.object(socket.socket, "connect_ex", _guarded_connect_ex), \
         patch("socket.create_connection", _guarded_create_connection), \
         patch("socket.getaddrinfo", _guarded_getaddrinfo):
        yield


@pytest.fixture(scope="session", autouse=True)
def stub_ai_and_updater():
    """Replace real AI calls and package upgrades with stand-ins."""
    with patch(
        "backend.core.infrastructure.providers.litellm_provider.completion",
        side_effect=_fake_completion,
    ), patch(
        "backend.core.infrastructure.providers.auto_updater.force_update_litellm",
        return_value="LiteLLM update skipped in tests",
    ):
        yield


# Shared across all tests in a session
_test_repository = None
_test_workflows = None


def get_test_workflows():
    """Get or create test workflows with test database."""
    global _test_repository, _test_workflows
    if _test_workflows is None:
        _test_repository = SQLApplicationRepository(db_path=_TEST_DB_FILE)
        _test_workflows = ApplicationWorkflows(repository=_test_repository)
    return _test_workflows


@pytest.fixture(scope="session", autouse=True)
def setup_test_database():
    """
    Session-scoped fixture to set up and tear down test database.

    This runs once at the start of the test session and deletes this run's
    folder when all tests are complete.
    """
    # Initialize the test database (the folder is new, so it starts empty)
    get_test_workflows()

    yield  # Run all tests

    # Teardown: close every database, then remove only this run's folder
    global _test_repository, _test_workflows
    _test_repository = None
    _test_workflows = None
    for engine in _opened_engines:
        engine.dispose()
    _opened_engines.clear()
    shutil.rmtree(_TEST_DATA_DIR, ignore_errors=True)


@pytest.fixture(scope="function")
def client():
    """Create a test client that uses the test database."""
    # Override the dependency to use test database
    app.dependency_overrides[get_app_workflows] = get_test_workflows

    with TestClient(app, base_url="http://localhost:5000") as test_client:
        yield test_client

    # Clear override after test
    app.dependency_overrides.clear()


@pytest.fixture(scope="function")
def profile_cleanup(client):
    """
    Fixture to track and clean up test profiles.

    Usage:
        def test_something(client, profile_cleanup):
            response = client.post("/api/profiles", json={...})
            profile_id = response.json()["profile"]["id"]
            profile_cleanup.track(profile_id)  # Track for cleanup

    Profiles are automatically deleted after the test completes.
    """
    class ProfileCleanup:
        def __init__(self, test_client):
            self.client = test_client
            self.profile_ids = []

        def track(self, profile_id: str):
            """Track a profile ID for cleanup after test."""
            if profile_id and profile_id not in self.profile_ids:
                self.profile_ids.append(profile_id)

        def cleanup(self):
            """Delete all tracked profiles."""
            for profile_id in self.profile_ids:
                try:
                    self.client.delete(f"/api/profiles/{profile_id}")
                except Exception:
                    pass  # Ignore errors during cleanup
            self.profile_ids.clear()

    cleanup = ProfileCleanup(client)
    yield cleanup
    # Cleanup runs after test completes
    cleanup.cleanup()


# Test profile names - used for identifying test artifacts
TEST_PROFILE_NAMES = [
    "Test Profile",
    "Profile With ID",
    "Complete Profile",
    "Retrievable Profile",
    "Deletable Profile",
    "Original Name",
    "Updated Name",
]


@pytest.fixture(scope="module")
def cleanup_test_profiles(request):
    """
    Module-level fixture to clean up any leftover test profiles.

    This runs at the end of the test module to ensure no test artifacts remain.
    """
    yield  # Let tests run first

    # After all tests in module complete, clean up any test profiles
    with TestClient(app, base_url="http://localhost:5000") as client:
        try:
            response = client.get("/api/profiles")
            if response.status_code == 200:
                data = response.json()
                profiles = data.get("profiles", [])
                for profile in profiles:
                    profile_name = profile.get("name", "")
                    profile_id = profile.get("id", "")
                    # Delete profiles with test names
                    if profile_name in TEST_PROFILE_NAMES:
                        try:
                            client.delete(f"/api/profiles/{profile_id}")
                        except Exception:
                            pass
        except Exception:
            pass
