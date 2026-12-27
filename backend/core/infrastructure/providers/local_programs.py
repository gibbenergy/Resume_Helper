"""
Ollama, LM Studio and Lemonade: local AI programs that the user installs and starts.

This app asks them to download, list and delete models. They only get the name of a model
here, and nothing from your resume.
"""

import json
import re
import time
from typing import Any, Dict, List

import requests

from backend.core.infrastructure.providers.local_ai import local_ai
from backend.core.infrastructure.providers.local_provider_config import get_base_url
from backend.core.infrastructure.providers.model_downloads import (
    NOT_FOR_RESUMES, Cancelled, LocalAIError, ModelDownloads, fits)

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


class LMStudio(LocalProgram):
    program = "LM Studio"
    provider = "lmstudio"
    website = "lmstudio.ai"
    publisher = "lmstudio-community"  # From other publishers it can pick the wrong file
    can_cancel = False  # LM Studio has no way to do this from another program
    can_delete = False

    def _url(self, path: str) -> str:
        return super()._url("").removesuffix("/v1") + "/api/v1/models" + path

    def _size_of_extras(self, files: List[Dict[str, Any]]) -> int:
        """LM Studio also gets the part that reads pictures."""
        return max((f["size"] for f in files if f["path"].startswith("mmproj")), default=0)

    def downloaded(self) -> Dict[str, str]:
        """LM Studio has its own short names, such as "sample-7b" for "sample-7B-GGUF"."""
        keys = {}
        for model in self._ask("GET", "").json()["models"]:
            short_name = model["key"].split("/")[-1].split("@")[0]
            keys[short_name, (model.get("quantization") or {}).get("name")] = model["key"]
        names = {}
        for model in self.available_models():
            short_name, version = model["name"].split("/")[1].split(":")
            key = keys.get((short_name.lower().removesuffix("-gguf"), version))
            if key:
                names[model["name"]] = key
        return names

    def _download_model(self, name: str) -> None:
        model, version = name.split(":")
        job = self._ask("POST", "/download", json={"model": f"https://huggingface.co/{model}", "quantization": version}).json()
        while job["status"] in ("downloading", "paused"):
            time.sleep(1)
            job = self._ask("GET", f"/download/status/{job['job_id']}").json()
            self._download.update(done=job.get("downloaded_bytes", 0), total=job.get("total_size_bytes", 0))
        if job["status"] == "failed":
            raise LocalAIError("LM Studio could not download this model. The reason is in LM Studio.")
        # The model appears in LM Studio's own list a few seconds later
        deadline = time.monotonic() + 60
        while name not in self.downloaded() and time.monotonic() < deadline:
            time.sleep(1)


class Lemonade(LocalProgram):
    program = "Lemonade"
    provider = "lemonade"
    website = "lemonade-server.ai"

    def _find_models(self) -> List[Dict[str, Any]]:
        """Lemonade has its own list: the popular models first, then the biggest, which usually write better."""
        found = {model["id"]: model for model in self._ask("GET", "/models?show_all=true").json()["data"]}
        models = []
        for name, model in found.items():
            labels = model.get("labels") or []
            size = int((model.get("size") or 0) * 2**30)
            is_chat = "chat" in labels and "coding" not in labels and not NOT_FOR_RESUMES.search(name)
            is_group = model.get("recipe", "").startswith("collection")  # Several models that work together
            is_copy = "-MTP" in name and name.replace("-MTP", "") in found
            is_elsewhere = model.get("registry_source", "huggingface") != "huggingface"  # The screen promises this
            if model.get("suggested") and is_chat and not (is_group or is_copy or is_elsewhere) and fits(size):
                models.append(("hot" not in labels, -size, name))
        return [{"name": name, "size": -size} for _, size, name in sorted(models)]

    def downloaded(self) -> Dict[str, str]:
        return {model["id"]: model["id"] for model in self._ask("GET", "/models").json()["data"]}

    def delete_model(self, name: str) -> None:
        self._ask("POST", "/delete", json={"model_name": name})

    def _download_model(self, name: str) -> None:
        files: Dict[str, int] = {}
        try:
            for event in self._events("/pull", {"model_name": name, "stream": True}, start=b"data:"):
                if event.get("file"):  # The last message has no file
                    files[event["file"]] = event["bytes_downloaded"]
                    self._download.update(done=sum(files.values()), total=event["total_download_size"])
        except Cancelled:
            self.delete_model(name)  # Lemonade keeps the unfinished file otherwise
            raise
        if name not in self.downloaded():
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
    "llamacpp": local_ai, "ollama": Ollama(), "lmstudio": LMStudio(), "lemonade": Lemonade()}
