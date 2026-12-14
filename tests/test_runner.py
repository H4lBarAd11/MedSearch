"""The model MedSearch runs itself."""
import hashlib
import http.server
import json
import threading
import time
import urllib.request

import pytest

import app as A
import runner as R
from conftest import BASE
from test_local_ai import allow_local

BODY = bytes(range(256)) * 4096          # 1 MiB


class Site:
    """Serves the model file, with ranges, as Hugging Face does."""
    def __init__(self, body=BODY, ranges=True):
        self.body, self.ranges, self.asked = body, ranges, []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                outer.asked.append((self.path, self.headers.get("Range")))
                start = 0
                rng = self.headers.get("Range")
                if rng and outer.ranges:
                    start = int(rng.split("=")[1].rstrip("-"))
                    self.send_response(206)
                else:
                    self.send_response(200)
                self.send_header("Content-Length", str(len(outer.body) - start))
                self.end_headers()
                self.wfile.write(outer.body[start:])
            def log_message(self, *a): pass
        self.http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()


@pytest.fixture
def models(monkeypatch, tmp_path):
    monkeypatch.setattr(A.urllib.request, "urlopen", urllib.request.build_opener(urllib.request.ProxyHandler({})).open)
    monkeypatch.setattr(R, "_dir", tmp_path / "models")
    model = {"id": "tiny", "name": "Tiny", "ram": 1, "repo": "x/y", "revision": "abc", "file": "tiny.gguf",
             "size": len(BODY), "sha256": hashlib.sha256(BODY).hexdigest(), "kv": 32768}
    monkeypatch.setattr(R, "MODELS", [model])
    monkeypatch.setattr(R, "_BY_ID", {"tiny": model})
    monkeypatch.setattr(R, "_downloads", {})
    return model


def serve(monkeypatch, site):
    real = urllib.request.Request
    port = site.http.server_port
    monkeypatch.setattr(R.urllib.request, "Request", lambda url, *a, **k: real(
        url.replace("https://huggingface.co", f"http://127.0.0.1:{port}"), *a, **k))


def finish(model_id="tiny"):
    for _ in range(200):
        d = R._downloads.get(model_id)
        if not d or d["state"] not in ("downloading", "checking"):
            return d
        time.sleep(0.02)


def test_a_model_is_downloaded_from_its_fixed_version_and_checked(monkeypatch, models):
    site = Site()
    serve(monkeypatch, site)
    R.download("tiny")
    assert finish() is None and R.downloaded("tiny")
    assert site.asked == [("/x/y/resolve/abc/tiny.gguf", None)]


def test_a_damaged_download_is_deleted(monkeypatch, models):
    serve(monkeypatch, Site(body=BODY[:-1] + b"X"))
    R.download("tiny")
    d = finish()
    assert d["state"] == "error" and "damaged" in d["error"]
    assert not R.downloaded("tiny") and not list(R._dir.iterdir())


def test_a_stopped_download_goes_on_from_where_it_stopped(monkeypatch, models):
    site = Site()
    serve(monkeypatch, site)
    R._dir.mkdir(parents=True)
    (R._dir / "tiny.gguf.part").write_bytes(BODY[:1000])
    R.download("tiny")
    assert finish() is None and R.downloaded("tiny")
    assert site.asked[-1][1] == "bytes=1000-"


def test_a_server_that_ignores_the_range_starts_it_again(monkeypatch, models):
    serve(monkeypatch, Site(ranges=False))
    R._dir.mkdir(parents=True)
    (R._dir / "tiny.gguf.part").write_bytes(BODY[:1000])
    R.download("tiny")
    assert finish() is None and R.downloaded("tiny")


def test_there_must_be_room(monkeypatch, models):
    monkeypatch.setattr(R.shutil, "disk_usage", lambda p: type("U", (), {"free": 10})())
    with pytest.raises(ValueError, match="room"):
        R.download("tiny")


def test_deleting_removes_it_and_its_part(models):
    R._dir.mkdir(parents=True)
    (R._dir / "tiny.gguf").write_bytes(BODY)
    (R._dir / "tiny.gguf.part").write_bytes(b"x")
    R.delete("tiny")
    assert not list(R._dir.iterdir())


def test_the_routes_need_the_token_and_report_progress(client, auth, monkeypatch, models):
    serve(monkeypatch, Site())
    assert client.get("/ai/builtin", base_url=BASE).status_code in (401, 403)
    r = client.post("/ai/builtin/download", json={"id": "tiny"}, headers=auth, base_url=BASE).get_json()
    assert r["ok"] and r["models"][0]["id"] == "tiny"
    finish()
    assert client.get("/ai/builtin", headers=auth, base_url=BASE).get_json()["models"][0]["downloaded"]
    r = client.post("/ai/builtin/download", json={"id": "nope"}, headers=auth, base_url=BASE).get_json()
    assert not r["ok"]


