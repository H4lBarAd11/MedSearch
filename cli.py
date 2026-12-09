# Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
"""MedSearch in a terminal: one command at a time, or a shell when run with none."""
import argparse
import base64
import contextlib
import getpass
import io
import json
import os
import queue
import re
import shlex
import shutil
import subprocess
import sys
import textwrap
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

# Kept before the engine is imported: an installed engine sends print() to its log.
OUT, ERR = sys.stdout, sys.stderr
SESSION_NAME = "command-line"
STREAM_TIMEOUT = 300          # seconds; the engine sends a keep-alive every 10
SECRET_SETTINGS = {
    "anthropic": "anthropic_api_key", "openrouter": "openrouter_api_key", "ncbi": "pubmed_api_key",
    "scopus": "scopus_api_key", "wos": "wos_api_key", "ieee": "ieee_api_key", "core": "core_api_key",
    "scopus-token": "scopus_insttoken", "semanticscholar": "semantic_scholar_api_key",
    "googlebooks": "google_books_api_key", "openalex": "openalex_api_key", "zotero": "zotero_api_key",
}
PLAIN_SETTINGS = {
    "email": "unpaywall_email", "provider": "ai_provider", "local-url": "local_ai_url",
    "local-model": "local_ai_model", "local-runs": "local_ai_runs", "builtin-model": "local_builtin_model",
    "openrouter-main": "openrouter_model_main", "openrouter-fast": "openrouter_model_fast",
    "cap": "ai_monthly_cap", "cap-on": "ai_cap_on",
}
# Ported from native/Sources/Library.swift: the address is the user's to fill in.
BUILT_IN_LIBRARIES = [
    {"id": "unitn", "label": "UniTN", "url": "https://ezp.biblio.unitn.it"},
    {"id": "asuit", "label": "ASUIT", "url": ""},
    {"id": "fbk", "label": "FBK", "url": ""},
]


class Failed(Exception):
    """Shown to the user as it is, without a traceback."""


def data_dir():
    return Path.home() / ".medsearch"


def private():
    """MEDSEARCH_CLI_PRIVATE=1: searches stay out of the history, results in a file of their own."""
    return os.environ.get("MEDSEARCH_CLI_PRIVATE") == "1"


def state_file():
    return data_dir() / ("cli_private.json" if private() else "cli_last.json")


# ── Output ───────────────────────────────────────────────────────────────────

class Look:
    def __init__(self, stream):
        self.on = stream.isatty() and not os.environ.get("NO_COLOR") and _ansi_ok()

    def _c(self, code, text):
        return f"\033[{code}m{text}\033[0m" if self.on and text else text

    def bold(self, t): return self._c("1", t)
    def dim(self, t): return self._c("2", t)
    def red(self, t): return self._c("1;31", t)
    def green(self, t): return self._c("32", t)
    def caramel(self, t): return self._c("33", t)


def _ansi_ok():
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        k = ctypes.windll.kernel32
        handle, mode = k.GetStdHandle(-11), ctypes.c_uint32()
        return bool(k.GetConsoleMode(handle, ctypes.byref(mode)) and k.SetConsoleMode(handle, mode.value | 4))
    except Exception:
        return False


LOOK = Look(OUT)


def say(text=""):
    OUT.write(text + "\n")
    OUT.flush()


def note(text):
    """Progress and problems: stderr, so `--json` and pipes get only results."""
    ERR.write(text + "\n")
    ERR.flush()


def width():
    return max(50, min(shutil.get_terminal_size((100, 24)).columns, 120))


def wrap(text, indent="    "):
    return textwrap.fill(" ".join(str(text).split()), width(), initial_indent=indent,
                         subsequent_indent=indent)


def dump_json(obj):
    json.dump(obj, OUT, ensure_ascii=False, indent=2, default=str)
    OUT.write("\n")
    OUT.flush()


# ── The engine: the running app's, or one started here ─────────────────────

def _running_app(even_alone=False):
    # Private searches run on an engine of their own: an open app might keep them in its history.
    if (os.environ.get("MEDSEARCH_CLI_ALONE") == "1" or private()) and not even_alone:
        return None
    try:
        port = int((data_dir() / "server_port").read_text().strip())
        token = (data_dir() / "server_token").read_text().strip()
    except (OSError, ValueError):
        return None
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=1.5) as r:
            if json.loads(r.read().decode()).get("app") != "medsearch":
                return None
    except Exception:
        return None
    return port, token


class Engine:
    """The window's routes, called by the same names, in this session's own results."""

    def __init__(self):
        found = _running_app()
        self.port, self.token = found if found else (None, None)
        self.client = None
        if found and not self._knows_sessions():
            self.port = None
        if self.port is None:
            self._start_here()

    def _knows_sessions(self):
        """An open MedSearch older than this command line has no session of its own for it."""
        try:
            return isinstance(self.get("/session/state"), dict)
        except Failed:
            return False

    @property
    def shared(self):
        return self.port is not None

    def _start_here(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            import app as engine
        # Its threads print too; the log keeps them out of the results.
        sys.stdout = sys.stderr = engine._log_file()
        self.engine = engine
        self.token = engine.APP_TOKEN
        self.client = engine.app.test_client()

    def _headers(self, extra=None):
        h = {"X-MedSearch-Token": self.token, "X-MedSearch-Session": SESSION_NAME}
        h.update(extra or {})
        return h

    def call(self, method, path, body=None, raw=None, ctype=None):
        """JSON back, or bytes when the answer is not JSON."""
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        headers = self._headers({"Content-Type": ctype or "application/json"} if data is not None else None)
        if self.client is not None:
            r = self.client.open(path, method=method, data=data, headers=headers, base_url="http://127.0.0.1")
            status, kind, payload = r.status_code, r.mimetype, r.get_data()
        else:
            req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data,
                                         method=method, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    status, kind, payload = r.status, r.headers.get_content_type(), r.read()
            except urllib.error.HTTPError as e:
                status, kind, payload = e.code, e.headers.get_content_type(), e.read()
            except (urllib.error.URLError, OSError) as e:
                raise Failed(f"MedSearch stopped answering: {e}")
        if kind == "application/json":
            out = json.loads(payload or b"null")
            if status == 403 and isinstance(out, dict) and out.get("error") == "forbidden":
                raise Failed("The running MedSearch refused this terminal. Quit MedSearch and try again.")
            return out
        if status >= 400:
            raise Failed(f"MedSearch answered {status}.")
        return payload

    def get(self, path):
        return self.call("GET", path)

    def post(self, path, body=None):
        return self.call("POST", path, body if body is not None else {})

    def stream(self, path, body=None):
        """The route's events, one dict at a time, as they come."""
        method = "POST" if body is not None else "GET"
        data = json.dumps(body).encode() if body is not None else None
        headers = self._headers({"Content-Type": "application/json"} if data else None)
        if self.client is not None:
            r = self.client.open(path, method=method, data=data, headers=headers,
                                 base_url="http://127.0.0.1", buffered=False)
            chunks, close = r.response, r.close
        else:
            req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data,
                                         method=method, headers=headers)
            try:
                r = urllib.request.urlopen(req, timeout=STREAM_TIMEOUT)
            except (urllib.error.URLError, OSError) as e:
                raise Failed(f"MedSearch stopped answering: {e}")
            chunks, close = iter(lambda: r.read1(65536), b""), r.close
        buf = ""
        try:
            for chunk in chunks:
                buf += chunk.decode("utf-8", "replace") if isinstance(chunk, bytes) else chunk
                while "\n\n" in buf:
                    block, buf = buf.split("\n\n", 1)
                    for line in block.splitlines():
                        if line.startswith("data:"):
                            try:
                                yield json.loads(line[5:])
                            except ValueError:
                                pass
        finally:
            close()


