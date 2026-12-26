"""
Local AI without any setup: downloads llama.cpp and the models you pick, and runs them.

Everything is stored in this app's "local_ai" folder. The program comes from llama.cpp's
page on GitHub, and the models from the same team's page on Hugging Face. Neither gets
anything from your resume. The server only answers this app, because it needs a secret key.
"""

import atexit
import hashlib
import json
import logging
import os
import platform
import re
import secrets
import shutil
import socket
import subprocess
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event, Lock, Thread
from typing import Any, Dict, List, Optional

import psutil
import requests

logger = logging.getLogger(__name__)

FOLDER_ENV_VAR = "RESUME_HELPER_LOCAL_AI_DIR"
PORTS = range(41873, 41883)

LATEST_VERSION_URL = "https://github.com/ggml-org/llama.cpp/releases/latest/download/nightly-tag.txt"
RELEASE_URL = "https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/"
MODELS_URL = "https://huggingface.co/api/models"
PUBLISHER = "ggml-org"

# The Vulkan version uses any brand of graphics card, or the processor if there is none
PROGRAMS = {"AMD64": "win-vulkan-x64", "ARM64": "win-vulkan-arm64"}

# Compressed versions of a model, best choice first
VERSIONS = ("Q4_K_M", "Q4_0", "MXFP4")
CHAT = ("text-generation", "image-text-to-text", "any-to-any")
NOT_FOR_RESUMES = re.compile(
    r"coder|medgemma|omni|realtime|video|-vl-|-base-|research|testing|decision|function|speculative", re.IGNORECASE)
SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASSW", re.IGNORECASE)
EXTRA_FILE = re.compile(r"^(mmproj|mtp|dflash|eagle3|dspark|imatrix)", re.IGNORECASE)

GB = 1_000_000_000
LIST_LENGTH = 12
SMALLEST_USEFUL = 1 * GB
MEMORY_SHARE = 0.6  # The rest is for the conversation, Windows and other programs
CONTEXT_SIZE = 16384  # Room for a resume, a job description and a long answer
SLEEP_AFTER_SECONDS = 600  # Frees the memory when the AI is not used


class LocalAIError(Exception):
    """A problem that is explained to the user in plain words."""


class _Cancelled(Exception):
    pass


