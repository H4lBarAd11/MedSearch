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
