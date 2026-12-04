# MedSearch — the Keychain through Security.framework, on iOS and macOS.
# Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
"""Generic-password items in the data-protection Keychain, marked for iCloud Keychain.
Needs an app signed by a team: an unsigned run gets errSecMissingEntitlement (-34018)."""
from __future__ import annotations

import os
import sys

# Another service name, for tests that must not touch the real keys.
SERVICE = os.environ.get("MEDSEARCH_KEYCHAIN_SERVICE") or "MedSearch"

OK = 0
NOT_FOUND = -25300           # errSecItemNotFound
DUPLICATE = -25299           # errSecDuplicateItem
MISSING_ENTITLEMENT = -34018 # errSecMissingEntitlement
NOT_ALLOWED = -25308         # errSecInteractionNotAllowed: the device is locked

_impl = None


def entitled() -> bool:
    """Asks the process for its entitlement: a Keychain read says "not found" either way,
    and only a write would tell."""
    if sys.platform == "ios":
        return True
    if sys.platform != "darwin":
        return False
    try:
        import Security as S
    except ImportError:
        return _entitled_plain()
    try:
        task = S.SecTaskCreateFromSelf(None)
        groups, _err = S.SecTaskCopyValueForEntitlement(task, "keychain-access-groups", None)
        return bool(groups)
    except Exception:
        return False


