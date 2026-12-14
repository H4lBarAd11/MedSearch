# MedSearch — the AI model MedSearch runs itself, with no other app.
# Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
"""llama.cpp's server, started only while AI is used and stopped when idle.

It listens on this computer only, asks for a password made fresh at each start, is built
without any way to download or use tools, and on a Mac runs in a sandbox with no network.
"""
import atexit
import contextlib
import ctypes
import hashlib
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import llm_inapp

# kv: memory per token of text, in bytes. Qwen3.5 keeps it in 8 of its 32 layers, Qwen3 in all of them.
# Qwen publishes no GGUF files for Qwen3.5: they come from llama.cpp's makers (ggml-org) and Unsloth.
MODELS = [
    {"id": "qwen35-4b", "name": "Qwen3.5 4B", "ram": 8, "repo": "ggml-org/Qwen3.5-4B-GGUF",
     "revision": "8d43d974efc48399cb58957ad49c8b26bf5a109c", "file": "Qwen3.5-4B-Q4_K_M.gguf",
     "size": 3032091584, "sha256": "217002fa8008ef4fc6d548353a3aebef055a96e6ff8e0e2c0953ef8254a89c14", "kv": 32768},
    {"id": "qwen35-9b", "name": "Qwen3.5 9B", "ram": 16, "repo": "unsloth/Qwen3.5-9B-GGUF",
     "revision": "3885219b6810b007914f3a7950a8d1b469d598a5", "file": "Qwen3.5-9B-Q4_K_M.gguf",
     "size": 5680522464, "sha256": "03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8", "kv": 32768},
    {"id": "qwen3-14b", "name": "Qwen3 14B", "ram": 32, "repo": "Qwen/Qwen3-14B-GGUF",
     "revision": "530227a7d994db8eca5ab5ced2fb692b614357fd", "file": "Qwen3-14B-Q4_K_M.gguf",
     "size": 9001752960, "sha256": "500a8806e85ee9c83f3ae08420295592451379b4f8cf2d0f41c15dffeb6b81f0", "kv": 163840},
]
# No longer offered: kept for whoever has one downloaded, until they delete it.
RETIRED = [
    {"id": "qwen3-4b", "name": "Qwen3 4B", "ram": 8, "repo": "Qwen/Qwen3-4B-GGUF",
     "revision": "bc640142c66e1fdd12af0bd68f40445458f3869b", "file": "Qwen3-4B-Q4_K_M.gguf",
     "size": 2497280256, "sha256": "7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5", "kv": 147456},
    {"id": "qwen3-8b", "name": "Qwen3 8B", "ram": 16, "repo": "Qwen/Qwen3-8B-GGUF",
     "revision": "7c41481f57cb95916b40956ab2f0b139b296d974", "file": "Qwen3-8B-Q4_K_M.gguf",
     "size": 5027783488, "sha256": "d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785", "kv": 147456},
]
_BY_ID = {m["id"]: m for m in MODELS + RETIRED}

IDLE = 300                  # seconds unused before the model leaves memory
_START_TIMEOUT = 180
_WINDOWS = sys.platform == "win32"
_IOS = sys.platform == "ios"
_IOS_ROOM = 1_500_000_000   # bytes beside the model file: its working memory, and MedSearch's
_IOS_WORK = 1_000_000_000   # bytes beside the model and its text: llama.cpp's working memory, and MedSearch's
_CONTEXTS = (32768, 16384, 8192)
_OLD_PROMPTS = 1024         # MB of earlier prompts kept for going back to them; llama-server's own limit is 8192
_BINARY_NAME = "llama-server.exe" if _WINDOWS else "llama-server"

# Everything may run as usual except reaching another computer.
_SANDBOX = """(version 1)
(allow default)
(deny network-outbound)
(allow network-outbound (remote unix-socket))
(allow network-bind (local ip "localhost:*"))
(allow network-inbound (local ip "localhost:*"))
"""

_dir = None                 # set by setup()
_lock = threading.RLock()
_proc = None
_base = _key = _model = None
_ctx = 0
_busy = 0
_last_used = 0.0
_job = None                 # Windows: closes with MedSearch, and takes the model with it
_downloads = {}             # id -> {"done", "total", "state", "error", "stop"}


def setup(data_dir):
    global _dir
    _dir = Path(data_dir) / "models"
    for m in RETIRED:                   # a half download of a model no longer offered can't be finished
        with contextlib.suppress(OSError):
            (_dir / (m["file"] + ".part")).unlink()
    atexit.register(stop)
    threading.Thread(target=_stop_when_idle, daemon=True).start()


