# MedSearch — the library sign-ins it remembers.
# Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
"""Library sign-ins, kept per domain in the Keychain or Credential Manager and filled in.
Never through /usr/bin/security: any local user can read its arguments, and so the password, with ps."""
from __future__ import annotations

import json
import os
import sys
import threading
from urllib.parse import urlsplit

import wincred

SERVICE = "MedSearch sign-in"

# Labels such as ox.ac.uk's, whose institution is one label further down.
_SHARED_SECOND_LEVEL = {"ac", "co", "com", "edu", "gov", "net", "nhs", "org"}


def domain_of(url: str) -> str:
    """The registered name in a proxy address: ezp.biblio.unitn.it gives unitn.it."""
    s = (url or "").strip().lower()
    if "://" in s:
        s = s.split("://", 1)[1]
    host = s.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    host = host.rsplit("@", 1)[-1].split(":", 1)[0].strip(".")
    labels = [x for x in host.split(".") if x]
    if len(labels) < 2 or all(x.isdigit() for x in labels):
        return host
    keep = 3 if (len(labels) >= 3 and (len(labels[-2]) <= 2
                                       or labels[-2] in _SHARED_SECOND_LEVEL)) else 2
    return ".".join(labels[-keep:])


def covers(host: str, domain: str) -> bool:
    host, domain = (host or "").lower().strip("."), (domain or "").lower()
    return bool(domain) and (host == domain or host.endswith("." + domain))


def remembered(institutions) -> list[tuple[str, str]]:
    """Only ticked libraries: on a shared computer a saved sign-in serves every later user."""
    out = []
    for p in institutions or []:
        if not isinstance(p, dict) or p.get("remember_signin") is not True:
            continue
        domain = domain_of(p.get("url") or "")
        if "." in domain:
            out.append((domain, (p.get("label") or "").strip() or "Library"))
    return out


def match(host: str, institutions):
    for domain, label in remembered(institutions):
        if covers(host, domain):
            return domain, label
    return None


def dropped(before, after) -> list[str]:
    """Domains whose sign-in must be deleted after Settings are saved."""
    now = {d for d, _ in remembered(after)}
    return sorted({d for d, _ in remembered(before)} - now)


def take(body, main_frame: bool, protocol: str, host: str, institutions):
    """What a sent login form may keep, or None. `protocol` and `host` must come from WebKit,
    not the page, so a page elsewhere cannot plant a password."""
    if not main_frame or protocol != "https":
        return None
    hit = match(host, institutions)
    if hit is None or not hasattr(body, "get"):
        return None
    sent = body.get("medsearchSignIn")
    if not hasattr(sent, "get"):
        return None
    user, password = str(sent.get("u") or ""), str(sent.get("p") or "")
    if not user.strip() or not password:
        return None
    return hit[0], hit[1], user, password


# ── pages ──
# Exactly one password field with a username beside it: not a password change, not a one-time code.
_USER = ("input[type=email], input[autocomplete=username], "
         "input[name*=user i], input[type=text]")

CAPTURE = """
(function () {
  if (window.__medsearchSignIn) return;
  window.__medsearchSignIn = true;
  document.addEventListener('submit', function (e) {
    var f = e.target, ps = f.querySelectorAll('input[type=password]');
    if (ps.length !== 1 || !ps[0].value) return;
    var u = f.querySelector(%s);
    if (!u || !u.value.trim()) return;
    var sent = { medsearchSignIn: { u: u.value, p: ps[0].value } };
    if (window.webkit && window.webkit.messageHandlers)
      window.webkit.messageHandlers.browserDelegate.postMessage(sent);   // macOS
    else if (window.chrome && window.chrome.webview)
      window.chrome.webview.postMessage(sent);                           // Windows
  }, true);
})();
""" % json.dumps(_USER)

