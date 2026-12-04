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
    })
