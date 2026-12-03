"""The iOS shell: runs the desktop app's Flask engine in the app and shows its page.
The build copies in app.py, templates/ and static/ (pyproject.toml)."""

from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

import toga
from toga.style.pack import COLUMN, Pack

# WebKit calls the message handler on the main thread.
from rubicon.objc import SEL, Block, NSObject, ObjCClass, objc_method, py_from_ns
from rubicon.objc.runtime import load_library
from rubicon.objc.types import CGRectMake

_SHELL = None   # for the Objective-C handler


def _engine_dir() -> Path:
    """Where the build put app.py, templates/ and static/."""
    return Path(__file__).resolve().parent.parent


def _no_reverse_lookup():
    """HTTPServer looks up its own host name, which on a phone asks for the local network.
    The name is never used, so it is given one instead."""
    import http.server
    import socketserver

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        self.server_name = "localhost"
        self.server_port = self.server_address[1]

    http.server.HTTPServer.server_bind = server_bind


def _free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class EngineServer:
    """The engine's server, which can be started again: iOS closes a suspended app's listening socket."""

    def __init__(self, app, port: int):
        self.app, self.port, self.srv = app, port, None

    def start(self):
        from werkzeug.serving import make_server
        self.srv = make_server("127.0.0.1", self.port, self.app, threaded=True)
        threading.Thread(target=self.srv.serve_forever, name="medsearch-engine",
                         daemon=True).start()

    def restart(self) -> bool:
        """True when the port had to change."""
        old, self.srv = self.srv, None
        if old is not None:
            # A dead socket may leave shutdown() stuck.
            t = threading.Thread(target=old.shutdown, daemon=True)
            t.start()
            t.join(2.0)
            try:
                old.server_close()
            except Exception:
                pass
        try:
            self.start()
            return False
        except (OSError, SystemExit):
            # werkzeug calls sys.exit when the port is held, which would end this thread silently.
            self.port = _free_port()
            self.start()
            return True


def start_engine() -> tuple[EngineServer, str]:
    """(server, per-launch request token)."""
    # OpenSSL reads SSL_CERT_FILE for its default roots; iOS Python has none.
    try:
        import certifi
        os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    except Exception as e:
        print(f"MedSearch iOS: no certifi ({e})")

    sys.path.insert(0, str(_engine_dir()))
    _self_test()
    _no_reverse_lookup()
    import app as engine
    try:
        from medsearch import exports
        engine.EXPORTS_FOLDER = exports.opener(engine.CONFIG_DIR)
        engine.EXPORTS_FOLDER_NAME = lambda: exports.folder_name(engine.CONFIG_DIR)
    except Exception as e:
        print(f"MedSearch iOS: exports stay in the app's own folder ({e})")

    server = EngineServer(engine.app, _free_port())
    server.start()
    return server, engine.APP_TOKEN


def _net_trace():
    """MEDSEARCH_SELFTEST=net: logs each name lookup and socket to nettrace.txt."""
    if os.environ.get("MEDSEARCH_SELFTEST") != "net":
        return
    import socket
    import traceback
    out = Path.home() / "Library" / "Application Support" / "MedSearch"
    out.mkdir(parents=True, exist_ok=True)
    log = out / "nettrace.txt"
    log.write_text("")

    def note(what, args):
        frames = [f for f in traceback.extract_stack()[:-2]
                  if "nettrace" not in f.filename and "/socket.py" not in f.filename]
        where = " < ".join(f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in frames[-4:])
        with log.open("a") as fh:
            fh.write(f"{what} {args!r}\n    {where}\n")

    def wrap(name, pick=lambda a, k: a):
        orig = getattr(socket, name)

        def traced(*a, **k):
            note(name, pick(a, k))
            return orig(*a, **k)
        setattr(socket, name, traced)

    for name in ("getaddrinfo", "gethostbyname", "gethostbyname_ex", "gethostbyaddr",
                 "getfqdn", "gethostname", "getnameinfo", "create_connection"):
        wrap(name, lambda a, k: a[:1])
    cls = socket.socket
    for meth in ("connect", "connect_ex", "sendto", "bind"):
        orig = getattr(cls, meth)

        def traced(self, *a, _orig=orig, _meth=meth, **k):
            note(f"socket.{_meth}", a[-1:] if a else ())
            return _orig(self, *a, **k)
        setattr(cls, meth, traced)