# JSON-encoded, so a password cannot break out of the string. The script checks the address again,
# and a form holding a different username gets nothing: that is someone else signing in.
_FILL = """
(function (a, domain, submit) {
  var h = location.hostname;
  if (location.protocol !== 'https:' || !(h === domain || h.endsWith('.' + domain))) return false;
  var ps = document.querySelectorAll('input[type=password]');
  if (ps.length !== 1 || !ps[0].form) return false;
  var p = ps[0], f = p.form, u = f.querySelector(%s);
  if (!u || (u.value && u.value !== a[0])) return false;
  function set(el, v) {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, v);
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
  }
  if (!u.value) set(u, a[0]);
  set(p, a[1]);
  if (!submit) return false;
  var b = f.querySelector('[type=submit]');
  if (b) b.click(); else if (f.requestSubmit) f.requestSubmit(); else f.submit();
  return true;
})(%%s, %%s, %%s);
""" % json.dumps(_USER)


def fill_script(user: str, password: str, domain: str, submit: bool) -> str:
    return _FILL % (json.dumps([user, password]), json.dumps(domain),
                    "true" if submit else "false")


# ── Keychain ──
class KeychainStore:
    """One generic password per domain; only the same program reads it back without asking."""
    _plain = None

    def available(self) -> bool:
        # Keeps the tests out of the real Keychain.
        if os.environ.get("MEDSEARCH_KEYCHAIN") == "0" or sys.platform != "darwin":
            return False
        if not self._pyobjc():
            return self._without_pyobjc() is not None
        return True

    @staticmethod
    def _pyobjc() -> bool:
        try:
            import Security  # noqa: F401
            return True
        except Exception:
            return False

    @staticmethod
    def _without_pyobjc():
        """The native app has no PyObjC: the same items, through rubicon-objc."""
        if KeychainStore._plain is None:
            try:
                KeychainStore._plain = _PlainKeychain()
            except Exception as e:
                print(f"  (the Keychain bridge did not load: {e})")
                KeychainStore._plain = False
        return KeychainStore._plain or None

    @staticmethod
    def _service(domain):
        return f"{SERVICE} ({domain})"

    def load(self, domain):
        if not self.available():
            return None
        if not self._pyobjc():
            return self._without_pyobjc().load(self._service(domain))
        import Security as S
        status, item = S.SecItemCopyMatching({
            S.kSecClass: S.kSecClassGenericPassword,
            S.kSecAttrService: self._service(domain),
            S.kSecReturnAttributes: True,
            S.kSecReturnData: True,
            S.kSecMatchLimit: S.kSecMatchLimitOne,
        }, None)
        if status != 0 or item is None:
            return None
        user = item.get(S.kSecAttrAccount)
        data = item.get(S.kSecValueData)
        if not user or data is None:
            return None
        password = bytes(data).decode("utf-8", "replace")
        return (str(user), password) if password else None

    def save(self, domain, user, password, label) -> bool:
        if not self.available():
            return False
        if not self._pyobjc():
            return self._without_pyobjc().save(self._service(domain), user, password, label)
        import Security as S
        # Updated in place: delete then add would lose the sign-in if the add failed.
        query = {S.kSecClass: S.kSecClassGenericPassword,
                 S.kSecAttrService: self._service(domain)}
        attrs = {S.kSecAttrAccount: user,
                 S.kSecAttrLabel: f"MedSearch — {label} sign-in",
                 S.kSecValueData: password.encode("utf-8")}
        status = S.SecItemUpdate(query, attrs)
        if status == -25300:                     # errSecItemNotFound
            status, _ = S.SecItemAdd({**query, **attrs}, None)
        return status == 0

    def forget(self, domain) -> bool:
        if not self.available():
            return False
        if not self._pyobjc():
            return self._without_pyobjc().forget(self._service(domain))
        import Security as S
        status = S.SecItemDelete({S.kSecClass: S.kSecClassGenericPassword,
                                  S.kSecAttrService: self._service(domain)})
        return status in (0, S.errSecItemNotFound)


