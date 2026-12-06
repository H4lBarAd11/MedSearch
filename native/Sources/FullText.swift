// Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
import PDFKit
import SwiftUI

/// Which paper a PDF or page belongs to.
struct Paper: Hashable, Codable, Sendable {
    let title: String
    let doi, pmid: String?
    init(_ a: Article) { title = a.title; doi = a.doi; pmid = a.pmid }
    var json: JSONValue { .object(["title": .text(title), "doi": .optional(doi), "pmid": .optional(pmid)]) }
}

/// Hands the engine the text of what the user opens, for a local model to read.
enum FullText {
    static func keep(pdf: Data, of paper: Paper?, title: String, url: URL) async {
        let text = await Task.detached { PDFDocument(data: pdf)?.string ?? "" }.value
        await keep(text, kind: "pdf", of: paper, title: title, url: url)
    }

    static func keep(_ text: String, kind: String, of paper: Paper?, title: String, url: URL) async {
        guard text.count > 2000 else { return }
        _ = try? await Engine.shared.call("/fulltext", .object(["text": .text(text), "kind": .text(kind), "article": paper?.json ?? .null,
                                                                "title": .text(title), "url": .text(url.absoluteString)]))
    }
}

extension SearchModel {
    var readsFullTexts: Bool { aiOn && aiProvider == "local" }

    /// Reads the free PDFs an answer may need. One that can't be read is left out.
    func readFree(_ body: [String: JSONValue]) async {
        guard readsFullTexts, let r = try? await Engine.shared.call("/fulltext/wanted", .object(body)) else { return }
        let wanted = r["pdfs"].list.compactMap { w -> (Article, URL)? in
            guard let i = w["idx"].int, let a = article(i), let u = w["url"].string?.web else { return nil }
            return (a, u)
        }
        guard !wanted.isEmpty else { return }
        await withTaskGroup(of: Bool.self) { group in
            for (a, url) in wanted {
                group.addTask {
                    var pdf: Data?
                    if let (bytes, type) = try? await Engine.shared.data("/pdf_proxy?free=1&url=\(url.absoluteString.queryEscaped)"), type.contains("pdf") {
                        pdf = bytes
                    } else {
                        pdf = await HiddenReader.pdf(url)
                    }
                    if let pdf { await FullText.keep(pdf: pdf, of: Paper(a), title: a.title, url: url) }
                    return false
                }
            }
            // A slow site must not hold up the answer.
            group.addTask { try? await Task.sleep(for: .seconds(20)); return true }
            var left = wanted.count
            while left > 0, let late = await group.next(), !late { left -= 1 }
            group.cancelAll()
        }
    }
}