# ── The macOS 26 app's own browser: library sign-ins, robot checks ─────────

class AppLink:
    """Asks the open MedSearch app to fetch a PDF in its hidden browser, starting it if allowed."""

    def __init__(self):
        self.port = self.token = None
        self.checked = False
        self.launch_failed = False

    def _post(self, path, body, timeout):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=json.dumps(body).encode(),
                                     method="POST", headers={"Content-Type": "application/json",
                                                             "X-MedSearch-Token": self.token})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.headers.get_content_type(), r.read()
        except urllib.error.HTTPError as e:
            return e.headers.get_content_type(), e.read()

    def _ready(self):
        found = _running_app(even_alone=True)
        if not found:
            return False
        self.port, self.token = found
        try:
            kind, body = self._post("/native/fetch", {"probe": True}, 5)
            return kind == "application/json" and json.loads(body).get("ready") is True
        except (OSError, ValueError):
            return False

    def available(self, launch):
        """Only the app for macOS 26 has the browser; an older one, or Windows, opens pages instead."""
        if sys.platform != "darwin" or os.environ.get("MEDSEARCH_CLI_ALONE") == "1":
            return False
        if self.port and self.checked:
            return True
        if self._ready():
            self.checked = True
            return True
        # Once per run: a browser that never got ready would cost half a minute for every PDF.
        if not launch or self.launch_failed or not _can_launch_app():
            return False
        note(LOOK.dim("  starting MedSearch in the background…"))
        _launch_app()
        for _ in range(40):
            time.sleep(0.75)
            if self._ready():
                self.checked = True
                return True
        self.launch_failed = True
        return False

    def fetch(self, url, title, show=False):
        """(PDF bytes or None, message)."""
        try:
            kind, body = self._post("/native/fetch", {"url": url, "title": title, "show": show}, 150)
        except OSError as e:
            return None, f"MedSearch didn't answer: {e}"
        if kind == "application/pdf" and body.startswith(b"%PDF-"):
            return body, ""
        try:
            return None, json.loads(body).get("message") or ""
        except ValueError:
            return None, ""


def _can_launch_app():
    # The installed app for macOS 26, or a copy run from source; not a trial, nor the earlier web-page app.
    return bool(os.environ.get("MEDSEARCH_BUNDLE")) or not getattr(sys, "frozen", False) and \
        os.environ.get("MEDSEARCH_KEYCHAIN") != "0"


def _launch_app():
    bundle = os.environ.get("MEDSEARCH_BUNDLE")
    where = [bundle] if bundle else ["-b", "com.halbarad.medsearch"]
    subprocess.run(["open", "-g", *where, "--args", "--background"], stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, check=False)


def pdf_text(data):
    """A PDF's words, for the AI to read; "" if it holds none."""
    try:
        import logging
        from pypdf import PdfReader
        logging.getLogger("pypdf").setLevel(logging.ERROR)
        reader = PdfReader(io.BytesIO(data))
        return "\n".join((page.extract_text() or "") for page in reader.pages[:150])
    except Exception:
        return ""


# ── What the last search left, kept between runs ───────────────────────────

def load_state():
    try:
        s = json.loads(state_file().read_text(encoding="utf-8"))
        return s if isinstance(s, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(state):
    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    tmp = state_file().with_suffix(".json.tmp")
    tmp.unlink(missing_ok=True)
    # Never the system's encoding: Windows' cp1252 can't hold every abstract.
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, default=str)
    os.replace(tmp, state_file())


class Context:
    def __init__(self):
        self._engine = None
        self.state = load_state()
        self.restored = False
        self.app = AppLink()

    @property
    def engine(self):
        if self._engine is None:
            self._engine = Engine()
        return self._engine

    def follow_app(self):
        """Move to a MedSearch opened since: two engines would each save their own settings over the other's."""
        e = self._engine
        if e is not None and not e.shared and _running_app():
            self._engine = None
            self.restored = False

    def articles(self):
        return self.state.get("articles") or []

    def restore(self):
        """The engine's session gets the last results back once per run."""
        if self.restored or not self.articles():
            self.restored = True
            return
        self.engine.post("/session/restore", {k: self.state.get(k) for k in
                                               ("articles", "query", "last_synthesis", "search_key", "offsets")})
        self.restored = True

    def keep(self, **extra):
        st = self.engine.get("/session/state")
        self.state.update({k: st.get(k) for k in ("articles", "query", "last_synthesis", "search_key", "offsets")})
        self.state.update(extra)
        save_state(self.state)
        self.restored = True

    def pick(self, numbers):
        """1-based numbers as the list shows them, to the engine's 0-based places."""
        arts = self.articles()
        if not arts:
            raise Failed("No results yet. Search first: medsearch search \"your words\"")
        out = []
        for n in numbers:
            if not 1 <= n <= len(arts):
                raise Failed(f"There is no result {n}: the last search listed {len(arts)}.")
            out.append(n - 1)
        return out


