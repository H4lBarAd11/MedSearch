// Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
import PDFKit
import SwiftUI
import WebKit

#if os(macOS)
typealias ViewRepresentable = NSViewRepresentable
#else
typealias ViewRepresentable = UIViewRepresentable
#endif

// ── PDF ──
struct PDFScreen: View {
    @Bindable var model: SearchModel
    let page: PageTarget
    @State private var data: Data?
    @State private var view = PDFView()
    @State private var zoom = 100
    @State private var pick = false

    var body: some View {
        frame
        .sheetSize(960, 640)
        .modifier(FolderPicker(model: model, asking: $pick) { save() })
        .task {
            // Paywalled, login-gated or JavaScript-made: only a web page can read it.
            guard let (bytes, type) = try? await Engine.shared.data("/pdf_proxy?url=\(page.url.absoluteString.queryEscaped)"),
                  type.contains("pdf"), PDFDocument(data: bytes) != nil else { if !Task.isCancelled { leave() }; return }
            data = bytes
            // Of its own, so closing the paper at once doesn't stop it.
            if model.readsFullTexts { Task { await FullText.keep(pdf: bytes, of: page.paper, title: page.title, url: page.url) } }
        }
    }

    // A Mac sheet's toolbar holds only its closing buttons, so the Mac has a bar of its own.
    @ViewBuilder private var frame: some View {
        #if os(macOS)
        VStack(spacing: 0) {
            HStack(spacing: 10) {
                Text(page.title).font(.headline).lineLimit(1)
                Spacer()
                tools
                Button("Close") { model.sheet = nil }.keyboardShortcut(.cancelAction)
            }
            .macButtons()
            .padding(12)
            pane
        }
        #else
        SheetFrame(title: page.title, close: { model.sheet = nil }) {
            pane.toolbar { ToolbarItemGroup(placement: .bottomBar) { tools } }
        }
        #endif
    }

