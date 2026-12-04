// Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
import Foundation

struct Book: Hashable, Sendable {
    let kind, title, publisher, openlibrary, borrow, preview: String?
    let bookshelf, google: Bool
    let isbn: String?
}

struct Article: Identifiable, Hashable, Sendable {
    let id: Int
    let title: String
    let authors, journal, abstract, abstractNote, doi, pmid, nct, year, accessKind, accessLink, quartile, citedBy, firstAuthor: String?
    let types, scihub: [String]
    let book: Book?
    let source: String
    var retraction, oneliner: String?

    init?(_ a: JSONValue, source: String) {
        guard let id = a["_idx"].int else { return nil }
        func text(_ k: String) -> String? { a[k].string ?? a[k].int.map(String.init) }
        self.id = id
        self.source = source
        title = text("title") ?? "No title"
        authors = text("authors"); journal = text("journal"); abstract = text("abstract"); abstractNote = text("abstract_note")
        doi = text("doi"); pmid = text("pmid"); nct = text("nct_id"); year = text("year")
        accessKind = text("access_kind"); accessLink = text("access_link"); quartile = text("quartile"); citedBy = text("cited_by")
        types = a["pub_types"].strings
        scihub = a["scihub"].string.map { [$0] } ?? a["scihub"].strings
        firstAuthor = a["author_list"].strings.first.map { String($0.prefix { $0 != "," }).trimmed }
        retraction = text("retraction"); oneliner = text("oneliner")
        let b = a["book"]
        book = b["kind"].string.map {
            Book(kind: $0, title: b["title"].string, publisher: b["publisher"].string, openlibrary: b["openlibrary"].string,
                 borrow: b["borrow"].string, preview: b["preview"].string,
                 bookshelf: b["bookshelf"].string != nil, google: b["google"].string != nil, isbn: b["isbn"].strings.first)
        }
    }

    var isFree: Bool { accessKind == "open" }
    var quartileNumber: Int? { quartile.flatMap { Int($0.dropFirst()) } }

    /// Read in a window, not as a PDF.
    var readerLabel: String? {
        guard let book else { return nil }
        return book.bookshelf ? "Read on Bookshelf" : book.openlibrary != nil || book.google ? "Read free" : nil
    }

    /// By ISBN, else title and first author. A chapter is catalogued as its book.
    var worldcat: URL? {
        guard let book else { return nil }
        let q = book.isbn.map { "bn:\($0)" } ?? (book.kind == "chapter" ? book.title ?? "" : "\(title) \(firstAuthor ?? "")").trimmed
        return q.isEmpty ? nil : "https://search.worldcat.org/search?q=\(q.queryEscaped)".web
    }
}

struct Source: Identifiable, Hashable, Sendable {
    let id, name, short: String
    var setting: String?
    /// What the key prompt says: an introduction, then the steps.
    var keyIntro = "", keySteps: [String] = []

