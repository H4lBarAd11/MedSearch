"""app.py reads ~/.medsearch when imported: HOME must be temporary before that."""
import atexit
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

_HOME = tempfile.mkdtemp(prefix="medsearch-tests-")
atexit.register(shutil.rmtree, _HOME, ignore_errors=True)
os.environ["HOME"] = _HOME
os.environ["USERPROFILE"] = _HOME  # Windows' home folder
# Never the real Keychain.
os.environ["MEDSEARCH_KEYCHAIN"] = "0"
for var in ("ANTHROPIC_API_KEY", "NCBI_API_KEY", "SCOPUS_API_KEY", "WOS_API_KEY", "UNPAYWALL_EMAIL"):
    os.environ.pop(var, None)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
import app as A  # noqa: E402

BASE = "http://127.0.0.1:5050"


@pytest.fixture
def client():
    return A.app.test_client()


@pytest.fixture
def auth():
    return {"X-MedSearch-Token": A.APP_TOKEN}


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    A.SESSION.update({"articles": [], "query": "", "history": [],
                      "last_synthesis": "", "offsets": {}})
    A.CONFIG.clear()
    A.CONFIG.update(dict(A.DEFAULTS))
    A._DOI_CACHE.clear()

    def no_network(*a, **k):
        raise AssertionError("test tried to reach the network")
    monkeypatch.setattr(A.urllib.request, "urlopen", no_network)
    monkeypatch.setattr(A._LOCAL_OPENER, "open", no_network)
    monkeypatch.setattr(A, "_installed_mac_app", lambda: False)
    # A test that plays Windows on an ARM machine is an x64 PC unless it says so.
    monkeypatch.setattr(A, "_windows_machine", lambda: "x64")
    yield


def sse_events(response):
    out = []
    for block in response.get_data(as_text=True).split("\n\n"):
        block = block.strip()
        if block.startswith("data:"):
            out.append(json.loads(block[5:]))
    return out


def article(**kw):
    a = A._article(**{"title": "A title", "source": "PubMed", **kw})
    if a["access_kind"] is None:
        a["access_kind"], a["access_link"] = "none", None
    return a
