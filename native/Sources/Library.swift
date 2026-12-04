// Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
import Foundation

struct Library: Identifiable, Hashable, Sendable {
    var id: String
    var label, url, openurl: String
    var remember = false
    var predefined: Bool { Self.builtIn.contains { $0.id == id } }
    var ready: Bool { !url.trimmed.isEmpty }

    /// Addresses are the user's to fill in. openurl: the library's own catalogue.
    static let builtIn = [
        Library(id: "unitn", label: "UniTN", url: "https://ezp.biblio.unitn.it",
                openurl: "https://strutture-provincia.primo.exlibrisgroup.com/discovery/openurl?institution=39SBT_INST&vid=39SBT_INST:39SBT_UNI_TN"),
        Library(id: "asuit", label: "ASUIT", url: "", openurl: ""),
        Library(id: "fbk", label: "FBK", url: "", openurl: ""),
    ]

    static func merged(_ saved: [JSONValue]) -> [Library] {
        let known = builtIn.map { base in
            guard let s = saved.first(where: { $0["id"].string == base.id }) else { return base }
            var l = base
            // An emptied address is a choice too.
            if case .text(let u) = s["url"] { l.url = u }
            if case .text(let u) = s["openurl"] { l.openurl = u }
            l.remember = s["remember_signin"].bool
            return l
        }
        return known + saved.filter { $0["id"].string == nil }.map {
            Library(id: UUID().uuidString, label: $0["label"].string ?? "Institution", url: $0["url"].string ?? "",
                    openurl: $0["openurl"].string ?? "", remember: $0["remember_signin"].bool)
        }
    }

    var json: JSONValue {
        var out: [String: JSONValue] = ["label": .text(label.trimmed.isEmpty ? "Institution" : label.trimmed), "url": .text(url.trimmed)]
        if predefined { out["id"] = .text(id) }
        // A predefined library's only when changed, so the built-in one can be corrected later.
        let preset = Self.builtIn.first { $0.id == id }?.openurl
        if preset.map({ $0 != openurl.trimmed }) ?? !openurl.trimmed.isEmpty { out["openurl"] = .text(openurl.trimmed) }
        if remember { out["remember_signin"] = .flag(true) }
        return .object(out)
    }

    /// Through the library's proxy: EZProxy (both modes) or OpenAthens.
    func proxied(_ link: URL) -> URL {
        let p = url.trimmed
        guard !p.isEmpty else { return link }
        if p.hasSuffix("=") || p.lowercased().contains("?url=") { return (p + link.absoluteString.queryEscaped).web ?? link }
        let bare = p.replacingOccurrences(of: "^https?://", with: "", options: [.regularExpression, .caseInsensitive])
        if !bare.contains("/"), !bare.contains("?"), var parts = URLComponents(url: link, resolvingAgainstBaseURL: false), let host = parts.host {
            parts.host = host.replacingOccurrences(of: "-", with: "--").replacingOccurrences(of: ".", with: "-") + "." + bare
            return parts.url ?? link
        }
        let rest = link.absoluteString.replacingOccurrences(of: "^https?://", with: "", options: .regularExpression)
        return ((p.hasSuffix("/") ? String(p.dropLast()) : p) + "/" + rest).web ?? link
    }

    /// The library's own page for a book. A chapter is asked as a chapter of its book.
    func page(for a: Article) -> URL? {
        let base = openurl.trimmed
        guard let b = a.book, !base.isEmpty else { return nil }
        let chapter = b.kind == "chapter"
        let title = (chapter ? b.title : a.title) ?? ""
        guard b.isbn != nil || !title.trimmed.isEmpty else { return nil }
        let year = a.year.flatMap { $0.range(of: #"^\d{4}$"#, options: .regularExpression) == nil ? nil : $0 }
        let fields: [(String, String?)] = [
            ("url_ver", "Z39.88-2004"), ("ctx_ver", "Z39.88-2004"), ("rft_val_fmt", "info:ofi/fmt:kev:mtx:book"),
            ("rft.genre", chapter ? "bookitem" : "book"), ("rft.atitle", chapter ? a.title : nil), ("rft.btitle", title),
            ("rft.isbn", b.isbn), ("rft.aulast", a.firstAuthor), ("rft.date", year), ("rft.pub", b.publisher),
            ("rft_id", a.doi.map { "info:doi/\($0)" })]
        let query = fields.compactMap { k, v in v.map(\.trimmed).flatMap { $0.isEmpty ? nil : "\(k)=\($0.queryEscaped)" } }.joined(separator: "&")
        let glue = !base.contains("?") ? "?" : base.hasSuffix("?") || base.hasSuffix("&") ? "" : "&"
        return (base + glue + query).web
    }
}

struct Resource: Identifiable, Hashable, Sendable {
    var id, name, url: String
    var own = false
    func search(_ q: String) -> URL? { url.replacingOccurrences(of: "{q}", with: q.queryEscaped).web }

    static func problem(_ name: String, _ url: String) -> String? {
        if name.isEmpty { return "A library resource has no name." }
        if url.range(of: #"^https?://[^\s/]+\.\S+$"#, options: [.regularExpression, .caseInsensitive]) == nil || url.count > 1000 {
            return "\(name): the search address must be a web address, beginning https://, with no spaces."
        }
        if !url.contains("{q}") {
            return "\(name): the search address needs {q} where the words go. Search the site for one word, copy the address, and put {q} in place of the word."
        }
        return nil
    }
}

/// Scholar has no API, so its page is opened. Its author: operator wants "J Doe".
enum Scholar {
    private static let particles: Set = ["van", "von", "der", "den", "de", "del", "della", "dei", "degli", "di", "da", "dos", "das",
                                         "do", "du", "le", "la", "ter", "ten", "bin", "al", "el"]
    static func author(_ full: String) -> String {
        let name = full.replacingOccurrences(of: "\"", with: " ").split(whereSeparator: \.isWhitespace).joined(separator: " ")
        var family: String, given: String
        if let comma = name.firstIndex(of: ",") {
            family = String(name[..<comma]).trimmed
            given = String(name[name.index(after: comma)...]).trimmed
        } else {
            let words = name.split(separator: " ").map(String.init)
            guard !words.isEmpty else { return "" }
            var i = words.count - 1
            while i > 0, particles.contains(words[i - 1].lowercased()) { i -= 1 }
            family = words[i...].joined(separator: " ")
            given = words[..<i].joined(separator: " ")
            if words.count > 1, words.last!.range(of: #"^(?:[A-Z]\.?){1,3}$"#, options: .regularExpression) != nil {
                family = words.dropLast().joined(separator: " ")
                given = words.last!
            }
        }
        return given.first(where: \.isLetter).map { "\($0.uppercased()) \(family)" } ?? family
    }

    static func url(_ query: String, _ from: String, _ to: String, _ who: String?) -> URL? {
        let words = [query, who.map { "author:\"\(author($0))\"" } ?? ""].filter { !$0.isEmpty }.joined(separator: " ")
        var link = "https://scholar.google.com/scholar?q=\(words.queryEscaped)"
        for (key, year) in [("as_ylo", from.trimmed), ("as_yhi", to.trimmed)] where year.range(of: #"^\d{4}$"#, options: .regularExpression) != nil {
            link += "&\(key)=\(year)"
        }
        return link.web
    }
}
