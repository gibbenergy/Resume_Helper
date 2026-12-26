"""
Ollama: a local AI program that the user installs and starts.

This app asks it to download, list and delete models. It only gets the name of a model
here, and nothing from your resume.
"""

import json
import re
from typing import Any, Dict, List

import requests

from backend.core.infrastructure.providers.local_ai import local_ai
from backend.core.infrastructure.providers.local_provider_config import get_base_url
from backend.core.infrastructure.providers.model_downloads import (
    Cancelled, LocalAIError, ModelDownloads)

# A program can be silent for a while when it checks a big file after the download
SILENCE_LIMIT = 600


class LocalProgram(ModelDownloads):
    provider = ""
    website = ""

    def __init__(self) -> None:
        super().__init__()
        self._session = requests.Session()
        self._session.trust_env = False  # Never send local requests through a proxy

    def _ask(self, method: str, path: str, **options) -> requests.Response:
        options.setdefault("timeout", (5, 60))
        try:
            answer = self._session.request(method, self._url(path), **options)
        except (requests.ConnectionError, requests.Timeout):
            raise LocalAIError(
                f"{self.program} does not answer at {get_base_url(self.provider)}. Start {self.program} and its server, "
                f"then try again. If you do not have it yet, get it from {self.website}.")
        if not answer.ok:
            raise LocalAIError(f"{self.program} could not do this: {_reason(answer.text)}")
        return answer

    def _url(self, path: str) -> str:
        return get_base_url(self.provider).rstrip("/") + path

    def _events(self, path: str, body: Dict[str, Any], start: bytes = b""):
        """Start a download and return what the program reports. Closing the connection stops the download."""
        with self._ask("POST", path, json=body, stream=True, timeout=(5, SILENCE_LIMIT)) as answer:
            for line in answer.iter_lines(chunk_size=1):  # Do not wait for more data
                if self._cancelled.is_set():
                    raise Cancelled
                if line.startswith(start) and line[len(start):].strip():
                    event = json.loads(line[len(start):])
                    if event.get("error"):
                        raise LocalAIError(f"{self.program} could not download this model: {_reason(event)}")
                    yield event


class Ollama(LocalProgram):
    program = "Ollama"
    provider = "ollama"
    website = "ollama.com"
    SOURCE = "hf.co/"  # Tells Ollama that a model is on Hugging Face

    def _can_use(self, parts: List[int]) -> bool:
        return len(parts) == 1

    def downloaded(self) -> Dict[str, str]:
        names = [model["name"] for model in self._ask("GET", "/api/tags").json().get("models") or []]
        return {name.removeprefix(self.SOURCE): name for name in names}

    def delete_model(self, name: str) -> None:
        self._ask("DELETE", "/api/delete", json={"model": self.SOURCE + name})

    def _download_model(self, name: str) -> None:
        files: Dict[str, Any] = {}
        for event in self._events("/api/pull", {"model": self.SOURCE + name}):
            if event.get("status") == "success":
                return
            if event.get("total"):
                files[event["digest"]] = (event.get("completed", 0), event["total"])
                self._download.update(done=sum(f[0] for f in files.values()), total=sum(f[1] for f in files.values()))
        raise LocalAIError("The download stopped. Please try again.")


def _reason(answer: Any) -> str:
    """Find the explanation in an error answer, and keep it short."""
    if isinstance(answer, str):
        try:
            answer = json.loads(answer)
        except ValueError:
            pass
    while isinstance(answer, dict):
        answer = answer.get("error") or answer.get("message") or "unknown reason"
    return re.sub(r"\s+", " ", str(answer))[:200]


# One for each local AI, so a download goes on while you look at another one
LOCAL_PROGRAMS: Dict[str, ModelDownloads] = {
    "llamacpp": local_ai, "ollama": Ollama()}
