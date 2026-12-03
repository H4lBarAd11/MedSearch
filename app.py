#!/usr/bin/env python3
#
# Copyright 2026 Riccardo Nevoso
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""
MedSearch — Flask backend + native desktop window.
Author: Riccardo Nevoso

Searches several medical/scientific literature sources in parallel and serves a
native desktop UI (via pywebview). Results and AI text stream live via
Server-Sent Events (SSE).
"""

import sys, os, json, re, time, threading, urllib.parse, urllib.request
import urllib.error, xml.etree.ElementTree as ET
import concurrent.futures, hashlib, hmac, html, random, secrets, ssl, subprocess
import plistlib, queue, shlex, shutil, tempfile, unicodedata
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape as escape_xml
from flask import Flask, render_template, request, Response, jsonify, stream_with_context

LOG_LIMIT = 1_000_000          # bytes; past this the log is set aside as medsearch.log.1

def _data_dir() -> Path:
    """~/.medsearch: the settings, the history, the log. On iOS the app's own
    Library/Application Support: the root of an app's container is read-only
    on a device, though the simulator lets the app write there, which hid it:
    his phone showed the welcome dialog at every launch (19 Oct) because
    config.json was never written. Exports and saved PDFs go to Documents
    there, which the Files app shows (UIFileSharingEnabled, ios/pyproject.toml)."""
    if sys.platform == "ios":
        return Path.home() / "Library" / "Application Support" / "MedSearch"
    return Path.home() / ".medsearch"


def _documents_dir(name: str) -> Path:
    """~/<name> on the desktop; on iOS the app's Documents folder."""
    if sys.platform == "ios":
        return Path.home() / "Documents"
    return Path.home() / name


def _log_file():
    """~/.medsearch/medsearch.log, for the messages of a MedSearch that has no
    console to show them (his choice, 30 Sep: the first Windows walk crashed with
    nothing to read). Added to, not replaced: a second launch handing over to a
    running MedSearch must not wipe that one's log. Past LOG_LIMIT it is set
    aside once, so it never grows without end."""
    folder = _data_dir()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "medsearch.log"
        if path.exists() and path.stat().st_size > LOG_LIMIT:
            try:
                path.replace(folder / "medsearch.log.1")
            except OSError:
                pass                       # in use by a running copy: next time
        return open(path, "a", encoding="utf-8", errors="replace", buffering=1)
    except OSError:
        return open(os.devnull, "w", encoding="utf-8", errors="replace")

def _safe_console():
    """What MedSearch prints must never stop it, and must end up somewhere it
    can be read.

    On Windows its output can go to a console whose code page has no emoji or
    arrows (cp1252), and one print of the start message then ended MedSearch
    before its server was up (seen in the first Windows build, 30 Sep): a
    character the console cannot show becomes ?. A windowed Windows app starts
    with no output at all, and pywebview fills that gap with a null file in the
    same code page, so the gap is filled here first: pywebview only fills a gap
    it finds.

    The installed app (and any MedSearch with no console) writes to the log
    file instead. The web server's line per request is left out of it, since
    an address can carry a search's words; its warnings and errors stay."""
    installed = getattr(sys, "frozen", False)
    log = None
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if stream is None or installed:
            log = log or _log_file()
            setattr(sys, name, log)
            continue
        try:
            stream.reconfigure(errors="replace")
        except Exception:
            pass
    if log is not None:
        import faulthandler
        import logging
        logging.getLogger("werkzeug").setLevel(logging.WARNING)
        print(f"\n── MedSearch starting, {datetime.now():%Y-%m-%d %H:%M:%S} ──", file=log)
        # A crash below Python (the .NET under pywebview on Windows) leaves no
        # traceback of its own: this writes where each thread was (seen 30 Sep:
        # a close crashed the first Windows walk with nothing in the log).
        try:
            faulthandler.enable(file=log, all_threads=True)
        except Exception:
            pass

_safe_console()

import article_windows
import secrets_store
import signins

# ── resolve paths so app.py works as a script AND as the installers' build ───
# PyInstaller puts the bundled data files (templates/, VERSION) in the folder
# it exposes as sys._MEIPASS; run from source they sit next to this file.
# RESOURCE_DIR points at whichever holds them.
if getattr(sys, "frozen", False):
    RESOURCE_DIR = Path(sys._MEIPASS)
    APP_DIR_PATH = Path(sys.executable).parent.resolve()
else:
    RESOURCE_DIR = Path(__file__).parent.resolve()
    APP_DIR_PATH = RESOURCE_DIR

BASE_DIR = RESOURCE_DIR
sys.path.insert(0, str(BASE_DIR))

app = Flask(__name__, template_folder=str(BASE_DIR / "templates"),
            static_folder=str(BASE_DIR / "static"))

# ── Request token ────────────────────────────────────────────────────────────
# The server listens on 127.0.0.1, which every web page open in the user's
# ordinary browser can also reach. Without a check, any site could POST to
# /update/apply or spend the user's Anthropic credits through /synthesis. A
# random per-launch token is rendered into our own page (other origins can't
# read it) and must accompany every request except the page itself. The token
# is also written to ~/.medsearch/server_token (0600), so that a second launch
# can find this copy and hand it its request instead of starting another.
APP_TOKEN = secrets.token_urlsafe(24)

# The installed MedSearch.app, when macOS started MedSearch as that app: it
# names it in __CFBundleIdentifier. Open at login then goes THROUGH the app, so
# MedSearch keeps its own name and icon.
APP_ID = "com.halbarad.medsearch"

def _app_bundle_id():
    return APP_ID if os.environ.get("__CFBundleIdentifier", "") == APP_ID else ""
_OPEN_PATHS = ("/", "/ping")

# ══════════════════════════════════════════════════════════════════════════════
#  CONFIG
# ══════════════════════════════════════════════════════════════════════════════

CONFIG_DIR  = _data_dir()
CONFIG_FILE = CONFIG_DIR / "config.json"

DEFAULTS = {
    "anthropic_api_key": "",
    "openrouter_api_key": "",
    # Which service the AI features talk to: "anthropic", "openrouter" or
    # "local" (a model server of the user's own: Ollama, LM Studio...).
    # The choice is the user's; it is never swapped behind their back.
    "ai_provider":      "anthropic",
    # The models asked for under OpenRouter. The defaults are the same two
    # Claude models the app uses directly, named the way OpenRouter names
    # them ("vendor/model"); any model on OpenRouter can be put here.
    "openrouter_model_main": "anthropic/claude-sonnet-5",
    "openrouter_model_fast": "anthropic/claude-haiku-4.5",
    # The local model: where its server answers, and which model to ask for.
    # No model chosen means the local AI is not set up yet.
    "local_ai_url":     "http://localhost:11434",
    "local_ai_model":   "",
    "pubmed_api_key":    "",
    "scopus_api_key":    "",
    "scopus_insttoken":  "",
    "wos_api_key":       "",
    "ieee_api_key":      "",
    "semantic_scholar_api_key": "",
    "google_books_api_key": "",
    # Optional: OpenAlex and CORE answer without a key, a key allows more.
    "openalex_api_key":  "",
    "core_api_key":      "",
    "unpaywall_email":   "",
    # User preference: whether AI features are active (independent of key).
    # Lets users who don't want AI turn it off even with a key present.
    "ai_enabled":        True,
    # Optional institutional proxy (EZProxy / OpenAthens). Paywalled-but-
    # subscribed papers can be opened through the user's library login.
    # institution_proxies: list of {"label","url"} (+ "openurl", the catalogue
    # address for books); active_proxy: index into it.
    "institution_proxies": [],
    "active_proxy":     0,
    # The languages searches are narrowed to (two-letter codes, English first),
    # set under Options; none means any language.
    "languages": [],
    # Library resources: the ready-made ones ticked in Settings (ids from
    # LIBRARY_RESOURCES) and the user's own, {"name", "url"} with {q} in it.
    "library_resources": {"on": [], "own": []},
    # Selected national guideline body (country code, e.g. "it"). Used by the
    # "National guidelines" button to open the right authority's search.
    "guideline_country": "",
    # Light, dark or the system's (Settings › Appearance).
    "appearance": "system",
    # Default source for the menu bar's quick search. One of the source keys
    # ("pubmed", "guidelines", "scopus", ...) or "all". Set from that menu.
    "default_source": "pubmed",
    # The databases ticked in the top bar's Databases panel, which MedSearch
    # starts with. Only the user's own ticks change it (POST /sources).
    "search_sources": ["pubmed"],
    # The update offer put off with "Later": {"version", "day"}. That version is
    # offered again from the next day, or when asked for in Settings.
    "update_later": None,
    # A monthly ceiling in USD for what the AI features may spend, and
    # whether it applies. With the limit on, spending stops at the amount —
    # at $0 before the first call (20 Oct: he set 0 and still got summaries,
    # because 0 then meant "no limit"). A config from before the switch has
    # no ai_cap_on, and keeps its old reading: an amount above 0 is a limit,
    # 0 is none. The hard limit belongs in the Anthropic console; this one
    # is here so the spending is visible and stops before it surprises anyone.
    "ai_monthly_cap": 0.0,
    "ai_cap_on": None,
    # Mirror priority order. sci-hub.se was DNS-blocked in Jan 2026, so the
    # currently-active mirrors come first. We pass the full list to the UI so
    # users can fall through to a backup if a mirror is unreachable.
    "scihub_mirrors":    ["https://sci-hub.ru", "https://sci-hub.st", "https://sci-hub.ee"],
}

# The settings that are secrets. They live in the macOS Keychain when it is
# available (secrets_store.py); the config file then holds everything else.
# unpaywall_email is deliberately not one: it is an address, shown in full in
# Settings, and it is what identifies the caller to Unpaywall.
SECRET_KEYS = ("anthropic_api_key", "openrouter_api_key", "pubmed_api_key",
               "scopus_api_key", "scopus_insttoken", "wos_api_key", "ieee_api_key",
               "semantic_scholar_api_key", "openalex_api_key", "core_api_key",
               "google_books_api_key", "zotero_api_key")


# THE LIBRARY SETUP TRAVELS WITH THE KEYS (his ask, 20 Oct: the phone showed
# only UniTN because ASUIT's and FBK's proxy addresses lived in the Mac's
# config file). Where the keys go to iCloud Keychain (secrets_store.syncs():
# the iPhone app, and a Mac build signed by the same team), the libraries and
# the library resources go beside them as ONE item, "library_setup", a JSON
# with the moment it was saved. Each device keeps that moment in its config
# file (library_setup_saved). Settled when the page is served and when
# settings are saved:
#   - the first time a device meets the item, the two are MERGED (each
#     library and resource either has), never one thrown away for the other;
#   - after that the newer wins, the item's coming down, this device's going up;
#   - a Keychain that does not answer changes nothing.
# What stays each device's own: which library is active, "Remember sign-in"
# and the saved sign-ins themselves (a pull never deletes one), the history,
# and the ticked databases. (The checks it runs the data through are defined
# later in this file, so the settling waits for the first page.)
LIBRARY_SETUP_ITEM = "library_setup"
_PREDEFINED_LIBRARIES = ("unitn", "asuit", "fbk")    # the page's first three, in order
_LIBRARY_SETUP = {"sent": None,     # the JSON last written up this run, to skip a repeat
                  "known": None}    # the setup as last settled, to know a change
_LIBRARY_LOCK = threading.RLock()


def _library_key(p):
    return str(p.get("id") or (p.get("url") or "").strip().lower() or (p.get("label") or "").lower())


def _library_setup_of(cfg):
    libs = [{k: v for k, v in p.items() if k != "remember_signin"}
            for p in (cfg.get("institution_proxies") or []) if isinstance(p, dict)]
    res = cfg.get("library_resources")
    return {"institution_proxies": libs,
            "library_resources": res if isinstance(res, dict) else {"on": [], "own": []}}


def _library_setup_json(cfg):
    return json.dumps(_library_setup_of(cfg), sort_keys=True)


def _library_setup_payload(cfg):
    return json.dumps({"saved": cfg.get("library_setup_saved") or 0, **_library_setup_of(cfg)},
                      sort_keys=True)


def _lenient(clean, items):
    """Each entry checked on its own: one this version cannot read is left
    out, not the whole setup with it."""
    out = []
    for item in items if isinstance(items, list) else []:
        try:
            out += clean([item])
        except ValueError:
            pass
    return out


def _read_library_setup():
    """(known, stamp, setup). known is False when the Keychain refused to
    answer; setup is None when there is no item, or none this can read."""
    raw, known = secrets_store.read(LIBRARY_SETUP_ITEM)
    if not known:
        return False, 0, None
    try:
        data = json.loads(raw) if raw else None
        if not isinstance(data, dict):
            return True, 0, None
        res = data.get("library_resources") if isinstance(data.get("library_resources"), dict) else {}
        own = []
        for r in res.get("own") or []:
            try:
                own += _clean_library_resources({"on": [], "own": [r]})["own"]
            except ValueError:
                pass
        setup = {"institution_proxies": _lenient(_clean_libraries, data.get("institution_proxies")),
                 "library_resources": {"on": _clean_library_resources({"on": res.get("on") or [], "own": []})["on"],
                                       "own": own}}
        return True, float(data.get("saved") or 0), setup
    except Exception:
        return True, 0, None


def _write_library_setup(cfg):
    """The setup up to the Keychain, stamped; True when it is there."""
    payload = _library_setup_payload(cfg)
    if payload == _LIBRARY_SETUP["sent"]:
        return True
    if secrets_store.set(LIBRARY_SETUP_ITEM, payload):
        _LIBRARY_SETUP["sent"] = payload
        return True
    return False


def _page_order(libs):
    """The keys in the order the page lists the libraries (app.js
    buildInstitutions): the three predefined, then the others as saved."""
    return list(_PREDEFINED_LIBRARIES) + [_library_key(p) for p in libs
                                          if p.get("id") not in _PREDEFINED_LIBRARIES]


def _apply_library_setup(cfg, libs, resources):
    """Put a setup in this device's config, keeping what is the device's
    own: "Remember sign-in" on a library still there at the same address,
    and the active library (by which library it is, not by its place)."""
    before = [p for p in (cfg.get("institution_proxies") or []) if isinstance(p, dict)]
    remembered = {_library_key(p): signins.domain_of(p.get("url") or "")
                  for p in before if p.get("remember_signin") is True}
    kept = []
    for p in libs:
        q = dict(p)
        if remembered.get(_library_key(q)) == signins.domain_of(q.get("url") or ""):
            q["remember_signin"] = True
        kept.append(q)
    try:
        active = int(cfg.get("active_proxy", 0))
    except Exception:
        active = 0
    order_before = _page_order(before)
    if 0 <= active < len(order_before):
        order_after = _page_order(kept)
        key = order_before[active]
        cfg["active_proxy"] = order_after.index(key) if key in order_after else -1
    cfg["institution_proxies"] = kept
    cfg["library_resources"] = resources


def _merge_library_setups(mine, theirs):
    """The first meeting of two devices: everything either has. A library
    both have keeps this device's entry, with the other's address if this
    one has none."""
    libs, index = [], {}
    for p in mine["institution_proxies"]:
        index[_library_key(p)] = len(libs)
        libs.append(dict(p))
    for p in theirs["institution_proxies"]:
        k = _library_key(p)
        if k in index:
            here = libs[index[k]]
            if not (here.get("url") or "").strip() and (p.get("url") or "").strip():
                here["url"] = p["url"]
            if not here.get("openurl") and p.get("openurl"):
                here["openurl"] = p["openurl"]
        else:
            index[k] = len(libs)
            libs.append(dict(p))
    a, b = mine["library_resources"], theirs["library_resources"]
    on = list(a.get("on") or []) + [i for i in b.get("on") or [] if i not in (a.get("on") or [])]
    urls = {r.get("url") for r in a.get("own") or []}
    own = list(a.get("own") or []) + [r for r in b.get("own") or [] if r.get("url") not in urls]
    return libs, {"on": on, "own": own}


def _sync_library_setup(cfg):
    """Settle the library setup between this device's file and the Keychain
    item. Says whether cfg changed (so the file wants rewriting)."""
    if not secrets_store.syncs():
        return False
    with _LIBRARY_LOCK:
        known, stamp, setup = _read_library_setup()
        if not known:
            return False                    # no answer: nothing to go on
        mine = float(cfg.get("library_setup_saved") or 0)
        local = _library_setup_of(cfg)
        changed = False
        if setup is not None and not mine:
            libs, res = _merge_library_setups(local, setup)
            _apply_library_setup(cfg, libs, res)
            cfg["library_setup_saved"] = time.time()
            _write_library_setup(cfg)
            print(f"  library setup: merged with the other device's ({len(libs)} libraries)")
            changed = True
        elif setup is not None and stamp > mine:
            _apply_library_setup(cfg, setup["institution_proxies"], setup["library_resources"])
            cfg["library_setup_saved"] = stamp
            _LIBRARY_SETUP["sent"] = _library_setup_payload(cfg)
            print(f"  library setup: from the other device ({len(setup['institution_proxies'])} libraries)")
            changed = True
        elif setup is None or stamp < mine:
            # Nothing there, or something older: this device's goes up —
            # unless it has never been stamped and holds nothing either.
            if not mine:
                if _library_setup_json(cfg) == _library_setup_json(DEFAULTS):
                    _LIBRARY_SETUP["known"] = _library_setup_json(cfg)
                    return False
                cfg["library_setup_saved"] = time.time()
                changed = True
            _write_library_setup(cfg)
        _LIBRARY_SETUP["known"] = _library_setup_json(cfg)
        return changed


def pull_library_setup():
    """Settle the setup now (the page is being served), writing the file
    when anything came down."""
    try:
        with _LIBRARY_LOCK:
            if _sync_library_setup(CONFIG):
                save_config(CONFIG)
    except Exception as e:
        print(f"  library setup: not synced ({e})")


def _config_for_disk(cfg, stored):
    """What gets written to config.json. A secret is blanked ONLY once the
    Keychain has confirmed it holds it: a Keychain that is present but refuses
    (a locked or missing login keychain) must not cost the user their key."""
    return {k: ("" if k in stored else v) for k, v in cfg.items()}


def _write_private(path, text):
    """Write a file only this account can read, whole or not at all."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.unlink(missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        f.write(text)
    os.replace(tmp, path)

def _keep_damaged(path):
    """Copy a file that can't be read to <name>.damaged, so the next save
    doesn't cost the user what is in it."""
    try:
        data = path.read_bytes()
        if not data.strip():
            return
        n = 0
        while True:
            kept = path.with_name(f"{path.name}.damaged{n or ''}")
            if not kept.exists():
                break
            if kept.read_bytes() == data:
                return
            n += 1
        with os.fdopen(os.open(kept, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(data)
        print(f"  {path.name} can't be read; a copy is in {kept}")
    except OSError as e:
        print(f"  {path.name} can't be read, and couldn't be copied ({e})")

def load_config():
    cfg = dict(DEFAULTS)
    migrated = False
    if CONFIG_FILE.exists():
        try:
            cfg.update(json.loads(CONFIG_FILE.read_text()))
        except Exception:
            _keep_damaged(CONFIG_FILE)
    # Keys come from the Keychain; a key still sitting in the file is one
    # saved by an older version, so it moves across and is wiped from the file.
    in_keychain = set()
    if secrets_store.available():
        for k in SECRET_KEYS:
            from_file = (cfg.get(k) or "").strip()
            # THE FILE WINS WHEN IT HAS A VALUE. Storing to the Keychain always
            # blanks the file, so a secret still in the file was written by a
            # version that wasn't using the Keychain, or by one that couldn't —
            # either way it is the newer of the two, and preferring the Keychain
            # here silently threw away a key the user had just entered.
            if from_file:
                if secrets_store.set(k, from_file):
                    in_keychain.add(k)
                    migrated = True
                continue
            stored = secrets_store.get(k)
            if stored:
                cfg[k] = stored
                in_keychain.add(k)
    for k, e in {"anthropic_api_key":"ANTHROPIC_API_KEY","openrouter_api_key":"OPENROUTER_API_KEY",
                 "pubmed_api_key":"NCBI_API_KEY",
                 "scopus_api_key":"SCOPUS_API_KEY","wos_api_key":"WOS_API_KEY",
                 "unpaywall_email":"UNPAYWALL_EMAIL"}.items():
        v = os.environ.get(e,"")
        if v: cfg[k] = v
    if migrated:
        # persist the fix so it doesn't keep migrating each launch
        try:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            _write_private(CONFIG_FILE, json.dumps(_config_for_disk(cfg, in_keychain), indent=2))
        except Exception: pass
    return cfg

def save_config(cfg):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    stored = set()
    if secrets_store.available():
        for k in SECRET_KEYS:
            if secrets_store.set(k, (cfg.get(k) or "").strip()):
                stored.add(k)
    # A changed library setup is stamped now and goes up with the keys.
    if secrets_store.syncs():
        try:
            with _LIBRARY_LOCK:
                if _LIBRARY_SETUP["known"] is None:      # saved before any page: settle first
                    _sync_library_setup(cfg)
                now = _library_setup_json(cfg)
                if now != _LIBRARY_SETUP["known"]:
                    cfg["library_setup_saved"] = time.time()
                    _LIBRARY_SETUP["known"] = now
                _write_library_setup(cfg)
        except Exception as e:
            print(f"  library setup: not synced ({e})")
    _write_private(CONFIG_FILE, json.dumps(_config_for_disk(cfg, stored), indent=2))

CONFIG = load_config()

TIMEOUT = 15
MAX_RESULTS_DEFAULT = 10

# ── National clinical-guideline bodies ─────────────────────────────────────
# Per-country official guideline sources. We open these in the built-in browser
# (no scraping — their sites are JS-driven and/or anti-bot protected). Where the
# site accepts a query parameter we pre-fill it with {q}; otherwise we open the
# search/landing page for the user to type into. PubMed's "Guidelines" source
# already covers anything indexed there; these catch the national PDFs that
# aren't, and give clinicians the authoritative local source directly.
NATIONAL_GUIDELINE_BODIES = {
    "it": {
        "name": "SNLG — Sistema Nazionale Linee Guida",
        "country": "Italy",
        # Dedicated SNLG portal (the old /-/snlg path on iss.it is now dead). The
        # concluded-guidelines section lists downloadable PDFs; search is on-site
        # (JS-driven), so we open the portal rather than a pre-filled query.
        "url": "https://snlg.iss.it",
        "prefill": False,
    },
    "uk": {
        "name": "NICE — National Institute for Health and Care Excellence",
        "country": "United Kingdom",
        "url": "https://www.nice.org.uk/search?q={q}",
        "prefill": True,
    },
    "us": {
        "name": "ECRI Guidelines Trust",
        "country": "United States",
        # The US National Guideline Clearinghouse closed in 2018; ECRI is the
        # de-facto successor (free account required to view full guidelines).
        "url": "https://guidelines.ecri.org/",
        "prefill": False,
    },
    "de": {
        "name": "AWMF — Leitlinienregister",
        "country": "Germany",
        "url": "https://register.awmf.org/de/suche?searchterm={q}",
        "prefill": True,
    },
    "fr": {
        "name": "HAS — Haute Autorité de Santé",
        "country": "France",
        "url": "https://www.has-sante.fr/jcms/fc_2875171/fr/recherche?text={q}",
        "prefill": True,
    },
}


# ── Auto-update configuration ──────────────────────────────────────────────
# APP_DIR_PATH is set above (frozen-aware). VERSION ships as a bundled resource,
# so read it from RESOURCE_DIR; fall back to the app dir for source checkouts.
VERSION_FILE    = RESOURCE_DIR / "VERSION"
# The published files, as raw.githubusercontent.com/<repo>/<commit>/<file>
GITHUB_RAW = "https://raw.githubusercontent.com/H4lBarAd11/MedSearch"
# Which commit each branch is at: git's own answer, the first step of a clone
GITHUB_REFS = "https://github.com/H4lBarAd11/MedSearch.git/info/refs?service=git-upload-pack"

def get_local_version():
    try:
        return VERSION_FILE.read_text().strip()
    except Exception:
        return "Beta 0"

def _version_tuple(v):
    """
    Parse a version string into a comparable tuple, where a real release
    always sorts ABOVE any beta.

    - 'Beta 6'  → (0, 6)      (betas are pre-1.0 releases)
    - '1.0'     → (1, 0)
    - '1.2.3'   → (1, 2, 3)

    This guarantees 1.0 > Beta N for every N, so users on a beta correctly
    receive the 1.0 update (and never get prompted to 'downgrade' to a beta).
    """
    s = str(v).strip()
    nums = re.findall(r"\d+", s)
    if not nums:
        return (0,)
    # Anything labelled "beta" is a pre-release: prefix a 0 major component.
    if re.search(r"beta", s, re.IGNORECASE):
        return (0,) + tuple(int(n) for n in nums)
    return tuple(int(n) for n in nums)

LOCAL_VERSION = get_local_version()

JOURNAL_QUARTILES = {
    "nature":"Q1","science":"Q1","cell":"Q1","the lancet":"Q1","lancet":"Q1",
    "new england journal of medicine":"Q1","nejm":"Q1","jama":"Q1",
    "jama network open":"Q1","bmj":"Q1","british medical journal":"Q1",
    "annals of internal medicine":"Q1","nature medicine":"Q1",
    "nature biotechnology":"Q1","nature genetics":"Q1","nature communications":"Q1",
    "plos medicine":"Q1","plos biology":"Q1","journal of clinical oncology":"Q1",
    "circulation":"Q1","european heart journal":"Q1","gut":"Q1","hepatology":"Q1",
    "journal of allergy and clinical immunology":"Q1",
    "american journal of respiratory and critical care medicine":"Q1",
    "diabetes care":"Q1","diabetologia":"Q1","annals of oncology":"Q1",
    "journal of infectious diseases":"Q1","clinical infectious diseases":"Q1",
    "brain":"Q1","annals of neurology":"Q1","journal of neuroscience":"Q1",
    "neurosurgery":"Q1","journal of neurosurgery":"Q1","acta neurochirurgica":"Q1",
    "world neurosurgery":"Q2","neurosurgical focus":"Q2",
    "plos one":"Q2","plos genetics":"Q2","scientific reports":"Q2",
    "bmc medicine":"Q2","bmc bioinformatics":"Q2","journal of internal medicine":"Q2",
    "european journal of clinical investigation":"Q2",
    "clinical microbiology and infection":"Q2",
}

def get_quartile(j):
    return JOURNAL_QUARTILES.get((j or "").lower().strip())

# ══════════════════════════════════════════════════════════════════════════════
#  HTTP HELPERS
# ══════════════════════════════════════════════════════════════════════════════

# A fetch on behalf of a third-party page (the PDF viewer's, _fetch_url_bytes)
# checks where it goes before it goes; a redirect is checked the same way, or
# a public address answering "302 → 192.168.x.x" would reach into the
# hospital network all the same (the sweep, 20 Oct). Only those fetches are
# guarded: the thread says so while one runs.
_FETCH_GUARD = threading.local()

class _GuardedRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if getattr(_FETCH_GUARD, "on", False) and \
                _is_private_host(urllib.parse.urlparse(newurl).hostname):
            raise urllib.error.URLError("refusing to follow a redirect to a local-network address")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def _install_opener(https=None):
    """The engine's one opener: the guarded redirects, and the certificates
    a fix below found, when one did."""
    urllib.request.install_opener(urllib.request.build_opener(
        _GuardedRedirects(), *([https] if https else [])))

_HTTPS_HANDLER = None     # set by the two certificate fixes when they apply


def _trust_the_macs_certificates():
    """Every outside call goes through urllib, which checks a server against
    Python's own list of certificates. Python from python.org comes WITHOUT that
    list until its "Install Certificates" step is run, which a first install
    easily misses: then every source "didn't respond" and the update check reads
    as offline, while the window (WebKit, with the Mac's list) works as usual.
    So when Python's list is empty, the Mac's root certificates are used instead.
    Apple's and Homebrew's Pythons have a list and are left alone."""
    if sys.platform != "darwin":
        return
    ctx = ssl.create_default_context()
    if ctx.cert_store_stats()["x509_ca"]:
        return
    try:
        roots = subprocess.run(
            ["/usr/bin/security", "find-certificate", "-a", "-p",
             "/System/Library/Keychains/SystemRootCertificates.keychain"],
            capture_output=True, text=True, timeout=10).stdout
        ctx.load_verify_locations(cadata=roots)
    except Exception:
        return
    global _HTTPS_HANDLER
    _HTTPS_HANDLER = urllib.request.HTTPSHandler(context=ctx)
    _install_opener(_HTTPS_HANDLER)

_trust_the_macs_certificates()

def _add_the_public_roots_on_windows():
    """Windows fetches a missing root certificate from Windows Update when its
    own programs need one (Edge, PowerShell); Python only reads the roots
    already stored, and a fresh or little-used PC stores few. In the first
    Windows walk (30 Sep, a Windows 11 with 32 stored) every source "didn't
    respond" while GitHub, whose root happened to be there, answered. So
    Windows' stored roots are joined by certifi's copy of Mozilla's list, which
    each build refreshes. Windows' own stay in: a hospital's network
    certificates live there."""
    if sys.platform != "win32":
        return
    try:
        import certifi
        ctx = ssl.create_default_context()              # Windows' stored roots
        ctx.load_verify_locations(cafile=certifi.where())
    except Exception as e:
        print(f"  (the public root certificates could not be added: {e})")
        return
    global _HTTPS_HANDLER
    _HTTPS_HANDLER = urllib.request.HTTPSHandler(context=ctx)
    _install_opener(_HTTPS_HANDLER)

_add_the_public_roots_on_windows()

if _HTTPS_HANDLER is None:           # neither fix applied: the guard alone
    _install_opener()

class _RateLimiter:
    """Spaces calls to one service evenly across threads."""
    def __init__(self):
        self._lock = threading.Lock()
        self._next = 0.0

    def wait(self, per_second):
        with self._lock:
            now = time.monotonic()
            slot = max(now, self._next)
            self._next = slot + 1.0 / per_second
        if slot > now:
            time.sleep(slot - now)

# Sources now run in parallel, and Cochrane, Guidelines, PubMed and the PMC
# lookups all hit NCBI. NCBI allows 3 requests/s without a key and 10 with one,
# and answers 429 beyond that, so every NCBI call shares one limiter.
_NCBI_LIMITER = _RateLimiter()
# A Semantic Scholar key allows one request a second, across all its uses.
_S2_LIMITER = _RateLimiter()
# Open Library allows one request a second, three to an app that gives a contact.
_OPENLIBRARY_LIMITER = _RateLimiter()

def _throttle(url):
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    if host.endswith("ncbi.nlm.nih.gov"):
        _NCBI_LIMITER.wait(9 if CONFIG.get("pubmed_api_key") else 2.8)
    elif host == "api.semanticscholar.org":
        _S2_LIMITER.wait(1)
    elif host == "openlibrary.org":
        _OPENLIBRARY_LIMITER.wait(2.8 if _contact_email() else 0.9)

def _contact_email():
    """The user's own address, given as the contact that Unpaywall, Crossref,
    NCBI and Open Library ask an app for, or None."""
    return (CONFIG.get("unpaywall_email") or "").strip() or None

def http_get(url, headers=None, timeout=TIMEOUT, error_body=False, data=None, retry=True):
    """error_body=True also returns what the server said alongside an HTTP error.
    Opt-in, because most callers read a body as "it worked"; the ones that ask
    for it check the status first and use the body to say WHY it was refused.
    `data` (bytes) makes it a POST. A 429 is asked again once, a second later,
    unless retry=False: the caller then waits by its own rule."""
    req = urllib.request.Request(url, data=data, headers=headers or {
        "User-Agent": "MedSearch/1.0 (academic literature search)"})
    for attempt in (1, 2):
        _throttle(url)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", errors="replace"), r.status
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt == 1 and retry:
                time.sleep(1.0)
                continue
            if error_body:
                try: return e.read().decode("utf-8", errors="replace"), e.code
                except Exception: pass
            return None, e.code
        except Exception:
            return None, 0
    return None, 0

def fetch_json(url, headers=None, timeout=TIMEOUT, error_body=False, data=None, retry=True):
    body, status = http_get(url, headers, timeout=timeout, error_body=error_body, data=data,
                            retry=retry)
    if body:
        try: return json.loads(body), status
        except Exception: pass
    return None, status

# ══════════════════════════════════════════════════════════════════════════════
#  DEDUPLICATION
# ══════════════════════════════════════════════════════════════════════════════

def _norm_text(text):
    """Letters and digits only, in lower case and without accents, so two
    spellings of one title compare equal. Letters of every alphabet count:
    α-synuclein and β-synuclein stay two titles (an a-z filter made them one)."""
    folded = unicodedata.normalize("NFKD", text or "").casefold()
    return re.sub(r"[\W_]+", "", "".join(c for c in folded if not unicodedata.combining(c)))

def _norm_title(title):
    n = _norm_text(title)
    return "" if n == "notitle" else n     # _article's placeholder is not a title

# Where a subtitle begins: "Effect of X: A Randomized Clinical Trial".
_SUBTITLE = re.compile(r"[:?!]\s|\s[-\u2013\u2014]\s|\.\s")

def _work_keys(a):
    """
    One work recorded twice, where neither the DOI nor the whole title agrees.
    SEEN 2 OCT 2026: OpenAlex kept a university repository's copy of a JAMA
    trial as a paper of its own, under the repository's DOI, without the PMID,
    and with the title cut before ": A Randomized Clinical Trial", so it was
    listed again beside PubMed's.

    The work is the main title (before a subtitle, at least 25 letters, so
    "Glioblastoma: …" or "Correction to: …" never qualify), the year and the
    first author's family name. Only a title WITHOUT a subtitle meets one WITH
    a subtitle: two subtitles that differ ("X: Part I", "X: Part II") are two
    papers. Returns (the key this record is filed under, the key that finds
    its other half), or (None, None) when anything is missing.
    """
    title = a.get("title") or ""
    main = _norm_title(_SUBTITLE.split(title, maxsplit=1)[0])
    year = str(a.get("year") or "")[:4]
    names = a.get("author_list") or []
    family = _norm_text(_name_parts(_query_safe(names[0]))[0]) if names else ""
    if len(main) < 25 or not year.isdigit() or not family:
        return None, None
    work = f"{main}|{year}|{family}"
    if main == _norm_title(title):
        return "bare:" + work, "sub:" + work
    return "sub:" + work, "bare:" + work

def _title_key(a):
    """The whole title, as two records of one paper share it. Many books share
    a short title ("Glioma"), so a book's also holds its first author and its
    year: another edition is another book."""
    title = _norm_title(a.get("title"))
    if not title or not a.get("book"):
        return title
    names = a.get("author_list") or []
    family = _norm_text(_name_parts(_query_safe(names[0]))[0]) if names else ""
    return f"{title}|{family}|{str(a.get('year') or '')[:4]}"

def _dedup_keys(a):
    """What a result is filed under: the DOI (in any case: PubMed keeps the
    publisher's capitals, Crossref lowercases), the PMID, the whole title
    (_title_key), and the work (_work_keys)."""
    keys = []
    doi = (a.get("doi") or "").strip().lower()
    if doi:
        keys.append("doi:" + doi)
    pmid = str(a.get("pmid") or "").strip()
    if pmid:
        keys.append("pmid:" + pmid)
    title = _title_key(a)
    if title:
        keys.append("title:" + title)
    filed, _other_half = _work_keys(a)
    if filed:
        keys.append(filed)
    return keys

def is_duplicate(seen, a):
    """Whether a result is one already listed: by DOI, PMID or whole title,
    or as the other half of a work (_work_keys)."""
    _filed, other_half = _work_keys(a)
    return (any(k in seen for k in _dedup_keys(a) if not k.startswith(("bare:", "sub:")))
            or (other_half is not None and other_half in seen))

def register(seen, a):
    seen.update(_dedup_keys(a))

def take_retraction(listed, a):
    """Give a listed paper the retraction another source's record of it has;
    whether that changed it. Not across records whose DOIs or PMIDs differ: a
    corrected paper can be republished under the retracted one's title."""
    rank = (None, "concern", "retracted")
    for k in ("doi", "pmid"):
        ours, theirs = (str(x.get(k) or "").strip().lower() for x in (listed, a))
        if ours and theirs and ours != theirs:
            return False
    if rank.index(a.get("retraction") or None) <= rank.index(listed.get("retraction") or None):
        return False
    listed["retraction"] = a["retraction"]
    return True

# ══════════════════════════════════════════════════════════════════════════════
#  ACCESS RESOLUTION
# ══════════════════════════════════════════════════════════════════════════════

# WHAT THE INDEXES CALL A PDF IS SOMETIMES A PICTURE (seen 26 Sep). For Elsevier
# papers Unpaywall, OpenAlex and Europe PMC alike list the graphical abstract
# (ars.els-cdn.com/content/image/…-fx1_lrg.jpg) as the free PDF, and a paywalled
# NeuroImage paper was called open on the strength of it. A link to an image is
# never the article.
_PICTURE = re.compile(r"\.(?:jpe?g|png|gif|webp|tiff?|bmp|svg)$", re.I)

def _is_full_text(url):
    """False for a link that cannot be the article's text: a picture."""
    try:
        return not _PICTURE.search(urllib.parse.urlparse(url).path)
    except Exception:
        return False

def _best_oa_url(locations, pdf_only=False):
    """
    Given a list of Unpaywall oa_location dicts, pick the URL most likely to
    actually fetch as a PDF. Publisher copies (Elsevier, Wiley, Springer...)
    frequently 403 a server-side fetch even when the article is open-access,
    whereas PubMed Central and other repositories serve PDFs reliably. So we
    rank: PMC/repository PDF > any direct PDF > repository landing > any URL.

    A picture is never a copy. When a location's only link is one, its landing
    page stands in only if the article carries an open licence (gold, hybrid):
    without one the free picture was the whole reason it was called open.
    A DOAJ record is the directory's page about the article, not the article,
    so it comes last.

    pdf_only (for a book): only a link to a PDF is a copy. The indexes call
    paid books open on the strength of a landing page, a library catalogue's
    record, or another book's DOI.
    """
    if not locations:
        return None
    # Hosts that tend to block automated PDF fetches (deprioritize these)
    blocky = ("sciencedirect", "elsevier", "wiley", "springer", "tandfonline",
              "sagepub", "nature.com", "oup.com", "academic.oup", "cell.com",
              "jamanetwork", "nejm.org", "thelancet")
    # Hosts that serve PDFs reliably (prioritize these)
    friendly = ("ncbi.nlm.nih.gov", "europepmc", "pmc", "arxiv", "biorxiv",
                "medrxiv", "ssrn", "researchgate-not", "osf.io", "zenodo",
                "plos", "frontiersin", "mdpi", "hindawi", "biomedcentral",
                ".edu", "repository", "repec")
    # Directories: their page only points to the text
    directories = ("doaj.org",)

    def host_of(u):
        try: return (urllib.parse.urlparse(u).hostname or "").lower()
        except Exception: return ""

    def score(loc):
        pdf = loc.get("url_for_pdf")
        url = None if pdf_only else loc.get("url")
        if pdf and not _is_full_text(pdf): pdf = None
        if url and not _is_full_text(url): url = None
        if not (pdf or url) and loc.get("license") and not pdf_only:
            url = loc.get("url_for_landing_page")
        target = pdf or url
        if not target or not _is_full_text(target):
            return (-999, None)
        h = host_of(target)
        s = 0
        if pdf: s += 10                                  # direct PDF beats landing
        if any(f in h for f in friendly): s += 20        # reliable host
        if any(b in h for b in blocky):   s -= 15        # likely to 403
        if any(h == d or h.endswith("." + d) for d in directories): s -= 30
        if loc.get("host_type") == "repository": s += 5  # repos > publishers
        if loc.get("version") == "publishedVersion": s += 1
        return (s, target)

    ranked = sorted((score(l) for l in locations), key=lambda t: t[0], reverse=True)
    for s, target in ranked:
        if target:
            return target
    return None

def _openalex_locations(work):
    """An OpenAlex work's open locations, in Unpaywall's shape for _best_oa_url."""
    out = []
    for loc in work.get("locations") or []:
        if not loc.get("is_oa"):
            continue
        pdf, landing = loc.get("pdf_url"), loc.get("landing_page_url")
        out.append({"url_for_pdf": pdf, "url_for_landing_page": landing,
                    "url": pdf or landing, "license": loc.get("license"),
                    "version": loc.get("version"),
                    "host_type": "repository" if (loc.get("source") or {}).get("type")
                                 == "repository" else "publisher"})
    return out

def check_oa(doi, book=False):
    """
    Find a free full-text URL for a DOI. Tries Unpaywall first (preferring an OA
    copy that will actually fetch — PMC/repository over publisher, which often
    403s); falls back to OpenAlex when Unpaywall can't answer. Both answers are
    ranked by _best_oa_url, for a book only its PDFs. Returns URL or None.
    """
    if not doi:
        return None
    # ── Unpaywall ──────────────────────────────────────────────────────────
    email = (CONFIG.get("unpaywall_email") or "").strip()
    unpaywall_answered = False
    if email:
        data, status = fetch_json(
            f"https://api.unpaywall.org/v2/{urllib.parse.quote(doi)}?email={urllib.parse.quote(email)}")
        if data is not None and status == 200:
            unpaywall_answered = True
            if data.get("is_oa"):
                # Consider ALL oa locations, not just best_oa_location, so we can
                # pick a repository/PMC copy that fetches without a 403.
                locs = data.get("oa_locations") or []
                if not locs and data.get("best_oa_location"):
                    locs = [data["best_oa_location"]]
                u = _best_oa_url(locs, pdf_only=book)
                if u:
                    return u
    # ── OpenAlex fallback ──────────────────────────────────────────────────
    if not unpaywall_answered:
        data2, _ = fetch_json(f"https://api.openalex.org/works/doi:{urllib.parse.quote(doi)}")
        if data2:
            return _best_oa_url(_openalex_locations(data2), pdf_only=book)
    return None

def _pmc_pdf_url(pmcid):
    """Build the direct PMC PDF URL from a PMC id (with or without the 'PMC' prefix)."""
    if not pmcid:
        return None
    p = str(pmcid).strip()
    if not p:
        return None
    if not p.upper().startswith("PMC"):
        p = "PMC" + p
    return f"https://pmc.ncbi.nlm.nih.gov/articles/{p}/pdf/"

# PMC answers programs with a proof-of-work JavaScript page, never the PDF, so a
# server-side fetch of a PMC link cannot succeed. NCBI publishes the open-access
# subset on AWS for exactly this; each article sits under PMCnnn.<version>/.
PMC_OPENDATA = "https://pmc-oa-opendata.s3.amazonaws.com"
_PMC_ARTICLE = re.compile(r"^/(?:pmc/)?articles/(?:PMC)?(\d+)(?:/|$)", re.I)

def _pmc_id_of(url):
    """The PMC id a PMC article or PDF link points at, or None for any other URL."""
    u = urllib.parse.urlparse(url)
    if (u.hostname or "").lower() not in ("pmc.ncbi.nlm.nih.gov", "www.ncbi.nlm.nih.gov",
                                           "ncbi.nlm.nih.gov"):
        return None
    m = _PMC_ARTICLE.match(u.path)
    return f"PMC{m.group(1)}" if m else None

def _pmc_opendata_pdf(pmcid):
    """The dataset's PDF of the latest version of `pmcid`, or None if it is not there."""
    listing, _ = _fetch_url_bytes(f"{PMC_OPENDATA}/?list-type=2&prefix={pmcid}.&delimiter=/",
                                  timeout=15)
    versions = [int(v) for v in re.findall(rf"<Prefix>{pmcid}\.(\d+)/</Prefix>",
                                           listing.decode("utf-8", "replace"))]
    if not versions:
        return None
    v = max(versions)
    return f"{PMC_OPENDATA}/{pmcid}.{v}/{pmcid}.{v}.pdf"

def pmcids_for_dois(dois):
    """
    Resolve DOIs to PubMed Central ids with ONE call to NCBI's ID Converter
    (it takes up to 200 ids at once). PMC membership means a free full text
    exists even when the publisher's copy is paywalled. Returns {doi_lower:
    pmcid}; DOIs not in PMC are absent. Fails soft to {}.
    """
    dois = [d for d in dict.fromkeys(d.strip() for d in dois if d)][:200]
    if not dois:
        return {}
    url = ("https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/"
           f"?ids={urllib.parse.quote(','.join(dois))}&format=json&tool=medsearch")
    if _contact_email():
        url += f"&email={urllib.parse.quote(_contact_email())}"
    # Short timeout: optional enrichment must never hold up the search.
    data, status = fetch_json(url, timeout=8)
    out = {}
    if data and status == 200:
        for rec in data.get("records") or []:
            if rec.get("pmcid") and rec.get("doi"):
                out[rec["doi"].lower()] = rec["pmcid"]
    return out

# Crossref records retraction notices (including the Retraction Watch database)
# as works that "update" the original DOI. Expressions of concern are flagged
# separately: they are a warning, not a retraction.
_RETRACTING_UPDATES = {"retraction", "withdrawal", "removal"}

def retraction_status(doi):
    """Return "retracted", "concern" or None for a DOI, via Crossref. Fails soft."""
    if not doi:
        return None
    url = (f"https://api.crossref.org/works?filter=updates:{urllib.parse.quote(doi)}"
           "&rows=20")
    if _contact_email():
        url += f"&mailto={urllib.parse.quote(_contact_email())}"
    data, status = fetch_json(url, timeout=6)
    if not data or status != 200:
        return None
    flag = None
    target = doi.lower()
    for item in (data.get("message") or {}).get("items") or []:
        for upd in item.get("update-to") or []:
            if (upd.get("DOI") or "").lower() != target:
                continue
            kind = (upd.get("type") or "").lower().replace("-", "_")
            if kind in _RETRACTING_UPDATES:
                return "retracted"
            if kind == "expression_of_concern":
                flag = "concern"
    return flag

# ── Per-DOI enrichment cache (survives restarts) ─────────────────────────────
# Open-access location, PMC id and retraction status are looked up per DOI on
# every search; caching them makes repeated and "load more" searches fast.
# Entries expire after a few days so newly-freed or newly-retracted papers show.
DOI_CACHE_FILE = CONFIG_DIR / "doi_cache.json"
_DOI_CACHE_TTL = 3 * 24 * 3600
_DOI_CACHE_MAX = 5000
# The rules an entry was chosen by. An entry from older rules is looked up
# again: before 2, a picture could be cached as the open copy (1.26); before
# 3, a book's landing page, which is no copy of it (2.2).
_DOI_CACHE_RULES = 3
_DOI_CACHE_LOCK = threading.Lock()

def _load_doi_cache():
    try:
        data = json.loads(DOI_CACHE_FILE.read_text())
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}

_DOI_CACHE = _load_doi_cache()

def _doi_cache_get(doi):
    with _DOI_CACHE_LOCK:
        e = _DOI_CACHE.get(doi.lower())
    if e and e.get("rules") == _DOI_CACHE_RULES and time.time() - e.get("t", 0) < _DOI_CACHE_TTL:
        return e
    return None

def _doi_cache_put(doi, kind, link, retraction):
    with _DOI_CACHE_LOCK:
        _DOI_CACHE[doi.lower()] = {"t": time.time(), "rules": _DOI_CACHE_RULES, "kind": kind,
                                   "link": link, "retraction": retraction}

def save_doi_cache():
    with _DOI_CACHE_LOCK:
        items = sorted(_DOI_CACHE.items(), key=lambda kv: kv[1].get("t", 0))
        keep = dict(items[-_DOI_CACHE_MAX:])
        _DOI_CACHE.clear()
        _DOI_CACHE.update(keep)
        text = json.dumps(keep)
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        DOI_CACHE_FILE.write_text(text)
    except Exception:
        pass

# One shared pool for the per-article lookups. Source threads submit here and
# wait; the lookups themselves never submit, so the pool cannot deadlock.
_ENRICH_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=12)

def enrich_access(articles):
    """
    Fill access_kind / access_link / retraction on each article, in parallel.
    Articles that already carry access_kind (e.g. PubMed ones with a PMC id)
    keep it but still get the retraction check. Order of preference for the
    link: Unpaywall/OpenAlex open copy → PubMed Central → the DOI itself.
    """
    todo = []
    for a in articles:
        doi = a.get("doi")
        if not doi:
            if a.get("access_kind") is None:
                a["access_kind"], a["access_link"] = "none", None
            continue
        cached = _doi_cache_get(doi)
        if cached:
            if a.get("access_kind") is None:
                a["access_kind"], a["access_link"] = cached["kind"], cached["link"]
            a["retraction"] = a.get("retraction") or cached.get("retraction")
        else:
            todo.append(a)
    if not todo:
        return articles

    need_oa = [a for a in todo if a.get("access_kind") is None]
    oa_f  = {_ENRICH_POOL.submit(check_oa, a["doi"], bool(a.get("book"))): a for a in need_oa}
    # PubMed records already say "Retracted Publication" themselves, and a
    # Crossref call costs ~2 s, so Crossref is asked only about papers from
    # sources that carry no retraction data (Scopus, Web of Science).
    ret_f = {_ENRICH_POOL.submit(retraction_status, a["doi"]): a for a in todo
             if not a.get("pmid")}
    for fut, a in oa_f.items():
        try: oa = fut.result()
        except Exception: oa = None
        if oa:
            a["access_kind"], a["access_link"] = "open", oa
    missing = [a for a in need_oa if a.get("access_kind") is None]
    pmc = pmcids_for_dois([a["doi"] for a in missing]) if missing else {}
    for a in missing:
        pmcid = pmc.get(a["doi"].lower())
        if pmcid:
            a["access_kind"], a["access_link"] = "open", _pmc_pdf_url(pmcid)
        else:
            a["access_kind"], a["access_link"] = "doi", f"https://doi.org/{a['doi']}"
    for fut, a in ret_f.items():
        try: flag = fut.result()
        except Exception: flag = None
        a["retraction"] = a.get("retraction") or flag
    for a in todo:
        _doi_cache_put(a["doi"], a["access_kind"], a["access_link"], a.get("retraction"))
    return articles

def scihub_links(doi):
    """Return [primary_url, ...alternates] for a DOI, or [] if no DOI."""
    if not doi: return []
    mirrors = CONFIG.get("scihub_mirrors") or DEFAULTS["scihub_mirrors"]
    return [f"{m}/{doi}" for m in mirrors]

# ══════════════════════════════════════════════════════════════════════════════
#  AI
# ══════════════════════════════════════════════════════════════════════════════

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

# The AI features can talk to Anthropic directly, or through OpenRouter, which
# fronts many models behind one key. Each provider says where its calls go,
# which setting holds its key, and how the key is sent; the adapters below
# turn our request into the provider's shape and its reply back into ours.
# Inside MedSearch a request is written in Anthropic's shape (system blocks,
# thinking, cache_control) and translated on the way out.
PROVIDERS = {
    "anthropic": {
        "label": "Anthropic",
        "url": ANTHROPIC_URL,
        "key": "anthropic_api_key",
        "auth": ("x-api-key", "{key}"),
        "headers": {"anthropic-version": "2023-06-01"},
    },
    "openrouter": {
        "label": "OpenRouter",
        "url": OPENROUTER_URL,
        "key": "openrouter_api_key",
        "auth": ("authorization", "Bearer {key}"),
        # OpenRouter asks an app to say which app it is; both are optional.
        "headers": {"HTTP-Referer": "https://github.com/H4lBarAd11/MedSearch",
                    "X-Title": "MedSearch"},
    },
    # The user's own server: no key, and the address is a setting (local_ai_url).
    "local": {"label": "Local model", "url": None, "key": None,
              "auth": None, "headers": {}},
}

# The long-form work (synthesis, Explain, the assistant) uses Sonnet; the
# per-article one-liners and the suggested questions are short, high-volume
# jobs, so they use Haiku. A 7-source search makes ~70 one-liner calls.
MODEL_MAIN = "claude-sonnet-5"
MODEL_FAST = "claude-haiku-4-5"
# Under OpenRouter the same models are named "vendor/model", with a dot in the
# version where Anthropic writes a hyphen (anthropic/claude-haiku-4.5): the
# hyphen form is no model there, and every one-liner failed with it.
OPENROUTER_MODEL_MAIN = "anthropic/claude-sonnet-5"
OPENROUTER_MODEL_FAST = "anthropic/claude-haiku-4.5"
# Sonnet 5 thinks by default. These are short reading tasks where the extra
# latency and output spend buy nothing, so it is switched off for them. It is
# an Anthropic-only field, and is dropped for the other provider.
_NO_THINKING = {"thinking": {"type": "disabled"}}

# ── What the AI spends ──────────────────────────────────────────────────────
# Every reply states how many tokens it used; these are the published
# per-million-token prices for the two models above (USD, June 2026: Sonnet 5
# $2/$10, Haiku 4.5 $1/$5). The assistant caches its context, and cached tokens
# are not billed at the input rate: writing a cache entry costs 1.25x the input
# rate, reading one 0.1x. A model we don't price is still counted, with its
# tokens recorded and no cost added — a number that is wrong is worse than one
# that is missing.
# OpenRouter asks the same prices for the same two models under their
# "vendor/model" names, so they are priced here too. Better still, OpenRouter
# says what each call cost, and that figure is the one we use (see
# record_usage): the prices are only a stand-in.
_PRICES = {                      # model -> (input $/1M, output $/1M)
    "claude-sonnet-5": (2.00, 10.00),
    "claude-haiku-4-5": (1.00, 5.00),
    "anthropic/claude-sonnet-5": (2.00, 10.00),
    "anthropic/claude-haiku-4.5": (1.00, 5.00),
}
_CACHE_WRITE_RATE, _CACHE_READ_RATE = 1.25, 0.10
USAGE_FILE = CONFIG_DIR / "usage.json"
_USAGE_LOCK = threading.Lock()


def _this_month():
    return datetime.now().strftime("%Y-%m")


def _empty_usage():
    return {"month": _this_month(), "cost": 0.0, "input_tokens": 0,
            "output_tokens": 0, "calls": {}, "unpriced_calls": 0}


def load_usage():
    """This month's spend. A new month starts from zero; last month's total is
    not kept — this exists to answer "what is this costing me", not to be an
    accounting record."""
    try:
        data = json.loads(USAGE_FILE.read_text())
        if isinstance(data, dict) and data.get("month") == _this_month():
            return {**_empty_usage(), **data}
    except Exception:
        pass
    return _empty_usage()


def record_usage(model, feature, input_tokens, output_tokens,
                 cache_write_tokens=0, cache_read_tokens=0, cost=None):
    """Add one call to this month's total. Never raises: a failure to write the
    tally must not break the feature the user asked for.

    `cost` is what the provider itself said the call cost, when it says so
    (OpenRouter does). It is the truest figure there is, so it is used as it
    comes; without it the call is priced from the model's published rates."""
    try:
        with _USAGE_LOCK:
            u = load_usage()
            price = _PRICES.get(model)
            if cost is not None:
                u["cost"] += max(0.0, float(cost))
            elif price:
                u["cost"] += (
                    (input_tokens / 1e6) * price[0]
                    + (cache_write_tokens / 1e6) * price[0] * _CACHE_WRITE_RATE
                    + (cache_read_tokens / 1e6) * price[0] * _CACHE_READ_RATE
                    + (output_tokens / 1e6) * price[1])
            else:
                u["unpriced_calls"] += 1
            u["input_tokens"] += int(input_tokens or 0) + int(cache_write_tokens or 0) + int(cache_read_tokens or 0)
            u["output_tokens"] += int(output_tokens or 0)
            u["calls"][feature] = u["calls"].get(feature, 0) + 1
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            # Written aside and moved into place: a limit check reading it
            # meanwhile sees the old total or the new, never a half-written
            # file it would take for "nothing spent" (the sweep, 20 Oct).
            tmp = USAGE_FILE.with_name(USAGE_FILE.name + ".tmp")
            tmp.write_text(json.dumps(u, indent=2))
            os.replace(tmp, USAGE_FILE)
            return u
    except Exception:
        return None


def ai_cap_amount():
    """The amount in the limit field, in USD, whether or not the limit is on."""
    try:
        return max(0.0, float(CONFIG.get("ai_monthly_cap") or 0))
    except Exception:
        return 0.0


def ai_cap_on():
    on = CONFIG.get("ai_cap_on")
    if on is None:                  # before the switch, the amount alone said it
        return ai_cap_amount() > 0
    return bool(on)


def ai_cap():
    """The monthly ceiling in USD, or None for no ceiling. $0 is a ceiling:
    nothing may be spent."""
    return ai_cap_amount() if ai_cap_on() else None


def ai_over_cap():
    if ai_provider() == "local":      # free, so a spending limit has nothing to stop
        return False
    cap = ai_cap()
    return cap is not None and load_usage()["cost"] >= cap


def _over_cap_message():
    cap = ai_cap() or 0.0
    if cap <= 0:
        return ("AI spending is limited to $0.00 this month, so MedSearch is not using AI. "
                "Raise the limit under AI in the bottom bar, or leave it and keep searching without AI.")
    return (f"This month's AI spending has reached the ${cap:.2f} limit you set. "
            "Raise it under AI in the bottom bar, or leave it and MedSearch keeps searching without AI.")


def ai_provider():
    """The service the AI features talk to. It is the user's own choice: a
    provider whose key is missing is not quietly swapped for another one."""
    p = str(CONFIG.get("ai_provider") or "").strip().lower()
    return p if p in PROVIDERS else "anthropic"

def _provider():
    return PROVIDERS[ai_provider()]

def _ai_key():
    """The key of the provider in use, if there is one (a local model has none)."""
    setting = _provider()["key"]
    return (CONFIG.get(setting) or "").strip() if setting else ""

def ai_ready():
    """Whether the provider in use is set up: a key, or for a local model the
    model to ask for."""
    if ai_provider() == "local":
        return bool(_ai_model("main"))
    return bool(_ai_key())

def _not_ready_message():
    if ai_provider() == "local":
        return "No local model chosen. Pick one under AI provider in Settings."
    return f"No API key set. Add your {_provider()['label']} key in Settings."

def _ai_model(role):
    """The model to ask for under the provider in use: "main" for the long-form
    work, "fast" for the short, high-volume one."""
    if ai_provider() == "local":
        return (CONFIG.get("local_ai_model") or "").strip()
    if ai_provider() == "openrouter":
        setting = "openrouter_model_main" if role == "main" else "openrouter_model_fast"
        chosen = (CONFIG.get(setting) or "").strip()
        if chosen:
            return chosen
        return OPENROUTER_MODEL_MAIN if role == "main" else OPENROUTER_MODEL_FAST
    return MODEL_MAIN if role == "main" else MODEL_FAST

def ai_active():
    """AI runs only when it is set up AND the user hasn't switched AI off."""
    return ai_ready() and CONFIG.get("ai_enabled", True)

def _sse(obj):
    return "data: " + json.dumps(obj) + "\n\n"

def _ai_request(payload):
    """Our request in the provider's shape. We write requests in Anthropic's
    shape inside MedSearch; OpenRouter speaks OpenAI's, so the system prompt
    becomes a message of its own and the Anthropic-only fields (thinking, the
    cache marker) are dropped."""
    if ai_provider() != "openrouter":
        return dict(payload)
    return _openai_request(payload)

def _openai_request(payload):
    out = {k: v for k, v in payload.items() if k not in ("system", "thinking")}
    messages = []
    system = payload.get("system")
    if system:
        text = system if isinstance(system, str) else "\n\n".join(
            b.get("text", "") for b in system if isinstance(b, dict))
        if text:
            messages.append({"role": "system", "content": text})
    for m in payload.get("messages") or []:
        messages.append({"role": m.get("role", "user"), "content": m.get("content", "")})
    out["messages"] = messages
    return out

def _ai_open(payload, timeout):
    """Open the connection to the provider and send the request. The one place
    a call leaves MedSearch."""
    p = _provider()
    header, template = p["auth"]
    headers = {"content-type": "application/json", header: template.format(key=_ai_key())}
    headers.update(p.get("headers") or {})
    req = urllib.request.Request(p["url"], data=json.dumps(_ai_request(payload)).encode(),
        headers=headers, method="POST")
    return urllib.request.urlopen(req, timeout=timeout)

def _api_error_text(e):
    """A plain-language message for an HTTPError from the AI provider."""
    try: detail = e.read().decode(errors="replace")
    except Exception: detail = ""
    label = _provider()["label"]
    msg = f"{label} API error {e.code}. "
    if e.code == 401:
        msg += "Your API key is invalid or expired. Re-enter it in Settings (check for typos or extra spaces)."
    elif e.code == 402:
        msg += f"Not enough credit left on your {label} account. Add some, or lower the monthly limit."
    elif e.code == 429:
        msg += f"Rate limit reached or credits exhausted. Check your {label} account balance."
    elif e.code in (500, 502, 503, 529):
        msg += "The service is busy right now. Try again in a minute."
    else:
        try: msg += json.loads(detail)["error"]["message"][:200]
        except Exception: msg += detail[:200]
    return msg

def _ai_usage(data):
    """(input, output, cache_write, cache_read, cost) out of what the provider
    reports it used. Anthropic counts its own tokens; OpenRouter counts the
    model's and, better still, says what the call cost."""
    u = data.get("usage") or {}
    if ai_provider() == "openrouter":
        details = u.get("prompt_tokens_details") or {}
        cost = u.get("cost")
        return (int(u.get("prompt_tokens") or 0),
                int(u.get("completion_tokens") or 0),
                int(details.get("cache_write_tokens") or 0),
                int(details.get("cached_tokens") or 0),
                float(cost) if isinstance(cost, (int, float)) else None)
    return (int(u.get("input_tokens") or 0),
            int(u.get("output_tokens") or 0),
            int(u.get("cache_creation_input_tokens") or 0),
            int(u.get("cache_read_input_tokens") or 0),
            None)

def _ai_refused(data):
    """Whether the model declined the request."""
    if ai_provider() == "openrouter":
        choices = data.get("choices") or []
        return bool(choices and (choices[0].get("message") or {}).get("refusal"))
    return data.get("stop_reason") == "refusal"

def _ai_reply_text(data):
    """The text of a finished reply, whichever provider it came from."""
    if ai_provider() == "openrouter":
        choices = data.get("choices") or []
        if choices:
            return ((choices[0].get("message") or {}).get("content") or "").strip()
        return ""
    return "".join(b.get("text", "") for b in data.get("content", [])
                   if b.get("type") == "text").strip()

# ── The local model ─────────────────────────────────────────────────────────
# A model server of the user's own (issue #4). Ollama is spoken to in its own
# language, because only there can MedSearch say how much text the model must
# be able to read at once. Ollama's default is small, and it drops the start of
# a longer request without a word: a synthesis would then leave out papers and
# look complete. Every other server (LM Studio, llama.cpp, vLLM) is spoken to
# in OpenAI's language, which they share.
LOCAL_AI_URL = DEFAULTS["local_ai_url"]
_LOCAL_CTX_SIZES = (16384, 32768)    # few sizes: a new one makes Ollama reload the model
_LOCAL_THINKING_ROOM = 1024          # a model that may think anyway needs room beyond its answer
_LOCAL_ALWAYS_THINKS_ROOM = 4096     # and one that always does needs more
_LOCAL_TIMEOUT = 600                 # loading a model and reading a long request take time
_LOCAL_KIND = {}                     # address -> (when asked, kind or None)
_LOCAL_INFO = {}                     # (address, model) -> what Ollama says about the model


def clean_local_url(url):
    """The server's address as MedSearch keeps it. Raises ValueError."""
    url = str(url or "").strip()
    if not url:
        return LOCAL_AI_URL
    if "://" not in url:
        url = "http://" + url
    url = url.rstrip("/")
    url = re.sub(r"/(v1|api)$", "", url)
    try:
        u = urllib.parse.urlparse(url)
        ok = u.scheme in ("http", "https") and u.hostname and not re.search(r"\s", url)
        u.port                         # a port that is no number raises
    except ValueError:
        ok = False
    if not ok:
        raise ValueError("The local model's address must look like http://localhost:11434.")
    return url

def _local_url():
    try:
        return clean_local_url(CONFIG.get("local_ai_url"))
    except ValueError:
        return LOCAL_AI_URL

def _local_open(url, body=None, timeout=10):
    """Ask the local server. One on this computer or its network is reached
    directly, never through a web proxy."""
    req = urllib.request.Request(
        url, data=None if body is None else json.dumps(body).encode(),
        headers={"content-type": "application/json"}, method="GET" if body is None else "POST")
    if _is_private_host(urllib.parse.urlparse(url).hostname):
        return _LOCAL_OPENER.open(req, timeout=timeout)
    return urllib.request.urlopen(req, timeout=timeout)

_LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

def _local_json(url, body=None, timeout=10):
    with _local_open(url, body, timeout) as r:
        data = json.loads(r.read().decode())
    return data if isinstance(data, dict) else {}

def _local_unreachable(base):
    return (f"No local model answers at {base}. Open Ollama or LM Studio (with its server "
            "on) and try again, or correct the address in Settings.")

def _local_kind(base):
    """"ollama" or "openai". The answer is kept a minute, a failure less: a
    search asks for dozens of summaries, and they must not each wait."""
    when, kind = _LOCAL_KIND.get(base, (0, None))
    age = time.time() - when
    if age < (60 if kind else 15):
        if not kind:
            raise RuntimeError(_local_unreachable(base))
        return kind
    try:
        kind = "ollama" if isinstance(_local_json(base + "/api/version", timeout=5)
                                      .get("version"), str) else "openai"
    except urllib.error.HTTPError as e:
        # It answers, but this is no Ollama page: another kind of server.
        kind = "openai" if e.code in (400, 401, 403, 404, 405, 501) else None
    except ValueError:                  # a page, not JSON
        kind = "openai"
    except Exception:
        kind = None
    _LOCAL_KIND[base] = (time.time(), kind)
    if not kind:
        raise RuntimeError(_local_unreachable(base))
    return kind

def local_models(base):
    """The chat models the server offers: [{"name", "online"}]. An online one
    is listed by Ollama but runs on Ollama's own servers. Raises RuntimeError."""
    _LOCAL_KIND.pop(base, None)         # the user is asking now: no remembered failure
    kind = _local_kind(base)
    try:
        if kind == "ollama":
            found = [(m.get("name") or m.get("model") or "", bool(m.get("remote_host")))
                     for m in _local_json(base + "/api/tags").get("models") or []]
        else:
            found = [(m.get("id") or "", False)
                     for m in _local_json(base + "/v1/models").get("data") or []]
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise RuntimeError(f"The server at {base} asks for a key, which MedSearch "
                               "can't send to a local model.")
        raise RuntimeError(f"The server at {base} didn't list its models (error {e.code}).")
    except Exception:
        raise RuntimeError(f"The server at {base} didn't list its models.")
    return [{"name": n, "online": o} for n, o in sorted(set(found))
            if n and "embed" not in n.lower()]

def _local_info(base, model):
    """(the most tokens the model can read, whether it can think, whether it
    always does), from Ollama."""
    key = (base, model)
    if key not in _LOCAL_INFO:
        try:
            d = _local_json(base + "/api/show", {"model": model})
        except Exception:
            return None, True, False    # not known: asked again next time
        most = next((v for k, v in (d.get("model_info") or {}).items()
                     if k.endswith(".context_length") and isinstance(v, int)), None)
        # A model whose only choice is to think (qwen3:4b): told not to, it
        # thinks all the same, and Ollama then hands its thinking over as part
        # of the answer. Let it think, and the two come apart.
        values = (d.get("thinking") or {}).get("values") or []
        _LOCAL_INFO[key] = (most, "thinking" in (d.get("capabilities") or []),
                            True in values and False not in values)
    return _LOCAL_INFO[key]

def _estimate_tokens(messages):
    """On the high side: three letters a token where English runs to about
    four, and one each for letters outside ASCII."""
    n = 0
    for m in messages:
        text = m.get("content") or ""
        plain = sum(1 for c in text if ord(c) < 128)
        n += plain // 3 + (len(text) - plain) + 8
    return n

_LOCAL_TOO_LONG = ("This is too much text for the local model to read at once. "
                   "Use fewer results, or a model that can read more.")

def _lmstudio_context(base, model):
    """How much LM Studio loaded the model to read, when it says so."""
    try:
        for m in _local_json(base + "/api/v1/models", timeout=5).get("models") or []:
            if m.get("key") != model and model not in [
                    i.get("id") for i in m.get("loaded_instances") or []]:
                continue
            sizes = [(i.get("config") or {}).get("context_length")
                     for i in m.get("loaded_instances") or []]
            sizes = [n for n in sizes if isinstance(n, int)]
            return min(sizes) if sizes else None
    except Exception:
        pass
    return None

def _local_request(payload):
    """(address, body, kind, most tokens the answer needs) for a local call.
    Raises RuntimeError when the text can't all be read."""
    base = _local_url()
    kind = _local_kind(base)
    body = _openai_request(payload)
    answer = int(body.pop("max_tokens", 1024))
    needed = _estimate_tokens(body["messages"])
    if kind == "ollama":
        most, thinks, always = _local_info(base, body.get("model"))
        if thinks:
            answer += _LOCAL_ALWAYS_THINKS_ROOM if always else _LOCAL_THINKING_ROOM
        sizes = [min(n, most) if most else n for n in _LOCAL_CTX_SIZES]
        size = next((n for n in sizes if n >= needed + answer), None)
        if size is None:
            raise RuntimeError(_LOCAL_TOO_LONG)
        return base + "/api/chat", {
            "model": body.get("model"), "messages": body["messages"],
            "stream": bool(body.get("stream")), "think": always,
            # Refuse rather than cut: never an answer from part of the text.
            "truncate": False, "shift": False,
            "options": {"num_ctx": size, "num_predict": answer}}, kind
    answer += _LOCAL_THINKING_ROOM
    loaded = _lmstudio_context(base, body.get("model"))
    if loaded and needed + answer > loaded:
        raise RuntimeError(f"This is too much text for the local model, which is set to read {loaded} "
                           "tokens at once. Raise its context length in LM Studio, or use fewer results.")
    body["max_tokens"] = answer
    if body.get("stream"):
        body["stream_options"] = {"include_usage": True}
    return base + "/v1/chat/completions", body, kind

def _local_error_text(e):
    try: detail = e.read().decode(errors="replace")
    except Exception: detail = ""
    try:
        err = json.loads(detail)["error"]
        detail = err.get("message") if isinstance(err, dict) else err
    except Exception:
        pass
    return _local_problem(str(detail or ""), e.code)

def _local_problem(detail, code=None):
    low = detail.lower()
    if code == 413 or "context length" in low or "context size" in low or "longer than the context" in low:
        return _LOCAL_TOO_LONG
    if code == 404 and "model" in low:
        return "The local model chosen in Settings is no longer on the server. Pick another one."
    return f"The local model reported an error{f' ({code})' if code else ''}. {detail[:200]}".strip()

class _ThinkFilter:
    """Takes <think>...</think> out of a reply, however it is split up."""
    def __init__(self):
        self.held, self.inside = "", False

    def feed(self, text, last=False):
        self.held += text
        out = ""
        while True:
            tag = "</think>" if self.inside else "<think>"
            at = self.held.find(tag)
            if at >= 0:
                if not self.inside:
                    out += self.held[:at]
                self.held = self.held[at + len(tag):]
                self.inside = not self.inside
                continue
            # Keep back what may be the start of a tag.
            keep = 0 if last else next((n for n in range(len(tag) - 1, 0, -1)
                                        if self.held.endswith(tag[:n])), 0)
            cut = len(self.held) - keep
            if not self.inside:
                out += self.held[:cut]
            self.held = self.held[cut:]
            return out

def _local_piece(data, kind):
    """(text, finish reason, tokens in, tokens out) of a reply or part of one."""
    if kind == "ollama":
        return ((data.get("message") or {}).get("content") or "", data.get("done_reason"),
                int(data.get("prompt_eval_count") or 0), int(data.get("eval_count") or 0))
    u = data.get("usage") or {}
    choice = (data.get("choices") or [{}])[0] or {}
    part = choice.get("delta") or choice.get("message") or {}
    return (part.get("content") or "", choice.get("finish_reason"),
            int(u.get("prompt_tokens") or 0), int(u.get("completion_tokens") or 0))

def _local_text(payload, feature):
    try:
        url, body, kind = _local_request(payload)
        with _local_open(url, body, _LOCAL_TIMEOUT) as r:
            data = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise RuntimeError(_local_error_text(e))
    except RuntimeError:
        raise
    except Exception as e:
        raise RuntimeError(f"The local model didn't answer: {e}")
    if data.get("error"):
        err = data["error"]
        raise RuntimeError(_local_problem(str(err.get("message") if isinstance(err, dict) else err)))
    text, _why, used_in, used_out = _local_piece(data, kind)
    record_usage(payload.get("model"), feature, used_in, used_out, cost=0.0)
    text = _ThinkFilter().feed(text, last=True)
    # Some servers leave out the opening tag: what is before the end of the
    # thinking is thinking all the same.
    return text.rpartition("</think>")[2].strip()

def _lines_or_pause(ask, pause=10):
    """The lines of the reply `ask` opens, as they come, and None for each
    `pause` seconds without one: reading a long request can take a local model
    a minute, before it answers at all, and a page that hears nothing that long
    gives up."""
    q, stop = queue.Queue(), threading.Event()
    def read():
        try:
            with ask() as r:
                for line in r:
                    if stop.is_set():
                        return          # leaving closes the reply, which stops the model
                    q.put(("line", line))
            q.put(("end", None))
        except Exception as e:
            q.put(("error", e))
    threading.Thread(target=read, daemon=True).start()
    try:
        while True:
            try:
                what, value = q.get(timeout=pause)
            except queue.Empty:
                yield None
                continue
            if what == "end":
                return
            if what == "error":
                raise value
            yield value
    finally:
        stop.set()

def _local_stream(payload, feature):
    used_in = used_out = 0
    shown, why, think = False, None, _ThinkFilter()
    try:
        url, body, kind = _local_request(payload)
        for raw in _lines_or_pause(lambda: _local_open(url, body, _LOCAL_TIMEOUT)):
            if raw is None:
                yield ":keep-alive\n\n"
                continue
            line = raw.decode("utf-8", errors="replace").strip()
            if kind == "openai":
                if not line.startswith("data:"):
                    continue
                line = line[5:].strip()
                if line == "[DONE]":
                    break
            try: data = json.loads(line)
            except Exception: continue
            if data.get("error"):
                err = data["error"]
                yield _sse({"type": "error", "text": _local_problem(
                    str(err.get("message") if isinstance(err, dict) else err))})
                why = "error"
                break
            text, finish, n_in, n_out = _local_piece(data, kind)
            used_in, used_out, why = n_in or used_in, n_out or used_out, finish or why
            text = think.feed(text)
            if text:
                shown = shown or bool(text.strip())
                yield _sse({"type": "chunk", "text": text})
        if why != "error":
            text = think.feed("", last=True)
            if text:
                shown = shown or bool(text.strip())
                yield _sse({"type": "chunk", "text": text})
            if not shown:
                yield _sse({"type": "error", "text": "The local model gave no answer. "
                                                     "Try again, or pick another model in Settings."})
            elif why == "length":
                yield _sse({"type": "chunk", "text": "\n\n*The model ran out of room: this answer is cut short.*"})
    except urllib.error.HTTPError as e:
        yield _sse({"type": "error", "text": _local_error_text(e)})
    except RuntimeError as e:
        yield _sse({"type": "error", "text": str(e)})
    except Exception as e:
        yield _sse({"type": "error", "text": f"The local model didn't answer: {e}"})
    finally:
        if used_in or used_out:
            record_usage(payload.get("model"), feature, used_in, used_out, cost=0.0)
    yield _sse({"type": "done"})

def ai_text(payload, timeout=30, feature="other"):
    """One non-streaming call; returns the reply text. Raises RuntimeError."""
    if not ai_ready():
        raise RuntimeError(_not_ready_message())
    if ai_over_cap():
        raise RuntimeError(_over_cap_message())
    if ai_provider() == "local":
        return _local_text(payload, feature)
    try:
        with _ai_open(payload, timeout) as r:
            data = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise RuntimeError(_api_error_text(e))
    except Exception as e:
        raise RuntimeError(f"{_provider()['label']} request failed: {e}")
    used_in, used_out, cache_write, cache_read, cost = _ai_usage(data)
    record_usage(payload.get("model"), feature, used_in, used_out,
                 cache_write, cache_read, cost=cost)
    if _ai_refused(data):
        raise RuntimeError("The model declined this request.")
    return _ai_reply_text(data)

def ai_stream(payload, timeout=120, feature="other"):
    """
    Stream one call as our own SSE events: {"type":"chunk"} per text delta,
    {"type":"error"} on failure, and always a final {"type":"done"}.
    """
    if not ai_ready():
        yield _sse({"type": "error", "text": _not_ready_message()})
        yield _sse({"type": "done"})
        return
    if not CONFIG.get("ai_enabled", True):
        yield _sse({"type": "error", "text": "AI features are turned off. Turn them on under AI in the bottom bar."})
        yield _sse({"type": "done"})
        return
    if ai_over_cap():
        yield _sse({"type": "error", "text": _over_cap_message()})
        yield _sse({"type": "done"})
        return
    payload = dict(payload, stream=True)
    if ai_provider() == "local":
        yield from _local_stream(payload, feature)
        return
    # The tokens are reported in two places: the input count when the message
    # starts, the output count as it ends.
    used_in = used_out = used_cache_write = used_cache_read = 0
    cost = None
    try:
        try:
            with _ai_open(payload, timeout) as r:
                for raw in r:
                    line = raw.decode("utf-8", errors="replace").strip()
                    if not line.startswith("data:"):
                        continue
                    body = line[5:].strip()
                    if body == "[DONE]":          # OpenRouter's end of the stream
                        break
                    try: ev = json.loads(body)
                    except Exception: continue
                    if ai_provider() == "openrouter":
                        # OpenRouter's stream is OpenAI's: the text sits in
                        # choices[].delta.content, and the usage comes in the
                        # last message, which carries no choices.
                        if ev.get("error"):
                            msg = (ev["error"] or {}).get("message") or "The AI service reported an error."
                            yield _sse({"type": "error", "text": msg})
                            break
                        for ch in ev.get("choices") or []:
                            text = (ch.get("delta") or {}).get("content")
                            if text:
                                yield _sse({"type": "chunk", "text": text})
                            if ch.get("finish_reason") == "content_filter":
                                yield _sse({"type": "error", "text": "The model declined this request."})
                        u = ev.get("usage") or {}
                        if u:
                            details = u.get("prompt_tokens_details") or {}
                            used_in = int(u.get("prompt_tokens") or used_in)
                            used_out = int(u.get("completion_tokens") or used_out)
                            used_cache_write = int(details.get("cache_write_tokens") or used_cache_write)
                            used_cache_read = int(details.get("cached_tokens") or used_cache_read)
                            if isinstance(u.get("cost"), (int, float)):
                                cost = float(u["cost"])
                        continue
                    kind = ev.get("type")
                    if kind == "message_start":
                        u0 = ((ev.get("message") or {}).get("usage") or {})
                        used_in = u0.get("input_tokens", 0)
                        used_cache_write = u0.get("cache_creation_input_tokens", 0)
                        used_cache_read = u0.get("cache_read_input_tokens", 0)
                    elif kind == "message_delta":
                        used_out = (ev.get("usage") or {}).get("output_tokens", used_out)
                    if kind == "content_block_delta":
                        delta = ev.get("delta") or {}
                        if delta.get("type") == "text_delta" and delta.get("text"):
                            yield _sse({"type": "chunk", "text": delta["text"]})
                    elif kind == "message_delta":
                        if (ev.get("delta") or {}).get("stop_reason") == "refusal":
                            yield _sse({"type": "error", "text": "The model declined this request."})
                    elif kind == "error":
                        msg = (ev.get("error") or {}).get("message") or "The AI service reported an error."
                        yield _sse({"type": "error", "text": msg})
                        break
        except urllib.error.HTTPError as e:
            yield _sse({"type": "error", "text": _api_error_text(e)})
        except Exception as e:
            yield _sse({"type": "error", "text": f"Request failed: {e}"})
    finally:
        # Counted however the stream ends: a page that stops it (Stop, or
        # closing Explain) closes this generator at a yield, and what was
        # already spent must still reach the meter and the limit (the sweep,
        # 20 Oct: it never did).
        if used_in or used_out or used_cache_read or used_cache_write:
            record_usage(payload.get("model"), feature, used_in, used_out,
                         used_cache_write, used_cache_read, cost=cost)
    yield _sse({"type": "done"})

def ai_oneliner(title, abstract):
    if not ai_active() or not abstract:
        return None
    prompt = (f"Title: {title}\n\nAbstract: {abstract}\n\n"
              "In exactly one sentence (≤25 words), state the key finding. Use only the abstract, "
              "and be exactly as certain as it is, no more and no less. If it reports one patient or "
              "a small series, say so. No preamble, and don't count the words.")
    try:
        text = ai_text({"model": _ai_model("fast"), "max_tokens": 80,
                        "messages": [{"role": "user", "content": prompt}]},
                       feature="summaries")
        return re.sub(r"\s*[(\[]\s*\d+\s+words?\s*[)\]]\.?\s*$", "", text or "", flags=re.I) or None
    except Exception:
        # one-liners fail silently (don't spam errors per article); synthesis surfaces them
        return None

_SYNTHESIS_ABSTRACTS = 60000          # characters of abstracts in one synthesis
_SYNTHESIS_ABSTRACTS_LOCAL = 30000    # a local model reads less at once
_SYNTHESIS_ABSTRACT_LEAST = 400       # each abstract gets this much, however many there are

def _fit_abstracts(abstracts, room):
    """The abstracts, whole if they fit in `room` characters together; else the
    longest are cut, and say so."""
    most = max(map(len, abstracts), default=0)
    if sum(map(len, abstracts)) > room:
        most, left = 0, room
        for i, n in enumerate(sorted(map(len, abstracts))):
            share = left // (len(abstracts) - i)
            if n > share:
                most = share
                break
            left -= n
        most = max(most, _SYNTHESIS_ABSTRACT_LEAST)
    return [t if len(t) <= most else t[:most] + " [cut here]" for t in abstracts]

def ai_synthesis_stream(query, articles):
    """Generator that yields SSE chunks for the synthesis."""
    if not articles:
        yield _sse({"type": "error", "text": "No articles."})
        yield _sse({"type": "done"})
        return
    parts = []
    texts = _fit_abstracts([a.get("abstract") or "" for a in articles],
                           _SYNTHESIS_ABSTRACTS_LOCAL if ai_provider() == "local"
                           else _SYNTHESIS_ABSTRACTS)
    for i, (a, text) in enumerate(zip(articles, texts), 1):
        # A one-line summary only stands in for a missing abstract: the
        # abstract itself is better evidence than what the AI made of it.
        ol = f" → {a['oneliner']}" if a.get("oneliner") and not text else ""
        flag = " [RETRACTED]" if a.get("retraction") == "retracted" else ""
        parts.append(f"[{i}] {a['title']}{flag} ({a['year']}, {a['source']})\n"
                     f"    Authors: {a.get('authors','Unknown')}{ol}\n"
                     f"    Abstract: {text or 'none'}")
    prompt = (f'Literature search query: "{query}"\n\n'
              f"{len(articles)} articles:\n\n" + "\n\n".join(parts) + "\n\n"
              "Write a comprehensive academic synthesis (3–5 paragraphs). Cover: state of evidence, "
              "key findings, consensus, controversies/gaps, clinical implications. "
              "Reference articles by [number]. Use only what is written above: no outside knowledge, "
              "and no claim, number, method or cause that the cited abstract doesn't state. Where an "
              "abstract hedges, hedge. Say which findings come from one patient, a small series or a "
              "review. If the articles don't settle a point, say so."
              # Said only when one is: told of it otherwise, a model called a sound paper retracted.
              + (" Do not rely on any article marked [RETRACTED]; "
                 "if one is relevant, say that it was retracted."
                 if any(a.get("retraction") == "retracted" for a in articles) else ""))
    yield from ai_stream({"model": _ai_model("main"), "max_tokens": 2000, **_NO_THINKING,
                          "messages": [{"role": "user", "content": prompt}]},
                         timeout=120, feature="syntheses")

def ai_explain_stream(article):
    note = ("\nNOTE: this paper has been RETRACTED. Say so first, and treat its findings accordingly.\n"
            if article.get("retraction") == "retracted" else "")
    prompt = (f"Title: {article['title']}\nAuthors: {article.get('authors','Unknown')}\n"
              f"Year: {article.get('year','n.d.')}\nAbstract: {article.get('abstract') or 'No abstract.'}\n"
              f"{note}\n"
              "Explain this paper for a medical professional. Cover:\n"
              "1. Research question and why it matters\n2. Methodology\n"
              "3. Main findings\n4. Limitations and biases\n5. Clinical implications\n\n"
              "You have only the abstract. Use only what it says: don't guess the study design, "
              "numbers, mechanisms, limitations or advice. Where it says nothing on a point, write "
              "\"Not stated in the abstract.\" Keep its caution, and say if it is one patient or a "
              "small series. Offer no surgical or treatment advice of your own.")
    yield from ai_stream({"model": _ai_model("main"), "max_tokens": 1500, **_NO_THINKING,
                          "messages": [{"role": "user", "content": prompt}]},
                         timeout=120, feature="explanations")

# ══════════════════════════════════════════════════════════════════════════════
#  AI ASSISTANT  (content-aware clinical chat, grounded in current results)
# ══════════════════════════════════════════════════════════════════════════════

def _articles_context(articles, limit=80, abstract_chars=200):
    """Build a compact text digest of the current results for grounding.

    Every loaded result is listed (up to `limit`) so the assistant can answer
    "which of these…" about the whole list, not just the first page. Each
    line is title + one-liner; the abstract excerpt is only a fallback when no
    one-liner exists. The block is prompt-cached, so later turns in the same
    conversation read it at a fraction of the cost.
    """
    if not articles:
        return "(No search results are currently loaded.)"
    parts = []
    for i, a in enumerate(articles[:limit], 1):
        line = f"[{i}] {a.get('title','')} ({a.get('year','n.d.')}, {a.get('journal','')})"
        if a.get("pub_types"):
            line += f" — {', '.join(a['pub_types'])}"
        if a.get("retraction") == "retracted":
            line += " — RETRACTED"
        if a.get("oneliner"):
            line += f"\n    → {a['oneliner']}"
        elif abstract_chars > 0 and a.get("abstract"):
            line += f"\n    Abstract: {(a.get('abstract') or '')[:abstract_chars]}"
        parts.append(line)
    extra = f"\n\n(+{len(articles)-limit} more results not shown)" if len(articles) > limit else ""
    return "\n\n".join(parts) + extra

ASSISTANT_SYSTEM = (
    "You are a clinical research assistant inside MedSearch, a medical literature "
    "search tool used by physicians and researchers. You help interpret evidence, "
    "answer clinical and scientific questions, and suggest directions for further "
    "inquiry.\n\n"
    "When the user's current search results are provided, ground your answers in "
    "them and cite specific papers by their bracket number, e.g. [3]. If you need "
    "the full abstract of a specific paper to answer well, tell the user to click "
    "'Explain' on that card. If the results don't contain the answer, say so "
    "plainly and answer from general medical knowledge, making clear you're doing so.\n\n"
    "Be accurate, concise, and appropriately cautious. Default to 2-4 short "
    "paragraphs; expand only if asked. Note important uncertainties or "
    "contraindications. You are an aid to clinical reasoning, not a substitute for "
    "professional judgment; do not give individualized treatment directives for "
    "specific patients."
)

def assistant_chat_stream(messages, query, articles):
    """Stream a chat completion grounded in current results. `messages` is the
    running conversation [{role, content}, ...] from the client.

    The article context sits in its own cached system block, so subsequent
    turns in the same conversation pay ~10x less for it.
    """
    context = _articles_context(articles)
    system_blocks = [
        {"type": "text", "text": ASSISTANT_SYSTEM},
        {"type": "text",
         "text": f"=== CURRENT SEARCH ===\nQuery: {query or '(none)'}\nResults currently loaded:\n{context}",
         "cache_control": {"type": "ephemeral"}},
    ]
    yield from ai_stream({"model": _ai_model("main"), "max_tokens": 1024, **_NO_THINKING,
                          "system": system_blocks, "messages": messages},
                         timeout=120, feature="questions")

def assistant_suggestions(query, articles):
    """Generate 3-4 short follow-up questions based on the current search."""
    if not ai_active() or not query:
        return []
    context = _articles_context(articles, limit=8, abstract_chars=0)
    prompt = (
        f'A clinician searched for: "{query}"\n\n'
        f"These results are loaded:\n{context}\n\n"
        "Suggest exactly 4 concise follow-up questions the clinician might want to "
        "ask about this evidence (comparisons, mechanisms, dosing, contraindications, "
        "gaps, guidelines, etc.). Each question ≤12 words, specific to this topic. "
        "Respond ONLY with a JSON array of 4 strings, nothing else."
    )
    try:
        text = ai_text({"model": _ai_model("fast"), "max_tokens": 250,
                        "messages": [{"role": "user", "content": prompt}]},
                       feature="suggestions")
        text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
        arr = json.loads(text)
        if isinstance(arr, list):
            return [str(q).strip() for q in arr if str(q).strip()][:4]
    except Exception:
        pass
    return []

# ══════════════════════════════════════════════════════════════════════════════
#  MESH
# ══════════════════════════════════════════════════════════════════════════════

def get_mesh(query):
    suggestions = []
    # ESpell only answers in XML (a retmode=json request still gets XML back),
    # so it is parsed as XML. Only offered when it actually changes the query.
    body, _ = http_get(f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/espell.fcgi"
                       f"?db=pubmed&term={urllib.parse.quote(query)}", timeout=8)
    if body:
        try:
            corrected = (ET.fromstring(body).findtext("CorrectedQuery") or "").strip()
            if corrected and corrected.lower() != query.lower():
                suggestions.append({"type": "spelling", "text": corrected})
        except Exception:
            pass
    mesh_data, _ = fetch_json(f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
                               f"?db=mesh&term={urllib.parse.quote(query)}&retmax=5&retmode=json")
    ids = ((mesh_data or {}).get("esearchresult") or {}).get("idlist") or []
    if ids:
        # efetch on db=mesh only returns plain text, so the headings are read
        # from esummary's JSON instead (first entry of ds_meshterms).
        summ, _ = fetch_json(f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"
                             f"?db=mesh&id={','.join(ids[:5])}&retmode=json")
        res = (summ or {}).get("result") or {}
        for uid in res.get("uids") or []:
            terms = (res.get(uid) or {}).get("ds_meshterms") or []
            if terms:
                suggestions.append({"type": "mesh", "text": terms[0]})
    return suggestions

# ══════════════════════════════════════════════════════════════════════════════
#  CITATION GRAPH  (OpenCitations COCI API + Crossref title resolution)
# ══════════════════════════════════════════════════════════════════════════════

def _crossref_meta(doi):
    """Resolve a DOI to {title, year, authors} via Crossref. Returns None on failure."""
    if not doi: return None
    url = f"https://api.crossref.org/works/{urllib.parse.quote(doi)}"
    ua = "MedSearch/1.0" + (f" (mailto:{_contact_email()})" if _contact_email() else "")
    data, status = fetch_json(url, headers={"User-Agent": ua})
    if not data or status != 200:
        return None
    msg = data.get("message", {})
    title_list = msg.get("title", [])
    title = title_list[0] if title_list else "(title unavailable)"
    year = _crossref_year(msg)
    # Authors (first 2)
    authors = []
    for a in msg.get("author", [])[:2]:
        fam = a.get("family",""); given = a.get("given","")
        if fam:
            authors.append(f"{fam}{' '+given[0]+'.' if given else ''}")
    n = len(msg.get("author", []))
    author_str = "; ".join(authors) + (" et al." if n > 2 else "")
    journal = (msg.get("container-title") or [""])[0]
    return {"doi": doi, "title": title, "year": year,
            "authors": author_str, "journal": journal}

def _resolve_dois(dois, limit=12):
    """Resolve up to `limit` DOIs to metadata, in parallel for speed."""
    dois = [d for d in dois if d][:limit]
    out = []
    if not dois: return out
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        futures = {ex.submit(_crossref_meta, d): d for d in dois}
        for fut in concurrent.futures.as_completed(futures):
            try:
                meta = fut.result()
                if meta: out.append(meta)
            except Exception:
                pass
    return out

def _doi_from_ids(field):
    """OpenCitations v2 lists every id of a work in one string
    ("omid:br/06… doi:10.1/x pmid:123"); return the DOI part, or ""."""
    for tok in (field or "").split():
        if tok.startswith("doi:"):
            return tok[4:]
    return ""

def get_citation_graph(doi, cap=12, cit_cap=None):
    """
    Returns {references:[...], citations:[...], counts:{...}} for a DOI.
    references = works this paper cites; citations = works citing this paper.
    Titles resolved via Crossref (capped for speed; cit_cap caps the citing
    side separately, 0 when the caller resolves them itself).
    """
    # The v1 COCI API now only redirects; v2 is the live index.
    base = "https://api.opencitations.net/index/v2"
    result = {"references": [], "citations": [],
              "ref_total": 0, "cit_total": 0, "doi": doi}
    if not doi:
        return result
    headers = {"User-Agent": "MedSearch/1.0"}
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        ref_f = ex.submit(fetch_json, f"{base}/references/doi:{urllib.parse.quote(doi)}", headers, 20)
        cit_f = ex.submit(fetch_json, f"{base}/citations/doi:{urllib.parse.quote(doi)}", headers, 20)
        ref_data, _ = ref_f.result()
        cit_data, cit_status = cit_f.result()

    ref_dois, cit_dois = [], []
    if isinstance(ref_data, list):
        result["ref_total"] = len(ref_data)
        ref_dois = [d for d in (_doi_from_ids(r.get("cited")) for r in ref_data) if d]
    if isinstance(cit_data, list):
        result["cit_total"] = len(cit_data)
        cit_dois = [d for d in (_doi_from_ids(r.get("citing")) for r in cit_data) if d]
    else:
        # Said, so the window can tell "OpenCitations is down" from "nobody cites it".
        result["cit_error"] = f"OpenCitations did not answer (HTTP {cit_status or 'no answer'})."
    # Every citing DOI, not only the resolved ones: the window merges them with
    # the PubMed and Scopus lists and counts the union.
    result["cit_dois"] = cit_dois

    result["references"] = _resolve_dois(ref_dois, limit=cap)
    result["citations"]  = _resolve_dois(cit_dois, limit=cap if cit_cap is None else cit_cap)
    return result

# ══════════════════════════════════════════════════════════════════════════════
#  SEARCH FUNCTIONS  (return list of article dicts, no printing)
# ══════════════════════════════════════════════════════════════════════════════

def within_range(year_str, y_from, y_to):
    if not y_from and not y_to: return True
    try:
        y = int(str(year_str)[:4])
        if y_from and y < y_from: return False
        if y_to   and y > y_to:   return False
        return True
    except Exception: return True

def _pubmed_year(art_el):
    """Extract a 4-digit year from PubDate, handling <Year> and <MedlineDate>."""
    pd = art_el.find(".//Journal/JournalIssue/PubDate")
    if pd is None:
        return "n.d."
    y = pd.find("Year")
    if y is not None and y.text:
        return y.text
    md = pd.find("MedlineDate")   # e.g. "2020 Jan-Feb" or "1998-1999"
    if md is not None and md.text:
        m = re.search(r"\d{4}", md.text)
        if m: return m.group(0)
    return "n.d."

# Detect whether the user typed a "power query" (operators / field tags / quotes)
_PM_OPERATOR_RE = re.compile(r'\b(AND|OR|NOT)\b')          # Boolean operators (uppercase)
_PM_FIELDTAG_RE = re.compile(r'\[[a-zA-Z/ ]+\]')           # field tags like [tiab], [mesh], [au]
def is_power_query(q):
    """True if the query uses Boolean operators, field tags, or quoted phrases."""
    if _PM_OPERATOR_RE.search(q): return True
    if _PM_FIELDTAG_RE.search(q): return True
    if '"' in q: return True
    return False

def build_pubmed_term(query, strict=True):
    """
    Power query (operators/tags/quotes) → pass through verbatim, always.
        The user has taken explicit control; the strict flag is ignored.
    Strict (default) → AND the words together, each tagged [tiab] (title/abstract),
        so results are papers actually ABOUT the terms — not tangential MeSH-tree
        matches. e.g. 'glioblastoma temozolomide resistance'
                   → glioblastoma[tiab] AND temozolomide[tiab] AND resistance[tiab]
    Broad (opt-in) → bare terms; PubMed's Automatic Term Mapping expands to MeSH +
        synonyms (the pubmed.gov default). Wider recall, more drift.
    """
    q = query.strip()
    if is_power_query(q):
        return q
    if not strict:
        return q   # broad: let ATM expand freely
    # Strict: split into words, tag each [tiab], AND them.
    # Keep short multi-word as-is if only one token.
    words = [w for w in re.split(r'\s+', q) if w]
    if len(words) <= 1:
        return f"{q}[tiab]" if q else q
    return " AND ".join(f"{w}[tiab]" for w in words)

# PubMed publication types worth showing on a card, strongest evidence first.
# Everything else PubMed lists ("Journal Article", "Research Support, …") is
# noise for a clinician scanning results.
_PUB_TYPE_BADGES = [
    ("Meta-Analysis",                 "Meta-analysis"),
    ("Systematic Review",             "Systematic review"),
    ("Practice Guideline",            "Guideline"),
    ("Guideline",                     "Guideline"),
    ("Randomized Controlled Trial",   "RCT"),
    ("Clinical Trial, Phase IV",      "Clinical trial"),
    ("Clinical Trial, Phase III",     "Clinical trial"),
    ("Clinical Trial, Phase II",      "Clinical trial"),
    ("Clinical Trial, Phase I",       "Clinical trial"),
    ("Controlled Clinical Trial",     "Clinical trial"),
    ("Clinical Trial",                "Clinical trial"),
    ("Observational Study",           "Observational"),
    ("Review",                        "Review"),
    ("Case Reports",                  "Case report"),
    ("Preprint",                      "Preprint"),
]

def _pub_type_badges(raw_types):
    # Europe PMC writes some of PubMed's names in lower case ("review").
    raw = {t.lower() for t in raw_types}
    out = []
    for name, badge in _PUB_TYPE_BADGES:
        if name.lower() in raw and badge not in out:
            out.append(badge)
    return out

def _article(**fields):
    """One result, with every key the UI and the exporters rely on."""
    a = {"title": "No title", "authors": "", "author_list": [], "year": "n.d.",
         "journal": "", "quartile": None, "doi": None, "pmid": None,
         "abstract": "", "source": "", "access_kind": None, "access_link": None,
         "scihub": None, "oneliner": None, "pub_types": [], "retraction": None,
         # A book or a chapter: {"kind": "book" | "chapter", "title" (the book's),
         # "publisher", "place", "isbn": [...], "editors": [...], "bookshelf"
         # (its NCBI Bookshelf id, or None)}. None for everything else.
         "book": None,
         # The languages it is written in, as two-letter codes, when its
         # source says; [] when it doesn't.
         "languages": []}
    a.update(fields)
    if a["doi"] and not a["scihub"]:
        a["scihub"] = scihub_links(a["doi"])
    if a["journal"] and a["quartile"] is None:
        a["quartile"] = get_quartile(a["journal"])
    return a

def _short_authors(names, n=3):
    return "; ".join(names[:n]) + (" et al." if len(names) > n else "")

# ══════════════════════════════════════════════════════════════════════════════
#  AUTHOR AND INSTITUTION  (a search narrowed to a person, or to a place)
# ══════════════════════════════════════════════════════════════════════════════
# Picked from OpenAlex's suggestions, an author brings OpenAlex's ids for that
# person and their ORCID, and an institution its OpenAlex id and the names it
# goes by. Typed and not picked, either is the words as written (his choice,
# 2 Oct 2026). OpenAlex matches a picked one exactly; every other source by
# name, and by ORCID where it keeps them, so a paper that writes the name
# differently is missed there. A source that keeps no authors or no
# affiliations says so (_cannot) rather than answer without the filter.

_ORCID_RE = re.compile(r"^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$")
_OPENALEX_ID = {"author": re.compile(r"^A\d{1,12}$"), "institution": re.compile(r"^I\d{1,12}$")}
# Words that belong to the family name before it: "van Gogh", "de la Cruz".
_NAME_PARTICLES = {"van", "von", "der", "den", "de", "del", "della", "dei", "degli", "di", "da",
                   "dos", "das", "do", "du", "le", "la", "ter", "ten", "bin", "al", "el"}
_INSTITUTION_NAMES = {}     # OpenAlex id -> the names it goes by (a free lookup)
_INSTITUTION_UNKNOWN = {}   # OpenAlex id -> when the lookup last failed (time.monotonic)
_INSTITUTION_RETRY = 300    # seconds before a failed lookup is tried again

def _query_safe(text):
    """Text that can sit inside any source's query: no quotes or brackets."""
    return " ".join(re.sub(r'["()\[\]{}<>]', " ", str(text or "")).split())[:200]

def _name_parts(name):
    """(family, given) of a person's name, written any of the usual ways:
    "Doe, Jane A.", "Jane A. Doe", or PubMed's "Doe JA"."""
    name = " ".join(name.split())
    if "," in name:
        family, _, given = name.partition(",")
        return family.strip(), given.strip()
    words = name.split(" ")
    if len(words) > 1 and re.fullmatch(r"(?:[A-Z]\.?){1,3}", words[-1]):
        return " ".join(words[:-1]), words[-1]
    i = len(words) - 1
    while i > 0 and words[i - 1].lower() in _NAME_PARTICLES:
        i -= 1
    return " ".join(words[i:]), " ".join(words[:i])

def _institution_names(oid, name):
    """The names an OpenAlex institution goes by: its own first, then the
    others it lists (up to six). Only the given name if OpenAlex can't say."""
    if oid in _INSTITUTION_NAMES:
        return _INSTITUTION_NAMES[oid]
    # Every search waits for this lookup, so a failed one is not tried again
    # for a few minutes, and no lookup waits long.
    if time.monotonic() - _INSTITUTION_UNKNOWN.get(oid, -_INSTITUTION_RETRY) < _INSTITUTION_RETRY:
        return [name]
    try:
        inst = _openalex_get(f"/institutions/{oid}",
                             {"select": "display_name,display_name_alternatives"}, timeout=6)
    except Exception:
        _INSTITUTION_UNKNOWN[oid] = time.monotonic()
        return [name]                       # not kept: asked again later
    names = []
    for n in [name, inst.get("display_name")] + list(inst.get("display_name_alternatives") or []):
        n = _query_safe(n)
        if len(n) >= 4 and n.lower() not in {m.lower() for m in names}:
            names.append(n)
    _INSTITUTION_NAMES[oid] = names[:6] or [name]
    return _INSTITUTION_NAMES[oid]

def _openalex_short(value):
    return str(value or "").strip().rstrip("/").rsplit("/", 1)[-1]

def people_filter(author=None, institution=None):
    """
    The author and institution a search is narrowed to, checked and ready for
    every source: {"author": {...}, "institution": {...}} with either missing,
    or None when neither is set. Each is a name as typed, or what the window
    picked from OpenAlex's suggestions: {"name", "orcid", "openalex": [ids]}
    for an author, {"name", "openalex": id} for an institution.
    """
    out = {}
    if isinstance(author, str):
        author = {"name": author}
    if isinstance(author, dict):
        name = _query_safe(author.get("name"))
        if re.search(r"[^\W\d_]", name):
            family, given = _name_parts(name)
            orcid = _openalex_short(author.get("orcid")).upper()
            ids = [_openalex_short(i) for i in author.get("openalex") or [] if isinstance(i, str)]
            out["author"] = {
                "name": name, "family": family or name, "given": given,
                "initial": next((c.upper() for c in given if c.isalpha()), ""),
                "orcid": orcid if _ORCID_RE.match(orcid) else None,
                "openalex": [i for i in ids if _OPENALEX_ID["author"].match(i)][:20]}
    if isinstance(institution, str):
        institution = {"name": institution}
    if isinstance(institution, dict):
        name = _query_safe(institution.get("name"))
        if re.search(r"[^\W\d_]", name):
            oid = _openalex_short(institution.get("openalex"))
            oid = oid if _OPENALEX_ID["institution"].match(oid) else None
            out["institution"] = {"name": name, "openalex": oid,
                                  "names": _institution_names(oid, name) if oid else [name]}
    return out or None

# ── LANGUAGES ────────────────────────────────────────────────────────────────
# The languages a search can be narrowed to, by their two-letter (ISO 639-1)
# code, which OpenAlex and Google Books use: (name, the three letters MEDLINE
# and library catalogues use (PubMed [la], Europe PMC LANG, Open Library),
# and the other three-letter form some records carry).
LANGUAGES = {
    "en": ("English", "eng", "eng"), "it": ("Italian", "ita", "ita"),
    "de": ("German", "ger", "deu"), "fr": ("French", "fre", "fra"),
    "es": ("Spanish", "spa", "spa"), "pt": ("Portuguese", "por", "por"),
    "nl": ("Dutch", "dut", "nld"), "sv": ("Swedish", "swe", "swe"),
    "da": ("Danish", "dan", "dan"), "no": ("Norwegian", "nor", "nor"),
    "fi": ("Finnish", "fin", "fin"), "pl": ("Polish", "pol", "pol"),
    "cs": ("Czech", "cze", "ces"), "hu": ("Hungarian", "hun", "hun"),
    "ro": ("Romanian", "rum", "ron"), "el": ("Greek", "gre", "ell"),
    "ru": ("Russian", "rus", "rus"), "uk": ("Ukrainian", "ukr", "ukr"),
    "tr": ("Turkish", "tur", "tur"), "ar": ("Arabic", "ara", "ara"),
    "he": ("Hebrew", "heb", "heb"), "fa": ("Persian", "per", "fas"),
    "zh": ("Chinese", "chi", "zho"), "ja": ("Japanese", "jpn", "jpn"),
    "ko": ("Korean", "kor", "kor"),
}
_LANGUAGE_CODE = {alias: code for code, (name, b, t) in LANGUAGES.items()
                  for alias in (code, b, t, name.lower())}

def language_code(value):
    """The two-letter code of a language however a record writes it ("en",
    "eng", "English", "deu"), or None when it isn't one MedSearch knows."""
    return _LANGUAGE_CODE.get(str(value or "").strip().lower())

def language_filter(given):
    """The languages a search is narrowed to, checked: known codes, each once,
    English first when it is one of them. [] means any language."""
    out = []
    for c in given if isinstance(given, list) else []:
        c = language_code(c)
        if c and c not in out:
            out.append(c)
    return (["en"] if "en" in out else []) + [c for c in out if c != "en"]

def _language_names(languages):
    names = [LANGUAGES[c][0] for c in languages]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]

def by_language(arts, languages):
    """The results in the languages asked for, English first and then in the
    order asked; a result whose source doesn't say its language is kept,
    after them. No languages asked for: the results as they are."""
    if not languages:
        return arts
    rank = {c: i for i, c in enumerate(languages)}
    kept = [a for a in arts if not a.get("languages") or any(c in rank for c in a["languages"])]
    return sorted(kept, key=lambda a: min((rank[c] for c in a.get("languages") or [] if c in rank),
                                          default=len(languages)))

# The databases that are asked for the languages themselves; the others can't
# be (Web of Science Starter has no language field, Crossref no language in a
# search), so only what their records say narrows their results.
_LANGUAGE_SOURCES = {"pubmed", "cochrane", "guidelines", "bookshelf", "europepmc", "openalex",
                     "openlibrary", "googlebooks", "scopus"}

def describe_search(query, people, languages=None):
    """The search in words, for the AI, the export and the history."""
    said = [f"{w}: {people[w]['name']}" for w in ("author", "institution") if (people or {}).get(w)]
    if languages:
        said.append(f"in {_language_names(languages)}")
    if not said:
        return query
    return f"{query} ({'; '.join(said)})" if query else "; ".join(said)

def _cannot(label, people, author=True, institution=True):
    """Raise SourceCannotAnswer when the search is narrowed in a way `label`
    can't follow: left out, not answered without the filter."""
    if not people:
        return
    which = [w for w, ok in (("author", author), ("institution", institution))
             if people.get(w) and not ok]
    if which:
        raise SourceCannotAnswer(f"{label} can't be searched by {' or '.join(which)}, "
                                 "so it was left out of this search.")

def _fold(text):
    return unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()

def _wrote(a, au):
    """Whether one of the article's authors is `au`, by family name and first
    initial: the check for a source that only ranks by an author's name."""
    family, initial = re.findall(r"[a-z]+", _fold(au["family"])), _fold(au["initial"])
    if not family:
        return True
    for person in a.get("author_list") or [a.get("authors") or ""]:
        words = re.findall(r"[a-z]+", _fold(person))
        for i in range(len(words) - len(family) + 1):
            if words[i:i + len(family)] == family:
                rest = words[:i] + words[i + len(family):]
                if not initial or any(w.startswith(initial) for w in rest):
                    return True
    return False

def _short_name(au):
    """"Doe J": the family name and the first initial, as PubMed indexes."""
    return f"{au['family']} {au['initial']}".strip()

def _either(terms):
    return terms[0] if len(terms) == 1 else "(" + " OR ".join(terms) + ")"

def _pubmed_people(people):
    out, au, inst = [], (people or {}).get("author"), (people or {}).get("institution")
    if au:
        # A name with only its initial is truncated by PubMed: "Doe J" finds Doe JA too.
        out.append(_either([f"{_short_name(au)}[au]"]
                           + ([f"{au['orcid']}[auid]"] if au["orcid"] else [])))
    if inst:
        out.append(_either([f'"{n}"[ad]' for n in inst["names"]]))
    return out

EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"

# PubMed's book records: NCBI Bookshelf's books and chapters (StatPearls,
# GeneReviews, NICE and WHO guidelines…). Bookshelf also hosts a few journals,
# whose papers PubMed files in the same "pubmed books" subset; nearly all of
# them are in MEDLINE, so leaving MEDLINE out keeps the subset to the books.
PUBMED_BOOKS = '("pubmed books"[sb] NOT medline[sb])'

def _ncbi_key_param():
    return f"&api_key={CONFIG['pubmed_api_key']}" if CONFIG.get("pubmed_api_key") else ""

def search_pubmed(query, max_r, y_from, y_to, strict=True, extra_filter=None,
                  source_label="PubMed", sort="relevance", offset=0, people=None, books=False,
                  languages=None):
    """
    PubMed. `books` says which records: False (PubMed itself) the papers only,
    the books being NCBI Bookshelf's; True the books only (NCBI Bookshelf);
    None both (Guidelines, where NICE's and WHO's are books, and Cochrane).
    """
    base = EUTILS
    kp   = _ncbi_key_param()
    dp   = (f"&mindate={y_from or 1900}/01/01&maxdate={y_to or 2099}/12/31&datetype=pdat"
            if y_from or y_to else "")
    term = build_pubmed_term(query, strict=strict)
    langs = _either([f"{LANGUAGES[c][1]}[la]" for c in languages]) if languages else None
    for extra in [extra_filter, PUBMED_BOOKS if books else None, *_pubmed_people(people), langs]:
        if extra:
            term = f"({term}) AND {extra}" if term else extra
    if books is False and term:
        term = f"({term}) NOT {PUBMED_BOOKS}"
    # sort=relevance → PubMed "Best Match"; sort=date → most recent first
    sort_param = "date" if sort == "date" else "relevance"
    data, _ = fetch_json(f"{base}/esearch.fcgi?db=pubmed&term={urllib.parse.quote(term)}"
                         f"&retstart={offset}&retmax={max_r}&sort={sort_param}&retmode=json{kp}{dp}")
    if not data:
        raise RuntimeError(f"{source_label} didn't respond. Check your connection and try again.")
    ids   = data.get("esearchresult", {}).get("idlist", [])
    total = int(data.get("esearchresult", {}).get("count", 0))
    if not ids:
        return [], total

    return enrich_access(pubmed_records(ids, source_label, y_from, y_to)), total

def pubmed_records(ids, source_label="PubMed", y_from=None, y_to=None):
    """
    Fetch PubMed records by PMID and read them into articles, in the order of
    `ids`. Shared by the search, "cited by" and the Scopus abstract fill, so a
    PubMed record looks the same whichever way it was reached. Raises, saying
    why, when PubMed does not answer; no access enrichment here.
    """
    base, kp = EUTILS, _ncbi_key_param()
    by_pmid, books = {}, {}
    # efetch by GET takes a couple of hundred ids before the URL gets too long.
    for i in range(0, len(ids), 200):
        body, _ = http_get(f"{base}/efetch.fcgi?db=pubmed&id={','.join(ids[i:i + 200])}"
                           f"&retmode=xml{kp}")
        if not body:
            raise RuntimeError(f"{source_label} returned no records. Try again in a moment.")
        try:
            root = ET.fromstring(body)
        except Exception:
            raise RuntimeError(f"{source_label} sent a response that couldn't be read.")
        for art in root.findall(".//PubmedArticle"):
            pmid_el = art.find(".//MedlineCitation/PMID")
            if pmid_el is not None and pmid_el.text:
                by_pmid[pmid_el.text] = art
        # NCBI Bookshelf's books and chapters come in a record of their own.
        for art in root.findall(".//PubmedBookArticle"):
            pmid = art.findtext("BookDocument/PMID")
            if pmid:
                books[pmid] = art

    # Keep the order of `ids` (the relevance order esearch returned)

    results = []
    for pmid in ids:
        if pmid in books:
            a = _pubmed_book(books[pmid], pmid, source_label)
            if a and within_range(a["year"], y_from, y_to):
                results.append(a)
            continue
        art = by_pmid.get(pmid)
        med = art.find(".//MedlineCitation") if art is not None else None
        art_el = med.find("Article") if med is not None else None
        if art_el is None:
            continue

        title_el = art_el.find("ArticleTitle")
        title = ("".join(title_el.itertext()).strip() if title_el is not None else "") or "No title"
        journal = art_el.findtext(".//Journal/Title") or ""
        year = _pubmed_year(art_el)
        if not within_range(year, y_from, y_to):
            continue

        names, authors = _pubmed_authors(art_el.findall(".//AuthorList/Author"))

        # Some records carry their DOI only as the article's electronic
        # location, and the DOI is what the other sources are matched on.
        doi   = next((a.text for a in art.findall(".//PubmedData/ArticleIdList/ArticleId")
                      if a.get("IdType") == "doi"), None) or \
                next((e.text for e in art_el.findall("ELocationID")
                      if e.get("EIdType") == "doi" and e.text), None)
        pmcid = next((a.text for a in art.findall(".//PubmedData/ArticleIdList/ArticleId")
                      if a.get("IdType") == "pmc"), None)

        raw_types = [pt.text or "" for pt in art_el.findall(".//PublicationTypeList/PublicationType")]
        retraction = "retracted" if "Retracted Publication" in raw_types else None
        if not retraction and any(c.get("RefType") == "ExpressionOfConcernIn"
                                  for c in med.findall(".//CommentsCorrectionsList/CommentsCorrections")):
            retraction = "concern"

        a = _article(title=title, authors=authors, author_list=names, year=year,
                     journal=journal, doi=doi, pmid=pmid,
                     abstract=_pubmed_abstract(art_el), source=source_label,
                     pub_types=_pub_type_badges(raw_types), retraction=retraction,
                     languages=_record_languages(l.text for l in art_el.findall("Language")))
        # A PMC id in the record means the full text is free in PubMed Central:
        # link its PDF directly, with no extra lookup.
        if pmcid:
            a["access_kind"], a["access_link"] = "open", _pmc_pdf_url(pmcid)
        results.append(a)
    return results

def _record_languages(values):
    """A record's languages as two-letter codes, each once, in its order."""
    return list(dict.fromkeys(filter(None, map(language_code, values))))

def _pubmed_authors(els):
    """A PubMed author list as (full names "Family, Given", the short form the
    results show: the first three as "Family, G.", then "et al.")."""
    names, short = [], []
    for au in els:
        last, fore = au.findtext("LastName"), au.findtext("ForeName")
        if last:
            names.append(f"{last}, {fore}" if fore else last)
        elif au.findtext("CollectiveName"):
            names.append(au.findtext("CollectiveName"))
    for au in els[:3]:
        last, fore = au.findtext("LastName"), au.findtext("ForeName")
        if last:
            short.append(f"{last}, {fore[0]}." if fore else last)
    return names, "; ".join(short) + (" et al." if len(names) > 3 else "")

def _pubmed_abstract(el):
    """The abstract under `el`, its labelled sections joined in order."""
    chunks = []
    for ap in el.findall(".//Abstract/AbstractText"):
        label, txt = ap.get("Label"), "".join(ap.itertext())
        chunks.append(f"{label}: {txt}" if label else txt)
    return " ".join(chunks).strip()

def _bookshelf_url(nbk):
    return f"https://www.ncbi.nlm.nih.gov/books/{nbk}/"

def _book_page(bk):
    """(where, address) of a book's own page: NCBI Bookshelf or Open Library."""
    if bk.get("bookshelf"):
        return "NCBI Bookshelf", _bookshelf_url(bk["bookshelf"])
    if bk.get("openlibrary"):
        return "Open Library", bk["openlibrary"]
    if bk.get("google"):
        return "Google Books", bk["google"]
    return None, None

def _pubmed_book(art, pmid, source_label):
    """
    One NCBI Bookshelf record (PubMed's PubmedBookArticle) as a result: a
    chapter, or a whole book when the record has no chapter title. A chapter
    shows its book's title where a paper shows its journal, and a whole book
    its publisher. Bookshelf's own copy is free to read, so it is the access
    link. None when the record holds no book at all.
    """
    doc = art.find("BookDocument")
    book = doc.find("Book") if doc is not None else None
    if book is None:
        return None
    def text(el):
        return " ".join("".join(el.itertext()).split()) if el is not None else ""
    book_title, chapter = text(book.find("BookTitle")), text(doc.find("ArticleTitle"))
    publisher = (book.findtext("Publisher/PublisherName") or "").strip()
    year = "n.d."
    for path in ("Book/PubDate", "Book/BeginningDate", "ContributionDate"):
        m = re.search(r"\d{4}", doc.findtext(f"{path}/Year") or doc.findtext(f"{path}/MedlineDate") or "")
        if m:
            year = m.group(0)
            break
    # A chapter's own authors, else the book's; the book's editors apart.
    lists = {(al.get("Type") or "authors", where): al.findall("Author")
             for where, parent in (("doc", doc), ("book", book))
             for al in parent.findall("AuthorList")}
    names, authors = _pubmed_authors(lists.get(("authors", "doc")) or lists.get(("authors", "book")) or [])
    editors, _ = _pubmed_authors(lists.get(("editors", "book")) or lists.get(("editors", "doc")) or [])
    ids = {i.get("IdType"): (i.text or "").strip() for i in doc.findall("ArticleIdList/ArticleId")}
    doi = ids.get("doi") or next((e.text.strip() for e in [*doc.findall("ELocationID"),
                                                            *book.findall("ELocationID")]
                                  if e.get("EIdType") == "doi" and e.text), None)
    nbk = ids.get("bookaccession")
    raw_types = [pt.text or "" for pt in doc.findall("PublicationType")]
    a = _article(title=chapter or book_title or "No title", authors=authors, author_list=names,
                 year=year, journal=book_title if chapter else publisher, doi=doi, pmid=pmid,
                 abstract=_pubmed_abstract(doc), source=source_label,
                 pub_types=["Book"] + _pub_type_badges(raw_types),
                 languages=_record_languages(l.text for l in doc.findall("Language")),
                 book={"kind": "chapter" if chapter else "book", "title": book_title,
                       "publisher": publisher,
                       "place": (book.findtext("Publisher/PublisherLocation") or "").strip(),
                       "isbn": list(dict.fromkeys(filter(None, (_isbn13(i.text)
                                                                for i in book.findall("Isbn"))))),
                       "editors": editors, "bookshelf": nbk})
    if nbk:
        a["access_kind"], a["access_link"] = "open", _bookshelf_url(nbk)
    return a

# DOIs per PubMed lookup. Each adds about 40 characters to the URL, and 50
# keeps a lookup comfortably inside what NCBI accepts by GET.
_DOI_BATCH = 50

def pubmed_by_dois(dois):
    """
    The PubMed records for a list of DOIs, as {doi_lowercased: article}, with
    one esearch and one efetch per 50 DOIs rather than a call per DOI. A DOI
    PubMed does not have is simply absent. Records are matched back by the DOI
    in the record itself, never by position, so a stray hit cannot land on the
    wrong paper. Raises, saying why, when PubMed does not answer.
    """
    dois = list(dict.fromkeys(d.strip() for d in dois if d and d.strip()))
    out = {}
    for i in range(0, len(dois), _DOI_BATCH):
        chunk = dois[i:i + _DOI_BATCH]
        term = " OR ".join(f'"{d}"[AID]' for d in chunk)
        data, status = fetch_json(f"{EUTILS}/esearch.fcgi?db=pubmed&term={urllib.parse.quote(term)}"
                                  f"&retmax={2 * len(chunk)}&retmode=json{_ncbi_key_param()}")
        if not data:
            raise RuntimeError(f"PubMed did not answer the DOI lookup (HTTP {status or 'no answer'}).")
        ids = data.get("esearchresult", {}).get("idlist", [])
        if not ids:
            continue
        for a in pubmed_records(ids):
            if a.get("doi"):
                out.setdefault(a["doi"].strip().lower(), a)
    return out

def fill_abstracts_from_pubmed(articles):
    """
    Give each record that came without an abstract (Scopus sends none) the one
    PubMed holds for the same DOI, in batches (see pubmed_by_dois), through the
    NCBI rate limit every other PubMed call shares. Also takes PubMed's PMID,
    retraction flag and publication types, which a Scopus record lacks.

    A record left without an abstract says why in `abstract_note`: no DOI, not
    in PubMed, in PubMed without an abstract, or PubMed could not be asked. It
    is never an error, so a PubMed outage cannot cost the Scopus results; and
    "not in PubMed" is never written when the truth is "PubMed did not answer".
    """
    by_doi = {}
    for a in articles:
        if (a.get("abstract") or "").strip():
            continue
        if not a.get("doi"):
            a["abstract_note"] = "No abstract: the record has no DOI to find it in PubMed by."
            continue
        by_doi.setdefault(a["doi"].strip().lower(), []).append(a)
    if not by_doi:
        return articles
    try:
        found = pubmed_by_dois(list(by_doi))
    except Exception as e:
        for group in by_doi.values():
            for a in group:
                a["abstract_note"] = f"No abstract: PubMed could not be asked for it. {e}"
        return articles
    for doi, group in by_doi.items():
        pm = found.get(doi)
        for a in group:
            if pm is None:
                a["abstract_note"] = "No abstract: this paper is not in PubMed."
                continue
            a["pmid"] = a.get("pmid") or pm["pmid"]
            a["retraction"] = a.get("retraction") or pm.get("retraction")
            a["pub_types"] = a.get("pub_types") or pm.get("pub_types") or []
            if pm.get("abstract"):
                a["abstract"], a["abstract_from"] = pm["abstract"], "PubMed"
                a.pop("abstract_note", None)
            else:
                a["abstract_note"] = "No abstract: PubMed has this paper, but without an abstract."
    return articles

def search_cochrane(query, max_r, y_from, y_to, strict=True, sort="relevance", offset=0,
                    people=None, languages=None):
    """
    Cochrane systematic reviews are indexed in PubMed under the journal
    'Cochrane Database of Systematic Reviews'. We search PubMed restricted to
    that journal, giving real inline results instead of a dead external link.
    """
    # [ta] = journal title abbreviation field; covers the current journal name.
    return search_pubmed(query, max_r, y_from, y_to, strict=strict,
                         extra_filter='"Cochrane Database Syst Rev"[ta]',
                         source_label="Cochrane", sort=sort, offset=offset, people=people,
                         books=None, languages=languages)

def search_guidelines(query, max_r, y_from, y_to, strict=True, sort="relevance", offset=0,
                      people=None, languages=None):
    # Clinical practice guidelines: PubMed restricted to guideline publication
    # types. Captures national/society guidelines from many countries; NICE's
    # and WHO's are NCBI Bookshelf books, so books are asked for too.
    return search_pubmed(query, max_r, y_from, y_to, strict=strict,
                         extra_filter='(Guideline[ptyp] OR "Practice Guideline"[ptyp])',
                         source_label="Guidelines", sort=sort, offset=offset, people=people,
                         books=None, languages=languages)

def search_bookshelf(query, max_r, y_from, y_to, strict=True, sort="relevance", offset=0,
                     people=None, languages=None):
    # NCBI Bookshelf's books and chapters (StatPearls, GeneReviews, NICE and
    # WHO guidelines, health technology assessments…), through PubMed, which
    # indexes them: the same search, years and filters as PubMed.
    return search_pubmed(query, max_r, y_from, y_to, strict=strict,
                         source_label="NCBI Bookshelf", sort=sort, offset=offset, people=people,
                         books=True, languages=languages)

def _arxiv_author(au):
    """arXiv keeps names as written ("Jane A. Doe"): the family name, and the
    first given name when it is spelt out (an initial alone matches anyone's)."""
    term = "au:" + "_".join(re.findall(r"[^\W\d_]+", au["family"]))
    first = (au["given"].split() or [""])[0]
    return term + (f" AND au:{first}" if len(first) > 1 and first.isalpha() else "")

def search_arxiv(query, max_r, y_from, y_to, sort="relevance", offset=0, people=None):
    _cannot("arXiv", people, institution=False)
    au = (people or {}).get("author")
    search = f"all:{urllib.parse.quote(query)}"
    if au:
        search = urllib.parse.quote(f"(all:{query}) AND {_arxiv_author(au)}"
                                    if query.strip() else _arxiv_author(au), safe=":")
    # sortBy=relevance ↔ submittedDate (most recent first)
    sort_by = "submittedDate" if sort == "date" else "relevance"
    body, _ = http_get(f"https://export.arxiv.org/api/query?search_query="
                       f"{search}&start={offset}&max_results={max_r}"
                       f"&sortBy={sort_by}&sortOrder=descending", timeout=20)
    if not body:
        raise RuntimeError("arXiv didn't respond. Try again in a moment.")
    arts = _arxiv_articles(body, y_from, y_to)
    return ([a for a in arts if _wrote(a, au)] if au else arts), 0

def arxiv_by_ids(ids):
    """The arXiv papers with these arXiv ids (e.g. 2101.00001), as articles."""
    body, _ = http_get(f"https://export.arxiv.org/api/query?id_list="
                       f"{urllib.parse.quote(','.join(ids))}&max_results={len(ids)}", timeout=20)
    if not body:
        raise RuntimeError("arXiv didn't respond. Try again in a moment.")
    return _arxiv_articles(body)

def _arxiv_articles(body, y_from=None, y_to=None):
    """The entries of an arXiv API answer, as articles."""
    ns = {"a": "http://www.w3.org/2005/Atom"}
    try:
        root = ET.fromstring(body)
    except Exception:
        raise RuntimeError("arXiv sent a response that couldn't be read.")
    results = []
    for e in root.findall("a:entry", ns):
        # One malformed entry must not cost the whole source.
        try:
            year  = (e.findtext("a:published", "", ns) or "")[:4] or "n.d."
            if not within_range(year, y_from, y_to):
                continue
            title = " ".join((e.findtext("a:title", "", ns) or "").split()) or "No title"
            names = [n for n in (a.findtext("a:name", "", ns).strip()
                                 for a in e.findall("a:author", ns)) if n]
            arxiv_id = (e.findtext("a:id", "", ns) or "").strip()
            results.append(_article(
                title=title, authors=_short_authors(names), author_list=names,
                year=year, journal="arXiv",
                abstract=(e.findtext("a:summary", "", ns) or "").strip(),
                source="arXiv", access_kind="open" if arxiv_id else "none",
                access_link=arxiv_id.replace("/abs/", "/pdf/") or None,
                pub_types=["Preprint"]))
        except Exception:
            continue
    return results

def _ctgov_people(people):
    """A trial's people are its overall officials; its places are the lead
    sponsor and the sites."""
    out, au, inst = [], (people or {}).get("author"), (people or {}).get("institution")
    if au:
        out.append(f'AREA[OverallOfficialName]"{au["family"]}"')
    if inst:
        out.append(_either([f'AREA[{field}]"{n}"' for n in inst["names"]
                            for field in ("LeadSponsorName", "LocationFacility")]))
    return out

def search_clinicaltrials(query, max_r, y_from, y_to, sort="relevance", offset=0, people=None):
    term = query
    if people:
        term = " AND ".join(([f"({query})"] if query.strip() else []) + _ctgov_people(people))
    # ClinicalTrials v2: default ordering is relevance; LastUpdatePostDate:desc
    # gives most-recently-updated first.
    sort_p = "&sort=LastUpdatePostDate%3Adesc" if sort == "date" else ""
    # The v2 API paginates by opaque token, not numeric offset, so for "load
    # more" we over-fetch (offset+max_r, max 1000) and skip the first `offset`.
    data, status = fetch_json(f"https://clinicaltrials.gov/api/v2/studies"
                              f"?query.term={urllib.parse.quote(term)}"
                              f"&pageSize={min(max_r + offset, 1000)}&format=json{sort_p}")
    if not data:
        raise RuntimeError(f"ClinicalTrials.gov didn't respond (HTTP {status or 'no answer'}).")
    results = []
    for study in (data.get("studies") or [])[offset:]:
        proto  = study.get("protocolSection", {})
        id_mod = proto.get("identificationModule", {})
        sm     = proto.get("statusModule", {})
        phases = proto.get("designModule", {}).get("phases", ["N/A"])
        phase  = ", ".join(phases) if isinstance(phases, list) else str(phases)
        nct    = id_mod.get("nctId", "N/A")
        start  = sm.get("startDateStruct", {}).get("date", "")
        year   = start[:4] if start else "n.d."
        if not within_range(year, y_from, y_to):
            continue
        results.append(_article(
            title=id_mod.get("briefTitle", "No title"), authors="ClinicalTrials.gov",
            year=year, journal=f"Phase: {phase} | Status: {sm.get('overallStatus', 'Unknown')}",
            nct_id=nct, abstract=proto.get("descriptionModule", {}).get("briefSummary", ""),
            source="ClinicalTrials", access_kind="open",
            access_link=f"https://clinicaltrials.gov/study/{nct}",
            pub_types=["Registered trial"], languages=["en"]))
    return results, 0

# NOTE: medRxiv/bioRxiv were removed — their official API has no keyword-search
# endpoint (only date-range or DOI fetch), and the PMC-based workaround simply
# duplicated PubMed results via dedup. arXiv stays (it has a real search API).

# The Scopus Search API refuses a `count` above 25 for this kind of key, so a
# larger request is asked for in pages of 25.
_SCOPUS_PAGE = 25

def _scopus_get(query, start, count, sort="relevance"):
    """One page of a Scopus search: the raw JSON. Raises, saying why, when refused."""
    key = (CONFIG.get("scopus_api_key","") or "").strip()
    if not key:
        raise RuntimeError("No Scopus API key set.")
    # Scopus authenticates by API key PLUS institutional IP range. From off-campus
    # an institutional token (X-ELS-Insttoken) is also required — send it if set.
    headers = {"X-ELS-APIKey": key, "Accept": "application/json"}
    insttoken = (CONFIG.get("scopus_insttoken","") or "").strip()
    if insttoken:
        headers["X-ELS-Insttoken"] = insttoken
    # sort=relevancy ↔ -coverDate (minus prefix = descending → newest first)
    sort_p = "&sort=-coverDate" if sort == "date" else "&sort=relevancy"
    url = (f"https://api.elsevier.com/content/search/scopus"
           f"?query={urllib.parse.quote(query)}&start={start}&count={count}{sort_p}")
    data, status = fetch_json(url, headers=headers, error_body=True)
    if status != 200:
        # Surface a clear, actionable error instead of failing silently
        if status == 401:
            # A 401 has two unrelated causes and Elsevier says which: a key it does
            # not know (APIKEY_INVALID), or a good key used from outside the
            # subscriber's network. Sending someone to the VPN over a mistyped key
            # costs them an afternoon.
            err = (data or {}).get("error-response") or {}
            if err.get("error-code") == "APIKEY_INVALID":
                raise RuntimeError("Scopus does not recognise this API key (401). A Scopus key is "
                                   "32 characters — copy it again from dev.elsevier.com and "
                                   "re-enter it in Settings.")
            raise RuntimeError("Scopus rejected the request (401). The key is valid but not "
                               "authorised from here — Scopus needs you on the campus IP range, "
                               "or an institutional token (set in Settings).")
        if status == 403:
            raise RuntimeError("Scopus access forbidden (403). Your key may lack entitlement "
                               "for the Search API, or your subscription doesn't cover it.")
        if status == 429:
            raise RuntimeError("Scopus quota exceeded (429). The weekly request limit for this "
                               "key is depleted; it resets ~1 week after first use.")
        if status == 400:
            # SCOPUS SAYS WHY; PASS IT ON. A 400 is not always syntax: a key without the
            # entitlement for a field (REFEID, who cites a paper) gets "Use of certain field
            # restrictions in the search query is not allowed for this requestor" -- found
            # 23 Sep 2026, when "likely a query-syntax issue" sent the search after a bug
            # that was not there.
            said = (((data or {}).get("service-error") or {}).get("status") or {}).get("statusText")
            if said and "not allowed for this requestor" in said:
                raise RuntimeError("Scopus does not allow this API key to use that kind of search "
                                   f"({said}). It is an entitlement of the key, not an error in "
                                   "the query; asking who cites a paper (REFEID) needs it.")
            raise RuntimeError("Scopus rejected the query (400)"
                               + (f": {said}" if said else " — likely a query-syntax issue."))
        if not status:
            raise RuntimeError("Scopus did not answer: no connection to api.elsevier.com, or it "
                               "timed out. Check the internet connection and try again.")
        raise RuntimeError(f"Scopus returned HTTP {status}.")
    return data or {}

def scopus_entries(query, max_r, offset=0, sort="relevance"):
    """
    Up to `max_r` raw Scopus entries for a query in Scopus syntax, fetched in
    pages of 25, and the number Scopus says match. An empty result is [], not
    an error; every refusal raises with its reason.
    """
    entries, total, start = [], 0, offset
    while len(entries) < max_r:
        count = min(_SCOPUS_PAGE, max_r - len(entries))
        res = _scopus_get(query, start, count, sort).get("search-results", {})
        try: total = int(res.get("opensearch:totalResults") or 0)
        except (TypeError, ValueError): total = 0
        page = res.get("entry", [])
        for e in page:
            # An error can also come back inside a 200 body ("Result set was empty")
            if "error" in e:
                if "empty" in str(e.get("error")).lower():
                    return entries, total
                raise RuntimeError(f"Scopus: {e.get('error')}")
            entries.append(e)
        start += len(page)
        if len(page) < count or start >= total:
            break
    return entries, total

def _scopus_article(e):
    creator = e.get("dc:creator", "")
    return _article(
        title=e.get("dc:title", "No title"), authors=creator,
        author_list=[creator] if creator else [],
        year=e.get("prism:coverDate", "")[:4] or "n.d.",
        journal=e.get("prism:publicationName", ""), doi=e.get("prism:doi"),
        cited_by=e.get("citedby-count"), abstract=e.get("dc:description", ""),
        source="Scopus")

def _scopus_people(people):
    out, au, inst = [], (people or {}).get("author"), (people or {}).get("institution")
    if au:
        name = (f"AUTHOR-NAME({au['family']}, {au['initial']})" if au["initial"]
                else f"AUTHLASTNAME({au['family']})")
        out.append(_either([name] + ([f"ORCID({au['orcid']})"] if au["orcid"] else [])))
    if inst:
        out.append(_either([f'AFFIL("{n}")' for n in inst["names"]]))
    return out

def search_scopus(query, max_r, y_from, y_to, sort="relevance", offset=0, people=None,
                  languages=None):
    if people:
        query = " AND ".join(([f"({query})"] if query.strip() else []) + _scopus_people(people))
    if languages:
        query = f"({query}) AND " + _either([f"LANGUAGE({LANGUAGES[c][0].lower()})"
                                             for c in languages])
    dr = (f" AND PUBYEAR > {(y_from or 1900)-1} AND PUBYEAR < {(y_to or 2099)+1}"
          if y_from or y_to else "")
    entries, total = scopus_entries(query + dr, max_r, offset, sort)
    # Scopus's search results carry no abstract; PubMed has most of them.
    results = fill_abstracts_from_pubmed([_scopus_article(e) for e in entries])
    return enrich_access(results), total

def _wos_people(people):
    out, au, inst = [], (people or {}).get("author"), (people or {}).get("institution")
    if au:
        name = f"AU=({au['family']} {au['initial']}*)" if au["initial"] else f"AU=({au['family']})"
        out.append(_either([name] + ([f"AI=({au['orcid']})"] if au["orcid"] else [])))
    if inst:
        out.append("OG=(" + " OR ".join(f'"{n}"' for n in inst["names"]) + ")")
    return out

def search_wos(query, max_r, y_from, y_to, sort="relevance", offset=0, people=None):
    key = (CONFIG.get("wos_api_key","") or "").strip()
    if not key:
        raise RuntimeError("No Web of Science API key set.")
    # WoS Starter sortField must be "TAG DIRECTION": RS+D = relevance, PY+D =
    # publication year descending. A bare "RS" is refused with HTTP 400.
    sort_p = "&sortField=PY%2BD" if sort == "date" else "&sortField=RS%2BD"
    # WoS paginates by 1-indexed page of size `limit`. Offsets are always a
    # multiple of max_r, so this lands exactly on the next page.
    wos_page = (offset // max_r) + 1 if max_r else 1
    # Every WoS query needs a field tag ("TS=…"); plain words are refused with
    # HTTP 400 (MISS_TAGEQ). Search topic (title, abstract, keywords) unless
    # the user already wrote WoS syntax.
    q = query if re.search(r"\b[A-Z]{2,3}\s*=", query) else f"TS=({query})"
    if people:
        q = " AND ".join(([f"({q})"] if query.strip() else []) + _wos_people(people))
    data, status = fetch_json(
        f"https://api.clarivate.com/apis/wos-starter/v1/documents"
        f"?db=WOS&q={urllib.parse.quote(q)}&limit={max_r}&page={wos_page}{sort_p}",
        headers={"X-ApiKey": key})
    if status != 200:
        if status in (401, 403):
            raise RuntimeError(f"Web of Science rejected the request ({status}). The API key may "
                               "be wrong/expired, not entitled to the WoS Starter API, or its "
                               "subscription may still be awaiting approval on "
                               "developer.clarivate.com.")
        if status == 429:
            raise RuntimeError("Web of Science quota exceeded (429). Try again later.")
        raise RuntimeError(f"Web of Science returned HTTP {status or 'no answer'}.")
    results = []
    for h in (data or {}).get("hits", []):
        src  = h.get("source", {})
        year = str(src.get("publishYear") or "n.d.")
        if not within_range(year, y_from, y_to):
            continue
        names = [a.get("displayName", "") for a in h.get("names", {}).get("authors", [])
                 if a.get("displayName")]
        # WoS Starter returns identifiers as one dict ({"doi": …, "pmid": …}).
        # Older responses gave a list of {"type", "value"}; accept both.
        ids = h.get("identifiers") or {}
        if isinstance(ids, list):
            ids = {i.get("type"): i.get("value") for i in ids if isinstance(i, dict)}
        cites = h.get("citations") or []
        cited = next((c.get("count") for c in cites
                      if isinstance(c, dict) and c.get("db") == "WOS"), None)
        results.append(_article(
            title=h.get("title", "No title"), authors=_short_authors(names),
            author_list=names, year=year, journal=src.get("sourceTitle", ""),
            doi=ids.get("doi"), pmid=ids.get("pmid"), cited_by=cited,
            abstract=h.get("abstract") or "", source="Web of Science"))
    return enrich_access(results), 0

def _key(setting):
    return (CONFIG.get(setting) or "").strip()

def _strict_terms(query, field):
    """Strict, for a source with a title-and-abstract field: every word in
    that field, ANDed, as build_pubmed_term does with [tiab]."""
    return " AND ".join(f'{field}:"{w}"' for w in query.split())

# ── OpenAlex ─────────────────────────────────────────────────────────────────
# Free, key or no key. Without one it allows $0.10 of calls a day, with a free
# key $1; a search costs $0.001, a list by filter $0.0001, and looking a paper
# up by its DOI or id is free. The allowance renews at midnight UTC.
OPENALEX = "https://api.openalex.org"
_OPENALEX_FIELDS = ("id,doi,display_name,publication_year,authorships,primary_location,"
                    "abstract_inverted_index,cited_by_count,ids,type,is_retracted,locations,"
                    "language")
_OPENALEX_TYPES = {"review": ["Review"], "preprint": ["Preprint"]}
_OPENALEX_BOOKS = {"book": "book", "book-chapter": "chapter"}

def _openalex_get(path, params, missing=None, timeout=TIMEOUT):
    """One OpenAlex answer as JSON. Raises, saying why, when refused; a 404
    raises SourceCannotAnswer(missing) when the caller says what it means."""
    if _key("openalex_api_key"):
        params = dict(params, api_key=_key("openalex_api_key"))
    data, status = fetch_json(f"{OPENALEX}{path}?{urllib.parse.urlencode(params)}",
                              timeout=timeout, error_body=True)
    if status == 200 and isinstance(data, dict):
        return data
    if status == 404 and missing:
        raise SourceCannotAnswer(missing)
    if status == 429:
        raise RuntimeError("OpenAlex's daily allowance is used up (429). It renews at midnight "
                           "UTC (early morning in Europe). A free OpenAlex API key, added in "
                           "Settings, allows ten times as many searches a day.")
    if status in (401, 403):
        raise RuntimeError(f"OpenAlex did not accept the API key ({status}). Check it in "
                           "Settings, or remove it: OpenAlex also answers without one.")
    if status == 400:
        said = (data or {}).get("message") or (data or {}).get("error")
        raise RuntimeError("OpenAlex rejected the query (400)" + (f": {said}" if said else "."))
    if not status:
        raise RuntimeError("OpenAlex didn't respond. Check your connection and try again.")
    raise RuntimeError(f"OpenAlex returned HTTP {status}.")

def _openalex_abstract(inverted):
    """OpenAlex keeps an abstract as {word: [positions]}; this puts it back in order."""
    at = {}
    for word, places in (inverted or {}).items():
        for i in places or []:
            at[i] = word
    return " ".join(at[i] for i in sorted(at))

def _openalex_article(w):
    names = [((au.get("author") or {}).get("display_name") or au.get("raw_author_name") or "").strip()
             for au in w.get("authorships") or []]
    names = [n for n in names if n]
    pmid = ((w.get("ids") or {}).get("pmid") or "").rstrip("/").rsplit("/", 1)[-1]
    kind = _OPENALEX_BOOKS.get(w.get("type"))
    oa = _best_oa_url(_openalex_locations(w), pdf_only=bool(kind))
    title = _jats_text(w.get("display_name") or "") or "No title"
    source = (w.get("primary_location") or {}).get("source") or {}
    # OpenAlex names a chapter's e-book platform ("Springer eBooks"), not
    # its book, and keeps no ISBNs.
    book = {"kind": kind, "title": title if kind == "book" else "",
            "publisher": source.get("host_organization_name") or "", "place": "",
            "isbn": [], "editors": [], "bookshelf": None} if kind else None
    return _article(
        title=title, authors=_short_authors(names), author_list=names,
        year=str(w.get("publication_year") or "n.d."),
        journal=source.get("display_name") or "",
        doi=_clean_doi(w.get("doi")) or None, pmid=pmid if pmid.isdigit() else None,
        cited_by=w.get("cited_by_count") or None,
        abstract=_openalex_abstract(w.get("abstract_inverted_index")), source="OpenAlex",
        access_kind="open" if oa else None, access_link=oa,
        retraction="retracted" if w.get("is_retracted") else None,
        pub_types=(["Book"] if kind else []) + _OPENALEX_TYPES.get(w.get("type"), []),
        book=book, languages=_record_languages([w.get("language")]))

def _openalex_people(people):
    """A picked author or institution exactly, by OpenAlex's ids (an
    institution with the institutes under it); a typed one by the names and
    affiliations as the papers print them."""
    out, au, inst = [], (people or {}).get("author"), (people or {}).get("institution")
    if au:
        # A comma separates OpenAlex's filters, so it cannot be inside one.
        out.append("authorships.author.id:" + "|".join(au["openalex"]) if au["openalex"]
                   else "raw_author_name.search:" + au["name"].replace(",", " "))
    if inst:
        out.append(f"authorships.institutions.lineage:{inst['openalex']}" if inst["openalex"]
                   else "raw_affiliation_strings.search:" + inst["name"].replace(",", " "))
    return out

def search_openalex(query, max_r, y_from, y_to, strict=True, sort="relevance", offset=0,
                    people=None, languages=None):
    q = query.strip()
    filters = _openalex_people(people)
    params = {"per-page": max_r, "page": offset // max_r + 1 if max_r else 1,
              "select": _OPENALEX_FIELDS}
    # Strict: the words in the title or abstract. Broad, or a query with
    # operators: OpenAlex's own search, which also reads the full text.
    if not q:
        pass                                    # an author's or a place's papers, all of them
    elif strict and not is_power_query(q):
        # A comma separates OpenAlex's filters, so it cannot be inside one.
        filters.append("title_and_abstract.search:" + q.replace(",", " "))
    else:
        params["search"] = q
    if y_from:
        filters.append(f"from_publication_date:{y_from}-01-01")
    if y_to:
        filters.append(f"to_publication_date:{y_to}-12-31")
    if languages:
        filters.append("language:" + "|".join(languages))
    if filters:
        params["filter"] = ",".join(filters)
    if sort == "date":
        params["sort"] = "publication_date:desc"
    elif not q:
        params["sort"] = "cited_by_count:desc"  # with no words to rank by, the most cited first
    data = _openalex_get("/works", params)
    arts = [_openalex_article(w) for w in data.get("results") or []]
    arts = [a for a in arts if within_range(a["year"], y_from, y_to)]
    return enrich_access(arts), (data.get("meta") or {}).get("count") or 0

def openalex_suggest(kind, q):
    """OpenAlex's suggestions for a name being typed (free): up to eight
    {"name", "hint", "works", "openalex", and for an author "orcid"}. One
    person split across several OpenAlex records shares an ORCID: those are
    one suggestion, with every record's id, so none of their papers is lost."""
    data = _openalex_get(f"/autocomplete/{kind}s", {"q": q})
    items = []
    for r in data.get("results") or []:
        oid = _openalex_short(r.get("id"))
        if not r.get("display_name") or not _OPENALEX_ID[kind].match(oid):
            continue
        works = r.get("works_count") or 0
        if kind == "institution":
            items.append({"name": r["display_name"], "hint": r.get("hint") or "",
                          "works": works, "openalex": oid})
            continue
        ext = r.get("external_id") or ""
        orcid = _openalex_short(ext) if "orcid.org" in ext else None
        same = next((i for i in items if orcid and i["orcid"] == orcid), None)
        if same:
            same["openalex"].append(oid)
            same["works"] += works
            continue
        items.append({"name": r["display_name"], "hint": r.get("hint") or "",
                      "works": works, "orcid": orcid, "openalex": [oid]})
    return items[:8]

def openalex_by_dois(dois):
    """The OpenAlex records of these DOIs (free: a lookup, not a search). A
    comma separates OpenAlex's filters and a bar its alternatives, so a DOI
    holding either can't be asked for."""
    dois = [d for d in dois if "," not in d and "|" not in d]
    if not dois:
        raise SourceCannotAnswer("OpenAlex can't be asked for a DOI that holds a comma or a bar.")
    data = _openalex_get("/works", {"filter": "doi:" + "|".join(dois),
                                    "per-page": min(2 * len(dois), 200),
                                    "select": _OPENALEX_FIELDS})
    return enrich_access([_openalex_article(w) for w in data.get("results") or []])

# ── Europe PMC ───────────────────────────────────────────────────────────────
# Free, no key. PubMed's records and PubMed Central's, plus the preprint
# servers (medRxiv, bioRxiv, Research Square, …) that have no search of their
# own, and the full text of its open-access papers.
EUROPEPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"

def _europepmc_term(query, strict=True):
    q = query.strip()
    if is_power_query(q) or not strict or not q:
        return q
    return _strict_terms(q, "TITLE_ABS")

def _europepmc_get(term, page_size, sort="relevance"):
    params = {"query": term, "format": "json", "resultType": "core", "pageSize": page_size}
    if sort == "date":
        params["sort"] = "FIRST_PDATE_D desc"
    data, status = fetch_json(f"{EUROPEPMC}?{urllib.parse.urlencode(params)}",
                              timeout=25, error_body=True)
    if status == 200 and isinstance(data, dict):
        return data
    if status == 400:
        said = ((data or {}).get("errMsg") or "").strip()
        raise RuntimeError("Europe PMC rejected the query (400)" + (f": {said}" if said else "."))
    if not status:
        raise RuntimeError("Europe PMC didn't respond. Check your connection and try again.")
    raise RuntimeError(f"Europe PMC returned HTTP {status}.")

def _europepmc_article(r):
    people = ((r.get("authorList") or {}).get("author")) or []
    names = [(p.get("fullName") or p.get("collectiveName") or "").strip() for p in people]
    names = [n for n in names if n]
    if not names and r.get("authorString"):
        names = [n.strip() for n in r["authorString"].rstrip(".").split(",") if n.strip()]
    types = ((r.get("pubTypeList") or {}).get("pubType")) or []
    journal = (((r.get("journalInfo") or {}).get("journal") or {}).get("title")
               or (r.get("bookOrReportDetails") or {}).get("publisher") or "")
    a = _article(
        title=_jats_text(r.get("title") or "") or "No title",
        authors=_short_authors(names), author_list=names,
        year=str(r.get("pubYear") or "n.d."), journal=journal,
        doi=r.get("doi"), pmid=r.get("pmid"), cited_by=r.get("citedByCount") or None,
        abstract=_jats_text(r.get("abstractText") or ""), source="Europe PMC",
        pub_types=_pub_type_badges(types), languages=_record_languages([r.get("language")]),
        retraction="retracted" if any(t.lower() == "retracted publication" for t in types) else None)
    # An open-access paper in PubMed Central: its PDF, with no extra lookup.
    if r.get("pmcid") and r.get("isOpenAccess") == "Y":
        a["access_kind"], a["access_link"] = "open", _pmc_pdf_url(r["pmcid"])
    return a

def _europepmc_people(people):
    out, au, inst = [], (people or {}).get("author"), (people or {}).get("institution")
    if au:
        out.append(_either([f'AUTH:"{_short_name(au)}"']
                           + ([f'AUTHORID:"{au["orcid"]}"'] if au["orcid"] else [])))
    if inst:
        out.append(_either([f'AFF:"{n}"' for n in inst["names"]]))
    return out

def search_europepmc(query, max_r, y_from, y_to, strict=True, sort="relevance", offset=0,
                     people=None, languages=None):
    term = _europepmc_term(query, strict)
    if people:
        term = " AND ".join(([f"({term})"] if term else []) + _europepmc_people(people))
    if languages:
        # Most records carry MEDLINE's three letters ("ger"), some the other form ("deu").
        codes = dict.fromkeys(x for c in languages for x in LANGUAGES[c][1:])
        term = f"({term}) AND " + _either([f'LANG:"{x}"' for x in codes])
    if y_from or y_to:
        term = f"({term}) AND PUB_YEAR:[{y_from or 1000} TO {y_to or 3000}]"
    # Europe PMC pages by an opaque cursor, not by number, so "load more"
    # asks for everything up to the next batch and keeps only that batch.
    data = _europepmc_get(term, min(offset + max_r, 1000), sort)
    results = ((data.get("resultList") or {}).get("result") or [])[offset:offset + max_r]
    arts = [_europepmc_article(r) for r in results]
    arts = [a for a in arts if within_range(a["year"], y_from, y_to)]
    return enrich_access(arts), data.get("hitCount") or 0

# ── Crossref ─────────────────────────────────────────────────────────────────
# Free, no key: every DOI registered, from every publisher. Its search was
# built to match citations, so it ranks topics loosely; abstracts are missing
# for many papers (PubMed fills those it has).
CROSSREF = "https://api.crossref.org/works"
_CROSSREF_TYPES = ("journal-article", "posted-content", "proceedings-article", "book-chapter",
                   "book", "monograph", "edited-book", "reference-book")
# Crossref's names for a part of a book, and for a whole one.
_CROSSREF_CHAPTERS = {"book-chapter", "book-part", "book-section", "reference-entry"}
_CROSSREF_BOOKS = {"book", "monograph", "edited-book", "reference-book"}
# "institution" is refused here (HTTP 400): a search may not select it.
_CROSSREF_FIELDS = ("DOI,title,author,container-title,published-print,"
                    "published-online,issued,created,abstract,type,is-referenced-by-count,"
                    "ISBN,publisher,publisher-location,editor")

def _crossref_headers():
    return {"User-Agent": "MedSearch/1.0" +
            (f" (mailto:{_contact_email()})" if _contact_email() else "")}

def search_crossref(query, max_r, y_from, y_to, sort="relevance", offset=0, people=None):
    # Crossref holds affiliations for few papers, and ranks by an author's
    # name rather than filtering: each paper is checked for the author.
    _cannot("Crossref", people, institution=False)
    au = (people or {}).get("author")
    filters = [f"type:{t}" for t in _CROSSREF_TYPES]
    if y_from:
        filters.append(f"from-pub-date:{y_from}")
    if y_to:
        filters.append(f"until-pub-date:{y_to}-12-31")
    params = {"rows": max_r, "offset": offset, "filter": ",".join(filters),
              "select": _CROSSREF_FIELDS}
    if query.strip():
        params["query"] = query
    if au:
        params["query.author"] = au["name"]
    if sort == "date":
        params.update(sort="published", order="desc")
    data, status = fetch_json(f"{CROSSREF}?{urllib.parse.urlencode(params)}",
                              headers=_crossref_headers(), timeout=25, error_body=True)
    if status != 200 or not isinstance(data, dict):
        if status == 400:
            said = "; ".join(m.get("message", "") for m in (data or {}).get("message") or []
                             if isinstance(m, dict))
            raise RuntimeError("Crossref rejected the query (400)" + (f": {said}" if said else "."))
        if not status:
            raise RuntimeError("Crossref didn't respond. Check your connection and try again.")
        raise RuntimeError(f"Crossref returned HTTP {status}.")
    msg = data.get("message") or {}
    arts = [_crossref_article(m) for m in msg.get("items") or []]
    arts = [a for a in arts if within_range(a["year"], y_from, y_to) and (not au or _wrote(a, au))]
    return enrich_access(fill_abstracts_from_pubmed(arts)), msg.get("total-results") or 0

# ── IEEE Xplore ──────────────────────────────────────────────────────────────
# Needs a free key from developer.ieee.org: 200 calls a day, 10 a second.
IEEE = "https://ieeexploreapi.ieee.org/api/v1/search/articles"

def _ieee_get(params):
    key = _key("ieee_api_key")
    if not key:
        raise RuntimeError("No IEEE Xplore API key set.")
    url = f"{IEEE}?{urllib.parse.urlencode(dict(params, apikey=key, format='json'))}"
    body, status = http_get(url, timeout=20, error_body=True)
    if status == 200 and body:
        try:
            return json.loads(body)
        except Exception:
            raise RuntimeError("IEEE Xplore sent a response that couldn't be read.")
    # IEEE says why in a line of HTML: "<h1>Developer Inactive</h1>".
    said = " ".join(re.sub(r"<[^>]+>", " ", body or "").split())
    if "Per Day" in said:
        raise RuntimeError("IEEE Xplore's daily allowance for this key (200 calls) is used up "
                           f"({status}: {said}). It renews tomorrow.")
    if "Per Second" in said:
        raise RuntimeError(f"IEEE Xplore was asked too fast ({status}: {said}). "
                           "Try again in a moment.")
    if status in (401, 403):
        raise RuntimeError(f"IEEE Xplore did not accept the API key ({status}"
                           + (f": {said}" if said else "") + "). Check it in Settings: a new "
                           "key can take a while to be activated on developer.ieee.org.")
    if not status:
        raise RuntimeError("IEEE Xplore didn't respond. Check your connection and try again.")
    raise RuntimeError(f"IEEE Xplore returned HTTP {status}" + (f": {said}" if said else "."))

def _ieee_article(r):
    people = sorted(((r.get("authors") or {}).get("authors")) or [],
                    key=lambda p: p.get("author_order") or 0)
    names = [p.get("full_name", "").strip() for p in people if p.get("full_name")]
    return _article(
        title=_jats_text(r.get("title") or "") or "No title",
        authors=_short_authors(names), author_list=names,
        year=str(r.get("publication_year") or "n.d."),
        journal=r.get("publication_title") or "", doi=r.get("doi"),
        cited_by=r.get("citing_paper_count") or None,
        abstract=_jats_text(r.get("abstract") or ""), source="IEEE Xplore")

def search_ieee(query, max_r, y_from, y_to, sort="relevance", offset=0, people=None):
    au, inst = (people or {}).get("author"), (people or {}).get("institution")
    params = {"max_records": max_r, "start_record": offset + 1}
    if query.strip():
        params["querytext"] = query
    if au:
        params["author"] = au["name"]
    if inst:
        params["affiliation"] = inst["names"][0]
    if y_from:
        params["start_year"] = y_from
    if y_to:
        params["end_year"] = y_to
    if sort == "date":
        params.update(sort_field="publication_year", sort_order="desc")
    data = _ieee_get(params)
    arts = [_ieee_article(r) for r in data.get("articles") or []]
    arts = [a for a in arts if within_range(a["year"], y_from, y_to) and (not au or _wrote(a, au))]
    return enrich_access(arts), data.get("total_records") or 0

def ieee_by_dois(dois):
    """IEEE Xplore's records of these DOIs, one call each, so only the DOIs
    IEEE itself issues (10.1109/…) are asked: the key allows 200 calls a day."""
    own = [d for d in dois if d.lower().startswith("10.1109/")]
    if not own:
        raise SourceCannotAnswer("IEEE Xplore is asked only about IEEE's own DOIs, "
                                 "the ones beginning 10.1109/.")
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        answers = list(ex.map(lambda d: _ieee_get({"doi": d, "max_records": 2}), own))
    return enrich_access([_ieee_article(r) for data in answers
                          for r in data.get("articles") or []])

# ── Semantic Scholar ─────────────────────────────────────────────────────────
# Needs a free key (semanticscholar.org/product/api): without one it shares
# a pool with everyone, and refuses most calls. One call a second per key.
S2 = "https://api.semanticscholar.org/graph/v1"
_S2_FIELDS = ("title,year,authors,venue,journal,externalIds,abstract,citationCount,"
              "openAccessPdf,publicationTypes")
_S2_TYPES = {"MetaAnalysis": "Meta-analysis", "Review": "Review",
             "ClinicalTrial": "Clinical trial", "CaseReport": "Case report"}

# Semantic Scholar's key terms (agreed when the key is requested): calls are
# spaced to one a second (_S2_LIMITER), and a call refused as too many or
# while its servers are busy is asked again with exponential backoff, 1, 2
# then 4 seconds plus a random part, so that clients refused together do not
# return together. Then it gives up and says so.
_S2_BACKOFF = (1, 2, 4)
_S2_BUSY = (429, 500, 502, 503, 504)

def _s2_call(path, params, body=None):
    key = _key("semantic_scholar_api_key")
    if not key:
        raise RuntimeError("No Semantic Scholar API key set.")
    headers = {"x-api-key": key, "User-Agent": "MedSearch/1.0"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    for wait in (*_S2_BACKOFF, None):
        data, status = fetch_json(f"{S2}{path}?{urllib.parse.urlencode(params)}", headers=headers,
                                  timeout=25, error_body=True, retry=False,
                                  data=json.dumps(body).encode() if body is not None else None)
        if status not in _S2_BUSY or wait is None:
            break
        time.sleep(wait + random.uniform(0, wait / 2))
    if status == 200 and data is not None:
        return data
    said = ((data or {}).get("message") or (data or {}).get("error") or "") \
        if isinstance(data, dict) else ""
    if status in (401, 403):
        raise RuntimeError(f"Semantic Scholar did not accept the API key ({status}). Check it in "
                           "Settings. Semantic Scholar removes keys left unused for about 60 "
                           "days; a removed key has to be requested again.")
    if status == 429:
        raise RuntimeError("Semantic Scholar is answering too many calls (429), and still was "
                           "after three tries over about ten seconds. Try again in a moment.")
    if status == 400:
        raise RuntimeError("Semantic Scholar rejected the query (400)"
                           + (f": {said}" if said else "."))
    if not status:
        raise RuntimeError("Semantic Scholar didn't respond. Check your connection and try again.")
    raise RuntimeError(f"Semantic Scholar returned HTTP {status}.")

def _s2_article(p):
    ids = p.get("externalIds") or {}
    names = [a.get("name", "").strip() for a in p.get("authors") or [] if a.get("name")]
    pdf = (p.get("openAccessPdf") or {}).get("url") or None
    if pdf and not _is_full_text(pdf):
        pdf = None
    return _article(
        title=p.get("title") or "No title", authors=_short_authors(names), author_list=names,
        year=str(p.get("year") or "n.d."),
        journal=(p.get("journal") or {}).get("name") or p.get("venue") or "",
        doi=ids.get("DOI"), pmid=str(ids["PubMed"]) if ids.get("PubMed") else None,
        cited_by=p.get("citationCount") or None, abstract=p.get("abstract") or "",
        source="Semantic Scholar", access_kind="open" if pdf else None, access_link=pdf,
        pub_types=[_S2_TYPES[t] for t in p.get("publicationTypes") or [] if t in _S2_TYPES])

def search_semantic_scholar(query, max_r, y_from, y_to, sort="relevance", offset=0, people=None):
    _cannot("Semantic Scholar", people, author=False, institution=False)
    params = {"query": query, "fields": _S2_FIELDS}
    if y_from or y_to:
        params["year"] = f"{y_from or ''}-{y_to or ''}"
    if sort == "date":
        # Only the bulk search can put the newest first. It answers in
        # batches of up to 1,000, so "load more" reads further into the batch.
        params["sort"] = "publicationDate:desc"
        data = _s2_call("/paper/search/bulk", params)
        papers = (data.get("data") or [])[offset:offset + max_r]
    else:
        params.update(offset=offset, limit=max_r)
        data = _s2_call("/paper/search", params)
        papers = data.get("data") or []
    arts = [_s2_article(p) for p in papers if p]
    arts = [a for a in arts if within_range(a["year"], y_from, y_to)]
    return enrich_access(arts), data.get("total") or 0

def semantic_scholar_by_dois(dois):
    """Semantic Scholar's records of these DOIs, in one call."""
    data = _s2_call("/paper/batch", {"fields": _S2_FIELDS}, body={"ids": [f"DOI:{d}" for d in dois]})
    return enrich_access([_s2_article(p) for p in (data if isinstance(data, list) else []) if p])

# ── CORE ─────────────────────────────────────────────────────────────────────
# Open-access papers from repositories worldwide (universities, preprint
# servers). Answers without a key, a few searches a minute; a free key from
# core.ac.uk raises that.
CORE_URL = "https://api.core.ac.uk/v3/search/works/"

def _core_get(q, max_r, offset, sort="relevance"):
    params = {"q": q, "limit": max_r, "offset": offset}
    if sort == "date":
        params["sort"] = "publishedDate:desc"
    key = _key("core_api_key")
    headers = {"User-Agent": "MedSearch/1.0", **({"Authorization": f"Bearer {key}"} if key else {})}
    data, status = fetch_json(f"{CORE_URL}?{urllib.parse.urlencode(params)}", headers=headers,
                              timeout=25, error_body=True)
    if status == 200 and isinstance(data, dict):
        return data
    if status in (401, 403):
        raise RuntimeError(f"CORE did not accept the API key ({status}). Check it in Settings, "
                           "or remove it: CORE also answers without one.")
    if status == 429:
        raise RuntimeError("CORE is answering too many calls (429). Without a key it allows only "
                           "a few searches a minute; a free CORE API key, added in Settings, "
                           "allows more.")
    if status == 400:
        said = (data or {}).get("message") if isinstance(data, dict) else ""
        raise RuntimeError("CORE rejected the query (400)" + (f": {said}" if said else "."))
    if not status:
        raise RuntimeError("CORE didn't respond. Check your connection and try again.")
    raise RuntimeError(f"CORE returned HTTP {status}.")

def _core_article(r):
    names = [a.get("name", "").strip() for a in r.get("authors") or [] if a.get("name")]
    year = r.get("yearPublished")
    # CORE holds some years in other calendars (2550 is the Thai 2007).
    year = str(year) if isinstance(year, int) and 1000 < year <= datetime.now().year + 1 else "n.d."
    pdf = r.get("downloadUrl") or None
    journal = next((j.get("title") for j in r.get("journals") or [] if j.get("title")), "") \
        or r.get("publisher") or ""
    pmid = str(r.get("pubmedId") or "")
    return _article(
        title=" ".join((r.get("title") or "").split()) or "No title",
        authors=_short_authors(names), author_list=names, year=year, journal=journal,
        doi=r.get("doi") or None, pmid=pmid if pmid.isdigit() else None,
        cited_by=r.get("citationCount") or None, abstract=(r.get("abstract") or "").strip(),
        source="CORE", access_kind="open" if pdf else None, access_link=pdf,
        languages=_record_languages([(r.get("language") or {}).get("code")
                                     if isinstance(r.get("language"), dict) else r.get("language")]))

def search_core(query, max_r, y_from, y_to, sort="relevance", offset=0, people=None):
    _cannot("CORE", people, institution=False)
    au = (people or {}).get("author")
    q = query.strip()
    # CORE matches ANY of the words unless told otherwise.
    if not is_power_query(q):
        # Beside an author, plain words find almost nothing (1 paper where
        # naming the fields finds 285, 2 Oct 2026): name them.
        q = " AND ".join(f'(title:"{w}" OR abstract:"{w}")' if au else w for w in q.split())
    if au:
        # CORE reads a name in quotes as any of its words, so it is asked for
        # the family name and each paper is checked for the initial.
        q = " AND ".join(([f"({q})"] if q else []) + [f'authors:"{au["family"]}"'])
    bounds = []
    if y_from:
        bounds.append(f"yearPublished>={y_from}")
    # Newest first would otherwise open on the impossible years.
    upper = y_to or (datetime.now().year + 1 if sort == "date" else None)
    if upper:
        bounds.append(f"yearPublished<={upper}")
    if bounds:
        q = " AND ".join([f"({q})"] + bounds)
    data = _core_get(q, max_r, offset, sort)
    arts = [_core_article(r) for r in data.get("results") or []]
    arts = [a for a in arts if within_range(a["year"], y_from, y_to) and (not au or _wrote(a, au))]
    return enrich_access(arts), data.get("totalHits") or 0

# ── Open Library ─────────────────────────────────────────────────────────────
# The Internet Archive's catalogue of books: free, no key. Each result is a
# work, its editions together. A public-domain book is read free; many others
# are lent for an hour or two weeks to anyone with a free Internet Archive
# account. Books lent only to readers with a print disability get no Borrow.
OPENLIBRARY = "https://openlibrary.org"
_OPENLIBRARY_FIELDS = ("key,title,subtitle,author_name,first_publish_year,isbn,publisher,"
                       "ebook_access,ia,lending_edition_s,lending_identifier_s,language")

def _openlibrary_headers():
    # Open Library asks an app to name itself and give a contact.
    return {"User-Agent": "MedSearch/1.0" + (f" ({_contact_email()})" if _contact_email() else "")}

def _isbn13(isbn):
    """An ISBN as its 13 digits (an ISBN-10 converted), or None."""
    s = re.sub(r"[^\dX]", "", (isbn or "").upper())
    if len(s) == 13 and s.isdigit():
        return s
    if len(s) == 10 and s[:9].isdigit():
        core = "978" + s[:9]
        return core + str(-sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(core)) % 10)
    return None

def _openlibrary_article(d):
    """One Open Library work as a result. A work lists the ISBNs and
    publishers of all its editions, so an ISBN or a publisher is kept only
    when there is just one."""
    title = " ".join((d.get("title") or "").split()) or "No title"
    if d.get("subtitle"):
        title += ": " + " ".join(d["subtitle"].split())
    parts = [_name_parts(n) for n in d.get("author_name") or [] if n and n.strip()]
    names = [f"{f}, {g}" if g else f for f, g in parts]
    authors = "; ".join(f"{f}, {g[0]}." if g else f for f, g in parts[:3]) + \
              (" et al." if len(parts) > 3 else "")
    isbns = list(dict.fromkeys(filter(None, map(_isbn13, d.get("isbn") or []))))
    publishers = list(dict.fromkeys(p.strip() for p in d.get("publisher") or [] if p and p.strip()))
    access = d.get("ebook_access")
    ia = d.get("lending_identifier_s") or next(iter(d.get("ia") or []), None)
    edition = d.get("lending_edition_s")
    work = OPENLIBRARY + d["key"] if str(d.get("key") or "").startswith("/works/") else None
    a = _article(title=title, authors=authors, author_list=names,
                 year=str(d["first_publish_year"]) if d.get("first_publish_year") else "n.d.",
                 journal=publishers[0] if len(publishers) == 1 else "", source="Open Library",
                 pub_types=["Book"], languages=_record_languages(d.get("language") or []),
                 book={"kind": "book", "title": title, "publisher": publishers[0] if len(publishers) == 1 else "",
                       "place": "", "isbn": isbns if len(isbns) == 1 else [], "editors": [],
                       "bookshelf": None, "openlibrary": work,
                       "borrow": (f"{OPENLIBRARY}/books/{edition}" if edition else work)
                                 if access == "borrowable" else None})
    if access == "public" and ia:
        a["access_kind"], a["access_link"] = "open", f"https://archive.org/details/{ia}"
    else:
        a["access_kind"], a["access_link"] = "none", None
    return a

def search_openlibrary(query, max_r, y_from, y_to, sort="relevance", offset=0, people=None,
                       languages=None):
    _cannot("Open Library", people, institution=False)
    au = (people or {}).get("author")
    q = query.strip()
    # A work is in a language when one of its editions is.
    for part in ([f"first_publish_year:[{y_from or '*'} TO {y_to or '*'}]"] if y_from or y_to else []) + \
                ([f"language:({' OR '.join(LANGUAGES[c][1] for c in languages)})"] if languages else []):
        q = f"({q}) AND {part}" if q else part
    params = {"limit": max_r, "offset": offset, "fields": _OPENLIBRARY_FIELDS}
    if q:
        params["q"] = q
    if au:
        # Open Library ranks by the name; each book is checked for it.
        params["author"] = au["name"]
    if sort == "date":
        params["sort"] = "new"
    data, status = fetch_json(f"{OPENLIBRARY}/search.json?{urllib.parse.urlencode(params)}",
                              headers=_openlibrary_headers(), timeout=25)
    if status != 200 or not isinstance(data, dict):
        if not status:
            raise RuntimeError("Open Library didn't respond. Check your connection and try again.")
        raise RuntimeError(f"Open Library returned HTTP {status}.")
    arts = [_openlibrary_article(d) for d in data.get("docs") or [] if isinstance(d, dict)]
    arts = [a for a in arts if within_range(a["year"], y_from, y_to) and (not au or _wrote(a, au))]
    return arts, data.get("numFound") or 0

# ── Google Books ─────────────────────────────────────────────────────────────
# Needs a free key from a Google Cloud project with the Books API turned on;
# without one Google allows no searches. Each result is one edition. What may
# be read depends on the country the search comes from: a public-domain book
# in full, many others a preview of some pages.
GOOGLE_BOOKS = "https://www.googleapis.com/books/v1/volumes"

def _googlebooks_get(params):
    key = _key("google_books_api_key")
    if not key:
        raise RuntimeError("No Google Books API key set.")
    data, status = fetch_json(f"{GOOGLE_BOOKS}?{urllib.parse.urlencode(dict(params, key=key))}",
                              timeout=20, error_body=True)
    if status == 200 and isinstance(data, dict):
        return data
    said = (((data or {}).get("error") or {}).get("message") or "").strip() if isinstance(data, dict) else ""
    if status == 429:
        raise RuntimeError("Google Books' daily allowance for this key is used up"
                           + (f" ({said})" if said else "") + ". It renews tomorrow.")
    if status in (400, 401, 403):
        raise RuntimeError(f"Google Books did not accept the API key ({status}"
                           + (f": {said}" if said else "") + "). Check it in Settings, and that "
                           "the Books API is turned on in the key's Google Cloud project.")
    if not status:
        raise RuntimeError("Google Books didn't respond. Check your connection and try again.")
    raise RuntimeError(f"Google Books returned HTTP {status}" + (f": {said}" if said else "."))

def _googlebooks_article(item):
    v, access = item.get("volumeInfo") or {}, item.get("accessInfo") or {}
    title = " ".join((v.get("title") or "").split()) or "No title"
    if v.get("subtitle"):
        title += ": " + " ".join(v["subtitle"].split())
    parts = [_name_parts(n) for n in v.get("authors") or [] if n and n.strip()]
    names = [f"{f}, {g}" if g else f for f, g in parts]
    authors = "; ".join(f"{f}, {g[0]}." if g else f for f, g in parts[:3]) + \
              (" et al." if len(parts) > 3 else "")
    year = (re.match(r"\d{4}", v.get("publishedDate") or "") or [None])[0]
    publisher = (v.get("publisher") or "").strip()
    isbns = list(dict.fromkeys(filter(None, (_isbn13(i.get("identifier"))
                                             for i in v.get("industryIdentifiers") or []
                                             if i.get("type") in ("ISBN_13", "ISBN_10")))))
    whole = access.get("publicDomain") or access.get("accessViewStatus") == "FULL_PUBLIC_DOMAIN"
    a = _article(title=title, authors=authors, author_list=names, year=year or "n.d.",
                 journal=publisher, abstract=_jats_text(v.get("description") or ""),
                 source="Google Books", pub_types=["Book"],
                 languages=_record_languages([v.get("language")]),
                 book={"kind": "book", "title": title, "publisher": publisher, "place": "",
                       "isbn": isbns, "editors": [], "bookshelf": None,
                       "google": v.get("infoLink") or v.get("canonicalVolumeLink") or None,
                       "preview": v.get("previewLink") or None
                                  if access.get("viewability") == "PARTIAL" else None})
    reader = access.get("webReaderLink") or v.get("previewLink")
    if whole and reader:
        a["access_kind"], a["access_link"] = "open", reader
    else:
        a["access_kind"], a["access_link"] = "none", None
    return a

def search_googlebooks(query, max_r, y_from, y_to, sort="relevance", offset=0, people=None,
                       languages=None):
    _cannot("Google Books", people, institution=False)
    au = (people or {}).get("author")
    # Google matches inauthor: on the words of a name; each book is checked
    # for the initial as well.
    q = " ".join(filter(None, [query.strip(), f'inauthor:"{au["family"]}"' if au else ""]))
    params = {"q": q, "printType": "books"}
    if sort == "date":
        params["orderBy"] = "newest"
    # Google is asked for one language at most; with more, each book is checked.
    if languages and len(languages) == 1:
        params["langRestrict"] = languages[0]
    # Google answers at most 40 at a time, so more are asked for in turn.
    items, total, start = [], 0, offset
    while start < offset + max_r:
        data = _googlebooks_get(dict(params, startIndex=start, maxResults=min(40, offset + max_r - start)))
        page = [i for i in data.get("items") or [] if isinstance(i, dict)]
        items += page
        total = data.get("totalItems") or total
        if len(page) < min(40, offset + max_r - start):
            break
        start += len(page)
    # Google has no years filter: they are checked here.
    arts = [_googlebooks_article(i) for i in items]
    arts = [a for a in arts if within_range(a["year"], y_from, y_to) and (not au or _wrote(a, au))]
    return arts, total

# Every source, in dedup-priority order: when two sources return the same
# paper, the earlier one keeps it. Cochrane and Guidelines come before plain
# PubMed so systematic reviews and guidelines are labelled as such.
SOURCES = [
    # key,              label,                 runner,                  takes strict
    ("cochrane",        "Cochrane",            search_cochrane,         True),
    ("guidelines",      "Guidelines",          search_guidelines,       True),
    ("pubmed",          "PubMed",              search_pubmed,           True),
    ("bookshelf",       "NCBI Bookshelf",      search_bookshelf,        True),
    ("openlibrary",     "Open Library",        search_openlibrary,      False),
    ("googlebooks",     "Google Books",        search_googlebooks,      False),
    ("europepmc",       "Europe PMC",          search_europepmc,        True),
    ("scopus",          "Scopus",              search_scopus,           False),
    ("wos",             "Web of Science",      search_wos,              False),
    ("openalex",        "OpenAlex",            search_openalex,         True),
    ("semanticscholar", "Semantic Scholar",    search_semantic_scholar, False),
    ("ieee",            "IEEE Xplore",         search_ieee,             False),
    ("core",            "CORE",                search_core,             False),
    ("crossref",        "Crossref",            search_crossref,         False),
    ("clinicaltrials",  "ClinicalTrials.gov",  search_clinicaltrials,   False),
    ("arxiv",           "arXiv",               search_arxiv,            False),
]
_KEY_REQUIRED = {"scopus":          ("scopus_api_key", "Scopus"),
                 "wos":             ("wos_api_key", "Web of Science"),
                 "ieee":            ("ieee_api_key", "IEEE Xplore"),
                 "semanticscholar": ("semantic_scholar_api_key", "Semantic Scholar"),
                 "googlebooks":     ("google_books_api_key", "Google Books")}

# ══════════════════════════════════════════════════════════════════════════════
#  CITED BY, AND ONE MERGED LIST ACROSS SOURCES  (for use as a library too)
# ══════════════════════════════════════════════════════════════════════════════
# Both answer with the same shape: {"articles": [...], "sources": {key: report}}.
# A report says what a source did — "ok" (with its count, which may be 0),
# "no key", "not indexed" (it does not have the paper asked about) or "failed"
# (with the reason) — so a source that broke never reads as one that found
# nothing. Every article carries `found_in`, the sources that returned it.

class SourceCannotAnswer(RuntimeError):
    """The source works but cannot answer this question (e.g. it does not have
    the paper whose citations were asked for). Not a failure, not zero."""

def _clean_doi(doi):
    """Accept a DOI as written anywhere: bare, "doi:…", or a doi.org link."""
    d = (doi or "").strip()
    d = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", d, flags=re.I)
    return d.strip()

def _no_key_message(key):
    setting, name = _KEY_REQUIRED[key]
    return (f"No {name} API key is set, so {name} was not searched. "
            f"Add one in MedSearch's Settings ({setting}).")

def _gather(jobs):
    """
    Run [(key, label, callable, query_used)] in parallel; each callable returns
    (articles, total). Returns ([(label, articles)] in the order given, and the
    report per key). An exception becomes that source's "failed" report, with
    the reason, and the others carry on.
    """
    reports, groups = {}, []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(jobs))) as ex:
        futures = [(key, label, q, ex.submit(fn)) for key, label, fn, q in jobs]
        for key, label, q, fut in futures:
            rep = {"label": label, "status": "ok", "count": None, "total": None,
                   "error": None, "query": q}
            try:
                arts, total = fut.result()
                rep["count"], rep["total"] = len(arts), (total or None)
                groups.append((label, arts))
            except SourceCannotAnswer as e:
                rep["status"], rep["error"] = "not indexed", str(e)
            except Exception as e:
                rep["status"] = "failed"
                rep["error"] = str(e) or f"{label} failed without saying why ({type(e).__name__})."
            reports[key] = rep
    return groups, reports

def merge_articles(groups):
    """
    One list from [(source_label, articles)], given in priority order: the
    first source to return a paper keeps its record; later ones only fill what
    it lacks (DOI, PMID, abstract, citation count) and add their name to
    `found_in`. Two records are the same paper by DOI; failing that by PMID;
    failing that as two halves of one work (_work_keys), whatever their DOIs;
    failing that by normalised title — but a title match
    between two records whose DOIs (or PMIDs) differ is two papers, not one.
    """
    merged, by_doi, by_pmid, by_title, by_work = [], {}, {}, {}, {}
    for label, arts in groups:
        for a in arts:
            doi = (a.get("doi") or "").strip().lower() or None
            pmid = str(a.get("pmid") or "").strip() or None
            title = _title_key(a)
            filed, other_half = _work_keys(a)
            hit = by_doi.get(doi) if doi else None
            if hit is None and pmid:
                h = by_pmid.get(pmid)
                if h is not None and not (doi and h.get("doi")):
                    hit = h
            if hit is None and other_half:
                hit = by_work.get(other_half)
            if hit is None and title:
                hit = next((h for h in by_title.get(title, [])
                            if not (doi and h.get("doi")) and not (pmid and h.get("pmid"))), None)
            if hit is None:
                hit = dict(a, found_in=[])
                merged.append(hit)
            else:
                take_retraction(hit, a)
                for k in ("doi", "pmid", "abstract", "cited_by"):
                    if not hit.get(k) and a.get(k):
                        hit[k] = a[k]
                if hit.get("abstract"):
                    hit.pop("abstract_note", None)
            if label not in hit["found_in"]:
                hit["found_in"].append(label)
            if hit.get("doi"):
                by_doi.setdefault(hit["doi"].strip().lower(), hit)
            if hit.get("pmid"):
                by_pmid.setdefault(str(hit["pmid"]), hit)
            t = _title_key(hit)
            if t and hit not in by_title.setdefault(t, []):
                by_title[t].append(hit)
            for w in (filed, _work_keys(hit)[0]):
                if w:
                    by_work.setdefault(w, hit)
    return merged

# Scopus reads a sentence as a search. PubMed ANDs every word (tagged [tiab]
# in strict mode) and Web of Science and arXiv do much the same, so a long
# question finds nothing there: those get the short keyword form when given.
_LONG_QUERY_SOURCES = {"scopus"}

def merged_search(query, sources=("pubmed", "scopus", "wos"), max_results=10,
                  keywords=None, year_from=None, year_to=None, strict=True,
                  sort="relevance", author=None, institution=None):
    """
    Run one search across `sources` (keys of SOURCES) at once and return
    {"query", "keywords", "articles": one deduplicated list, "sources": a
    report per source}. `query` may be a long natural-language question; if
    `keywords` is given, every source except Scopus is sent that instead, and
    each report's "query" says what that source was actually sent. Any
    `max_results` works: Scopus is asked in pages of 25. `author` and
    `institution` (names, or what people_filter takes) narrow every source
    that can be narrowed; the others report "not indexed", saying why.
    """
    people = people_filter(author, institution)
    by_key = {row[0]: row for row in SOURCES}
    unknown = [k for k in sources if k not in by_key]
    if unknown:
        raise ValueError(f"Unknown source(s) {', '.join(map(repr, unknown))}; "
                         f"the sources are {', '.join(by_key)}.")
    jobs, reports = [], {}
    for key in [k for k in by_key if k in sources]:          # dedup priority order
        _k, label, fn, takes_strict = by_key[key]
        if key in _KEY_REQUIRED and not (CONFIG.get(_KEY_REQUIRED[key][0]) or "").strip():
            reports[key] = {"label": label, "status": "no key", "count": None, "total": None,
                            "error": _no_key_message(key), "query": None}
            continue
        q = query if key in _LONG_QUERY_SOURCES or not keywords else keywords
        # Only the PubMed-based sources take `strict`; search_wos and the
        # others have no such argument and would refuse it.
        kwargs = {"sort": sort, "strict": strict} if takes_strict else {"sort": sort}
        if people:
            kwargs["people"] = people
        run = (lambda fn=fn, q=q, kwargs=kwargs:
               fn(q, max_results, year_from, year_to, **kwargs))
        jobs.append((key, label, run, q))
    groups, ran = _gather(jobs)
    reports.update(ran)
    save_doi_cache()
    return {"query": query, "keywords": keywords, "articles": merge_articles(groups),
            "sources": {k: reports[k] for k in by_key if k in reports}}

def _pubmed_citing(doi, max_r):
    """PubMed's "cited in" list for a DOI: the PubMed papers whose reference
    lists (as deposited in PubMed Central) cite it. Needs no key."""
    kp = _ncbi_key_param()
    term = urllib.parse.quote(f'"{doi}"[AID]')
    data, status = fetch_json(f"{EUTILS}/esearch.fcgi?db=pubmed&term={term}&retmode=json{kp}")
    if not data:
        raise RuntimeError(f"PubMed did not answer the DOI lookup (HTTP {status or 'no answer'}).")
    ids = data.get("esearchresult", {}).get("idlist", [])
    if not ids:
        raise SourceCannotAnswer("PubMed has no record with this DOI, so it cannot say who cites it.")
    data, status = fetch_json(f"{EUTILS}/elink.fcgi?dbfrom=pubmed&db=pubmed"
                              f"&linkname=pubmed_pubmed_citedin&id={ids[0]}&retmode=json{kp}")
    if not data:
        raise RuntimeError(f"PubMed did not answer the cited-in lookup (HTTP {status or 'no answer'}).")
    if data.get("ERROR"):
        raise RuntimeError(f"PubMed refused the cited-in lookup: {data['ERROR']}")
    citing = []
    for ls in data.get("linksets") or []:
        for db in ls.get("linksetdbs") or []:
            if db.get("linkname") == "pubmed_pubmed_citedin":
                citing += [str(x) for x in db.get("links") or []]
    # PubMed can list a paper among its own citers; it is not one.
    citing = [c for c in dict.fromkeys(citing) if c not in ids]
    if not citing:
        return [], 0
    return pubmed_records(citing[:max_r]), len(citing)

def _scopus_citing(doi, max_r):
    """Scopus's citing documents for a DOI: find the paper's EID, then every
    record whose references include it (REFEID)."""
    found, _ = scopus_entries(f"DOI({doi})", 1)
    if not found:
        raise SourceCannotAnswer("Scopus has no record with this DOI, so it cannot say who cites it.")
    eid = found[0].get("eid")
    if not eid:
        raise RuntimeError("Scopus found the paper but sent no EID for it, and the citing "
                           "papers can only be asked for by EID.")
    entries, total = scopus_entries(f"REFEID({eid})", max_r)
    return fill_abstracts_from_pubmed([_scopus_article(e) for e in entries]), total

def _openalex_citing(doi, max_r):
    """OpenAlex's citing works for a DOI: find the work (free), then every work
    that cites it, newest first, 200 a page ($0.0001 a page). Needs no key."""
    work = _openalex_get(f"/works/doi:{urllib.parse.quote(doi)}", {"select": "id"},
                         missing="OpenAlex has no record with this DOI, so it cannot say "
                                 "who cites it.")
    wid = (work.get("id") or "").rstrip("/").rsplit("/", 1)[-1]
    if not wid:
        raise RuntimeError("OpenAlex found the paper but sent no id for it, and the citing "
                           "papers can only be asked for by id.")
    per = max(1, min(200, max_r))
    arts, total, page = [], 0, 1
    while len(arts) < max_r:
        data = _openalex_get("/works", {"filter": f"cites:{wid}", "per-page": per, "page": page,
                                        "sort": "publication_date:desc",
                                        "select": _OPENALEX_FIELDS})
        total = (data.get("meta") or {}).get("count") or 0
        batch = data.get("results") or []
        arts += [_openalex_article(w) for w in batch]
        if len(batch) < per or len(arts) >= total:
            break
        page += 1
    return arts[:max_r], total

def _year_key(a):
    y = str(a.get("year") or "")[:4]
    return y if y.isdigit() else ""

_CITING_SOURCES = {"pubmed":   ("PubMed", _pubmed_citing),
                   "scopus":   ("Scopus", _scopus_citing),
                   "openalex": ("OpenAlex", _openalex_citing)}

def cited_by(doi, sources=("pubmed", "scopus", "openalex"), max_results=200, enrich=True):
    """
    The works citing `doi`, as ordinary article records merged across sources
    (by DOI, then PMID, then title), newest first: {"doi", "articles",
    "sources": a report per source}. PubMed's list covers citations deposited
    in PubMed Central; Scopus's covers its own index and needs the Scopus key
    (and an entitlement to ask by REFEID); OpenAlex's needs no key.
    `max_results` caps each source. enrich=False skips the per-paper
    open-access and retraction lookups (much faster for long lists).
    """
    doi = _clean_doi(doi)
    if not doi:
        raise ValueError("cited_by needs a DOI, e.g. 10.1000/xyz123.")
    unknown = [k for k in sources if k not in _CITING_SOURCES]
    if unknown:
        raise ValueError(f"Unknown source(s) {', '.join(map(repr, unknown))}; "
                         f"cited_by can ask {', '.join(_CITING_SOURCES)}.")
    jobs, reports = [], {}
    for key in [k for k in _CITING_SOURCES if k in sources]:
        label, fn = _CITING_SOURCES[key]
        if key in _KEY_REQUIRED and not (CONFIG.get(_KEY_REQUIRED[key][0]) or "").strip():
            reports[key] = {"label": label, "status": "no key", "count": None, "total": None,
                            "error": _no_key_message(key), "query": None}
            continue
        jobs.append((key, label, lambda fn=fn: fn(doi, max_results), f"cited by {doi}"))
    groups, ran = _gather(jobs)
    reports.update(ran)
    articles = merge_articles(groups)
    # Newest first; a paper without a year goes last, not first ("n.d." > "2").
    articles.sort(key=_year_key, reverse=True)
    if enrich:
        enrich_access(articles)
        save_doi_cache()
    return {"doi": doi, "articles": articles,
            "sources": {k: reports[k] for k in _CITING_SOURCES if k in reports}}

# ══════════════════════════════════════════════════════════════════════════════
#  DOI SEARCH  (a search box holding only DOIs looks those papers up)
# ══════════════════════════════════════════════════════════════════════════════
# Each ticked source is asked by its own DOI field. The DOIs none of them
# returned are then asked of Crossref, so a real DOI always shows its paper.

MAX_DOIS = 50            # one PubMed lookup (see _DOI_BATCH); Web of Science's page size

# "10.", the registrant's number, "/", then anything but a space: old Wiley
# DOIs hold ; ( ) < > and are DOIs all the same.
_DOI_RE = re.compile(r"10\.\d{4,9}/\S+")
_DOI_ORG = re.compile(r"^(?:https?://)?(?:dx\.|www\.)?doi\.org/", re.I)
# What publishers' links carry after the DOI: the page's view, or a PDF.
_DOI_LINK_TAIL = re.compile(r"(?:/(?:full|abstract|pdf|epdf|epub|fulltext|full\.pdf|meta|"
                            r"references|figures|summary|html))+$|\.pdf$", re.I)
_ARXIV_DOI = re.compile(r"10\.48550/arxiv\.(.+)", re.I)

def _doi_of(token):
    """The DOI one word of the search box stands for, or None."""
    t = re.sub(r"^[(\[<\"']+", "", token)
    if _DOI_ORG.match(t):
        t = urllib.parse.unquote(re.split(r"[?#]", _DOI_ORG.sub("", t))[0])
    elif re.match(r"https?://", t, re.I):
        parts = urllib.parse.urlsplit(t)
        m = re.search(r"(?:^|/)(10\.\d{4,9}/.+)", urllib.parse.unquote(parts.path))
        if m:
            t = _DOI_LINK_TAIL.sub("", m.group(1))
            # bioRxiv and medRxiv put the version, and the view, after it:
            # …/10.1101/2020.03.22.002386v3.full.pdf
            if re.search(r"(?:^|\.)(?:bio|med)rxiv\.org$", parts.hostname or "", re.I):
                t = re.sub(r"v\d+(?:\.[\w.-]+)?$", "", t)
        else:
            # PLOS keeps it in the query: …/article?id=10.1371/journal.pone.0123456
            t = next((v for vals in urllib.parse.parse_qs(parts.query).values()
                      for v in vals if _DOI_RE.fullmatch(v)), "")
    t = t.rstrip(".\"'")
    for close, open_ in ((")", "("), ("]", "["), (">", "<")):
        while t.endswith(close) and t.count(close) > t.count(open_):
            t = t[:-1]
    return t if _DOI_RE.fullmatch(t) else None

def dois_in_query(query):
    """
    The DOIs a search box holds, each once and in the order given, when it
    holds nothing but DOIs: bare, after "doi:" or "DOI", as doi.org links or as
    publisher links with the DOI in them, separated by spaces, commas or
    semicolons. A box with anything else in it is an ordinary search: [].
    """
    q = re.sub(r"\bdoi\s*:?\s*(?=10\.\d)", "", query or "", flags=re.I)
    # A comma or semicolon separates only where the next DOI begins, since
    # old Wiley DOIs have semicolons inside them ("…3.0.CO;2-8").
    q = re.sub(r"[,;]+(?=\s|$|https?://|(?:dx\.|www\.)?doi\.org/|10\.\d)", " ", q, flags=re.I)
    dois, seen = [], set()
    for token in q.split():
        doi = _doi_of(token)
        if not doi:
            return []
        if doi.lower() not in seen:
            seen.add(doi.lower())
            dois.append(doi)
    return dois

def doi_lookup(key, fn, dois, report=None):
    """
    The papers with these DOIs in one source, as (articles, total), asked by
    that source's own DOI field; `fn` is the source's search function. Only a
    record whose DOI is one of those asked is kept: PubMed's DOI field also
    returns the other versions of a Cochrane review. Raises SourceCannotAnswer
    for a source that has no DOIs to look up. `report` goes to Crossref, which
    lists there the DOIs it has no record of (see crossref_records).
    """
    n = len(dois)
    if key == "arxiv":
        ids = [m.group(1) for m in map(_ARXIV_DOI.fullmatch, dois) if m]
        if not ids:
            raise SourceCannotAnswer("arXiv can look up only its own DOIs, "
                                     "the ones beginning 10.48550/arXiv.")
        arts = arxiv_by_ids(ids)
        for a in arts:
            m = re.search(r"/pdf/(.+?)(?:v\d+)?$", a.get("access_link") or "")
            if m:
                a["doi"] = f"10.48550/arXiv.{m.group(1)}"
    elif key in ("pubmed", "cochrane", "guidelines", "bookshelf"):
        arts, _ = fn(" OR ".join(f'"{d}"[AID]' for d in dois), min(10 * n, 500), None, None)
    elif key == "scopus":
        arts, _ = fn(" OR ".join(f"DOI({{{d}}})" for d in dois), 2 * n, None, None)
    elif key == "wos":
        arts, _ = fn("DO=(" + " OR ".join(f'"{d}"' for d in dois) + ")",
                     min(2 * n, MAX_DOIS), None, None)
    elif key == "europepmc":
        arts, _ = fn(" OR ".join(f'DOI:"{d}"' for d in dois), min(3 * n, 300), None, None)
    elif key == "core":
        arts, _ = fn(" OR ".join(f'doi:"{d}"' for d in dois), min(3 * n, 100), None, None)
    elif key == "openalex":
        arts = openalex_by_dois(dois)
    elif key == "semanticscholar":
        arts = semantic_scholar_by_dois(dois)
    elif key == "ieee":
        arts = ieee_by_dois(dois)
    elif key == "crossref":
        arts, _ = crossref_records(dois, report)
    else:
        raise SourceCannotAnswer("Can't be searched by DOI.")
    order = {d.lower(): i for i, d in enumerate(dois)}
    arts = [a for a in arts if (a.get("doi") or "").strip().lower() in order]
    arts.sort(key=lambda a: order[a["doi"].strip().lower()])
    return arts, len(arts)

def _crossref_year(msg):
    for key in ("published-print", "published-online", "issued", "created"):
        parts = (msg.get(key) or {}).get("date-parts") or [[]]
        if parts and parts[0] and parts[0][0]:
            return str(parts[0][0])
    return ""

def _jats_text(s):
    """Plain text out of JATS markup, Crossref's ("<jats:p>") or Europe PMC's
    ("<p>"). A section's title becomes a "Title:" label, except the bare
    "Abstract" heading."""
    s = re.sub(r"<(?:jats:)?title>\s*Abstract\s*</(?:jats:)?title>", " ", s or "", flags=re.I)
    s = re.sub(r"<(?:jats:)?title>(.*?)</(?:jats:)?title>", r" \1: ", s, flags=re.I | re.S)
    s = re.sub(r"</?(?:jats:)?(?:p|sec|list|list-item|h\d)\b[^>]*>", " ", s)
    return html.unescape(" ".join(re.sub(r"<[^>]+>", "", s).split()))

def _crossref_article(msg):
    people = [((au.get("family") or "").strip(), (au.get("given") or "").strip(),
               (au.get("name") or "").strip()) for au in msg.get("author") or []]
    names = [f"{fam}, {given}" if fam and given else fam or name
             for fam, given, name in people if fam or name]
    short = [f"{fam}, {given[0]}." if fam and given else fam or name
             for fam, given, name in people if fam or name][:3]
    journal = ((msg.get("container-title") or [""])[0]
               or ((msg.get("institution") or [{}])[0].get("name") or ""))
    title = _jats_text((msg.get("title") or [""])[0]) or "No title"
    kind = ("chapter" if msg.get("type") in _CROSSREF_CHAPTERS
            else "book" if msg.get("type") in _CROSSREF_BOOKS else None)
    book = None
    if kind:
        # A chapter's containers are its series, if any, then its book; a
        # whole book's, a series or a platform, so a book shows its
        # publisher where a paper shows its journal.
        if kind == "chapter":
            journal = (msg.get("container-title") or [journal])[-1]
        publisher = (msg.get("publisher") or "").strip()
        book = {"kind": kind, "title": journal if kind == "chapter" else title,
                "publisher": publisher, "place": (msg.get("publisher-location") or "").strip(),
                "isbn": list(dict.fromkeys(filter(None, map(_isbn13, msg.get("ISBN") or [])))),
                "editors": [f"{e['family'].strip()}, {e['given'].strip()}" if e.get("given")
                            else e["family"].strip()
                            for e in msg.get("editor") or [] if (e.get("family") or "").strip()],
                "bookshelf": None}
        if kind == "book":
            journal = publisher
    return _article(title=title,
                    authors="; ".join(short) + (" et al." if len(names) > 3 else ""),
                    author_list=names, year=_crossref_year(msg) or "n.d.",
                    journal=journal, doi=msg.get("DOI"), abstract=_jats_text(msg.get("abstract")),
                    cited_by=msg.get("is-referenced-by-count") or None, source="Crossref",
                    pub_types=["Book"] if kind else
                              ["Preprint"] if msg.get("type") == "posted-content" else [],
                    book=book)

def crossref_records(dois, report=None):
    """
    Crossref's record of each DOI, as articles in the order given: what a DOI
    search shows for the papers no searched database returned. The DOIs
    Crossref has no record of are listed in report["unknown"], the ones it did
    not answer for in report["failed"]. Raises, saying why, when it answered
    for none of them.
    """
    ua = "MedSearch/1.0" + (f" (mailto:{_contact_email()})" if _contact_email() else "")
    def one(doi):
        return fetch_json(f"https://api.crossref.org/works/{urllib.parse.quote(doi)}",
                          headers={"User-Agent": ua})
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        answers = list(ex.map(one, dois))
    arts, unknown, failed = [], [], []
    for doi, (data, status) in zip(dois, answers):
        msg = (data or {}).get("message") if status == 200 else None
        if isinstance(msg, dict):
            arts.append(_crossref_article(dict(msg, DOI=msg.get("DOI") or doi)))
        elif status == 404:
            unknown.append(doi)
        else:
            failed.append(doi)
    if report is not None:
        report["unknown"], report["failed"] = unknown, failed
    if failed and not arts and not unknown:
        raise RuntimeError("Crossref didn't respond. Check your connection and try again.")
    # Crossref has no abstract for many papers; PubMed has most of them.
    return enrich_access(fill_abstracts_from_pubmed(arts)), 0

def _doi_missing_text(unknown, failed):
    """What a DOI search says about the DOIs it found no paper for."""
    def listed(ds):
        return ds[0] if len(ds) == 1 else ", ".join(ds[:-1]) + " and " + ds[-1]
    parts = []
    if unknown:
        it = "it" if len(unknown) == 1 else "them"
        parts.append(f"Nothing was found for {listed(unknown)} in the databases searched, and "
                     f"Crossref has no record of {it}: check {it} for "
                     f"{'a typo' if len(unknown) == 1 else 'typos'}.")
    if failed:
        parts.append(f"Crossref did not answer for {listed(failed)}, so "
                     f"{'it was' if len(failed) == 1 else 'they were'} not looked up there. "
                     "Try again in a moment.")
    return " ".join(parts)

def _first_author(a):
    names = a.get("author_list") or [n for n in (a.get("authors") or "").split(";") if n.strip()]
    if not names:
        return ""
    first = names[0].replace(" et al.", "").strip()
    # "Surname, Given" (PubMed) and "Surname G." (Scopus) both become "Surname".
    return re.sub(r"(?:\s+[A-Z]\.(?:-?[A-Z]\.)*)+$", "", first.split(",")[0]).strip()

def compact_line(a):
    """One line per paper: year · first author · journal · title · DOI · sources."""
    ident = f"doi:{a['doi']}" if a.get("doi") else (f"PMID {a['pmid']}" if a.get("pmid") else "no DOI")
    found = "+".join(a.get("found_in") or [a.get("source") or "?"])
    parts = [str(a.get("year") or "n.d."), _first_author(a) or "(no author)",
             a.get("journal") or "", a.get("title") or "No title", ident, found]
    return " · ".join(p for p in parts if p)

def compact_report(result):
    """
    Printable text for what merged_search or cited_by returned: one line per
    source (its count, or FAILED / NO KEY / NOT INDEXED with the reason), then
    one line per paper.
    """
    lines = []
    for rep in result.get("sources", {}).values():
        if rep["status"] == "ok":
            of = f" of {rep['total']}" if rep.get("total") and rep["total"] != rep["count"] else ""
            sent = f"  [sent: {rep['query']}]" if rep.get("query") else ""
            lines.append(f"{rep['label']}: {rep['count']}{of}{sent}")
        else:
            lines.append(f"{rep['label']}: {rep['status'].upper()} — {rep['error']}")
    lines.append(f"{len(result.get('articles', []))} papers after merging")
    lines += [compact_line(a) for a in result.get("articles", [])]
    return "\n".join(lines)

# ══════════════════════════════════════════════════════════════════════════════
#  EXPORT
# ══════════════════════════════════════════════════════════════════════════════

def _author_names(a):
    """Full author list for export: the source's complete list when we have
    it, else the display string split back into names (minus "et al.")."""
    if a.get("author_list"):
        return list(a["author_list"])
    raw = (a.get("authors") or "").replace(" et al.", "")
    if raw == "ClinicalTrials.gov":
        return []
    return [n.strip() for n in raw.split(";") if n.strip()]

_BIB_SPECIAL = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "&": r"\&",
                "%": r"\%", "#": r"\#", "_": r"\_", "$": r"\$",
                "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}

def _bib(text):
    """Escape a value for a BibTeX field. Unbalanced braces in a title used to
    break the whole .bib file; LaTeX specials break the document that cites it."""
    return "".join(_BIB_SPECIAL.get(ch, ch) for ch in str(text or ""))

def _bib_key(a, i, used):
    first = (_author_names(a) or ["anon"])[0]
    surname = first.split(",")[0].split()[-1] if first.strip() else "anon"
    base = re.sub(r"[^A-Za-z0-9]", "", surname) or "anon"
    base += re.sub(r"\D", "", str(a.get("year", "")))[:4]
    key, n = base, 1
    while key in used:
        n += 1
        key = f"{base}{chr(ord('a') + n - 2)}" if n <= 27 else f"{base}_{i}"
    used.add(key)
    return key

# ── Where exports go (his choice, 20 Oct) ──────────────────────────────────
# The Mac: a folder INSIDE MedSearch.app (Contents/Exports), out of the home
# folder. It goes with the app: the updater carries it into the new app
# (_swap_script), and Uninstall puts it in the Trash with the app. When the
# app cannot be written to (a source run, an app installed by another user
# on a shared Mac), the home folder's medsearch_exports, as before.
# iOS: the folder the person picked once in Files (Downloads), held by a
# security-scoped bookmark the shell keeps (ios/src/medsearch/exports.py):
# an app cannot write to Downloads without that one pick. The shell sets
# EXPORTS_FOLDER to a function that opens that folder for the length of a
# `with`, yielding its Path, or None when none is picked or it has gone.
# Windows: the home folder's medsearch_exports, as before.
EXPORTS_FOLDER = None
# And a function giving that folder's name for Settings (None: none picked).
EXPORTS_FOLDER_NAME = None

# The app's own windows follow Settings › Appearance through this: the Mac's
# GUI start and the iOS shell set it to a function taking "system", "light"
# or "dark" (the page follows by itself).
APPEARANCE_HOOK = None
APPEARANCES = ("system", "light", "dark")


def appearance():
    """Settings › Appearance: system, light or dark."""
    value = CONFIG.get("appearance")
    return value if value in APPEARANCES else "system"


def _tell_appearance_hook():
    if APPEARANCE_HOOK is not None:
        try:
            APPEARANCE_HOOK(appearance())
        except Exception as e:
            print(f"  appearance: the windows were not told ({e})")


def exports_folder_name():
    """iOS: the picked folder's name, shown in Settings; None elsewhere or
    while none is picked."""
    try:
        return EXPORTS_FOLDER_NAME() if EXPORTS_FOLDER_NAME else None
    except Exception:
        return None


class NeedsFolder(Exception):
    """iOS: no folder picked for exports yet (or it has gone)."""


def _exports_in_app():
    """MedSearch.app/Contents/Exports, when this is the installed Mac app and
    it can be written to; else None."""
    if sys.platform != "darwin" or not getattr(sys, "frozen", False):
        return None
    folder = _this_bundle() / "Contents" / "Exports"
    try:
        folder.mkdir(exist_ok=True)
        probe = folder / ".medsearch-write-test"
        probe.write_bytes(b"")
        probe.unlink()
    except OSError:
        return None
    return folder


def _move_old_exports(into):
    """The exports from before (~/medsearch_exports) move into the app's
    folder once, and the emptied folder goes. A name already taken there is
    left where it was."""
    old = Path.home() / "medsearch_exports"
    if not old.is_dir():
        return
    for f in old.iterdir():
        target = into / f.name
        if not target.exists():
            try:
                shutil.move(str(f), str(target))
            except OSError:
                pass
    try:
        old.rmdir()                     # only when emptied
    except OSError:
        pass


from contextlib import contextmanager

@contextmanager
def exports_folder():
    """The folder an export is written to, for the length of a `with`.
    Raises NeedsFolder on iOS while no folder has been picked."""
    if sys.platform == "ios":
        if EXPORTS_FOLDER is None:          # no shell to ask: the app's own Documents
            folder = _documents_dir("Documents")
            folder.mkdir(parents=True, exist_ok=True)
            yield folder
            return
        with EXPORTS_FOLDER() as folder:
            if folder is None:
                raise NeedsFolder()
            yield Path(folder)
        return
    folder = _exports_in_app()
    if folder is not None:
        _move_old_exports(folder)
    else:
        folder = Path.home() / "medsearch_exports"
        folder.mkdir(parents=True, exist_ok=True)
    yield folder


def do_export(articles, query, fmt, synthesis="", base=None):
    ts   = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe = re.sub(r"[^\w]+", "_", query)[:40]
    if base is None:
        with exports_folder() as folder:
            return do_export(articles, query, fmt, synthesis, base=folder)
    paths = []
    # The AI's own text travels with its warning: an exported file is read,
    # and passed on, away from MedSearch.
    ai_note = ("Written by AI: it can be wrong or leave things out. "
               "Check it against the papers. Not medical advice.")
    if fmt in ("md", "all"):
        p = base / f"medsearch_{safe}_{ts}.md"
        lines = [f"# MedSearch Results\n\n**Query:** {query}  \n"
                 f"**Date:** {datetime.now().strftime('%Y-%m-%d %H:%M')}  \n"
                 f"**Articles:** {len(articles)}\n\n"
                 + (f"> **AI summaries and syntheses in this file.** {ai_note}\n\n"
                    if synthesis or any(a.get("oneliner") for a in articles) else "")
                 + "---\n"]
        for i, a in enumerate(articles, 1):
            lines.append(f"## {i}. {a['title']}\n")
            if a.get("retraction") == "retracted":
                lines.append("**⚠ RETRACTED**  \n")
            lines.append(f"**Source:** {a['source']} | **Year:** {a['year']}  \n")
            if a.get("pub_types"):
                lines.append(f"**Type:** {', '.join(a['pub_types'])}  \n")
            lines.append(f"**Authors:** {'; '.join(_author_names(a))}  \n")
            bk = a.get("book")
            if bk:
                if bk["kind"] == "chapter" and bk.get("title"):
                    lines.append(f"**In:** {bk['title']}  \n")
                if bk.get("editors"):
                    lines.append(f"**Editors:** {'; '.join(bk['editors'])}  \n")
                if bk.get("publisher"):
                    lines.append(f"**Publisher:** {bk['publisher']}  \n")
                if bk.get("isbn"):
                    lines.append(f"**ISBN:** {', '.join(bk['isbn'])}  \n")
                where, page = _book_page(bk)
                if page:
                    lines.append(f"**{where}:** {page}  \n")
            if a.get("doi"): lines.append(f"**DOI:** https://doi.org/{a['doi']}  \n")
            if a.get("pmid"): lines.append(f"**PMID:** {a['pmid']}  \n")
            if a.get("oneliner"): lines.append(f"**AI summary:** _{a['oneliner']}_  \n")
            lines.append(f"\n{a.get('abstract','')}\n\n---\n")
        if synthesis: lines.append(f"\n## AI Synthesis\n\n> {ai_note}\n\n{synthesis}\n")
        p.write_text("".join(lines), encoding="utf-8"); paths.append(str(p))
    if fmt in ("bib", "all"):
        p = base / f"medsearch_{safe}_{ts}.bib"
        entries, used = [], set()
        for i, a in enumerate(articles, 1):
            bk = a.get("book")
            fields = [("title", "{" + _bib(a["title"]) + "}"),
                      # BibTeX separates authors with " and "; "; " made one garbled name
                      ("author", " and ".join(_bib(n) for n in _author_names(a))),
                      ("year", _bib(re.sub(r"\D", "", str(a.get("year", "")))[:4]))]
            if bk:
                # A chapter is a part of a book (@incollection), with the book's
                # title and editors; a whole book is a @book.
                if bk["kind"] == "chapter":
                    fields.append(("booktitle", "{" + _bib(bk.get("title") or "") + "}"
                                   if bk.get("title") else ""))
                    fields.append(("editor", " and ".join(_bib(n) for n in bk.get("editors") or [])))
                fields += [("publisher", _bib(bk.get("publisher") or "")),
                           ("address", _bib(bk.get("place") or "")),
                           ("isbn", _bib(", ".join(bk.get("isbn") or [])))]
                fields.append(("url", _bib(_book_page(bk)[1] or "")))
            else:
                fields.append(("journal", _bib(a.get("journal", ""))))
            if a.get("doi"):  fields.append(("doi", _bib(a["doi"])))
            if a.get("pmid"): fields.append(("pmid", _bib(a["pmid"])))
            if a.get("abstract"): fields.append(("abstract", _bib(a["abstract"])))
            if a.get("retraction") == "retracted": fields.append(("note", "RETRACTED"))
            body = ",\n".join(f"  {k} = {{{v}}}" for k, v in fields if v)
            kind = ("incollection" if bk["kind"] == "chapter" else "book") if bk else "article"
            entries.append(f"@{kind}{{{_bib_key(a, i, used)},\n{body}\n}}")
        p.write_text("\n\n".join(entries) + "\n", encoding="utf-8"); paths.append(str(p))
    if fmt in ("ris", "all"):
        p = base / f"medsearch_{safe}_{ts}.ris"
        lines = []
        for a in articles:
            bk = a.get("book")
            kind = ("CHAP" if bk["kind"] == "chapter" else "BOOK") if bk else "JOUR"
            lines += [f"TY  - {kind}", f"TI  - {a['title']}"]
            # RIS takes one AU line per author
            lines += [f"AU  - {n}" for n in _author_names(a)]
            lines.append(f"PY  - {re.sub(r'[^0-9]', '', str(a.get('year', '')))[:4]}")
            if not bk:
                lines.append(f"T2  - {a.get('journal','')}")
            else:
                # T2 is a chapter's book; A2 its editors.
                if bk["kind"] == "chapter" and bk.get("title"):
                    lines.append(f"T2  - {bk['title']}")
                lines += [f"A2  - {n}" for n in bk.get("editors") or []]
                if bk.get("publisher"): lines.append(f"PB  - {bk['publisher']}")
                if bk.get("place"):     lines.append(f"CY  - {bk['place']}")
                lines += [f"SN  - {n}" for n in bk.get("isbn") or []]
            if a.get("doi"):      lines.append(f"DO  - {a['doi']}")
            if a.get("pmid"):     lines.append(f"AN  - {a['pmid']}")
            if a.get("access_link"): lines.append(f"UR  - {a['access_link']}")
            if a.get("abstract"): lines.append(f"AB  - {' '.join(a['abstract'].split())}")
            if a.get("retraction") == "retracted": lines.append("N1  - RETRACTED")
            lines += ["ER  - ", ""]
        p.write_text("\n".join(lines), encoding="utf-8"); paths.append(str(p))
    return paths

# ══════════════════════════════════════════════════════════════════════════════
#  ZOTERO EXPORT  (via the local connector on port 23119)
# ══════════════════════════════════════════════════════════════════════════════

ZOTERO_CONNECTOR = "http://127.0.0.1:23119"

def _parse_creators(authors_str):
    """
    Turn our 'Lastname, F.; Lastname2, G.; ...' author string into Zotero's
    creators array: [{creatorType, firstName, lastName}, ...].
    Handles the ' et al.' suffix and single-field names gracefully.
    """
    creators = []
    if not authors_str:
        return creators
    cleaned = authors_str.replace(" et al.", "").strip()
    for chunk in cleaned.split(";"):
        name = chunk.strip()
        if not name:
            continue
        if "," in name:
            last, first = name.split(",", 1)
            creators.append({"creatorType":"author",
                             "firstName":first.strip(),
                             "lastName":last.strip()})
        else:
            # No comma — store as a single-field name (Zotero supports this)
            creators.append({"creatorType":"author", "name":name})
    return creators

def article_to_zotero_item(a):
    """Map one of our article dicts to a Zotero item: a journalArticle, or for
    a book a book, and for a chapter a bookSection."""
    bk = a.get("book")
    item = {
        "itemType":         "journalArticle",
        "title":            a.get("title",""),
        "creators":         _parse_creators("; ".join(_author_names(a))),
        "publicationTitle": a.get("journal",""),
        "date":             str(a.get("year","")),
        "abstractNote":     a.get("abstract","") or "",
        "tags":             [{"tag": "MedSearch"}],
    }
    extra = []
    if bk:
        del item["publicationTitle"]
        item["itemType"] = "bookSection" if bk["kind"] == "chapter" else "book"
        if bk["kind"] == "chapter" and bk.get("title"):
            item["bookTitle"] = bk["title"]
        item["creators"] += [dict(c, creatorType="editor")
                             for c in _parse_creators("; ".join(bk.get("editors") or []))]
        for field, value in (("publisher", bk.get("publisher")), ("place", bk.get("place")),
                             ("ISBN", " ".join(bk.get("isbn") or []))):
            if value:
                item[field] = value
    if a.get("doi"):
        # Zotero keeps a DOI field on articles only; elsewhere it reads one
        # from the Extra field.
        if bk:
            extra.append(f"DOI: {a['doi']}")
        else:
            item["DOI"] = a["doi"]
        item["url"] = f"https://doi.org/{a['doi']}"
    elif bk and _book_page(bk)[1]:
        item["url"] = _book_page(bk)[1]
    elif a.get("pmid"):
        item["url"] = f"https://pubmed.ncbi.nlm.nih.gov/{a['pmid']}/"
    if a.get("pmid"):
        # store PMID in the Extra field, a common convention
        extra.append(f"PMID: {a['pmid']}")
    if a.get("retraction") == "retracted":
        extra.append("RETRACTED")
    if extra:
        item["extra"] = "\n".join(extra)
    return item

def zotero_ping():
    """Return True if the Zotero desktop app's connector is reachable."""
    try:
        req = urllib.request.Request(f"{ZOTERO_CONNECTOR}/connector/ping",
                                     headers={"User-Agent":"MedSearch"})
        with urllib.request.urlopen(req, timeout=3) as r:
            return r.status == 200
    except Exception:
        return False

def zotero_save(articles):
    """
    POST items to the local Zotero connector's /connector/saveItems endpoint.
    Returns (ok, message). Zotero must be open with the connector available.
    """
    items = [article_to_zotero_item(a) for a in articles]
    payload = json.dumps({
        "items": items,
        "uri":   "https://medsearch.local",
        "sessionID": f"medsearch-{int(time.time())}",
    }).encode()
    req = urllib.request.Request(
        f"{ZOTERO_CONNECTOR}/connector/saveItems",
        data=payload,
        headers={"Content-Type":"application/json",
                 "User-Agent":"MedSearch",
                 "X-Zotero-Connector-API-Version":"3"},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30):
            return True, f"{len(items)} item(s) sent to Zotero."
    except urllib.error.HTTPError as e:
        body = ""
        try: body = e.read().decode()[:200]
        except Exception: pass
        return False, f"Zotero returned error {e.code}. {body}"
    except Exception as e:
        return False, f"Could not reach Zotero: {e}"


# ── Zotero's web API: saving without the desktop app (20 Oct) ───────────────
# The iPhone has no Zotero connector, and a Mac without Zotero open has none
# either. With a Zotero API key (zotero.org/settings/keys, write access) the
# items go straight into the person's online library, which every Zotero app
# then syncs, the iPhone's included. The key is a secret like the others: in
# the Keychain, and so on the iPhone too through iCloud Keychain. The items are
# the connector's (article_to_zotero_item), whose fields are Zotero's own.
ZOTERO_API = "https://api.zotero.org"
_ZOTERO_USERS = {}                  # key -> the user id it belongs to


def _zotero_key():
    return (CONFIG.get("zotero_api_key") or "").strip()


def _zotero_request(path, key, payload=None):
    req = urllib.request.Request(
        f"{ZOTERO_API}{path}",
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Zotero-API-Key": key, "Zotero-API-Version": "3",
                 "Content-Type": "application/json", "User-Agent": "MedSearch"},
        method="POST" if payload is not None else "GET")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode() or "{}")


def zotero_web_save(articles):
    """POST items to the key owner's Zotero library. Returns (ok, message)."""
    key = _zotero_key()
    try:
        uid = _ZOTERO_USERS.get(key)
        if uid is None:
            info = _zotero_request("/keys/current", key)
            uid = info.get("userID")
            if not uid:
                return False, "Zotero did not say whose key this is. Check it at zotero.org/settings/keys."
            if not (((info.get("access") or {}).get("user") or {}).get("write")):
                return False, ("This Zotero key can only read. At zotero.org/settings/keys, edit it and "
                               "tick \"Allow write access\".")
            _ZOTERO_USERS[key] = uid
        items = [article_to_zotero_item(a) for a in articles]
        saved, failed = 0, []
        for i in range(0, len(items), 50):              # the API takes 50 at a time
            answer = _zotero_request(f"/users/{uid}/items", key, items[i:i + 50])
            saved += len(answer.get("successful") or answer.get("success") or {})
            failed += [f.get("message", "") for f in (answer.get("failed") or {}).values()]
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            _ZOTERO_USERS.pop(key, None)
            return False, "Zotero refused the key. Check it at zotero.org/settings/keys, with write access."
        return False, f"Zotero answered {e.code}. Try again in a minute."
    except Exception as e:
        return False, f"Could not reach Zotero: {e}"
    if failed and not saved:
        return False, f"Zotero did not take the item: {failed[0][:160]}"
    word = "item" if saved == 1 else "items"
    return True, (f"{saved} {word} saved to your Zotero library." +
                  (f" {len(failed)} could not be saved." if failed else ""))


def zotero_send(articles):
    """The desktop app's connector when it is running (it files into the
    collection open there); otherwise the web API with the person's key.
    Returns a JSON-able answer for the page."""
    if sys.platform != "ios" and zotero_ping():
        ok, msg = zotero_save(articles)
        return {"ok": ok, "available": True, "via": "app", "message": msg}
    if _zotero_key():
        ok, msg = zotero_web_save(articles)
        return {"ok": ok, "available": True, "via": "web", "message": msg}
    return {"ok": False, "available": False, "need_key": True,
            "message": ("To save straight into your Zotero library, add a Zotero API key in "
                        "Settings, where a link creates one at zotero.org."
                        if sys.platform == "ios" else
                        "Zotero isn't running. Open the Zotero desktop app, or add a Zotero API key "
                        "in Settings to save without it.")}


# ══════════════════════════════════════════════════════════════════════════════
#  SESSION STORE  (in-memory, per-process)
# ══════════════════════════════════════════════════════════════════════════════

HISTORY_FILE = CONFIG_DIR / "history.json"
_HISTORY_MAX = 50

def _load_history():
    try:
        items = json.loads(HISTORY_FILE.read_text())
        return [str(q) for q in items if str(q).strip()][-_HISTORY_MAX:]
    except Exception:
        return []

def _save_history():
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        HISTORY_FILE.write_text(json.dumps(SESSION["history"][-_HISTORY_MAX:], indent=2))
    except Exception:
        pass

# Recent searches persist across launches; results stay per-process.
# offsets: per-source start of the NEXT "load more" batch.
SESSION = {"articles": [], "query": "", "history": _load_history(),
           "last_synthesis": "", "offsets": {}}

# ══════════════════════════════════════════════════════════════════════════════
#  FLASK ROUTES
# ══════════════════════════════════════════════════════════════════════════════

@app.before_request
def _guard():
    # Only answer requests addressed to the loopback name we serve on. A DNS-
    # rebinding page arrives with its own hostname and is refused here.
    host = (request.host or "").rsplit(":", 1)[0]
    if host not in ("127.0.0.1", "localhost"):
        return "Forbidden", 403
    if request.path in _OPEN_PATHS or request.path.startswith("/static/"):
        return None
    token = request.headers.get("X-MedSearch-Token") or request.args.get("t") or ""
    if not hmac.compare_digest(token, APP_TOKEN):
        return jsonify({"ok": False, "error": "forbidden",
                        "message": "This request didn't come from the MedSearch window."}), 403
    return None

@app.after_request
def _no_framing(resp):
    resp.headers["X-Frame-Options"] = "DENY"
    return resp

def _json_body():
    """The request's JSON object, or {} for a missing or malformed body."""
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}

def _int_or_none(v):
    try:
        return int(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None

def _asset_version():
    """A short hash of the page's own CSS/JS, appended to their URLs. The
    embedded browser caches static files, and after an update it must never
    pair the new HTML with yesterday's script."""
    h = hashlib.sha256()
    for rel in ("static/css/app.css", "static/css/touch.css",
                "static/js/boot.js", "static/js/app.js"):
        try:
            h.update((RESOURCE_DIR / rel).read_bytes())
        except OSError:
            pass
    return h.hexdigest()[:10]

ASSET_V = _asset_version()

def _start_sources():
    """The databases the top bar starts with: the ones last ticked, and PubMed
    when none (a search needs at least one)."""
    known = {k for k, *_ in SOURCES}
    saved = CONFIG.get("search_sources")
    ticked = [k for k in saved if k in known] if isinstance(saved, list) else []
    return ticked or ["pubmed"]

@app.route("/appearance", methods=["POST"])
def remember_appearance():
    """Settings › Appearance, kept and passed to the app's own windows."""
    value = _json_body().get("appearance")
    if value not in APPEARANCES:
        return jsonify({"ok": False, "message": "Appearance is system, light or dark."}), 400
    CONFIG["appearance"] = value
    save_config(CONFIG)
    _tell_appearance_hook()
    return jsonify({"ok": True, "appearance": value})

@app.route("/languages", methods=["POST"])
def remember_languages():
    """The languages set under Options, kept for the next start."""
    given = _json_body().get("languages")
    if not isinstance(given, list):
        return jsonify({"ok": False, "message": "No list of languages was sent."}), 400
    CONFIG["languages"] = language_filter(given)
    save_config(CONFIG)
    return jsonify({"ok": True, "languages": CONFIG["languages"]})

@app.route("/sources", methods=["POST"])
def remember_sources():
    """The user's own ticks in the Databases panel, kept for the next start."""
    given = _json_body().get("sources")
    if not isinstance(given, list):
        return jsonify({"ok": False, "message": "No list of databases was sent."}), 400
    known = [k for k, *_ in SOURCES]
    CONFIG["search_sources"] = [k for k in known if k in given]
    save_config(CONFIG)
    return jsonify({"ok": True, "sources": CONFIG["search_sources"]})

@app.route("/")
def index():
    pull_library_setup()      # the other device's libraries, if newer (iCloud Keychain)
    has_key = ai_ready()
    ai_pref = CONFIG.get("ai_enabled", True)
    # Optional deep-link from a launch with --query: /?q=...&src=...
    auto_query  = (request.args.get("q") or "").strip()
    auto_source = (request.args.get("src") or CONFIG.get("default_source","pubmed") or "pubmed").strip()
    return render_template("index.html",
                           token=APP_TOKEN,
                           asset_v=ASSET_V,
                           ai_on=(has_key and ai_pref),   # active only if key AND enabled
                           has_ai_key=has_key,             # whether a key exists at all
                           ai_provider=ai_provider(),      # which service the AI talks to
                           ai_provider_label=PROVIDERS[ai_provider()]["label"],
                           history=SESSION["history"][-10:],
                           saved=load_saved(),
                           show_onboarding=not CONFIG.get("onboarding_seen", False),
                           app_version=get_local_version(),
                           has_scopus=bool((CONFIG.get("scopus_api_key","") or "").strip()),
                           has_wos=bool((CONFIG.get("wos_api_key","") or "").strip()),
                           has_ieee=bool(_key("ieee_api_key")),
                           has_semanticscholar=bool(_key("semantic_scholar_api_key")),
                           has_googlebooks=bool(_key("google_books_api_key")),
                           institution_proxies=CONFIG.get("institution_proxies", []),
                           library_resources=library_resources(),
                           languages=language_filter(CONFIG.get("languages")),
                           language_names=[[c, n] for c, (n, _b, _t) in LANGUAGES.items()],
                           active_resources=active_resources(),
                           library_resource_presets=LIBRARY_RESOURCES,
                           active_proxy=CONFIG.get("active_proxy", 0),
                           sources=_start_sources(),
                           auto_query=auto_query,
                           auto_source=auto_source,
                           on_windows=(sys.platform == "win32"),
                           # The iOS app is updated by the App Store (or Xcode):
                           # no update check, no Updates field in Settings.
                           on_ios=(sys.platform == "ios"),
                           exports_folder_name=exports_folder_name(),
                           appearance=appearance(),
                           installed=(_install_kind() != "source"))

@app.route("/ping")
def ping():
    """Lets a second launch recognise that MedSearch is already running."""
    return jsonify({"app": "medsearch", "version": get_local_version()})

# The native window, once created, so a second launch can bring it forward.
_MAIN_WINDOW = None
# The menu bar item (statusbar.py), on macOS once the window exists.
_STATUSBAR = None

@app.route("/focus", methods=["POST"])
def focus_window():
    w = _MAIN_WINDOW
    if _STATUSBAR is not None:
        # The window may be hidden in the menu bar, with no Dock icon: showing it
        # through the menu bar item brings both back (and un-minimises it). The
        # Windows tray hands the same to its GUI thread itself.
        if sys.platform == "darwin":
            from PyObjCTools import AppHelper
            AppHelper.callAfter(_STATUSBAR.show)
        else:
            _STATUSBAR.show()
        # AppKit work happens on the main thread, so the answer can only say
        # whether there is a window to show, which is what the caller needs:
        # false means "no native window here, open the browser instead".
        return jsonify({"ok": w is not None})
    if w is not None:
        try:
            w.restore()
            w.show()
            # Toggling on_top is pywebview's portable way to raise a window.
            w.on_top = True
            w.on_top = False
        except Exception:
            pass
    return jsonify({"ok": w is not None})

@app.route("/usage")
def usage_report():
    """What the AI has cost this month, for the Settings panel."""
    u = load_usage()
    return jsonify({"month": u["month"], "cost": round(u["cost"], 4),
                    "calls": u["calls"], "unpriced_calls": u.get("unpriced_calls", 0),
                    "cap": ai_cap(), "cap_on": ai_cap_on(), "cap_amount": ai_cap_amount(),
                    "over_cap": ai_over_cap()})


@app.route("/ai/local/models", methods=["POST"])
def ai_local_models():
    """The models the local server offers, for the list in Settings."""
    try:
        base = clean_local_url(_json_body().get("url"))
        return jsonify({"ok": True, "url": base, "models": local_models(base)})
    except (ValueError, RuntimeError) as e:
        return jsonify({"ok": False, "message": str(e)})

@app.route("/ai/toggle", methods=["POST"])
def ai_toggle():
    """Turn AI features on/off (user preference, persisted)."""
    data = _json_body()
    CONFIG["ai_enabled"] = bool(data.get("enabled", True))
    save_config(CONFIG)
    return jsonify({"ok": True, "ai_enabled": CONFIG["ai_enabled"]})

@app.route("/proxy/active", methods=["POST"])
def set_active_proxy():
    """
    Set which institution is active (persisted). The index refers to the
    frontend's merged list (predefined UniTN/ASUIT/FBK first, then customs),
    which buildInstitutions() reconstructs deterministically, so we just store
    the integer. -1 means "no library / don't proxy".
    """
    data = _json_body()
    try:
        CONFIG["active_proxy"] = int(data.get("index", 0))
    except Exception:
        CONFIG["active_proxy"] = 0
    save_config(CONFIG)
    return jsonify({"ok": True, "active_proxy": CONFIG["active_proxy"]})

@app.route("/guidelines/bodies")
def guideline_bodies():
    """List the available national guideline bodies (for the country picker)."""
    out = [{"code": code, "name": b["name"], "country": b["country"],
            "prefill": b["prefill"]}
           for code, b in NATIONAL_GUIDELINE_BODIES.items()]
    # stable, country-name order
    out.sort(key=lambda x: x["country"])
    return jsonify({"bodies": out, "selected": CONFIG.get("guideline_country", "")})

@app.route("/guidelines/country", methods=["POST"])
def remember_guideline_country():
    """The country picked in the guidelines panel, kept the moment it is
    picked: kept only when its button was pressed, a pick without a press
    was lost at the next start (every update, his Mac, 21 Oct)."""
    code = (_json_body().get("country") or "").strip().lower()
    if code not in NATIONAL_GUIDELINE_BODIES:
        return jsonify({"ok": False, "message": "Unknown country."}), 400
    CONFIG["guideline_country"] = code
    save_config(CONFIG)
    return jsonify({"ok": True, "country": code})

@app.route("/guidelines/link", methods=["POST"])
def guideline_link():
    """
    Build the URL to open for a national guideline body. If the body supports a
    query parameter, the current search query is pre-filled; otherwise we return
    the portal/search URL for the user to type into. Also persists the chosen
    country so it's remembered.
    """
    data = _json_body()
    code = (data.get("country") or "").strip().lower()
    query = (data.get("query") or "").strip()
    body = NATIONAL_GUIDELINE_BODIES.get(code)
    if not body:
        return jsonify({"ok": False, "message": "Unknown country."}), 200
    # Remember the selection
    CONFIG["guideline_country"] = code
    save_config(CONFIG)
    url = body["url"]
    prefilled = False
    if body["prefill"] and "{q}" in url:
        if query:
            url = url.replace("{q}", urllib.parse.quote(query))
            prefilled = True
        else:
            # no query to fill — strip to the bare search page
            url = url.split("?")[0]
    return jsonify({"ok": True, "url": url, "name": body["name"],
                    "country": body["country"], "prefilled": prefilled})

@app.route("/onboarding/dismiss", methods=["POST"])
def onboarding_dismiss():
    CONFIG["onboarding_seen"] = True
    save_config(CONFIG)
    return jsonify({"ok": True})

# ── Second launch → running window search handoff ─────────────────────────
# A second launch (e.g. `app.py --query …`) can't reach into the running
# window directly (separate process). It POSTs the search here; the window
# polls /pending_search and runs anything queued, so the search happens INSIDE
# the existing window. The menu bar item is in-process and doesn't need this.
_PENDING_SEARCH = {"query": None, "source": None, "ts": 0}

@app.route("/queue_search", methods=["POST"])
def queue_search():
    """Menu-bar app posts a search request to be picked up by the native window."""
    data = _json_body()
    query = (data.get("query") or "").strip()
    source = (data.get("source") or CONFIG.get("default_source", "pubmed")).strip()
    if not query:
        return jsonify({"ok": False, "message": "Empty query."}), 200
    _PENDING_SEARCH["query"] = query
    _PENDING_SEARCH["source"] = source
    _PENDING_SEARCH["ts"] = time.time()
    return jsonify({"ok": True})

@app.route("/pending_search")
def pending_search():
    """Native window polls this; returns and clears any queued search."""
    q = _PENDING_SEARCH["query"]
    if not q:
        return jsonify({"pending": False})
    src = _PENDING_SEARCH["source"]
    # Clear it so it runs once.
    _PENDING_SEARCH["query"] = None
    _PENDING_SEARCH["source"] = None
    return jsonify({"pending": True, "query": q, "source": src})

# ── Auto-update routes ─────────────────────────────────────────────────────

CHANGELOG_FILE = "CHANGELOG.md"

def _published_commit():
    """The commit GitHub's main branch is at now, "main" when GitHub answers
    but not as expected, or None when GitHub cannot be reached.

    raw.githubusercontent.com goes on serving a file of main for five minutes
    after a push, so a new version was seen up to five minutes late. GitHub's
    API is current, but it counts every call, even "not modified", against 60 an
    hour per internet address, which a hospital's Macs share. git's own answer
    to "which commit is main at?" is current and not counted, and a file at a
    given commit never changes, so its cached copy is always the right one."""
    refs, status = http_get(GITHUB_REFS, timeout=8)
    if refs is None:
        return None if status == 0 else "main"
    m = re.search(r"([0-9a-f]{40}) refs/heads/main\n", refs)
    return m.group(1) if m else "main"

def _github_file(name, commit):
    """A file of the published MedSearch at that commit, or None."""
    body, _ = http_get(f"{GITHUB_RAW}/{commit}/{name}", timeout=8)
    return body

def _today():
    return datetime.now().strftime("%Y-%m-%d")

def _update_deferred(version):
    """Whether "Later" was pressed today on the offer of this version. A newer
    version than the one put off is offered at once."""
    later = CONFIG.get("update_later")
    return (isinstance(later, dict) and later.get("version") == version
            and later.get("day") == _today())


def changelog_entry(text, version):
    """The lines under `## <version>` in a CHANGELOG, as a list. Empty when the
    file has no entry for it — a version with nothing written about it must not
    invent anything."""
    out, inside = [], False
    for line in (text or "").splitlines():
        if line.startswith("## "):          # a heading ends the previous entry
            inside = line[3:].strip() == str(version).strip()
            continue
        if inside and line.strip().startswith("- "):
            out.append(line.strip()[2:].strip())
    return out[:8]


@app.route("/update/check")
def update_check():
    """Compare local VERSION with the one on GitHub. No git needed for the check.

    An installed MedSearch (the installers') is offered a version only once its
    installer is on GitHub: the Release is built after the push, and an offer
    that cannot be carried out yet is no offer."""
    local = get_local_version()
    commit = _published_commit()
    body = _github_file("VERSION", commit) if commit else None
    if not body:
        return jsonify({"ok": False, "reason": "offline",
                        "local": local})
    remote = body.strip()
    newer = _version_tuple(remote) > _version_tuple(local)
    kind = _install_kind()
    update_available = newer
    if kind in ("mac_app", "windows_app"):
        update_available = newer and _release_published(remote) is True
    # What the new version changes, read from the same place it is published.
    changes = []
    if update_available:
        changes = changelog_entry(_github_file(CHANGELOG_FILE, commit), remote)
    return jsonify({
        "ok": True,
        "local": local,
        "remote": remote,
        "kind": kind,
        "update_available": update_available,
        # Only an installed MedSearch replaces itself.
        "can_apply": kind != "source",
        "changes": changes,
        # Put off today: the window does not offer it by itself (Settings does).
        "deferred": update_available and _update_deferred(remote),
    })

@app.route("/update/later", methods=["POST"])
def update_later():
    """The update offer was put off: not offered again by itself until tomorrow,
    even across a restart."""
    version = str(_json_body().get("version") or "").strip()
    if not re.fullmatch(r"[\w.\- ]{1,20}", version):
        return jsonify({"ok": False, "message": "No version was sent."}), 400
    CONFIG["update_later"] = {"version": version, "day": _today()}
    save_config(CONFIG)
    return jsonify({"ok": True})

@app.route("/update/apply", methods=["POST"])
def update_apply():
    """Update the installed MedSearch to the version published on GitHub. Run
    from source, MedSearch leaves its folder to whoever keeps it."""
    kind = _install_kind()
    if kind == "source":
        return jsonify({"ok": False,
                        "message": "This copy of MedSearch can't update itself. Download the "
                                   "new version from github.com/H4lBarAd11/MedSearch."}), 200
    return _update_installed(kind)

# ── Updates for the installers' MedSearch ────────────────────────────────────
# The installed app has no git and no Python of its own to update: it replaces
# itself with the next Release's installer. Nothing is replaced while it runs
# (a running app reads its own files as it goes), so the Mac's new app is only
# put in place once this one has quit, and Windows' Setup, which closes and
# reopens MedSearch itself, is started as MedSearch leaves.
GITHUB_RELEASES = "https://github.com/H4lBarAd11/MedSearch/releases/download"

class UpdateRefused(Exception):
    """Why an update cannot go ahead, in words for the user."""

def _install_kind():
    """"mac_app" or "windows_app" (the installers'), or "source" (run from the
    code itself, which does not update itself)."""
    if getattr(sys, "frozen", False):
        return {"darwin": "mac_app", "win32": "windows_app"}.get(sys.platform, "source")
    return "source"

def _windows_machine():
    """"arm64" on a Windows PC with an ARM processor, else "x64". The PC's own
    architecture, not this program's: an x64 MedSearch that Windows runs
    under emulation on an ARM PC says "arm64", so its next update installs
    the native ARM build."""
    if sys.platform != "win32":
        return "x64"            # asked only about Windows' installers (a Mac's is one for both)
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        process, native = ctypes.c_ushort(), ctypes.c_ushort()
        if k32.IsWow64Process2(k32.GetCurrentProcess(), ctypes.byref(process), ctypes.byref(native)):
            return "arm64" if native.value == 0xAA64 else "x64"          # IMAGE_FILE_MACHINE_ARM64
    except Exception:
        pass
    import platform
    return "arm64" if platform.machine().upper() in ("ARM64", "AARCH64") else "x64"

# The ARM build draws its windows with .NET's Desktop Runtime, which Windows
# doesn't come with (see _start_dotnet_on_arm); its Setup installs it. Any
# version from this one up will do: the newest one installed is used.
DOTNET_DESKTOP_MIN = 8

def _dotnet_root():
    """Where Windows keeps .NET for the PC's own processor. On an ARM PC an
    x64 .NET goes into dotnet\\x64 beneath it, so this folder is the ARM one,
    whichever MedSearch asks."""
    base = os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles") or r"C:\Program Files"
    return Path(base) / "dotnet"

def _dotnet_desktop_runtimes():
    """The .NET Desktop Runtimes installed there, DOTNET_DESKTOP_MIN or newer
    and no previews, newest first: [(version tuple, folder name)]."""
    found = []
    try:
        for p in (_dotnet_root() / "shared" / "Microsoft.WindowsDesktop.App").iterdir():
            m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", p.name)
            if m and p.is_dir() and int(m.group(1)) >= DOTNET_DESKTOP_MIN:
                found.append((tuple(int(g) for g in m.groups()), p.name))
    except OSError:
        pass
    return sorted(found, reverse=True)

def _windows_setup_arch():
    """The Setup an update installs: the ARM one on an ARM PC that has the
    .NET Desktop Runtime, else the x64 one. Updates run Setup quietly, and
    installing .NET would ask for an administrator in the middle of one; an
    ARM PC without it goes on with the x64 build, which Windows emulates,
    until the ARM Setup is run by hand (it installs .NET first)."""
    if _windows_machine() == "arm64" and _dotnet_desktop_runtimes():
        return "arm64"
    return "x64"

# Versions released without an ARM installer (2.6 and before): an ARM PC
# takes their x64 one, which Windows runs under emulation.
_NO_ARM64 = set()

def _asset_name(version, system=None, machine=None):
    if (system or sys.platform) == "win32":
        if (machine or _windows_setup_arch()) == "arm64" and version not in _NO_ARM64:
            return f"MedSearch-{version}-Setup-arm64.exe"
        return f"MedSearch-{version}-Setup.exe"
    return f"MedSearch-{version}-mac.dmg"

def _release_url(version, system=None, machine=None):
    return f"{GITHUB_RELEASES}/v{version}/{_asset_name(version, system, machine)}"

def _head_ok(url):
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "MedSearch"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return 200 <= r.status < 300
    except urllib.error.HTTPError as e:
        return False if e.code == 404 else None
    except Exception:
        return None

def _release_published(version):
    """True once this version's installer for this system is on GitHub, False
    while it is not, None when GitHub could not be asked. On an ARM PC a
    release without an ARM installer counts by its x64 one, and is then
    downloaded as that (_NO_ARM64)."""
    found = _head_ok(_release_url(version))
    if found is False and _asset_name(version).endswith("-arm64.exe"):
        x64 = _head_ok(_release_url(version, machine="x64"))
        if x64:
            _NO_ARM64.add(version)
        return x64
    return found

def _published_version():
    commit = _published_commit()
    body = _github_file("VERSION", commit) if commit else None
    return body.strip() if body else None

def _download(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": "MedSearch"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as fh:
            shutil.copyfileobj(r, fh, 1 << 20)
    except Exception as e:
        raise UpdateRefused(f"The update couldn't be downloaded from GitHub ({e}).")
    if Path(dest).stat().st_size == 0:
        raise UpdateRefused("The update GitHub sent was empty.")

def _this_bundle():
    """The MedSearch.app this installed MedSearch runs from."""
    return Path(sys.executable).resolve().parents[2]

def _stage_mac_app(dmg, folder, version):
    """The .dmg's MedSearch.app, copied into `folder` as .MedSearch-update.app
    and checked: MedSearch, this version, and its signature whole."""
    folder = Path(folder)
    staged = folder / ".MedSearch-update.app"
    with tempfile.TemporaryDirectory() as tmp:
        mount = Path(tmp) / "mnt"
        r = subprocess.run(["hdiutil", "attach", "-nobrowse", "-readonly", "-noautoopen",
                            "-mountpoint", str(mount), str(dmg)],
                           capture_output=True, text=True, timeout=120)
        if r.returncode != 0:
            raise UpdateRefused("The downloaded update couldn't be opened.")
        try:
            new = mount / "MedSearch.app"
            try:
                with open(new / "Contents" / "Info.plist", "rb") as fh:
                    info = plistlib.load(fh)
            except Exception:
                info = {}
            if info.get("CFBundleIdentifier") != APP_ID \
                    or info.get("CFBundleShortVersionString") != version:
                raise UpdateRefused(f"What GitHub sent is not MedSearch {version}.")
            shutil.rmtree(staged, ignore_errors=True)
            r = subprocess.run(["ditto", str(new), str(staged)],
                               capture_output=True, text=True, timeout=300)
            if r.returncode != 0:
                raise UpdateRefused(f"The update couldn't be copied into {folder}.")
        finally:
            subprocess.run(["hdiutil", "detach", str(mount), "-force"],
                           capture_output=True, timeout=60)
    r = subprocess.run(["codesign", "--verify", "--deep", "--strict", str(staged)],
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        shutil.rmtree(staged, ignore_errors=True)
        raise UpdateRefused("The downloaded update is damaged, so it was not installed.")
    return staged

def _swap_script(pid, staged, target):
    """Once process `pid` has gone: `staged` becomes `target` (the old one kept
    until the new one is in place, and put back if it could not be), then the
    app at `target` opens. The exports live in the app (exports_folder): they
    move in after the signature was checked without them, and if they can't,
    the old app goes back with them. An old app still holding exports is never
    deleted."""
    q = lambda p: shlex.quote(str(p))
    old = Path(target).parent / ".MedSearch-old.app"
    return (f"while kill -0 {pid} 2>/dev/null; do sleep 0.2; done; "
            f"if [ -d {q(old)}/Contents/Exports ] && [ -d {q(target)} ]; then "
            f"mkdir -p {q(target)}/Contents/Exports; "
            f"find {q(old)}/Contents/Exports -mindepth 1 -maxdepth 1 "
            f"-exec mv -n {{}} {q(target)}/Contents/Exports/ \\;; "
            f"rmdir {q(old)}/Contents/Exports 2>/dev/null; fi; "
            f"if [ -d {q(old)}/Contents/Exports ]; then open {q(target)}; exit 1; fi; "
            f"rm -rf {q(old)}; "
            f"if [ -e {q(target)} ]; then "
            f"if mv {q(target)} {q(old)}; then "
            f"if mv {q(staged)} {q(target)}; then "
            f"if [ -d {q(old)}/Contents/Exports ] && "
            f"! mv {q(old)}/Contents/Exports {q(target)}/Contents/Exports; then "
            f"mv {q(target)} {q(staged)} && mv {q(old)} {q(target)}; "
            f"else rm -rf {q(old)}; fi; "
            f"else mv {q(old)} {q(target)}; fi; "
            f"fi; "
            f"else mv {q(staged)} {q(target)}; fi; "
            f"open {q(target)}")

def _setup_command(setup):
    """Windows' Setup, quiet, reopening MedSearch when it is done (MedSearch.iss)."""
    return [str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/RELAUNCH=1"]

def _replace_and_exit(plan):
    """Leave, and have what `plan` staged put in place: the Mac's new app swapped
    in by a shell that waits for this process, or Windows' Setup started."""
    time.sleep(0.4)          # let the HTTP response reach the window
    try:
        if plan[0] == "mac":
            subprocess.Popen(["/bin/sh", "-c", _swap_script(os.getpid(), plan[1], plan[2])],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        else:
            flags = getattr(subprocess, "DETACHED_PROCESS", 0) | \
                    getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            subprocess.Popen(_setup_command(plan[1]), creationflags=flags, close_fds=True)
    finally:
        os._exit(0)

# ── Uninstall ────────────────────────────────────────────────────────────────
# Settings ▸ Uninstall MedSearch, in the installed app. The login item goes at
# once; then MedSearch quits, and a helper that waits for it to be gone moves
# to the Trash (Windows: the Recycle Bin) the app, the settings, history and
# saved searches, the exports and the web data of its windows, and on Windows
# runs the installer's own uninstaller, which removes the program. Waiting for
# the quit means nothing written on the way out comes back afterwards. The API
# keys and the library sign-ins are kept, for a later install.

def _uninstall_targets():
    """What goes to the Trash or the Recycle Bin, the ones that exist. Never
    the Downloads folder, and never the web data source runs share with every
    other Python app."""
    home = Path.home()
    paths = [CONFIG_DIR, home / "medsearch_exports"]
    if sys.platform == "darwin":
        lib = home / "Library"
        paths = [_this_bundle(), *paths,
                 lib / "WebKit" / APP_ID, lib / "Caches" / APP_ID,
                 lib / "HTTPStorages" / APP_ID, lib / "HTTPStorages" / f"{APP_ID}.binarycookies",
                 lib / "Saved Application State" / f"{APP_ID}.savedState",
                 lib / "Preferences" / f"{APP_ID}.plist"]
    return [p for p in paths if p.exists()]

# macOS's own Move to Trash, from a script: no Finder, so no permission to
# control it is asked for. Each path comes as an argument.
_TRASH_JS = ('function run(argv) { ObjC.import("Foundation"); '
             'var fm = $.NSFileManager.defaultManager; '
             'argv.forEach(function (p) { '
             'fm.trashItemAtURLResultingItemURLError($.NSURL.fileURLWithPath(p), null, null); }); }')

def _mac_trash_script(pid, paths):
    """Once process `pid` has gone (and its web views a second later), `paths` go to the Trash."""
    q = shlex.quote
    return (f"while kill -0 {pid} 2>/dev/null; do sleep 0.2; done; sleep 1; "
            f"/usr/bin/osascript -l JavaScript -e {q(_TRASH_JS)} " + " ".join(q(str(p)) for p in paths))

def _windows_uninstall_script(pid, paths, uninstaller):
    """PowerShell: once process `pid` has gone, `paths` go to the Recycle Bin,
    then Windows Setup's uninstaller removes the program, quietly."""
    ps = lambda p: "'" + str(p).replace("'", "''") + "'"
    items = ", ".join(ps(p) for p in paths)
    return ("Wait-Process -Id {pid} -ErrorAction SilentlyContinue; Start-Sleep -Seconds 1; "
            "Add-Type -AssemblyName Microsoft.VisualBasic; "
            "foreach ($p in @({items})) {{ "
            "if (Test-Path -LiteralPath $p -PathType Container) {{ "
            "[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory($p, 'OnlyErrorDialogs', 'SendToRecycleBin') }} "
            "elseif (Test-Path -LiteralPath $p) {{ "
            "[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile($p, 'OnlyErrorDialogs', 'SendToRecycleBin') }} }}; "
            "& {exe} /VERYSILENT /SUPPRESSMSGBOXES /NORESTART"
            ).format(pid=pid, items=items, exe=ps(uninstaller))

def _uninstall_plan(kind):
    """("mac", script) or ("windows", script) for this installed MedSearch.
    Raises UpdateRefused, saying why, when it can't uninstall itself."""
    targets = _uninstall_targets()
    if kind == "mac_app":
        bundle = _this_bundle()
        if str(bundle).startswith("/Volumes/"):
            raise UpdateRefused("MedSearch is running from its disk image, so there is nothing "
                                "installed to remove. Eject the disk image instead.")
        if not os.access(bundle.parent, os.W_OK):
            raise UpdateRefused(f"This Mac's user can't change {bundle.parent}, so MedSearch can't "
                                "move itself to the Trash. Drag it there from the Finder.")
        return ("mac", _mac_trash_script(os.getpid(), targets))
    folder = Path(sys.executable).parent
    uninstallers = sorted(folder.glob("unins*.exe"))
    if not uninstallers:
        raise UpdateRefused(f"Windows Setup's uninstaller is not in {folder}. Remove MedSearch "
                            "from Settings ▸ Apps instead.")
    return ("windows", _windows_uninstall_script(os.getpid(), targets, uninstallers[-1]))

def _uninstall_and_exit(plan):
    time.sleep(0.4)          # let the HTTP response reach the window
    try:
        if plan[0] == "mac":
            subprocess.Popen(["/bin/sh", "-c", plan[1]], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
        else:
            flags = (getattr(subprocess, "DETACHED_PROCESS", 0)
                     | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                     | getattr(subprocess, "CREATE_NO_WINDOW", 0))
            subprocess.Popen(["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle",
                              "Hidden", "-Command", plan[1]], creationflags=flags, close_fds=True)
    finally:
        os._exit(0)

@app.route("/uninstall", methods=["POST"])
def uninstall():
    kind = _install_kind()
    if kind == "source":
        return jsonify({"ok": False, "message": "This MedSearch runs from its source code, so there "
                        "is no installed app to uninstall. Delete its folder yourself."}), 400
    try:
        plan = _uninstall_plan(kind)
    except UpdateRefused as e:
        return jsonify({"ok": False, "message": str(e)}), 400
    try:
        _set_open_at_login(False)
    except Exception:
        pass
    threading.Thread(target=_uninstall_and_exit, args=(plan,), daemon=True).start()
    return jsonify({"ok": True})

def _check_published(version):
    local = get_local_version()
    if version is None:
        raise UpdateRefused("Couldn't reach GitHub to fetch the update.")
    if _release_published(version) is not True:
        raise UpdateRefused(f"MedSearch {version} is being prepared on GitHub. "
                            "Try again in a few minutes.")
    return local

def _update_installed(kind):
    """Update the installers' MedSearch to the published version, then restart."""
    version = _published_version()
    try:
        local = _check_published(version)
        if _version_tuple(version) <= _version_tuple(local):
            return jsonify({"ok": True, "new_version": local, "unchanged": True,
                            "message": f"Already up to date (version {local})."})
        if kind == "mac_app":
            bundle = _this_bundle()
            where = str(bundle)
            if "/AppTranslocation/" in where or where.startswith("/Volumes/"):
                raise UpdateRefused("MedSearch is running from where it was downloaded, which "
                                    "macOS keeps read-only. Drag MedSearch into Applications, "
                                    "open it from there, and update again.")
            if not os.access(bundle.parent, os.W_OK):
                raise UpdateRefused(f"This Mac's user can't change {bundle.parent}, so MedSearch "
                                    "can't replace itself there. Download the new version from "
                                    "GitHub and drag it into Applications.")
            with tempfile.TemporaryDirectory() as tmp:
                dmg = Path(tmp) / _asset_name(version, "darwin")
                _download(_release_url(version, "darwin"), dmg)
                plan = ("mac", _stage_mac_app(dmg, bundle.parent, version), bundle)
        else:
            setup = Path(tempfile.gettempdir()) / _asset_name(version, "win32")
            _download(_release_url(version, "win32"), setup)
            plan = ("windows", setup)
    except UpdateRefused as e:
        return jsonify({"ok": False, "message": str(e)}), 200
    threading.Thread(target=_replace_and_exit, args=(plan,), daemon=True).start()
    return jsonify({"ok": True, "restarting": True, "new_version": version})

def _tell_window_failed(text):
    """The system's own error dialog: the one thing that still shows when
    MedSearch's window can't."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "MedSearch", 0x10 | 0x10000)   # MB_ICONERROR | MB_SETFOREGROUND
    elif sys.platform == "darwin":
        subprocess.run(["osascript", "-e", "on run argv", "-e",
                        'display alert "MedSearch" message (item 1 of argv) as critical',
                        "-e", "end run", text], timeout=600, check=False)

def _window_failed(e):
    """MedSearch's window could not be made (on Windows, the .NET part
    pywebview draws it with would not load): say so and quit for good.
    Before, the error went nowhere and the splash's and the menu's threads
    kept MedSearch running with no window, unseen (a Windows on ARM build,
    21 Oct)."""
    import traceback
    traceback.print_exc()                       # into medsearch.log
    where = CONFIG_DIR / "medsearch.log"
    text = ("MedSearch couldn't open its window, so it has closed.\n\n"
            f"{type(e).__name__}: {str(e).splitlines()[0][:200] if str(e) else ''}\n\n"
            f"The details are in {where}. Installing MedSearch again usually puts this right; "
            "if it doesn't, please report it on GitHub with that file.")
    try:
        _tell_window_failed(text)
    except Exception as shown:
        print(f"  (the error dialog couldn't show either: {shown})")
    os._exit(1)

def _start_dotnet_on_arm():
    """On an ARM64 MedSearch for Windows, start .NET's Desktop Runtime before
    the splash, the tray or pywebview import clr.

    On an x64 PC pythonnet uses the .NET Framework that comes with Windows,
    through clr-loader's ClrLoader.dll, which exists for x64 and x86 only.
    Without it pywebview falls back to .NET (CoreCLR) but asks for its bare
    runtime, which has no Windows Forms, and the window never opened (21 Oct).
    Asked for the Desktop Runtime instead, .NET has them. It must be started
    here, not left to pywebview: the splash and the tray import clr first.
    pywebview from #1832 on (which the ARM build uses, release.yml) takes a
    .NET already started as it is. Returns what is missing, in words for the
    user, or None."""
    import platform
    if sys.platform != "win32" or platform.machine().upper() not in ("ARM64", "AARCH64"):
        return None
    runtimes = _dotnet_desktop_runtimes()
    if not runtimes:
        return (f"MedSearch for Windows on ARM needs Microsoft's .NET Desktop Runtime "
                f"(version {DOTNET_DESKTOP_MIN} or later, Arm64), and this PC doesn't have it.\n\n"
                "Run MedSearch's Setup again: it installs it first. Or install "
                "\".NET Desktop Runtime\" for Arm64 from dotnet.microsoft.com/download/dotnet "
                "and open MedSearch again.")
    import pythonnet
    from clr_loader import DotnetCoreRuntimeSpec
    _, name = runtimes[0]
    root = _dotnet_root()
    spec = DotnetCoreRuntimeSpec("Microsoft.WindowsDesktop.App", name,
                                 root / "shared" / "Microsoft.WindowsDesktop.App" / name)
    pythonnet.load("coreclr", runtime_spec=spec, dotnet_root=str(root))
    print(f"  .NET Desktop Runtime {name}")
    return None

def _self_command(*args):
    """The command that starts this MedSearch: the installers' app is its own
    executable; run from source it is Python running app.py (on Windows through
    pythonw.exe, which opens no console window)."""
    if getattr(sys, "frozen", False):
        return [sys.executable, *args]
    exe = sys.executable
    if os.name == "nt":
        windowless = os.path.join(os.path.dirname(exe), "pythonw.exe")
        if os.path.exists(windowless):
            exe = windowless
    return [exe, str(APP_DIR_PATH / "app.py"), *args]

# Sources that must be released before any later source, so the Cochrane /
# Guidelines / PubMed / NCBI Bookshelf labels win the dedup exactly as they did
# when the sources ran one after another. A NICE guideline found by Guidelines
# and by Bookshelf shows under Guidelines, which comes first.
_PRIORITY_SOURCES = {"cochrane", "guidelines", "pubmed", "bookshelf"}

@app.route("/search_stream", methods=["POST"])
def search_stream():
    """Streaming search — every source runs at once; results stream via SSE."""
    data    = _json_body()
    query   = (data.get("query") or "").strip()
    wanted  = data.get("sources") or []
    try:
        max_r = max(1, min(int(data.get("max_results") or MAX_RESULTS_DEFAULT), 100))
    except (TypeError, ValueError):
        max_r = MAX_RESULTS_DEFAULT
    y_from  = _int_or_none(data.get("year_from"))
    y_to    = _int_or_none(data.get("year_to"))
    strict  = data.get("strict", True) is not False
    sort    = data.get("sort") if data.get("sort") in ("relevance", "date") else "relevance"
    load_more = bool(data.get("load_more"))
    # An author or an institution narrows the search; either alone, with the
    # box empty, lists their papers.
    people  = people_filter(data.get("author"), data.get("institution"))
    # The languages asked for, English first; none means any language.
    languages = language_filter(data.get("languages"))
    # "Find more" must ask for the same search: compared as the window asked
    # for it, not with the names OpenAlex adds, which may come and go.
    search_key = json.dumps([query, _saved_person(data.get("author"), "author"),
                             _saved_person(data.get("institution"), "institution"), languages],
                            sort_keys=True)

    def one_event(obj):
        return Response(_sse(obj), mimetype="text/event-stream")
    if not query and not people:
        return one_event({"type": "error", "text": "Empty query"})
    # A box holding only DOIs looks those papers up: each source by its DOI
    # field, with no years, and Crossref for the ones no source returned.
    dois = dois_in_query(query)
    if len(dois) > MAX_DOIS:
        return one_event({"type": "error", "text": f"Look up at most {MAX_DOIS} DOIs at a time. "
                                                   f"This search has {len(dois)}."})
    if load_more and search_key != SESSION.get("search_key"):
        return one_event({"type": "error",
                          "text": "The search changed since these results loaded. Run it again first."})

    selected = [src for src in SOURCES if src[0] in wanted or "all" in wanted]

    # Fresh search resets the session; "load more" keeps existing results and
    # asks each source for its OWN next batch. (The window used to send the
    # total shown across all sources as every source's offset, so with three
    # sources the second batch skipped results 11–30 of each.)
    if not load_more:
        SESSION["articles"] = []
        # What the AI and the export are told was searched, filters included.
        SESSION["query"]    = describe_search(query, None if dois else people,
                                              None if dois else languages)
        SESSION["search_key"] = search_key
        SESSION["last_synthesis"] = ""
        SESSION["offsets"]  = {}
        # The history holds what goes back in the box; a search by author or
        # institution alone has nothing to put there.
        if query:
            if query in SESSION["history"]:
                SESSION["history"].remove(query)
            SESSION["history"].append(query)
            _save_history()
    starts = {}
    for key, *_ in selected:
        starts[key] = SESSION["offsets"].get(key, 0) if load_more else 0
        SESSION["offsets"][key] = starts[key] + max_r
    registry = {}          # what Crossref said about the DOIs no source returned
    language_notes = {}    # key → why its results are not narrowed to the languages

    def run_source(key, fn, takes_strict):
        if dois:
            return doi_lookup(key, fn, dois, registry)
        kwargs = dict(sort=sort, offset=starts[key])
        if takes_strict:
            kwargs["strict"] = strict
        if people:
            kwargs["people"] = people
        if languages and key in _LANGUAGE_SOURCES:
            kwargs["languages"] = languages
        arts, total = fn(query, max_r, y_from, y_to, **kwargs)
        arts = by_language(arts, languages)
        if languages and key not in _LANGUAGE_SOURCES and any(not a.get("languages") for a in arts):
            label = next(l for k, l, *_ in SOURCES if k == key)
            language_notes[key] = (f"{label} can't be searched by language, so its results are not "
                                   f"narrowed to {_language_names(languages)}.")
        return arts, total

    def generate():
        seen, owner = set(), {}              # owner: dedup key → the listed paper
        def file_under(a, listed):
            register(seen, a)
            for k in _dedup_keys(a):
                owner.setdefault(k, listed)
        if load_more:
            all_results = list(SESSION["articles"])
            for a in all_results:
                file_under(a, a)
        else:
            all_results = []
        ai_on = ai_active()

        # Initial padding comment defeats buffering in some webviews.
        yield ":" + (" " * 2048) + "\n\n"
        if dois:
            yield _sse({"type": "doi_lookup", "dois": dois})

        src_pool = concurrent.futures.ThreadPoolExecutor(max_workers=len(selected) + 1)
        # A local model answers one or two at a time; more would only queue.
        ai_pool  = concurrent.futures.ThreadPoolExecutor(
            max_workers=2 if ai_provider() == "local" else 8)
        pending  = {}          # future → ("mesh",) | ("src", key) | ("ol", idx)
        finished = {}          # key → (results, total, error_text, note)
        released = set()
        # A ticked Crossref has already been asked about every DOI.
        asked_registry = any(k == "crossref" for k, *_ in selected)
        try:
            total_sources = len(selected)
            for i, (key, label, fn, takes_strict) in enumerate(selected, 1):
                yield _sse({"type": "source_start", "source": label,
                            "index": i, "total": total_sources})
                if key in _KEY_REQUIRED and not (CONFIG.get(_KEY_REQUIRED[key][0]) or "").strip():
                    name = _KEY_REQUIRED[key][1]
                    finished[key] = ([], 0, f"Add {'an' if name[0] in 'AEIOU' else 'a'} {name} "
                                            "API key in Settings to search this source.", None)
                else:
                    pending[src_pool.submit(run_source, key, fn, takes_strict)] = ("src", key)

            # MeSH hints only on a fresh search that includes a PubMed source
            if not load_more and not dois and query and any(k in _PRIORITY_SOURCES for k, *_ in selected):
                pending[src_pool.submit(get_mesh, query)] = ("mesh",)

            def release_ready():
                for key, label, _fn, _s in selected:
                    if key in released:
                        continue
                    if key not in finished:
                        if key in _PRIORITY_SOURCES:
                            return          # later sources wait for this one
                        continue
                    released.add(key)
                    res, total, err, note = finished[key]
                    if err:
                        yield _sse({"type": "source_error", "source": label, "text": err})
                    fresh = []
                    for a in res:
                        if is_duplicate(seen, a):
                            # Its own DOI and title count too, so a third copy
                            # that matches only this one is caught as well.
                            keys = [k for k in _dedup_keys(a) if not k.startswith(("bare:", "sub:"))]
                            listed = next(owner[k] for k in keys + [_work_keys(a)[1]] if k in owner)
                            file_under(a, listed)
                            if take_retraction(listed, a):
                                yield _sse({"type": "retraction", "idx": listed["_idx"],
                                            "retraction": listed["retraction"]})
                            continue
                        file_under(a, a)
                        a["_idx"] = len(all_results)
                        all_results.append(a)
                        fresh.append(a)
                        yield _sse({"type": "article", "source": label, "article": a})
                    SESSION["articles"] = all_results
                    yield _sse({"type": "source_done", "source": label, "count": len(fresh),
                                "total_pubmed": total if key == "pubmed" else 0,
                                "running_count": len(all_results),
                                "done_sources": len(released), "total_sources": total_sources,
                                **({"note": note} if note else {})})
                    if ai_on:
                        for a in fresh:
                            if a.get("abstract") and not a.get("oneliner"):
                                fut = ai_pool.submit(ai_oneliner, a.get("title", ""), a["abstract"])
                                pending[fut] = ("ol", a["_idx"])

            def ask_registry():
                """Once every ticked source has answered a DOI search, the
                DOIs none of them returned go to Crossref, as one more source."""
                nonlocal asked_registry, total_sources
                if not dois or asked_registry or len(released) < len(selected):
                    return
                asked_registry = True
                found = {(a.get("doi") or "").strip().lower() for a in all_results}
                missing = [d for d in dois if d.lower() not in found]
                if not missing:
                    return
                selected.append(("crossref", "Crossref", None, False))
                total_sources += 1
                yield _sse({"type": "source_start", "source": "Crossref", "index": total_sources,
                            "total": total_sources, "done": len(released)})
                pending[src_pool.submit(crossref_records, missing, registry)] = ("src", "crossref")

            yield from release_ready()
            yield from ask_registry()
            while pending:
                done, _ = concurrent.futures.wait(
                    list(pending), timeout=10, return_when=concurrent.futures.FIRST_COMPLETED)
                if not done:
                    yield ":keep-alive\n\n"
                    continue
                for fut in done:
                    tag = pending.pop(fut)
                    if tag[0] == "mesh":
                        try: mesh = fut.result()
                        except Exception: mesh = []
                        yield _sse({"type": "mesh", "mesh": mesh})
                    elif tag[0] == "src":
                        try:
                            res, total = fut.result()
                            finished[tag[1]] = (res, total, None, language_notes.get(tag[1]))
                        except SourceCannotAnswer as e:
                            finished[tag[1]] = ([], 0, None, str(e))
                        except Exception as e:
                            finished[tag[1]] = ([], 0, str(e) or "This source failed.", None)
                        yield from release_ready()
                        yield from ask_registry()
                    else:
                        try: ol = fut.result()
                        except Exception: ol = None
                        if ol and tag[1] < len(all_results):
                            all_results[tag[1]]["oneliner"] = ol
                            yield _sse({"type": "oneliner", "idx": tag[1], "text": ol})

            found = {(a.get("doi") or "").strip().lower() for a in all_results}
            unknown = [d for d in registry.get("unknown", []) if d.lower() not in found]
            failed = [d for d in registry.get("failed", []) if d.lower() not in found]
            if unknown or failed:
                yield _sse({"type": "doi_missing", "count": len(unknown) + len(failed),
                            "text": _doi_missing_text(unknown, failed)})
            yield _sse({"type": "done", "count": len(all_results)})
        finally:
            # Also reached when the window stops the search mid-stream.
            src_pool.shutdown(wait=False, cancel_futures=True)
            ai_pool.shutdown(wait=False, cancel_futures=True)
            save_doi_cache()

    resp = Response(stream_with_context(generate()), mimetype="text/event-stream")
    resp.headers["Cache-Control"] = "no-cache, no-transform"
    resp.headers["X-Accel-Buffering"] = "no"
    resp.headers["Content-Encoding"] = "none"   # prevent gzip buffering
    return resp

def _sse_response(gen):
    return Response(stream_with_context(gen), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

@app.route("/synthesis")
def synthesis():
    query    = SESSION.get("query","")
    articles = SESSION.get("articles",[])
    def generate():
        text = ""
        for chunk in ai_synthesis_stream(query, articles):
            try:
                ev = json.loads(chunk[6:])
                if ev.get("type") == "chunk":
                    text += ev["text"]
            except Exception:
                pass
            yield chunk
        SESSION["last_synthesis"] = text
    return _sse_response(generate())

@app.route("/explain/<int:idx>")
def explain(idx):
    articles = SESSION.get("articles",[])
    if idx < 0 or idx >= len(articles):
        return _sse_response(iter([_sse({"type": "error", "text": "Invalid index"}),
                                   _sse({"type": "done"})]))
    return _sse_response(ai_explain_stream(articles[idx]))

@app.route("/citations/<int:idx>")
def citations(idx):
    articles = SESSION.get("articles",[])
    if idx < 0 or idx >= len(articles):
        return jsonify({"error":"Invalid index"}), 400
    art = articles[idx]
    doi = art.get("doi")
    if not doi:
        return jsonify({"error":"no_doi",
                        "message":"This article has no DOI, so its citation graph can't be retrieved.",
                        "title": art.get("title","")}), 200
    # The citing side is PubMed's, Scopus's and OpenAlex's lists (full records)
    # merged with OpenCitations; OpenCitations DOIs none of them had are resolved through
    # Crossref, capped as before, and all count toward the total.
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        graph_f = ex.submit(get_citation_graph, doi, 12, 0)
        cb_f = ex.submit(cited_by, doi, enrich=False)
        graph, cb = graph_f.result(), cb_f.result()
    citing = [{"doi": a.get("doi"), "title": a.get("title"), "year": a.get("year"),
               "authors": a.get("authors"), "journal": a.get("journal"),
               "found_in": a.get("found_in", [])} for a in cb["articles"]]
    known = {(c["doi"] or "").lower() for c in citing if c["doi"]}
    extra = [d for d in dict.fromkeys(graph.pop("cit_dois", [])) if d.lower() not in known]
    for meta in _resolve_dois(extra, limit=12):
        citing.append(dict(meta, found_in=["OpenCitations"]))
    graph["citations"] = citing
    graph["cit_total"] = len(cb["articles"]) + len(extra)
    reports = list(cb["sources"].values())
    reports.append({"label": "OpenCitations",
                    "status": "failed" if graph.get("cit_error") else "ok",
                    "count": None if graph.get("cit_error") else len(extra),
                    "error": graph.pop("cit_error", None)})
    graph["cit_sources"] = [{k: r[k] for k in ("label", "status", "count", "error")}
                            for r in reports]
    graph["source_title"] = art.get("title","")
    graph["source_year"]  = art.get("year","")
    # Some services send their text HTML-escaped ("Anesthesia &amp; Analgesia");
    # the page escapes once more, so it showed the entity (his phone, 20 Oct).
    for key in ("references", "citations"):
        for item in graph.get(key) or []:
            if isinstance(item, dict):
                for field in ("title", "journal", "authors"):
                    if isinstance(item.get(field), str):
                        item[field] = html.unescape(item[field])
    return jsonify(graph)

# ── AI Assistant routes ────────────────────────────────────────────────────

@app.route("/assistant/suggestions")
def assistant_suggestions_route():
    """Return suggested follow-up questions for the current search."""
    query    = SESSION.get("query","")
    articles = SESSION.get("articles",[])
    return jsonify({"suggestions": assistant_suggestions(query, articles)})

@app.route("/assistant/chat", methods=["POST"])
def assistant_chat_route():
    """Streaming chat grounded in the current results.
    Body: {messages: [{role, content}, ...]}"""
    messages = _json_body().get("messages") or []
    # Basic validation/sanitation of the conversation
    clean = []
    for m in messages if isinstance(messages, list) else []:
        if not isinstance(m, dict):
            continue
        role = m.get("role")
        content = str(m.get("content") or "").strip()
        if role in ("user","assistant") and content:
            clean.append({"role":role, "content":content[:4000]})
    if not clean or clean[-1]["role"] != "user":
        return _sse_response(iter([_sse({"type": "error", "text": "No question provided."}),
                                   _sse({"type": "done"})]))
    # Keep only the last ~6 turns to bound the prompt size. The API requires
    # the conversation to open with a user turn, so trim any leading reply.
    clean = clean[-6:]
    while clean and clean[0]["role"] != "user":
        clean.pop(0)
    query    = SESSION.get("query","")
    articles = SESSION.get("articles",[])
    return _sse_response(assistant_chat_stream(clean, query, articles))

def _is_scihub_url(url):
    """True if the URL points at a known Sci-Hub mirror."""
    mirrors = CONFIG.get("scihub_mirrors") or DEFAULTS["scihub_mirrors"]
    hosts = []
    for m in mirrors:
        try: hosts.append(urllib.parse.urlparse(m).hostname or "")
        except Exception: pass
    try:
        h = urllib.parse.urlparse(url).hostname or ""
    except Exception:
        return False
    return any(h == host or h.endswith("." + host) for host in hosts if host)

def _abs_url(href, page_url):
    """Resolve a possibly-relative/protocol-relative href against page_url."""
    if not href:
        return None
    href = href.strip().split("#")[0]
    if not href:
        return None
    if href.startswith("//"):
        scheme = urllib.parse.urlparse(page_url).scheme or "https"
        return f"{scheme}:{href}"
    if href.startswith("/"):
        base = urllib.parse.urlparse(page_url)
        return f"{base.scheme}://{base.netloc}{href}"
    if not href.startswith(("http://", "https://")):
        return urllib.parse.urljoin(page_url, href)
    return href

def _extract_pdf_url_from_landing(html_text, page_url):
    """
    Many publisher/repository 'open access' links point at an HTML landing page
    rather than a direct PDF. Most academic pages advertise the real PDF via a
    <meta name="citation_pdf_url"> tag (Google Scholar convention); some embed it
    in <iframe>/<embed> or link it with a .pdf href. Return the best PDF URL or None.
    """
    # 1. citation_pdf_url meta tag — the most reliable signal across publishers
    m = re.search(
        r'<meta[^>]+name=["\']citation_pdf_url["\'][^>]+content=["\']([^"\']+)["\']',
        html_text, flags=re.IGNORECASE)
    if not m:
        m = re.search(
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']citation_pdf_url["\']',
            html_text, flags=re.IGNORECASE)
    if m:
        u = _abs_url(m.group(1), page_url)
        if u:
            return u
    # 2. iframe/embed/href pointing at something PDF-ish
    candidates = []
    for pat in [
        r'<iframe[^>]+src\s*=\s*["\']([^"\']+)["\']',
        r'<embed[^>]+src\s*=\s*["\']([^"\']+)["\']',
        r'href\s*=\s*["\']([^"\']+\.pdf[^"\']*)["\']',
    ]:
        candidates += re.findall(pat, html_text, flags=re.IGNORECASE)
    for c in candidates:
        u = _abs_url(c, page_url)
        if u and (".pdf" in u.lower() or "/pdf" in u.lower()):
            return u
    return None

def _extract_scihub_pdf_url(html_text, page_url):
    """
    Sci-Hub returns an HTML page with the actual PDF embedded in an <iframe>,
    <embed>, or a download button. Parse out that real PDF URL and return it
    absolute, or None if not found.
    """
    candidates = []
    # Common Sci-Hub patterns: <iframe src="..."> / <embed src="..."> /
    # onclick="location.href='...'" download button.
    for pat in [
        r'<iframe[^>]+src\s*=\s*["\']([^"\']+)["\']',
        r'<embed[^>]+src\s*=\s*["\']([^"\']+)["\']',
        r'location\.href\s*=\s*["\']([^"\']+\.pdf[^"\']*)["\']',
        r'href\s*=\s*["\']([^"\']+\.pdf[^"\']*)["\']',
    ]:
        candidates += re.findall(pat, html_text, flags=re.IGNORECASE)

    for c in candidates:
        u = _abs_url(c, page_url)
        if not u:
            continue
        low = u.lower()
        if ".pdf" in low or "/pdf" in low or "downloads" in low:
            return u
    # Fallback: if exactly one iframe/embed was found, use it even without .pdf
    if candidates:
        return _abs_url(candidates[0], page_url)
    return None


_BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/122.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,"
              "application/pdf,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Upgrade-Insecure-Requests": "1",
}

def _is_private_host(host):
    """True for loopback / LAN / link-local hosts. The PDF proxy fetches URLs
    taken from third-party pages, which must never reach into this machine or
    the hospital network."""
    import ipaddress, socket
    if not host:
        return True
    host = host.strip("[]").lower()
    if host == "localhost" or host.endswith(".local") or host.endswith(".localhost"):
        return True
    try:
        addrs = {ai[4][0] for ai in socket.getaddrinfo(host, None)}
    except Exception:
        return False        # unresolvable: the fetch itself will fail
    for addr in addrs:
        ip = ipaddress.ip_address(addr.split("%")[0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved \
                or ip.is_multicast or ip.is_unspecified:
            return True
    return False

def _fetch_url_bytes(url, timeout=30, referer=None):
    """
    Fetch a URL with browser-like headers; return (data_bytes, content_type).
    Handles gzip/deflate and follows redirects (urllib does this, but we add a
    Referer of the page's own origin which some publishers require).
    Raises urllib.error.HTTPError on 4xx/5xx so callers can react (e.g. 403).
    """
    import gzip, zlib
    if _is_private_host(urllib.parse.urlparse(url).hostname):
        raise urllib.error.URLError("refusing to fetch a local-network address")
    headers = dict(_BROWSER_HEADERS)
    # A same-origin Referer placates some publishers' hotlink protection.
    parsed = urllib.parse.urlparse(url)
    headers["Referer"] = referer or f"{parsed.scheme}://{parsed.netloc}/"
    req = urllib.request.Request(url, headers=headers)
    _FETCH_GUARD.on = True
    try:
        upstream = urllib.request.urlopen(req, timeout=timeout)
    finally:
        _FETCH_GUARD.on = False
    raw = upstream.read()
    enc = (upstream.headers.get("Content-Encoding", "") or "").lower()
    try:
        if "gzip" in enc:
            raw = gzip.decompress(raw)
        elif "deflate" in enc:
            try: raw = zlib.decompress(raw)
            except Exception: raw = zlib.decompress(raw, -zlib.MAX_WBITS)
    except Exception:
        pass
    ctype = upstream.headers.get("Content-Type", "").lower()
    return raw, ctype

def _scihub_urls_for(url):
    """
    Given a primary access URL that's failing, find the Sci-Hub mirror URLs for
    the SAME article (matched via the session by access_link), so we can fall
    through to Sci-Hub automatically. Returns a list (possibly empty).
    """
    for a in SESSION.get("articles", []):
        if a.get("access_link") == url:
            return list(a.get("scihub") or [])
    return []

def _mirror_base(url):
    """The scheme and host of a mirror URL, e.g. https://sci-hub.ru/10.x → https://sci-hub.ru"""
    try:
        p = urllib.parse.urlsplit(url)
        return f"{p.scheme}://{p.netloc}" if p.scheme and p.netloc else ""
    except Exception:
        return ""


def _promote_mirror(base):
    """Put the mirror that just worked at the head of the list, and remember it.

    Mirrors go down and stay down (sci-hub.se was blocked in January and the
    order had to be corrected by hand). This reorders from what actually
    happened — the fetch the user asked for — so nothing extra is requested,
    and the next article starts with the mirror that answered last time."""
    if not base:
        return
    mirrors = list(CONFIG.get("scihub_mirrors") or DEFAULTS["scihub_mirrors"])
    if base not in mirrors or mirrors[0] == base:
        return
    mirrors.remove(base)
    CONFIG["scihub_mirrors"] = [base] + mirrors
    try:
        save_config(CONFIG)
    except Exception:
        pass


def _try_scihub_chain(mirrors):
    """
    Try each Sci-Hub mirror in turn: fetch the page, extract the embedded PDF,
    fetch that, and return (pdf_bytes, ctype) on the first success, else None.
    """
    for m in mirrors:
        try:
            data, ctype = _fetch_url_bytes(m)
            if ("pdf" in ctype) or data[:5] == b"%PDF-":
                _promote_mirror(_mirror_base(m))
                return data, ctype
            html_text = data.decode("utf-8", errors="replace")
            pdf_url = _extract_scihub_pdf_url(html_text, m)
            if pdf_url:
                pdata, pctype = _fetch_url_bytes(pdf_url, referer=m)
                if ("pdf" in pctype) or pdata[:5] == b"%PDF-":
                    _promote_mirror(_mirror_base(m))
                    return pdata, pctype
        except Exception:
            continue   # try the next mirror
    return None

# THE VIEWER'S SAVE PUT THE PDF IN PLACE OF MEDSEARCH (seen 26 Sep). It was a
# download link to the bytes in the page, and pywebview turns such a link into
# a download only when its downloads are switched on, so WebKit showed the PDF
# in the MedSearch window instead; closing the window then only hid it, and
# quitting was the way back. The page now hands the bytes here, and they are
# saved to Downloads as an article window's files are: named after the
# article, never replacing a file (his choice).
DOWNLOADS_DIR = _documents_dir("Downloads")

@app.route("/save_pdf", methods=["POST"])
def save_pdf():
    """Save the PDF in the request's body to Downloads as `name`; answers the
    name it was saved under."""
    data = request.get_data(cache=False)
    if data[:len(article_windows.PDF_MAGIC)] != article_windows.PDF_MAGIC:
        return jsonify({"error": "What the viewer holds is not a PDF, so it was not saved."}), 400
    name = article_windows.safe_name(request.args.get("name") or "article.pdf")
    if not name.lower().endswith(".pdf"):
        name += ".pdf"

    def write_into(folder):
        folder.mkdir(parents=True, exist_ok=True)
        while True:
            path = article_windows.free_path(folder, name)
            try:
                with open(path, "xb") as fh:      # a name taken meanwhile is skipped
                    fh.write(data)
                return path
            except FileExistsError:
                continue
    try:
        if sys.platform == "ios":                 # the picked folder, as exports
            with exports_folder() as folder:
                path = write_into(folder)
        else:
            path = write_into(DOWNLOADS_DIR)
    except NeedsFolder:
        return jsonify({"need_folder": True}), 409
    except OSError as e:
        return jsonify({"error": f"The PDF couldn't be saved in Downloads: {e.strerror or e}"}), 500
    return jsonify({"name": path.name, "folder": path.parent.name})

@app.route("/pdf_proxy")
def pdf_proxy():
    """
    Fetch a PDF server-side and stream it to the client. Bypasses
    X-Frame-Options / CORS that block embedding external PDFs in an iframe.
    Only proxies links the app already surfaced (not an open relay).

    For Sci-Hub URLs, which return an HTML viewer page rather than a direct
    PDF, we parse out the embedded PDF URL and fetch that instead.
    """
    url = request.args.get("url","").strip()
    if not url or not url.lower().startswith(("http://","https://")):
        return jsonify({"error":"Invalid URL"}), 400

    # Light safety: only proxy if this URL relates to the current session's
    # known access links (prevents the proxy being used as an open relay).
    # We also accept institutional-proxy *variants* of those known URLs, since
    # the DOI button may rewrite the host (ezp.biblio.unitn.it) or wrap it as
    # ?url=<encoded>. We match by checking whether a known DOI/host appears.
    known = set()
    known_dois = set()
    for a in SESSION.get("articles", []):
        if a.get("access_link"): known.add(a["access_link"])
        for m in (a.get("scihub") or []): known.add(m)
        if a.get("doi"): known_dois.add(str(a["doi"]).lower())

    # Hosts of the user's configured library proxies. A URL on one of them
    # (EZProxy rewrites doi.org → doi-org.ezp.biblio.unitn.it) is allowed only
    # when it carries a DOI or link from the current results. The old check
    # accepted ANY URL that merely contained a known DOI somewhere, including
    # one pointing at this machine.
    proxy_hosts = set()
    for p in CONFIG.get("institution_proxies") or []:
        h = urllib.parse.urlparse((p or {}).get("url") or "").hostname
        if h:
            proxy_hosts.add(h.lower())

    def _is_allowed(u):
        if u in known:
            return True
        host = (urllib.parse.urlparse(u).hostname or "").lower()
        if not any(host == h or host.endswith("." + h) for h in proxy_hosts):
            return False
        low = urllib.parse.unquote(u).lower()
        return any(d and d in low for d in known_dois) or \
               any(k and k.lower() in low for k in known)

    if not _is_allowed(url):
        return jsonify({"error":"URL not recognized from current results"}), 403

    try:
        primary_error = None
        data = ctype = None
        is_pdf = False

        # ── Attempt 0: a PMC link, from NCBI's open-access dataset ─────────
        #    PMC itself only ever returns its proof-of-work page to a program.
        pmcid = _pmc_id_of(url)
        if pmcid:
            try:
                src = _pmc_opendata_pdf(pmcid)
                if src:
                    got, _ = _fetch_url_bytes(src)
                    if got[:5] == b"%PDF-":
                        data, ctype, is_pdf = got, "application/pdf", True
            except Exception:
                pass                          # not in the dataset: the old path below

        # ── Attempt 1: the requested URL directly ──────────────────────────
        if not is_pdf:
            try:
                data, ctype = _fetch_url_bytes(url)
                is_pdf = ("pdf" in ctype) or data[:5] == b"%PDF-"
            except urllib.error.HTTPError as e:
                primary_error = e.code            # e.g. 403 from a publisher
            except Exception:
                primary_error = "fetch"

        # ── If it's a Sci-Hub URL serving HTML, extract the embedded PDF ────
        if data is not None and not is_pdf and _is_scihub_url(url):
            html_text = data.decode("utf-8", errors="replace")
            pdf_url = _extract_scihub_pdf_url(html_text, url)
            if pdf_url:
                try:
                    data, ctype = _fetch_url_bytes(pdf_url, referer=url)
                    is_pdf = ("pdf" in ctype) or data[:5] == b"%PDF-"
                except Exception:
                    pass

        # ── If it's a publisher landing page (HTML), look for the real PDF ──
        elif data is not None and not is_pdf and "html" in (ctype or ""):
            html_text = data.decode("utf-8", errors="replace")
            pdf_url = _extract_pdf_url_from_landing(html_text, url)
            if pdf_url and pdf_url != url:
                try:
                    data, ctype = _fetch_url_bytes(pdf_url, referer=url)
                    is_pdf = ("pdf" in ctype) or data[:5] == b"%PDF-"
                except Exception:
                    pass

        # ── Fallthrough: primary route failed (403/paywall/no-PDF). If this
        #    article has Sci-Hub mirrors, try them automatically before giving
        #    up — Sci-Hub serves the PDF directly and isn't IP/paywall-gated. ─
        if not is_pdf and not _is_scihub_url(url):
            mirrors = _scihub_urls_for(url)
            if mirrors:
                got = _try_scihub_chain(mirrors)
                if got:
                    data, ctype = got
                    is_pdf = True

        # ── Success ────────────────────────────────────────────────────────
        if is_pdf and data:
            resp = Response(data, mimetype="application/pdf")
            resp.headers["Content-Disposition"] = "inline; filename=article.pdf"
            resp.headers["Cache-Control"] = "private, max-age=600"
            return resp

        # ── Honest, specific failure messages ──────────────────────────────
        if _is_scihub_url(url):
            return jsonify({"error":"scihub_no_pdf",
                            "message":"Sci-Hub doesn't have a readable PDF for this article "
                                      "(it may not be in their collection)."}), 415
        if primary_error == 403:
            return jsonify({"error":"forbidden",
                            "message":"The publisher blocked the download (403). This is common for "
                                      "paywalled journals. Try the Sci-Hub button, or open it in your browser "
                                      "where your institutional login applies."}), 415
        if primary_error:
            return jsonify({"error":"fetch_failed",
                            "message":"Couldn't reach this PDF directly. Try the Sci-Hub button, or open "
                                      "it in your browser."}), 502
        return jsonify({"error":"not_pdf",
                        "message":"This link opens a web page rather than a direct PDF. Try the Sci-Hub "
                                  "button, or open it in your browser."}), 415
    except Exception as e:
        return jsonify({"error":"fetch_failed",
                        "message":f"Couldn't fetch the PDF: {e}"}), 502

def _selected_articles(data):
    """The articles to export: the ones the window lists in `indices` (what
    the result filters leave visible), or every result when none are given."""
    articles = SESSION.get("articles", [])
    idx = data.get("indices")
    if not isinstance(idx, list):
        return articles
    picked = []
    for i in idx:
        if isinstance(i, int) and 0 <= i < len(articles):
            picked.append(articles[i])
    return picked

@app.route("/export", methods=["POST"])
def export():
    data      = _json_body()
    fmt       = data.get("format", "md")
    if fmt not in ("md", "bib", "ris", "all"):
        fmt = "md"
    synthesis = SESSION.get("last_synthesis","")
    articles  = _selected_articles(data)
    query     = SESSION.get("query","")
    if not articles: return jsonify({"error":"No articles to export"}), 400
    try:
        with exports_folder() as folder:
            paths = do_export(articles, query, fmt, synthesis, base=folder)
            where = folder.name
    except NeedsFolder:
        return jsonify({"need_folder": True})
    except OSError as e:
        return jsonify({"error": f"The export couldn't be written: {e.strerror or e}"}), 500
    return jsonify({"paths": paths, "count": len(articles), "folder": where,
                    "names": [Path(p).name for p in paths],
                    "can_show": sys.platform in ("darwin", "win32")})


@app.route("/exports/show", methods=["POST"])
def show_exports():
    """The exports folder in Finder (or Explorer): inside MedSearch.app it is
    not a place Finder offers on its own."""
    try:
        with exports_folder() as folder:
            target = str(folder)
    except (NeedsFolder, OSError) as e:
        return jsonify({"ok": False, "message": f"The exports folder isn't there: {e}"}), 200
    if sys.platform == "darwin":
        subprocess.Popen(["open", target], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif sys.platform == "win32":
        os.startfile(target)                       # noqa: the folder MedSearch owns
    else:
        return jsonify({"ok": False, "message": "Not available here."}), 200
    return jsonify({"ok": True})

@app.route("/export/zotero/check")
def export_zotero_check():
    """Tell the frontend how Zotero can be reached right now: the desktop
    app's connector, the web API with a key, or neither."""
    if sys.platform != "ios" and zotero_ping():
        return jsonify({"available": True, "via": "app"})
    if _zotero_key():
        return jsonify({"available": True, "via": "web"})
    return jsonify({"available": False, "via": None})

@app.route("/export/zotero", methods=["POST"])
def export_zotero():
    articles = _selected_articles(_json_body())
    if not articles:
        return jsonify({"ok": False, "message": "No articles to send."}), 200
    return jsonify(zotero_send(articles))

@app.route("/export/zotero/single", methods=["POST"])
def export_zotero_single():
    """Send one article (by its session index) straight to Zotero."""
    data = _json_body()
    try:
        idx = int(data.get("idx", -1))
    except Exception:
        idx = -1
    articles = SESSION.get("articles", [])
    if idx < 0 or idx >= len(articles) or articles[idx] is None:
        return jsonify({"ok": False, "message": "Article not found."}), 200
    return jsonify(zotero_send([articles[idx]]))

# ── Open at login ────────────────────────────────────────────────────────────
# macOS: a LaunchAgent that starts MedSearch in the menu bar, window hidden.
# Launched through the installed MedSearch.app whenever there is one, also when
# a copy run from source turns it on: a Python started at login is Python to
# macOS, by name and icon in the Dock and in the menu bar's permissions. Only
# with no app installed does it start this folder. A LaunchAgent works on
# every macOS the app supports; the newer login-item API needs macOS 13.
# Windows: under the user's Run key, which starts it by the clock and lists it
# in Task Manager's Startup apps; no administrator needed. There too it is the
# installed MedSearch.exe whenever there is one, not a Python run from source.
_LOGIN_LABEL = "com.halbarad.medsearch"
_LOGIN_AGENT = Path.home() / "Library" / "LaunchAgents" / f"{_LOGIN_LABEL}.plist"
_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_RUN_VALUE = "MedSearch"
# Windows Setup's record of where it installed MedSearch: its uninstall entry,
# named after the AppId in packaging/MedSearch.iss.
_UNINSTALL_KEY = (r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
                  r"\{517922D8-2BE5-492D-9FA3-42779BACA2AC}_is1")

def _winreg():
    import winreg
    return winreg

def _open_at_login_supported():
    return sys.platform in ("darwin", "win32")

def _open_at_login_enabled():
    if sys.platform == "win32":
        return _run_key_set()
    return _LOGIN_AGENT.exists()

def _run_key_set():
    reg = _winreg()
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, _RUN_KEY) as key:
            reg.QueryValueEx(key, _RUN_VALUE)
        return True
    except OSError:
        return False

def _installed_windows_exe():
    """The installed MedSearch.exe, where Windows Setup says it put it, or None."""
    reg = _winreg()
    for root in (reg.HKEY_CURRENT_USER, getattr(reg, "HKEY_LOCAL_MACHINE", None)):
        if root is None:
            continue
        try:
            with reg.OpenKey(root, _UNINSTALL_KEY) as key:
                where, _ = reg.QueryValueEx(key, "InstallLocation")
        except OSError:
            continue
        exe = os.path.join(str(where), "MedSearch.exe")
        if os.path.isfile(exe):
            return exe
    return None

def _windows_login_command():
    """What Open at login starts on Windows: the installed MedSearch.exe
    whenever there is one, also for a copy run from source; else this copy."""
    if getattr(sys, "frozen", False):
        return _self_command("--background")
    exe = _installed_windows_exe()
    return [exe, "--background"] if exe else _self_command("--background")

def _set_run_key(on):
    reg = _winreg()
    with reg.CreateKey(reg.HKEY_CURRENT_USER, _RUN_KEY) as key:
        if on:
            reg.SetValueEx(key, _RUN_VALUE, 0, reg.REG_SZ,
                           subprocess.list2cmdline(_windows_login_command()))
        else:
            try:
                reg.DeleteValue(key, _RUN_VALUE)
            except FileNotFoundError:
                pass

def _installed_mac_app():
    """Whether macOS knows an installed MedSearch.app, wherever it is."""
    if sys.platform != "darwin":
        return False
    try:
        from AppKit import NSWorkspace
        return NSWorkspace.sharedWorkspace().URLForApplicationWithBundleIdentifier_(APP_ID) is not None
    except Exception:
        return any(p.exists() for p in (Path("/Applications/MedSearch.app"),
                                        Path.home() / "Applications" / "MedSearch.app"))

def _login_command():
    """What Open at login starts on a Mac: the installed app, through macOS's
    own launcher, whenever there is one; else this copy."""
    if _app_bundle_id() or _installed_mac_app():
        return ["/usr/bin/open", "-b", APP_ID, "--args", "--background"]
    return _self_command("--background")

def _set_open_at_login(on):
    if sys.platform == "win32":
        _set_run_key(on)
        return
    if not on:
        _LOGIN_AGENT.unlink(missing_ok=True)
        return
    _write_login_agent(_login_command())

def _repair_login_item():
    """A login item that starts a copy run from source while MedSearch is
    installed is pointed at the installed one: started at login, that copy is
    Python to the system, by name and icon, and on a Mac its menu bar item
    needs Python allowed there. Nothing else is changed: no item, an
    unreadable one, one that already starts the installed MedSearch, or no
    MedSearch installed."""
    if sys.platform == "win32":
        exe = _installed_windows_exe()
        if not exe:
            return
        reg = _winreg()
        try:
            with reg.OpenKey(reg.HKEY_CURRENT_USER, _RUN_KEY) as key:
                have, _ = reg.QueryValueEx(key, _RUN_VALUE)
        except OSError:
            return
        if exe.lower() not in str(have).lower():
            _set_run_key(True)
        return
    if sys.platform != "darwin":
        return
    try:
        args = plistlib.loads(_LOGIN_AGENT.read_bytes()).get("ProgramArguments")
    except Exception:
        return
    want = _login_command()
    if isinstance(args, list) and args != want and want[0] == "/usr/bin/open":
        _write_login_agent(want)

def _write_login_agent(args):
    items = "".join(f"<string>{escape_xml(a)}</string>" for a in args)
    # Only a copy started directly needs its folder; macOS's launcher needs
    # none, and a folder since moved or deleted would stop it from starting.
    workdir = ("" if args[0] == "/usr/bin/open" else
               f'<key>WorkingDirectory</key><string>{escape_xml(str(APP_DIR_PATH))}</string>')
    _LOGIN_AGENT.parent.mkdir(parents=True, exist_ok=True)
    _LOGIN_AGENT.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
        '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0"><dict>'
        f'<key>Label</key><string>{_LOGIN_LABEL}</string>'
        f'<key>ProgramArguments</key><array>{items}</array>'
        f'{workdir}'
        '<key>RunAtLoad</key><true/>'
        '</dict></plist>\n')

# ── Library resources ────────────────────────────────────────────────────────
# Platforms a library subscribes to that no other app can search (ClinicalKey,
# AccessMedicine, UpToDate…). Each is the address of one search, with {q}
# where the words go; the page opens it through the active library, in a
# MedSearch window, as it does Google Scholar.
LIBRARY_RESOURCES = [
    {"id": "clinicalkey", "name": "ClinicalKey",
     "url": "https://www.clinicalkey.com/#!/search/{q}"},
    {"id": "accessmedicine", "name": "AccessMedicine",
     "url": "https://accessmedicine.mhmedical.com/SearchResults.aspx?q={q}"},
    {"id": "uptodate", "name": "UpToDate",
     "url": "https://www.uptodate.com/contents/search?search={q}&source=USER_INPUT"},
]
_MAX_OWN_RESOURCES = 20

def library_resources():
    """The library resources as saved, read defensively: {"on": [ids], "own": [...]}."""
    saved = CONFIG.get("library_resources")
    saved = saved if isinstance(saved, dict) else {}
    ids = {r["id"] for r in LIBRARY_RESOURCES}
    return {"on": [i for i in saved.get("on") or [] if i in ids],
            "own": [r for r in saved.get("own") or [] if isinstance(r, dict)
                    and isinstance(r.get("name"), str) and isinstance(r.get("url"), str)]}

def active_resources():
    """The resources with a Search button, in the page's order: the ready-made
    ones ticked, in their own order, then the user's own."""
    saved = library_resources()
    return [r for r in LIBRARY_RESOURCES if r["id"] in saved["on"]] + saved["own"]

def _clean_library_resources(given):
    """What Settings sent, checked. Raises ValueError, saying why, for one of
    the user's own that is not a web address of a search with {q} in it."""
    if not isinstance(given, dict):
        raise ValueError("The library resources were not sent in a form MedSearch can read.")
    ids = [r["id"] for r in LIBRARY_RESOURCES]
    on = [i for i in ids if i in (given.get("on") or [])]
    own = []
    for r in given.get("own") or []:
        name = " ".join(str((r or {}).get("name") or "").split())[:60] if isinstance(r, dict) else ""
        url = str((r or {}).get("url") or "").strip() if isinstance(r, dict) else ""
        if not name:
            raise ValueError("A library resource has no name.")
        if not re.match(r"https?://[^\s/]+\.[^\s]+$", url) or len(url) > 1000:
            raise ValueError(f"{name}: the search address must be a web address, "
                             "beginning https://, with no spaces.")
        if "{q}" not in url:
            raise ValueError(f"{name}: the search address needs {{q}} where the words go. "
                             "Search the site for one word, copy the address, and put {q} "
                             "in place of the word.")
        own.append({"name": name, "url": url})
    if len(own) > _MAX_OWN_RESOURCES:
        raise ValueError(f"Keep at most {_MAX_OWN_RESOURCES} library resources of your own.")
    return {"on": on, "own": own}

def _clean_libraries(given):
    """The libraries Settings sends, as saved: {label, url, id?, openurl?,
    remember_signin?} with a proxy address each. ValueError for a catalogue
    address (OpenURL) that is not a web address, before anything is saved."""
    cleaned = []
    for p in given:
        if not isinstance(p, dict):
            continue
        url = (p.get("url") or "").strip()
        label = (p.get("label") or "").strip() or "Institution"
        if not url:
            continue
        entry = {"label": label, "url": url}
        # Preserve the stable id for predefined institutions so the
        # URL rehydrates into the right slot (UniTN/ASUIT/FBK) on load.
        if p.get("id"):
            entry["id"] = str(p["id"])
        # The catalogue address for books. Empty is kept too: it hides a
        # predefined library's built-in one.
        if isinstance(p.get("openurl"), str):
            openurl = p["openurl"].strip()
            if openurl and (not re.match(r"https?://[^\s/]+\.[^\s]+$", openurl) or len(openurl) > 1000):
                raise ValueError(f"{label}: the catalogue address for books must be a web "
                                 "address, beginning https://, with no spaces.")
            entry["openurl"] = openurl
        # "Remember sign-in": only an explicit yes, never a default.
        if p.get("remember_signin") is True:
            entry["remember_signin"] = True
        cleaned.append(entry)
    return cleaned

@app.route("/settings", methods=["GET","POST"])
def settings():
    if request.method == "POST":
        data = _json_body()
        # Checked before anything is saved: a refused one saves nothing.
        resources = libraries = local_url = None
        try:
            if "local_ai_url" in data:
                local_url = clean_local_url(data["local_ai_url"])
            if "library_resources" in data:
                resources = _clean_library_resources(data["library_resources"])
            if isinstance(data.get("institution_proxies"), list):
                libraries = _clean_libraries(data["institution_proxies"])
        except ValueError as e:
            return jsonify({"ok": False, "message": str(e)}), 400
        secret_fields = SECRET_KEYS + ("unpaywall_email",)
        # A blank field means "keep what's saved" (the field shows a masked
        # placeholder), so removing a key is an explicit request.
        for k in data.get("clear") or []:
            if k in secret_fields:
                CONFIG[k] = ""
                if k in SECRET_KEYS:
                    secrets_store.delete(k)     # on purpose, so even an unread one goes
        for k in secret_fields:
            if isinstance(data.get(k), str) and data[k].strip():
                CONFIG[k] = data[k].strip()
        # Institutional proxies: list of {label, url, ...}; active index.
        libraries_before = list(CONFIG.get("institution_proxies") or [])
        if libraries is not None:
            CONFIG["institution_proxies"] = libraries
        if resources is not None:
            CONFIG["library_resources"] = resources
        if "ai_monthly_cap" in data:
            try:
                CONFIG["ai_monthly_cap"] = max(0.0, float(data["ai_monthly_cap"] or 0))
            except Exception:
                CONFIG["ai_monthly_cap"] = 0.0
        if "ai_cap_on" in data:
            CONFIG["ai_cap_on"] = bool(data["ai_cap_on"])
        if "ai_provider" in data:
            p = str(data["ai_provider"] or "").strip().lower()
            if p in PROVIDERS:
                CONFIG["ai_provider"] = p
        if local_url is not None:
            CONFIG["local_ai_url"] = local_url
        if isinstance(data.get("local_ai_model"), str):      # none chosen is a choice too
            CONFIG["local_ai_model"] = data["local_ai_model"].strip()[:200]
        for k in ("openrouter_model_main", "openrouter_model_fast"):
            if isinstance(data.get(k), str) and data[k].strip():
                CONFIG[k] = data[k].strip()
        if "active_proxy" in data:
            try:
                # -1 is a valid value meaning "no library / don't proxy"
                CONFIG["active_proxy"] = int(data["active_proxy"])
            except Exception:
                CONFIG["active_proxy"] = 0
        save_config(CONFIG)
        # A library whose box was unticked, which was removed, or whose address
        # now points elsewhere loses its saved sign-in.
        signins.forget_later(signins.dropped(libraries_before,
                                             CONFIG.get("institution_proxies") or []))
        # The login item is a file outside the config, so it can fail on its
        # own (a managed Mac may refuse ~/Library/LaunchAgents). The settings
        # are already saved by then, so this is a WARNING, not a failure: the
        # page must still finish saving, or its proxy list would drift from
        # what is on disk.
        warning = None
        if "open_at_login" in data and _open_at_login_supported():
            try:
                _set_open_at_login(bool(data["open_at_login"]))
            except Exception as e:
                warning = f"Settings were saved, but opening at login couldn't be changed: {e}"
        return jsonify({"ok": True, "warning": warning} if warning else {"ok": True})
    # Mask API keys (show only last 4 chars). The email isn't sensitive, so
    # return it in full so the user can see and verify it. The AI provider and
    # the model names are settings, not secrets, and the page needs them as
    # they are.
    safe = {}
    plain = ("unpaywall_email", "ai_provider", "openrouter_model_main",
             "openrouter_model_fast", "local_ai_url", "local_ai_model")
    for k, v in CONFIG.items():
        if not isinstance(v, str):
            continue
        if k in plain:
            safe[k] = v
        elif len(v) > 4:
            safe[k] = "*"*(len(v)-4) + v[-4:]
        else:
            safe[k] = "set" if v else ""
    # Non-string settings the UI needs back in full
    safe["institution_proxies"] = CONFIG.get("institution_proxies", [])
    safe["library_resources"] = library_resources()
    safe["active_proxy"] = CONFIG.get("active_proxy", 0)
    safe["ai_monthly_cap"] = ai_cap_amount()
    safe["ai_cap_on"] = ai_cap_on()
    safe["has_ai_key"] = ai_ready()
    safe["ai_enabled"] = bool(CONFIG.get("ai_enabled", True))
    safe["can_open_at_login"] = _open_at_login_supported()
    safe["open_at_login"] = _open_at_login_enabled()
    return jsonify(safe)

@app.route("/history")
def history():
    return jsonify(SESSION["history"][-20:])

@app.route("/history/delete", methods=["POST"])
def history_delete():
    q = _json_body().get("query","")
    SESSION["history"] = [h for h in SESSION["history"] if h != q]
    _save_history()
    return jsonify({"ok": True, "history": SESSION["history"][-20:]})

@app.route("/history/clear", methods=["POST"])
def history_clear():
    SESSION["history"] = []
    _save_history()
    return jsonify({"ok": True})

# ══════════════════════════════════════════════════════════════════════════════
#  SAVED SEARCHES  (persisted to disk so they survive restarts)
# ══════════════════════════════════════════════════════════════════════════════

SAVED_FILE = CONFIG_DIR / "saved_searches.json"

def load_saved():
    if SAVED_FILE.exists():
        try:
            items = json.loads(SAVED_FILE.read_text())
            if isinstance(items, list):
                return items
        except Exception:
            pass
        _keep_damaged(SAVED_FILE)
    return []

def write_saved(items):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    _write_private(SAVED_FILE, json.dumps(items, indent=2))

@app.template_global()
def describe_saved(s):
    """A saved search's line under its name: the words, and who or where."""
    return describe_search(s.get("query") or "", {k: s[k] for k in ("author", "institution")
                                                  if isinstance(s.get(k), dict) and s[k].get("name")})

@app.route("/people/suggest")
def people_suggest():
    """OpenAlex's suggestions for an author or institution being typed."""
    kind = request.args.get("kind")
    q = (request.args.get("q") or "").strip()[:100]
    if kind not in ("author", "institution"):
        return jsonify({"ok": False, "message": "Suggestions are for an author or an institution."}), 400
    if len(q) < 2:
        return jsonify({"ok": True, "items": []})
    try:
        return jsonify({"ok": True, "items": openalex_suggest(kind, q)})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e) or "OpenAlex didn't answer."}), 502

@app.route("/saved", methods=["GET"])
def saved_list():
    return jsonify(load_saved())

def _saved_person(given, kind):
    """What a saved search keeps of an author or institution: the name and,
    when picked from the suggestions, OpenAlex's ids and the ORCID."""
    if isinstance(given, str):
        given = {"name": given}
    if not isinstance(given, dict) or not _query_safe(given.get("name")):
        return None
    kept = {"name": _query_safe(given.get("name"))}
    if kind == "author":
        ids = [_openalex_short(i) for i in given.get("openalex") or [] if isinstance(i, str)]
        ids = [i for i in ids if _OPENALEX_ID["author"].match(i)][:20]
        orcid = _openalex_short(given.get("orcid")).upper()
        if ids:
            kept["openalex"] = ids
        if _ORCID_RE.match(orcid):
            kept["orcid"] = orcid
    else:
        oid = _openalex_short(given.get("openalex"))
        if _OPENALEX_ID["institution"].match(oid):
            kept["openalex"] = oid
    if isinstance(given.get("hint"), str) and given["hint"].strip():
        kept["hint"] = given["hint"].strip()[:200]
    return kept

@app.route("/saved", methods=["POST"])
def saved_add():
    data  = _json_body()
    items = load_saved()
    entry = {
        "id":        str(int(time.time()*1000)),
        "name":      (data.get("name") or "").strip() or data.get("query") or "Untitled",
        "query":     data.get("query",""),
        "sources":   data.get("sources",[]),
        "year_from": data.get("year_from"),
        "year_to":   data.get("year_to"),
        "max_results": data.get("max_results", MAX_RESULTS_DEFAULT),
        "strict":    data.get("strict", True),
        "sort":      data.get("sort") if data.get("sort") in ("relevance", "date") else "relevance",
        "author":    _saved_person(data.get("author"), "author"),
        "institution": _saved_person(data.get("institution"), "institution"),
        "created":   datetime.now().strftime("%Y-%m-%d"),
    }
    same = [k for k in entry if k not in ("id", "created")]
    if not any(all(s.get(k) == entry[k] for k in same) for s in items):
        items.append(entry)
        write_saved(items)
    return jsonify({"ok": True, "saved": items})

@app.route("/saved/clear", methods=["POST"])
def saved_clear():
    write_saved([])
    return jsonify({"ok": True, "saved": []})

@app.route("/saved/<sid>", methods=["DELETE"])
def saved_delete(sid):
    items = [s for s in load_saved() if s["id"] != sid]
    write_saved(items)
    return jsonify({"ok": True, "saved": items})

def _existing_instance():
    """(port, token) of a MedSearch already running on this machine, or None."""
    ports = []
    try:
        ports.append(int((CONFIG_DIR / "server_port").read_text().strip()))
    except Exception:
        pass
    if 5050 not in ports:
        ports.append(5050)
    for port in ports:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=1.5) as r:
                if json.loads(r.read().decode()).get("app") == "medsearch":
                    token = (CONFIG_DIR / "server_token").read_text().strip()
                    return port, token
        except Exception:
            continue
    return None

def _post_local(port, token, path, payload):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}",
        data=json.dumps(payload).encode(), method="POST",
        headers={"Content-Type": "application/json", "X-MedSearch-Token": token})
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.status == 200

def _screen_fit(size, minimum, available, margin=24):
    """A window no larger than the room there is: `available` is (width, height)
    of the screen without the taskbar, in the window's own units, and a margin
    is left around it. The minimum size gives way too, or it would hold the
    window past the screen's edge."""
    if not available:
        return size, minimum
    room = (max(int(available[0]) - margin, 1), max(int(available[1]) - margin, 1))
    fitted = (min(size[0], room[0]), min(size[1], room[1]))
    return fitted, (min(minimum[0], fitted[0]), min(minimum[1], fitted[1]))

def _work_area():
    """Windows: (left, top, width, height) of the main screen's room without the
    taskbar, in pywebview's logical pixels. None elsewhere: macOS keeps a new
    window on its screen by itself, which Windows does not (seen on the build
    machine, 30 Sep: the window opened wider than a 1024 px screen, its close
    button off the edge)."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes
        rect = wintypes.RECT()
        if not ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(rect), 0):
            return None                           # SPI_GETWORKAREA refused
        try:
            # 96 for a process not yet DPI-aware, whose RECT is already logical.
            scale = (ctypes.windll.user32.GetDpiForSystem() or 96) / 96
        except Exception:
            scale = 1.0
        return (rect.left / scale, rect.top / scale,
                (rect.right - rect.left) / scale, (rect.bottom - rect.top) / scale)
    except Exception:
        return None

def _window_size(size, minimum):
    """(size, minimum size, where) a new window opens with: fitted to the
    screen, and on Windows centred in it. pywebview asks Windows to centre it
    only once the window exists, which Windows no longer heeds, so it opened
    where Windows puts new windows (seen on the build machine, 30 Sep: at 88,
    then 137 px, past the right edge). Where is None when the system decides."""
    area = _work_area()
    if not area:
        return size, minimum, None
    size, minimum = _screen_fit(size, minimum, area[2:])
    return size, minimum, (int(area[0] + (area[2] - size[0]) / 2),
                           int(area[1] + (area[3] - size[1]) / 2))

if __name__ == "__main__":
    import socket, argparse

    # Optional deep-link args: open the window straight on a search. e.g.  python3 app.py --query "glioma" --source guidelines
    _parser = argparse.ArgumentParser(add_help=False)
    _parser.add_argument("--query", default="")
    _parser.add_argument("--source", default="")
    _parser.add_argument("--relaunch", action="store_true")   # restart after an update
    # Opened at login: start in the menu bar with the window hidden.
    _parser.add_argument("--background", action="store_true")
    _args, _ = _parser.parse_known_args()

    # Before anything else, so a copy that only hands over repairs it too.
    try:
        _repair_login_item()
    except Exception:
        pass

    # ONE WINDOW. A second double-click used to start a second server on a
    # random port with a second window. Now it hands its request to the copy
    # that is already running (bring it forward, or run the search there) and
    # exits. After an update the old copy is still exiting, so a relaunch
    # skips this check.
    if not _args.relaunch:
        _running = _existing_instance()
        if _running:
            _port, _token = _running
            try:
                if _args.query.strip():
                    _post_local(_port, _token, "/queue_search",
                                {"query": _args.query.strip(), "source": _args.source.strip()})
                # A background launch (opened at login, while a copy is already
                # running) must not pull that copy's window up: the point of
                # --background is that nothing appears.
                if not _args.background:
                    if os.name == "nt":
                        # Windows lets only the app the user just started take
                        # the front; this one passes that on to the running copy.
                        import ctypes
                        ctypes.windll.user32.AllowSetForegroundWindow(-1)   # ASFW_ANY
                    _post_local(_port, _token, "/focus", {})
            except Exception:
                pass
            sys.exit(0)

    # Find a free port (in case 5050 is taken). A relaunch waits briefly for
    # the previous copy to release 5050 rather than moving to a random port.
    def free_port(preferred=5050, wait=0.0):
        deadline = time.time() + wait
        while True:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                s.bind(("127.0.0.1", preferred)); s.close(); return preferred
            except OSError:
                s.close()
                if time.time() >= deadline:
                    break
                time.sleep(0.25)
        s2 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s2.bind(("127.0.0.1", 0)); port = s2.getsockname()[1]; s2.close(); return port

    PORT = free_port(5050, wait=10.0 if _args.relaunch else 0.0)
    # If launched with a query, point the window straight at the search.
    if _args.query.strip():
        _qs = urllib.parse.urlencode({"q": _args.query.strip(),
                                      "src": (_args.source or "").strip()})
        URL = f"http://127.0.0.1:{PORT}/?{_qs}"
    else:
        URL = f"http://127.0.0.1:{PORT}"

    # Record the chosen port and this launch's token so a second launch can
    # find this server and hand it its request. Best-effort.
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        (CONFIG_DIR / "server_port").write_text(str(PORT))
        _write_private(CONFIG_DIR / "server_token", APP_TOKEN)
    except Exception:
        pass

    def run_server():
        app.run(host="127.0.0.1", port=PORT, debug=False, threaded=True, use_reloader=False)

    # Windows on ARM: .NET's Desktop Runtime first, before anything imports clr.
    try:
        _missing = _start_dotnet_on_arm()
    except Exception as e:
        _window_failed(e)
    if _missing:
        print(f"  {_missing.splitlines()[0]}")
        _tell_window_failed(_missing)
        os._exit(1)

    # Try to open a native window via pywebview; fall back to a browser tab.
    try:
        import webview  # pywebview

        # JS-callable API: lets the page open a real in-app browser window for
        # any URL the server can't fetch directly (publisher pages, paywalled
        # PDFs via the library proxy, JS-rendered viewers). This window is a
        # full browser — it runs JavaScript and carries the user's login
        # session/cookies, so institutional access and paywalls just work.
        def _open_article_window(url, title=None):
            if not url or not str(url).lower().startswith(("http://", "https://")):
                raise ValueError("bad url")
            (width, height), minimum, where = _window_size((1100, 860), (800, 600))
            webview.create_window(
                title or "MedSearch — Article",
                url,
                width=width, height=height,
                x=where and where[0], y=where and where[1],
                min_size=minimum,
            )

        class Api:
            def page_ready(self):
                """The page has loaded: the splash may hand over to the window."""
                if _SPLASH is not None:
                    _SPLASH.ready.set()

            def open_external(self, url, title=None):
                try:
                    _open_article_window(url, title)
                    return {"ok": True}
                except Exception as e:
                    return {"ok": False, "error": str(e)}

        api = Api()

        def _reload_when_the_page_dies():
            """A window whose page process was ended loads its page again.

            A BLANK WINDOW, SEEN 24 SEP (macOS 27.2). About a second after the
            launcher stub of a git clone (how MedSearch ran up to 2.0) exited,
            loginwindow ended the XPC helpers that app still had running ("still
            has subordinate processes … scheduling its subordinates'
            termination"), and WebKit's helpers counted as that app's. If they
            already existed by then (a quick relaunch), the page's process was
            gone before the first load finished. pywebview only puts the web
            view in the window once a load finishes, so it never got a window,
            and WebKit waits for it to be visible before reloading. The window
            stayed blank while the server and the menu bar item ran on. Any
            page process that dies the same way is answered the same way.

            Answering the navigation delegate's "the content process ended" is
            how WebKit expects a client to recover. A subclass of pywebview's
            delegate, used for every window it builds, rather than a change to
            its class; if pywebview ever answers this itself, its own stays.
            At most three reloads a minute per window: a page that crashes on
            load would otherwise reload forever."""
            if sys.platform != "darwin":
                return
            import objc
            from Foundation import NSURL, NSURLRequest
            from PyObjCTools import AppHelper
            from webview.platforms.cocoa import BrowserView

            base = BrowserView.BrowserDelegate
            if base.instancesRespondToSelector_(b"webViewWebContentProcessDidTerminate:"):
                return
            reloads = {}                            # window uid -> recent reload times

            class MedSearchBrowserDelegate(base):
                @objc.typedSelector(b"v@:@")
                def webViewWebContentProcessDidTerminate_(self, web):
                    inst = BrowserView.get_instance("webview", web)
                    if inst is None:
                        return
                    now = time.time()
                    recent = [t for t in reloads.get(inst.uid, []) if now - t < 60]
                    url = web.URL()                 # nil if the first load never got going
                    if url is None and getattr(inst, "url", None):
                        url = NSURL.URLWithString_(BrowserView.quote(inst.url))
                    if url is None or len(recent) >= 3:
                        print("  (a window's page process ended; not reloading it)")
                        return
                    reloads[inst.uid] = recent + [now]
                    print("  (a window's page process ended; loading "
                          f"{article_windows.log_address(url.absoluteString())} again)")
                    AppHelper.callAfter(web.loadRequest_, NSURLRequest.requestWithURL_(url))

            BrowserView.BrowserDelegate = MedSearchBrowserDelegate

        try:
            _reload_when_the_page_dies()
        except Exception as e:                      # the window still opens without it
            print(f"  (page reload on a crash unavailable: {e})")
        # Library sign-ins kept in the Keychain and filled in (signins.py). After
        # the reload fix, whose delegate it builds on.
        _signin_page = _signin_message = None
        try:
            if sys.platform == "darwin":
                _signin_page = signins.install(lambda: CONFIG.get("institution_proxies") or [])
            elif sys.platform == "win32":
                _signin_page, _signin_message = signins.install_windows(
                    lambda: CONFIG.get("institution_proxies") or [])
        except Exception as e:                      # the windows still open without it
            print(f"  (library sign-ins unavailable: {e})")
        # An article window's new tabs and files stay in MedSearch, with its
        # sign-in (article_windows.py). Not the main window's own links.
        try:
            if sys.platform == "darwin":
                article_windows.install(lambda w: w is not _MAIN_WINDOW, on_page=_signin_page)
            elif sys.platform == "win32":
                article_windows.install_windows(lambda w: w is not _MAIN_WINDOW,
                                                on_page=_signin_page, on_message=_signin_message)
            # The file of the temporary PDF-button log (1.22 to 1.24) goes too.
            (CONFIG_DIR / "articles.log").unlink(missing_ok=True)
        except Exception as e:                      # the windows still open without it
            print(f"  (article window tabs and downloads unavailable: {e})")

        # Settings › Appearance for the Mac's own windows, dialogs and splash:
        # the app's NSAppearance (None follows the system). Set once here, on
        # the main thread before anything is drawn, and again from the main
        # thread whenever Settings changes it.
        if sys.platform == "darwin":
            def _mac_appearance(value):
                from AppKit import NSApplication, NSAppearance
                name = {"light": "NSAppearanceNameAqua", "dark": "NSAppearanceNameDarkAqua"}.get(value)
                NSApplication.sharedApplication().setAppearance_(
                    NSAppearance.appearanceNamed_(name) if name else None)

            def _mac_appearance_later(value):
                from PyObjCTools import AppHelper
                AppHelper.callAfter(_mac_appearance, value)

            try:
                _mac_appearance(appearance())
                APPEARANCE_HOOK = _mac_appearance_later
            except Exception as e:
                print(f"  (appearance stays the system's: {e})")

        # The splash (splash.py), for a launch that shows the window: not for one
        # opened at login into the menu bar. The window then stays hidden until
        # the splash hands over to it.
        _SPLASH = None
        if sys.platform in ("darwin", "win32") and not _args.background:
            try:
                if sys.platform == "darwin":
                    import splash
                    _SPLASH = splash.Splash()
                else:
                    import splash_win
                    _SPLASH = splash_win.Splash()
            except Exception as e:
                print(f"  (splash unavailable: {e})")

        # Start Flask in a background thread
        t = threading.Thread(target=run_server, daemon=True)
        t.start()
        print(f"\n  🔬  MedSearch {LOCAL_VERSION}  —  native window on {URL}\n")
        (_width, _height), _minimum, _where = _window_size((1280, 860), (940, 640))
        _MAIN_WINDOW = webview.create_window(
            "MedSearch",
            URL,
            width=_width, height=_height,
            x=_where and _where[0], y=_where and _where[1],
            min_size=_minimum,
            js_api=api,
            hidden=_args.background or _SPLASH is not None,
        )
        if _SPLASH is not None:
            try:
                _SPLASH.open()
            except Exception as e:                  # the window is still shown, by hand_over
                print(f"  (splash couldn't open: {e})")
            threading.Thread(target=_SPLASH.hand_over, args=(_MAIN_WINDOW,),
                             daemon=True).start()

        def _history_newest_first():
            seen, out = set(), []
            for q in reversed(SESSION["history"]):
                if q not in seen:
                    seen.add(q); out.append(q)
            return out

        def _set_default_source(key):
            CONFIG["default_source"] = key
            save_config(CONFIG)

        def _start_tray():
            """The icon by the clock (Windows, tray.py), built on pywebview's GUI
            thread once the main window exists."""
            try:
                import tray
                from System import Action
            except Exception as e:
                print(f"  (tray icon unavailable: {e})")
                return
            # Up to 10 s for the window, and for Windows' own window behind
            # it: Invoke refuses a form whose handle doesn't exist yet. The
            # pywebview the ARM build uses (release.yml) sets `native` before
            # that, and the icon failed (his VM, 22 Oct).
            for _ in range(100):
                native = getattr(_MAIN_WINDOW, "native", None)
                if native is not None and native.IsHandleCreated:
                    break
                time.sleep(0.1)

            def _install():
                global _STATUSBAR
                try:
                    _STATUSBAR = tray.install(
                        _MAIN_WINDOW, background=_args.background,
                        icon_path=RESOURCE_DIR / "icon.ico",
                        recent_searches=_history_newest_first,
                        get_source=lambda: CONFIG.get("default_source", "pubmed"),
                        set_source=_set_default_source)
                    print("  tray icon ready")
                except Exception as e:
                    print(f"  (tray icon failed: {e})")
            try:
                _MAIN_WINDOW.native.Invoke(Action(_install))
            except Exception as e:
                print(f"  (tray icon failed: {e})")

        def _start_statusbar():
            """The menu bar item (macOS). Runs in pywebview's start thread; the
            item itself is built on the main thread once the window exists."""
            if sys.platform == "win32":
                _start_tray()
                return
            if sys.platform != "darwin":
                return
            try:
                import statusbar
                from PyObjCTools import AppHelper
                from webview.platforms.cocoa import BrowserView
            except Exception as e:
                print(f"  (menu bar item unavailable: {e})")
                return
            for _ in range(100):                      # up to 10 s for the window
                if _MAIN_WINDOW.uid in BrowserView.instances:
                    break
                time.sleep(0.1)

            def _install():
                global _STATUSBAR
                try:
                    _STATUSBAR = statusbar.install(
                        _MAIN_WINDOW, background=_args.background,
                        icon_path=RESOURCE_DIR / "menubar_icon.png",
                        log_path=CONFIG_DIR / "menubar.log",
                        recent_searches=_history_newest_first,
                        get_source=lambda: CONFIG.get("default_source", "pubmed"),
                        set_source=_set_default_source)
                    print("  menu bar item ready")
                except Exception as e:
                    print(f"  (menu bar item failed: {e})")
            AppHelper.callAfter(_install)
        # Persist the embedded browser's cookies and session so an institutional
        # login carries across every article window AND survives app restarts —
        # log in once, not for every paper. By default pywebview runs in private
        # mode (no cookies saved), which is why each window asked to log in again.
        # If this pywebview build doesn't support these options, fall back to a
        # plain start so the app still launches (just without persisted login).
        try:
            browser_data_dir = str(CONFIG_DIR / "browser_data")
            os.makedirs(browser_data_dir, exist_ok=True)
            # Windows puts this on every window's title bar and taskbar button.
            icon = {"icon": str(RESOURCE_DIR / "icon.ico")} if sys.platform == "win32" else {}
            try:
                webview.start(_start_statusbar, private_mode=False, storage_path=browser_data_dir,
                              **icon)
            except TypeError:
                webview.start(_start_statusbar)
        except Exception as e:
            _window_failed(e)
        print("  the window loop has ended: MedSearch is quitting")
    except ImportError:
        import webbrowser
        print(f"\n  🔬  MedSearch {LOCAL_VERSION}  —  starting…")
        print("  (pywebview not installed — opening in browser instead)")
        print(f"  Open: {URL}\n")
        threading.Timer(1.2, lambda: webbrowser.open(URL)).start()
        run_server()