    static let all = [
        Source(id: "pubmed", name: "PubMed / MEDLINE", short: "PubMed"),
        Source(id: "cochrane", name: "Cochrane Reviews", short: "Cochrane"),
        Source(id: "guidelines", name: "Guidelines", short: "Guidelines"),
        Source(id: "clinicaltrials", name: "ClinicalTrials.gov", short: "ClinicalTrials.gov"),
        Source(id: "arxiv", name: "arXiv", short: "arXiv"),
        Source(id: "europepmc", name: "Europe PMC", short: "Europe PMC"),
        Source(id: "openalex", name: "OpenAlex", short: "OpenAlex"),
        Source(id: "crossref", name: "Crossref", short: "Crossref"),
        Source(id: "core", name: "CORE", short: "CORE"),
        Source(id: "bookshelf", name: "NCBI Bookshelf", short: "NCBI Bookshelf"),
        Source(id: "openlibrary", name: "Open Library", short: "Open Library"),
        Source(id: "googlebooks", name: "Google Books", short: "Google Books", setting: "google_books_api_key",
               keyIntro: "Google Books answers no searches made without a key. The key is free, from a Google account.",
               keySteps: ["In the Google Cloud console, create a project and turn on the Books API.",
                          "Under APIs & Services › Credentials, choose Create credentials › API key, and copy the key it shows: one line beginning AIza.",
                          "Paste it into Settings › Google Books, and Save."]),
        Source(id: "scopus", name: "Scopus", short: "Scopus", setting: "scopus_api_key",
               keyIntro: "Scopus is a premium database from Elsevier. To search it, you need a free API key.",
               keySteps: ["Go to dev.elsevier.com and sign in (institutional access often required).",
                          "Create an API key under “My API Keys”.", "Paste it into Settings › Scopus, and Save."]),
        Source(id: "wos", name: "Web of Science", short: "Web of Science", setting: "wos_api_key",
               keyIntro: "Web of Science is a premium database from Clarivate. To search it, you need an API key.",
               keySteps: ["Go to developer.clarivate.com and request access to the WoS Starter API.",
                          "Once approved, copy your API key.", "Paste it into Settings › Web of Science, and Save."]),
        Source(id: "ieee", name: "IEEE Xplore", short: "IEEE Xplore", setting: "ieee_api_key",
               keyIntro: "IEEE Xplore is the engineering and computing library of the IEEE. To search it, you need a free API key.",
               keySteps: ["Go to developer.ieee.org, register and request a key for the Metadata Search API.",
                          "Once it is active (this can take a while), copy the key.", "Paste it into Settings › IEEE Xplore, and Save."]),
        Source(id: "semanticscholar", name: "Semantic Scholar", short: "Semantic Scholar", setting: "semantic_scholar_api_key",
               keyIntro: "Semantic Scholar refuses most searches made without a key. The key is free.",
               keySteps: ["Fill in the request form at semanticscholar.org/product/api.", "Semantic Scholar sends the key by email.",
                          "Paste it into Settings › Semantic Scholar, and Save."]),
    ]
}

struct Person: Hashable, Sendable {
    var name: String
    var raw: JSONValue          // what the engine is sent back
    var hint: String?
    init(name: String) { self.name = name; raw = .object(["name": .text(name)]) }
    init?(_ v: JSONValue) {
        guard let n = v["name"].string else { return nil }
        name = n; hint = v["hint"].string
        raw = .object(["name": .text(n), "hint": .text(hint ?? ""), "openalex": v["openalex"], "orcid": v["orcid"]])
    }
    /// OpenAlex knows exactly which one.
    var picked: Bool { raw["openalex"] != .null }
}

/// A search as sent, saved and run again.
struct Search: Sendable {
    var query = "", sources: [String] = [], perSource = 10
    var yearFrom = "", yearTo = ""
    var strict = true, newestFirst = false
    var author, institution: Person?
    var languages: [String] = []

    var json: [String: JSONValue] {
        ["query": .text(query), "sources": .list(sources.map(JSONValue.text)), "max_results": .number(Double(perSource)),
         "year_from": yearFrom.trimmed.isEmpty ? .null : .text(yearFrom.trimmed), "year_to": yearTo.trimmed.isEmpty ? .null : .text(yearTo.trimmed),
         "strict": .flag(strict), "sort": .text(newestFirst ? "date" : "relevance"),
         "author": author?.raw ?? .null, "institution": institution?.raw ?? .null, "languages": .list(languages.map(JSONValue.text))]
    }

    static func describe(_ query: String, _ author: String?, _ institution: String?) -> String {
        let said = [author.map { "author: \($0)" }, institution.map { "institution: \($0)" }].compactMap { $0 }.joined(separator: "; ")
        return said.isEmpty ? query : query.isEmpty ? said : "\(query) (\(said))"
    }
    var described: String { Self.describe(query, author?.name, institution?.name) }
}

struct SavedSearch: Identifiable, Hashable, Sendable {
    let id, name, described: String
    let raw: JSONValue
    init?(_ v: JSONValue) {
        guard let id = v["id"].string else { return nil }
        self.id = id; raw = v
        described = Search.describe(v["query"].string ?? "", v["author"]["name"].string, v["institution"]["name"].string)
        name = v["name"].string ?? described
    }
}
