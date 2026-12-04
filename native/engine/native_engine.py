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


def start(data_dir):
    """Start the engine; returns "port token". A trial's `data_dir` keeps its settings apart and its keys out."""
    if data_dir:
        os.makedirs(data_dir, exist_ok=True)
        os.environ["HOME"] = data_dir
        os.environ["MEDSEARCH_KEYCHAIN"] = "0"
    elif sys.platform == "darwin":
        # Updates and uninstall act on this bundle; a trial never reaches them.
        os.environ["MEDSEARCH_BUNDLE"] = str(Path(__file__).resolve().parents[3])
    import certifi
    os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    import app as engine
    engine.runner.stop_leftover()
    engine.app.add_url_rule("/native/start", "native_start", _start_values)
    engine.app.add_url_rule("/native/signin", "native_signin", _signin, methods=["GET", "POST"])
    engine.app.add_url_rule("/native/quit", "native_quit", _quit, methods=["POST"])
    engine.app.add_url_rule("/native/default_source", "native_default_source", _default_source, methods=["POST"])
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
    return f"{_server.server_port} {engine.APP_TOKEN}"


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
        "history": e.SESSION["history"][-10:],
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
