"""Local AI: the app lists, downloads and runs models by itself. A small stand-in replaces llama.cpp and the internet."""
import hashlib
import io
import json
import os
import socket
import subprocess
import sys
import time
import zipfile
from types import SimpleNamespace

import litellm
import pytest
import requests

from backend.core.infrastructure.providers import litellm_provider, local_ai as module, model_catalog, model_downloads
from backend.core.infrastructure.providers.local_programs import LOCAL_PROGRAMS
from backend.core.infrastructure.providers.litellm_provider import LiteLLMProvider

GB = 1_000_000_000
SMALL, BIG = "ggml-org/Small-GGUF:Q4_K_M", "ggml-org/Big-GGUF:Q4_0"

STAND_IN_SERVER = '''
import http.server, json, os, sys, time
models, events = {}, []
class Server(http.server.BaseHTTPRequestHandler):
    def reply(self, data, code=200):
        body = json.dumps(data).encode(); self.send_response(code); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def allowed(self):
        if self.path == "/health" or self.headers.get("Authorization") == "Bearer " + os.environ["LLAMA_API_KEY"]: return True
        self.reply({}, 401)
    def do_GET(self):
        if not self.allowed(): return
        if self.path == "/health": return self.reply({})
        if self.path == "/models": return self.reply({"data": [{"id": name, "status": {"value": value}} for name, value in models.items()]})
        self.send_response(200); self.end_headers(); sent = 0
        while True:
            while sent < len(events): self.wfile.write(b"data: " + json.dumps(events[sent]).encode() + b"\\n\\n"); self.wfile.flush(); sent += 1
            time.sleep(.02)
    def do_POST(self):
        if not self.allowed(): return
        name = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["model"]
        send = lambda event, data=None: events.append({"model": name, "event": event, "data": data})
        models[name] = "downloading"; self.reply({"success": True}); send("download_progress", {"progress": {"file": {"done": 5, "total": 10}}})
        if os.environ.get("STAND_IN") == "fails": models[name] = "incomplete"; send("download_failed")
        elif os.environ.get("STAND_IN") != "waits": models[name] = "unloaded"; send("download_finished")
    def do_DELETE(self):
        if not self.allowed(): return
        from urllib.parse import unquote
        name = unquote(self.path.split("=", 1)[1])
        if name not in models: return self.reply({}, 500)
        del models[name]; events.append({"model": name, "event": "download_failed", "data": {"stopped": True}}); self.reply({"success": True})
    def log_message(self, *a): pass
http.server.ThreadingHTTPServer(("127.0.0.1", int(sys.argv[sys.argv.index("--port") + 1])), Server).serve_forever()
'''


def listed(name, **changes):
    return {"id": f"ggml-org/{name}", "pipeline_tag": "text-generation", "gated": False,
            "gguf": {"chat_template": "x", "context_length": 131072}, **changes}


@pytest.fixture
def web(monkeypatch):
    """The internet pages that the app asks."""
    pack = io.BytesIO()
    with zipfile.ZipFile(pack, "w") as archive:
        archive.writestr("llama-server.exe", "stand-in")
    page = SimpleNamespace(version="b100", program=pack.getvalue(), digest=None, asked=[])
    page.models = [listed("Big-GGUF"), listed("Small-GGUF")]
    page.files = {"Small-GGUF": {"Small-Q8_0.gguf": 5 * GB, "Small-Q4_K_M.gguf": 3 * GB},
                  "Big-GGUF": {"Big-Q4_0-00001-of-00002.gguf": 4 * GB, "Big-Q4_0-00002-of-00002.gguf": 2 * GB,
                               "mmproj-Big-Q4_0.gguf": 1 * GB}}

    def get(url, **options):
        page.asked.append(url)
        answer = requests.Response()
        answer.status_code = 200
        if url == module.LATEST_VERSION_URL:
            data = page.version.encode()
        elif url.startswith(module.RELEASE_URL):
            digest = page.digest or "sha256:" + hashlib.sha256(page.program).hexdigest()
            data = {"assets": [{"name": f"llama-{page.version}-bin-win-vulkan-x64.zip", "size": len(page.program),
                                "digest": digest, "browser_download_url": "https://example.com/program.zip"}]}
        elif url.endswith("program.zip"):
            data = page.program
        elif url == model_downloads.MODELS_URL:
            data = page.models
        else:
            data = [{"path": path, "size": size} for path, size in page.files[url.split("/")[-3]].items()]
        answer.raw = io.BytesIO(data if isinstance(data, bytes) else json.dumps(data).encode())
        return answer

    for user in (module, model_downloads):
        monkeypatch.setattr(user, "_get", get)
    return page


