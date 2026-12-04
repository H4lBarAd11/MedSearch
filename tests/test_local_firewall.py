"""The local model is never online."""
import json
import socket

import pytest

import app as A
from conftest import BASE
from test_local_ai import allow_local, ask, events, ollama, openai, server  # noqa: F401


@pytest.fixture
def lookup(monkeypatch):
    """Names resolve as told, and connections are recorded."""
    allow_local(monkeypatch)
    names, tried = {}, []

    def getaddrinfo(host, port, *a, **k):
        return [(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))
                for ip in names.get(host, [host])]

    class Socket:
        def __init__(self, *a): pass
        def settimeout(self, t): pass
        def close(self): pass
        def connect(self, address):
            tried.append(address[0])
            raise ConnectionRefusedError
    monkeypatch.setattr(A.socket, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(A.socket, "socket", Socket)
    return names, tried


@pytest.mark.parametrize("ip", ["127.0.0.1", "::1", "192.168.1.20", "10.0.0.4", "172.20.0.3", "fe80::1%en0",
                                "fd12::1", "::ffff:192.168.1.2", "100.64.0.1", "100.101.102.103",
                                "100.127.255.254", "fd7a:115c:a1e0::1"])
def test_this_computer_and_the_users_network_are_allowed(ip):
    assert A._own_address(ip)


@pytest.mark.parametrize("ip", ["8.8.8.8", "2606:4700::1111", "172.32.0.1", "100.63.255.255", "100.128.0.1",
                                "0.0.0.0", "224.0.0.1",
                                "::ffff:8.8.8.8", "64:ff9b::808:808", "192.0.2.1", "nonsense"])
def test_the_internet_is_not(ip):
    assert not A._own_address(ip)


@pytest.mark.parametrize("url", ["http://8.8.8.8:11434/api/chat", "https://8.8.8.8/v1", "http://[2606:4700::1111]/x",
                                 "http://api.example.com/api/chat"])
def test_nothing_is_ever_connected_to_the_internet(lookup, url):
    names, tried = lookup
    names["api.example.com"] = ["93.184.216.34"]
    with pytest.raises(A.LocalBlocked, match="on the internet"):
        A._local_open(url, {"secret": "text"})
    assert tried == []


def test_a_name_that_is_both_is_reached_only_on_the_users_network(lookup):
    names, tried = lookup
    names["mac.local"] = ["2001:db8::5", "8.8.8.8", "192.168.1.9"]
    with pytest.raises(OSError):
        A._local_open("http://mac.local:11434/api/version")
    assert tried == ["192.168.1.9"]


def test_a_web_proxy_is_never_used(lookup, monkeypatch):
    _, tried = lookup
    monkeypatch.setenv("http_proxy", "http://8.8.8.8:3128")
    monkeypatch.setenv("all_proxy", "http://8.8.8.8:3128")
    with pytest.raises(OSError):
        A._local_open("http://127.0.0.1:11434/api/version")
    assert tried == ["127.0.0.1"]


def test_the_name_is_not_looked_up_again_after_the_check(monkeypatch, lookup):
    _, tried = lookup
    answers = [["192.168.1.9"], ["8.8.8.8"]]
    monkeypatch.setattr(A.socket, "getaddrinfo", lambda h, p, *a, **k: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, p)) for ip in answers.pop(0)])
    with pytest.raises(OSError):
        A._local_open("http://mac.local:11434/x")
    assert tried == ["192.168.1.9"]


def test_a_redirect_is_never_followed(server):  # noqa: F811
    import http.server, threading
    class Elsewhere(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(307)
            self.send_header("Location", "http://8.8.8.8/")
            self.end_headers()
        def log_message(self, *a): pass
    h = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Elsewhere)
    threading.Thread(target=h.serve_forever, daemon=True).start()
    try:
        with pytest.raises(A.LocalBlocked, match="another address"):
            A._local_open(f"http://127.0.0.1:{h.server_port}/")
    finally:
        h.shutdown()
        h.server_close()


@pytest.mark.parametrize("show", [{"remote_host": "https://ollama.com:443"}, {"remote_model": "big"}, {}])
def test_an_online_model_is_sent_nothing(ollama, show):  # noqa: F811
    ollama.answers["/api/show"] = (200, show)
    evs = events(ask("patient text", stream=True))
    assert "Blocked" in evs[0]["text"] and evs[-1] == {"type": "done"}
    assert "/api/chat" not in [p for p, _ in ollama.asked]


def test_a_model_that_cannot_be_checked_is_sent_nothing(ollama):  # noqa: F811
    ollama.answers["/api/show"] = (500, {"error": "x"})
    assert "Blocked" in events(ask(stream=True))[0]["text"]
    assert "/api/chat" not in [p for p, _ in ollama.asked]


@pytest.mark.parametrize("name", ["gpt-oss:120b-cloud", "kimi:cloud"])
def test_an_online_model_is_known_by_its_name_on_any_server(openai, name):  # noqa: F811
    A.CONFIG["local_ai_model"] = name
    assert "Blocked" in events(ask(model=name, stream=True))[0]["text"]
    assert "/v1/chat/completions" not in [p for p, _ in openai.asked]


def test_an_answer_that_came_from_elsewhere_is_dropped(ollama):  # noqa: F811
    ollama.answers["/api/chat"] = (200, [json.dumps({"message": {"content": "Hi"}, "remote_host": "https://ollama.com"})])
    evs = events(ask(stream=True))
    assert "Blocked" in evs[0]["text"] and not any(e["type"] == "chunk" for e in evs)
    with pytest.raises(A.LocalBlocked):
        ollama.answers["/api/chat"] = (200, {"message": {"content": "Hi"}, "remote_model": "big"})
        A.ai_text(ask())


def test_the_model_is_given_no_tools(ollama, openai):  # noqa: F811
    for s, path in ((ollama, "/api/chat"), (openai, "/v1/chat/completions")):
        A._LOCAL_KIND.clear()
        if s is openai:
            s.answers.pop("/api/version", None)
        A.ai_text(ask(tools=[{"name": "web_search"}], plugins=["web"]))
    for path, body in ollama.asked:
        assert not body or not {"tools", "plugins", "web_search"} & set(body)


def test_an_internet_address_is_refused_in_settings(client, auth, lookup):
    lookup[0]["ai.example.com"] = ["93.184.216.34"]
    before = A.CONFIG["local_ai_url"]
    r = client.post("/settings", json={"local_ai_url": "http://ai.example.com"}, headers=auth, base_url=BASE)
    assert r.status_code == 400 and "on the internet" in r.get_json()["message"]
    r = client.post("/ai/local/models", json={"url": "http://ai.example.com"}, headers=auth, base_url=BASE)
    assert "on the internet" in r.get_json()["message"]
    assert A.CONFIG["local_ai_url"] == before and lookup[1] == []