def numbers(spec):
    """"1-3,7 9" → [1, 2, 3, 7, 9]."""
    out = []
    for part in re.split(r"[,\s]+", " ".join(spec) if isinstance(spec, list) else str(spec)):
        if not part:
            continue
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        if not m:
            raise Failed(f"\"{part}\" isn't a result number or a range like 2-5.")
        a, b = int(m[1]), int(m[2] or m[1])
        out.extend(range(min(a, b), max(a, b) + 1))
    return list(dict.fromkeys(out))


# ── Results ──────────────────────────────────────────────────────────────────

def access_line(a):
    if a.get("access_kind") == "open" and a.get("access_link"):
        return LOOK.green("free full text ") + a["access_link"]
    if a.get("doi"):
        return LOOK.dim("publisher ") + f"https://doi.org/{a['doi']}"
    if a.get("access_link"):
        return a["access_link"]
    if a.get("pmid"):
        return LOOK.dim("PubMed ") + f"https://pubmed.ncbi.nlm.nih.gov/{a['pmid']}/"
    return LOOK.dim("no link")


def show_article(n, a, abstract=False):
    flag = ""
    if a.get("retraction"):
        flag = "  " + LOOK.red("RETRACTED" if a["retraction"] == "retracted" else a["retraction"].upper())
    head = f"{n:>3}. "
    say(textwrap.fill(head + LOOK.bold(a.get("title") or "No title") + flag, width() + (8 if LOOK.on else 0),
                      subsequent_indent=" " * len(head)))
    quartile = str(a.get("quartile") or "")
    meta = [a.get("authors"), " ".join(x for x in (a.get("journal"), str(a.get("year") or "")) if x),
            ", ".join(a.get("pub_types") or []), quartile if re.fullmatch(r"Q\d", quartile) else None,
            a.get("source")]
    say(LOOK.dim(wrap(" · ".join(m for m in meta if m), "     ")))
    ids = " ".join(x for x in (f"doi:{a['doi']}" if a.get("doi") else "", f"pmid:{a['pmid']}" if a.get("pmid") else "") if x)
    say("     " + "   ".join(x for x in (ids, access_line(a)) if x))
    if a.get("oneliner"):
        say(LOOK.caramel("     AI  ") + textwrap.fill(a["oneliner"], width() - 9, subsequent_indent=" " * 9))
    if abstract and a.get("abstract"):
        say(wrap(a["abstract"], "     "))
    say()


def show_list(arts, abstract=False, start=0):
    for i, a in enumerate(arts[start:], start + 1):
        show_article(i, a, abstract)


AI_NOTE = "Written by AI: it can be wrong or leave things out. Check it against the papers. Not medical advice."


def show_ai(events, title):
    """Streams an AI answer; returns its text."""
    text, failed = "", None
    say(LOOK.bold(title))
    for ev in events:
        t = ev.get("type")
        if t == "chunk":
            text += ev["text"]
            OUT.write(ev["text"])
            OUT.flush()
        elif t == "basis":
            if ev.get("full"):
                note(LOOK.dim("(read the full text" + ("" if ev.get("whole", True) else ", in part") + ")"))
            elif "read" in ev and ev["read"]:
                note(LOOK.dim("(read the full texts of " + ", ".join(map(str, ev["read"])) + ")"))
        elif t == "error":
            failed = ev.get("text") or "The AI failed."
        elif t == "done":
            break
    if text:
        say("\n")
        say(LOOK.dim(AI_NOTE))
    if failed:
        raise Failed(failed)
    return text


# ── Commands ─────────────────────────────────────────────────────────────────

def search_body(a, sources):
    body = {"query": " ".join(a.query).strip(), "sources": sources, "max_results": a.n,
            "year_from": a.y_from, "year_to": a.y_to, "strict": not a.loose, "sort": a.sort}
    if a.author:
        body["author"] = a.author
    if a.institution:
        body["institution"] = a.institution
    if a.language is not None:
        body["languages"] = [x for x in re.split(r"[,\s]+", a.language) if x]
    return body


def run_search(ctx, body, as_json=False, abstracts=False, more=False):
    e = ctx.engine
    if private():
        body = dict(body, history=False)
    if more:
        ctx.restore()
        body = dict(body, load_more=True)
    else:
        ctx.restored = True
    before = len(ctx.articles()) if more else 0
    arts, problems, notes, count = [], [], [], None
    try:
        for ev in e.stream("/search_stream", body):
            t = ev.get("type")
            if t == "source_start" and not as_json:
                note(LOOK.dim(f"  {ev['source']}…"))
            elif t == "article":
                arts.append(ev["article"])
            elif t == "source_error":
                problems.append(f"{ev['source']}: {ev['text']}")
            elif t == "source_done" and ev.get("note"):
                notes.append(f"{ev['source']}: {ev['note']}")
            elif t in ("doi_missing", "error"):
                problems.append(ev["text"])
            elif t == "done":
                count = ev.get("count")
    except KeyboardInterrupt:
        note("Stopped.")
    if count is None and problems and not arts:
        raise Failed("\n".join(problems))
    ctx.keep(params=body if not more else ctx.state.get("params"), chat=[] if not more else ctx.state.get("chat", []))
    found = ctx.articles()
    if as_json:
        dump_json(found[before:])
    else:
        if not found[before:]:
            say("Nothing found." + ("" if more else " Fewer words, --loose, or other databases may find more."))
        show_list(found, abstracts, before)
        if found:
            say(LOOK.dim(f"{len(found)} results for {ctx.state.get('query') or body.get('query')}. "
                         "Next: show N, open N, pdf N, cites N, explain N, synth, ask \"…\", export, more"))
    for p in problems:
        note(LOOK.red("! ") + p)
    for n_ in notes:
        note(LOOK.dim("· " + n_))
    return 0 if count is not None else 1


def sources_for(ctx, given):
    if not given:
        return [s["key"] for s in ctx.engine.get("/sources/list")["sources"] if s["ticked"]]
    wanted = [x.strip().lower() for x in re.split(r"[,\s]+", given) if x.strip()]
    if "all" in wanted:
        return ["all"]
    known = {s["key"] for s in ctx.engine.get("/sources/list")["sources"]}
    unknown = [w for w in wanted if w not in known]
    if unknown:
        raise Failed(f"Unknown database: {', '.join(unknown)}. See: medsearch sources")
    return wanted


