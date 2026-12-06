"""The built-in model on iPhone and iPad: inside MedSearch, answering as llama-server does."""
import json
import os
import urllib.error
import urllib.request

import pytest

import llm_inapp as L
import runner as R
from test_runner import BODY, models  # noqa: F401  (a fixture)

GB = 2**30


class FakeInApp:
    """What runner.py asks of the in-app server, without a model."""
    started = []

    def __init__(self, path, ctx, key, name):
        self.path, self.ctx, self.key, self.port, self.pid = path, ctx, key, 4242, os.getpid()
        self.ended = False
        FakeInApp.started.append(self)

    def poll(self):
        return 0 if self.ended else None

    def terminate(self):
        self.ended = True

    def wait(self, timeout=None):
        return 0

    kill = terminate


@pytest.fixture
def ios(monkeypatch, models):  # noqa: F811
    R._dir.mkdir(parents=True)
    (R._dir / "tiny.gguf").write_bytes(BODY)
    monkeypatch.setattr(R, "_IOS", True)
    monkeypatch.setattr(L, "available", lambda: True)
    monkeypatch.setattr(L, "memory_left", lambda: 6 * GB)
    monkeypatch.setattr(L, "Server", FakeInApp)
    monkeypatch.setattr(R.subprocess, "Popen", lambda *a, **k: pytest.fail("iOS starts no program"))
    FakeInApp.started = []
    yield
    R.stop()


def test_on_ios_the_model_runs_inside_medsearch_and_leaves_no_process_to_stop_later(ios):
    base = R.ensure("tiny")
    assert base == "http://127.0.0.1:4242" and len(FakeInApp.started) == 1
    assert not (R._dir / "runner.pid").exists()         # stop_leftover would stop MedSearch itself
    assert R.ensure("tiny") == base and len(FakeInApp.started) == 1
    assert R.headers_for(base + "/v1/chat/completions") == {"Authorization": "Bearer " + FakeInApp.started[0].key}
    R.stop()
    assert FakeInApp.started[0].ended


def test_on_ios_it_is_offered_only_with_the_library(monkeypatch):
    monkeypatch.setattr(R, "_IOS", True)
    monkeypatch.setattr(R, "binary", lambda: "/a/llama-server")
    monkeypatch.setattr(L, "library_path", lambda: None)
    assert not R.available()
    monkeypatch.setattr(L, "library_path", lambda: "/a/MedSearchLLM")
    assert R.available()


@pytest.mark.parametrize("left, best", [(3 * GB, "qwen35-4b"), (5 * GB, "qwen35-4b"), (7 * GB, "qwen35-9b"),
                                        (8 * GB, "qwen35-9b"), (12 * GB, "qwen3-14b"), (None, "qwen35-9b")])
def test_on_ios_what_the_app_may_use_picks_the_model(monkeypatch, left, best):
    monkeypatch.setattr(R, "_IOS", True)
    monkeypatch.setattr(L, "memory_left", lambda: left)
    monkeypatch.setattr(R, "memory_gb", lambda: 16)
    assert R.recommended() == best


@pytest.mark.parametrize("left, ctx", [(int(3.46e9), 32768), (int(1.6e9), 16384), (2 ** 29, 8192), (None, 8192)])
def test_on_ios_the_context_is_what_memory_allows(ios, monkeypatch, left, ctx):
    monkeypatch.setattr(L, "memory_left", lambda: left)
    R.ensure("tiny")
    assert FakeInApp.started[-1].ctx == ctx == R.context_of(R._base)


def test_without_the_library_nothing_is_offered(monkeypatch, tmp_path):
    monkeypatch.setenv("MEDSEARCH_LLM_LIB", str(tmp_path / "missing.dylib"))
    assert not L.available()


class SlowModel:
    """Says its first word only after a while, as the built-in model paused while the app is away."""
    n_ctx, template = 4096, None

    def __init__(self, path, ctx):
        pass

    def prompt(self, messages):
        return "q"

    def count(self, text):
        return 1

    def write(self, prompt, most, piece):
        import time
        time.sleep(0.35)
        piece("Gliomas ")
        piece("are tumours.")
        return 1, 2, True

    def cancel(self):
        pass

    def close(self):
        pass