class _PlainKeychain:
    """Generic passwords in the login keychain, by service name."""
    def __init__(self):
        import secitem
        self.r = secitem._Rubicon()

    def _query(self, service, **more):
        r = self.r
        q = r.NSMutableDictionary.alloc().init()
        q.setObject_forKey_(r._k("kSecClassGenericPassword"), r._k("kSecClass"))
        q.setObject_forKey_(service, r._k("kSecAttrService"))
        for key, value in more.items():
            q.setObject_forKey_(value, r._k(key))
        return q

    def load(self, service):
        from ctypes import byref, string_at
        r = self.r
        q = self._query(service, kSecReturnAttributes=r._true(), kSecReturnData=r._true(),
                        kSecMatchLimit=r._k("kSecMatchLimitOne"))
        out = r.objc_id()
        if r.sec.SecItemCopyMatching(q.ptr, byref(out)) != 0 or not out.value:
            return None
        # Copy rule: the dictionary is ours to release.
        try:
            item = r.ObjCInstance(out)
            user = item.objectForKey_(r._k("kSecAttrAccount"))
            data = item.objectForKey_(r._k("kSecValueData"))
            if user is None or data is None:
                return None
            password = string_at(data.bytes, data.length).decode("utf-8", "replace")
            return (str(user), password) if str(user) and password else None
        finally:
            r.cf.CFRelease(out)

    def save(self, service, user, password, label) -> bool:
        from ctypes import byref
        r = self.r
        attrs = r.NSMutableDictionary.alloc().init()
        attrs.setObject_forKey_(user, r._k("kSecAttrAccount"))
        attrs.setObject_forKey_(f"MedSearch — {label} sign-in", r._k("kSecAttrLabel"))
        attrs.setObject_forKey_(r._data(password), r._k("kSecValueData"))
        # Updated in place: delete then add would lose the sign-in if the add failed.
        status = r.sec.SecItemUpdate(self._query(service).ptr, attrs.ptr)
        if status == -25300:                     # errSecItemNotFound
            add = self._query(service)
            add.addEntriesFromDictionary_(attrs)
            status = r.sec.SecItemAdd(add.ptr, byref(r.objc_id()))
        return status == 0

    def forget(self, service) -> bool:
        return self.r.sec.SecItemDelete(self._query(service).ptr) in (0, -25300)


class CredentialStore:
    def available(self) -> bool:
        if os.environ.get("MEDSEARCH_KEYCHAIN") == "0":
            return False
        return wincred.available()

    @staticmethod
    def _target(domain):
        return KeychainStore._service(domain)

    def load(self, domain):
        if not self.available():
            return None
        status, user, password = wincred.read(self._target(domain))
        if status != wincred.FOUND or not user or not password:
            return None
        return user, password

    def save(self, domain, user, password, label) -> bool:
        if not self.available():
            return False
        return wincred.write(self._target(domain), user, password,
                             f"MedSearch — {label} sign-in")

    def forget(self, domain) -> bool:
        if not self.available():
            return False
        return wincred.delete(self._target(domain))


STORE = CredentialStore() if sys.platform == "win32" else KeychainStore()


def keep(domain, label, user, password, store=None) -> bool:
    """An unchanged sign-in is not rewritten."""
    store = store or STORE
    if store.load(domain) == (user, password):
        return False
    return store.save(domain, user, password, label)


def forget_later(domains, store=None) -> None:
    """Off the request's thread: the Keychain may stop to ask."""
    store = store or STORE
    if not domains:
        return

    def run():
        for d in domains:
            try:
                store.forget(d)
            except Exception as e:
                print(f"  (couldn't delete the {d} sign-in: {e})")
    threading.Thread(target=run, daemon=True).start()