    @ViewBuilder private var pane: some View {
        if let data { PDFPane(data: data, view: view) { zoom = $0 } } else {
            VStack(spacing: 12) {
                ProgressView()
                Text(page.url.absoluteString.lowercased().contains("sci-hub") ? "Fetching from Sci-Hub…" : "Loading PDF…").foregroundStyle(Color.soft)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
    }

    @ViewBuilder private var tools: some View {
        if data != nil {
            Button("Zoom out", systemImage: "minus.magnifyingglass") { view.zoomOut(nil) }.labelStyle(.iconOnly).keyboardShortcut("-", modifiers: .command)
            Text("\(zoom)%").monospacedDigit().foregroundStyle(Color.soft)
            Button("Zoom in", systemImage: "plus.magnifyingglass") { view.zoomIn(nil) }.labelStyle(.iconOnly).keyboardShortcut("+", modifiers: .command)
            Button("Fit", systemImage: "arrow.left.and.right") { view.autoScales = true }.help("Fit width").keyboardShortcut("0", modifiers: .command)
            Button("Save", systemImage: "square.and.arrow.down") { if Files.ready { save() } else { pick = true } }
        }
        Button("Browser", systemImage: "arrow.up.forward.square") { leave() }.help("Open as a web page")
    }

    private func leave() {
        model.sheet = nil
        Task { try? await Task.sleep(for: .milliseconds(600)); model.read(page.url, page.title, page.paper) }
    }

    private func save() {
        guard let data else { return }
        do {
            let url = try Files.write(data, Files.name(page.title))
            model.notice = Notice(title: "PDF saved", text: "\(url.lastPathComponent), in \(url.deletingLastPathComponent().lastPathComponent).")
        } catch { model.fail(error.localizedDescription, "Couldn’t save the PDF") }
    }
}

private struct PDFPane: ViewRepresentable {
    let data: Data
    let view: PDFView
    let zoomed: (Int) -> Void

    private func make(_ c: Coordinator) -> PDFView {
        view.document = PDFDocument(data: data)
        view.autoScales = true
        view.displayMode = .singlePageContinuous
        c.watch(view, zoomed)
        return view
    }
    func makeCoordinator() -> Coordinator { Coordinator() }
    #if os(macOS)
    func makeNSView(context: Context) -> PDFView { make(context.coordinator) }
    func updateNSView(_ v: PDFView, context: Context) {}
    #else
    func makeUIView(context: Context) -> PDFView { make(context.coordinator) }
    func updateUIView(_ v: PDFView, context: Context) {}
    #endif

    @MainActor final class Coordinator: NSObject {
        private var zoomed: ((Int) -> Void)?
        func watch(_ view: PDFView, _ f: @escaping (Int) -> Void) {
            zoomed = f
            NotificationCenter.default.addObserver(self, selector: #selector(changed), name: .PDFViewScaleChanged, object: view)
        }
        @objc private func changed(_ n: Notification) {
            if let v = n.object as? PDFView { zoomed?(Int((v.scaleFactor * 100).rounded())) }
        }
    }
}

// ── Web pages: articles, libraries, guidelines ──
#if os(macOS)
/// A library whose sign-in is remembered: what is sent is kept, and what is kept is filled in.
enum LibrarySignIn {
    /// True once the remembered sign-in was sent: it is sent only once, so a wrong password cannot loop.
    @MainActor static func offer(_ w: WKWebView, _ url: URL, submit: Bool) async -> Bool {
        guard url.scheme == "https" else { return false }
        let ask = "/native/signin?url=\(url.absoluteString.queryEscaped)&submit=\(submit ? 1 : 0)"
        guard let r = try? await Engine.shared.call(ask), r["ok"].bool else { return false }
        if let capture = r["capture"].string { _ = try? await w.evaluateJavaScript(capture) }
        if let fill = r["fill"].string, (try? await w.evaluateJavaScript(fill)) as? Bool == true { return true }
        return false
    }
}

/// A sign-in sent from a library's page, with the frame's address as WebKit gives it, not as the page says.
@MainActor
private final class SignIns: NSObject, WKScriptMessageHandler {
    func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage) {
        guard let body = m.body as? [String: Any], let sent = body["medsearchSignIn"] as? [String: Any],
              let user = sent["u"] as? String, let password = sent["p"] as? String else { return }
        let origin = m.frameInfo.securityOrigin
        let form: JSONValue = .object([
            "body": .object(["medsearchSignIn": .object(["u": .text(user), "p": .text(password)])]),
            "main_frame": .flag(m.frameInfo.isMainFrame), "protocol": .text(origin.protocol), "host": .text(origin.host)])
        Task { _ = try? await Engine.shared.call("/native/signin", form) }
    }
}
#endif

@MainActor @Observable
final class Browser: NSObject, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
    let web: WKWebView
    var title = ""
    var host = ""
    var loading = false
    var back = false
    var forward = false
    var problem: String?
    var said: String?
    /// A window the page opened, shown in place of it: some sites give their PDF only to a window with an opener.
    var child: Browser?
    @ObservationIgnored weak var parent: Browser?
    /// What its pages are handed to, for a local model to read.
    @ObservationIgnored var paper: Paper?
    @ObservationIgnored private var showing = ""
    @ObservationIgnored private var silent: Set<ObjectIdentifier> = []
    @ObservationIgnored private var reading: Task<Void, Never>?
    @ObservationIgnored private var watches: [NSKeyValueObservation] = []
    @ObservationIgnored private var files: [ObjectIdentifier: URL] = [:]
    /// A remembered sign-in is sent only once, so a wrong password cannot loop.
    @ObservationIgnored private var submitted = false

    convenience override init() { self.init(nil) }

    init(_ given: WKWebViewConfiguration?) {
        let config = given ?? WKWebViewConfiguration()
        #if os(macOS)
        // A window the page opens shares its opener's controller, and so this handler.
        if given == nil { config.userContentController.add(SignIns(), name: "browserDelegate") }
        #endif
        web = WKWebView(frame: .zero, configuration: config)
        super.init()
        web.navigationDelegate = self
        web.uiDelegate = self
        web.allowsBackForwardNavigationGestures = true
        watches = [web.observe(\.title) { [weak self] _, _ in Task { @MainActor in self?.refresh() } },
                   web.observe(\.isLoading) { [weak self] _, _ in Task { @MainActor in self?.refresh() } },
                   web.observe(\.canGoBack) { [weak self] _, _ in Task { @MainActor in self?.refresh() } },
                   web.observe(\.url) { [weak self] _, _ in Task { @MainActor in self?.refresh() } }]
    }

    private func refresh() {
        title = web.title ?? ""; loading = web.isLoading; back = web.canGoBack; forward = web.canGoForward
        host = web.url?.host() ?? ""
    }

    func webView(_ w: WKWebView, createWebViewWith c: WKWebViewConfiguration, for a: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        let b = Browser(c)
        b.parent = self
        b.paper = paper
        child = b
        return b.web
    }
    func webViewDidClose(_ w: WKWebView) { parent?.child = nil }

    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction) async -> WKNavigationActionPolicy {
        if a.shouldPerformDownload { return .download }
        guard let scheme = a.request.url?.scheme?.lowercased() else { return .cancel }
        return ["http", "https", "about", "blob", "data"].contains(scheme) ? .allow : .cancel
    }
    func webView(_ w: WKWebView, decidePolicyFor r: WKNavigationResponse) async -> WKNavigationResponsePolicy {
        let asked = (r.response as? HTTPURLResponse)?.value(forHTTPHeaderField: "Content-Disposition")?.lowercased().hasPrefix("attachment") ?? false
        if r.isForMainFrame { showing = r.response.mimeType ?? "" }
        return r.canShowMIMEType && !(asked && r.isForMainFrame) ? .allow : .download
    }
    func webView(_ w: WKWebView, navigationAction: WKNavigationAction, didBecome d: WKDownload) { d.delegate = self }
    func webView(_ w: WKWebView, navigationResponse: WKNavigationResponse, didBecome d: WKDownload) { d.delegate = self }
    func webView(_ w: WKWebView, didFailProvisionalNavigation n: WKNavigation?, withError e: Error) {
        let e = e as NSError
        // Cancelled, or turned into a download.
        if e.code == NSURLErrorCancelled || e.domain == "WebKitErrorDomain" { return }
        problem = e.localizedDescription
    }
    #if os(macOS)
    private func signIn(_ w: WKWebView, _ url: URL) {
        Task { if await LibrarySignIn.offer(w, url, submit: !submitted) { submitted = true } }
    }
    #endif