def _self_test():
    """MEDSEARCH_SELFTEST=keychain: a Keychain round trip, result in selftest.txt."""
    _net_trace()
    if os.environ.get("MEDSEARCH_SELFTEST") != "keychain":
        return
    lines = []
    try:
        import secitem
        lines.append(f"available: {secitem.available()}")
        lines.append(f"write: {secitem.write('selftest_key', 'sk-test-123')}")
        lines.append(f"read: {secitem.read('selftest_key')}")
        lines.append(f"rewrite: {secitem.write('selftest_key', 'sk-test-456')}")
        lines.append(f"read: {secitem.read('selftest_key')}")
        lines.append(f"remove: {secitem.remove('selftest_key')}")
        lines.append(f"read after remove: {secitem.read('selftest_key')}")
    except Exception:
        import traceback
        lines.append("ERROR " + traceback.format_exc())
    out = Path.home() / "Library" / "Application Support" / "MedSearch"
    out.mkdir(parents=True, exist_ok=True)
    (out / "selftest.txt").write_text("\n".join(lines) + "\n")


def wait_until_up(port: int, timeout: float = 15.0) -> bool:
    """/ping needs no token."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=1) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.1)
    return False


def _opening_query() -> str:
    """MEDSEARCH_QUERY and MEDSEARCH_SOURCE; on a simulator, with a SIMCTL_CHILD_ prefix."""
    q = os.environ.get("MEDSEARCH_QUERY", "").strip()
    if not q:
        return ""
    return "?" + urllib.parse.urlencode(
        {"q": q, "src": os.environ.get("MEDSEARCH_SOURCE", "").strip()})


# Must run at document start, or app.js falls back to window.open, which a web view ignores.
_PAGE_BRIDGE_JS = """
(function () {
  var post = function (m) {
    try { window.webkit.messageHandlers.medsearch.postMessage(m); return true; } catch (e) { return false; }
  };
  // The chrome is native: the page hides its own bars (touch.css).
  document.documentElement.classList.add('native-chrome');
  window.pywebview = { api: {
    open_external: function (url, title) {
      post({cmd: 'open', url: String(url || ''), title: String(title || '')});
    },
    page_ready: function () { post({cmd: 'ready'}); }
  }};
  window.open = function (url) {
    post({cmd: 'open', url: String(url || ''), title: ''});
    return null;
  };
  // A link that would leave the engine's pages opens in the in-app browser
  // instead of taking the window away from MedSearch. (Toga's navigation
  // hook would do this, but it re-loads every page it approves.)
  document.addEventListener('click', function (e) {
    var a = e.target && e.target.closest ? e.target.closest('a[href]') : null;
    if (!a) return;
    var href = a.href || '';
    if (/^https?:/i.test(href) && href.indexOf(location.origin) !== 0) {
      e.preventDefault();
      post({cmd: 'open', url: href, title: (a.textContent || '').trim()});
    }
  }, true);
  // Errors, questions and sharing as the system's own (his ask, 20 Oct:
  // errors and warnings as Liquid Glass popups, not whole screens). app.js
  // calls these when they are here; a question's answer comes back through
  // __msAnswer, as the page's own dialog would have given it.
  var asks = {}, askId = 0;
  window.__msNative = {
    alert: function (title, text) {
      return post({cmd: 'alert', title: String(title || ''), text: String(text || '')});
    },
    ask: function (o) {
      o = o || {};
      var id = ++askId;
      return new Promise(function (resolve) {
        asks[id] = resolve;
        var sent = post({cmd: 'ask', id: id, title: String(o.title || ''), text: String(o.text || ''),
                         okLabel: String(o.okLabel || 'OK'), danger: !!o.danger,
                         input: o.input === undefined ? null : String(o.input)});
        if (!sent) { delete asks[id]; resolve(typeof _pageAsk === 'function' ? _pageAsk(o) : null); }
      });
    },
    // A choice among a few, as the system's action sheet: the index chosen,
    // or null. rect: the page's button it comes from (an iPad points at it).
    choose: function (title, text, options, rect) {
      var id = ++askId;
      return new Promise(function (resolve) {
        asks[id] = resolve;
        if (!post({cmd: 'choose', id: id, title: String(title || ''), text: String(text || ''),
                   options: (options || []).map(String), rect: rect || null})) { delete asks[id]; resolve(undefined); }
      });
    },
    // screen: whether a screen has the display as the toast is asked for, so
    // it takes the bottom (the bars are there) or the X's row (they're not).
    toast: function (text, kind) {
      return post({cmd: 'toast', text: String(text || ''), kind: String(kind || ''), screen: screenUp()});
    },
    share: function (url, title) {
      return post({cmd: 'share', url: String(url || ''), title: String(title || '')});
    },
    // The folder for exports and saved PDFs, picked in Files: true once one is.
    pickFolder: function () {
      var id = ++askId;
      return new Promise(function (resolve) {
        asks[id] = resolve;
        if (!post({cmd: 'pickFolder', id: id})) { delete asks[id]; resolve(false); }
      });
    }
  };
  window.__msAnswer = function (id, value) {
    var r = asks[id]; delete asks[id];
    if (r) r(value);
  };
  // The keyboard gone, the page back in place (with the native side's
  // UIKeyboardDidHide, page_back_in_place): once no field has the focus, and
  // when the visible viewport is full height again (21 Oct).
  document.addEventListener('focusout', function () {
    setTimeout(function () {
      var a = document.activeElement;
      if (!a || !/^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName)) window.scrollTo(0, 0);
    }, 120);
  });
  if (window.visualViewport) window.visualViewport.addEventListener('resize', function () {
    var v = window.visualViewport;
    if (v.height >= window.innerHeight - 1 && (v.offsetTop || window.scrollY)) window.scrollTo(0, 0);
  });
  // The native close button: whatever has the screen, closed.
  window.__msCloseAll = function () {
    try { if (typeof closeTopDialog === 'function' && closeTopDialog()) return; } catch (e) {}
    try { if (document.querySelector('.pdf-overlay.open') && typeof closePdf === 'function') { closePdf(); return; } } catch (e) {}
    // The page's own state, not the class: a sheet sliding out still has
    // .open, and a second tap on the X would have opened it again.
    try { if (typeof assistantOpen !== 'undefined' && assistantOpen && typeof toggleAssistant === 'function') { toggleAssistant(); return; } } catch (e) {}
    try { if (typeof synthesisOpen !== 'undefined' && synthesisOpen && typeof closeSynthesis === 'function') { closeSynthesis(); return; } } catch (e) {}
    try { if (typeof closePanels === 'function') closePanels(); } catch (e) {}
  };
  // One that is sliding out (.closing, app.js _sheetOut) counts as gone.
  function sheetUp() {
    return !!document.querySelector('.modal-overlay.open:not(:has(> .closing)), .pdf-overlay.open:not(:has(> .closing)), ' +
                                    '.assistant-panel.open:not(.closing), .synthesis-panel.open:not(.closing)');
  }
  function panelUp() { return !!document.querySelector('.dock-panel:not([hidden]):not(.closing)'); }
  function screenUp() { return sheetUp() || panelUp(); }
  // What the native chrome mirrors: the sources label, the query, the dock
  // button that is "on", and whether a sheet is open (the chrome steps aside).
  var last = {};
  function report() {
    var label = (document.getElementById('dockSourcesLabel') || {}).textContent || '';
    var input = document.getElementById('searchInput');
    var query = input ? input.value : '';
    var on = -1, hid = [];
    var btns = document.querySelectorAll('#dock .dock-btn');
    for (var i = 0; i < btns.length; i++) {
      if (on < 0 && btns[i].classList.contains('on')) on = i;
      if (btns[i].hidden) hid.push(i);
    }
    var sheet = sheetUp();
    var panel = panelUp();
    var now = {label: label, query: query, on: on, sheet: sheet, panel: panel, hidden: hid.join(',')};
    for (var k in now) if (now[k] !== last[k]) { post({cmd: 'state', state: now}); break; }
    last = now;
  }
  document.addEventListener('DOMContentLoaded', function () {
    report();
    new MutationObserver(function () { report(); }).observe(document.body,
      {subtree: true, attributes: true, childList: true, characterData: true,
       attributeFilter: ['class', 'hidden']});
    setInterval(report, 500);   // a typed or restored query changes no attribute
  });
})();
"""


class Splash:
    """Drawn by the app: a launch screen's image varies by device and iOS version."""

    SIDE = 320                       # points

    def __init__(self, window):
        UIView = ObjCClass("UIView")
        UIImageView = ObjCClass("UIImageView")
        UIImage = ObjCClass("UIImage")
        UIColor = ObjCClass("UIColor")
        self.view = UIView.alloc().initWithFrame(window.bounds)
        self.view.autoresizingMask = 2 | 16                     # width, height
        # app.css --bg, the same two colours as the launch screen's.
        dark = window.traitCollection.userInterfaceStyle == 2
        rgb = (0x1B, 0x1A, 0x17) if dark else (0xF9, 0xF8, 0xEF)
        self.view.backgroundColor = UIColor.colorWithRed_green_blue_alpha_(
            rgb[0] / 255, rgb[1] / 255, rgb[2] / 255, 1.0)
        path = str(Path(__file__).resolve().parent / "resources" / "opening.png")
        image = UIImage.imageWithContentsOfFile_(path)
        if image is not None:
            b = window.bounds
            art = UIImageView.alloc().initWithImage_(image)
            art.contentMode = 1                                   # aspect fit
            art.frame = CGRectMake((b.size.width - self.SIDE) / 2,
                                   (b.size.height - self.SIDE) / 2, self.SIDE, self.SIDE)
            art.autoresizingMask = 1 | 4 | 8 | 32                 # flexible margins
            self.view.addSubview_(art)
        window.addSubview_(self.view)
        self.ended = False

    def end(self, loop):
        if self.ended:
            return
        self.ended = True
        UIView = ObjCClass("UIView")
        view = self.view

        def fade() -> None:
            view.alpha = 0.0

        try:
            UIView.animateWithDuration(0.4, animations=Block(fade))
        except Exception:
            fade()
        loop.call_later(0.45, view.removeFromSuperview)


