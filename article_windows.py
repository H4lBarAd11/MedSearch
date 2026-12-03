# MedSearch — what an article window does with new tabs and files.
# Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
"""New tabs and files in article windows: kept in MedSearch, with the library sign-in.
WebKit must get the window it asked for: Ovid refuses its PDF to one without the page as opener."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

PDF_MAGIC = b"%PDF-"
#: Marks the windows MedSearch builds itself; statusbar.py counts them as open.
WINDOW_ID = "medsearch.article"


def safe_name(suggested: str) -> str:
    # By hand: Windows' path rules would read "a:" in "a:b.pdf" as a drive.
    name = (suggested or "").replace("\\", "/").rsplit("/", 1)[-1].strip().lstrip(".")
    name = "".join(c for c in name if c >= " " and c not in ':/"')
    if os.name == "nt":
        # Characters Windows forbids in a file name, and at its end.
        name = "".join(c for c in name if c not in '<>|?*').rstrip(". ")
    return name or "download"


def free_path(folder: Path, name: str) -> Path:
    """A path not taken yet: a download never replaces a file."""
    path = folder / name
    stem, ext = os.path.splitext(name)
    n = 2
    while path.exists():
        path = folder / f"{stem} ({n}){ext}"
        n += 1
    return path


def is_pdf(path: Path) -> bool:
    try:
        with open(path, "rb") as fh:
            return fh.read(len(PDF_MAGIC)) == PDF_MAGIC
    except OSError:
        return False


def finished(path: Path) -> tuple[Path, bool]:
    """(path, is PDF). Security: only a PDF is opened; any other file is only shown in its folder."""
    pdf = is_pdf(path)
    if pdf and path.suffix.lower() != ".pdf":
        target = free_path(path.parent, path.name + ".pdf")
        try:
            path.rename(target)
            path = target
        except OSError:
            pass
    return path, pdf


def loads_in_place(url: str) -> bool:
    """Content that exists only for the page that made it."""
    return url.lower().startswith(("blob:", "data:"))


def stays_on_page(current: str, target: str) -> bool:
    """Same server only, or a PDF could replace MedSearch in its window; the first load is free."""
    from urllib.parse import urlsplit
    here, there = urlsplit(current or ""), urlsplit(target or "")
    if here.scheme not in ("http", "https"):
        return True
    return (there.scheme, there.hostname, there.port) == (here.scheme, here.hostname, here.port)


def log_address(url) -> str:
    """The address without query, fragment and ;params, which can carry sessions: logs get shared."""
    return re.split(r"[?#;]", str(url or ""), maxsplit=1)[0][:60]


def install(is_article, on_page=None, downloads=None, reveal=None,
            open_file=None, fail=None, present=None) -> None:
    """Make every article window pywebview builds from now on keep its new tabs and files.
    `on_page(web)` runs on each loaded page; the other arguments are for the tests."""
    import objc
    import WebKit
    from AppKit import NSAlert, NSApplication, NSBackingStoreBuffered, NSWindow, NSWorkspace
    from Foundation import NSMakeRect, NSObject, NSURL
    from webview.platforms.cocoa import BrowserView

    base = BrowserView.BrowserDelegate
    folder = Path(downloads) if downloads else Path.home() / "Downloads"
    reveal = reveal or (lambda p: NSWorkspace.sharedWorkspace()
                        .activateFileViewerSelectingURLs_([NSURL.fileURLWithPath_(str(p))]))
    open_file = open_file or (lambda p: NSWorkspace.sharedWorkspace()
                              .openURL_(NSURL.fileURLWithPath_(str(p))))
    as_download = getattr(WebKit, "WKNavigationResponsePolicyDownload", None)   # macOS 11.3+

    def tell(window, reason):
        alert = NSAlert.alloc().init()
        alert.setMessageText_("The file couldn't be downloaded")
        alert.setInformativeText_(reason)
        if window is not None:
            alert.beginSheetModalForWindow_completionHandler_(window, None)
        else:
            alert.runModal()
    fail = fail or tell
    keep = set()
    def article(web):
        inst = BrowserView.get_instance("webview", web)
        return inst is not None and bool(is_article(inst.pywebview_window))

    class Download(NSObject):
        def download_decideDestinationUsingResponse_suggestedFilename_completionHandler_(
                self, download, response, suggested, handler):
            try:
                folder.mkdir(parents=True, exist_ok=True)
                self.path = free_path(folder, safe_name(str(suggested or "")))
                handler(NSURL.fileURLWithPath_(str(self.path)))
            except Exception as e:
                print(f"  (download not saved: {e})")
                self.path = None
                handler(None)

        def downloadDidFinish_(self, download):
            keep.discard(self)
            if getattr(self, "path", None) is None:
                return
            path, pdf = finished(self.path)
            try:
                (open_file if pdf else reveal)(path)
            except Exception as e:
                print(f"  (download saved to {path}, not opened: {e})")

        def download_didFailWithError_resumeData_(self, download, error, resume):
            keep.discard(self)
            # A partial file is of no use.
            path = getattr(self, "path", None)
            if path is not None:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
            web = download.webView() if hasattr(download, "webView") else None
            reason = str(error.localizedDescription()) if error is not None else "unknown reason"
            print(f"  (download failed: {reason})")
            try:
                fail(web.window() if web is not None else None, reason)
            except Exception:
                pass

    def attach(download):
        d = Download.alloc().init()
        keep.add(d)
        download.setDelegate_(d)

    def show(window):
        window.makeKeyAndOrderFront_(None)
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
    present = present or show
    windows = set()

    def new_tab(web, config, action):
        request = action.request()
        url = str(request.URL().absoluteString() or "") if request.URL() else ""
        if loads_in_place(url):
            # WebKit ignores a blob address loaded from outside the page.
            web.evaluateJavaScript_completionHandler_(
                "location.assign(%s)" % json.dumps(url), None)
            return None
        return own_window(web, config)

    def own_window(opener, config):
        """Built on WebKit's own configuration, so opener and sign-in are kept."""
        window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, 1100, 860), 1 | 2 | 4 | 8, NSBackingStoreBuffered, False)
        window.setReleasedWhenClosed_(False)
        window.setTitle_("MedSearch — Article")
        window.setMinSize_((800, 600))
        window.setIdentifier_(WINDOW_ID)
        there = opener.window() if opener is not None else None
        if there is not None:
            f = there.frame()
            window.cascadeTopLeftFromPoint_((f.origin.x, f.origin.y + f.size.height))
        else:
            window.center()
        web = WebKit.WKWebView.alloc().initWithFrame_configuration_(
            window.contentView().bounds(), config)
        web.setAutoresizingMask_(2 | 16)
        pages, closer = OwnPages.alloc().init(), Closer.alloc().init()
        web.setNavigationDelegate_(pages)
        web.setUIDelegate_(pages)
        window.setContentView_(web)
        window.setDelegate_(closer)
        closer.held = (window, web, pages, closer)
        windows.add(closer.held)
        present(window)
        return web

    class Closer(NSObject):
        def windowWillClose_(self, note):
            held = getattr(self, "held", None)
            if held is not None:
                windows.discard(held)
                held[1].setNavigationDelegate_(None)
                held[1].setUIDelegate_(None)

    class OwnPages(NSObject):
        def webView_decidePolicyForNavigationAction_decisionHandler_(self, web, action, handler):
            handler(WebKit.WKNavigationActionPolicyAllow)

        def webView_decidePolicyForNavigationResponse_decisionHandler_(self, web, response, handler):
            if response.canShowMIMEType():
                handler(WebKit.WKNavigationResponsePolicyAllow)
            elif as_download is not None:
                handler(as_download)
            else:
                handler(WebKit.WKNavigationResponsePolicyCancel)

        def webView_navigationResponse_didBecomeDownload_(self, web, response, download):
            attach(download)

        def webView_createWebViewWithConfiguration_forNavigationAction_windowFeatures_(
                self, web, config, action, features):
            return new_tab(web, config, action)

        def webView_didFinishNavigation_(self, web, nav):
            if on_page is not None:
                try:
                    on_page(web)
                except Exception as e:
                    print(f"  (sign-in fill skipped: {e})")

        def webViewWebContentProcessDidTerminate_(self, web):
            web.reload()

        def webViewDidClose_(self, web):
            if web.window() is not None:
                web.window().close()

        def webView_runJavaScriptAlertPanelWithMessage_initiatedByFrame_completionHandler_(
                self, web, message, frame, handler):
            alert = NSAlert.alloc().init()
            alert.setMessageText_(str(message))
            alert.runModal()
            handler()

        def webView_runJavaScriptConfirmPanelWithMessage_initiatedByFrame_completionHandler_(
                self, web, message, frame, handler):
            alert = NSAlert.alloc().init()
            alert.setMessageText_(str(message))
            alert.addButtonWithTitle_("OK")
            alert.addButtonWithTitle_("Cancel")
            handler(alert.runModal() == 1000)     # the first button

    class MedSearchArticleDelegate(base):
        def webView_decidePolicyForNavigationAction_decisionHandler_(self, web, action, handler):
            frame = action.targetFrame()
            if frame is not None and frame.isMainFrame() and not article(web):
                current = str(web.URL().absoluteString()) if web.URL() else ""
                target = str(action.request().URL().absoluteString() or "")
                if not stays_on_page(current, target):
                    print(f"  (MedSearch's window stays on its page, not {log_address(target)})")
                    handler(WebKit.WKNavigationActionPolicyCancel)
                    return
            objc.super(MedSearchArticleDelegate, self) \
                .webView_decidePolicyForNavigationAction_decisionHandler_(web, action, handler)

        def webView_createWebViewWithConfiguration_forNavigationAction_windowFeatures_(
                self, web, config, action, features):
            if not article(web):
                return objc.super(MedSearchArticleDelegate, self) \
                    .webView_createWebViewWithConfiguration_forNavigationAction_windowFeatures_(
                        web, config, action, features)
            return new_tab(web, config, action)

        def webView_decidePolicyForNavigationResponse_decisionHandler_(self, web, response, handler):
            if as_download is None or response.canShowMIMEType() or not article(web):
                return objc.super(MedSearchArticleDelegate, self) \
                    .webView_decidePolicyForNavigationResponse_decisionHandler_(web, response, handler)
            handler(as_download)

        def webView_navigationResponse_didBecomeDownload_(self, web, response, download):
            attach(download)

    BrowserView.BrowserDelegate = MedSearchArticleDelegate


