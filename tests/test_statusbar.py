"""A real status item would show on the tester's own menu bar."""
import pytest

pytest.importorskip("AppKit", reason="the menu bar item is macOS only")
import statusbar as SB  # noqa: E402


class _Frame:
    def __init__(self, x): self.origin = type("o", (), {"x": x})()


class _Window:
    def __init__(self, visible=True, x=1113.0):
        self.visible, self._frame = visible, _Frame(x)
    def isVisible(self): return self.visible
    def frame(self): return self._frame


class _Button:
    def __init__(self, window): self._window = window
    def window(self): return self._window


class _Item:
    """Off the bar it still says it is visible; refused a slot, only x=0 tells."""
    def __init__(self, on_bar=True, x=1113.0): self.button_ = _Button(_Window(on_bar, x))
    def button(self): return self.button_
    def isVisible(self): return True
    def setVisible_(self, on): self.button_._window.visible = bool(on)
    def leave_the_bar(self): self.button_._window.visible = False
    def find_no_room(self): self.button_._window._frame.origin.x = 0


class _Host:
    def __init__(self, on_bar=True, x=1113.0):
        self.item, self.log_path = _Item(on_bar, x), None
        self._last_state, self._misses, self._noroom, self.rebuilds = None, 0, 0, 0
        self.lines, self.made = [], 0
        self._tucked, self.front = False, False

    on_the_bar = SB.StatusBar.on_the_bar
    _state = SB.StatusBar._state
    _x = SB.StatusBar._x
    _watch = SB.StatusBar._watch
    _try_again = SB.StatusBar._try_again
    _sync_item = SB.StatusBar._sync_item
    def _in_front(self): return self.front

    def _log(self, line): self.lines.append(line)
    def _make_item(self): self.made += 1; self.item = _Item(True)
    def _reseat(self, force=False):
        if force or not self.on_the_bar():
            self._make_item()


@pytest.fixture(autouse=True)
def no_scheduling(monkeypatch):
    monkeypatch.setattr(SB.AppHelper, "callLater", lambda *a, **k: None)
    monkeypatch.setattr(SB.AppHelper, "callAfter", lambda *a, **k: None)


def test_an_item_that_has_left_the_bar_is_recognised():
    host = _Host()
    assert host.on_the_bar() is True
    host.item.leave_the_bar()
    assert host.item.button() is not None
    assert host.item.isVisible() is True
    assert host.on_the_bar() is False


def test_the_item_is_put_back_after_it_goes():
    host = _Host()
    host._watch()
    assert host.made == 0
    host.item.leave_the_bar()
    host._watch()
    assert host.made == 0
    host._watch()
    assert host.made == 1 and host.on_the_bar() is True


def test_one_bad_check_alone_does_not_rebuild_it():
    """A display waking gives one miss; a rebuilt item can land elsewhere."""
    host = _Host()
    host.item.leave_the_bar()
    host._watch()
    host.item.button_._window.visible = True
    host._watch()
    assert host.made == 0


def test_it_stops_asking_rather_than_fight_a_full_bar():
    host = _Host()
    host.rebuilds = SB._REBUILD_LIMIT
    host.item.leave_the_bar()
    host._watch(); host._watch()
    assert host.made == 0
    assert any("leaving it be" in line for line in host.lines)


def test_what_it_writes_down_is_only_what_changed():
    host = _Host()
    host._watch(); host._watch(); host._watch()
    assert len(host.lines) == 1
    host.item.leave_the_bar()
    host._watch()
    assert len(host.lines) == 2 and "on bar=False" in host.lines[1]


def test_an_item_refused_a_slot_asks_again_and_gets_one():
    """macOS never returns to an item it refused a slot."""
    host = _Host(x=0)
    assert host.on_the_bar() is True
    host._watch()
    assert host.made == 0
    host._watch()
    assert host.made == 1
    assert host._x() > 0
    assert any("no slot (x=0)" in line for line in host.lines)


def test_the_first_reading_of_all_is_never_believed():
    """A new item reads x=0 until AppKit lays it out."""
    host = _Host(x=0)
    host._watch()
    assert host.made == 0
    host.item.button_._window._frame.origin.x = 1113
    host._watch()
    assert host.made == 0


# ── opening the app again while it runs

def test_a_reopen_event_shows_the_window():
    shown = []
    target = SB._Target.alloc().initWithHost_(type("Host", (), {"show": lambda self: shown.append(1)})())
    target.reopen_withReplyEvent_(None, None)
    assert shown == [1]


def test_the_handler_is_registered_for_the_reopen_event(monkeypatch):
    import Foundation
    calls = []

    class _Manager:
        @classmethod
        def sharedAppleEventManager(cls): return cls()
        def setEventHandler_andSelector_forEventClass_andEventID_(self, target, sel, cls, eid):
            calls.append((target, sel, cls, eid))

    # The name, not the class: an Objective-C class method cannot be patched.
    monkeypatch.setattr(Foundation, "NSAppleEventManager", _Manager)
    target = SB._Target.alloc().initWithHost_(object())
    SB._answer_reopen(target)
    # kCoreEventClass 'aevt' and kAEReopenApplication 'rapp', as four-char codes.
    assert calls == [(target, b"reopen:withReplyEvent:", 0x61657674, 0x72617070)]
    assert target.respondsToSelector_(b"reopen:withReplyEvent:")


