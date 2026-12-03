"""
The local model (issue #4): a model server of the user's own. These tests run
against a small real server on this machine that answers as Ollama does, or as
the servers that speak OpenAI's language do.
"""
import json
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import app as A


class Server:
    """Answers are set per path: (status, body) with body a dict, or a list of
    lines for a stream. What was asked is kept."""
    def __init__(self):
        self.answers, self.asked, self.wait = {}, [], 0
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _answer(self):
                n = int(self.headers.get("content-length") or 0)
                body = json.loads(self.rfile.read(n)) if n else None
                outer.asked.append((self.path, body))
                status, out = outer.answers.get(self.path, (404, {"error": "no such page"}))
                if self.path.endswith(("/api/chat", "/completions")):
                    time.sleep(outer.wait)
                data = ("\n".join(out) + "\n" if isinstance(out, list) else json.dumps(out)).encode()
                self.send_response(status)
                self.end_headers()
                self.wfile.write(data)
            do_GET = do_POST = _answer

            def log_message(self, *a):
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def body(self, path):
        return next(b for p, b in reversed(self.asked) if p == path)


@pytest.fixture
def server(monkeypatch, tmp_path):
    s = Server()
    monkeypatch.setattr(A, "USAGE_FILE", tmp_path / "usage.json")
    monkeypatch.setattr(A, "CONFIG_FILE", tmp_path / "config.json")
    monkeypatch.setattr(A, "_LOCAL_OPENER",
                        urllib.request.build_opener(urllib.request.ProxyHandler({})))
    A._LOCAL_KIND.clear()
    A._LOCAL_INFO.clear()
    A.CONFIG.update(ai_provider="local", local_ai_url=s.url, local_ai_model="m")
    yield s
    s.http.shutdown()
    s.http.server_close()


@pytest.fixture
def ollama(server):
    server.answers.update({
        "/api/version": (200, {"version": "0.20.0"}),
        "/api/show": (200, {"model_info": {"llama.context_length": 131072},
                            "capabilities": ["completion"]}),
        "/api/chat": (200, {"message": {"content": "Hello"}, "done_reason": "stop",
                            "prompt_eval_count": 12, "eval_count": 3})})
    return server