# ── Windows ──
def interrupted_because(reason: str) -> str:
    """WebView2's reason in words: "NetworkFailed" gives "Network failed."."""
    words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", (reason or "").strip()).lower()
    return (words[:1].upper() + words[1:] + ".") if words else "It stopped for no given reason."


def install_windows(is_article, on_page=None, on_message=None, downloads=None,
                    reveal=None, open_file=None, fail=None) -> None:
    """install() for WebView2; `on_page` and `on_message` are the library sign-in's (signins.py)."""
    import subprocess

    import clr
    clr.AddReference("System.Windows.Forms")
    clr.AddReference("System.Drawing")
    import System.Windows.Forms as WinForms
    from System.Drawing import Size
    import webview.platforms.edgechromium as edge
    from Microsoft.Web.WebView2.Core import (CoreWebView2DownloadState,
                                             CoreWebView2ProcessFailedKind)
    from Microsoft.Web.WebView2.WinForms import WebView2

    base = edge.EdgeChrome
    folder = Path(downloads) if downloads else Path.home() / "Downloads"
    reveal = reveal or (lambda p: subprocess.Popen(["explorer", f"/select,{p}"]))
    open_file = open_file or (lambda p: os.startfile(str(p)))

    def tell(form, reason):
        WinForms.MessageBox.Show(form, reason, "The file couldn't be downloaded",
                                 WinForms.MessageBoxButtons.OK, WinForms.MessageBoxIcon.Warning)
    fail = fail or tell
    keep = set()
    windows = set()

    def download(args, form):
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path = free_path(folder, safe_name(Path(str(args.ResultFilePath or "")).name))
        except Exception as e:
            print(f"  (download not saved: {e})")
            args.Cancel = True
            return
        args.ResultFilePath = str(path)
        args.Handled = True
        op = args.DownloadOperation

        def changed(sender, _):
            state = op.State
            if state == CoreWebView2DownloadState.InProgress:
                return
            keep.discard(held)
            if state == CoreWebView2DownloadState.Completed:
                done, pdf = finished(path)
                try:
                    (open_file if pdf else reveal)(done)
                except Exception as e:
                    print(f"  (download saved to {done}, not opened: {e})")
                return
            # A partial file is of no use.
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
            reason = interrupted_because(str(op.InterruptReason))
            print(f"  (download failed: {reason})")
            try:
                fail(form, reason)
            except Exception:
                pass
        held = (op, changed)
        keep.add(held)
        op.StateChanged += changed

    def new_tab(core, args, form):
        url = str(args.Uri or "")
        if loads_in_place(url):
            # Only the page may open what it built.
            args.Handled = True
            core.ExecuteScriptAsync("location.assign(%s)" % json.dumps(url))
            return
        own_window(core, args, form)

    def own_window(opener, args, opener_form):
        """On the opener's own Edge environment, so opener and sign-in are kept.
        If this fails the request stays unhandled and Edge's own popup shows the page."""
        deferral = args.GetDeferral()
        form = WinForms.Form()
        form.Text = "MedSearch — Article"
        scale = _dpi_scale(opener_form)
        # Windows does not keep a window within the screen.
        area = WinForms.Screen.FromControl(opener_form).WorkingArea if opener_form else None
        width, height = int(1100 * scale), int(860 * scale)
        if area is not None:
            width, height = min(width, area.Width - 24), min(height, area.Height - 24)
        form.Size = Size(width, height)
        form.MinimumSize = Size(min(int(800 * scale), width), min(int(600 * scale), height))
        form.StartPosition = WinForms.FormStartPosition.WindowsDefaultLocation
        if opener_form is not None and opener_form.Icon is not None:
            form.Icon = opener_form.Icon
        web = WebView2()
        web.Dock = WinForms.DockStyle.Fill
        form.Controls.Add(web)
        held = (form, web)
        windows.add(held)

        def ready(sender, e):
            try:
                if not e.IsSuccess:
                    raise RuntimeError(str(e.InitializationException))
                core = web.CoreWebView2
                wire(core, form)
                ctrl_w_closes(web, form)
                args.NewWindow = core
                args.Handled = True
            except Exception as err:
                print(f"  (a new tab's window could not be built: {err})")
                form.Close()
            finally:
                deferral.Complete()

        def closed(sender, e):
            windows.discard(held)
            web.Dispose()
        web.CoreWebView2InitializationCompleted += ready
        form.FormClosed += closed
        form.Show()
        web.EnsureCoreWebView2Async(opener.Environment)

    def wire(core, form):
        core.NewWindowRequested += lambda s, a: new_tab(s, a, form)
        core.DownloadStarting += lambda s, a: download(a, form)
        core.WindowCloseRequested += lambda s, a: form.Close()

        def failed(s, a):
            if a.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessExited:
                s.Reload()
        core.ProcessFailed += failed
        if on_page is not None:
            core.NavigationCompleted += lambda s, a: _quietly(on_page, s)
        if on_message is not None:
            core.WebMessageReceived += lambda s, a: _quietly(on_message, s, a)

    class MedSearchArticleEdge(base):
        def on_webview_ready(self, sender, args):
            super().on_webview_ready(sender, args)
            if args.IsSuccess:
                ctrl_w_closes(self.webview, self.form)

        def on_navigation_start(self, sender, args):
            if not is_article(self.pywebview_window):
                current = str(sender.Source) if sender.Source is not None else ""
                target = str(args.Uri or "")
                if not stays_on_page(current, target):
                    print(f"  (MedSearch's window stays on its page, not {log_address(target)})")
                    args.Cancel = True
                    return
            super().on_navigation_start(sender, args)

        def on_new_window_request(self, sender, args):
            if not is_article(self.pywebview_window):
                return super().on_new_window_request(sender, args)
            new_tab(sender, args, self.form)

        def on_download_starting(self, sender, args):
            if not is_article(self.pywebview_window):
                return super().on_download_starting(sender, args)
            download(args, self.form)

    edge.EdgeChrome = MedSearchArticleEdge


