# MedSearch — the splash.
# Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
"""The macOS splash and its hand-over to the main window, in Core Animation layers.
The real window is not resized: that would lay the page out on every frame."""
from __future__ import annotations

import math
import platform
import threading
import time

# ── drawing ──
# Icon units: a 1024 canvas, y down. Paths: ("M"|"L", x, y) and ("Q", cx, cy, x, y).
BOOK_W, TEXT_W, RING_W, HANDLE_W = 30, 22, 34, 44
RING = (648, 520, 96)                         # centre x, centre y, radius
HANDLE_END = (802, 674)

SAGE = (0x6E, 0x8B, 0x6E)                     # app.css --accent
CARAMEL = (0x9A, 0x66, 0x36)                  # app.css --yellow
HALO = (27, 26, 23)
HALO_ALPHA = 0.22
HALO_EXTRA = 20

#: Points, lines included.
WIDTH_PT = 480


def _page(side):
    outer = 512 + side * 262
    return [("M", 512, 322), ("Q", 512 + side * 150, 286, outer, 306),
            ("L", outer, 700), ("Q", 512 + side * 150, 690, 512, 726)]


def _ring():
    """Starts where the handle joins it."""
    cx, cy, r = RING
    steps = 120
    start = math.pi / 4
    pts = [(cx + r * math.cos(start + 2 * math.pi * i / steps),
            cy + r * math.sin(start + 2 * math.pi * i / steps)) for i in range(steps + 1)]
    return [("M", *pts[0])] + [("L", x, y) for x, y in pts[1:]]


def _handle():
    cx, cy, r = RING
    a = math.pi / 4
    return [("M", cx + r * math.cos(a), cy + r * math.sin(a)), ("L", *HANDLE_END)]


def _line(y, length):
    return [("M", 330, y), ("L", 330 + length, y)]


#: The pen's order; strokes in one entry are drawn together.
PHASES = [
    [(BOOK_W, SAGE, [("M", 512, 322), ("L", 512, 726)])],
    [(BOOK_W, SAGE, _page(-1)), (BOOK_W, SAGE, _page(1))],
    [(TEXT_W, SAGE, _line(404, 120))],
    [(TEXT_W, SAGE, _line(474, 120))],
    [(TEXT_W, SAGE, _line(544, 84))],
    [(RING_W, CARAMEL, _ring())],
    [(HANDLE_W, CARAMEL, _handle())],
]


def path_length(path) -> float:
    total, here = 0.0, (0.0, 0.0)
    for step in path:
        if step[0] == "M":
            here = step[1:]
        elif step[0] == "L":
            total += math.dist(here, step[1:])
            here = step[1:]
        else:
            (cx, cy, x, y), n, prev = step[1:], 64, here
            for i in range(1, n + 1):
                t = i / n
                p = ((1 - t) ** 2 * here[0] + 2 * (1 - t) * t * cx + t * t * x,
                     (1 - t) ** 2 * here[1] + 2 * (1 - t) * t * cy + t * t * y)
                total += math.dist(prev, p)
                prev = p
            here = (x, y)
    return total


def flatten(path, steps: int = 64) -> list:
    """Curves as straight pieces, for a renderer without curves (splash_win.py)."""
    pts, here = [], (0.0, 0.0)
    for step in path:
        if step[0] == "M":
            here = step[1:]
            pts.append(here)
        elif step[0] == "L":
            here = step[1:]
            pts.append(here)
        else:
            cx, cy, x, y = step[1:]
            for i in range(1, steps + 1):
                t = i / steps
                pts.append(((1 - t) ** 2 * here[0] + 2 * (1 - t) * t * cx + t * t * x,
                            (1 - t) ** 2 * here[1] + 2 * (1 - t) * t * cy + t * t * y))
            here = (x, y)
    return pts


def prefix(pts: list, drawn: float) -> list:
    """The first `drawn` share (0..1) of the line, by length."""
    if drawn >= 1.0 or len(pts) < 2:
        return list(pts)
    if drawn <= 0.0:
        return pts[:1]
    lengths = [math.dist(a, b) for a, b in zip(pts, pts[1:])]
    left = drawn * sum(lengths)
    out = [pts[0]]
    for (a, b), n in zip(zip(pts, pts[1:]), lengths):
        if left >= n:
            out.append(b)
            left -= n
            continue
        f = left / n if n else 0.0
        out.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
        break
    return out