    func webView(_ w: WKWebView, didFinish n: WKNavigation?) {
        reading?.cancel()
        guard let url = w.url, ["http", "https"].contains(url.scheme) else { return }
        #if os(macOS)
        signIn(w, url)
        #endif
        let pdf = showing == "application/pdf"
        reading = Task {
            // Many publishers write the article into the page after it has loaded.
            try? await Task.sleep(for: .seconds(pdf ? 0 : 3))
            guard !Task.isCancelled, (try? await Engine.shared.call("/settings"))?["ai_provider"].string == "local" else { return }
            if pdf {
                let d = await w.startDownload(using: URLRequest(url: url))
                silent.insert(ObjectIdentifier(d))
                d.delegate = self
            } else if let text = try? await w.evaluateJavaScript("document.body ? document.body.innerText : ''") as? String {
                await FullText.keep(text, kind: "page", of: paper, title: w.title ?? "", url: url)
            }
        }
    }
    func webViewWebContentProcessDidTerminate(_ w: WKWebView) { w.reload() }

    func download(_ d: WKDownload, decideDestinationUsing r: URLResponse, suggestedFilename name: String) async -> URL? {
        let url = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString).appending(path: "file")
        try? FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        files[ObjectIdentifier(d)] = url
        names[ObjectIdentifier(d)] = (name as NSString).lastPathComponent
        return url
    }
    @ObservationIgnored private var names: [ObjectIdentifier: String] = [:]

    func downloadDidFinish(_ d: WKDownload) {
        guard let url = files.removeValue(forKey: ObjectIdentifier(d)), let data = try? Data(contentsOf: url) else { return }
        try? FileManager.default.removeItem(at: url.deletingLastPathComponent())
        var name = names.removeValue(forKey: ObjectIdentifier(d)) ?? "download"
        while name.hasPrefix(".") { name.removeFirst() }
        if name.isEmpty { name = "download" }
        let pdf = data.starts(with: Data("%PDF-".utf8))
        if pdf, let from = d.originalRequest?.url { Task { await FullText.keep(pdf: data, of: paper, title: web.title ?? "", url: from) } }
        if silent.remove(ObjectIdentifier(d)) != nil { return }
        if pdf, !name.lowercased().hasSuffix(".pdf") { name += ".pdf" }
        do {
            let to = try Files.write(data, name)
            #if os(macOS)
            // Only a PDF is opened; any other file is only shown in its folder.
            if pdf { NSWorkspace.shared.open(to) } else { NSWorkspace.shared.activateFileViewerSelecting([to]) }
            #else
            said = "Saved to \(to.deletingLastPathComponent().lastPathComponent): \(to.lastPathComponent)"
            #endif
        } catch { problem = error.localizedDescription }
    }
    func download(_ d: WKDownload, didFailWithError e: Error, resumeData: Data?) {
        files.removeValue(forKey: ObjectIdentifier(d))
        if silent.remove(ObjectIdentifier(d)) == nil { problem = e.localizedDescription }
    }

    // The page's own dialogs.
    var dialog: PageDialog?
    func webView(_ w: WKWebView, runJavaScriptAlertPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo) async {
        await withCheckedContinuation { c in dialog = PageDialog(text: m, asks: false) { _ in c.resume() } }
    }
    func webView(_ w: WKWebView, runJavaScriptConfirmPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo) async -> Bool {
        await withCheckedContinuation { c in dialog = PageDialog(text: m, asks: true) { c.resume(returning: $0) } }
    }
}

