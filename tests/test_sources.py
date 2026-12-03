import json
import re
from pathlib import Path

import app as A
from conftest import BASE

ROOT = Path(__file__).resolve().parent.parent


def _checked(client, auth):
    html = client.get("/", headers=auth, base_url=BASE).get_data(as_text=True)
    return re.findall(r'class="db-item checked" data-db="([a-z]+)"', html)


def _tick(client, auth, sources):
    return client.post("/sources", json={"sources": sources}, headers=auth, base_url=BASE)


def test_a_fresh_install_starts_on_pubmed(client, auth):
    assert _checked(client, auth) == ["pubmed"]


def test_the_ticks_are_saved_and_come_back_at_the_next_start(client, auth):
    r = _tick(client, auth, ["guidelines", "cochrane", "pubmed"])
    assert r.status_code == 200 and r.json["sources"] == ["cochrane", "guidelines", "pubmed"]
    assert json.loads(A.CONFIG_FILE.read_text())["search_sources"] == \
        ["cochrane", "guidelines", "pubmed"]
    assert _checked(client, auth) == ["pubmed", "cochrane", "guidelines"]


def test_unknown_names_are_dropped(client, auth):
    r = _tick(client, auth, ["cochrane", "google", "<script>", 3])
    assert r.json["sources"] == ["cochrane"]


def test_nothing_ticked_starts_on_pubmed_rather_than_nothing(client, auth):
    _tick(client, auth, [])
    assert A.CONFIG["search_sources"] == []
    assert _checked(client, auth) == ["pubmed"]


def test_a_database_without_its_key_is_not_ticked_at_start(client, auth):
    _tick(client, auth, ["pubmed", "scopus", "wos"])
    assert _checked(client, auth) == ["pubmed"]
    A.CONFIG["scopus_api_key"] = "abcd1234"
    assert _checked(client, auth) == ["pubmed", "scopus"]


def test_a_malformed_request_is_refused(client, auth):
    r = client.post("/sources", json={"sources": "pubmed"}, headers=auth, base_url=BASE)
    assert r.status_code == 400
    assert client.post("/sources", json={"sources": ["pubmed"]}, base_url=BASE).status_code == 403


def test_only_your_own_ticks_are_saved():
    js = (ROOT / "static" / "js" / "app.js").read_text(encoding="utf-8")
    calls = [m.start() for m in re.finditer(r"\brememberSources\(\);", js)]
    assert len(calls) == 2
    for name in ("function runSearchWithSource", "function runSaved"):
        start = js.find(name)
        if start < 0:
            continue
        end = js.find("\nfunction ", start + 1)
        assert "rememberSources" not in js[start:end]


def test_the_settings_icon_is_a_gear_not_a_sun():
    html = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
    sym = re.search(r'<symbol id="i-settings".*?</symbol>', html).group(0)
    assert sym.count(" Z") == 1 and "<circle" in sym
    assert "M12 3v2.5" not in sym


def test_the_order_switch_is_two_equal_halves_that_do_not_move_when_pressed():
    """The press shrink and the bold word's width would make it wobble."""
    css = (ROOT / "static" / "css" / "app.css").read_text(encoding="utf-8")
    opt = re.search(r"\n\.sort-opt \{(.*?)\}", css, re.S).group(1)
    assert "flex: 1 1 0;" in opt
    assert "transition: all" not in opt
    assert re.search(r"\.sort-toggle \.sort-opt:active \{ transform: none; \}", css)


def test_a_button_inside_a_chips_frame_does_not_shrink_when_pressed():
    css = (ROOT / "static" / "css" / "app.css").read_text(encoding="utf-8")
    # More specific than the press rule every other button follows.
    assert re.search(r"\.sources-chip\.people-chip button:active \{ transform: none; \}", css)