@pytest.fixture
def local(monkeypatch, tmp_path, web):
    """The app on a Windows computer with 16 GB of memory, and nothing downloaded yet."""
    monkeypatch.delenv("LLAMACPP_API_BASE", raising=False)
    monkeypatch.setattr(module.platform, "system", lambda: "Windows")
    monkeypatch.setattr(module.platform, "machine", lambda: "AMD64")
    monkeypatch.setattr(module.psutil, "virtual_memory", lambda: SimpleNamespace(total=16 * GB))
    monkeypatch.setattr(module.shutil, "disk_usage", lambda path: SimpleNamespace(free=100 * GB))
    script = tmp_path / "stand_in.py"
    script.write_text(STAND_IN_SERVER)
    started = []

    def popen(command, **options):
        started.append(SimpleNamespace(command=command, env=options["env"]))
        return subprocess.Popen([sys.executable, str(script), *command[1:]], **options)

    monkeypatch.setattr(module, "subprocess", SimpleNamespace(Popen=popen, DEVNULL=subprocess.DEVNULL, STDOUT=subprocess.STDOUT))
    local_ai = module.LocalAI(str(tmp_path / "local_ai"))
    local_ai.started = started
    for user in (model_catalog, litellm_provider):
        monkeypatch.setattr(user, "local_ai", local_ai)
    monkeypatch.setitem(LOCAL_PROGRAMS, "llamacpp", local_ai)
    yield local_ai
    local_ai.stop()


def finish(client, name=SMALL):
    """Download a model and wait for the end."""
    answer = client.post("/api/local-ai/download", json={"name": name})
    assert answer.status_code == 200, answer.text
    return wait_for(client, "done", "failed", "cancelled")


def wait_for(client, *steps):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        state = client.get("/api/local-ai/download").json()
        if state["step"] in steps:
            return state
        time.sleep(0.02)
    raise AssertionError(f"still {state}")