private struct WebPane: ViewRepresentable {
    let web: WKWebView
    #if os(macOS)
    func makeNSView(context: Context) -> WKWebView { web }
    func updateNSView(_ v: WKWebView, context: Context) {}
    #else
    func makeUIView(context: Context) -> WKWebView { web }
    func updateUIView(_ v: WKWebView, context: Context) {}
    #endif
}

struct ArticlePage: View {
    let page: PageTarget
    var close: (() -> Void)?
    @State private var root = Browser()
    @Environment(\.openURL) private var openURL

    private var front: Browser {
        var b = root
        while let c = b.child { b = c }
        return b
    }

    var body: some View {
        let b = front
        NavigationStack {
            WebPane(web: b.web).id(ObjectIdentifier(b))
                .ignoresSafeArea(edges: .bottom)
                .overlay(alignment: .top) { if b.loading { ProgressView().progressViewStyle(.linear) } }
                .navigationTitle(b.title.isEmpty ? page.title : b.title)
                #if os(macOS)
                .navigationSubtitle(b.host)
                #else
                .navigationBarTitleDisplayMode(.inline)
                #endif
                .toolbar {
                    if let close { ToolbarItem(placement: .cancellationAction) { Button("Close", action: close).macButtons() } }
                    ToolbarItemGroup(placement: .primaryAction) {
                        Button("Back", systemImage: "chevron.left") { if b.back { b.web.goBack() } else { b.parent?.child = nil } }.disabled(!b.back && b.parent == nil)
                            .keyboardShortcut("[", modifiers: .command)
                        Button("Forward", systemImage: "chevron.right") { b.web.goForward() }.disabled(!b.forward)
                            .keyboardShortcut("]", modifiers: .command)
                        Button("Reload", systemImage: "arrow.clockwise") { b.web.reload() }.keyboardShortcut("r", modifiers: .command)
                        if let url = b.web.url, ["http", "https"].contains(url.scheme) {
                            Button("Open in the browser", systemImage: "safari") { openURL(url) }
                            ShareLink(item: url)
                        }
                    }
                }
        }
        .onAppear { if root.web.url == nil { root.paper = page.paper; root.web.load(URLRequest(url: page.url)) } }
        .alert("Couldn’t open the page", isPresented: Binding(get: { b.problem != nil }, set: { if !$0 { b.problem = nil } })) { Button("OK") {} } message: { Text(b.problem ?? "") }
        .alert("Download finished", isPresented: Binding(get: { b.said != nil }, set: { if !$0 { b.said = nil } })) { Button("OK") {} } message: { Text(b.said ?? "") }
        // The alert may clear itself before or after its button runs: closing counts as Cancel only if no button came first.
        .alert(b.host, isPresented: Binding(get: { b.dialog != nil }, set: {
            if !$0, let d = b.dialog { b.dialog = nil; Task { @MainActor in d.answer(false) } }
        }), presenting: b.dialog) { d in
            Button("OK") { b.dialog = nil; d.answer(true) }
            if d.asks { Button("Cancel", role: .cancel) { b.dialog = nil; d.answer(false) } }
        } message: { d in Text(d.text) }
    }
}

/// A page's alert or confirm(), answered once whatever closes it.
@MainActor final class PageDialog {
    let text: String
    let asks: Bool
    private var reply: ((Bool) -> Void)?
    init(text: String, asks: Bool, reply: @escaping (Bool) -> Void) { self.text = text; self.asks = asks; self.reply = reply }
    func answer(_ yes: Bool) { let r = reply; reply = nil; r?(yes) }
}