def test_the_largest_model_that_fits_is_recommended(monkeypatch):
    for ram, best in ((8, "qwen35-4b"), (16, "qwen35-9b"), (24, "qwen35-9b"), (64, "qwen3-14b"), (4, "qwen35-4b")):
        monkeypatch.setattr(R, "memory_gb", lambda: ram)
        assert R.recommended() == best


def test_the_catalogue_names_fixed_versions_and_checksums():
    for m in R.MODELS + R.RETIRED:
        assert len(m["revision"]) == 40 and len(m["sha256"]) == 64
        assert m["repo"].split("/")[0] in ("Qwen", "ggml-org", "unsloth")
    assert len(R._BY_ID) == len(R.MODELS) + len(R.RETIRED)


def test_a_retired_model_is_kept_only_while_downloaded(monkeypatch, tmp_path):
    old = R.RETIRED[1]
    R.setup(tmp_path)
    R._dir.mkdir(parents=True)
    (R._dir / (R.RETIRED[0]["file"] + ".part")).write_bytes(b"x")
    R.setup(tmp_path)
    assert not (R._dir / (R.RETIRED[0]["file"] + ".part")).exists()
    assert old["id"] not in [m["id"] for m in R.status()["models"]]
    with pytest.raises(ValueError):
        R.download(old["id"])
    monkeypatch.setattr(R, "downloaded", lambda i: i == old["id"])
    monkeypatch.setattr(R, "memory_gb", lambda: 16)
    listed = {m["id"]: m for m in R.status()["models"]}
    assert listed[old["id"]]["retired"] and not listed["qwen35-9b"]["retired"]
    assert R.recommended() == "qwen35-9b"
    assert R.choose(old["id"]) == old["id"] and R.choose("") == old["id"]


class FakeServer:
    """Stands in for llama-server: records how it was started."""
    def __init__(self):
        self.started = []

    def popen(self, args, **kw):
        self.started.append((args, kw))
        port = int(args[args.index("--port") + 1])
        key = kw["env"]["LLAMA_API_KEY"]

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                ok = self.headers.get("Authorization") == "Bearer " + key
                self.send_response(200 if ok else 401)
                self.end_headers()
                self.wfile.write(b"{}")
            do_POST = do_GET
            def log_message(self, *a): pass
        h = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
        threading.Thread(target=h.serve_forever, daemon=True).start()

        class Proc:
            pid = 1
            def poll(self): return None if not h.done else 0
            def terminate(self): h.done = True; h.shutdown(); h.server_close()
            def wait(self, t=None): return 0
            kill = terminate
        h.done = False
        return Proc()


@pytest.fixture
def running(monkeypatch, models, tmp_path):
    R._dir.mkdir(parents=True)
    (R._dir / "tiny.gguf").write_bytes(BODY)
    exe = tmp_path / "llama-server"
    exe.write_text("")
    monkeypatch.setattr(R, "binary", lambda: exe)
    fake = FakeServer()
    monkeypatch.setattr(R.subprocess, "Popen", fake.popen)
    monkeypatch.setenv("HTTPS_PROXY", "http://8.8.8.8:1")
    monkeypatch.setenv("LLAMA_ARG_TOOLS", "all")
    yield fake
    R.stop()


def test_it_starts_on_this_computer_only_and_with_nothing_that_reaches_out(running):
    base = R.ensure("tiny")
    args, kw = running.started[0]
    assert base.startswith("http://127.0.0.1:")
    assert args[args.index("--host") + 1] == "127.0.0.1"
    assert {"--offline", "--no-webui"} <= set(args)
    assert not {"--tools", "--agent", "-hf", "--connect", "--webui-mcp-proxy"} & set(args)
    assert set(kw["env"]) <= {"LLAMA_API_KEY", "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR"}
    if A.sys.platform == "darwin":
        assert args[0] == "/usr/bin/sandbox-exec" and "(deny network-outbound)" in args[2]


def test_the_prompts_it_keeps_have_a_limit(running):
    R.ensure("tiny")
    args, _ = running.started[0]
    assert args[args.index("--cache-ram") + 1] == "1024"


def test_its_password_is_new_each_start_and_sent_only_to_it(running):
    base = R.ensure("tiny")
    first = R.headers_for(base + "/v1/chat/completions")
    assert first["Authorization"].startswith("Bearer ")
    assert R.headers_for("http://127.0.0.1:1/v1") == {} and R.headers_for(base + ".evil.com/") == {}
    R.stop()
    R.ensure("tiny")
    assert R.headers_for(R._base + "/x") != first


def test_it_is_started_once_and_stopped_when_idle(running, monkeypatch):
    R.ensure("tiny")
    R.ensure("tiny")
    assert len(running.started) == 1
    with R.in_use():
        monkeypatch.setattr(R, "_last_used", 0)
        assert R._busy == 1
    assert R._busy == 0 and R._last_used > 0


