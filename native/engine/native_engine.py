# Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
"""Serves the MedSearch engine to the native app, on this device only."""
import os
import socket
import sys
import threading
from pathlib import Path

# No reverse lookup: on iOS it raises the local-network prompt and delays the start.
socket.getfqdn = lambda name="": name or "localhost"

_server = None


def _environment(data_dir):
    """A trial's `data_dir` keeps its settings apart and its keys out."""
    if data_dir:
        os.makedirs(data_dir, exist_ok=True)
        os.environ["HOME"] = data_dir
        os.environ["MEDSEARCH_KEYCHAIN"] = "0"
    elif sys.platform == "darwin":
        # Updates and uninstall act on this bundle; a trial never reaches them.
        os.environ["MEDSEARCH_BUNDLE"] = str(Path(__file__).resolve().parents[3])
    import certifi
    os.environ.setdefault("SSL_CERT_FILE", certifi.where())


def command_line(data_dir, args):
    """`medsearch` in a terminal; returns the exit code."""
    _environment(data_dir)
    import cli
    try:
        return int(cli.main(list(args)) or 0)
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else 1
    finally:
        # The app exits without Python's shutdown: no atexit, so the built-in model is stopped here.
        engine = sys.modules.get("app")
        if engine is not None:
            try:
                engine.runner.stop()
            except Exception:
                pass
        for stream in (cli.OUT, cli.ERR):
            try:
                stream.flush()
            except Exception:
                pass


def start(data_dir):
    """Start the engine; returns "port token"."""
    _environment(data_dir)
    import app as engine
    engine.runner.stop_leftover()
    engine.app.add_url_rule("/native/start", "native_start", _start_values)
    engine.app.add_url_rule("/native/signin", "native_signin", _signin, methods=["GET", "POST"])
    engine.app.add_url_rule("/native/quit", "native_quit", _quit, methods=["POST"])
    engine.app.add_url_rule("/native/default_source", "native_default_source", _default_source, methods=["POST"])
    engine.app.add_url_rule("/native/fetch", "native_fetch", _fetch, methods=["POST"])
    engine.app.add_url_rule("/native/jobs", "native_jobs", _next_job)
    engine.app.add_url_rule("/native/jobs/<jid>", "native_job_done", _job_done, methods=["POST"])
    return serve()


def serve():
    """Serve, or serve again: iOS closes a suspended app's listening socket."""
    global _server
    import app as engine
    from werkzeug.serving import make_server
    old, _server = _server, make_server("127.0.0.1", 0, engine.app, threaded=True)
    threading.Thread(target=_server.serve_forever, daemon=True).start()
    if old is not None:
        # A dead socket may leave shutdown() stuck.
        threading.Thread(target=old.shutdown, daemon=True).start()
    if sys.platform != "ios":
        _tell_command_line(engine, _server.server_port)
    return f"{_server.server_port} {engine.APP_TOKEN}"


def _tell_command_line(engine, port):
    """Where `medsearch` in a terminal finds this copy, as the web-page app leaves it."""
    try:
        engine.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        (engine.CONFIG_DIR / "server_port").write_text(str(port))
        engine._write_private(engine.CONFIG_DIR / "server_token", engine.APP_TOKEN)
    except OSError as e:
        print(f"  (the command line won't find this copy: {e})")


def _start_values():
    """What the web page is rendered with."""
    import app as e
    has_key = e.ai_ready()
    return e.jsonify({
        "version": e.get_local_version(),
        "sources": e._start_sources(),
        "keyed": [k for k, (setting, _name) in e._KEY_REQUIRED.items() if (e.CONFIG.get(setting) or "").strip()],
        "languages": e.language_filter(e.CONFIG.get("languages")),
        "language_names": [[c, n] for c, (n, _b, _t) in e.LANGUAGES.items()],
        "appearance": e.appearance(),
        "history": e._fresh_history()[-10:],
        "saved": e.load_saved(),
        "show_onboarding": not e.CONFIG.get("onboarding_seen", False),
        "institution_proxies": e.CONFIG.get("institution_proxies", []),
        "active_proxy": e.CONFIG.get("active_proxy", 0),
        "library_resources": e.library_resources(),
        "resource_presets": e.LIBRARY_RESOURCES,
        "ai_on": has_key and bool(e.CONFIG.get("ai_enabled", True)),
        "has_ai_key": has_key,
        "ai_provider": e.ai_provider(),
        "installed": e._install_kind() != "source",
        "default_source": e.CONFIG.get("default_source", "pubmed"),
    })