def cmd_search(ctx, a):
    if not a.query and not a.author and not a.institution:
        raise Failed("Search for what? medsearch search \"glioblastoma temozolomide\"")
    body = search_body(a, sources_for(ctx, a.sources))
    if a.language is None:
        body["languages"] = ctx.engine.get("/sources/list").get("languages") or []
    return run_search(ctx, body, a.json, a.abstracts)


def cmd_more(ctx, a):
    body = ctx.state.get("params")
    if not body or not ctx.articles():
        raise Failed("There is no search to find more of.")
    return run_search(ctx, body, a.json, a.abstracts, more=True)


def cmd_results(ctx, a):
    arts = ctx.articles()
    if a.json:
        dump_json(arts)
    elif not arts:
        say("No results yet.")
    else:
        say(LOOK.dim(f"Results for {ctx.state.get('query')}"))
        show_list(arts, a.abstracts)
    return 0


def cmd_show(ctx, a):
    picked = ctx.pick(numbers(a.numbers))
    arts = ctx.articles()
    if a.json:
        dump_json([arts[i] for i in picked])
        return 0
    for i in picked:
        art = arts[i]
        show_article(i + 1, art, abstract=False)
        if art.get("book"):
            b = art["book"]
            say(wrap(LOOK.dim("Book: ") + ", ".join(str(x) for x in (b.get("title"), b.get("publisher"),
                                                                    b.get("place")) if x), "     "))
            if b.get("isbn"):
                say("     ISBN " + ", ".join(b["isbn"]))
        if art.get("scihub"):
            say("     " + LOOK.dim("Sci-Hub ") + art["scihub"][0])
        if art.get("abstract"):
            for para in str(art["abstract"]).split("\n"):
                if para.strip():
                    say(wrap(para, "     "))
            say()
        else:
            say("     " + LOOK.dim("No abstract.") + "\n")
    return 0


def library_list(ctx):
    s = ctx.engine.get("/settings")
    saved = s.get("institution_proxies") or []
    libs = []
    for base in BUILT_IN_LIBRARIES:
        mine = next((x for x in saved if isinstance(x, dict) and x.get("id") == base["id"]), None)
        libs.append(dict(base, url=mine["url"]) if mine and isinstance(mine.get("url"), str) else dict(base))
    libs += [{"label": x.get("label") or "Institution", "url": x.get("url") or ""}
             for x in saved if isinstance(x, dict) and not x.get("id")]
    return libs, s.get("active_proxy", 0)


def proxied(proxy, link):
    """Ported from Library.proxied in native/Sources/Library.swift."""
    p = (proxy or "").strip()
    if not p:
        return link
    if p.endswith("=") or "?url=" in p.lower():
        return p + urllib.parse.quote(link, safe="")
    bare = re.sub(r"^https?://", "", p, flags=re.I)
    parts = urllib.parse.urlsplit(link)
    if "/" not in bare and "?" not in bare and parts.hostname:
        host = parts.hostname.replace("-", "--").replace(".", "-") + "." + bare
        netloc = host + (f":{parts.port}" if parts.port else "")
        return urllib.parse.urlunsplit(parts._replace(netloc=netloc))
    rest = re.sub(r"^https?://", "", link)
    return p.rstrip("/") + "/" + rest


def cmd_open(ctx, a):
    arts = ctx.articles()
    for i in ctx.pick(numbers(a.numbers)):
        art = arts[i]
        link = art.get("access_link") if art.get("access_kind") == "open" else None
        link = link or (f"https://doi.org/{art['doi']}" if art.get("doi") else art.get("access_link"))
        if not link and art.get("pmid"):
            link = f"https://pubmed.ncbi.nlm.nih.gov/{art['pmid']}/"
        if not link:
            note(f"{i + 1}: no link to open.")
            continue
        if a.scihub:
            if not art.get("scihub"):
                note(f"{i + 1}: no DOI, so no Sci-Hub link.")
                continue
            link = art["scihub"][0]
        elif a.library:
            libs, active = library_list(ctx)
            if not (0 <= active < len(libs)) or not libs[active]["url"]:
                raise Failed("No library is chosen, or it has no proxy address. See: medsearch library")
            link = proxied(libs[active]["url"], link)
        say(link)
        if not a.print:
            webbrowser.open(link)
    return 0


def _proxy_pdf(ctx, url, free=True):
    got = ctx.engine.call("GET", f"/pdf_proxy?{'free=1&' if free else ''}url=" + urllib.parse.quote(url, safe=""))
    return got if isinstance(got, bytes) and got.startswith(b"%PDF-") else None


def chosen_library(ctx):
    libs, active = library_list(ctx)
    return libs[active] if 0 <= active < len(libs) and libs[active]["url"].strip() else None


def find_pdf(ctx, art, library=True, scihub=True, launch=True):
    """(bytes, where it came from), trying what the window tries, in its order; (None, why) if nothing came."""
    title = art.get("title") or ""
    link = art.get("access_link") if art.get("access_kind") == "open" else None
    if link:
        got = _proxy_pdf(ctx, link)
        if got:
            return got, "open copy"
        # Many sites give their PDF only to a browser.
        if ctx.app.available(launch):
            got, _ = ctx.app.fetch(link, title)
            if got:
                return got, "open copy, through MedSearch's browser"
    lib = chosen_library(ctx) if library else None
    target = f"https://doi.org/{art['doi']}" if art.get("doi") else art.get("access_link")
    tried_library = False
    if lib and target and ctx.app.available(launch):
        tried_library = True
        note(LOOK.dim(f"  through {lib['label']}…"))
        got, _ = ctx.app.fetch(proxied(lib["url"], target), title)
        if got:
            return got, f"through {lib['label']}"
    if scihub:
        for mirror in art.get("scihub") or []:
            got = _proxy_pdf(ctx, mirror, free=False)
            if got:
                return got, "Sci-Hub"
    if tried_library:
        # The sign-in the app remembers wasn't enough: the user gives it once, in the window.
        ctx.app.fetch(proxied(lib["url"], target), title, show=True)
        return None, (f"{lib['label']} wants you to sign in: do it in the MedSearch window that opened, "
                      "then run this again.")
    if lib and target and sys.platform == "darwin":
        return None, "no PDF came. Through your library in the browser: medsearch open N --library"
    return None, "no PDF came. In the browser: medsearch open N" + (" --library" if lib else "")