def bezier_ease(x1: float, y1: float, x2: float, y2: float):
    """Core Animation's timing curve as a function of time (0..1)."""
    def at(t, a, b):
        return 3 * (1 - t) ** 2 * t * a + 3 * (1 - t) * t * t * b + t ** 3

    def ease(x: float) -> float:
        if x <= 0.0:
            return 0.0
        if x >= 1.0:
            return 1.0
        lo, hi = 0.0, 1.0
        for _ in range(40):
            mid = (lo + hi) / 2
            if at(mid, x1, x2) < x:
                lo = mid
            else:
                hi = mid
        return at((lo + hi) / 2, y1, y2)
    return ease


def bounds():
    """(left, top, right, bottom), halo included."""
    xs, ys = [], []
    for phase in PHASES:
        for width, _, path in phase:
            pad = (width + HALO_EXTRA) / 2
            for step in path:
                for x, y in zip(step[1::2], step[2::2]):
                    xs += [x - pad, x + pad]
                    ys += [y - pad, y + pad]
    return min(xs), min(ys), max(xs), max(ys)


def spans():
    """Each phase's share of the pen's travel: (start, end) in 0..1."""
    lengths = [max(path_length(p) for _, _, p in phase) for phase in PHASES]
    total, out, at = sum(lengths), [], 0.0
    for n in lengths:
        out.append((at / total, (at + n) / total))
        at += n
    out[-1] = (out[-1][0], 1.0)
    return out


# ── clock ──
BLOOM_START = 0.08            # s
BLOOM_TIME = 3.2              # s
SPLASH_OUT = 0.55             # s
SPLASH_MIN = 3.9              # s: the least time on screen
SETTLE_S = 0.2                # s
SETTLE_PLACE_S = 0.15         # s for the system to place the window
READY_TIMEOUT_S = 12.0        # s: a silent page does not keep MedSearch shut
FADE_IN = 14                  # icon units: a line fades in, rather than a dot popping
SAMPLES = 96                  # keyframes


def pen(elapsed: float) -> float:
    """The pen's progress, `elapsed` seconds in."""
    t = min(max((elapsed - BLOOM_START) / BLOOM_TIME, 0.0), 1.0)
    return 0.5 - 0.5 * math.cos(math.pi * t)


def stroke_at(progress: float, span) -> float:
    a, b = span
    return min(max((progress - a) / (b - a), 0.0), 1.0)


def leave_at() -> float:
    """The earliest moment the window may open out."""
    return max(BLOOM_START + BLOOM_TIME, SPLASH_MIN - SPLASH_OUT)


def disc(rect, cx, cy):
    """Centred on the drawing, inside `rect`; its last radius reaches the farthest corner."""
    x0, y0, w, h = rect
    x = min(max(cx, x0), x0 + w) - x0
    y = min(max(cy, y0), y0 + h) - y0
    far = max(math.hypot(x, y), math.hypot(w - x, y),
              math.hypot(x, h - y), math.hypot(w - x, h - y))
    return x, y, math.ceil(far) + 1


# ── where it plays ──
#: Managed and ignoresCycle: on every Space it would play over an app in full screen.
ONE_SPACE = 1 << 2 | 1 << 6
PLACED_S = 0.2                # s for macOS to give a new window its Space
ARRIVAL_S = 2.0               # s the switch to that Space may take
ARRIVAL_POLL_S = 0.05         # s
SLIDE_S = 0.25                # s for the slide between Spaces


# ── look ──
TITLE_BAR = {"light": (0xE8, 0xE7, 0xE4), "dark": (0x33, 0x35, 0x31)}
GROUND = {"light": (0xF9, 0xF8, 0xEF), "dark": (0x1B, 0x1A, 0x17)}      # app.css --bg


def corner_radius() -> float:
    """Rounder from macOS 26 on."""
    try:
        major = int(platform.mac_ver()[0].split(".")[0])
    except Exception:
        major = 0
    return 16.0 if major >= 26 else 10.0


