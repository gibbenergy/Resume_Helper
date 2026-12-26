"""Ollama downloads models for the app. The stand-in answers like the real program does."""
import http.server
import json
import threading
import time
from types import SimpleNamespace

import litellm
import pytest

from backend.core.infrastructure.providers import litellm_provider, model_downloads
from backend.core.infrastructure.providers.litellm_provider import LiteLLMProvider
from backend.core.infrastructure.providers.local_programs import LOCAL_PROGRAMS, Ollama
from backend.core.infrastructure.providers.model_downloads import GB
from backend.core.workflows.resume_workflows import ResumeAIWorkflows

NAMES = {"ollama": "Ollama (Local)"}
# The name in our list, the id in the model box, and the size
SMALL = {"ollama": ("ggml-org/Small-7B-GGUF:Q4_K_M", "ollama/hf.co/ggml-org/Small-7B-GGUF:Q4_K_M", 3 * GB)}

class Programs:
    """The programs in one stand-in, because their addresses do not overlap."""

    def __init__(self):
        self.mode, self.asked, self.ready = "works", [], []
        self.stopped = threading.Event()
        programs = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def reply(self, data, code=200):
                body = json.dumps(data).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def handle_request(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or "{}")
                programs.asked.append((self.command, self.path, body))
                getattr(programs, "answer_" + self.path.split("/")[1])(self, body)

            do_GET = do_POST = do_DELETE = handle_request

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.address = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stream(self, request, start, events):
        """Send the events. If the test wants to cancel, go on until the app closes the connection."""
        request.send_response(200)
        request.end_headers()
        try:
            for event in events:
                request.wfile.write(start + json.dumps(event).encode() + b"\n")
            while self.mode == "waits":
                request.wfile.write(start + json.dumps(events[-1]).encode() + b"\n")
                time.sleep(0.02)
        except OSError:
            self.stopped.set()

    def answer_ollama(self, request, body):
        if request.path.endswith("/api/tags"):
            return request.reply({"models": [{"name": name} for name in self.ready]})
        if request.command == "DELETE":
            if body["model"] not in self.ready:
                return request.reply({"error": f"model '{body['model']}' not found"}, 404)
            self.ready.remove(body["model"])
            return request.reply({})
        events = [{"status": "pulling manifest"},
                  {"status": "pulling a", "digest": "a", "total": 8}, {"status": "pulling b", "digest": "b", "total": 2, "completed": 1},
                  {"status": "pulling a", "digest": "a", "total": 8, "completed": 4}]
        if self.mode == "fails":
            events.append({"error": "pull model manifest: 400: sharded GGUF"})
        if self.mode == "works":
            self.ready.append(body["model"])
            events.append({"status": "success"})
        self.stream(request, b"", events)

@pytest.fixture
def programs(monkeypatch):
    """The programs are running, on a computer with 16 GB of memory and nothing downloaded yet."""
    programs = Programs()
    for name, make in (("ollama", Ollama),):
        monkeypatch.setitem(LOCAL_PROGRAMS, name, make())
        path = {"ollama": ""}[name]
        monkeypatch.setenv(f"{name.upper()}_API_BASE", f"{programs.address}/{name}{path}")
    monkeypatch.setattr(model_downloads.psutil, "virtual_memory", lambda: SimpleNamespace(total=16 * GB))
    yield programs
    programs.mode = "ends"
    programs.server.shutdown()


@pytest.fixture(autouse=True)
def web(monkeypatch):
    """The model list of Hugging Face."""
    page = SimpleNamespace(asked=[], files={
        "Split-GGUF": {"Split-Q4_K_M-00001-of-00002.gguf": GB, "Split-Q4_K_M-00002-of-00002.gguf": GB},
        "Small-7B-GGUF": {"Small-7B-Q4_K_M.gguf": 3 * GB, "mmproj-Small-7B-F16.gguf": 1 * GB}})

    def get(url, **options):
        page.asked.append(url)
        if url == model_downloads.MODELS_URL:
            author = options["params"]["author"]
            answer = [{"id": f"{author}/{name}", "gguf": {"chat_template": "x", "context_length": 131072}} for name in page.files]
        else:
            answer = [{"path": path, "size": size} for path, size in page.files[url.split("/")[-3]].items()]
        return SimpleNamespace(json=lambda: answer)

    monkeypatch.setattr(model_downloads, "_get", get)
    return page


def models(client, key):
    answer = client.get("/api/local-ai/models", params={"provider": NAMES[key]})
    assert answer.status_code == 200, answer.text
    return answer.json()


def start(client, key):
    answer = client.post("/api/local-ai/download", json={"provider": NAMES[key], "name": SMALL[key][0]})
    assert answer.status_code == 200, answer.text


def wait_for(client, key, ready):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        state = client.get("/api/local-ai/download", params={"provider": NAMES[key]}).json()
        if ready(state):
            return state
        time.sleep(0.02)
    raise AssertionError(f"still {state}")


def finish(client, key):
    start(client, key)
    return wait_for(client, key, lambda state: state["step"] in ("done", "failed", "cancelled"))


