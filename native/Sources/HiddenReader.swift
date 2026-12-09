// Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
import Foundation
import WebKit

/// A browser no one sees, for a free PDF that a site gives only to a browser: some first check
/// for a robot with JavaScript, which a plain download can't pass. Nil if no PDF comes in time.
@MainActor
final class HiddenReader: NSObject, WKNavigationDelegate, WKDownloadDelegate {
    private let web = WKWebView(frame: .zero, configuration: WKWebViewConfiguration())
    private var done: CheckedContinuation<Data?, Never>?
    private var download: WKDownload?
    private var file: URL?
    private var followed = false
    private var submitted = false
    /// Set before the offer: two quick page loads must not both send the password.
    private var offering = false

    static func pdf(_ url: URL, within seconds: Double = 30) async -> Data? {
        let reader = HiddenReader()
        return await withTaskCancellationHandler {
            await withCheckedContinuation { reader.start(url, seconds, $0) }
        } onCancel: {
            Task { @MainActor in reader.finish(nil) }
        }
    }

    private func start(_ url: URL, _ seconds: Double, _ c: CheckedContinuation<Data?, Never>) {
        done = c
        web.navigationDelegate = self
        web.load(URLRequest(url: url))
        Task { [weak self] in
            try? await Task.sleep(for: .seconds(seconds))
            self?.finish(nil)
        }
    }

    private func finish(_ data: Data?) {
        guard let c = done else { return }
        done = nil
        download?.cancel(nil)
        web.stopLoading()
        web.navigationDelegate = nil
        if let file { try? FileManager.default.removeItem(at: file.deletingLastPathComponent()) }
        c.resume(returning: data)
    }

    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction) async -> WKNavigationActionPolicy {
        if a.shouldPerformDownload { return .download }
        guard let scheme = a.request.url?.scheme?.lowercased() else { return .cancel }
        return ["http", "https", "about", "blob", "data"].contains(scheme) ? .allow : .cancel
    }

    func webView(_ w: WKWebView, decidePolicyFor r: WKNavigationResponse) async -> WKNavigationResponsePolicy {
        guard r.isForMainFrame else { return .allow }
        let attachment = (r.response as? HTTPURLResponse)?.value(forHTTPHeaderField: "Content-Disposition")?
            .lowercased().hasPrefix("attachment") ?? false
        return r.response.mimeType == "application/pdf" || attachment ? .download : .allow
    }

    func webView(_ w: WKWebView, navigationAction: WKNavigationAction, didBecome d: WKDownload) { took(d) }
    func webView(_ w: WKWebView, navigationResponse: WKNavigationResponse, didBecome d: WKDownload) { took(d) }
    private func took(_ d: WKDownload) {
        download = d
        d.delegate = self
    }

    /// A landing page names its PDF for indexes: that is followed once.
    func webView(_ w: WKWebView, didFinish n: WKNavigation?) {
        #if os(macOS)
        // A library's sign-in page: the remembered sign-in, as the article window fills it in.
        if let url = w.url, !submitted, !offering {
            offering = true
            Task {
                if await LibrarySignIn.offer(w, url, submit: true) { submitted = true }
                offering = false
            }
        }
        #endif
        guard !followed else { return }
        Task {
            let js = "(document.querySelector('meta[name=\"citation_pdf_url\"]') || {}).content || ''"
            guard let s = try? await w.evaluateJavaScript(js) as? String, let next = URL(string: s),
                  ["http", "https"].contains(next.scheme?.lowercased() ?? ""), next != w.url, !followed, done != nil else { return }
            followed = true
            w.load(URLRequest(url: next))
        }
    }

    func webView(_ w: WKWebView, didFailProvisionalNavigation n: WKNavigation?, withError e: Error) {
        // Turned into a download, or replaced by the next page: not a failure.
        let e = e as NSError
        if e.domain == NSURLErrorDomain, e.code != NSURLErrorCancelled { finish(nil) }
    }

    func webViewWebContentProcessDidTerminate(_ w: WKWebView) { finish(nil) }

    func download(_ d: WKDownload, decideDestinationUsing r: URLResponse, suggestedFilename name: String) async -> URL? {
        let url = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString).appending(path: "file")
        try? FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        file = url
        return url
    }

    func downloadDidFinish(_ d: WKDownload) {
        download = nil
        let data = file.flatMap { try? Data(contentsOf: $0) }
        finish(data.flatMap { $0.starts(with: Data("%PDF-".utf8)) ? $0 : nil })
    }

    func download(_ d: WKDownload, didFailWithError e: Error, resumeData: Data?) {
        download = nil
        finish(nil)
    }
}

#if os(macOS)
/// PDFs `medsearch pdf` asks for, fetched in the hidden browser, where library sign-ins and robot checks pass.
@MainActor
enum TerminalJobs {
    private static var running = false

    static func start(_ model: SearchModel) {
        guard !running else { return }
        running = true
        Task {
            while true {
                guard let job = try? await Engine.shared.call("/native/jobs") else {
                    try? await Task.sleep(for: .seconds(3))
                    continue
                }
                guard let id = job["id"].string, let url = job["url"].string?.web else { continue }
                Task { await serve(id, url, job["title"].string ?? "", show: job["show"].bool, model) }
            }
        }
    }

    private static func serve(_ id: String, _ url: URL, _ title: String, show: Bool, _ model: SearchModel) async {
        var answer: [String: JSONValue]
        if show {
            // The library wants a sign-in the app doesn't know: the user gives it once, in the window.
            Shell.current?.show()
            try? await Task.sleep(for: .milliseconds(400))
            model.read(url, title.isEmpty ? "Library sign-in" : title)
            answer = ["shown": .flag(true), "message": .text("Sign in in the MedSearch window.")]
        } else if let pdf = await HiddenReader.pdf(url, within: 60) {
            answer = ["pdf": .text(pdf.base64EncodedString())]
        } else {
            answer = ["message": .text("MedSearch's browser found no PDF there.")]
        }
        _ = try? await Engine.shared.call("/native/jobs/\(id)", .object(answer))
    }
}
#endif