class Splash:
    def __init__(self):
        self.ready = threading.Event()          # set by the page
        self._window = None
        self._layers = {}
        self._t0 = None
        self._reduced = False

    # ── on screen ──
    def open(self) -> None:
        """Put the window up, unseen. On the main thread, before the run loop turns."""
        from AppKit import (NSApplication, NSBackingStoreBuffered, NSColor, NSFloatingWindowLevel,
                            NSScreen, NSView, NSWindow, NSWorkspace)
        from Quartz import CALayer, CATransaction

        NSApplication.sharedApplication()
        screen = NSScreen.mainScreen() or NSScreen.screens()[0]
        frame = screen.frame()
        w = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            frame, 0, NSBackingStoreBuffered, False)          # borderless
        w.setReleasedWhenClosed_(False)
        w.setOpaque_(False)
        w.setBackgroundColor_(NSColor.clearColor())
        w.setHasShadow_(False)
        # Else it is an invisible pane catching clicks.
        w.setIgnoresMouseEvents_(True)
        w.setLevel_(NSFloatingWindowLevel)
        w.setCollectionBehavior_(ONE_SPACE)
        try:
            self._reduced = bool(NSWorkspace.sharedWorkspace()
                                 .accessibilityDisplayShouldReduceMotion())
        except Exception:
            self._reduced = False

        view = NSView.alloc().initWithFrame_(((0, 0), (frame.size.width, frame.size.height)))
        root = CALayer.layer()
        view.setLayer_(root)                    # layer-hosting
        view.setWantsLayer_(True)
        w.setContentView_(view)
        scale = w.backingScaleFactor() or 2.0

        CATransaction.begin()
        CATransaction.setDisableActions_(True)
        stage = CALayer.layer()
        stage.setFrame_(root.bounds())
        root.addSublayer_(stage)
        art, strokes, size = self._drawing(scale)
        art.setPosition_((frame.size.width / 2, frame.size.height / 2))
        stage.addSublayer_(art)
        CATransaction.commit()

        self._window, self._screen = w, frame
        self._layers = {"root": root, "stage": stage, "art": art, "strokes": strokes,
                        "size": size}
        # Unseen until the user is on its Space; coming forward takes the user there.
        w.setAlphaValue_(0.0)
        w.orderFrontRegardless()
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        CATransaction.flush()

    def _drawing(self, scale):
        """Core Animation counts y upwards and the icon downwards, so points are flipped."""
        from Quartz import (CALayer, CAShapeLayer, CATransform3DMakeScale, CGPathAddLineToPoint,
                            CGPathAddQuadCurveToPoint, CGPathCreateMutable, CGPathMoveToPoint)

        left, top, right, bottom = bounds()
        size = WIDTH_PT / (right - left)
        canvas = ((0, 0), (1024, 1024))
        art = CALayer.layer()
        art.setBounds_(canvas)
        # Held by its middle, which is put mid-screen.
        art.setAnchorPoint_(((left + right) / 2 / 1024, 1 - (top + bottom) / 2 / 1024))
        art.setTransform_(CATransform3DMakeScale(size, size, 1))

        halos = CALayer.layer()
        halos.setFrame_(canvas)
        halos.setOpacity_(HALO_ALPHA)
        # No darker spot where halos cross.
        halos.setAllowsGroupOpacity_(True)
        art.addSublayer_(halos)
        lines = CALayer.layer()
        lines.setFrame_(canvas)
        art.addSublayer_(lines)

        strokes = []
        for i, phase in enumerate(PHASES):
            for width, colour, steps in phase:
                path = CGPathCreateMutable()
                for s in steps:
                    pts = [(x, 1024 - y) for x, y in zip(s[1::2], s[2::2])]
                    if s[0] == "M":
                        CGPathMoveToPoint(path, None, *pts[0])
                    elif s[0] == "L":
                        CGPathAddLineToPoint(path, None, *pts[0])
                    else:
                        CGPathAddQuadCurveToPoint(path, None, *pts[0], *pts[1])
                pad = (width + HALO_EXTRA) / 2 + 2
                xs = [x for s in steps for x in s[1::2]]
                ys = [1024 - y for s in steps for y in s[2::2]]
                box = ((min(xs) - pad, min(ys) - pad),
                       (max(xs) - min(xs) + 2 * pad, max(ys) - min(ys) + 2 * pad))
                pair = []
                for into, w, rgb in ((halos, width + HALO_EXTRA, HALO), (lines, width, colour)):
                    layer = CAShapeLayer.layer()
                    layer.setBounds_(box)
                    layer.setPosition_((box[0][0] + box[1][0] / 2, box[0][1] + box[1][1] / 2))
                    layer.setPath_(path)
                    layer.setFillColor_(None)
                    layer.setStrokeColor_(_cg(rgb))
                    layer.setLineWidth_(w)
                    layer.setLineCap_("round")
                    layer.setLineJoin_("round")
                    layer.setContentsScale_(scale * size)
                    into.addSublayer_(layer)
                    pair.append(layer)
                strokes.append((i, path_length(steps), pair))
        return art, strokes, size

    def _start_pen(self):
        """Sent to the screen at once, so the window shows the pen's first frame."""
        from Quartz import CAKeyframeAnimation, CATransaction

        total = BLOOM_START + BLOOM_TIME
        times = [k / SAMPLES for k in range(SAMPLES + 1)]
        phase_spans = spans()
        for phase, length, pair in self._layers["strokes"]:
            span = phase_spans[phase]
            drawn = [1.0 if self._reduced else stroke_at(pen(t * total), span) for t in times]
            shown = [min(max(d * length / FADE_IN, 0.0), 1.0) for d in drawn]
            for layer in pair:
                for key, values in (("strokeEnd", drawn), ("opacity", shown)):
                    a = CAKeyframeAnimation.animationWithKeyPath_(key)
                    a.setValues_(values)
                    a.setKeyTimes_(times)
                    a.setDuration_(total)
                    a.setCalculationMode_("linear")
                    layer.addAnimation_forKey_(a, "pen-" + key)
        CATransaction.flush()

    # ── arrival on its Space ──
    def _arrive(self) -> None:
        """Show the drawing once the user is on its Space, or drop it unseen.
        Off the main thread, once the run loop turns: macOS places a window only after launch."""
        if self._window is None:
            return
        if _on_main_wait(lambda: True, timeout=READY_TIMEOUT_S) is None:
            return
        time.sleep(PLACED_S)
        here = _on_main_wait(self._on_active_space)
        if not here:
            since = time.monotonic()
            while not here and time.monotonic() - since < ARRIVAL_S:
                time.sleep(ARRIVAL_POLL_S)
                here = _on_main_wait(self._on_active_space)
            if not here:
                print("  (splash: its Space was never reached; the window opens without it)")
                _on_main_wait(self._drop)
                return
            time.sleep(SLIDE_S)
        _on_main_wait(self._appear)

    def _on_active_space(self) -> bool:
        return bool(self._window.isOnActiveSpace())

    def _appear(self) -> None:
        """The pen first, then the window."""
        w = self._window
        if w is None:
            return
        self._start_pen()
        w.setAlphaValue_(1.0)
        self._t0 = time.monotonic()

    def _drop(self) -> None:
        w, self._window = self._window, None
        if w is not None:
            w.orderOut_(None)
            w.close()

    # ── hand-over ──
    def hand_over(self, main) -> None:
        """Wait for the page, then open the window out of the drawing; on its own thread.
        Whatever goes wrong, the main window is shown."""
        try:
            self._arrive()
            self.ready.wait(READY_TIMEOUT_S)
            if self._window is None or self._t0 is None:
                return
            _on_main_wait(lambda: self._place_unseen(main))
            # Stage Manager may move the window as it comes forward.
            time.sleep(SETTLE_PLACE_S)
            rect = _on_main_wait(lambda: self._where(main))
            if rect is None:
                return
            wait = leave_at() - (time.monotonic() - self._t0)
            if wait > 0:
                time.sleep(wait)
            _on_main_wait(lambda: self._open_out(rect))
            time.sleep(SPLASH_OUT)
        finally:
            _on_main(lambda: self._finish(main), otherwise=lambda: _show_plainly(main))

    def _place_unseen(self, main):
        """Coming forward also takes the user back to the drawing's desktop."""
        from AppKit import NSApplication
        ns = main.native
        ns.setAlphaValue_(0.0)
        ns.makeKeyAndOrderFront_(None)
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)

    def _where(self, main):
        ns = main.native
        f, s = ns.frame(), self._screen
        bar = f.size.height - ns.contentRectForFrameRect_(f).size.height
        return (f.origin.x - s.origin.x, f.origin.y - s.origin.y,
                f.size.width, f.size.height, bar)

    def _open_out(self, rect):
        """All held inside the window's frame."""
        from AppKit import NSApplication
        from Quartz import (CABasicAnimation, CALayer, CAMediaTimingFunction, CAShapeLayer,
                            CATransaction, CGPathCreateWithEllipseInRect)

        x, y, w, h, bar = rect
        stage, art = self._layers["stage"], self._layers["art"]
        look = _appearance(NSApplication.sharedApplication())
        radius = corner_radius()

        CATransaction.begin()
        CATransaction.setDisableActions_(True)
        clip = CALayer.layer()
        clip.setFrame_(((x, y), (w, h)))
        clip.setCornerRadius_(radius)
        clip.setBackgroundColor_(_cg((0, 0, 0)))
        stage.setMask_(clip)

        pane = CALayer.layer()
        pane.setFrame_(((x, y), (w, h)))
        pane.setCornerRadius_(radius)
        pane.setMasksToBounds_(True)
        pane.setBackgroundColor_(_cg(GROUND[look]))
        band = CALayer.layer()
        band.setFrame_(((0, h - bar), (w, bar)))    # the top: y counts upwards
        band.setBackgroundColor_(_cg(TITLE_BAR[look]))
        pane.addSublayer_(band)
        stage.addSublayer_(pane)                    # above the drawing
        CATransaction.commit()

        ax, ay = art.position()
        cx, cy, far = disc((x, y, w, h), ax, ay)
        ease = CAMediaTimingFunction.functionWithControlPoints____(0.65, 0, 0.25, 1)
        if self._reduced:
            fade = CABasicAnimation.animationWithKeyPath_("opacity")
            fade.setFromValue_(0.0)
            fade.setToValue_(1.0)
            fade.setDuration_(0.3)
            pane.addAnimation_forKey_(fade, "open")
            return

        def circle(r):
            return CGPathCreateWithEllipseInRect(((cx - r, cy - r), (2 * r, 2 * r)), None)
        mask = CAShapeLayer.layer()
        mask.setFrame_(pane.bounds())
        mask.setPath_(circle(far))
        pane.setMask_(mask)
        grow = CABasicAnimation.animationWithKeyPath_("path")
        grow.setFromValue_(circle(0.5))
        grow.setToValue_(circle(far))
        grow.setDuration_(SPLASH_OUT)
        grow.setTimingFunction_(ease)
        mask.addAnimation_forKey_(grow, "open")

        # The drawing spreads beneath the disc and fades at the end.
        size = self._layers["size"]
        spread = CABasicAnimation.animationWithKeyPath_("transform.scale")
        spread.setFromValue_(size)
        spread.setToValue_(size * 2.4)
        spread.setDuration_(SPLASH_OUT)
        spread.setTimingFunction_(CAMediaTimingFunction.functionWithControlPoints____(0.4, 0, 0.2, 1))
        spread.setFillMode_("forwards")
        spread.setRemovedOnCompletion_(False)
        art.addAnimation_forKey_(spread, "spread")
        gone = CABasicAnimation.animationWithKeyPath_("opacity")
        gone.setFromValue_(1.0)
        gone.setToValue_(0.0)
        gone.setBeginTime_(art.convertTime_fromLayer_(_now(), None) + 0.25)
        gone.setDuration_(0.3)
        gone.setTimingFunction_(CAMediaTimingFunction.functionWithName_("easeIn"))
        gone.setFillMode_("both")
        gone.setRemovedOnCompletion_(False)
        art.addAnimation_forKey_(gone, "gone")

    def _finish(self, main):
        _show_plainly(main)
        w = self._window
        if w is None:
            return
        from AppKit import NSAnimationContext
        from PyObjCTools import AppHelper
        NSAnimationContext.beginGrouping()
        NSAnimationContext.currentContext().setDuration_(SETTLE_S)
        w.animator().setAlphaValue_(0.0)
        NSAnimationContext.endGrouping()

        def close():
            w.orderOut_(None)
            w.close()
            self._window = None
        AppHelper.callLater(SETTLE_S + 0.15, close)


