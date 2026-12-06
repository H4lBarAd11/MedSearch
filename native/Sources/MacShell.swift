// Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
#if os(macOS)
import AppKit
import SwiftUI

/// What the Mac app does around its window: the menu bar item, closing that hides, reopening, one copy.
/// An item macOS has no room for sits at x=0, still says it is visible, and is never placed later.
@MainActor
final class Shell: NSObject, NSApplicationDelegate, NSMenuDelegate {
    private(set) static weak var current: Shell?
    /// A trial keeps its own data and never acts as the installed app.
    static let trial = !(Bundle.main.object(forInfoDictionaryKey: "MedSearchDataHome") as? String ?? "").isEmpty
    private static let rebuildLimit = 10      // in total: a full bar has no room to give

    let model = SearchModel()
    let background = CommandLine.arguments.contains("--background")
    private weak var window: NSWindow?
    private let keeper = CloseHides()
    private var item: NSStatusItem?
    private var tucked = false                // off the bar on purpose, while MedSearch is in front
    private var misses = 0, noRoom = 0, rebuilds = 0
    private var lastState = ""

    override init() {
        super.init()
        Shell.current = self
    }

    func applicationWillFinishLaunching(_ n: Notification) {
        // One copy: a second, started other than through macOS, reopens the first, which shows its window.
        // A background start must not bring it up.
        if let id = Bundle.main.bundleIdentifier,
           let other = NSRunningApplication.runningApplications(withBundleIdentifier: id).first(where: { $0 != .current && !$0.isTerminated }) {
            if !background, let url = other.bundleURL {
                let done = DispatchSemaphore(value: 0)
                NSWorkspace.shared.openApplication(at: url, configuration: NSWorkspace.OpenConfiguration()) { _, _ in done.signal() }
                _ = done.wait(timeout: .now() + 3)
            }
            exit(0)
        }
        if background { NSApp.setActivationPolicy(.accessory) }
    }

