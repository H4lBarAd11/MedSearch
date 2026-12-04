# MedSearch — where the API keys are kept.
# Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
"""Keeps the API keys in the Keychain or Windows Credential Manager.
Without either, the caller keeps them in the config file as plain text."""
from __future__ import annotations

import os
import subprocess
import sys

import secitem
import wincred

SERVICE = secitem.SERVICE
_SECURITY = "/usr/bin/security"
# security(1): no such item. An answer, not a refusal.
_NO_SUCH_ITEM = 44

_MISSING = object()   # not known, which is not ""

# What the store holds, as far as this run knows; rewriting an item makes macOS ask for a password.
# A key edited in Keychain Access meanwhile goes unnoticed until a restart.
_KNOWN: dict[str, str] = {}


_ENTITLED: bool | None = None


def _entitled() -> bool:
    """Only a team-signed Mac app may use iCloud Keychain; MEDSEARCH_KEYCHAIN_SYNC=0 says no."""
    global _ENTITLED
    if _ENTITLED is None:
        _ENTITLED = (os.environ.get("MEDSEARCH_KEYCHAIN_SYNC") != "0"
                     and secitem.available() and secitem.entitled())
        print("  keys: " + ("iCloud Keychain (signed by the team)" if _ENTITLED
                            else "the login keychain (not signed for iCloud Keychain)"))
    return _ENTITLED


def _backend() -> str:
    """secitem: iCloud Keychain; security: the Mac's login keychain."""
    if sys.platform == "win32":
        return "wincred"
    if sys.platform == "ios":
        return "secitem"
    if sys.platform == "darwin" and _entitled():
        return "secitem"
    return "security"


def available() -> bool:
    """MEDSEARCH_KEYCHAIN=0 keeps the tests out of the real store."""
    if os.environ.get("MEDSEARCH_KEYCHAIN") == "0":
        return False
    if _backend() == "wincred":
        return wincred.available()
    if _backend() == "secitem":
        return secitem.available()
    return sys.platform == "darwin" and os.path.exists(_SECURITY)


def syncs() -> bool:
    """Whether stored secrets reach the person's other devices."""
    return available() and _backend() == "secitem"


def _target(name: str) -> str:
    return f"{SERVICE}/{name}"


def _read(name: str):
    """(value, known): known is False when the store refused to answer."""
    if _backend() == "wincred":
        status, _user, value = wincred.read(_target(name))
        if status == wincred.FOUND:
            return value.strip(), True
        return "", status == wincred.MISSING
    if _backend() == "secitem":
        status, value = secitem.read(name)
        if status == secitem.OK:
            return value.strip(), True
        if status == secitem.NOT_FOUND and sys.platform == "darwin":
            # The login keychain holds keys from unsigned builds: move each over when first asked for,
            # and leave the old item for a build without the signature.
            value, known = _read_security(name)
            if known and value:
                # If the write fails, the old item is still this key.
                secitem.write(name, value)
            return value, known
        return "", status == secitem.NOT_FOUND
    return _read_security(name)


def _read_security(name: str):
    try:
        r = subprocess.run([_SECURITY, "find-generic-password", "-s", SERVICE,
                            "-a", name, "-w"],
                           capture_output=True, text=True, timeout=10)
    except Exception:
        return "", False
    if r.returncode == 0:
        return r.stdout.strip(), True
    return "", r.returncode == _NO_SUCH_ITEM


def _write(name: str, value: str) -> bool:
    if _backend() == "wincred":
        return wincred.write(_target(name), name, value, "MedSearch API key")
    if _backend() == "secitem":
        return secitem.write(name, value) == secitem.OK
    return _write_security(name, value)


def _write_security(name: str, value: str) -> bool:
    try:
        r = subprocess.run([_SECURITY, "add-generic-password", "-s", SERVICE,
                            "-a", name, "-w", value, "-U",
                            "-T", _SECURITY,               # readable without a prompt
                            "-j", "MedSearch API key"],
                           capture_output=True, text=True, timeout=10)
    except Exception:
        return False
    return r.returncode == 0


def _remove(name: str) -> bool:
    """True once the item is gone, whether or not it was there."""
    if _backend() == "wincred":
        return wincred.delete(_target(name))
    if _backend() == "secitem":
        gone = secitem.remove(name) == secitem.OK
        if gone and sys.platform == "darwin":
            # The login keychain's copy would come back at the next launch and sync again.
            _remove_security(name)
        return gone
    return _remove_security(name)


def _remove_security(name: str) -> bool:
    try:
        r = subprocess.run([_SECURITY, "delete-generic-password", "-s", SERVICE, "-a", name],
                           capture_output=True, text=True, timeout=10)
    except Exception:
        return False
    return r.returncode in (0, _NO_SUCH_ITEM)


def copy_to_login_keychain(names) -> list[str]:
    """For a build without the team's signature, which reads only the login keychain.
    Copies and never removes: the iCloud Keychain items stay for a signed build."""
    if sys.platform != "darwin" or not available() or _backend() != "secitem":
        return []
    copied = []
    for name in names:
        status, value = secitem.read(name)
        value = value.strip()
        if status != secitem.OK or not value:
            continue
        have, known = _read_security(name)
        if known and have == value:
            continue
        if _write_security(name, value):
            copied.append(name)
    return copied


def get(name: str) -> str:
    if not available():
        return ""
    value, known = _read(name)
    # A refusal teaches nothing.
    if known:
        _KNOWN[name] = value
    return value


def read(name: str) -> tuple[str, bool]:
    """(value, known): known is False when the store refused, which is not empty."""
    if not available():
        return "", False
    value, known = _read(name)
    if known:
        _KNOWN[name] = value
    return value, known


def set(name: str, value: str) -> bool:
    """An empty value removes the secret."""
    if not available():
        return False
    if _KNOWN.get(name, _MISSING) == value:
        return True                 # writing would cost a password
    if not value:
        # Data loss: a refused read (locked keychain) leaves the setting empty, and saving that
        # would delete the key. Removing on purpose goes through delete().
        if name not in _KNOWN:
            return False
        return delete(name)
    if _write(name, value):
        _KNOWN[name] = value
        return True
    return False


def delete(name: str) -> bool:
    if not available():
        return False
    if _KNOWN.get(name, _MISSING) == "":
        return True
    if _remove(name):
        _KNOWN[name] = ""
        return True
    return False
