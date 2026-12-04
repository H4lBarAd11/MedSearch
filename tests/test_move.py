"""Moving the web-page app to the native one. Nothing is downloaded, moved or run."""
import types
from pathlib import Path

import pytest

import app as A
import secrets_store as S
from conftest import BASE
from test_secrets_store import FakeSecurity


@pytest.fixture
def mac(monkeypatch, tmp_path):
    bundle = tmp_path / "Applications" / "MedSearch.app"
    bundle.mkdir(parents=True)
    monkeypatch.setattr(A, "_install_kind", lambda: "mac_app")
    monkeypatch.setattr(A, "_native_capable", lambda: True)
    monkeypatch.setattr(A, "_this_bundle", lambda: bundle)
    monkeypatch.setattr(A, "save_config", lambda c: None)
    return bundle


def _check(client, auth):
    return client.get("/move/check", headers=auth, base_url=BASE).json


def test_the_move_is_offered_once_the_native_app_is_published(client, auth, mac, monkeypatch):
    asked = []
    monkeypatch.setattr(A, "_head_ok", lambda url: asked.append(url) or True)
    r = _check(client, auth)
    v = A.get_local_version()
    assert r == {"offer": True, "version": v, "deferred": False}
    assert asked == [f"{A.GITHUB_RELEASES}/v{v}/MedSearch-{v}-mac26.dmg"]
    monkeypatch.setattr(A, "_head_ok", lambda url: False)
    assert _check(client, auth)["offer"] is False


def test_later_puts_it_off_for_the_day(client, auth, mac, monkeypatch):
    monkeypatch.setattr(A, "_head_ok", lambda url: True)
    assert client.post("/move/later", headers=auth, base_url=BASE).json == {"ok": True}
    assert _check(client, auth)["deferred"] is True


@pytest.mark.parametrize("kind, capable", [("mac_app", False), ("source", True), ("windows_app", True),
                                           ("mac_native", True)])
def test_nothing_else_is_offered_the_move(client, auth, monkeypatch, kind, capable):
    monkeypatch.setattr(A, "_install_kind", lambda: kind)
    monkeypatch.setattr(A, "_native_capable", lambda: capable)
    assert _check(client, auth) == {"offer": False}
    r = client.post("/move/apply", headers=auth, base_url=BASE).json
    assert r["ok"] is False and "macOS 26" in r["message"]


@pytest.mark.parametrize("release, arm, capable", [("25.0.0", "1", True), ("27.3.0", "1", True),
                                                   ("24.6.0", "1", False), ("25.0.0", "0", False)])
def test_macos_26_on_apple_silicon_is_what_can_run_it(monkeypatch, release, arm, capable):
    monkeypatch.setattr(A.sys, "platform", "darwin")
    monkeypatch.setattr(A.os, "uname", lambda: types.SimpleNamespace(release=release), raising=False)
    monkeypatch.setattr(A.subprocess, "run", lambda *a, **k: types.SimpleNamespace(stdout=arm + "\n"))
    assert A._native_capable() is capable


def test_moving_stages_the_native_app_copies_the_keys_and_hands_over(client, auth, mac, monkeypatch, tmp_path):
    fetched, copied, plans = [], [], []
    monkeypatch.setattr(A, "_download", lambda url, dest: fetched.append(url) or Path(dest).write_bytes(b"dmg"))
    monkeypatch.setattr(A, "_stage_mac_app", lambda dmg, folder, v: folder / ".MedSearch-update.app")
    monkeypatch.setattr(A.secrets_store, "copy_to_login_keychain", lambda names: copied.append(names) or [])
    monkeypatch.setattr(A, "_replace_and_exit", plans.append)
    monkeypatch.setattr(A.threading, "Thread",
                        lambda target, args, daemon: types.SimpleNamespace(start=lambda: target(*args)))
    r = client.post("/move/apply", headers=auth, base_url=BASE).json
    v = A.get_local_version()
    assert r == {"ok": True} and fetched == [f"{A.GITHUB_RELEASES}/v{v}/MedSearch-{v}-mac26.dmg"]
    assert copied == [A.SECRET_KEYS]
    assert plans == [("mac", mac.parent / ".MedSearch-update.app", mac)]


def test_a_move_github_refuses_leaves_the_app_as_it_is(client, auth, mac, monkeypatch):
    def refuse(url, dest):
        raise A.UpdateRefused("The update couldn't be downloaded from GitHub (offline).")
    monkeypatch.setattr(A, "_download", refuse)
    monkeypatch.setattr(A, "_replace_and_exit", lambda plan: pytest.fail("it must not quit"))
    r = client.post("/move/apply", headers=auth, base_url=BASE).json
    assert r["ok"] is False and "GitHub" in r["message"]


def test_exports_kept_in_the_app_go_to_downloads(monkeypatch, tmp_path):
    inside = tmp_path / "MedSearch.app" / "Contents" / "Exports"
    inside.mkdir(parents=True)
    for name in ("a.ris", "b.csv", ".hidden"):
        (inside / name).write_text(name)
    home = tmp_path / "home"
    (home / "Downloads" / "MedSearch exports").mkdir(parents=True)
    (home / "Downloads" / "MedSearch exports" / "b.csv").write_text("already here")
    monkeypatch.setattr(A, "_exports_in_app", lambda: inside)
    monkeypatch.setattr(A.Path, "home", staticmethod(lambda: home))
    A._exports_to_downloads()
    out = home / "Downloads" / "MedSearch exports"
    assert (out / "a.ris").read_text() == "a.ris" and not (inside / "a.ris").exists()
    # A taken name stays, and goes along inside the new app.
    assert (out / "b.csv").read_text() == "already here" and (inside / "b.csv").exists()


# ── the keys, for a download not signed by the team
@pytest.fixture
def signed(monkeypatch):
    icloud = {"anthropic_api_key": "sk-ant-cloud", "pubmed_api_key": "ncbi-cloud", "wos_api_key": "  "}
    login = FakeSecurity({"pubmed_api_key": "ncbi-cloud"})
    S._KNOWN.clear()
    monkeypatch.setattr(S, "_backend", lambda: "secitem")
    monkeypatch.setattr(S, "available", lambda: True)
    monkeypatch.setattr(S.sys, "platform", "darwin")
    monkeypatch.setattr(S.subprocess, "run", login.run)
    monkeypatch.setattr(S.secitem, "read", lambda n: (S.secitem.OK, icloud[n]) if n in icloud else (S.secitem.NOT_FOUND, ""))
    monkeypatch.setattr(S.secitem, "remove", lambda n: pytest.fail("nothing is removed"))
    yield icloud, login
    S._KNOWN.clear()


def test_each_key_is_copied_to_the_login_keychain_and_none_removed(signed):
    icloud, login = signed
    assert S.copy_to_login_keychain(A.SECRET_KEYS) == ["anthropic_api_key"]
    assert login.items == {"anthropic_api_key": "sk-ant-cloud", "pubmed_api_key": "ncbi-cloud"}
    assert "delete-generic-password" not in [c[1] for c in login.calls]
    assert icloud["anthropic_api_key"] == "sk-ant-cloud"


def test_an_unsigned_app_has_nothing_to_copy(monkeypatch):
    monkeypatch.setattr(S, "_backend", lambda: "security")
    monkeypatch.setattr(S, "available", lambda: True)
    monkeypatch.setattr(S.subprocess, "run", lambda *a, **k: pytest.fail("no keychain call"))
    assert S.copy_to_login_keychain(A.SECRET_KEYS) == []