    func applicationDidFinishLaunching(_ n: Notification) {
        makeItem()
        Timer.scheduledTimer(withTimeInterval: 3, repeats: true) { _ in MainActor.assumeIsolated { Shell.current?.watch() } }
        let center = NotificationCenter.default
        for name in [NSApplication.didBecomeActiveNotification, NSApplication.didResignActiveNotification] {
            center.addObserver(self, selector: #selector(frontChanged), name: name, object: nil)
        }
        center.addObserver(self, selector: #selector(aWindowClosed), name: NSWindow.willCloseNotification, object: nil)
    }

    /// Spotlight, the Dock and Finder send "reopen" to a running app.
    func applicationShouldHandleReopen(_ app: NSApplication, hasVisibleWindows: Bool) -> Bool {
        show()
        return false
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ app: NSApplication) -> Bool { false }

    func applicationWillTerminate(_ n: Notification) {
        let done = DispatchSemaphore(value: 0)
        Task.detached { await Engine.shared.quit(); done.signal() }
        _ = done.wait(timeout: .now() + 2)
    }

    // ── The search window ──

    /// SwiftUI's window: closing it hides it, so it keeps its results.
    func adopt(_ w: NSWindow) {
        if w.delegate !== keeper {
            keeper.original = w.delegate
            keeper.closing = { [weak self] in self?.closing() }
            w.delegate = keeper
        }
        guard window !== w else { return }
        window = w
        let center = NotificationCenter.default
        for name in [NSWindow.didMiniaturizeNotification, NSWindow.didDeminiaturizeNotification] {
            center.addObserver(self, selector: #selector(frontChanged), name: name, object: w)
        }
        center.addObserver(self, selector: #selector(cameForward), name: NSWindow.didBecomeKeyNotification, object: w)
        if background {
            w.orderOut(nil)
            DispatchQueue.main.async { w.orderOut(nil) }
        }
        syncItem()
    }

    /// The assistant beside the results closes first, as a dialog would.
    private func closing() {
        if model.panel == .assistant { model.panel = nil; return }
        if model.synthesisOpen { model.closeSynthesis(); return }
        hide()
    }

    func show() {
        setPolicy(.regular)
        if let w = window {
            // makeKeyAndOrderFront does not restore a minimised window.
            if w.isMiniaturized { w.deminiaturize(nil) }
            w.makeKeyAndOrderFront(nil)
        }
        NSApp.activate()
        DispatchQueue.main.async { self.syncItem() }
    }

    /// No Dock icon with nothing on screen.
    func hide() {
        window?.orderOut(nil)
        if !othersShown { setPolicy(.accessory) }
        syncItem()
    }

    private var othersShown: Bool {
        NSApp.windows.contains { $0 !== window && $0.isVisible && $0.styleMask.contains(.titled) }
    }

    @objc private func aWindowClosed() {
        DispatchQueue.main.async {
            if !(self.window?.isVisible ?? false) && !self.othersShown { self.setPolicy(.accessory) }
        }
    }

    @objc private func cameForward() {
        syncItem()
        Task { await model.checkForUpdate(manual: false) }
    }

    /// Setting the policy can drop the item, and AppKit may drop it later: checked twice.
    private func setPolicy(_ policy: NSApplication.ActivationPolicy) {
        guard NSApp.activationPolicy() != policy else { return }
        NSApp.setActivationPolicy(policy)
        DispatchQueue.main.async { self.reseat() }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { self.reseat() }
    }

    // ── The item on the bar ──

    private func makeItem() {
        let i = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        if let url = Bundle.main.url(forResource: "menubar_icon", withExtension: "png"), let image = NSImage(contentsOf: url) {
            image.isTemplate = true
            image.size = NSSize(width: 18, height: 18)
            image.accessibilityDescription = "MedSearch"
            i.button?.image = image
        } else {
            i.button?.title = "MedSearch"
        }
        i.button?.toolTip = "MedSearch"
        // Only a named item returns to where it was left; others go leftmost, where a full bar hides them.
        i.autosaveName = "MedSearch"
        let menu = NSMenu()
        menu.delegate = self
        menu.autoenablesItems = false
        i.menu = menu
        if tucked { i.isVisible = false }
        item = i
    }

    /// Ask the window: the item's own visibility does not change when macOS drops it.
    private var onBar: Bool { item?.button?.window?.isVisible ?? false }
    private var x: Int { item?.button?.window.map { Int($0.frame.origin.x) } ?? -1 }

    private func reseat(force: Bool = false) {
        if !force && (tucked || onBar) { return }
        if let old = item { NSStatusBar.system.removeStatusItem(old) }
        item = nil
        makeItem()
    }

    /// Two bad checks in a row before acting: one may catch the bar mid-move or not laid out yet.
    private func watch() {
        guard !tucked else { misses = 0; noRoom = 0; return }
        let on = onBar, x = self.x
        let state = "on bar=\(on)  x=\(x)  visible=\(item?.isVisible ?? false)  policy=\(NSApp.activationPolicy().rawValue)"
        if state != lastState { log(state); lastState = state }
        if on && x > 0 {
            misses = 0; noRoom = 0
        } else if !on {
            misses += 1
            if misses >= 2 { tryAgain("it is not on the bar") }
        } else {
            noRoom += 1
            if noRoom >= 2 { tryAgain("it has no slot (x=0)") }
        }
    }

    /// macOS never retries an item it refused, but a new item can get a slot freed later.
    private func tryAgain(_ why: String) {
        misses = 0; noRoom = 0
        if rebuilds >= Self.rebuildLimit {
            if rebuilds == Self.rebuildLimit {
                rebuilds += 1
                log("\(why), and \(Self.rebuildLimit) attempts have not helped — leaving it be. A menu bar with no room left "
                    + "does this; closing one other menu bar app is what frees a slot.")
            }
            return
        }
        rebuilds += 1
        log("\(why) — asking for a place again (#\(rebuilds))")
        reseat(force: true)
    }

    private func log(_ line: String) {
        let stamp = Date.now.formatted(.verbatim("\(year: .defaultDigits)-\(month: .twoDigits)-\(day: .twoDigits) \(hour: .twoDigits(clock: .twentyFourHour, hourCycle: .zeroBased)):\(minute: .twoDigits):\(second: .twoDigits)",
                                                 timeZone: .current, calendar: .current))
        try? FileManager.default.createDirectory(at: Engine.dataFolder, withIntermediateDirectories: true)
        let url = Engine.dataFolder.appending(path: "menubar.log")
        guard let data = "\(stamp)  \(line)\n".data(using: .utf8) else { return }
        if let h = try? FileHandle(forWritingTo: url) {
            _ = try? h.seekToEnd(); try? h.write(contentsOf: data); try? h.close()
        } else {
            try? data.write(to: url)
        }
    }

    /// Off the bar while MedSearch's window is in front; quick search needs it with the window hidden.
    @objc private func frontChanged() { syncItem() }

    private func syncItem() {
        let front = NSApp.isActive && (window?.isVisible ?? false) && !(window?.isMiniaturized ?? true)
        guard front != tucked, let item else { return }
        tucked = front
        misses = 0; noRoom = 0
        item.isVisible = !front
    }

    // ── The menu, built on opening so the recent searches are never stale ──

    func menuNeedsUpdate(_ menu: NSMenu) {
        menu.removeAllItems()
        menu.addItem(entry("Search MedSearch…") { $0.quickSearch() })
        menu.addItem(.separator())
        var seen = Set<String>()
        let recents = model.history.filter { seen.insert($0).inserted }.prefix(6)
        if !recents.isEmpty {
            let sub = NSMenu()
            sub.autoenablesItems = false
            for q in recents { sub.addItem(entry(q.count <= 60 ? q : q.prefix(57) + "…") { $0.run(q) }) }
            let holder = NSMenuItem(title: "Recent searches", action: nil, keyEquivalent: "")
            holder.submenu = sub
            menu.addItem(holder)
        }
        let sub = NSMenu()
        sub.autoenablesItems = false
        let choices = Source.all.filter(model.usable).map { ($0.id, $0.short) } + [("all", "All sources")]
        for (key, label) in choices {
            sub.addItem(entry(label, checked: key == model.defaultSource) { $0.setDefault(key) })
        }
        let holder = NSMenuItem(title: "Default source", action: nil, keyEquivalent: "")
        holder.submenu = sub
        menu.addItem(holder)
        menu.addItem(.separator())
        menu.addItem(entry("Open MedSearch window") { $0.show() })
        menu.addItem(.separator())
        menu.addItem(entry("Quit MedSearch") { _ in NSApp.terminate(nil) })
    }

    private func entry(_ title: String, checked: Bool = false, _ run: @escaping (Shell) -> Void) -> NSMenuItem {
        let action = MenuAction { [weak self] in if let self { run(self) } }
        let mi = NSMenuItem(title: title, action: #selector(MenuAction.fire), keyEquivalent: "")
        mi.target = action
        mi.representedObject = action       // the item keeps its action alive
        if checked { mi.state = .on }
        return mi
    }

    func run(_ query: String, source: String? = nil) {
        show()
        let src = source ?? model.defaultSource
        model.panel = nil
        model.query = query
        model.sources = src == "all" ? Set(Source.all.filter(model.usable).map(\.id)) : [src]
        model.search()
    }

    private func setDefault(_ key: String) {
        model.defaultSource = key
        model.post("/native/default_source", ["source": .text(key)])
    }

    private func quickSearch() {
        NSApp.activate()
        let alert = NSAlert()
        alert.messageText = "MedSearch quick search"
        let label = model.defaultSource == "all" ? "All sources" : Source.all.first { $0.id == model.defaultSource }?.short ?? "PubMed"
        alert.informativeText = "Search \(label) (change the source under Default source in this menu)."
        alert.addButton(withTitle: "Search")
        alert.addButton(withTitle: "Cancel")
        let field = NSTextField(string: "")
        field.placeholderString = "Search \(label)"
        field.setAccessibilityLabel("Search \(label)")
        field.frame.size = NSSize(width: 320, height: field.intrinsicContentSize.height)
        alert.accessoryView = field
        alert.window.initialFirstResponder = field
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        let q = field.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
        if !q.isEmpty { run(q) }
    }
}

@MainActor
private final class MenuAction: NSObject {
    let run: () -> Void
    init(_ run: @escaping () -> Void) { self.run = run }
    @objc func fire() { run() }
}

/// Stands in as the window's delegate: SwiftUI's own still answers everything but closing.
final class CloseHides: NSObject, NSWindowDelegate {
    nonisolated(unsafe) weak var original: NSWindowDelegate?
    var closing: (() -> Void)?

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        closing?()
        return closing == nil
    }

    override func responds(to selector: Selector!) -> Bool {
        super.responds(to: selector) || (original?.responds(to: selector) ?? false)
    }

    override func forwardingTarget(for selector: Selector!) -> Any? {
        original?.responds(to: selector) == true ? original : nil
    }
}

/// Hands the view's window to the shell.
struct WindowReader: NSViewRepresentable {
    let found: (NSWindow) -> Void
    func makeNSView(context: Context) -> Probe { Probe(found) }
    func updateNSView(_ view: Probe, context: Context) { if let w = view.window { found(w) } }

    final class Probe: NSView {
        let found: (NSWindow) -> Void
        init(_ found: @escaping (NSWindow) -> Void) { self.found = found; super.init(frame: .zero) }
        required init?(coder: NSCoder) { nil }
        override func viewDidMoveToWindow() { if let window { found(window) } }
    }
}

extension SearchModel {
    /// Unasked, it speaks only to offer an update: at most once a minute, and never over something open.
    func checkForUpdate(manual: Bool) async {
        guard installed, !Shell.trial else { return }
        if !manual {
            guard Date.now.timeIntervalSince(lastUpdateCheck) > 60, panel == nil, sheet == nil, notice == nil else { return }
        }
        lastUpdateCheck = .now
        guard let d = try? await Engine.shared.call("/update/check"), d["ok"].bool else {
            if manual {
                fail("MedSearch couldn’t reach GitHub, where its updates are published. Check the internet connection and try again.",
                     "Couldn’t check for updates")
            }
            return
        }
        guard d["update_available"].bool else {
            if manual { notice = Notice(title: "MedSearch is up to date", text: "MedSearch \(d["local"].string ?? version) is the latest version.") }
            return
        }
        guard manual || !d["deferred"].bool else { return }
        let remote = d["remote"].string ?? ""
        let changes = d["changes"].strings.map { "• " + $0 }.joined(separator: "\n")
        notice = Notice(title: "Update available",
                        text: "MedSearch \(d["local"].string ?? version) → \(remote)" + (changes.isEmpty ? "" : "\n\n" + changes),
                        ok: "Update now", asks: true,
                        action: { [weak self] _ in self?.applyUpdate(remote) },
                        cancel: "Later", onCancel: { [weak self] in self?.post("/update/later", ["version": .text(remote)]) })
    }

    private func applyUpdate(_ remote: String) {
        toast = "Downloading MedSearch \(remote)…"
        Task {
            let d = try? await Engine.shared.call("/update/apply", .object([:]))
            if d?["restarting"].bool == true { toast = "MedSearch will close and reopen by itself."; return }
            toast = nil
            if d?["ok"].bool == true {
                notice = Notice(title: "Already up to date", text: d?["message"].string ?? "You’re on the latest version.")
                return
            }
            // A failed update keeps the offer, so closing its message puts it off for the day.
            notice = Notice(title: "Update failed", text: d?["message"].string ?? "MedSearch couldn’t update itself.",
                            action: { _ in self.post("/update/later", ["version": .text(remote)]) })
        }
    }

    func uninstall() {
        notice = Notice(title: "Uninstall MedSearch?",
                        text: "The app, its settings, recent and saved searches and the web data of its windows go to the Trash, "
                            + "and MedSearch quits. API keys and library sign-ins stay in the Keychain, for a later install.",
                        ok: "Move to Trash and quit", asks: true, destructive: true,
                        action: { [weak self] _ in
                            Task {
                                do {
                                    let d = try await Engine.shared.call("/uninstall", .object([:]))
                                    if !d["ok"].bool { self?.fail(d["message"].string ?? "MedSearch couldn’t remove itself.", "Couldn’t uninstall MedSearch") }
                                } catch { self?.fail(error.localizedDescription, "Couldn’t uninstall MedSearch") }
                            }
                        })
    }
}
#endif