def _entitled_plain() -> bool:
    """The same question without PyObjC, as the native app asks it."""
    try:
        from ctypes import c_char_p, c_uint32, c_void_p, cdll
        sec = cdll.LoadLibrary("/System/Library/Frameworks/Security.framework/Security")
        cf = cdll.LoadLibrary("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        cf.CFStringCreateWithCString.restype = c_void_p
        cf.CFStringCreateWithCString.argtypes = [c_void_p, c_char_p, c_uint32]
        cf.CFRelease.argtypes = [c_void_p]
        sec.SecTaskCreateFromSelf.restype = c_void_p
        sec.SecTaskCreateFromSelf.argtypes = [c_void_p]
        sec.SecTaskCopyValueForEntitlement.restype = c_void_p
        sec.SecTaskCopyValueForEntitlement.argtypes = [c_void_p, c_void_p, c_void_p]
        task = sec.SecTaskCreateFromSelf(None)
        if not task:
            return False
        key = cf.CFStringCreateWithCString(None, b"keychain-access-groups", 0x08000100)   # UTF-8
        value = sec.SecTaskCopyValueForEntitlement(task, key, None)
        for ref in (value, key, task):
            if ref:
                cf.CFRelease(ref)
        return bool(value)
    except Exception:
        return False


def available() -> bool:
    """True when the Keychain answers at all, "no such item" included."""
    impl = _bridge()
    if impl is None:
        return False
    status, _ = impl.read("__probe__")
    return status in (OK, NOT_FOUND)


def read(name: str) -> tuple[int, str]:
    impl = _bridge()
    if impl is None:
        return MISSING_ENTITLEMENT, ""
    return impl.read(name)


def write(name: str, value: str) -> int:
    impl = _bridge()
    if impl is None:
        return MISSING_ENTITLEMENT
    return impl.write(name, value)


def remove(name: str) -> int:
    impl = _bridge()
    if impl is None:
        return MISSING_ENTITLEMENT
    return impl.remove(name)


def _bridge():
    global _impl
    if _impl is None:
        try:
            if sys.platform == "ios":
                _impl = _Rubicon()
            elif sys.platform == "darwin":
                try:
                    _impl = _PyObjC()
                except ImportError:
                    _impl = _Rubicon()          # the native app has no PyObjC
            else:
                _impl = False
        except Exception as e:
            print(f"  (the Keychain bridge did not load: {e})")
            _impl = False
    return _impl or None


# ── iOS, and the native Mac app: rubicon-objc ──
class _Rubicon:
    def __init__(self):
        from ctypes import POINTER, c_int32
        from rubicon.objc import ObjCClass, ObjCInstance, objc_id
        from rubicon.objc.runtime import load_library

        self.ObjCInstance, self.objc_id = ObjCInstance, objc_id
        self.sec = load_library("Security")
        self.cf = load_library("CoreFoundation")
        self.sec.SecItemAdd.restype = c_int32
        self.sec.SecItemAdd.argtypes = [objc_id, POINTER(objc_id)]
        self.sec.SecItemCopyMatching.restype = c_int32
        self.sec.SecItemCopyMatching.argtypes = [objc_id, POINTER(objc_id)]
        self.sec.SecItemUpdate.restype = c_int32
        self.sec.SecItemUpdate.argtypes = [objc_id, objc_id]
        self.sec.SecItemDelete.restype = c_int32
        self.sec.SecItemDelete.argtypes = [objc_id]
        self.cf.CFRelease.restype = None
        self.cf.CFRelease.argtypes = [objc_id]
        self.NSMutableDictionary = ObjCClass("NSMutableDictionary")
        self.NSString = ObjCClass("NSString")

    def _k(self, name):
        """A Security.framework CFStringRef global, as an object."""
        return self.ObjCInstance(self.objc_id.in_dll(self.sec, name))

    def _true(self):
        return self.ObjCInstance(self.objc_id.in_dll(self.cf, "kCFBooleanTrue"))

    def _query(self, name, **more):
        q = self.NSMutableDictionary.alloc().init()
        q.setObject_forKey_(self._k("kSecClassGenericPassword"), self._k("kSecClass"))
        q.setObject_forKey_(SERVICE, self._k("kSecAttrService"))
        q.setObject_forKey_(name, self._k("kSecAttrAccount"))
        # Without "any", a query does not see synchronisable items.
        q.setObject_forKey_(self._k("kSecAttrSynchronizableAny"), self._k("kSecAttrSynchronizable"))
        # On a Mac, synchronisable items live only in the data-protection keychain.
        if sys.platform == "darwin":
            q.setObject_forKey_(self._true(), self._k("kSecUseDataProtectionKeychain"))
        for key, value in more.items():
            q.setObject_forKey_(value, self._k(key))
        return q

    def _data(self, value: str):
        return self.NSString.stringWithString_(value).dataUsingEncoding_(4)   # NSUTF8StringEncoding

    def read(self, name):
        from ctypes import byref, string_at
        q = self._query(name, kSecReturnData=self._true(), kSecMatchLimit=self._k("kSecMatchLimitOne"))
        out = self.objc_id()
        status = self.sec.SecItemCopyMatching(q.ptr, byref(out))
        if status != OK or not out.value:
            return status, ""
        # Copy rule: wrapping the CFData does not take ownership, so release it or every read leaks.
        try:
            data = self.ObjCInstance(out)
            return OK, string_at(data.bytes, data.length).decode("utf-8", "replace")
        finally:
            self.cf.CFRelease(out)

    def write(self, name, value):
        from ctypes import byref
        attrs = self._query(name)
        attrs.setObject_forKey_(self._data(value), self._k("kSecValueData"))
        # A synchronisable item cannot be "this device only".
        attrs.setObject_forKey_(self._true(), self._k("kSecAttrSynchronizable"))
        attrs.setObject_forKey_(self._k("kSecAttrAccessibleAfterFirstUnlock"), self._k("kSecAttrAccessible"))
        attrs.setObject_forKey_("MedSearch API key", self._k("kSecAttrLabel"))
        out = self.objc_id()
        status = self.sec.SecItemAdd(attrs.ptr, byref(out))
        if status == DUPLICATE:
            update = self.NSMutableDictionary.alloc().init()
            update.setObject_forKey_(self._data(value), self._k("kSecValueData"))
            status = self.sec.SecItemUpdate(self._query(name).ptr, update.ptr)
        return status

    def remove(self, name):
        status = self.sec.SecItemDelete(self._query(name).ptr)
        return OK if status == NOT_FOUND else status


# ── macOS: PyObjC ──
class _PyObjC:
    def __init__(self):
        import Security as S
        self.S = S

    def _query(self, name, **more):
        S = self.S
        q = {S.kSecClass: S.kSecClassGenericPassword,
             S.kSecAttrService: SERVICE,
             S.kSecAttrAccount: name,
             S.kSecAttrSynchronizable: S.kSecAttrSynchronizableAny,
             # Without this macOS answers from the login keychain.
             S.kSecUseDataProtectionKeychain: True}
        q.update({getattr(S, k): v for k, v in more.items()})
        return q

    def read(self, name):
        S = self.S
        status, data = S.SecItemCopyMatching(
            self._query(name, kSecReturnData=True, kSecMatchLimit=S.kSecMatchLimitOne), None)
        if status != OK or data is None:
            return status, ""
        return OK, bytes(data).decode("utf-8", "replace")

    def write(self, name, value):
        S = self.S
        attrs = self._query(name)
        attrs[S.kSecValueData] = value.encode("utf-8")
        attrs[S.kSecAttrSynchronizable] = True
        attrs[S.kSecAttrAccessible] = S.kSecAttrAccessibleAfterFirstUnlock
        attrs[S.kSecAttrLabel] = "MedSearch API key"
        status, _ = S.SecItemAdd(attrs, None)
        if status == DUPLICATE:
            status = S.SecItemUpdate(self._query(name), {S.kSecValueData: value.encode("utf-8")})
        return status

    def remove(self, name):
        status = self.S.SecItemDelete(self._query(name))
        return OK if status == NOT_FOUND else status