def _show_plainly(main):
    try:
        ns = main.native
        ns.setAlphaValue_(1.0)
        if not ns.isVisible():
            main.show()
    except Exception as e:
        print(f"  (splash: {e!r})")
        try:
            main.show()
        except Exception:
            pass


def _appearance(app) -> str:
    try:
        from AppKit import NSAppearanceNameAqua, NSAppearanceNameDarkAqua
        best = app.effectiveAppearance().bestMatchFromAppearancesWithNames_(
            [NSAppearanceNameAqua, NSAppearanceNameDarkAqua])
        return "dark" if best == NSAppearanceNameDarkAqua else "light"
    except Exception:
        return "light"


def _cg(rgb, alpha=1.0):
    from Quartz import CGColorCreateGenericRGB
    return CGColorCreateGenericRGB(rgb[0] / 255, rgb[1] / 255, rgb[2] / 255, alpha)


def _now():
    from Quartz import CACurrentMediaTime
    return CACurrentMediaTime()


def _on_main_wait(fn, timeout: float = 2.0):
    """fn's result; None if it failed or timed out."""
    got, done = [], threading.Event()

    def run():
        try:
            got.append(fn())
        finally:
            done.set()
    _on_main(run, otherwise=done.set)
    done.wait(timeout)
    return got[0] if got else None


def _on_main(fn, otherwise=None) -> None:
    """On the main thread, as AppKit needs; `otherwise` runs if it fails."""
    def safe():
        try:
            fn()
        except Exception as exc:
            print(f"  (splash: {exc!r})")
            if otherwise:
                otherwise()
    try:
        from PyObjCTools import AppHelper
        AppHelper.callAfter(safe)
    except Exception:
        if otherwise:
            otherwise()
