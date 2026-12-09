"""The `medsearch` command line, run against this process's engine."""
import io
import json
import os
import sys

import pytest

import app as A
import cli
from conftest import BASE, article, sse_events


@pytest.fixture
def term(monkeypatch, tmp_path):
    """The command line with its output captured, its own engine, and its state in a fresh folder."""
    monkeypatch.setenv("MEDSEARCH_CLI_ALONE", "1")
    monkeypatch.setattr(sys, "stdout", sys.stdout)       # the engine moves them to its log
    monkeypatch.setattr(sys, "stderr", sys.stderr)
    out, err = io.StringIO(), io.StringIO()
    monkeypatch.setattr(cli, "OUT", out)
    monkeypatch.setattr(cli, "ERR", err)
    monkeypatch.setattr(cli, "LOOK", cli.Look(out))
    monkeypatch.setattr(cli, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(A, "_log_file", lambda: io.StringIO())
    monkeypatch.setattr(A, "HISTORY_FILE", tmp_path / "history.json")
    monkeypatch.setattr(A, "get_mesh", lambda q: [])
    monkeypatch.setattr(A, "save_doi_cache", lambda: None)

    def run(*argv):
        out.seek(0), out.truncate(), err.seek(0), err.truncate()
        code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()
    return run


def fake_sources(monkeypatch, results):
    def make(key):
        def run(query, max_r, y_from, y_to, **kw):
            return [dict(a) for a in results.get(key, [])][kw.get("offset", 0):][:max_r], 0
        return run
    monkeypatch.setattr(A, "SOURCES", [(k, label, make(k), strict) for k, label, _fn, strict in A.SOURCES])


PAPERS = {"pubmed": [article(title=f"Glioma paper {i}", doi=f"10.1/{i}", source="PubMed") for i in range(3)]}


def test_a_search_lists_numbered_results_and_keeps_them_for_the_next_command(term, monkeypatch, tmp_path):
    fake_sources(monkeypatch, PAPERS)
    code, out, _ = term("search", "glioma", "-s", "pubmed")
    assert code == 0
    assert "  1. Glioma paper 0" in out and "  3. Glioma paper 2" in out
    kept = json.loads((tmp_path / "cli_last.json").read_text())
    assert [a["title"] for a in kept["articles"]] == [f"Glioma paper {i}" for i in range(3)]
    if sys.platform != "win32":
        assert oct((tmp_path / "cli_last.json").stat().st_mode & 0o777) == "0o600"

    code, out, _ = term("show", "2")
    assert code == 0 and "Glioma paper 1" in out and "Glioma paper 0" not in out


def test_bare_words_are_a_search(term, monkeypatch):
    fake_sources(monkeypatch, PAPERS)
    code, out, _ = term("glioma", "-s", "pubmed")
    assert code == 0 and "Glioma paper 0" in out


def test_json_output_is_only_the_results(term, monkeypatch):
    fake_sources(monkeypatch, PAPERS)
    code, out, err = term("search", "glioma", "-s", "pubmed", "--json")
    assert code == 0
    assert [a["title"] for a in json.loads(out)] == [f"Glioma paper {i}" for i in range(3)]
    assert "PubMed…" not in err


def test_a_number_past_the_list_is_refused_plainly(term, monkeypatch):
    fake_sources(monkeypatch, PAPERS)
    term("search", "glioma", "-s", "pubmed")
    code, _, err = term("show", "9")
    assert code == 1 and "There is no result 9: the last search listed 3." in err


def test_an_unknown_database_is_named(term, monkeypatch):
    fake_sources(monkeypatch, PAPERS)
    code, _, err = term("search", "glioma", "-s", "pubmed,nonsense")
    assert code == 1 and "Unknown database: nonsense" in err


def test_more_continues_where_the_last_search_stopped(term, monkeypatch):
    many = {"pubmed": [article(title=f"Paper {i}", doi=f"10.2/{i}", source="PubMed") for i in range(5)]}
    fake_sources(monkeypatch, many)
    term("search", "glioma", "-s", "pubmed", "-n", "2")
    code, out, _ = term("more")
    assert code == 0 and "  3. Paper 2" in out and "Paper 0" not in out
    code, out, _ = term("results")
    assert [f"Paper {i}" in out for i in range(4)] == [True] * 4


def test_the_command_line_never_replaces_the_windows_results(term, monkeypatch, client, auth):
    fake_sources(monkeypatch, {"pubmed": [article(title="The window's paper", source="PubMed")]})
    client.post("/search_stream", json={"query": "w", "sources": ["pubmed"]}, headers=auth, base_url=BASE).get_data()
    fake_sources(monkeypatch, PAPERS)
    term("search", "glioma", "-s", "pubmed")
    assert [a["title"] for a in A.SESSION["articles"]] == ["The window's paper"]
    shown = client.get("/session/state", headers=auth, base_url=BASE).get_json()
    assert [a["title"] for a in shown["articles"]] == ["The window's paper"]


def test_both_searches_land_in_one_history(term, monkeypatch, client, auth):
    fake_sources(monkeypatch, PAPERS)
    client.post("/search_stream", json={"query": "from the window", "sources": ["pubmed"]},
                headers=auth, base_url=BASE).get_data()
    term("search", "from the terminal", "-s", "pubmed")
    code, out, _ = term("history")
    assert "1. from the terminal" in out and "2. from the window" in out


def test_a_history_written_by_another_copy_is_read_before_it_is_changed(term, monkeypatch, tmp_path):
    fake_sources(monkeypatch, PAPERS)
    A.SESSION["history"] = ["old"]
    A._save_history()
    (tmp_path / "history.json").write_text(json.dumps(["old", "the other copy's"]))
    os.utime(tmp_path / "history.json", ns=(1, 1))       # a different mtime, as another writer leaves
    term("search", "mine", "-s", "pubmed")
    assert json.loads((tmp_path / "history.json").read_text()) == ["old", "the other copy's", "mine"]


def test_sessions_are_capped_and_the_windows_is_never_dropped(client, auth):
    A.SESSION["query"] = "window"
    for n in range(A._SESSIONS_MOST + 3):
        client.post("/session/restore", json={"articles": [], "query": f"s{n}"},
                    headers={**auth, "X-MedSearch-Session": f"s{n}"}, base_url=BASE)
    assert len(A.SESSION._all) == A._SESSIONS_MOST
    assert A.SESSION["query"] == "window"


def test_restore_refuses_what_is_not_a_list_of_results(client, auth):
    r = client.post("/session/restore", json={"articles": "x"}, headers=auth, base_url=BASE)
    assert r.status_code == 400


def test_explain_after_a_restart_reads_the_kept_results(term, monkeypatch):
    fake_sources(monkeypatch, PAPERS)
    term("search", "glioma", "-s", "pubmed")
    A.SESSION._all.clear()
    A.SESSION._all[""] = A._new_session()
    seen = []
    monkeypatch.setattr(A, "ai_explain_stream", lambda art: (seen.append(art["title"]),
                                                             iter([A._sse({"type": "chunk", "text": "Short."}),
                                                                   A._sse({"type": "done"})]))[1])
    monkeypatch.setattr(A, "reads_full_texts", lambda: False)
    code, out, _ = term("explain", "2")
    assert code == 0 and seen == ["Glioma paper 1"] and "Short." in out and "Written by AI" in out


def test_an_ai_failure_is_shown_and_fails_the_command(term, monkeypatch):
    fake_sources(monkeypatch, PAPERS)
    term("search", "glioma", "-s", "pubmed")
    code, _, err = term("synth")
    assert code == 1 and A._not_ready_message() in err


def test_the_conversation_follows_on_until_new(term, monkeypatch):
    fake_sources(monkeypatch, PAPERS)
    term("search", "glioma", "-s", "pubmed")
    sent = []

    def chat(messages, query, articles):
        sent.append([m["content"] for m in messages])
        yield A._sse({"type": "chunk", "text": f"answer {len(sent)}"})
        yield A._sse({"type": "done"})
    monkeypatch.setattr(A, "assistant_chat_stream", chat)
    monkeypatch.setattr(A, "reads_full_texts", lambda: False)
    term("ask", "first?")
    term("ask", "second?")
    term("ask", "--new", "third?")
    assert sent == [["first?"], ["first?", "answer 1", "second?"], ["third?"]]


def test_export_writes_the_chosen_results(term, monkeypatch, tmp_path):
    fake_sources(monkeypatch, PAPERS)
    term("search", "glioma", "-s", "pubmed")
    code, out, _ = term("export", "bib", "1,3")
    assert code == 0
    text = open(out.strip()).read()
    assert "Glioma paper 0" in text and "Glioma paper 2" in text and "Glioma paper 1" not in text


def test_saved_searches_are_the_apps(term, monkeypatch):
    fake_sources(monkeypatch, PAPERS)
    term("search", "glioma", "-s", "pubmed", "--from", "2020")
    term("saved", "add", "gliomas")
    saved = A.load_saved()
    assert [(s["name"], s["query"], s["year_from"]) for s in saved] == [("gliomas", "glioma", 2020)]
    code, out, _ = term("saved", "run", "1")
    assert code == 0 and "Glioma paper 0" in out
    term("saved", "delete", "1")
    assert A.load_saved() == []


def test_settings_set_a_key_without_showing_it(term, monkeypatch):
    monkeypatch.setattr(A, "save_config", lambda cfg: None)
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: "sk-secret-1234")
    code, out, _ = term("settings", "set", "anthropic")
    assert code == 0 and A.CONFIG["anthropic_api_key"] == "sk-secret-1234"
    code, out, _ = term("settings")
    assert "sk-secret" not in out and "1234" in out


