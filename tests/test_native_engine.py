"""The routes the native app adds to the engine. start() is never called: it would change HOME."""
import sys
import types
from pathlib import Path

import pytest

import app as A
import signins
from conftest import BASE

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "native" / "engine"))
import native_engine as N  # noqa: E402

# Before any request: Flask takes no routes after its first.
for _rule, _view, _methods in (("/native/start", N._start_values, ["GET"]),
                               ("/native/signin", N._signin, ["GET", "POST"]), ("/native/quit", N._quit, ["POST"]),
                               ("/native/default_source", N._default_source, ["POST"]),
                               ("/native/fetch", N._fetch, ["POST"]), ("/native/jobs", N._next_job, ["GET"]),
                               ("/native/jobs/<jid>", N._job_done, ["POST"])):
    if _rule not in {r.rule for r in A.app.url_map.iter_rules()}:
        A.app.add_url_rule(_rule, "test" + _rule, _view, methods=_methods)

LIBRARY = {"label": "Test Library", "url": "https://ezp.example.edu/login?url=", "remember_signin": True}


class _Store:
    def __init__(self, saved=None):
        self.saved, self.kept = saved, []
    def load(self, domain):
        return self.saved
    def save(self, domain, user, password, label):
        self.kept.append((domain, user, password, label))
        return True


@pytest.fixture
def store(monkeypatch):
    s = _Store(("someone", "secret"))
    monkeypatch.setattr(signins, "STORE", s)
    # keep() runs in a thread: run it now.
    monkeypatch.setattr(N.threading, "Thread",
                        lambda target, args, daemon: types.SimpleNamespace(start=lambda: target(*args, store=s)))
    A.CONFIG["institution_proxies"] = [LIBRARY]
    return s


def _get(client, auth, url, submit="1"):
    return client.get("/native/signin", query_string={"url": url, "submit": submit}, headers=auth, base_url=BASE).json


def test_a_remembered_librarys_page_is_given_its_sign_in(client, auth, store):
    r = _get(client, auth, "https://sso.example.edu/login")
    assert r["ok"] is True and "medsearchSignIn" in r["capture"]
    assert '["someone", "secret"]' in r["fill"] and '"example.edu"' in r["fill"] and r["fill"].rstrip().endswith("true);")
    # Sent once: after that the form is only filled.
    assert _get(client, auth, "https://sso.example.edu/login", submit="0")["fill"].rstrip().endswith("false);")


@pytest.mark.parametrize("url", ["http://sso.example.edu/login", "https://example.com.evil.net/login", "https://other.org/"])
def test_no_other_page_is_given_anything(client, auth, store, url):
    assert _get(client, auth, url) == {"ok": False}


def test_a_library_not_ticked_to_remember_gets_nothing(client, auth, store):
    A.CONFIG["institution_proxies"] = [dict(LIBRARY, remember_signin=False)]
    assert _get(client, auth, "https://sso.example.edu/login") == {"ok": False}


def _sent(client, auth, host, main_frame=True, protocol="https"):
    body = {"body": {"medsearchSignIn": {"u": "someone", "p": "new secret"}},
            "main_frame": main_frame, "protocol": protocol, "host": host}
    return client.post("/native/signin", json=body, headers=auth, base_url=BASE).json


def test_a_sign_in_sent_from_the_library_is_kept(client, auth, store):
    assert _sent(client, auth, "sso.example.edu") == {"ok": True}
    assert store.kept == [("example.edu", "someone", "new secret", "Test Library")]


@pytest.mark.parametrize("host, main_frame, protocol", [("evil.example.com", True, "https"),
                                                        ("sso.example.edu", False, "https"),
                                                        ("sso.example.edu", True, "http")])
def test_a_sign_in_sent_from_anywhere_else_is_not(client, auth, store, host, main_frame, protocol):
    assert _sent(client, auth, host, main_frame, protocol) == {"ok": False} and store.kept == []


def test_no_web_page_reaches_the_sign_ins(client, store):
    assert client.get("/native/signin?url=https://sso.example.edu/", base_url=BASE).status_code == 403


