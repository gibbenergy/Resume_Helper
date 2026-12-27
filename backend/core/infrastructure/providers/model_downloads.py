"""
Models that can be downloaded for a local AI, and the download itself.

The list comes live from Hugging Face, so this app does not contain any model names.
Hugging Face gets nothing from your resume.
"""

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock, Thread
from typing import Any, Dict, List, Optional

import psutil
import requests

logger = logging.getLogger(__name__)

MODELS_URL = "https://huggingface.co/api/models"

# Compressed versions of a model, best choice first
VERSIONS = ("Q4_K_M", "Q4_0", "MXFP4")
CHAT = ("text-generation", "image-text-to-text", "any-to-any", None)  # Some publishers do not say it
NOT_FOR_RESUMES = re.compile(
    r"coder|medgemma|omni|realtime|video|ocr|-vl-|-base-|research|testing|preview|decision|function|speculative", re.IGNORECASE)
EXTRA_FILE = re.compile(r"^(mmproj|mtp|dflash|eagle3|dspark|imatrix)", re.IGNORECASE)

GB = 1_000_000_000
LIST_LENGTH = 12
SMALLEST_USEFUL = 1 * GB
MEMORY_SHARE = 0.6  # The rest is for the conversation, Windows and other programs
CONTEXT_SIZE = 16384  # Room for a resume, a job description and a long answer


class LocalAIError(Exception):
    """A problem that is explained to the user in plain words."""


class Cancelled(Exception):
    pass


class ModelDownloads:
    """One local AI program. The parts that differ per program are in the subclasses."""

    program = ""  # The name the user knows
    publisher = "ggml-org"  # Whose models are offered
    is_supported = True
    first_step = "model"
    can_cancel = True
    can_delete = True

    def __init__(self) -> None:
        self._download_lock = Lock()
        self._cancelled = Event()
        self._models: Optional[List[Dict[str, Any]]] = None
        self._download: Dict[str, Any] = {"step": "idle", "model": None, "done": 0, "total": 0, "error": None}

    def downloaded(self) -> Dict[str, str]:
        """Return the downloaded models: the name in our list, and the name the program uses."""
        raise NotImplementedError

    def delete_model(self, name: str) -> None:
        raise NotImplementedError

    def _download_model(self, name: str) -> None:
        """Download a model and keep the progress in self._download. Stop when self._cancelled is set."""
        raise NotImplementedError

    def _check_disk(self, size: int) -> None:
        """Raise an error if the model does not fit on the disk, where that can be known."""

    def available_models(self) -> List[Dict[str, Any]]:
        """Return the chat models that fit in this computer's memory, most used first."""
        if self._models is None:
            self._models = self._find_models()[:LIST_LENGTH]
        return self._models

    def _find_models(self) -> List[Dict[str, Any]]:
        found = _get(MODELS_URL, params={
            "author": self.publisher, "filter": "gguf", "sort": "downloads", "limit": 300,
            "expand[]": ["pipeline_tag", "gated", "gguf"]}).json()
        names = [model["id"] for model in found if _is_usable(model)][:40]
        with ThreadPoolExecutor(8) as pool:
            models = list(pool.map(self._find_version, names))
        return [model for model in models if model and fits(model["size"])]

    def _find_version(self, model: str) -> Optional[Dict[str, Any]]:
        """Choose the version of a model to download, and add up the size of its files."""
        files = _get(f"{MODELS_URL}/{model}/tree/main").json()
        for version in VERSIONS:
            ending = re.compile(rf"-{version}(-\d+-of-\d+)?\.gguf$", re.IGNORECASE)
            parts = [f["size"] for f in files if ending.search(f["path"]) and not EXTRA_FILE.match(f["path"])]
            if parts and self._can_use(parts):
                return {"name": f"{model}:{version}", "size": sum(parts) + self._size_of_extras(files)}
        return None

    def _can_use(self, parts: List[int]) -> bool:
        """Tell whether the program can use a model that is split into these files."""
        return True

    def _size_of_extras(self, files: List[Dict[str, Any]]) -> int:
        """Return the size of what the program downloads besides the model."""
        return 0

    def download_state(self) -> Dict[str, Any]:
        return dict(self._download)

    def start_download(self, name: str) -> None:
        """Download a model in the background."""
        model = next((model for model in self.available_models() if model["name"] == name), None)
        if not model:
            raise LocalAIError("This model is not in the list.")
        with self._download_lock:
            if self._download["step"] in ("program", "model"):
                raise LocalAIError("Another download is still running.")
            self._check_disk(model["size"])
            self._cancelled.clear()
            self._download = {"step": self.first_step, "model": name, "done": 0, "total": 0, "error": None}
        Thread(target=self._run_download, args=(name,), daemon=True).start()

    def cancel_download(self) -> None:
        self._cancelled.set()

    def _run_download(self, name: str) -> None:
        try:
            self._download_model(name)
            self._download["step"] = "done"
        except Cancelled:
            self._download["step"] = "cancelled"
        except Exception as e:
            logger.error(f"Local AI download failed: {type(e).__name__}")
            message = str(e) if isinstance(e, LocalAIError) else (
                "The download stopped. Check your internet connection and try again.")
            self._download.update(step="failed", error=message)


def fits(size: float) -> bool:
    """Tell whether a model is big enough to be useful and fits in this computer's memory."""
    return SMALLEST_USEFUL <= size <= psutil.virtual_memory().total * MEMORY_SHARE


def _get(url: str, **options) -> requests.Response:
    answer = requests.get(url, timeout=30, **options)
    answer.raise_for_status()
    return answer


def _is_usable(model: Dict[str, Any]) -> bool:
    info = model.get("gguf") or {}
    return bool(
        model.get("pipeline_tag") in CHAT
        and not model.get("gated")
        and info.get("chat_template")
        and info.get("context_length", 0) >= CONTEXT_SIZE
        and not NOT_FOR_RESUMES.search(model["id"])
    )