def cmd_pdf(ctx, a):
    ctx.restore()
    arts = ctx.articles()
    status = 0
    for i in ctx.pick(numbers(a.numbers)):
        art = arts[i]
        got, where = find_pdf(ctx, art, library=not a.no_library, scihub=not a.no_scihub)
        if not got:
            note(f"{i + 1}: " + where.replace("open N", f"open {i + 1}"))
            status = 1
            continue
        name = re.sub(r"[^\w\- ]+", "", (art.get("title") or "article"))[:80].strip() or "article"
        saved = ctx.engine.call("POST", "/save_pdf?name=" + urllib.parse.quote(name + ".pdf"), raw=got,
                                ctype="application/pdf")
        if isinstance(saved, dict) and saved.get("name"):
            say(f"{i + 1}: saved {saved['folder']}/{saved['name']}  " + LOOK.dim(f"({where})"))
        else:
            note(f"{i + 1}: " + (saved.get("error") if isinstance(saved, dict) else "not saved."))
            status = 1
    return status


def read_full_texts(ctx, body):
    """What the window does before an answer: the free PDFs the engine asks for, read and handed back."""
    wanted = ctx.engine.post("/fulltext/wanted", body).get("pdfs") or []
    arts = ctx.articles()
    use_app = ctx.app.available(launch=False)

    def one(w):
        i, url = w.get("idx"), w.get("url")
        if not isinstance(i, int) or not 0 <= i < len(arts) or not url:
            return
        data = _proxy_pdf(ctx, url)
        if data is None and use_app:
            data, _ = ctx.app.fetch(url, arts[i].get("title") or "")
        text = pdf_text(data) if data else ""
        if len(text) > 2000:
            ctx.engine.post("/fulltext", {"article": arts[i], "text": text, "kind": "pdf",
                                          "title": arts[i].get("title") or "", "url": url})
    if wanted:
        note(LOOK.dim(f"  reading {len(wanted)} full text{'s' if len(wanted) > 1 else ''}…"))
        todo = queue.Queue()
        for w in wanted:
            todo.put(w)

        def worker():
            while True:
                try:
                    w = todo.get_nowait()
                except queue.Empty:
                    return
                with contextlib.suppress(Exception):
                    one(w)
        # Daemons: a pool's threads are joined at exit, so a slow site would hold the prompt after the answer.
        workers = [threading.Thread(target=worker, daemon=True) for _ in range(min(4, len(wanted)))]
        for t in workers:
            t.start()
        end = time.monotonic() + 45
        for t in workers:
            t.join(max(0, end - time.monotonic()))


def cmd_cites(ctx, a):
    ctx.restore()
    (i,) = ctx.pick([a.number])
    note(LOOK.dim("  asking OpenCitations, PubMed, Scopus and OpenAlex…"))
    g = ctx.engine.get(f"/citations/{i}")
    if a.json:
        dump_json(g)
        return 0
    if g.get("error"):
        raise Failed(g.get("message") or g["error"])
    say(LOOK.bold(g.get("source_title") or "") + LOOK.dim(f" ({g.get('source_year')})"))

    def block(title, items, total):
        say(f"\n{LOOK.bold(title)} {LOOK.dim(f'({total} in all)' if total else '')}")
        if not items:
            say(LOOK.dim("    none found" if not total else "    none could be looked up"))
        for it in items[:a.most]:
            year = f" ({it['year']})" if it.get("year") else ""
            say(textwrap.fill(f"  • {it.get('title') or it.get('doi')}{year}", width(), subsequent_indent="    "))
            if it.get("doi"):
                say(LOOK.dim(f"    doi:{it['doi']}"))
        if len(items) > a.most:
            say(LOOK.dim(f"    … {len(items) - a.most} more here (--most N, or --json)"))
    block("References", g.get("references") or [], g.get("ref_total"))
    block("Cited by", g.get("citations") or [], g.get("cit_total"))
    for s in g.get("cit_sources") or []:
        if s.get("status") == "failed":
            note(LOOK.red("! ") + f"{s['label']}: {s.get('error') or 'failed'}")
    return 0


def cmd_explain(ctx, a):
    ctx.restore()
    (i,) = ctx.pick([a.number])
    read_full_texts(ctx, {"idx": i})
    show_ai(ctx.engine.stream(f"/explain/{i}"), f"{i + 1}. {ctx.articles()[i].get('title')}")
    return 0


def cmd_synth(ctx, a):
    ctx.restore()
    if not ctx.articles():
        raise Failed("No results to summarise. Search first.")
    text = show_ai(ctx.engine.stream("/synthesis"), f"Synthesis: {ctx.state.get('query')}")
    if text:
        ctx.keep()
    return 0


def cmd_ask(ctx, a):
    question = " ".join(a.question).strip()
    if not question:
        raise Failed("Ask what? medsearch ask \"which trials used 5-ALA?\"")
    ctx.restore()
    chat = [] if a.new else list(ctx.state.get("chat") or [])
    chat.append({"role": "user", "content": question})
    if ctx.articles():
        read_full_texts(ctx, {"question": question})
    answer = show_ai(ctx.engine.stream("/assistant/chat", {"messages": chat[-6:]}), "Assistant")
    if answer:
        chat.append({"role": "assistant", "content": answer})
        ctx.state["chat"] = chat[-12:]
        save_state(ctx.state)
    return 0


def cmd_export(ctx, a):
    ctx.restore()
    body = {"format": a.format}
    if a.numbers:
        body["indices"] = ctx.pick(numbers(a.numbers))
    elif not ctx.articles():
        raise Failed("No results to export. Search first.")
    r = ctx.engine.post("/export", body)
    if r.get("error"):
        raise Failed(r["error"])
    if r.get("need_folder"):
        raise Failed("Choose an exports folder in the MedSearch window first.")
    for p in r.get("paths") or []:
        say(p)
    return 0


def cmd_zotero(ctx, a):
    ctx.restore()
    body = {"indices": ctx.pick(numbers(a.numbers))} if a.numbers else {}
    r = ctx.engine.post("/export/zotero", body)
    (say if r.get("ok") else note)(r.get("message") or ("Sent to Zotero." if r.get("ok") else "Zotero failed."))
    return 0 if r.get("ok") else 1