def test_the_menu_bar_sets_the_default_source(client, auth, monkeypatch):
    monkeypatch.setattr(A, "save_config", lambda c: None)
    r = client.post("/native/default_source", json={"source": "europepmc"}, headers=auth, base_url=BASE)
    assert r.json == {"ok": True} and A.CONFIG["default_source"] == "europepmc"
    r = client.post("/native/default_source", json={"source": "../x"}, headers=auth, base_url=BASE)
    assert r.status_code == 400 and A.CONFIG["default_source"] == "europepmc"


def test_quitting_stops_the_model_runner(client, auth, monkeypatch):
    stopped = []
    monkeypatch.setattr(A.runner, "stop", lambda: stopped.append(True))
    assert client.post("/native/quit", headers=auth, base_url=BASE).json == {"ok": True} and stopped == [True]


def test_the_native_app_says_whether_it_is_installed(client, auth, monkeypatch):
    monkeypatch.setattr(A, "_install_kind", lambda: "mac_native")
    r = client.get("/native/start", headers=auth, base_url=BASE).json
    assert r["installed"] is True and r["default_source"] == "pubmed"
    monkeypatch.setattr(A, "_install_kind", lambda: "source")
    assert client.get("/native/start", headers=auth, base_url=BASE).json["installed"] is False


def test_sign_ins_without_pyobjc_go_through_the_plain_bridge(monkeypatch):
    calls = []

    class Plain:
        def load(self, service): calls.append(("load", service)); return ("u", "p")
        def save(self, service, *rest): calls.append(("save", service)); return True
        def forget(self, service): calls.append(("forget", service)); return True

    store = signins.KeychainStore()
    monkeypatch.setenv("MEDSEARCH_KEYCHAIN", "1")
    monkeypatch.setattr(signins.sys, "platform", "darwin")
    monkeypatch.setattr(signins.KeychainStore, "_pyobjc", staticmethod(lambda: False))
    monkeypatch.setattr(signins.KeychainStore, "_plain", Plain())
    assert store.available() and store.load("example.edu") == ("u", "p")
    assert store.save("example.edu", "u", "p", "Lib") and store.forget("example.edu")
    assert [c[1] for c in calls] == ["MedSearch sign-in (example.edu)"] * 3


def test_the_command_line_runs_cli_with_its_arguments(monkeypatch, tmp_path):
    import cli
    got = []
    monkeypatch.setattr(N, "_environment", lambda data_dir: got.append(data_dir))
    monkeypatch.setattr(cli, "main", lambda argv: got.append(argv) or 3)
    assert N.command_line(str(tmp_path), ["search", "glioma"]) == 3
    assert got == [str(tmp_path), ["search", "glioma"]]


def test_the_native_app_tells_the_command_line_where_it_is(monkeypatch, tmp_path):
    monkeypatch.setattr(A, "CONFIG_DIR", tmp_path)
    N._tell_command_line(A, 51234)
    assert (tmp_path / "server_port").read_text() == "51234"
    assert (tmp_path / "server_token").read_text() == A.APP_TOKEN
    if sys.platform != "win32":
        assert oct((tmp_path / "server_token").stat().st_mode & 0o777) == "0o600"


def test_the_terminal_gets_the_pdf_the_window_fetched(client, auth):
    import base64
    import threading
    N._POLLED[0] = 0.0
    assert client.post("/native/fetch", json={"probe": True}, headers=auth, base_url=BASE).get_json()["ready"] is False

    def window():
        job = client.get("/native/jobs", headers=auth, base_url=BASE).get_json()
        client.post(f"/native/jobs/{job['id']}", json={"pdf": base64.b64encode(b"%PDF-1.7 x").decode()},
                    headers=auth, base_url=BASE)
    import time
    N._POLLED[0] = time.monotonic()
    t = threading.Thread(target=window)
    t.start()
    r = client.post("/native/fetch", json={"url": "https://doi-org.ezp.example.edu/10.1/x", "title": "T"},
                    headers=auth, base_url=BASE)
    t.join(5)
    assert r.mimetype == "application/pdf" and r.data == b"%PDF-1.7 x"


def test_the_terminal_is_told_when_the_window_is_not_there(client, auth):
    N._POLLED[0] = 0.0
    r = client.post("/native/fetch", json={"url": "https://x.org/a.pdf"}, headers=auth, base_url=BASE).get_json()
    assert r["ok"] is False and "isn't ready" in r["message"]
    r = client.post("/native/fetch", json={"url": "file:///etc/passwd"}, headers=auth, base_url=BASE)
    assert r.status_code == 400