def binary():
    here = Path(__file__).resolve().parent
    for p in (os.environ.get("MEDSEARCH_LLAMA_SERVER"), here / "llama" / _BINARY_NAME,
              here / "build" / "llama" / _BINARY_NAME):
        if p and Path(p).is_file():
            return Path(p)
    return None


def available():
    if _IOS:
        return llm_inapp.available()
    return sys.platform in ("darwin", "win32", "linux") and binary() is not None


def memory_gb():
    try:
        if _WINDOWS:
            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong),
                            ("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong),
                            ("a", ctypes.c_ulonglong), ("b", ctypes.c_ulonglong),
                            ("c", ctypes.c_ulonglong), ("d", ctypes.c_ulonglong), ("e", ctypes.c_ulonglong)]
            s = Status(length=ctypes.sizeof(Status))
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
            n = s.total
        else:
            n = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
        return round(n / 2**30)
    except Exception:
        return 0


def recommended():
    """The largest model this computer has the memory for. iOS says what this app may use, which is less."""
    left = llm_inapp.memory_left() if _IOS else None
    if left:
        fits = [m for m in MODELS if m["size"] + _IOS_ROOM <= left]
    else:
        fits = [m for m in MODELS if m["ram"] <= memory_gb()]
    return (fits[-1] if fits else MODELS[0])["id"]


def _context_size(model_id):
    """The most text the model can hold at once, as its memory per token and this device allow."""
    m = _BY_ID[model_id]
    if _IOS:
        left = llm_inapp.memory_left()
        # iOS doesn't count the model file, read from storage, as the app's memory: only what is
        # made beside it (measured on an iPhone Air: 3.46 GB left before Qwen3.5 4B with 8192, 3.00 after).
        room = left - _IOS_WORK if left else 0
    else:
        room = memory_gb() * 2**30 // 2 - m["size"]     # the other half is the computer's own
    return next((n for n in _CONTEXTS if n * m["kv"] <= room), _CONTEXTS[-1])


def path_of(model_id):
    m = _BY_ID.get(model_id)
    return _dir / m["file"] if m and _dir else None


def downloaded(model_id):
    p = path_of(model_id)
    return bool(p and p.is_file() and p.stat().st_size == _BY_ID[model_id]["size"])


def choose(saved):
    """The saved model if it is downloaded, else the best one that is: a finished download is used
    even if Settings wasn't saved after it."""
    if saved and downloaded(saved):
        return saved
    have = [m["id"] for m in RETIRED + MODELS if downloaded(m["id"])]
    return recommended() if recommended() in have else (have[-1] if have else saved)


def status():
    out = []
    for m in MODELS + [m for m in RETIRED if downloaded(m["id"])]:
        d = _downloads.get(m["id"])
        out.append({"id": m["id"], "name": m["name"], "size": m["size"], "ram": m["ram"],
                    "downloaded": downloaded(m["id"]), "retired": m in RETIRED,
                    "download": {k: d[k] for k in ("done", "total", "state", "error")} if d else None})
    return {"available": available(), "ram_gb": memory_gb(), "recommended": recommended(),
            "running": _model if _proc and _proc.poll() is None else None, "models": out}


# ── Downloads: from Hugging Face, at a fixed version, checked ──

def download(model_id):
    m = _BY_ID.get(model_id)
    if not m or m in RETIRED:
        raise ValueError("There is no such model.")
    if downloaded(model_id):
        return
    d = _downloads.get(model_id)
    if d and d["stop"].is_set():
        d["thread"].join(10)            # stopped a moment ago: let it let go of the file
    with _lock:
        d = _downloads.get(model_id)
        if d and d["state"] in ("downloading", "checking"):
            if not d["stop"].is_set():
                return
            if d["thread"].is_alive():
                raise ValueError("The download is still stopping. Try again in a moment.")
        _dir.mkdir(parents=True, exist_ok=True)
        part = _dir / (m["file"] + ".part")
        have = part.stat().st_size if part.exists() else 0
        free = shutil.disk_usage(_dir).free
        if free < m["size"] - have + 2**30:
            raise ValueError(f"There isn't room for {m['name']}: it needs "
                             f"{(m['size'] - have + 2**30) / 1e9:.1f} GB free, and there is {free / 1e9:.1f} GB.")
        d = _downloads[model_id] = {"done": have, "total": m["size"], "state": "downloading",
                                    "error": None, "stop": threading.Event()}
        d["thread"] = threading.Thread(target=_fetch, args=(m, d), daemon=True)
        d["thread"].start()