def cmd_history(ctx, a):
    e = ctx.engine
    if a.action == "clear":
        e.post("/history/clear")
        say("History cleared.")
        return 0
    if a.action == "delete":
        r = e.post("/history/delete", {"query": " ".join(a.words)})
        say("Deleted." if r.get("ok") else "Not found.")
        return 0
    items = list(reversed(e.get("/history")))
    if a.json:
        dump_json(items)
    for n, q in enumerate(items, 1):
        if not a.json:
            say(f"{n:>3}. {q}")
    if not items and not a.json:
        say("No searches yet.")
    return 0


def cmd_again(ctx, a):
    items = list(reversed(ctx.engine.get("/history")))
    if not 1 <= a.number <= len(items):
        raise Failed(f"There is no history entry {a.number}.")
    body = dict(ctx.state.get("params") or {"sources": sources_for(ctx, None), "max_results": 10})
    body["query"] = items[a.number - 1]
    body.pop("author", None), body.pop("institution", None)
    return run_search(ctx, body, a.json, a.abstracts)


def _saved_entry(items, which):
    for n, s in enumerate(items, 1):
        if str(n) == which or s.get("id") == which:
            return s
    raise Failed(f"There is no saved search {which}. See: medsearch saved")


def cmd_saved(ctx, a):
    e = ctx.engine
    items = e.get("/saved")
    if a.action == "add":
        body = dict(ctx.state.get("params") or {})
        if not body:
            raise Failed("Search first, then save that search.")
        body["name"] = " ".join(a.words).strip()
        e.post("/saved", body)
        say("Saved.")
        return 0
    if a.action == "delete":
        s = _saved_entry(items, " ".join(a.words))
        e.call("DELETE", f"/saved/{urllib.parse.quote(s['id'])}")
        say(f"Deleted {s.get('name')}.")
        return 0
    if a.action == "clear":
        e.post("/saved/clear")
        say("Saved searches cleared.")
        return 0
    if a.action == "run":
        s = _saved_entry(items, " ".join(a.words))
        body = {k: s.get(k) for k in ("query", "sources", "year_from", "year_to", "max_results",
                                      "strict", "sort", "author", "institution")}
        return run_search(ctx, body, a.json, a.abstracts)
    if a.json:
        dump_json(items)
        return 0
    if not items:
        say("No saved searches. Save the last one: medsearch saved add \"name\"")
    for n, s in enumerate(items, 1):
        extra = ", ".join(x for x in (",".join(s.get("sources") or []),
                                      f"{s.get('year_from') or ''}–{s.get('year_to') or ''}"
                                      if s.get("year_from") or s.get("year_to") else "") if x)
        say(f"{n:>3}. {LOOK.bold(s.get('name') or '')}  {s.get('query') or ''}  {LOOK.dim(extra)}")
    return 0


def cmd_sources(ctx, a):
    e = ctx.engine
    if a.tick is not None:
        keys = sources_for(ctx, a.tick)
        if keys == ["all"]:
            keys = [s["key"] for s in e.get("/sources/list")["sources"]]
        e.post("/sources", {"sources": keys})
    info = e.get("/sources/list")
    if a.json:
        dump_json(info)
        return 0
    for s in info["sources"]:
        tick = LOOK.green("✓") if s["ticked"] else " "
        key = "" if not s["needs_key"] else (LOOK.dim("key saved") if s["has_key"] else LOOK.caramel(f"needs a {s['needs_key']} key"))
        say(f"  {tick} {s['key']:<16} {s['label']:<22} {key}")
    say(LOOK.dim("\n✓ = searched when no --sources is given. Change: medsearch sources --tick pubmed,cochrane"))
    return 0


def cmd_settings(ctx, a):
    e = ctx.engine
    if a.action == "set":
        name = a.name or ""
        if name in SECRET_SETTINGS:
            value = a.value if a.value is not None else getpass.getpass(f"{name} key (hidden): ")
            body = {SECRET_SETTINGS[name]: value.strip()} if value.strip() else {"clear": [SECRET_SETTINGS[name]]}
        elif name in PLAIN_SETTINGS:
            if a.value is None:
                raise Failed(f"Give a value: medsearch settings set {name} VALUE")
            value = a.value
            if name == "cap-on":
                value = value.lower() in ("1", "on", "yes", "true")
            body = {PLAIN_SETTINGS[name]: value}
        else:
            raise Failed("Settings that can be set: " + ", ".join(list(SECRET_SETTINGS) + list(PLAIN_SETTINGS)))
        r = e.post("/settings", body)
        if not r.get("ok"):
            raise Failed(r.get("message") or "Not saved.")
        say("Saved." + (f" {r['warning']}" if r.get("warning") else ""))
        return 0
    if a.action == "clear":
        if a.name not in SECRET_SETTINGS:
            raise Failed("Keys that can be cleared: " + ", ".join(SECRET_SETTINGS))
        e.post("/settings", {"clear": [SECRET_SETTINGS[a.name]]})
        say("Cleared.")
        return 0
    s = e.get("/settings")
    if a.json:
        dump_json(s)
        return 0
    say(LOOK.bold("Keys") + LOOK.dim("  (set: medsearch settings set NAME; asks for it hidden)"))
    for short, k in SECRET_SETTINGS.items():
        say(f"  {short:<16} {s.get(k) or LOOK.dim('—')}")
    say(LOOK.bold("\nOther"))
    for short, k in PLAIN_SETTINGS.items():
        v = s.get(k)
        say(f"  {short:<16} {LOOK.dim('—') if v in (None, '') else v}")
    say(f"  {'ai':<16} {'on' if s.get('ai_enabled') else 'off'}{'' if s.get('has_ai_key') else LOOK.dim('  (not set up)')}")
    return 0


def cmd_library(ctx, a):
    libs, active = library_list(ctx)
    if a.use is not None:
        if a.use == 0:
            ctx.engine.post("/proxy/active", {"index": -1})
            say("No library.")
            return 0
        if not 1 <= a.use <= len(libs):
            raise Failed(f"There is no library {a.use}.")
        ctx.engine.post("/proxy/active", {"index": a.use - 1})
        active = a.use - 1
    for n, lib in enumerate(libs, 1):
        mark = LOOK.green("●") if n - 1 == active else " "
        say(f"  {mark} {n}. {lib['label']:<14} {lib['url'] or LOOK.dim('no address: add it in Settings')}")
    say(LOOK.dim("\nopen N --library goes through the chosen one. Choose: medsearch library --use N (0 = none)"))
    return 0