class LifecycleObserver(NSObject):
    @objc_method
    def becameActive_(self, note) -> None:
        if _SHELL is not None:
            _SHELL.check_engine()

    @objc_method
    def keyboardHid_(self, note) -> None:
        if _SHELL is not None:
            _SHELL.page_back_in_place()


class MedSearchBridge(NSObject):
    @objc_method
    def userContentController_didReceiveScriptMessage_(self, controller, message) -> None:
        try:
            body = py_from_ns(message.body)
        except Exception:
            body = None
        if not isinstance(body, dict):
            return
        cmd = str(body.get("cmd", ""))
        if _SHELL is None:
            return
        if cmd == "open":
            _SHELL.open_in_browser(str(body.get("url", "")), str(body.get("title", "")))
        elif cmd == "state":
            _SHELL.page_state(body.get("state") or {})
        elif cmd == "ready":
            _SHELL.page_is_ready()
        elif cmd == "log":
            print(f"page: {body.get('text', '')}")
        elif cmd == "alert":
            _SHELL.show_alert(str(body.get("title", "")), str(body.get("text", "")))
        elif cmd == "ask":
            _SHELL.show_ask(body)
        elif cmd == "choose":
            _SHELL.show_choice(body)
        elif cmd == "toast":
            _SHELL.show_toast(str(body.get("text", "")), str(body.get("kind", "")), bool(body.get("screen")))
        elif cmd == "share":
            _SHELL.share(str(body.get("url", "")), str(body.get("title", "")))
        elif cmd == "pickFolder":
            _SHELL.pick_export_folder(int(body.get("id", 0) or 0))