def test_a_paused_answer_keeps_its_reader_waiting_and_then_comes_whole(monkeypatch):
    monkeypatch.setattr(L, "Model", SlowModel)
    monkeypatch.setattr(L, "KEEP_ALIVE", 0.1)
    s = L.Server("x.gguf", 4096, "k3y", "test")
    try:
        raw = _ask(s, {"messages": ASK, "stream": True}).read().decode()
    finally:
        s.terminate()
    assert ": keep-alive" in raw                         # the engine reads on: 600 s would end it otherwise
    events = [json.loads(line[6:]) for line in raw.split("\n") if line.startswith("data: ") and line != "data: [DONE]"]
    assert "".join(e["choices"][0]["delta"].get("content") or "" for e in events) == "Gliomas are tumours."
    assert raw.rstrip().endswith("data: [DONE]")


# With the library built for this Mac (native/llm/build.sh mac) and a small Qwen3 GGUF:
#   MEDSEARCH_LLM_LIB=.../libmedsearch_llm.dylib MEDSEARCH_LLM_TEST_MODEL=.../Qwen3-0.6B-Q8_0.gguf pytest
REAL = os.environ.get("MEDSEARCH_LLM_LIB") and os.environ.get("MEDSEARCH_LLM_TEST_MODEL")
needs_real = pytest.mark.skipif(not REAL, reason="no llama.cpp library and model given")


@pytest.fixture(scope="module")
def server():
    s = L.Server(os.environ["MEDSEARCH_LLM_TEST_MODEL"], 4096, "k3y", "test")
    yield s
    s.terminate()


def _ask(server, body, key="k3y", path="/v1/chat/completions"):
    req = urllib.request.Request(f"http://127.0.0.1:{server.port}{path}", json.dumps(body).encode() if body else None,
                                 {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=120)


ASK = [{"role": "system", "content": "Answer in one short sentence."},
       {"role": "user", "content": "What is a glioma?"}]


@needs_real
def test_it_answers_with_the_models_own_template_and_no_thinking(server):
    assert server.model.template and "<think>\n\n</think>" in server.model.prompt(ASK)
    r = json.load(_ask(server, {"messages": ASK, "max_tokens": 60}))
    assert r["choices"][0]["message"]["content"].strip() and "<think>" not in r["choices"][0]["message"]["content"]
    assert r["usage"]["prompt_tokens"] > 0 and r["usage"]["completion_tokens"] > 0


@needs_real
def test_it_streams_as_llama_server_does(server):
    raw = _ask(server, {"messages": ASK, "max_tokens": 60, "stream": True,
                        "stream_options": {"include_usage": True}}).read().decode()
    events = [line[6:] for line in raw.split("\n") if line.startswith("data: ")]
    assert events[-1] == "[DONE]"
    chunks = [json.loads(e) for e in events[:-1]]
    assert "".join(c["choices"][0]["delta"].get("content") or "" for c in chunks if c["choices"]).strip()
    assert any(c.get("usage") for c in chunks)


@needs_real
def test_it_wants_its_password_and_says_when_the_text_is_too_long(server):
    with pytest.raises(urllib.error.HTTPError) as e:
        _ask(server, {"messages": ASK}, key="wrong")
    assert e.value.code == 401
    with pytest.raises(urllib.error.HTTPError) as e:
        _ask(server, {"messages": [{"role": "user", "content": "word " * 5000}], "max_tokens": 60})
    assert e.value.code == 400 and "context size" in json.loads(e.value.read())["error"]["message"]


@needs_real
def test_a_whole_character_at_a_time(server):
    pieces = []
    server.model.write(server.model.prompt([{"role": "user", "content": "Write: café, naïve, 東京, 🧠"}]), 40,
                       lambda t: pieces.append(t) and False)
    for p in pieces:
        p.encode("utf-8")                                 # no half characters
        assert "�" not in p