class LocalAI:
    def __init__(self, folder: Optional[str] = None):
        project = Path(__file__).resolve().parents[4]
        self.folder = Path(folder or os.environ.get(FOLDER_ENV_VAR) or project / "local_ai").resolve()
        self.key = secrets.token_urlsafe(32)
        self._local = requests.Session()
        self._local.trust_env = False  # Never send local requests through a proxy
        self._local.headers["Authorization"] = f"Bearer {self.key}"
        self._server: Optional[subprocess.Popen] = None
        self._address = ""
        self._start_lock = Lock()
        self._download_lock = Lock()
        self._cancelled = Event()
        self._models: Optional[List[Dict[str, Any]]] = None
        self._download: Dict[str, Any] = {"step": "idle", "model": None, "done": 0, "total": 0, "error": None}

    # ===== The program =====

    @property
    def is_supported(self) -> bool:
        """Windows only for now. Someone who set an own llama.cpp address keeps using that one."""
        return platform.system() == "Windows" and platform.machine() in PROGRAMS and not os.getenv("LLAMACPP_API_BASE")

    @property
    def is_installed(self) -> bool:
        return self.is_supported and self._program() is not None

    def _program(self) -> Optional[Path]:
        found = [path for path in self.folder.glob("llama.cpp/b*/llama-server.exe") if path.parent.name[1:].isdigit()]
        return max(found, key=lambda path: int(path.parent.name[1:]), default=None)

    def _install_program(self) -> None:
        """Download llama.cpp, or its newer version, because new models can need that."""
        try:
            version = _get(LATEST_VERSION_URL).text.strip()
        except requests.RequestException:
            if self._program():
                return
            raise
        if not re.fullmatch(r"b\d+", version):
            raise LocalAIError("The current version of llama.cpp could not be found.")
        target = self.folder / "llama.cpp" / version
        if target.exists():
            return

        name = f"llama-{version}-bin-{PROGRAMS[platform.machine()]}.zip"
        asset = next((a for a in _get(RELEASE_URL + version).json()["assets"] if a["name"] == name), None)
        if not asset:
            raise LocalAIError("llama.cpp has no download for this computer.")

        parts = self.folder / "unfinished"
        shutil.rmtree(parts, ignore_errors=True)
        parts.mkdir(parents=True)
        try:
            checksum = hashlib.sha256()
            self._download.update(done=0, total=asset["size"])
            with _get(asset["browser_download_url"], stream=True) as answer, open(parts / "program.zip", "wb") as file:
                for chunk in answer.iter_content(1 << 20):
                    if self._cancelled.is_set():
                        raise _Cancelled
                    file.write(chunk)
                    checksum.update(chunk)
                    self._download["done"] += len(chunk)
            if asset.get("digest") != f"sha256:{checksum.hexdigest()}":
                raise LocalAIError("The llama.cpp download was damaged or changed, so it was not used. Please try again.")
            with zipfile.ZipFile(parts / "program.zip") as archive:
                archive.extractall(parts / "program")

            self.stop()
            target.parent.mkdir(exist_ok=True)
            os.replace(parts / "program", target)
        finally:
            shutil.rmtree(parts, ignore_errors=True)
        for old in target.parent.iterdir():
            if old != target:
                shutil.rmtree(old, ignore_errors=True)

    # ===== The server =====

    def start(self) -> str:
        """Start the server if it is not running yet, and return its address."""
        with self._start_lock:
            if self._server and self._server.poll() is None:
                return self._address

            program = self._program()
            if not program:
                raise LocalAIError("llama.cpp is not downloaded yet.")
            self._stop_leftover()
            # llama.cpp does not notice on Windows that another program uses the same port
            port = next((port for port in PORTS if _is_free(port)), None)
            if port is None:
                raise LocalAIError("The local AI could not start, because its ports are used by other programs.")
            self._address = f"http://127.0.0.1:{port}"

            # The program gets no keys of cloud AI providers and no Hugging Face account
            env = {name: value for name, value in os.environ.items() if not SECRET_NAME.search(name)}
            env.update(LLAMA_CACHE=str(self.folder / "models"), LLAMA_API_KEY=self.key)
            with open(self.folder / "server.log", "w", encoding="utf-8") as log:
                self._server = subprocess.Popen([
                    str(program), "--host", "127.0.0.1", "--port", str(port), "--cors-origins", "localhost",
                    "--no-ui", "--no-mmproj", "--models-max", "1", "--parallel", "1", "--ctx-size", str(CONTEXT_SIZE),
                    # Small models can think until the limit is reached, and then give no answer
                    "--reasoning", "off", "--sleep-idle-seconds", str(SLEEP_AFTER_SECONDS),
                ], env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
            self._pid_file.write_text(str(self._server.pid))

            deadline = time.monotonic() + 30
            while time.monotonic() < deadline and self._server.poll() is None:
                try:
                    if self._local.get(self._address + "/health", timeout=1).ok:
                        return self._address
                except requests.RequestException:
                    time.sleep(0.1)
            self.stop()
            raise LocalAIError("The local AI could not start. The reason is in local_ai/server.log.")

    def stop(self) -> None:
        if self._server and self._server.poll() is None:
            self._server.terminate()
            self._server.wait(10)
        self._server = None

    @property
    def _pid_file(self) -> Path:
        return self.folder / "server.pid"

    def _stop_leftover(self) -> None:
        """Stop our own server if it is still there after the app was closed by force."""
        try:
            old = psutil.Process(int(self._pid_file.read_text()))
            if Path(old.exe()).resolve().is_relative_to(self.folder):
                old.terminate()
                old.wait(10)
        except (OSError, ValueError, psutil.Error):
            pass

    def _ask_server(self, method: str, path: str, **options) -> Dict[str, Any]:
        answer = self._local.request(method, self.start() + path, timeout=60, **options)
        answer.raise_for_status()
        return answer.json()

    # ===== The models =====

    def downloaded_models(self) -> List[str]:
        """Return the models that are ready to use."""
        models = self._ask_server("GET", "/models")["data"]
        return [model["id"] for model in models if model["status"]["value"] not in ("downloading", "incomplete")]

    def available_models(self) -> List[Dict[str, Any]]:
        """Return the chat models that fit in this computer's memory, most used first."""
        if self._models is None:
            found = _get(MODELS_URL, params={
                "author": PUBLISHER, "filter": "gguf", "sort": "downloads", "limit": 300,
                "expand[]": ["pipeline_tag", "gated", "gguf"]}).json()
            names = [model["id"] for model in found if _is_usable(model)][:40]
            with ThreadPoolExecutor(8) as pool:
                models = list(pool.map(_find_version, names))
            limit = psutil.virtual_memory().total * MEMORY_SHARE
            self._models = [model for model in models if model and SMALLEST_USEFUL <= model["size"] <= limit][:LIST_LENGTH]
        return self._models

    def delete_model(self, name: str) -> None:
        self._ask_server("DELETE", "/models", params={"model": name})

    # ===== Downloads =====

    def download_state(self) -> Dict[str, Any]:
        return dict(self._download)

    def start_download(self, name: str) -> None:
        """Download a model in the background, and llama.cpp first if needed."""
        model = next((model for model in self.available_models() if model["name"] == name), None)
        if not model:
            raise LocalAIError("This model is not in the list.")
        with self._download_lock:
            if self._download["step"] in ("program", "model"):
                raise LocalAIError("Another download is still running.")
            self.folder.mkdir(parents=True, exist_ok=True)
            if shutil.disk_usage(self.folder).free < model["size"] + 2 * GB:
                raise LocalAIError("There is not enough free disk space for this model.")
            self._cancelled.clear()
            self._download = {"step": "program", "model": name, "done": 0, "total": 0, "error": None}
        Thread(target=self._run_download, args=(name,), daemon=True).start()

    def cancel_download(self) -> None:
        self._cancelled.set()
        if self._download["step"] == "model":
            self._drop_unfinished(self._download["model"])
    
    def _drop_unfinished(self, name: str) -> None:
        try:
            self.delete_model(name)
        except (requests.RequestException, LocalAIError):
            pass  # Already gone

    def _run_download(self, name: str) -> None:
        try:
            self._install_program()
            self._download.update(step="model", done=0, total=0)
            self._download_model(name)
            self._download["step"] = "done"
        except _Cancelled:
            self._download["step"] = "cancelled"
        except Exception as e:
            logger.error(f"Local AI download failed: {type(e).__name__}")
            message = str(e) if isinstance(e, LocalAIError) else (
                "The download stopped. Check your internet connection and try again.")
            self._download.update(step="failed", error=message)

    def _download_model(self, name: str) -> None:
        """Let the server download the model, and follow its progress."""
        address = self.start()
        with self._local.get(address + "/models/sse", stream=True, timeout=(5, 300)) as events:
            self._ask_server("POST", "/models", json={"model": name, "sidecars": []})
            for line in events.iter_lines(chunk_size=1):  # Do not wait for more data
                if self._cancelled.is_set():
                    self._drop_unfinished(name)
                    raise _Cancelled
                event = json.loads(line[5:]) if line.startswith(b"data:") else {}
                if event.get("model") != name:
                    continue
                if event["event"] == "download_progress":
                    files = event["data"].get("progress", event["data"]).values()
                    self._download.update(done=sum(f["done"] for f in files), total=sum(f["total"] for f in files))
                elif event["event"] == "download_finished":
                    return
                elif event["event"] == "download_failed":
                    break
        raise LocalAIError("The model could not be downloaded. Check your internet connection and try again.")


def _get(url: str, **options) -> requests.Response:
    answer = requests.get(url, timeout=30, **options)
    answer.raise_for_status()
    return answer


def _is_free(port: int) -> bool:
    with socket.socket() as test:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            test.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            test.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _is_usable(model: Dict[str, Any]) -> bool:
    info = model.get("gguf") or {}
    return bool(
        model.get("pipeline_tag") in CHAT
        and not model.get("gated")
        and info.get("chat_template")
        and info.get("context_length", 0) >= CONTEXT_SIZE
        and not NOT_FOR_RESUMES.search(model["id"])
    )


def _find_version(model: str) -> Optional[Dict[str, Any]]:
    """Choose the version of a model to download, and add up the size of its files."""
    files = [f for f in _get(f"{MODELS_URL}/{model}/tree/main").json() if not EXTRA_FILE.match(f["path"])]
    for version in VERSIONS:
        ending = re.compile(rf"-{version}(-\d+-of-\d+)?\.gguf$", re.IGNORECASE)
        size = sum(f["size"] for f in files if ending.search(f["path"]))
        if size:
            return {"name": f"{model}:{version}", "size": size}
    return None


local_ai = LocalAI()
atexit.register(local_ai.stop)
