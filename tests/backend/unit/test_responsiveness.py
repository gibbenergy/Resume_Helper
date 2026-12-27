"""The app must stay usable while an AI is thinking, and requests at the same time must not harm each other."""
import builtins
import threading
import time

import pytest

from backend.api import dependencies
from backend.core.infrastructure.config.env_loader import EnvLoader

COMPLETION = "backend.core.infrastructure.providers.litellm_provider.completion"
UPDATE = "backend.core.infrastructure.providers.auto_updater.force_update_litellm"
BODY = {"resume_data": {"personal_info": {"full_name": "Sample"}}, "job_analysis_data": {"position_title": "Tester"}}


@pytest.mark.parametrize("route, slow_part", [
    ("analyze-job", COMPLETION),
    ("tailor-resume", COMPLETION),
    ("generate-cover-letter", COMPLETION),
    ("improvement-suggestions", COMPLETION),
    ("update-litellm", UPDATE),
])
def test_app_answers_while_an_ai_request_is_running(client, monkeypatch, route, slow_part):
    started, finish = threading.Event(), threading.Event()

    def slow(*args, **kwargs):
        started.set()
        finish.wait(20)
        raise ValueError("stopped")

    monkeypatch.setattr(slow_part, slow)
    ai_request = threading.Thread(
        target=lambda: client.post(f"/api/ai/{route}", json={**BODY, "job_description": f"Slow job {route}"}))
    answers = []
    other_request = threading.Thread(target=lambda: answers.append(client.get("/health").status_code))
    try:
        ai_request.start()
        assert started.wait(10)
        other_request.start()
        other_request.join(3)
        assert answers == [200], "the app was blocked by the AI request"
    finally:
        finish.set()
        ai_request.join(10)
        if other_request.ident:
            other_request.join(10)


def test_requests_at_the_start_share_one_service(monkeypatch):
    created = []

    class SlowService:
        def __init__(self):
            time.sleep(0.05)
            created.append(self)

    monkeypatch.setattr(dependencies, "ResumeHelper", SlowService)
    monkeypatch.setattr(dependencies, "_resume_helper", None)
    threads = [threading.Thread(target=dependencies.get_resume_helper) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(created) == 1


class TestSavingSettings:
    @pytest.fixture
    def loader(self, monkeypatch, tmp_path):
        monkeypatch.setenv("RESUME_HELPER_ENV_FILE", str(tmp_path / "settings.env"))
        for i in range(12):
            monkeypatch.setenv(f"SAMPLE_{i}", "")
        return EnvLoader()

    def test_saves_at_the_same_time_all_arrive(self, loader):
        threads = [threading.Thread(target=EnvLoader().save_env_var, args=(f"SAMPLE_{i}", str(i))) for i in range(12)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        assert loader.load_env_vars() == {f"SAMPLE_{i}": str(i) for i in range(12)}

    def test_unreadable_file_is_not_overwritten(self, loader, monkeypatch):
        loader.save_env_var("SAMPLE_1", "keep")
        real_open = builtins.open

        def busy(path, mode="r", *args, **kwargs):
            if path == loader.env_file_path and mode == "r":
                raise PermissionError("file is in use")
            return real_open(path, mode, *args, **kwargs)

        monkeypatch.setattr(builtins, "open", busy)
        assert loader.save_env_var("SAMPLE_2", "new") is False
        monkeypatch.undo()
        assert real_open(loader.env_file_path).read() == "SAMPLE_1=keep\n"