VK_W = 0x57


def is_ctrl_w(key: int, keydown: bool, repeat: bool, ctrl: bool, shift: bool, alt: bool) -> bool:
    return key == VK_W and keydown and not repeat and ctrl and not shift and not alt


def ctrl_w_closes(web, form) -> None:
    """Asked of Edge's controller, which sees the key before the page or a PDF does.
    It is a private field of the control; closing waits until Edge has finished with the key."""
    try:
        import System
        import System.Windows.Forms as WinForms
        from System.Reflection import BindingFlags
        from Microsoft.Web.WebView2.Core import CoreWebView2KeyEventKind

        field = web.GetType().GetField("_coreWebView2Controller",
                                       BindingFlags.NonPublic | BindingFlags.Instance)
        controller = field.GetValue(web) if field is not None else None
        if controller is None:
            raise RuntimeError("no Edge controller")

        def pressed(sender, args):
            mods = WinForms.Control.ModifierKeys
            if is_ctrl_w(args.VirtualKey, args.KeyEventKind == CoreWebView2KeyEventKind.KeyDown,
                         bool(args.PhysicalKeyStatus.WasKeyDown),
                         mods.HasFlag(WinForms.Keys.Control), mods.HasFlag(WinForms.Keys.Shift),
                         mods.HasFlag(WinForms.Keys.Alt)):
                args.Handled = True
                form.BeginInvoke(System.Action(form.Close))
        controller.AcceleratorKeyPressed += pressed
    except Exception as e:
        print(f"  (Ctrl+W won't close this window: {e})")


def _dpi_scale(form) -> float:
    """Logical to physical pixels; 1.0 if unknown."""
    try:
        import ctypes
        return ctypes.windll.user32.GetDpiForWindow(form.Handle.ToInt64()) / 96 or 1.0
    except Exception:
        return 1.0


def _quietly(fn, *args):
    try:
        fn(*args)
    except Exception as e:
        print(f"  (sign-in skipped: {e})")