@pytest.mark.parametrize("key", NAMES)
class TestEveryProgram:
    def test_download_and_use(self, client, programs, key):
        name, box_id, size = SMALL[key]
        before = [model for model in models(client, key)["models"] if model["name"] == name]
        assert [(model["size"], model["downloaded"]) for model in before] == [(size, False)]

        state = finish(client, key)
        assert (state["step"], state["error"]) == ("done", None)
        assert state["total"] == 10 and state["done"] > 0

        after = models(client, key)["models"][0]
        assert (after["name"], after["id"], after["downloaded"]) == (name, box_id, True)
        assert client.get("/api/ai/models", params={"provider": NAMES[key]}).json()["models"] == [box_id]

    def test_reason_of_a_failed_download_is_shown(self, client, programs, key):
        programs.mode = "fails"
        state = finish(client, key)
        reason = {"ollama": "sharded GGUF"}[key]
        assert state["step"] == "failed" and reason in state["error"]
        assert not any(model["downloaded"] for model in models(client, key)["models"])

    def test_program_that_is_not_running(self, client, programs, web, monkeypatch, key):
        monkeypatch.setenv(f"{key.upper()}_API_BASE", "http://127.0.0.1:9/v1")
        answer = client.get("/api/local-ai/models", params={"provider": NAMES[key]})
        text = answer.json()["detail"]
        assert answer.status_code == 500
        assert "does not answer at http://127.0.0.1:9/v1" in text and LOCAL_PROGRAMS[key].website in text

    def test_only_models_from_the_list(self, client, programs, key):
        answer = client.post("/api/local-ai/download", json={"provider": NAMES[key], "name": "someone/else-GGUF:Q4_K_M"})
        assert answer.status_code == 400
        assert not [path for method, path, _ in programs.asked if method == "POST"]


@pytest.mark.parametrize("key", ["ollama"])
class TestCancelAndDelete:
    def test_cancel_stops_the_download(self, client, programs, key):
        programs.mode = "waits"
        start(client, key)
        wait_for(client, key, lambda state: state["done"] == 5)
        client.delete("/api/local-ai/download", params={"provider": NAMES[key]})
        assert wait_for(client, key, lambda state: state["step"] != "model")["step"] == "cancelled"
        assert programs.stopped.wait(5)
        assert programs.ready == []

    def test_download_that_just_ends_is_not_ready(self, client, programs, key):
        programs.mode = "ends"
        state = finish(client, key)
        assert (state["step"], state["error"]) == ("failed", "The download stopped. Please try again.")

    def test_delete(self, client, programs, key):
        finish(client, key)
        question = {"provider": NAMES[key], "name": SMALL[key][0]}
        assert client.delete("/api/local-ai/models", params=question).status_code == 200
        assert programs.ready == []
        assert client.delete("/api/local-ai/models", params=question).status_code == 400


class TestDifferences:
    def test_ollama_gets_no_split_models(self, client, programs):
        """Ollama refuses these: "does not yet support pulling sharded GGUF"."""
        assert [model["name"] for model in models(client, "ollama")["models"]] == [SMALL["ollama"][0]]

    @pytest.mark.parametrize("provider", ["OpenAI", "nonsense"])
    def test_other_providers_have_no_downloads(self, client, provider):
        assert client.get("/api/local-ai/models", params={"provider": provider}).status_code == 400


class TestRequests:
    """What the app sends with a question. All of this was tried with the real programs."""

    @pytest.fixture
    def ask(self, monkeypatch):
        def ask(provider):
            sent = {}

            def completion(**options):
                sent.update(options)
                return litellm.ModelResponse(choices=[{"message": {"content": "{}"}, "finish_reason": "stop"}])

            monkeypatch.setattr(litellm_provider, "completion", completion)
            result = LiteLLMProvider(provider, "sample").prompt_function(
                [{"role": "user", "content": "Return JSON"}], response_format={"type": "json_object"})
            return sent, result
        return ask

    def test_ollama(self, ask):
        sent, _ = ask("ollama")
        assert sent["model"] == "ollama_chat/sample"  # The other address mixes gpt-oss's thinking into the answer
        assert (sent["think"], sent["num_ctx"], sent["response_format"]) == (False, 16384, {"type": "json_object"})
        assert "reasoning_effort" not in sent  # With this, LiteLLM sends gpt-oss a word that Ollama refuses

    def test_ollama_cover_letter_has_room_for_a_model_that_always_thinks(self):
        """With the old limit of 1500, the thinking of gpt-oss could use up the whole answer."""
        sent = {}
        provider = SimpleNamespace(provider="ollama", prompt_function=lambda messages, **options: sent.update(options) or {
            "success": True, "content": "Dear Sample Company", "usage": {}, "request_id": "1"})
        resume = {"personal_info": {"full_name": "Sample Person"}}
        ResumeAIWorkflows(provider).generate_cover_letter(resume, "Sample job", job_analysis_data={"position_title": "Tester"})
        assert sent["max_tokens"] == 4096

    def test_hosted_ai_gets_none_of_this(self, ask):
        sent, _ = ask("openai")
        assert not {"think", "num_ctx", "extra_body", "enable_thinking"} & set(sent)