class MedSearch(toga.App):
    def startup(self):
        global _SHELL
        _SHELL = self
        self.origin = ""
        # MEDSEARCH_SELFTEST=hold: ten seconds of launch screen, for a screenshot.
        if os.environ.get("MEDSEARCH_SELFTEST") == "hold":
            time.sleep(10)

        self.web = toga.WebView(style=Pack(flex=1))
        box = toga.Box(children=[self.web], style=Pack(direction=COLUMN))
        # Not a MainWindow: that adds a navigation bar.
        self.main_window = toga.Window(title=self.formal_name)
        self.main_window.content = box
        self.main_window.show()
        self._take_the_whole_screen()
        self._follow_appearance()
        self._install_page_bridge()
        # The page scrolls inside itself; this scroller would drag the whole page.
        try:
            sv = self.web._impl.native.scrollView
            sv.scrollEnabled = False
            sv.bounces = False
        except Exception as e:
            print(f"MedSearch iOS: the web view's scroller stays ({e})")
        self.chrome = None
        self._alert_blocks = {}       # question id -> (blocks, alert)
        try:
            from medsearch.chrome import NativeChrome
            native = self.main_window._impl.native
            self.chrome = NativeChrome(native, self._run_js, wide=native.bounds.size.width > 700)
        except Exception as e:
            import traceback
            traceback.print_exc()
            print(f"MedSearch iOS: the native chrome did not build ({e}); the page's own bars stay")
            self._no_native_chrome = True
        self.splash = None
        try:
            self.splash = Splash(self.main_window._impl.native)
            # The splash leaves even if the page never reports, so an error under it shows.
            self.loop.call_later(15, self.page_is_ready)
        except Exception as e:
            print(f"MedSearch iOS: no splash ({e})")

        try:
            self.engine_server, _token = start_engine()
            port = self.engine_server.port
            self._hear_appearance()
        except Exception as e:
            import traceback
            traceback.print_exc()
            self._show_failure("MedSearch could not start", str(e))
            return
        self.origin = f"http://127.0.0.1:{port}"
        self._watch_lifecycle()
        # MEDSEARCH_SELFTEST=restart: a closed server and a held port, as after a suspension.
        if os.environ.get("MEDSEARCH_SELFTEST") == "restart":
            def drop():
                time.sleep(12)
                srv = self.engine_server.srv
                srv.shutdown()
                srv.server_close()
                self._squatter = socket.socket()
                self._squatter.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                self._squatter.bind(("127.0.0.1", self.engine_server.port))
                self._squatter.listen(1)
                print("MedSearch iOS: selftest dropped the engine")
                self.loop.call_soon_threadsafe(self.check_engine)
            threading.Thread(target=drop, daemon=True).start()

        # MEDSEARCH_SELFTEST=keyboard: tests the handler only; a simulator never shows the shifted page.
        if os.environ.get("MEDSEARCH_SELFTEST") == "keyboard":
            def lift() -> None:
                from rubicon.objc.types import CGPoint
                self.web._impl.native.scrollView.setContentOffset_animated_(CGPoint(0, 44), False)
                print("MedSearch iOS: selftest lifted the page 44 pt")

            def hide() -> None:
                ObjCClass("NSNotificationCenter").defaultCenter.postNotificationName_object_(
                    "UIKeyboardDidHideNotification", None)
            self.loop.call_later(14, lift)
            self.loop.call_later(18, hide)

        def open_when_ready():
            up = wait_until_up(port)

            def show():
                if up:
                    self.web.url = f"{self.origin}/{_opening_query()}"
                    if getattr(self, "_no_native_chrome", False):
                        self.loop.call_later(3, lambda: self._run_js(
                            "document.documentElement.classList.remove('native-chrome')"))
                else:
                    self._show_failure("MedSearch's engine did not answer",
                                       "Close MedSearch and open it again.")
            self.loop.call_soon_threadsafe(show)

            # MEDSEARCH_SELFTEST_JS: script run in the page once it is up.
            js = os.environ.get("MEDSEARCH_SELFTEST_JS", "")
            if up and js:
                time.sleep(10)
                self.loop.call_soon_threadsafe(lambda: self.web.evaluate_javascript(js))

        threading.Thread(target=open_when_ready, daemon=True).start()

    # ── page bridge ──
    def _install_page_bridge(self):
        try:
            WKUserScript = ObjCClass("WKUserScript")
            controller = self.web._impl.native.configuration.userContentController
            self._bridge = MedSearchBridge.alloc().init()
            controller.addScriptMessageHandler_name_(self._bridge, "medsearch")
            script = WKUserScript.alloc().initWithSource_injectionTime_forMainFrameOnly_(
                _PAGE_BRIDGE_JS, 0, True)   # 0: at document start
            controller.addUserScript_(script)
        except Exception as e:
            print(f"MedSearch iOS: the page bridge did not install ({e})")

    def _run_js(self, script: str):
        try:
            self.web.evaluate_javascript(script)
        except Exception as e:
            print(f"MedSearch iOS: script to the page failed ({e})")

    def page_is_ready(self):
        if self.splash is not None:
            self.splash.end(self.loop)
        if self.chrome is not None:
            self.chrome.tell_page_insets()      # a new page has not heard them
        # For the log: should match the page's env() insets.
        try:
            f = self.web._impl.native.frame
            w = self.main_window._impl.native
            ins = w.safeAreaInsets
            print(f"page: web view at y={f.origin.y:.0f} h={f.size.height:.0f} of window h={w.bounds.size.height:.0f}; "
                  f"safe areas top={ins.top:.0f} bottom={ins.bottom:.0f}")
        except Exception:
            pass

    def page_state(self, state: dict):
        if self.chrome is None:
            return
        try:
            self.chrome.set_sources_label(str(state.get("label", "")))
            self.chrome.set_query(str(state.get("query", "")))
            self.chrome.set_dock_on(int(state.get("on", -1)))
            hidden = str(state.get("hidden", "") or "")
            self.chrome.set_dock_hidden({int(x) for x in hidden.split(",") if x.strip().isdigit()})
            self.chrome.set_open(bool(state.get("sheet")) or bool(state.get("panel")))
            self._log_presented()
        except Exception as e:
            print(f"MedSearch iOS: chrome state failed ({e})")

    def _log_presented(self):
        """Logs what is presented over the page."""
        try:
            root = self.main_window._impl.native.rootViewController
            p = root.presentedViewController
            chain = []
            while p is not None:
                chain.append(str(p.objCClass.name))
                p = p.presentedViewController
            if chain or getattr(self, "_last_presented", None):
                print(f"MedSearch iOS: presented over the page: {chain or 'nothing'}")
            self._last_presented = chain
        except Exception as e:
            print(f"MedSearch iOS: presented check failed ({e})")

    def open_in_browser(self, url: str, title: str):
        """SFSafariViewController shows only http(s)."""
        if not url.lower().startswith(("http://", "https://")):
            print(f"MedSearch iOS: not a web address, not opened: {url[:80]}")
            return
        try:
            load_library("SafariServices")
            SFSafariViewController = ObjCClass("SFSafariViewController")
            NSURL = ObjCClass("NSURL")
            nsurl = NSURL.URLWithString_(url)
            if nsurl is None:
                return
            vc = SFSafariViewController.alloc().initWithURL_(nsurl)
            vc.dismissButtonStyle = 1    # "Close"
            top = self.main_window._impl.native.rootViewController
            while top.presentedViewController is not None:
                top = top.presentedViewController
            top.presentViewController_animated_completion_(vc, True, None)
        except Exception as e:
            print(f"MedSearch iOS: the in-app browser did not open ({e})")

    def check_engine(self):
        """Off the main thread; serves again if /ping does not answer."""
        server = getattr(self, "engine_server", None)
        if server is None or not self.origin:
            return

        def check():
            if wait_until_up(server.port, timeout=1.5):
                return
            print("MedSearch iOS: the engine did not answer on return; serving it again")
            try:
                moved = server.restart()
            except Exception as e:
                print(f"MedSearch iOS: the engine could not be served again ({e})")
                return
            if not wait_until_up(server.port, timeout=5):
                print("MedSearch iOS: the engine still does not answer")
                return
            print(f"MedSearch iOS: the engine answers again on port {server.port}")
            if moved:
                def reload():
                    self.origin = f"http://127.0.0.1:{server.port}"
                    self.web.url = f"{self.origin}/"
                self.loop.call_soon_threadsafe(reload)

        threading.Thread(target=check, name="medsearch-engine-check", daemon=True).start()

    def _watch_lifecycle(self):
        try:
            NSNotificationCenter = ObjCClass("NSNotificationCenter")
            self._life = LifecycleObserver.alloc().init()
            NSNotificationCenter.defaultCenter.addObserver_selector_name_object_(
                self._life, SEL("becameActive:"), "UIApplicationDidBecomeActiveNotification", None)
            NSNotificationCenter.defaultCenter.addObserver_selector_name_object_(
                self._life, SEL("keyboardHid:"), "UIKeyboardDidHideNotification", None)
        except Exception as e:
            print(f"MedSearch iOS: the engine is not checked on return ({e})")

    def _apply_appearance(self, value: str) -> None:
        style = {"light": 1, "dark": 2}.get(value, 0)        # UIUserInterfaceStyle; 0 follows the system
        try:
            self.main_window._impl.native.overrideUserInterfaceStyle = style
        except Exception as e:
            print(f"MedSearch iOS: appearance not applied ({e})")

    def _follow_appearance(self):
        """Read from the config file: the engine is not running yet."""
        try:
            path = Path.home() / "Library" / "Application Support" / "MedSearch" / "config.json"
            value = json.loads(path.read_text()).get("appearance", "system")
        except Exception:
            value = "system"
        self._apply_appearance(value)

    def _hear_appearance(self):
        """The engine calls this hook from its request thread."""
        import app as engine
        engine.APPEARANCE_HOOK = lambda value: self.loop.call_soon_threadsafe(self._apply_appearance, value)

    def page_back_in_place(self):
        """iOS moves the web view's content up for the keyboard and may leave it there."""
        try:
            from rubicon.objc.types import CGPoint
            sv = self.web._impl.native.scrollView
            off = sv.contentOffset
            if abs(off.y) > 0.5 or abs(off.x) > 0.5:
                print(f"MedSearch iOS: the keyboard left the page {off.y:.0f} pt up; put back")
                sv.setContentOffset_animated_(CGPoint(0, 0), True)
        except Exception as e:
            print(f"MedSearch iOS: the page was not put back after the keyboard ({e})")
        # WebKit can leave the visible part offset from fixed elements.
        self._run_js("window.scrollTo(0, 0)")

    def _show_failure(self, title: str, detail: str):
        """An error page, with the native bars and splash out of its way."""
        import html
        if self.splash is not None:
            self.splash.end(self.loop)
        if self.chrome is not None:
            for v in (self.chrome.search, self.chrome.dock, self.chrome.sources, self.chrome.close):
                v.hidden = True
        self.web.set_content("about:blank",
            '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">'
            '<body style="font-family:-apple-system,sans-serif;padding:calc(env(safe-area-inset-top) + 24px) 20px 24px">'
            f"<h2>{html.escape(title)}</h2><pre style=\"white-space:pre-wrap\">{html.escape(detail)}</pre></body>")

    # ── alert and share sheet ──
    def _top_controller(self):
        top = self.main_window._impl.native.rootViewController
        while top.presentedViewController is not None:
            top = top.presentedViewController
        return top

    def show_alert(self, title: str, text: str):
        """Falls back to the page's own dialog."""
        try:
            UIAlertController = ObjCClass("UIAlertController")
            UIAlertAction = ObjCClass("UIAlertAction")
            alert = UIAlertController.alertControllerWithTitle_message_preferredStyle_(
                title or None, text or None, 1)                       # 1: alert
            alert.addAction_(UIAlertAction.actionWithTitle_style_handler_("OK", 0, None))
            self._top_controller().presentViewController_animated_completion_(alert, True, None)
        except Exception as e:
            print(f"MedSearch iOS: the system alert did not show ({e}); the page's own does")
            self._run_js(f"_pageFail({json.dumps(text)}, {json.dumps(title)})")

    def show_toast(self, text: str, kind: str, screen: bool = False):
        if self.chrome is not None:
            try:
                self.chrome.show_toast(text, kind, self.loop.call_later, screen)
                return
            except Exception as e:
                print(f"MedSearch iOS: the native toast did not show ({e}); the page's own does")
        self._run_js(f"_pageToast({json.dumps(text)}, {json.dumps(kind)})")

    def show_ask(self, body: dict):
        """Answers the page with the text or true for OK, null for Cancel."""
        try:
            qid = int(body.get("id", 0))
        except Exception:
            return
        title = str(body.get("title", "") or "")
        text = str(body.get("text", "") or "")
        ok_label = str(body.get("okLabel", "") or "OK")
        danger = bool(body.get("danger"))
        start = body.get("input")
        has_input = start is not None

        def answer(value):
            self._alert_blocks.pop(qid, None)
            self._run_js(f"window.__msAnswer && window.__msAnswer({qid}, {json.dumps(value)})")

        try:
            from rubicon.objc.runtime import objc_id
            UIAlertController = ObjCClass("UIAlertController")
            UIAlertAction = ObjCClass("UIAlertAction")
            alert = UIAlertController.alertControllerWithTitle_message_preferredStyle_(
                title or None, text or None, 1)
            if has_input:
                alert.addTextFieldWithConfigurationHandler_(None)
                alert.textFields.objectAtIndex_(0).text = str(start)

            def on_cancel(_action) -> None:
                answer(None)

            def on_ok(_action) -> None:
                if has_input:
                    field = alert.textFields.objectAtIndex_(0)
                    answer(str(field.text or ""))
                else:
                    answer(True)

            # rubicon: keep the blocks alive until answered, or their callables can go.
            blocks = (Block(on_cancel, None, objc_id), Block(on_ok, None, objc_id))
            self._alert_blocks[qid] = (blocks, alert)
            cancel = UIAlertAction.actionWithTitle_style_handler_("Cancel", 1, blocks[0])     # 1: cancel
            ok = UIAlertAction.actionWithTitle_style_handler_(ok_label, 2 if danger else 0, blocks[1])
            alert.addAction_(cancel)
            alert.addAction_(ok)
            alert.preferredAction = ok
            self._top_controller().presentViewController_animated_completion_(alert, True, None)
        except Exception as e:
            print(f"MedSearch iOS: the system alert did not show ({e}); the page's own asks")
            self._alert_blocks.pop(qid, None)
            o = {"title": title, "text": text, "okLabel": ok_label, "danger": danger}
            if has_input:
                o["input"] = str(start)
            self._run_js(f"_pageAsk({json.dumps(o)}).then(function (v) {{ window.__msAnswer({qid}, v); }})")

    def show_choice(self, body: dict):
        """Answers the chosen index, null for Cancel, undefined if the sheet could not show."""
        try:
            qid = int(body.get("id", 0))
        except Exception:
            return
        options = [str(o) for o in (body.get("options") or [])]

        def answer(value):
            self._alert_blocks.pop(qid, None)
            self._run_js(f"window.__msAnswer && window.__msAnswer({qid}, {json.dumps(value)})")

        try:
            from rubicon.objc.runtime import objc_id
            from rubicon.objc.types import CGRectMake
            UIAlertController = ObjCClass("UIAlertController")
            UIAlertAction = ObjCClass("UIAlertAction")
            sheet = UIAlertController.alertControllerWithTitle_message_preferredStyle_(
                str(body.get("title") or "") or None, str(body.get("text") or "") or None, 0)   # 0: action sheet

            def chose(i):
                def handler(_action) -> None:
                    answer(i)
                return handler

            def on_cancel(_action) -> None:
                answer(None)

            blocks = [Block(chose(i), None, objc_id) for i in range(len(options))]
            blocks.append(Block(on_cancel, None, objc_id))
            self._alert_blocks[qid] = (blocks, sheet)
            for i, label in enumerate(options):
                sheet.addAction_(UIAlertAction.actionWithTitle_style_handler_(label, 0, blocks[i]))
            sheet.addAction_(UIAlertAction.actionWithTitle_style_handler_("Cancel", 1, blocks[-1]))
            # On an iPad the sheet is a popover and needs an anchor.
            pop = sheet.popoverPresentationController
            if pop is not None:
                window = self.main_window._impl.native
                r = body.get("rect") or {}
                pop.sourceView = window
                if r:
                    pop.sourceRect = CGRectMake(float(r.get("x", 0)), float(r.get("y", 0)),
                                                float(r.get("w", 1)), float(r.get("h", 1)))
                else:
                    b = window.bounds
                    pop.sourceRect = CGRectMake(b.size.width / 2, b.size.height / 2, 1, 1)
            self._top_controller().presentViewController_animated_completion_(sheet, True, None)
        except Exception as e:
            print(f"MedSearch iOS: the action sheet did not show ({e}); the page's own menu does")
            self._alert_blocks.pop(qid, None)
            self._run_js(f"window.__msAnswer && window.__msAnswer({qid}, undefined)")

    def pick_export_folder(self, qid: int):
        """The picked folder is where exports and saved PDFs go from then on."""
        from medsearch import exports

        def picked(url):
            # The folder's name once kept, else false.
            ok = False
            print(f"MedSearch iOS: folder picker answered: {url.path if url is not None else 'cancelled'}")
            if url is not None:
                try:
                    if exports.remember(url, self._engine_data_dir()):
                        ok = str(url.lastPathComponent) or True
                except Exception as e:
                    print(f"MedSearch iOS: the folder was not kept ({e})")
            self._run_js(f"window.__msAnswer && window.__msAnswer({qid}, {json.dumps(ok)})")

        try:
            if getattr(self, "_folder_delegate", None) is None:
                self._folder_delegate = exports.FolderPickerDelegate.alloc().init()
            picker = exports.folder_picker(self._folder_delegate, picked)
            self._top_controller().presentViewController_animated_completion_(picker, True, None)
        except Exception as e:
            print(f"MedSearch iOS: the folder picker did not open ({e})")
            picked(None)

    def _engine_data_dir(self):
        import app as engine
        return engine.CONFIG_DIR

    def share(self, url: str, title: str):
        """The link alone: Zotero's extension is not offered when text comes with it."""
        if not url.lower().startswith(("http://", "https://")):
            return
        try:
            NSURL = ObjCClass("NSURL")
            NSArray = ObjCClass("NSArray")
            UIActivityViewController = ObjCClass("UIActivityViewController")
            nsurl = NSURL.URLWithString_(url)
            if nsurl is None:
                return
            sheet = UIActivityViewController.alloc().initWithActivityItems_applicationActivities_(
                NSArray.arrayWithObject_(nsurl), None)
            # On an iPad the sheet is a popover: with no anchor, presenting it raises.
            pop = sheet.popoverPresentationController
            if pop is not None:
                window = self.main_window._impl.native
                b = window.bounds
                pop.sourceView = window
                pop.sourceRect = CGRectMake(b.size.width / 2, b.size.height / 2, 1, 1)
                pop.permittedArrowDirections = 0
            self._top_controller().presentViewController_animated_completion_(sheet, True, None)
        except Exception as e:
            print(f"MedSearch iOS: the share sheet did not open ({e})")
            self._run_js("_pageFail('Sharing did not open.', \"Couldn't do that\")")

    def _take_the_whole_screen(self):
        """Toga recomputes the top inset on every layout, so its handler is replaced."""
        impl = self.main_window._impl
        try:
            def content_native_layout(container, _impl=impl, _app=self):
                container.top_inset = 0
                _impl.notify_resize(container)
                if getattr(_app, "chrome", None) is not None:
                    try:
                        _app.chrome.layout()
                    except Exception as e:
                        print(f"MedSearch iOS: chrome layout failed ({e})")
            # The container keeps its own reference to the handler.
            impl.container.on_native_layout = content_native_layout
            impl.content_native_layout = content_native_layout
            impl.container.top_inset = 0
        except Exception as e:
            print(f"MedSearch iOS: status bar inset left to Toga ({e})")


class _Tee:
    """Also writes the app's messages to shell.log, started afresh at launch once over 512 KB."""

    def __init__(self, stream, path):
        self.stream, self.path = stream, path

    def write(self, text):
        try:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(text)
        except Exception:
            pass
        return self.stream.write(text)

    def flush(self):
        self.stream.flush()

    def __getattr__(self, name):
        return getattr(self.stream, name)


def _log_to_file():
    try:
        folder = Path.home() / "Library" / "Application Support" / "MedSearch"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "shell.log"
        if path.exists() and path.stat().st_size > 512 * 1024:
            path.unlink()
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"\n── launch {time.strftime('%Y-%m-%d %H:%M:%S')} ──\n")
        sys.stdout = _Tee(sys.stdout, path)
        sys.stderr = _Tee(sys.stderr, path)
    except Exception as e:
        print(f"MedSearch iOS: no log file ({e})")


def main():
    _log_to_file()
    return MedSearch()