# ── off the bar while MedSearch is the app in front

def test_the_icon_leaves_when_medsearch_is_in_front_and_returns_after():
    host = _Host()
    host.front = True;  host._sync_item()
    assert host._tucked and host.on_the_bar() is False
    host.front = False; host._sync_item()
    assert not host._tucked and host.on_the_bar() is True
    assert host.made == 0


def test_an_icon_away_on_purpose_is_not_rescued():
    host = _Host()
    host.front = True; host._sync_item()
    for _ in range(5):
        host._watch()
    assert host.made == 0 and host.lines == []


def test_a_refused_return_is_still_noticed():
    host = _Host()
    host.front = True;  host._sync_item()
    host.front = False; host._sync_item()
    host.item.find_no_room()
    host._watch(); host._watch()
    assert host.made == 1


# ── closing the window with the PDF viewer or a dialog open

class _Page:
    def __init__(self, answer=None, raises=False, delay=0.0):
        self.answer, self.raises, self.delay, self.asked = answer, raises, delay, []
    def evaluate_js(self, js):
        import time
        self.asked.append(js)
        if self.delay:
            time.sleep(self.delay)
        if self.raises:
            raise RuntimeError("the page is gone")
        return self.answer


class _Closer:
    closing = SB.StatusBar.closing
    _close_dialog_or_hide = SB.StatusBar._close_dialog_or_hide
    def __init__(self, page): self.window, self.hidden = page, 0
    def hide(self): self.hidden += 1


@pytest.fixture
def run_now(monkeypatch):
    monkeypatch.setattr(SB.AppHelper, "callAfter", lambda f, *a, **k: f(*a, **k))


def test_closing_with_a_dialog_open_closes_the_dialog_and_keeps_the_window(run_now):
    """The PDF viewer is a panel inside the window."""
    host = _Closer(_Page(answer=True))
    host._close_dialog_or_hide()
    assert host.hidden == 0
    assert "closeTopDialog()" in host.window.asked[0]


def test_closing_with_nothing_open_still_hides_the_window(run_now):
    host = _Closer(_Page(answer=False))
    host._close_dialog_or_hide()
    assert host.hidden == 1


@pytest.mark.parametrize("page", [
    _Page(answer=None),
    _Page(answer="true"),
    _Page(raises=True),
    _Page(answer=True, delay=SB._PAGE_ANSWER_WAIT + 0.5),
])
def test_a_page_that_does_not_say_yes_never_keeps_the_window_open(run_now, page):
    host = _Closer(page)
    host._close_dialog_or_hide()
    assert host.hidden == 1


def test_closing_refuses_the_close_and_asks_the_page_off_the_main_thread(run_now, monkeypatch):
    """evaluate_js waits for the main thread: asking in this handler would hang."""
    started = []

    class _Thread:
        def __init__(self, target, daemon=None): self.target = target
        def start(self): started.append(self.target)

    monkeypatch.setattr(SB.threading, "Thread", _Thread)
    host = _Closer(_Page(answer=True))
    assert host.closing() is False
    assert host.window.asked == []
    assert [t.__name__ for t in started] == ["_close_dialog_or_hide"]
    assert host.hidden == 0


def test_a_real_quit_is_never_held_up_by_the_page(run_now):
    """Logging out and shutting down ask every window."""
    host = _Closer(_Page(answer=True))

    def applicationShouldTerminate_():
        return host.closing()

    assert applicationShouldTerminate_() is True
    assert host.window.asked == [] and host.hidden == 0


class _AppWindow:
    def __init__(self, ident, visible): self._ident, self._visible = ident, visible
    def identifier(self): return self._ident
    def isVisible(self): return self._visible


class _Others:
    _other_windows_visible = SB.StatusBar._other_windows_visible
    window = object()


@pytest.mark.parametrize("windows,open_", [
    ([], False),
    ([_AppWindow("medsearch.article", True)], True),
    ([_AppWindow("medsearch.article", False)], False),
    ([_AppWindow(None, True), _AppWindow("other", True)], False),  # the status menu and the like
])
def test_a_window_medsearch_built_for_a_page_keeps_the_dock_icon(monkeypatch, windows, open_):
    import sys
    import types
    import AppKit
    import webview
    fake = types.ModuleType("webview.platforms.cocoa")
    fake.BrowserView = type("BrowserView", (), {"instances": {}})
    monkeypatch.setitem(sys.modules, "webview.platforms.cocoa", fake)  # no Dock icon here
    monkeypatch.setattr(webview, "windows", [], raising=False)
    monkeypatch.setattr(AppKit, "NSApp", type("App", (), {"windows": staticmethod(lambda: windows)})())
    assert _Others()._other_windows_visible() is open_