def stop_download(model_id):
    d = _downloads.get(model_id)
    if d:
        d["stop"].set()


def delete(model_id):
    m = _BY_ID.get(model_id)
    if not m or not _dir:
        return
    d = _downloads.get(model_id)
    if d and d["thread"].is_alive():
        # Windows can't delete a file still open: the download deletes its own.
        d["discard"] = True
        d["stop"].set()
        d["thread"].join(2)
    with _lock:
        if _model == model_id:
            stop()
    for name in (m["file"], m["file"] + ".part"):
        with contextlib.suppress(OSError):
            (_dir / name).unlink()
    _downloads.pop(model_id, None)


def _fetch(m, d):
    part = _dir / (m["file"] + ".part")
    url = f"https://huggingface.co/{m['repo']}/resolve/{m['revision']}/{m['file']}"
    digest = hashlib.sha256()
    try:
        have = part.stat().st_size if part.exists() else 0
        if have > m["size"]:
            part.unlink()
            have = 0
        with open(part, "rb") if have else contextlib.nullcontext() as f:
            while f and (chunk := f.read(1 << 20)):
                digest.update(chunk)
        if have < m["size"]:
            req = urllib.request.Request(url, headers={"User-Agent": "MedSearch",
                                                       **({"Range": f"bytes={have}-"} if have else {})})
            with urllib.request.urlopen(req, timeout=60) as r, open(part, "ab") as out:
                if have and r.status != 206:        # the range was ignored: start again
                    out.truncate(0)
                    have, digest = 0, hashlib.sha256()
                d["done"] = have
                while chunk := r.read(1 << 20):
                    if d["stop"].is_set():
                        d["state"] = "stopped"
                        return
                    out.write(chunk)
                    digest.update(chunk)
                    d["done"] += len(chunk)
        d["state"] = "checking"
        if part.stat().st_size != m["size"] or digest.hexdigest() != m["sha256"]:
            part.unlink()
            raise RuntimeError("The download came out damaged, so it was deleted. Try again.")
        part.replace(_dir / m["file"])
        _downloads.pop(m["id"], None)
    except Exception as e:
        d["state"] = "error"
        d["error"] = str(e) if isinstance(e, RuntimeError) else \
            f"The download stopped: {e}. Press Go on to carry on from where it stopped."
    finally:
        if d.get("discard"):
            with contextlib.suppress(OSError):
                part.unlink()


# ── The server ──

def context_of(base):
    return _ctx if base and base == _base else None


def headers_for(url):
    if _base and _key and str(url).startswith(_base + "/"):
        return {"Authorization": "Bearer " + _key}
    return {}


def ensure(model_id):
    """The address of the running model, started if need be. RuntimeError if it can't."""
    global _proc, _base, _key, _model, _ctx, _last_used
    if not downloaded(model_id):
        name = _BY_ID[model_id]["name"] if model_id in _BY_ID else "The chosen model"
        raise RuntimeError(f"{name} isn't downloaded yet. Download it in Settings, under Local.")
    with _lock:
        _last_used = time.time()
        if _proc and _proc.poll() is None and _model == model_id:
            return _base
        stop()
        if _IOS:
            return _start_inapp(model_id)
        exe = binary()
        if not exe:
            raise RuntimeError("This copy of MedSearch has no built-in model runner. "
                               "Use Ollama or LM Studio instead, in Settings.")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        key, ctx = secrets.token_hex(24), _context_size(model_id)
        args = [str(exe), "-m", str(path_of(model_id)), "--host", "127.0.0.1", "--port", str(port),
                "--offline", "--no-webui", "--jinja", "--reasoning-budget", "0",
                "-c", str(ctx), "-np", "1", "-fa", "on", "--no-mmproj", "--cache-ram", str(_OLD_PROMPTS)]
        if sys.platform == "darwin" and Path("/usr/bin/sandbox-exec").exists():
            args = ["/usr/bin/sandbox-exec", "-p", _SANDBOX] + args
        # Nothing of MedSearch's own surroundings: no proxy, no settings for the server.
        env = {"LLAMA_API_KEY": key, "PATH": os.environ.get("PATH", ""),
               **{k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR") if k in os.environ}}
        with open(_dir / "runner.log", "wb") as log:
            _proc = subprocess.Popen(args, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                     cwd=str(_dir), creationflags=0x08000000 if _WINDOWS else 0)
        _hold_with_medsearch(_proc)
        (_dir / "runner.pid").write_text(str(_proc.pid))
        _base, _key, _model, _ctx = f"http://127.0.0.1:{port}", key, model_id, ctx
        deadline = time.time() + _START_TIMEOUT
        while time.time() < deadline:
            if _proc.poll() is not None:
                why = _log_tail()
                stop()
                raise RuntimeError("The model couldn't start." + (f" It said: {why}" if why else ""))
            try:
                req = urllib.request.Request(_base + "/health", headers=headers_for(_base + "/health"))
                with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=2) as r:
                    if r.status == 200:
                        return _base
            except Exception:
                pass
            time.sleep(0.5)
        stop()
        raise RuntimeError("The model took too long to start. Try again, or pick a smaller one in Settings.")


def _start_inapp(model_id):
    """iOS starts no programs: the model runs inside MedSearch, behind the same kind of address."""
    global _proc, _base, _key, _model, _ctx
    key, ctx, left = secrets.token_hex(24), _context_size(model_id), llm_inapp.memory_left()
    # As llama-server's own log on a computer: what the model was given, for when it reads too little.
    with contextlib.suppress(OSError), open(_dir / "runner.log", "a") as log:
        log.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {model_id}: {ctx} tokens of text, "
                  f"{(left or 0) / 1e9:.2f} GB left to MedSearch before loading\n")
    try:
        _proc = llm_inapp.Server(path_of(model_id), ctx, key, model_id)
    except RuntimeError as e:
        raise RuntimeError(f"The model couldn't start. {e} Pick a smaller one in Settings.") from None
    with contextlib.suppress(OSError), open(_dir / "runner.log", "a") as log:
        log.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {model_id}: loaded, "
                  f"{(llm_inapp.memory_left() or 0) / 1e9:.2f} GB left\n")
    _base, _key, _model, _ctx = f"http://127.0.0.1:{_proc.port}", key, model_id, ctx
    return _base


