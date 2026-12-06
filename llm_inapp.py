# MedSearch — the built-in model inside the app, where no other program may be started (iPhone, iPad).
# Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
"""llama.cpp in this process (native/llm), answering as llama-server does: the same address shape, the same
password, the same answers, so the rest of MedSearch can't tell. runner.py starts and stops it."""
from __future__ import annotations

import ctypes
import json
import os
import queue
import secrets
import sys
import threading
import time
from pathlib import Path

# llama-server's defaults, so answers read as they do on a computer.
SAMPLING = {"temp": 0.8, "top_k": 40, "top_p": 0.95, "min_p": 0.05}
TOO_LONG = "the request exceeds the available context size, try increasing it"

_PIECE = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_char_p, ctypes.c_void_p)


def library_path():
    """The framework beside the app's code, or MEDSEARCH_LLM_LIB (the tests' build for this Mac)."""
    given = os.environ.get("MEDSEARCH_LLM_LIB")
    if given:
        return Path(given) if Path(given).is_file() else None
    p = Path(__file__).resolve().parent.parent / "Frameworks" / "MedSearchLLM.framework" / "MedSearchLLM"
    return p if p.is_file() else None


def available():
    return library_path() is not None


def memory_left():
    """Bytes this app may still use before iOS ends it; None where iOS doesn't say."""
    if sys.platform != "ios":
        return None
    try:
        f = ctypes.CDLL(None).os_proc_available_memory
        f.restype = ctypes.c_size_t
        return int(f()) or None
    except Exception:
        return None


_lib = None


def _library():
    global _lib
    if _lib is None:
        lib = ctypes.CDLL(str(library_path()))
        c, i, f, p = ctypes.c_char_p, ctypes.c_int, ctypes.c_float, ctypes.c_void_p
        lib.ms_load.argtypes, lib.ms_load.restype = [c, i, i, c, i], p
        lib.ms_n_ctx.argtypes, lib.ms_n_ctx.restype = [p], i
        lib.ms_count.argtypes, lib.ms_count.restype = [p, c], i
        lib.ms_template.argtypes, lib.ms_template.restype = [p, c, i], i
        lib.ms_cancel.argtypes, lib.ms_cancel.restype = [p], None
        lib.ms_generate.argtypes = [p, c, i, f, i, f, f, ctypes.c_uint, _PIECE, p,
                                    ctypes.POINTER(i), ctypes.POINTER(i), c, i]
        lib.ms_generate.restype = i
        lib.ms_free.argtypes, lib.ms_free.restype = [p], None
        _lib = lib
    return _lib


KEEP_ALIVE = 10                 # seconds of silence before a keep-alive line


class TooLong(Exception):
    pass