@pytest.fixture
def openai(server):
    server.answers["/v1/chat/completions"] = (200, {
        "choices": [{"message": {"content": "<think>hm</think>Hello"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 12, "completion_tokens": 3}})
    return server


def ask(text="hi", **kw):
    return {"model": "m", "max_tokens": 80, "messages": [{"role": "user", "content": text}], **kw}


def events(payload):
    return [json.loads(c[6:]) for c in A.ai_stream(payload) if c.startswith("data:")]


# ── being set up ─────────────────────────────────────────────────────────────

def test_a_local_model_needs_no_key_but_a_model():
    A.CONFIG.update(ai_provider="local", local_ai_model="")
    assert A.ai_active() is False
    A.CONFIG["local_ai_model"] = "m"
    assert A.ai_active() is True


def test_with_no_model_chosen_the_error_says_so():
    A.CONFIG["ai_provider"] = "local"
    evs = events(ask())
    assert "Pick one" in evs[0]["text"] and evs[-1] == {"type": "done"}


def test_a_spending_limit_of_nothing_does_not_stop_a_free_model(ollama):
    A.CONFIG.update(ai_cap_on=True, ai_monthly_cap=0)
    assert A.ai_text(ask()) == "Hello"
    used = A.load_usage()
    assert used["cost"] == 0 and used["unpriced_calls"] == 0 and used["input_tokens"] == 12
    A.CONFIG.update(ai_provider="anthropic", anthropic_api_key="k")
    assert A.ai_over_cap() is True          # it still stops the paid ones


@pytest.mark.parametrize("given,kept", [
    ("", "http://localhost:11434"), ("localhost:1234", "http://localhost:1234"),
    ("http://mac.local:1234/v1/", "http://mac.local:1234"),
    ("https://ai.example.org/api", "https://ai.example.org")])
def test_the_address_is_tidied(given, kept):
    assert A.clean_local_url(given) == kept


@pytest.mark.parametrize("bad", ["ftp://x", "file:///etc/passwd", "http://", "http://a b", "http://x:port"])
def test_an_address_that_cannot_work_is_refused_and_nothing_saved(client, auth, bad):
    res = client.post("/settings", headers=auth, json={"ai_provider": "local", "local_ai_url": bad})
    assert res.status_code == 400
    assert A.CONFIG["ai_provider"] == "anthropic"


def test_the_settings_are_saved_and_come_back(client, auth, server):
    client.post("/settings", headers=auth, json={
        "ai_provider": "local", "local_ai_url": "localhost:1234", "local_ai_model": "gemma"})
    s = client.get("/settings", headers=auth).get_json()
    assert (s["ai_provider"], s["local_ai_url"], s["local_ai_model"], s["has_ai_key"]) == \
        ("local", "http://localhost:1234", "gemma", True)


def test_the_page_opens_with_a_local_model(client, server):
    page = client.get("/").get_data(as_text=True)
    assert "through your local model" in page


# ── the models ───────────────────────────────────────────────────────────────

def test_ollamas_models_are_listed_and_online_ones_marked(client, auth, ollama):
    ollama.answers["/api/tags"] = (200, {"models": [
        {"name": "gemma"}, {"name": "big:cloud", "remote_host": "https://ollama.com"},
        {"name": "nomic-embed-text"}]})
    res = client.post("/ai/local/models", headers=auth, json={"url": ollama.url}).get_json()
    assert res["models"] == [{"name": "big:cloud", "online": True}, {"name": "gemma", "online": False}]


def test_another_servers_models_are_listed(client, auth, openai):
    openai.answers["/v1/models"] = (200, {"data": [{"id": "qwen"}, {"id": "text-embedding-x"}]})
    res = client.post("/ai/local/models", headers=auth, json={"url": openai.url}).get_json()
    assert res["models"] == [{"name": "qwen", "online": False}]


def test_a_server_that_is_off_is_said_plainly(client, auth, server):
    server.http.shutdown(); server.http.server_close()
    res = client.post("/ai/local/models", headers=auth, json={"url": server.url}).get_json()
    assert res["ok"] is False and "No local model answers" in res["message"]


def test_the_list_is_not_for_other_pages(client):
    assert client.post("/ai/local/models", json={}).status_code == 403


# ── what is asked ────────────────────────────────────────────────────────────

def test_ollama_is_told_to_refuse_rather_than_cut(ollama):
    A.ai_text(ask(system=[{"type": "text", "text": "SYS"}]))
    body = ollama.body("/api/chat")
    assert body["truncate"] is False and body["shift"] is False and body["think"] is False
    assert body["options"] == {"num_ctx": 16384, "num_predict": 80}
    assert body["messages"][0] == {"role": "system", "content": "SYS"}


def test_a_longer_request_gets_more_room(ollama):
    A.ai_text(ask("word " * 12000))
    assert ollama.body("/api/chat")["options"]["num_ctx"] == 32768


def test_too_long_a_request_is_refused_never_sent(ollama):
    evs = events(ask("word " * 40000))
    assert "too much text" in evs[0]["text"]
    assert not any(p == "/api/chat" for p, _ in ollama.asked)


def test_a_model_that_reads_little_is_not_asked_to_read_more(ollama):
    ollama.answers["/api/show"] = (200, {"model_info": {"x.context_length": 2048}})
    with pytest.raises(RuntimeError, match="too much text"):
        A.ai_text(ask("word " * 2000))


def test_a_thinking_model_gets_room_beyond_its_answer(ollama):
    ollama.answers["/api/show"] = (200, {"capabilities": ["thinking"]})
    A.ai_text(ask())
    assert ollama.body("/api/chat")["options"]["num_predict"] == 80 + A._LOCAL_THINKING_ROOM


def test_a_model_that_always_thinks_is_left_to(ollama):
    # qwen3:4b: told not to think, it puts its thinking in the answer.
    ollama.answers["/api/show"] = (200, {"capabilities": ["thinking"],
                                         "thinking": {"values": [True], "default": True}})
    ollama.answers["/api/chat"] = (200, {"message": {"thinking": "hm", "content": "Hello"}})
    assert A.ai_text(ask()) == "Hello"
    body = ollama.body("/api/chat")
    assert body["think"] is True
    assert body["options"]["num_predict"] == 80 + A._LOCAL_ALWAYS_THINKS_ROOM


def test_thinking_without_its_opening_tag_is_dropped_from_a_summary(openai):
    openai.answers["/v1/chat/completions"] = (200, {
        "choices": [{"message": {"content": "Hmm, the user wants\n</think>\n\nHello"}}]})
    assert A.ai_text(ask()) == "Hello"


def test_lm_studio_is_not_sent_more_than_it_loaded(openai):
    openai.answers["/api/v1/models"] = (200, {"models": [
        {"key": "m", "loaded_instances": [{"id": "m", "config": {"context_length": 4096}}]}]})
    assert A.ai_text(ask()) == "Hello"
    with pytest.raises(RuntimeError, match="4096"):
        A.ai_text(ask("word " * 3000))


# ── reading the reply ────────────────────────────────────────────────────────

def test_the_openai_reply_is_read_without_its_thinking(openai):
    assert A.ai_text(ask()) == "Hello"


def test_the_ollama_stream_is_read_and_counted(ollama):
    ollama.answers["/api/chat"] = (200, [
        json.dumps({"message": {"content": "Hel"}}), json.dumps({"message": {"content": "lo"}}),
        json.dumps({"message": {"content": ""}, "done": True, "done_reason": "stop",
                    "prompt_eval_count": 9, "eval_count": 2})])
    assert events(ask()) == [{"type": "chunk", "text": "Hel"}, {"type": "chunk", "text": "lo"},
                             {"type": "done"}]
    assert A.load_usage()["output_tokens"] == 2


def test_the_openai_stream_hides_thinking_split_anywhere(openai):
    pieces = ["<th", "ink>secret</thi", "nk>", "a < b", " end"]
    openai.answers["/v1/chat/completions"] = (200, [
        "data: " + json.dumps({"choices": [{"delta": {"content": p}}]}) for p in pieces]
        + ["data: [DONE]"])
    text = "".join(e["text"] for e in events(ask()) if e["type"] == "chunk")
    assert text == "a < b end"


def test_an_answer_cut_short_says_so(ollama):
    ollama.answers["/api/chat"] = (200, [json.dumps({"message": {"content": "Half"}}),
                                         json.dumps({"done": True, "done_reason": "length"})])
    assert "cut short" in events(ask())[1]["text"]


def test_an_empty_answer_is_an_error(ollama):
    ollama.answers["/api/chat"] = (200, [json.dumps({"done": True, "done_reason": "stop"})])
    assert events(ask())[0]["type"] == "error"


def test_errors_are_reported_before_and_during_an_answer(ollama):
    ollama.answers["/api/chat"] = (404, {"error": "model 'm' not found"})
    assert "Pick another" in events(ask())[0]["text"]
    ollama.answers["/api/chat"] = (200, [json.dumps({"error": "it broke"})])
    evs = events(ask())
    assert "it broke" in evs[0]["text"] and evs[1:] == [{"type": "done"}]
    ollama.answers["/api/chat"] = (400, {"error": "the prompt is longer than the context length"})
    assert "too much text" in events(ask())[0]["text"]


def test_the_page_hears_something_while_the_model_reads(ollama, monkeypatch):
    ollama.wait = 0.5
    ollama.answers["/api/chat"] = (200, [json.dumps({"message": {"content": "Hi"}, "done": True})])
    real = A._lines_or_pause
    monkeypatch.setattr(A, "_lines_or_pause", lambda ask_: real(ask_, pause=0.1))
    out = list(A.ai_stream(ask()))
    assert out[0].startswith(":keep-alive") and "Hi" in out[-2]


def test_a_server_that_is_off_is_not_waited_for_by_every_summary(server, monkeypatch):
    tries = []
    def off(url, body=None, timeout=10):
        tries.append(url)
        raise OSError("off")
    monkeypatch.setattr(A, "_local_open", off)
    assert [A.ai_oneliner("t", "a") for _ in range(5)] == [None] * 5
    assert len(tries) == 1