@contextlib.contextmanager
def in_use():
    """Kept running while an answer is being written, however long it takes."""
    global _busy, _last_used
    with _lock:
        _busy += 1
    try:
        yield
    finally:
        with _lock:
            _busy -= 1
            _last_used = time.time()


def stop():
    global _proc, _base, _key, _model
    with _lock:
        p, _proc, _base, _key, _model = _proc, None, None, None, None
    if p and p.poll() is None:
        p.terminate()
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            p.kill()
    if _dir:
        with contextlib.suppress(FileNotFoundError):
            (_dir / "runner.pid").unlink()


def _stop_when_idle():
    while True:
        time.sleep(15)
        with _lock:
            if _proc and not _busy and time.time() - _last_used > IDLE:
                stop()


def _log_tail():
    try:
        lines = (_dir / "runner.log").read_text(errors="replace").strip().splitlines()
        errs = [l for l in lines if " E " in l or "error" in l.lower()]
        return (errs or lines or [""])[-1][-200:]
    except Exception:
        return ""


def _hold_with_medsearch(proc):
    """On Windows the model ends with MedSearch, even if MedSearch is ended by force."""
    global _job
    if not _WINDOWS:
        return
    try:
        k = ctypes.windll.kernel32
        k.CreateJobObjectW.restype = ctypes.c_void_p
        k.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
        k.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        if not _job:
            class Limits(ctypes.Structure):
                _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("flags", ctypes.c_uint32),
                            ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("e", ctypes.c_uint32),
                            ("f", ctypes.c_size_t), ("g", ctypes.c_uint32), ("h", ctypes.c_uint32),
                            ("io", ctypes.c_uint64 * 6), ("i", ctypes.c_size_t), ("j", ctypes.c_size_t),
                            ("k", ctypes.c_size_t), ("l", ctypes.c_size_t)]
            job = k.CreateJobObjectW(None, None)
            limits = Limits(flags=0x2000)                   # kill on close
            k.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
            _job = job
        k.AssignProcessToJobObject(_job, int(proc._handle))
    except Exception:
        pass


def stop_leftover():
    """A model left running by a MedSearch that was ended by force is stopped. Only for the copy
    that serves: one handing over to a running MedSearch would stop that one's model."""
    try:
        pid = int((_dir / "runner.pid").read_text())
    except Exception:
        return
    with contextlib.suppress(Exception):
        if not _WINDOWS:
            seen = subprocess.run(["ps", "-o", "command=", "-p", str(pid)],
                                  capture_output=True, text=True, timeout=5).stdout
            if "llama-server" in seen and str(_dir) in seen:
                os.kill(pid, 15)
    with contextlib.suppress(FileNotFoundError):
        (_dir / "runner.pid").unlink()