def _signin():
    """GET ?url=&submit=: what to run on a page of a library whose sign-in is remembered.
    POST: a sign-in sent from such a page, with the frame's address as WebKit gave it."""
    import app as e
    import signins
    from flask import request
    libraries = e.CONFIG.get("institution_proxies") or []
    if request.method == "POST":
        d = e._json_body()
        got = signins.take(d.get("body"), d.get("main_frame") is True, str(d.get("protocol") or ""),
                           str(d.get("host") or ""), libraries)
        if got:
            # The Keychain may stop to ask.
            threading.Thread(target=signins.keep, args=got, daemon=True).start()
        return e.jsonify({"ok": bool(got)})
    url = request.args.get("url", "")
    protocol, host = signins.sent_from(url)
    hit = signins.match(host, libraries) if protocol == "https" else None
    if hit is None:
        return e.jsonify({"ok": False})
    saved = signins.STORE.load(hit[0])
    fill = signins.fill_script(saved[0], saved[1], hit[0], request.args.get("submit") == "1") if saved else None
    return e.jsonify({"ok": True, "capture": signins.CAPTURE, "fill": fill})


def _default_source():
    """The menu bar's Default source."""
    import re
    import app as e
    key = str(e._json_body().get("source") or "")
    if not re.fullmatch(r"[a-z]{2,20}", key):
        return e.jsonify({"ok": False}), 400
    e.CONFIG["default_source"] = key
    e.save_config(e.CONFIG)
    return e.jsonify({"ok": True})


def _quit():
    """Python's own exit handlers never run in the app, so the model runner is stopped here."""
    import app as e
    e.runner.stop()
    return e.jsonify({"ok": True})


# ── The terminal's PDFs, fetched by the app's own browser ──
# `medsearch pdf` asks here; the window polls /native/jobs and answers. A browser passes a library's
# sign-in, which it remembers, and a site's robot check, which a plain download can't.
_JOBS = None
_ANSWERS = {}                 # job id -> {"done": Event, "answer": dict}
_POLLED = [0.0]               # time.monotonic() of the window's last poll
_POLL_WAIT = 25               # seconds a poll is held open
_FETCH_WAIT = 120             # seconds the terminal waits for a PDF


def _queue():
    global _JOBS
    if _JOBS is None:
        import queue
        _JOBS = queue.Queue()
    return _JOBS


def _window_polls():
    import time
    return time.monotonic() - _POLLED[0] < _POLL_WAIT + 15


def _fetch():
    """{url, title, show}: the PDF's bytes, or {"ok": false, "message"}. {"probe": true}: is the window there."""
    import base64
    import secrets
    import threading
    import app as e
    d = e._json_body()
    if d.get("probe"):
        return e.jsonify({"ok": True, "ready": _window_polls()})
    url = str(d.get("url") or "")
    if not url.lower().startswith(("https://", "http://")) or len(url) > 4000:
        return e.jsonify({"ok": False, "message": "That isn't a web address."}), 400
    if not _window_polls():
        return e.jsonify({"ok": False, "message": "The MedSearch window isn't ready yet."})
    jid = secrets.token_hex(8)
    slot = {"done": threading.Event(), "answer": None}
    _ANSWERS[jid] = slot
    _queue().put({"id": jid, "url": url, "title": str(d.get("title") or "")[:300], "show": bool(d.get("show"))})
    try:
        if not slot["done"].wait(_FETCH_WAIT):
            return e.jsonify({"ok": False, "message": "MedSearch's browser didn't get the PDF in time."})
    finally:
        _ANSWERS.pop(jid, None)
    answer = slot["answer"] or {}
    if answer.get("pdf"):
        try:
            data = base64.b64decode(answer["pdf"])
        except ValueError:
            data = b""
        if data.startswith(b"%PDF-"):
            return e.Response(data, mimetype="application/pdf")
    return e.jsonify({"ok": False, "shown": bool(answer.get("shown")),
                      "message": str(answer.get("message") or "No PDF came.")})


def _next_job():
    import queue
    import time
    import app as e
    _POLLED[0] = time.monotonic()
    try:
        job = _queue().get(timeout=_POLL_WAIT)
    except queue.Empty:
        return e.jsonify({})
    _POLLED[0] = time.monotonic()
    return e.jsonify(job)


def _job_done(jid):
    import app as e
    slot = _ANSWERS.get(jid)
    if slot is not None:
        slot["answer"] = e._json_body()
        slot["done"].set()
    return e.jsonify({"ok": slot is not None})