def cmd_ai(ctx, a):
    e = ctx.engine
    if a.action in ("on", "off"):
        e.post("/ai/toggle", {"enabled": a.action == "on"})
        say(f"AI {a.action}.")
        return 0
    if a.action == "usage":
        u = e.get("/usage")
        if a.json:
            dump_json(u)
            return 0
        cap = f" of {u['cap']:.2f} cap" if u.get("cap_on") and u.get("cap") else ""
        say(f"{u['month']}: ${u['cost']:.2f}{cap}, {u['calls']} calls" + (LOOK.red("  over the cap") if u.get("over_cap") else ""))
        return 0
    if a.action in ("download", "stop", "delete"):
        if not a.model:
            raise Failed(f"Which model? medsearch ai {a.action} MODEL-ID (ids: medsearch ai models)")
        r = e.post(f"/ai/builtin/{a.action}", {"id": a.model})
        if not r.get("ok"):
            raise Failed(r.get("message") or "Didn't work.")
        if a.action == "download" and not a.no_wait:
            return _wait_download(e, a.model)
        say("Done." if a.action != "download" else "Downloading; see: medsearch ai models")
        return 0
    st = e.get("/ai/builtin")
    s = e.get("/settings")
    if a.json:
        dump_json({"builtin": st, "provider": s.get("ai_provider"), "enabled": s.get("ai_enabled")})
        return 0
    say(f"AI is {'on' if s.get('ai_enabled') else 'off'}, provider {s.get('ai_provider')}"
        + ("" if s.get("has_ai_key") else LOOK.caramel("  (not set up)")))
    say(LOOK.bold("\nBuilt-in models") + LOOK.dim(f"  (this computer: {st.get('ram_gb')} GB)"))
    for m in st.get("models") or []:
        state = "downloaded" if m["downloaded"] else ""
        d = m.get("download")
        if d and d.get("state") in ("downloading", "checking"):
            state = f"{d['state']} {100 * (d.get('done') or 0) // max(1, d.get('total') or 1)}%"
        run = LOOK.green(" running") if st.get("running") == m["id"] else ""
        rec = LOOK.dim(" recommended") if st.get("recommended") == m["id"] else ""
        say(f"  {m['id']:<12} {m['name']:<12} {m['size'] / 1e9:4.1f} GB  needs {m['ram']} GB  {state}{run}{rec}")
    return 0


def _wait_download(e, model):
    import time
    try:
        while True:
            st = e.get("/ai/builtin")
            m = next((x for x in st["models"] if x["id"] == model), None)
            d = (m or {}).get("download") or {}
            if m and m["downloaded"]:
                ERR.write("\n")
                say("Downloaded.")
                return 0
            if d.get("state") in ("failed", "stopped") or d.get("error"):
                ERR.write("\n")
                raise Failed(d.get("error") or "The download stopped.")
            pct = 100 * (d.get("done") or 0) / max(1, d.get("total") or 1)
            ERR.write(f"\r  {d.get('state', 'starting')} {pct:5.1f}%")
            ERR.flush()
            time.sleep(1)
    except KeyboardInterrupt:
        ERR.write("\n")
        if e.shared:
            say("Still downloading in the MedSearch app.")
            return 0
        e.post("/ai/builtin/stop", {"id": model})
        say("Stopped: a download needs this command running, or the MedSearch app open.")
        return 1


def cmd_version(ctx, a):
    info = ctx.engine.get("/sources/list")
    say(f"MedSearch {info.get('version')}" + LOOK.dim("  (using the open MedSearch app)" if ctx.engine.shared else ""))
    if a.check:
        u = ctx.engine.get("/update/check")
        if not u.get("ok"):
            raise Failed("GitHub didn't answer, so updates couldn't be checked.")
        say(f"MedSearch {u['remote']} is out: update it from the app." if u.get("update_available")
            else "Up to date.")
    return 0


# ── Parser ───────────────────────────────────────────────────────────────────

class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Failed(f"{message}\nSee: {self.prog} --help")


def search_options(p, query=True):
    if query:
        p.add_argument("query", nargs="*", help="words, PubMed syntax, or DOIs")
        p.add_argument("-s", "--sources", help="databases, e.g. pubmed,cochrane,europepmc or all "
                                               "(default: the ones ticked; see `sources`)")
        p.add_argument("-n", type=int, default=10, help="results per database (1-100, default 10)")
        p.add_argument("--from", dest="y_from", type=int, metavar="YEAR")
        p.add_argument("--to", dest="y_to", type=int, metavar="YEAR")
        p.add_argument("--sort", choices=("relevance", "date"), default="relevance")
        p.add_argument("--loose", action="store_true", help="match the words anywhere, not only title and abstract")
        p.add_argument("--author", help="by this person")
        p.add_argument("--institution", help="from this institution")
        p.add_argument("--language", help="e.g. en,it (default: the app's; '' for any)")
    p.add_argument("-a", "--abstracts", action="store_true", help="print the abstracts too")
    p.add_argument("--json", action="store_true", help="machine-readable output")