def test_a_model_not_downloaded_is_not_started(running):
    R.delete("tiny")
    with pytest.raises(RuntimeError, match="isn't downloaded"):
        R.ensure("tiny")
    assert running.started == []


def test_a_model_that_cannot_start_says_why(models, monkeypatch, tmp_path):
    R._dir.mkdir(parents=True)
    (R._dir / "tiny.gguf").write_bytes(BODY)
    monkeypatch.setattr(R, "binary", lambda: tmp_path / "x")

    class Dead:
        pid = 1
        def poll(self): return 1
    def popen(*a, **k):
        k["stdout"].write(b"E llama_model_load: error loading model: bad file\n")
        k["stdout"].flush()
        return Dead()
    monkeypatch.setattr(R.subprocess, "Popen", popen)
    with pytest.raises(RuntimeError, match="couldn't start.*bad file"):
        R.ensure("tiny")


def test_the_ai_features_use_it_through_the_firewall(running, monkeypatch):
    allow_local(monkeypatch)
    A.CONFIG.update(ai_provider="local", local_ai_runs="medsearch", local_builtin_model="tiny")
    monkeypatch.setattr(R, "available", lambda: True)
    assert A.builtin_runs() and A.ai_ready() and A._ai_model("main") == "tiny"
    base = A._local_url()
    assert base == R._base and A._local_kind(base) == "openai"
    assert A._local_room(1000) <= R._ctx


def test_without_the_runner_the_local_server_is_used(monkeypatch):
    monkeypatch.setattr(R, "binary", lambda: None)
    A.CONFIG.update(ai_provider="local", local_ai_runs="medsearch", local_ai_model="gemma")
    assert not A.builtin_runs() and A._ai_model("main") == "gemma"


def test_a_saved_ollama_model_keeps_ollama(monkeypatch, tmp_path):
    f = tmp_path / "config.json"
    monkeypatch.setattr(A, "CONFIG_FILE", f)
    f.write_text(json.dumps({"ai_provider": "local", "local_ai_model": "qwen3:8b"}))
    assert A.load_config()["local_ai_runs"] == "server"
    f.write_text(json.dumps({"ai_provider": "local"}))
    assert A.load_config()["local_ai_runs"] == "medsearch"


def test_the_choice_is_saved(client, auth, monkeypatch, tmp_path):
    monkeypatch.setattr(A, "CONFIG_FILE", tmp_path / "config.json")
    r = client.post("/settings", json={"local_ai_runs": "server", "local_builtin_model": "qwen3-8b"},
                    headers=auth, base_url=BASE)
    assert r.get_json()["ok"]
    assert A.CONFIG["local_ai_runs"] == "server" and A.CONFIG["local_builtin_model"] == "qwen3-8b"
    client.post("/settings", json={"local_ai_runs": "elsewhere", "local_builtin_model": "../x"},
                headers=auth, base_url=BASE)
    assert A.CONFIG["local_ai_runs"] == "server" and A.CONFIG["local_builtin_model"] == "qwen3-8b"


def test_starting_stops_no_running_model(monkeypatch, tmp_path):
    killed = []
    monkeypatch.setattr(R.os, "kill", lambda *a: killed.append(a))
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "runner.pid").write_text("12345")
    R.setup(tmp_path)
    assert killed == [] and (tmp_path / "models" / "runner.pid").exists()


def test_a_finished_download_is_used_without_saving_settings(models):
    R._dir.mkdir(parents=True)
    assert R.choose("") == ""
    (R._dir / "tiny.gguf").write_bytes(BODY)
    assert R.choose("") == "tiny" and R.choose("qwen3-8b") == "tiny"


def test_deleting_during_a_download_leaves_nothing(monkeypatch, models):
    serve(monkeypatch, Site())
    R.download("tiny")
    R.delete("tiny")
    t = next(iter(R._downloads.values()), {}).get("thread")
    if t:
        t.join(5)
    assert not R.downloaded("tiny") and not [p for p in R._dir.iterdir() if p.suffix in (".gguf", ".part")]


@pytest.mark.parametrize("ram, model, ctx", [(16, "qwen35-9b", 32768), (8, "qwen35-4b", 32768), (16, "qwen3-8b", 16384),
                                            (8, "qwen3-4b", 8192), (32, "qwen3-14b", 32768), (4, "qwen35-4b", 8192)])
def test_the_context_follows_the_models_memory_per_token(monkeypatch, ram, model, ctx):
    monkeypatch.setattr(R, "memory_gb", lambda: ram)
    assert R._context_size(model) == ctx


def test_every_model_says_its_memory_per_token():
    assert all(m["kv"] > 0 for m in R.MODELS + R.RETIRED)