def test_sources_tick_changes_the_default(term, monkeypatch):
    monkeypatch.setattr(A, "save_config", lambda cfg: None)
    term("sources", "--tick", "cochrane,pubmed")
    assert A.CONFIG["search_sources"] == ["cochrane", "pubmed"]


@pytest.mark.parametrize("spec, want", [("1-3,7", [1, 2, 3, 7]), (["2", "5-4"], [2, 4, 5]), ("3,3", [3])])
def test_numbers(spec, want):
    assert cli.numbers(spec) == want


@pytest.mark.parametrize("proxy, want", [
    ("https://ezp.biblio.unitn.it", "https://doi-org.ezp.biblio.unitn.it/10.1/x"),
    ("https://uni.idm.oclc.org/login?url=", "https://uni.idm.oclc.org/login?url=https%3A%2F%2Fdoi.org%2F10.1%2Fx"),
    ("https://go.openathens.net/redirector/uni.edu", "https://go.openathens.net/redirector/uni.edu/doi.org/10.1/x"),
    ("", "https://doi.org/10.1/x"),
])
def test_library_links_match_the_apps(proxy, want):
    assert cli.proxied(proxy, "https://doi.org/10.1/x") == want


def test_a_line_ending_in_a_question_mark_is_asked_in_the_shell(term, monkeypatch):
    fake_sources(monkeypatch, PAPERS)
    term("search", "glioma", "-s", "pubmed")
    ran = []
    monkeypatch.setattr(cli, "run", lambda ctx, parser, words: ran.append(words))
    lines = iter(["which used 5-ALA?", "meningioma surgery", "show 2", "quit"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(lines))
    ctx = cli.Context()
    assert cli.shell(ctx, cli.build_parser()) == 0
    assert ran == [["ask", "which used 5-ALA?"], ["search", "meningioma surgery"], ["show", "2"]]


# ── The `medsearch` launcher

@pytest.mark.skipif(sys.platform == "win32", reason="a Mac's paths and file modes")
def test_the_mac_launcher_runs_this_program_and_is_removed_again(client, auth, monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(A, "_MAC_COMMAND", tmp_path / "bin" / "medsearch")
    monkeypatch.setattr(A, "_install_kind", lambda: "mac_native")
    monkeypatch.setattr(A, "_this_bundle", lambda: tmp_path / "My Apps" / "MedSearch.app")
    r = client.post("/command_line", json={"install": True}, headers=auth, base_url=BASE).get_json()
    assert r["ok"] and r["installed"] and r["current"]
    text = (tmp_path / "bin" / "medsearch").read_text()
    assert f"exec '{tmp_path}/My Apps/MedSearch.app/Contents/MacOS/MedSearch' --cli \"$@\"" in text
    assert os.access(tmp_path / "bin" / "medsearch", os.X_OK)
    r = client.post("/command_line", json={"install": False}, headers=auth, base_url=BASE).get_json()
    assert r["ok"] and not r["installed"] and not (tmp_path / "bin" / "medsearch").exists()


def test_another_programs_medsearch_is_left_alone(client, auth, monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "darwin")
    other = tmp_path / "medsearch"
    other.write_text("#!/bin/sh\necho someone else's\n")
    monkeypatch.setattr(A, "_MAC_COMMAND", other)
    r = client.post("/command_line", json={"install": True}, headers=auth, base_url=BASE).get_json()
    assert not r["ok"] and "another program's" in r["message"]
    client.post("/command_line", json={"install": False}, headers=auth, base_url=BASE)
    assert "someone else's" in other.read_text()


def test_the_windows_launcher_is_a_cmd_on_the_users_path(client, auth, monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(A, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(A, "_install_kind", lambda: "windows_app")
    monkeypatch.setattr(sys, "executable", r"C:\Program Files\MedSearch\MedSearch.exe")
    path = [r"C:\Windows"]
    monkeypatch.setattr(A, "_user_path", lambda: list(path))
    monkeypatch.setattr(A, "_set_user_path", lambda parts: path.__setitem__(slice(None), parts))
    r = client.post("/command_line", json={"install": True}, headers=auth, base_url=BASE).get_json()
    assert r["ok"] and r["installed"]
    assert path == [r"C:\Windows", str(tmp_path / "bin")]
    text = (tmp_path / "bin" / "medsearch.cmd").read_bytes().decode()
    assert '"C:\\Program Files\\MedSearch\\medsearch-cli.exe" %*\r\n' in text
    client.post("/command_line", json={"install": False}, headers=auth, base_url=BASE)
    assert path == [r"C:\Windows"] and not (tmp_path / "bin" / "medsearch.cmd").exists()


def test_the_command_line_is_not_offered_on_an_iphone(client, auth, monkeypatch):
    monkeypatch.setattr(sys, "platform", "ios")
    assert client.get("/command_line", headers=auth, base_url=BASE).get_json()["available"] is False


# ── PDFs: open copy, then the library through the app, then Sci-Hub

class FakeApp:
    def __init__(self, pdf_for=None):
        self.asked, self.pdf_for = [], pdf_for or {}

    def available(self, launch):
        return True

    def fetch(self, url, title, show=False):
        self.asked.append((url, show))
        return self.pdf_for.get(url), ""


def _one_paper(term, monkeypatch, **kw):
    fake_sources(monkeypatch, {"pubmed": [article(title="Paywalled paper", doi="10.9/x", source="PubMed", **kw)]})
    term("search", "x", "-s", "pubmed")


def _ctx_with(monkeypatch, app, library_url="https://ezp.example.edu", proxy=None):
    ctx = cli.Context()
    ctx.app = app
    monkeypatch.setattr(cli, "chosen_library", lambda ctx: {"label": "Uni", "url": library_url} if library_url else None)
    monkeypatch.setattr(cli, "_proxy_pdf", proxy or (lambda ctx, url, free=True: None))
    return ctx


def test_a_paywalled_paper_comes_through_the_library_in_the_apps_browser(term, monkeypatch):
    _one_paper(term, monkeypatch)
    app = FakeApp({"https://doi-org.ezp.example.edu/10.9/x": b"%PDF-1.7 lib"})
    ctx = _ctx_with(monkeypatch, app)
    assert cli.find_pdf(ctx, ctx.articles()[0]) == (b"%PDF-1.7 lib", "through Uni")


def test_sci_hub_comes_after_the_library(term, monkeypatch):
    _one_paper(term, monkeypatch)
    art = A.SESSION.get("articles") or cli.Context().articles()
    mirror = art[0]["scihub"][0]
    ctx = _ctx_with(monkeypatch, FakeApp(), proxy=lambda ctx, url, free=True: b"%PDF-sh" if url == mirror and not free else None)
    got = cli.find_pdf(ctx, ctx.articles()[0])
    assert got == (b"%PDF-sh", "Sci-Hub")
    assert [show for _u, show in ctx.app.asked] == [False]


def test_when_nothing_comes_the_app_shows_the_library_sign_in(term, monkeypatch):
    _one_paper(term, monkeypatch)
    ctx = _ctx_with(monkeypatch, FakeApp())
    got, why = cli.find_pdf(ctx, ctx.articles()[0], scihub=False)
    assert got is None and "sign in" in why
    assert ctx.app.asked == [("https://doi-org.ezp.example.edu/10.9/x", False),
                             ("https://doi-org.ezp.example.edu/10.9/x", True)]


def test_an_open_copy_a_site_gives_only_to_browsers_comes_through_the_app(term, monkeypatch):
    _one_paper(term, monkeypatch, access_kind="open", access_link="https://thejns.org/x.pdf")
    ctx = _ctx_with(monkeypatch, FakeApp({"https://thejns.org/x.pdf": b"%PDF-jns"}), library_url=None)
    assert cli.find_pdf(ctx, ctx.articles()[0]) == (b"%PDF-jns", "open copy, through MedSearch's browser")


def test_no_library_and_no_sci_hub_when_told(term, monkeypatch):
    _one_paper(term, monkeypatch)
    ctx = _ctx_with(monkeypatch, FakeApp())
    seen = []
    monkeypatch.setattr(cli, "_proxy_pdf", lambda ctx, url, free=True: seen.append(url))
    got, _ = cli.find_pdf(ctx, ctx.articles()[0], library=False, scihub=False)
    assert got is None and seen == [] and ctx.app.asked == []


def test_open_scihub_opens_its_page(term, monkeypatch):
    _one_paper(term, monkeypatch)
    opened = []
    monkeypatch.setattr(cli.webbrowser, "open", opened.append)
    code, out, _ = term("open", "1", "--scihub")
    assert code == 0 and opened and "sci-hub" in opened[0]


def test_the_ai_reads_the_free_pdfs_it_asks_for(term, monkeypatch):
    _one_paper(term, monkeypatch, access_kind="open", access_link="https://journal.org/x.pdf")
    monkeypatch.setattr(A, "reads_full_texts", lambda: True)
    monkeypatch.setattr(A, "free_text", lambda a, pmcid=None: None)
    monkeypatch.setattr(A, "free_pdf_link", lambda a: "https://journal.org/x.pdf")
    monkeypatch.setattr(cli, "_proxy_pdf", lambda ctx, url, free=True: b"%PDF-1.7")
    monkeypatch.setattr(cli, "pdf_text", lambda data: "Paywalled paper, doi:10.9/x\n" + "Results. " * 400)
    ctx = cli.Context()
    ctx.app = FakeApp()
    ctx.restore()
    cli.read_full_texts(ctx, {"idx": 0})
    assert A.full_text(ctx.articles()[0]).startswith("Paywalled paper")


def test_pdf_text_is_empty_for_what_is_not_a_pdf():
    assert cli.pdf_text(b"<html>nope</html>") == ""


def test_results_with_any_letters_are_kept(monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "data_dir", lambda: tmp_path)
    state = {"articles": [{"title": "Su\u2009v\u00e0 \u2014 \u03b2-amyloid \u4e2d"}]}
    cli.save_state(state)
    assert (tmp_path / "cli_last.json").read_bytes().decode("utf-8").count("\u03b2") == 1
    assert cli.load_state() == state


def test_a_search_without_language_uses_the_apps_languages(term, monkeypatch):
    fake_sources(monkeypatch, PAPERS)
    monkeypatch.setitem(A.CONFIG, "languages", ["it"])
    sent = []
    monkeypatch.setattr(cli, "run_search", lambda ctx, body, *a, **k: sent.append(body) or 0)
    term("search", "glioma", "-s", "pubmed")
    term("search", "glioma", "-s", "pubmed", "--language", "")
    assert sent[0]["languages"] == ["it"] and sent[1]["languages"] == []


def test_the_app_is_started_once_per_run_when_its_browser_never_gets_ready(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.delenv("MEDSEARCH_CLI_ALONE", raising=False)
    launched = []
    monkeypatch.setattr(cli, "_can_launch_app", lambda: True)
    monkeypatch.setattr(cli, "_launch_app", lambda: launched.append(1))
    monkeypatch.setattr(cli, "note", lambda *a: None)
    monkeypatch.setattr(cli.time, "sleep", lambda s: None)
    link = cli.AppLink()
    monkeypatch.setattr(link, "_ready", lambda: False)
    assert link.available(launch=True) is False
    assert link.available(launch=True) is False
    assert launched == [1]


def test_a_shell_with_its_own_engine_moves_to_an_app_opened_since(monkeypatch):
    ctx = cli.Context()
    ctx._engine = type("Own", (), {"shared": False})()
    ctx.restored = True
    monkeypatch.setattr(cli, "_running_app", lambda even_alone=False: None)
    ctx.follow_app()
    assert ctx._engine is not None
    monkeypatch.setattr(cli, "_running_app", lambda even_alone=False: (5000, "t"))
    ctx.follow_app()
    assert ctx._engine is None and ctx.restored is False


def test_uninstalling_asks_for_the_password_to_remove_the_command(client, auth, monkeypatch):
    asked = []
    monkeypatch.setattr(A, "_install_kind", lambda: "mac_native")
    monkeypatch.setattr(A, "_uninstall_plan", lambda kind: None)
    monkeypatch.setattr(A, "_set_open_at_login", lambda on: None)
    monkeypatch.setattr(A, "_command_remove", lambda ask=True: asked.append(ask))
    monkeypatch.setattr(A, "_uninstall_and_exit", lambda plan: None)
    assert client.post("/uninstall", headers=auth, base_url=BASE).get_json()["ok"]
    assert asked == [True]


def test_private_mode_keeps_searches_out_of_the_history_and_the_last_results(term, monkeypatch, tmp_path):
    fake_sources(monkeypatch, PAPERS)
    term("search", "mine", "-s", "pubmed")
    monkeypatch.setenv("MEDSEARCH_CLI_PRIVATE", "1")
    code, out, _ = term("search", "glioma", "-s", "pubmed")
    assert code == 0 and "Glioma paper 0" in out
    assert "glioma" not in json.loads((tmp_path / "history.json").read_text())
    assert json.loads((tmp_path / "cli_last.json").read_text())["query"] != "glioma"
    assert (tmp_path / "cli_private.json").exists()
    code, out, _ = term("show", "1")
    assert code == 0 and "Glioma paper 0" in out