class TestList:
    def test_size_of_the_version_that_will_be_downloaded(self, client, local):
        models = client.get("/api/local-ai/models").json()["models"]
        assert models == [
            {"name": SMALL, "size": 3 * GB, "id": f"openai/{SMALL}", "downloaded": False},
            {"name": BIG, "size": 6 * GB, "id": f"openai/{BIG}", "downloaded": False}]

    def test_downloaded_models_come_first(self, client, local):
        finish(client, BIG)
        models = client.get("/api/local-ai/models").json()["models"]
        assert [(m["name"], m["downloaded"]) for m in models] == [(BIG, True), (SMALL, False)]

    @pytest.mark.parametrize("name, changes, size", [
        ("Too-Big-GGUF", {}, 10 * GB),
        ("Too-Small-GGUF", {}, GB // 2),
        ("Voice-GGUF", {"pipeline_tag": "text-to-speech"}, 3 * GB),
        ("Needs-Account-GGUF", {"gated": "auto"}, 3 * GB),
        ("No-Chat-GGUF", {"gguf": {"context_length": 131072}}, 3 * GB),
        ("Forgetful-GGUF", {"gguf": {"chat_template": "x", "context_length": 8192}}, 3 * GB),
        ("Sample-Coder-GGUF", {}, 3 * GB),
    ])
    def test_unsuitable_models_are_left_out(self, client, local, web, name, changes, size):
        web.models = [listed(name, **changes), listed("Small-GGUF")]
        web.files[name] = {f"{name[:-5]}-Q4_K_M.gguf": size}
        assert [m["name"] for m in client.get("/api/local-ai/models").json()["models"]] == [SMALL]

    def test_no_internet_is_explained(self, client, local, monkeypatch):
        def offline(*args, **options):
            raise requests.ConnectionError
        monkeypatch.setattr(model_downloads, "_get", offline)
        answer = client.get("/api/local-ai/models")
        assert (answer.status_code, "internet connection" in answer.json()["detail"]) == (502, True)

    @pytest.mark.parametrize("own_server, system", [("http://localhost:9999/v1", "Windows"), (None, "Linux")])
    def test_not_offered_for_an_own_server_or_another_system(self, client, local, web, monkeypatch, own_server, system):
        monkeypatch.setattr(module.platform, "system", lambda: system)
        if own_server:
            monkeypatch.setenv("LLAMACPP_API_BASE", own_server)
        assert client.get("/api/local-ai/models").json()["supported"] is False
        assert client.post("/api/local-ai/download", json={"name": SMALL}).status_code == 400
        assert web.asked == []


class TestDownload:
    def test_program_and_model_are_ready_after_one_request(self, client, local, monkeypatch):
        state = finish(client)
        assert (state["step"], state["done"], state["total"]) == ("done", 5, 10)
        assert client.get("/api/ai/models", params={"provider": "llama.cpp"}).json()["models"] == [f"openai/{SMALL}"]
        assert [m["downloaded"] for m in client.get("/api/local-ai/models").json()["models"]] == [True, False]

        asked = []

        def completion(**kwargs):
            asked.append(kwargs)
            return litellm.ModelResponse(choices=[{"message": {"content": "Fine"}, "finish_reason": "stop"}])

        monkeypatch.setattr(litellm_provider, "completion", completion)
        assert LiteLLMProvider("llamacpp").prompt_function([{"role": "user", "content": "Hello"}])["success"]
        assert asked[0]["model"] == f"openai/{SMALL}"
        assert asked[0]["api_base"] == local.start() + "/v1"
        assert asked[0]["api_key"] == local.key

    @pytest.mark.parametrize("digest", ["sha256:" + "0" * 64, "unknown"])
    def test_changed_program_is_never_used(self, client, local, web, digest):
        web.digest = digest
        state = finish(client)
        assert state["step"] == "failed" and "damaged or changed" in state["error"]
        assert not local.is_installed and local.started == []
        assert not list(local.folder.rglob("*.exe")) and not list(local.folder.rglob("*.zip"))

    def test_new_version_replaces_the_old_one(self, client, local, web):
        finish(client)
        web.version = "b101"
        finish(client, BIG)
        assert [path.name for path in (local.folder / "llama.cpp").iterdir()] == ["b101"]
        assert "b101" in local.started[-1].command[0]

    def test_cancel_deletes_the_unfinished_model(self, client, local, monkeypatch):
        monkeypatch.setenv("STAND_IN", "waits")
        client.post("/api/local-ai/download", json={"name": SMALL})
        wait_for(client, "model")
        assert client.post("/api/local-ai/download", json={"name": BIG}).json()["detail"] == "Another download is still running."
        time.sleep(0.2)
        client.delete("/api/local-ai/download")
        assert wait_for(client, "cancelled", "failed", "done")["step"] == "cancelled"
        assert local._ask_server("GET", "/models")["data"] == []

    def test_failed_download_is_explained_and_not_listed(self, client, local, monkeypatch):
        monkeypatch.setenv("STAND_IN", "fails")
        state = finish(client)
        assert state["step"] == "failed" and "try again" in state["error"]
        assert local.downloaded_models() == []

    def test_only_models_from_the_list(self, client, local):
        assert client.post("/api/local-ai/download", json={"name": "someone/else-GGUF:Q4_K_M"}).status_code == 400
        assert not local.folder.exists()

    def test_full_disk_is_noticed_before_the_download(self, client, local, monkeypatch):
        monkeypatch.setattr(module.shutil, "disk_usage", lambda path: SimpleNamespace(free=4 * GB))
        assert "disk space" in client.post("/api/local-ai/download", json={"name": SMALL}).json()["detail"]
        assert client.get("/api/local-ai/download").json()["step"] == "idle"

    def test_delete(self, client, local):
        finish(client)
        assert client.delete("/api/local-ai/models", params={"name": SMALL}).status_code == 200
        assert local.downloaded_models() == []
        assert client.delete("/api/local-ai/models", params={"name": SMALL}).status_code == 400


class TestServer:
    def test_keeps_secrets_and_listens_only_on_this_computer(self, client, local, monkeypatch):
        monkeypatch.setenv("OPENAI_API_KEY", "sk-private")
        monkeypatch.setenv("HF_TOKEN", "hf-private")
        finish(client)
        start = local.started[0]
        assert "-private" not in json.dumps(start.env)
        assert local.key not in start.command and start.env["LLAMA_API_KEY"] == local.key
        assert start.command[start.command.index("--host") + 1] == "127.0.0.1"
        assert requests.get(local.start() + "/models", timeout=5).status_code == 401
        assert len(local.started) == 1

    def test_port_of_another_program_is_skipped(self, client, local, monkeypatch):
        with socket.socket() as other:
            other.bind(("127.0.0.1", 0))
            other.listen()
            taken = other.getsockname()[1]
            monkeypatch.setattr(module, "PORTS", [taken, 41899])
            finish(client)
            assert local.start() == "http://127.0.0.1:41899"

    def test_starts_again_after_it_stopped(self, client, local):
        finish(client)
        local.stop()
        assert local.downloaded_models() == []  # The stand-in forgets its models
        assert len(local.started) == 2

    @pytest.mark.parametrize("inside", [True, False])
    def test_only_an_own_leftover_is_stopped(self, local, monkeypatch, inside, tmp_path):
        stopped = []
        exe = (local.folder if inside else tmp_path) / "llama-server.exe"
        monkeypatch.setattr(module.psutil, "Process", lambda pid: SimpleNamespace(
            exe=lambda: str(exe), terminate=lambda: stopped.append(pid), wait=lambda seconds: None))
        local.folder.mkdir()
        local._pid_file.write_text("4321")
        local._stop_leftover()
        assert stopped == ([4321] if inside else [])


class TestAnswers:
    @pytest.fixture
    def ask(self, monkeypatch, local):
        def ask(provider, content="{}"):
            asked = []

            def completion(**kwargs):
                asked.append(kwargs)
                return litellm.ModelResponse(choices=[{"message": {"content": content}, "finish_reason": "stop"}])

            monkeypatch.setattr(litellm_provider, "completion", completion)
            result = LiteLLMProvider(provider, "openai/sample").prompt_function(
                [{"role": "user", "content": "Return JSON"}], response_format={"type": "json_object"})
            return asked[0], result["content"]
        return ask

    def test_llama_cpp_must_answer_in_json(self, ask):
        """Without this, two of three real models gave an answer that the app could not read."""
        assert ask("llamacpp")[0]["response_format"] == {"type": "json_object"}

    def test_own_server_is_used_when_nothing_was_downloaded(self, ask, local):
        assert ask("llamacpp")[0]["api_base"] == "http://localhost:8080/v1"
        assert local.started == []

    def test_stray_thinking_mark_is_removed(self, ask):
        assert ask("llamacpp", "Draft</think>\nDear Sample Person")[1] == "Dear Sample Person"
        assert ask("openai", "The tag </think> is text here")[1] == "The tag </think> is text here"


def test_downloads_are_ignored_by_git():
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    assert subprocess.run(["git", "check-ignore", "-q", "local_ai/models/sample.gguf"], cwd=root).returncode == 0