# ── windows ──
def install(institutions):
    """Keep and fill sign-ins in every window pywebview builds from now on.
    Subclasses pywebview's delegate; returns what runs on a page in other windows."""
    import objc
    from PyObjCTools import AppHelper
    from webview.platforms.cocoa import BrowserView

    base = BrowserView.BrowserDelegate
    submitted = set()                       # sent only once, so a wrong password cannot loop

    def page_loaded(web):
        url = web.URL()
        if url is None or str(url.scheme() or "").lower() != "https":
            return
        hit = match(str(url.host() or ""), institutions())
        if hit is None:
            return
        domain = hit[0]
        web.evaluateJavaScript_completionHandler_(CAPTURE, None)
        inst = BrowserView.get_instance("webview", web)
        uid = inst.uid if inst is not None else id(web)

        def read_then_fill():
            try:
                saved = STORE.load(domain)
            except Exception as e:
                print(f"  (couldn't read the {domain} sign-in: {e})")
                return
            if not saved:
                return

            def fill():
                def done(result, error):
                    if result is True:
                        submitted.add(uid)
                web.evaluateJavaScript_completionHandler_(
                    fill_script(saved[0], saved[1], domain, uid not in submitted), done)
            AppHelper.callAfter(fill)
        # The Keychain may stop to ask.
        threading.Thread(target=read_then_fill, daemon=True).start()

    class MedSearchSignInDelegate(base):
        def webView_didFinishNavigation_(self, web, nav):
            objc.super(MedSearchSignInDelegate, self).webView_didFinishNavigation_(web, nav)
            try:
                page_loaded(web)
            except Exception as e:
                print(f"  (sign-in fill skipped: {e})")

        def userContentController_didReceiveScriptMessage_(self, controller, message):
            body = message.body()
            if hasattr(body, "get") and "medsearchSignIn" in body:
                try:
                    frame = message.frameInfo()
                    origin = frame.securityOrigin()
                    got = take(body, bool(frame.isMainFrame()), str(origin.protocol() or ""),
                               str(origin.host() or ""), institutions())
                except Exception as e:
                    print(f"  (sign-in not kept: {e})")
                    return
                if got:
                    threading.Thread(target=keep, args=got, daemon=True).start()
                return
            objc.super(MedSearchSignInDelegate, self).userContentController_didReceiveScriptMessage_(
                controller, message)

    BrowserView.BrowserDelegate = MedSearchSignInDelegate
    return page_loaded


# ── windows, on Windows ──
def sent_from(source: str) -> tuple[str, str]:
    parts = urlsplit(source or "")
    return (parts.scheme or "").lower(), (parts.hostname or "").lower()


def page_domain(source: str, institutions):
    """The ticked library's domain for a page, or None; https only."""
    protocol, host = sent_from(source)
    if protocol != "https":
        return None
    hit = match(host, institutions)
    return hit[0] if hit else None


def windows_message(message_json: str, source: str, institutions):
    """None: not a sign-in; False: must not be kept; else what take() gives."""
    try:
        body = json.loads(message_json or "")
    except Exception:
        return None
    if not (isinstance(body, dict) and "medsearchSignIn" in body):
        return None
    protocol, host = sent_from(source)
    return take(body, True, protocol, host, institutions) or False


def install_windows(institutions):
    """Returns (on_page, on_message) for windows pywebview does not build.
    WebView2 hands this object only the top page's messages, never a frame's."""
    # First: it loads clr, without which there is no System to import.
    import webview.platforms.edgechromium as edge
    from System import Action, String
    from System.Threading.Tasks import Task, TaskScheduler

    base = edge.EdgeChrome
    submitted = set()                      # sent only once, so a wrong password cannot loop

    def on_page(core, uid=None):
        domain = page_domain(str(core.Source or ""), institutions())
        if domain is None:
            return
        core.ExecuteScriptAsync(CAPTURE)
        # Credential Manager never asks, so no thread.
        saved = STORE.load(domain)
        if not saved:
            return
        key = uid if uid is not None else id(core)

        def done(task):
            if str(task.Result or "") == "true":
                submitted.add(key)
        core.ExecuteScriptAsync(fill_script(saved[0], saved[1], domain, key not in submitted)) \
            .ContinueWith(Action[Task[String]](done), TaskScheduler.FromCurrentSynchronizationContext())

    def on_message(core, args):
        got = windows_message(str(args.WebMessageAsJson or ""), str(args.Source or ""),
                              institutions())
        if got is None:
            return False
        if got:
            threading.Thread(target=keep, args=got, daemon=True).start()
        return True

    class MedSearchSignInEdge(base):
        def on_navigation_completed(self, sender, args):
            super().on_navigation_completed(sender, args)
            try:
                on_page(sender.CoreWebView2, self.pywebview_window.uid)
            except Exception as e:
                print(f"  (sign-in fill skipped: {e})")

        def on_script_notify(self, sender, args):
            try:
                if on_message(sender.CoreWebView2, args):
                    return
            except Exception as e:
                print(f"  (sign-in not kept: {e})")
                return
            super().on_script_notify(sender, args)

    edge.EdgeChrome = MedSearchSignInEdge
    return on_page, on_message