def build_parser():
    p = Parser(prog="medsearch", description="MedSearch from the terminal. Run it with no command for a shell.",
               formatter_class=argparse.RawDescriptionHelpFormatter, epilog=textwrap.dedent("""\
               examples:
                 medsearch search "glioblastoma temozolomide" -s pubmed,cochrane --from 2020
                 medsearch show 3        medsearch pdf 1-3       medsearch cites 2
                 medsearch synth         medsearch ask "which trials used 5-ALA?"
                 medsearch export bib 1,4-6
               """))
    sub = p.add_subparsers(dest="cmd", metavar="COMMAND", parser_class=Parser)

    def add(name, fn, help_, aliases=()):
        sp = sub.add_parser(name, help=help_, aliases=list(aliases), description=help_)
        sp.set_defaults(fn=fn)
        return sp

    search_options(add("search", cmd_search, "search the databases", ("s",)))
    search_options(add("more", cmd_more, "find more results for the last search"), query=False)
    search_options(add("results", cmd_results, "list the last results again", ("ls",)), query=False)
    sp = add("show", cmd_show, "a result in full, with its abstract")
    sp.add_argument("numbers", nargs="+")
    sp.add_argument("--json", action="store_true")
    sp = add("open", cmd_open, "open results in the browser")
    sp.add_argument("numbers", nargs="+")
    sp.add_argument("--library", action="store_true", help="through the chosen library's proxy")
    sp.add_argument("--scihub", action="store_true", help="its Sci-Hub page")
    sp.add_argument("--print", action="store_true", help="only print the link")
    sp = add("pdf", cmd_pdf, "save PDFs in Downloads: an open copy, else through your library, else Sci-Hub")
    sp.add_argument("numbers", nargs="+")
    sp.add_argument("--no-library", action="store_true", help="don't go through the library")
    sp.add_argument("--no-scihub", action="store_true", help="don't try Sci-Hub")
    sp = add("cites", cmd_cites, "what a result cites, and what cites it")
    sp.add_argument("number", type=int)
    sp.add_argument("--most", type=int, default=15, help="how many of each to list (default 15)")
    sp.add_argument("--json", action="store_true")
    sp = add("explain", cmd_explain, "AI: explain one result")
    sp.add_argument("number", type=int)
    add("synth", cmd_synth, "AI: a synthesis of the results", ("synthesis",))
    sp = add("ask", cmd_ask, "AI: ask about the results (follows on from the last question)")
    sp.add_argument("question", nargs="*")
    sp.add_argument("--new", action="store_true", help="start a new conversation")
    sp = add("export", cmd_export, "write md, bib, ris (or all) to the exports folder")
    sp.add_argument("format", nargs="?", choices=("md", "bib", "ris", "all"), default="md")
    sp.add_argument("numbers", nargs="*", help="which results (default: all)")
    sp = add("zotero", cmd_zotero, "send results to Zotero")
    sp.add_argument("numbers", nargs="*", help="which results (default: all)")
    sp = add("history", cmd_history, "past searches: list, delete WORDS, clear")
    sp.add_argument("action", nargs="?", choices=("list", "delete", "clear"), default="list")
    sp.add_argument("words", nargs="*")
    sp.add_argument("--json", action="store_true")
    sp = add("again", cmd_again, "run history entry N again")
    sp.add_argument("number", type=int)
    search_options(sp, query=False)
    sp = add("saved", cmd_saved, "saved searches: list, add NAME, run N, delete N, clear")
    sp.add_argument("action", nargs="?", choices=("list", "add", "run", "delete", "clear"), default="list")
    sp.add_argument("words", nargs="*")
    search_options(sp, query=False)
    sp = add("sources", cmd_sources, "the databases, and which are searched by default")
    sp.add_argument("--tick", metavar="KEYS", help="search these by default, e.g. pubmed,cochrane")
    sp.add_argument("--json", action="store_true")
    sp = add("settings", cmd_settings, "show, set NAME [VALUE], or clear NAME")
    sp.add_argument("action", nargs="?", choices=("show", "set", "clear"), default="show")
    sp.add_argument("name", nargs="?")
    sp.add_argument("value", nargs="?")
    sp.add_argument("--json", action="store_true")
    sp = add("library", cmd_library, "your libraries, and which one `open --library` uses")
    sp.add_argument("--use", type=int, metavar="N")
    sp = add("ai", cmd_ai, "AI: status, on, off, usage, models, download/stop/delete MODEL")
    sp.add_argument("action", nargs="?", choices=("status", "on", "off", "usage", "models",
                                                   "download", "stop", "delete"), default="status")
    sp.add_argument("model", nargs="?")
    sp.add_argument("--no-wait", action="store_true", help="download in the background")
    sp.add_argument("--json", action="store_true")
    sp = add("version", cmd_version, "MedSearch's version")
    sp.add_argument("--check", action="store_true", help="also look for an update")
    return p


# ── The shell ────────────────────────────────────────────────────────────────

SHELL_HELP = """Type words to search. Commands work as on the command line, without `medsearch`:
  show 3   open 2 --library   pdf 1-3   cites 4   more   results
  synth    explain 2   ask which used 5-ALA?   export bib 1-5   zotero
  history  again 2   saved   saved add name   sources   settings   ai   library
  search --from 2020 -s cochrane glioma      (to use search options)
  help COMMAND   for its options;   quit   or Ctrl-D to leave"""


def shell(ctx, parser):
    try:
        import readline  # noqa: F401  line editing and ↑ for past lines, where Python has it
    except ImportError:
        pass
    commands = set(parser._subparsers._group_actions[0].choices)
    say(LOOK.bold("MedSearch") + LOOK.dim("  type words to search, `help` for commands, `quit` to leave"))
    if ctx.articles():
        say(LOOK.dim(f"Last results ({len(ctx.articles())}) are still here for: {ctx.state.get('query')}"))
    while True:
        try:
            line = input(LOOK.caramel("medsearch› ") if LOOK.on else "medsearch> ").strip()
        except EOFError:
            say()
            return 0
        except KeyboardInterrupt:
            say()
            continue
        if not line:
            continue
        if line in ("quit", "exit", "q"):
            return 0
        if line in ("help", "?"):
            say(SHELL_HELP)
            continue
        if line.startswith("help "):
            line = line[5:].strip() + " --help"
        try:
            words = shlex.split(line)
        except ValueError:
            words = line.split()
        if words[0] not in commands and not words[0].startswith("-"):
            # A question mark ends a question: ask; anything else is searched.
            words = ["ask", line] if line.endswith("?") and ctx.articles() else ["search", line]
        ctx.follow_app()
        run(ctx, parser, words)


def run(ctx, parser, argv):
    try:
        a = parser.parse_args(argv)
    except SystemExit as e:           # --help, inside the shell
        return int(e.code or 0)
    except Failed as e:
        note(str(e))
        return 2
    try:
        return a.fn(ctx, a) or 0
    except Failed as e:
        note(LOOK.red("! ") + str(e))
        return 1
    except KeyboardInterrupt:
        note("Stopped.")
        return 130


def _readable_output():
    """Piped, UTF-8 for the program reading it; Windows would use an old code page."""
    for stream in (OUT, ERR):
        try:
            stream.reconfigure(errors="replace", **({} if stream.isatty() else {"encoding": "utf-8"}))
        except Exception:
            pass


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    _readable_output()
    parser = build_parser()
    ctx = Context()
    try:
        if not argv:
            if not sys.stdin.isatty():
                return run(ctx, parser, ["search"] + sys.stdin.read().split())
            return shell(ctx, parser)
        if argv[0] not in parser._subparsers._group_actions[0].choices and not argv[0].startswith("-"):
            argv = ["search"] + argv
        return run(ctx, parser, argv)
    except Failed as e:
        note(LOOK.red("! ") + str(e))
        return 1
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    sys.exit(main())
