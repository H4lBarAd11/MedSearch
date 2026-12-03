"""Nothing the user keeps is lost, and nothing a source says about a retraction."""
import os
import re
import subprocess
from pathlib import Path

import pytest

import app as A
from conftest import BASE, article, sse_events

ROOT = Path(__file__).resolve().parent.parent


# ── settings and saved searches ──────────────────────────────────────────────
@pytest.fixture
def files(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(A, "CONFIG_FILE", tmp_path / "config.json")
    monkeypatch.setattr(A, "SAVED_FILE", tmp_path / "saved_searches.json")
    return tmp_path


@pytest.mark.parametrize("damaged", ['{"unpaywall_email": "a@b.it", BROKEN', '["not settings"]'])
def test_a_damaged_settings_file_is_kept_before_it_is_replaced(files, damaged):
    A.CONFIG_FILE.write_text(damaged)
    for _ in range(2):                               # the same damage is kept once
        A.save_config(A.load_config())
        A.CONFIG_FILE.write_text(damaged)
    kept = list(files.glob("*.damaged*"))
    assert [k.read_text() for k in kept] == [damaged]
    if os.name == "posix":
        assert kept[0].stat().st_mode & 0o077 == 0


def test_a_second_damage_does_not_replace_the_first_copy(files):
    for text in ("{one", "{two"):
        A.CONFIG_FILE.write_text(text)
        A.load_config()
    assert sorted(k.read_text() for k in files.glob("*.damaged*")) == ["{one", "{two"]


def test_the_settings_are_private_and_whole(files):
    A.save_config(dict(A.DEFAULTS, unpaywall_email="a@b.it"))
    assert A.load_config()["unpaywall_email"] == "a@b.it"
    assert [p.name for p in files.iterdir()] == ["config.json"]
    if os.name == "posix":
        assert A.CONFIG_FILE.stat().st_mode & 0o077 == 0


def test_a_save_that_fails_leaves_the_old_settings(files, monkeypatch):
    A.save_config(dict(A.DEFAULTS, unpaywall_email="old@b.it"))
    monkeypatch.setattr(A.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError):
        A.save_config(dict(A.DEFAULTS, unpaywall_email="new@b.it"))
    assert A.load_config()["unpaywall_email"] == "old@b.it"


def test_damaged_saved_searches_are_kept(files, client, auth):
    A.SAVED_FILE.write_text('[{"name": "mine"')
    client.post("/saved", headers=auth, base_url=BASE, json={"name": "new", "query": "q"})
    assert [s["name"] for s in A.load_saved()] == ["new"]
    assert next(files.glob("*.damaged*")).read_text() == '[{"name": "mine"'


def test_one_name_can_save_two_different_searches(files, client, auth):
    def save(**kw):
        return len(client.post("/saved", headers=auth, base_url=BASE,
                               json={"name": "x", "query": "q", **kw}).json["saved"])
    assert [save(year_from=2000), save(year_from=2020), save(year_from=2020),
            save(year_from=2020, sort="date"), save(year_from=2020, sources=["pubmed"])] == [1, 2, 2, 3, 4]


# ── the Mac update and the exports ───────────────────────────────────────────
def _app(path, version, exports=None):
    (path / "Contents").mkdir(parents=True)
    (path / "Contents" / "v").write_text(version)
    for name, text in (exports or {}).items():
        (path / "Contents" / "Exports").mkdir(exist_ok=True)
        (path / "Contents" / "Exports" / name).write_text(text)
    return path


def _swap(tmp_path, staged, target):
    bin_ = tmp_path / "bin"
    bin_.mkdir(exist_ok=True)
    (bin_ / "open").write_text(f'#!/bin/sh\necho "$@" >> "{tmp_path}/opened"\n')
    (bin_ / "open").chmod(0o755)
    subprocess.run(["/bin/sh", "-c", A._swap_script(99999999, staged, target)],
                   env=dict(os.environ, PATH=f"{bin_}:{os.environ['PATH']}"))
    assert (tmp_path / "opened").read_text().strip() == str(target)


posix = pytest.mark.skipif(os.name != "posix" or getattr(os, "geteuid", lambda: 0)() == 0,
                           reason="the swap is a shell's, and root may write anywhere")


@posix
def test_exports_that_cannot_move_bring_the_old_app_back(tmp_path):
    target = _app(tmp_path / "MedSearch.app", "old", {"a.md": "mine"})
    staged = _app(tmp_path / ".new.app", "new")
    (staged / "Contents").chmod(0o555)
    try:
        _swap(tmp_path, staged, target)
        assert (target / "Contents" / "v").read_text() == "old"
        assert (target / "Contents" / "Exports" / "a.md").read_text() == "mine"
    finally:
        for p in tmp_path.glob("**/Contents"):
            p.chmod(0o755)


@posix
def test_exports_in_a_leftover_old_app_are_rescued(tmp_path):
    target = _app(tmp_path / "MedSearch.app", "1")
    _app(tmp_path / ".MedSearch-old.app", "0", {"a.md": "mine", ".hidden": "too"})
    _swap(tmp_path, _app(tmp_path / ".new.app", "2"), target)
    assert (target / "Contents" / "v").read_text() == "2"
    assert (target / "Contents" / "Exports" / "a.md").read_text() == "mine"
    assert (target / "Contents" / "Exports" / ".hidden").read_text() == "too"


@posix
def test_a_leftover_export_whose_name_is_taken_stops_the_update(tmp_path):
    target = _app(tmp_path / "MedSearch.app", "1", {"a.md": "newer"})
    left = _app(tmp_path / ".MedSearch-old.app", "0", {"a.md": "older"})
    _swap(tmp_path, _app(tmp_path / ".new.app", "2"), target)
    assert (target / "Contents" / "v").read_text() == "1"
    assert (target / "Contents" / "Exports" / "a.md").read_text() == "newer"
    assert (left / "Contents" / "Exports" / "a.md").read_text() == "older"


# ── retractions ──────────────────────────────────────────────────────────────
def test_a_retraction_only_the_second_source_knows_is_kept():
    merged = A.merge_articles([("x", [article(doi="10.1/a")]),
                               ("y", [article(doi="10.1/A", retraction="retracted")])])
    assert [m["retraction"] for m in merged] == ["retracted"]


@pytest.mark.parametrize("had, says, then", [
    (None, "concern", "concern"), ("concern", "retracted", "retracted"),
    ("retracted", "concern", "retracted"), ("retracted", None, "retracted"), (None, None, None)])
def test_the_graver_mark_wins(had, says, then):
    a = article(doi="10.1/a", retraction=had)
    assert A.take_retraction(a, article(doi="10.1/a", retraction=says)) is (had != then)
    assert a["retraction"] == then


@pytest.mark.parametrize("other", [{"doi": "10.1/b"}, {"pmid": "2"}])
def test_a_republished_paper_is_not_marked_for_the_retracted_one(other):
    a = article(doi="10.1/a", pmid="1")
    assert not A.take_retraction(a, article(retraction="retracted", **other))
    assert a["retraction"] is None


def _search(client, auth, monkeypatch, *lists):
    keys = [s for s in A.SOURCES if s[0] in ("cochrane", "guidelines", "pubmed")]
    monkeypatch.setattr(A, "SOURCES", [
        (k, label, (lambda arts: lambda *a, **kw: ([dict(x) for x in arts], len(arts)))(arts), strict)
        for (k, label, _f, strict), arts in zip(keys, lists)])
    monkeypatch.setattr(A, "get_mesh", lambda q: [])
    monkeypatch.setattr(A, "_save_history", lambda: None)
    monkeypatch.setattr(A, "save_doi_cache", lambda: None)
    return sse_events(client.post("/search_stream", headers=auth, base_url=BASE, json={
        "query": "x", "max_results": 10, "sources": [k for k, *_ in A.SOURCES]}))


def test_the_search_marks_a_shown_paper_when_a_later_source_says_retracted(client, auth, monkeypatch):
    evs = _search(client, auth, monkeypatch, [article(title="A paper on glioma surgery", doi="10.1/a")],
                  [article(title="Another spelling", doi="10.1/a", retraction="retracted")])
    assert [e for e in evs if e["type"] == "retraction"] == [
        {"type": "retraction", "idx": 0, "retraction": "retracted"}]
    assert [a["retraction"] for a in A.SESSION["articles"]] == ["retracted"]


def test_a_mark_reaches_the_shown_paper_through_a_third_copy(client, auth, monkeypatch):
    evs = _search(client, auth, monkeypatch, [article(title="First", doi="10.1/a")],
                  [article(title="Second", doi="10.1/a", pmid="7")],
                  [article(title="Third", pmid="7", retraction="retracted")])
    assert [e["idx"] for e in evs if e["type"] == "retraction"] == [0]


def test_a_retracted_paper_goes_to_zotero_marked():
    assert A.article_to_zotero_item(article(pmid="7", retraction="retracted"))["extra"] == "PMID: 7\nRETRACTED"
    assert "extra" not in A.article_to_zotero_item(article())


# ── what must keep step with something else ──────────────────────────────────
def test_every_page_file_changes_the_version_in_its_address(monkeypatch, tmp_path):
    page = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
    files = re.findall(r'/(static/[\w/.]+)\?v=\{\{ asset_v', page)
    assert "static/css/touch.css" in files
    for f in files:
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_text("1")
    monkeypatch.setattr(A, "RESOURCE_DIR", tmp_path)
    for f in files:
        before = A._asset_version()
        (tmp_path / f).write_text("2")
        assert A._asset_version() != before, f


def test_the_keychain_script_covers_every_key():
    text = (ROOT / "scripts" / "keychain-no-prompt.sh").read_text(encoding="utf-8")
    assert set(re.search(r"ACCOUNTS=\(([^)]*)\)", text)[1].split()) == set(A.SECRET_KEYS)


def test_the_iphone_app_has_the_same_version():
    text = (ROOT / "ios" / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(r'^version = "(.+)"', text, re.M)[1] == (ROOT / "VERSION").read_text().strip()


@pytest.mark.parametrize("script", ["render_icon.py", "scripts/make-readme-art.py"])
def test_the_art_scripts_stop_before_the_dark_colours(script):
    marker = re.search(r"\.split\('(.+?)'\)\[0\]", (ROOT / script).read_text(encoding="utf-8"))[1]
    css = (ROOT / "static" / "css" / "app.css").read_text(encoding="utf-8")
    light = css.split(marker.replace("\\n", "\n"))[0]
    assert light != css
    assert re.findall(r"--bg:\s*(#\w{6})", light) == ["#F9F8EF"]