class Model:
    """One model in memory. Writes one answer at a time."""

    def __init__(self, path, n_ctx, on_gpu=True):
        lib = _library()
        err = ctypes.create_string_buffer(512)
        self.handle = lib.ms_load(str(path).encode(), n_ctx, 1 if on_gpu else 0, err, len(err))
        if not self.handle:
            raise RuntimeError(err.value.decode(errors="replace") or "The model couldn't start.")
        self.n_ctx = lib.ms_n_ctx(self.handle)
        n = lib.ms_template(self.handle, None, 0)
        buf = ctypes.create_string_buffer(n + 1) if n >= 0 else None
        if buf is not None:
            lib.ms_template(self.handle, buf, len(buf))
        self.template = buf.value.decode() if buf is not None else None
        self.lock = threading.Lock()

    def prompt(self, messages):
        """The model's own chat template, with thinking off, as llama-server's --reasoning-budget 0."""
        if not self.template:
            return "".join(f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n" for m in messages) \
                + "<|im_start|>assistant\n"
        from jinja2.sandbox import ImmutableSandboxedEnvironment

        def refuse(message):
            raise ValueError(message)
        env = ImmutableSandboxedEnvironment(trim_blocks=True, lstrip_blocks=True)
        env.globals["raise_exception"] = refuse
        return env.from_string(self.template).render(
            messages=messages, add_generation_prompt=True, enable_thinking=False, tools=None)

    def count(self, text):
        return _library().ms_count(self.handle, text.encode())

    def write(self, prompt, max_tokens, piece):
        """Calls piece(text) as the answer comes; returns (prompt tokens, answer tokens, finished).
        `piece` returning True stops it."""
        lib = _library()
        n_prompt, n_out = ctypes.c_int(0), ctypes.c_int(0)
        err = ctypes.create_string_buffer(256)
        cb = _PIECE(lambda text, _user: 1 if piece(text.decode("utf-8", "replace")) else 0)
        with self.lock:
            r = lib.ms_generate(self.handle, prompt.encode(), int(max_tokens), SAMPLING["temp"], SAMPLING["top_k"],
                                SAMPLING["top_p"], SAMPLING["min_p"], secrets.randbits(32), cb, None,
                                ctypes.byref(n_prompt), ctypes.byref(n_out), err, len(err))
        if r == 1:
            raise TooLong(TOO_LONG)
        if r != 0:
            raise RuntimeError(err.value.decode(errors="replace") or "The model stopped.")
        return n_prompt.value, n_out.value, n_out.value < max_tokens

    def cancel(self):
        if self.handle:
            _library().ms_cancel(self.handle)

    def close(self):
        h, self.handle = self.handle, None
        if h:
            with self.lock:
                _library().ms_free(h)


class Server:
    """The model behind 127.0.0.1, with a password: what runner.py would otherwise start as a program.
    Has a process's poll/terminate/wait/kill, which is all runner.py asks of one."""

    def __init__(self, model_path, n_ctx, key, name="local"):
        from werkzeug.serving import WSGIRequestHandler, make_server

        class Quiet(WSGIRequestHandler):
            def log_request(self, *args):
                pass
        self.key, self.name = key, name
        self.model = Model(model_path, n_ctx)
        self.http = make_server("127.0.0.1", 0, self._app, threaded=True, request_handler=Quiet)
        self.port = self.http.server_port
        self.pid = os.getpid()
        self._done = threading.Event()
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        try:
            self.http.serve_forever()
        finally:
            self._done.set()

    # As subprocess.Popen:
    def poll(self):
        return 0 if self._done.is_set() else None

    def terminate(self):
        if not self._done.is_set():
            self.model.cancel()
            self.http.shutdown()
        self.model.close()

    def wait(self, timeout=None):
        self._done.wait(timeout)
        return 0

    kill = terminate

    # The server:
    def _app(self, environ, start):
        path, method = environ.get("PATH_INFO", ""), environ.get("REQUEST_METHOD", "GET")
        if path == "/health":
            return self._json(start, 200, {"status": "ok"})
        if environ.get("HTTP_AUTHORIZATION", "") != "Bearer " + self.key:
            return self._json(start, 401, {"error": {"message": "Invalid API Key", "code": 401}})
        if path == "/v1/models" and method == "GET":
            return self._json(start, 200, {"object": "list", "data": [{"id": self.name, "object": "model"}]})
        if path == "/v1/chat/completions" and method == "POST":
            try:
                size = int(environ.get("CONTENT_LENGTH") or 0)
                body = json.loads(environ["wsgi.input"].read(size) or b"{}")
                prompt = self.model.prompt(body["messages"])
            except Exception as e:
                return self._json(start, 400, {"error": {"message": f"Bad request: {e}", "code": 400}})
            most = int(body.get("max_tokens") or 1024)
            if self.model.count(prompt) + most > self.model.n_ctx:
                return self._json(start, 400, {"error": {"message": TOO_LONG, "code": 400}})
            if body.get("stream"):
                return self._stream(start, prompt, most, bool((body.get("stream_options") or {}).get("include_usage")))
            return self._whole(start, prompt, most)
        return self._json(start, 404, {"error": {"message": "File Not Found", "code": 404}})

    @staticmethod
    def _json(start, code, value):
        data = json.dumps(value).encode()
        start(f"{code} {'OK' if code == 200 else 'Error'}",
              [("Content-Type", "application/json"), ("Content-Length", str(len(data)))])
        return [data]

    def _whole(self, start, prompt, most):
        parts = []
        try:
            n_in, n_out, finished = self.model.write(prompt, most, lambda t: parts.append(t) and False)
        except TooLong:
            return self._json(start, 400, {"error": {"message": TOO_LONG, "code": 400}})
        except RuntimeError as e:
            return self._json(start, 500, {"error": {"message": str(e), "code": 500}})
        return self._json(start, 200, {
            "id": "chatcmpl-" + secrets.token_hex(8), "object": "chat.completion", "created": int(time.time()),
            "model": self.name,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "".join(parts)},
                         "finish_reason": "stop" if finished else "length"}],
            "usage": {"prompt_tokens": n_in, "completion_tokens": n_out, "total_tokens": n_in + n_out}})

    def _stream(self, start, prompt, most, usage):
        out, gone = queue.Queue(), threading.Event()
        name, ident = self.name, "chatcmpl-" + secrets.token_hex(8)

        def chunk(delta, finish=None):
            return {"id": ident, "object": "chat.completion.chunk", "created": int(time.time()), "model": name,
                    "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}

        def run():
            try:
                n_in, n_out, finished = self.model.write(
                    prompt, most, lambda t: out.put(chunk({"content": t})) or gone.is_set())
                out.put(chunk({}, "stop" if finished else "length"))
                if usage:
                    out.put({"id": ident, "object": "chat.completion.chunk", "created": int(time.time()),
                             "model": name, "choices": [],
                             "usage": {"prompt_tokens": n_in, "completion_tokens": n_out,
                                       "total_tokens": n_in + n_out}})
            except Exception as e:
                out.put({"error": {"message": str(e), "code": 500}})
            out.put(None)

        def events():
            try:
                yield ("data: " + json.dumps(chunk({"role": "assistant", "content": ""})) + "\n\n").encode()
                while True:
                    try:
                        item = out.get(timeout=KEEP_ALIVE)
                    except queue.Empty:
                        # Paused while the app is away (or reading a long text): a comment, so the reader waits on.
                        yield b": keep-alive\n\n"
                        continue
                    if item is None:
                        break
                    yield ("data: " + json.dumps(item) + "\n\n").encode()
                yield b"data: [DONE]\n\n"
            finally:
                gone.set()            # the reader left: stop writing

        threading.Thread(target=run, daemon=True).start()
        start("200 OK", [("Content-Type", "text/event-stream"), ("Cache-Control", "no-cache")])
        return events()
