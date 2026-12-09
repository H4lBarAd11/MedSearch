// Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
import Foundation
import Observation
import SwiftUI

/// One native alert: a message, a question, or a question with a field.
struct Notice {
    var title: String
    var text = ""
    var ok = "OK"
    var asks = false, destructive = false
    var field: String?
    var action: ((String) -> Void)?
    var cancel = "Cancel"
    var onCancel: (() -> Void)?
}

/// What the dock and the sources button open.
enum Panel: String { case sources, options, history, guidelines, assistant, ai, settings, help }

enum Sheet: Identifiable, Hashable {
    case explain(Article), citations(Article), export, pdf(PageTarget)
    var id: String {
        switch self {
        case .explain(let a): "explain\(a.id)"
        case .citations(let a): "citations\(a.id)"
        case .export: "export"
        case .pdf(let p): "pdf\(p.url)"
        }
    }
}

struct PageTarget: Hashable, Codable, Identifiable { let url: URL, title: String; var paper: Paper?; var id: URL { url } }

/// One database's results.
struct SourceGroup: Identifiable {
    let name: String
    var ids: [Int] = []
    var searching = true
    var problem, note: String?
    var id: String { name }
}

struct Message: Identifiable, Hashable { let id = UUID(); let mine: Bool; var text: String; var read: [Int] = [] }

@MainActor @Observable
final class SearchModel {
    // The search
    var query = ""
    var sources: Set<String> = ["pubmed"]
    var yearFrom = ""
    var yearTo = ""
    var perSource = 10
    var newestFirst = false
    var strict = true
    var author: Person?
    var institution: Person?
    var languages: [String] = []
    // The result filters
    var freeOnly = false
    var studyType = ""
    var quartiles = ""           // "", "Q1" or "Q1Q2"

    var articles: [Article] = []
    var groups: [SourceGroup] = []
    var mesh: [(text: String, spelling: Bool)] = []
    var searching = false
    var status = "Ready — choose sources and enter a query"
    var failed = false
    var progress = ""
    var lastSearch: Search?
    var canLoadMore = false
    var doiLookup = 0

    // What is open
    var panel: Panel?
    var sheet: Sheet?
    var page: PageTarget?          // iPhone and iPad; the Mac opens a window
    var synthesisOpen = false
    var notice: Notice?
    var toast: String?
    var jump: Int?

    // From the engine
    var version = ""
    var keyed: Set<String> = []
    var languageNames: [(code: String, name: String)] = []
    var appearance = "system"
    var history: [String] = []
    var saved: [SavedSearch] = []
    var libraries: [Library] = Library.builtIn
    var activeLibrary = 0
    var resourcePresets: [Resource] = []
    var resourcesOn: [String] = []
    var ownResources: [Resource] = []
    var aiOn = false
    var hasAIKey = false
    var aiProvider = "anthropic"
    /// The installed Mac app, which updates and uninstalls itself; never a trial.
    var installed = false
    var defaultSource = "pubmed"
    /// Bumped to put the cursor in the search box.
    var focusSearch = 0

    // The assistant and the synthesis
    var messages: [Message] = []
    var suggestions: [String] = []
    var suggestionsLoaded = false
    var thinking = false
    var synthesis = ""
    var synthesising = false

    @ObservationIgnored var task: Task<Void, Never>?
    @ObservationIgnored var chat: Task<Void, Never>?
    @ObservationIgnored var synthesisTask: Task<Void, Never>?
    @ObservationIgnored private var toastTask: Task<Void, Never>?
    @ObservationIgnored var openWindow: ((PageTarget) -> Void)?
    @ObservationIgnored var lastUpdateCheck = Date.distantPast

    /// Something else is in front of the search window.
    func covered(narrow: Bool) -> Bool {
        if sheet != nil || page != nil { return true }
        switch panel {
        case nil: return narrow && synthesisOpen
        case .assistant: return narrow
        default: return true
        }
    }

    /// Spoken too: VoiceOver doesn't read a note that comes and goes on its own.
    func announce(_ text: String) { AccessibilityNotification.Announcement(text).post() }

    func say(_ text: String) {
        announce(text)
        toast = text
        toastTask?.cancel()
        toastTask = Task { try? await Task.sleep(for: .seconds(3)); if !Task.isCancelled { toast = nil } }
    }

    func fail(_ text: String, _ title: String = "Something went wrong") { notice = Notice(title: title, text: text) }

    /// Closes what is open, then shows the alert: iOS shows none over a sheet that is closing.
    func close(then notice: Notice? = nil) {
        let wait = panel != nil || sheet != nil
        panel = nil; sheet = nil
        guard let notice else { return }
        Task { if wait { try? await Task.sleep(for: .milliseconds(600)) }; self.notice = notice }
    }

    func post(_ path: String, _ body: [String: JSONValue]) {
        Task { _ = try? await Engine.shared.call(path, .object(body)) }
    }

    // ── Starting ──
    func start() async {
        guard version.isEmpty else { return }
        do {
            let v = try await Engine.shared.call("/native/start")
            version = v["version"].string ?? ""
            sources = Set(v["sources"].strings)
            keyed = Set(v["keyed"].strings)
            sources = sources.filter { id in Source.all.first { $0.id == id }.map(usable) ?? false }
            languages = v["languages"].strings
            languageNames = v["language_names"].list.compactMap { $0.strings.count == 2 ? ($0.strings[0], $0.strings[1]) : nil }
            appearance = v["appearance"].string ?? "system"
            history = v["history"].strings.reversed()
            saved = v["saved"].list.compactMap(SavedSearch.init)
            take(libraries: v)
            aiOn = v["ai_on"].bool
            hasAIKey = v["has_ai_key"].bool
            aiProvider = v["ai_provider"].string ?? "anthropic"
            installed = v["installed"].bool
            defaultSource = v["default_source"].string ?? "pubmed"
            applyAppearance()
            if v["show_onboarding"].bool { panel = .help }
            #if os(macOS)
            TerminalJobs.start(self)
            #endif
        } catch { fail(error.localizedDescription, "The search engine didn't start") }
    }

    func take(libraries v: JSONValue) {
        libraries = Library.merged(v["institution_proxies"].list)
        activeLibrary = v["active_proxy"].int ?? 0
        resourcesOn = v["library_resources"]["on"].strings
        ownResources = v["library_resources"]["own"].list.compactMap { r in
            guard let n = r["name"].string, let u = r["url"].string else { return nil }
            return Resource(id: n + u, name: n, url: u, own: true)
        }
        let presets = v["resource_presets"].list.compactMap { r -> Resource? in
            guard let i = r["id"].string, let n = r["name"].string, let u = r["url"].string else { return nil }
            return Resource(id: i, name: n, url: u)
        }
        if !presets.isEmpty { resourcePresets = presets }
    }

    func setAppearance(_ value: String) {
        appearance = value
        applyAppearance()
        post("/appearance", ["appearance": .text(value)])
    }

    func applyAppearance() {
        #if os(macOS)
        NSApp.appearance = appearance == "light" ? NSAppearance(named: .aqua) : appearance == "dark" ? NSAppearance(named: .darkAqua) : nil
        #else
        let style: UIUserInterfaceStyle = appearance == "light" ? .light : appearance == "dark" ? .dark : .unspecified
        for case let scene as UIWindowScene in UIApplication.shared.connectedScenes {
            for window in scene.windows { window.overrideUserInterfaceStyle = style }
        }
        #endif
    }

    // ── Databases ──
    func usable(_ s: Source) -> Bool { s.setting == nil || keyed.contains(s.id) }

    func toggle(_ s: Source) {
        if sources.contains(s.id) { sources.remove(s.id) } else {
            guard usable(s) else {
                close(then: Notice(title: "\(s.name) needs an API key",
                                   text: ([s.keyIntro] + s.keySteps.enumerated().map { "\($0 + 1). \($1)" }).joined(separator: "\n\n"),
                                   ok: "Open Settings", asks: true, action: { _ in self.panel = .settings }))
                return
            }
            sources.insert(s.id)
        }
        rememberSources()
    }

    var everySource: Bool { Source.all.filter(usable).allSatisfy { sources.contains($0.id) } }

    func toggleAllSources() {
        sources = everySource ? [] : Set(Source.all.filter(usable).map(\.id))
        rememberSources()
    }

    private var chosen: [String] { Source.all.map(\.id).filter(sources.contains) }
    private func rememberSources() { post("/sources", ["sources": .list(chosen.map(JSONValue.text))]) }

    var sourcesLabel: String {
        guard let first = Source.all.first(where: { sources.contains($0.id) }) else { return "No source" }
        return sources.count > 1 ? "\(first.short) + \(sources.count - 1)" : first.short
    }

    // ── Languages ──
    func languageName(_ code: String) -> String { languageNames.first { $0.code == code }?.name ?? code }

    func setLanguages(_ list: [String]) {
        languages = (list.contains("en") ? ["en"] : []) + list.filter { $0 != "en" }
        post("/languages", ["languages": .list(languages.map(JSONValue.text))])
    }

    func addLanguage(_ code: String) {
        guard !languages.contains(code) else { return }
        setLanguages(languages.isEmpty ? ["en"] + (code == "en" ? [] : [code]) : languages + [code])
    }

    // ── Results ──
    func article(_ id: Int) -> Article? {
        articles.indices.contains(id) && articles[id].id == id ? articles[id] : articles.first { $0.id == id }
    }

    func passes(_ a: Article) -> Bool {
        (!freeOnly || a.isFree) && (studyType.isEmpty || a.types.contains(studyType))
            && (quartiles.isEmpty || a.quartile == "Q1" || (quartiles == "Q1Q2" && a.quartile == "Q2"))
    }
    var filtering: Bool { freeOnly || !studyType.isEmpty || !quartiles.isEmpty }
    var shown: [Article] { articles.filter(passes) }

    var types: [String] {
        let order = ["Meta-analysis", "Systematic review", "Guideline", "RCT", "Clinical trial", "Observational", "Review",
                     "Case report", "Preprint", "Registered trial", "Book"]
        let present = Set(articles.flatMap(\.types))
        return order.filter(present.contains)
    }

    /// The words of the search box that run as typed.
    var isPower: Bool {
        query.range(of: #"\b(AND|OR|NOT)\b"#, options: .regularExpression) != nil
            || query.range(of: #"\[[a-zA-Z/ ]+\]"#, options: .regularExpression) != nil
            || query.range(of: #""[^"]+""#, options: .regularExpression) != nil
    }

    func home() {
        stop()
        closeSynthesis()
        articles = []; groups = []; mesh = []; lastSearch = nil; canLoadMore = false
        query = ""; yearFrom = ""; yearTo = ""; author = nil; institution = nil
        perSource = 10; strict = true; newestFirst = false
        status = "Ready — choose sources and enter a query"; failed = false; progress = ""
        chat?.cancel(); thinking = false
        messages = []; suggestions = []; suggestionsLoaded = false
        panel = nil
    }

    // ── Searching ──
    func stop() {
        guard searching else { return }
        task?.cancel(); task = nil; searching = false; progress = ""
        status = "Search stopped · \(articles.count) result\(articles.count == 1 ? "" : "s") kept"
        for i in groups.indices { groups[i].searching = false }
        tidyGroups()
    }

    private func tidyGroups() { groups.removeAll { $0.ids.isEmpty && $0.problem == nil && $0.note == nil && !$0.searching } }

    func search() {
        guard !searching else { return }
        let words = query.trimmed
        guard !words.isEmpty || author != nil || institution != nil else {
            fail("Type what you are looking for in the search box, or set an author or an institution under Options.", "No search terms"); return
        }
        guard !sources.isEmpty else { fail("Open the sources button and tick at least one database.", "No database selected"); return }
        panel = nil
        closeSynthesis()
        suggestions = []; suggestionsLoaded = false
        articles = []; groups = []; mesh = []; doiLookup = 0
        freeOnly = false; studyType = ""; quartiles = ""
        let s = Search(query: words, sources: chosen, perSource: perSource, yearFrom: yearFrom, yearTo: yearTo, strict: strict,
                       newestFirst: newestFirst, author: author, institution: institution, languages: languages)
        lastSearch = s
        if !words.isEmpty { history = Array(([words] + history.filter { $0 != words }).prefix(10)) }
        run(s, more: false)
    }

    func loadMore() {
        guard !searching, var s = lastSearch else { return }
        s.perSource = perSource
        run(s, more: true)
    }

    private func run(_ s: Search, more: Bool) {
        searching = true; failed = false; canLoadMore = false
        status = more ? "Finding more…" : "Searching…"
        var body = s.json
        body["load_more"] = .flag(more)
        let before = articles.count
        task = Task {
            var missing: (count: Int, text: String)?
            var errors: [(String, String)] = []
            do {
                for try await ev in Engine.shared.events("/search_stream", .object(body)) {
                    // A cancelled stream still hands over what it had already received.
                    if Task.isCancelled { break }
                    switch ev["type"].string {
                    case "mesh": mesh = ev["mesh"].list.compactMap { m in m["text"].string.map { ($0, m["type"].string == "spelling") } }
                    case "doi_lookup": doiLookup = ev["dois"].list.count
                    case "source_start":
                        let n = ev["total"].int ?? 0, many = n == 1 ? "" : "s"
                        status = doiLookup > 0 ? "Looking up \(doiLookup) DOI\(doiLookup == 1 ? "" : "s") in \(n) source\(many)…" : "Searching \(n) source\(many)…"
                        progress = "· \(ev["done"].int ?? 0) of \(n) sources done"
                        edit(ev["source"].string) { $0.searching = true; $0.problem = nil }
                    case "article":
                        if let a = Article(ev["article"], source: ev["source"].string ?? "") {
                            articles.append(a)
                            edit(ev["source"].string) { $0.ids.append(a.id) }
                        }
                    case "oneliner": if let i = place(ev["idx"].int) { articles[i].oneliner = ev["text"].string }
                    case "retraction": if let i = place(ev["idx"].int) { articles[i].retraction = ev["retraction"].string }
                    case "source_done":
                        edit(ev["source"].string) { g in
                            g.searching = false
                            if g.problem == nil {
                                g.note = ev["note"].string ?? (g.ids.isEmpty ? "No results from this source." : nil)
                            }
                        }
                        let done = ev["done_sources"].int ?? 0, all = ev["total_sources"].int ?? 0
                        progress = done < all ? "· \(done) of \(all) sources done" : ""
                    case "source_error":
                        let text = ev["text"].string ?? "No answer."
                        errors.append((ev["source"].string ?? "A source", text))
                        edit(ev["source"].string) { $0.searching = false; $0.problem = text }
                    case "doi_missing": missing = (ev["count"].int ?? 0, ev["text"].string ?? "")
                    case "error":
                        failed = true; status = ev["text"].string ?? "The search failed."
                        fail(status, "The search failed")
                    default: break
                    }
                }
            } catch {
                if Task.isCancelled { return }
                failed = true; status = "Search failed: \(error.localizedDescription)"
                fail(error.localizedDescription, "The search failed")
            }
            if Task.isCancelled { return }
            searching = false; progress = ""
            for i in groups.indices { groups[i].searching = false }
            tidyGroups()
            let n = articles.count
            if failed { return }
            status = "Found \(n) unique article\(n == 1 ? "" : "s")"
            announce(status)
            if s.newestFirst {
                for i in groups.indices {
                    groups[i].ids.sort { (year($0), $1) > (year($1), $0) }
                }
            }
            report(errors, missing, n)
            if n > 0, doiLookup == 0 {
                if !more || n > before { canLoadMore = true } else { say("No more results to load.") }
            }
        }
    }

    private func year(_ id: Int) -> Int { article(id)?.year.flatMap { Int($0.prefix(4)) } ?? -1 }
    private func place(_ id: Int?) -> Int? { id.flatMap { id in articles.firstIndex { $0.id == id } } }

    private func edit(_ name: String?, _ change: (inout SourceGroup) -> Void) {
        guard let name else { return }
        if let i = groups.firstIndex(where: { $0.name == name }) { change(&groups[i]) } else {
            var g = SourceGroup(name: name)
            change(&g)
            groups.append(g)
        }
    }

    private func report(_ errors: [(String, String)], _ missing: (count: Int, text: String)?, _ n: Int) {
        let lines = errors.map { "\($0.0): \($0.1)" } + [missing?.text].compactMap { $0 }
        guard !lines.isEmpty else { return }
        let title = errors.count == 1 ? "\(errors[0].0) returned no results" : !errors.isEmpty ? "\(errors.count) sources returned no results"
            : missing?.count == 1 ? "DOI not found" : "\(missing?.count ?? 0) DOIs not found"
        let rest = n == 0 ? "" : !errors.isEmpty ? "\n\nThe other sources’ results are shown." : "\n\nThe papers that were found are shown."
        fail(lines.joined(separator: "\n\n") + rest, title)
    }

    // ── Saved and recent searches ──
    func export() {
        if articles.isEmpty { fail("No articles to export.") }
        else if shown.isEmpty { fail("The filters hide every result. Change them to export something.", "Nothing to export") }
        else { sheet = .export }
    }

    func saveSearch() {
        guard let s = lastSearch else { fail("Run a search first."); return }
        notice = Notice(title: "Name this saved search", ok: "Save", asks: true, field: s.described) { name in
            Task {
                var body = s.json
                body["max_results"] = .number(Double(s.perSource))
                body["name"] = .text(name.trimmed.isEmpty ? s.described : name.trimmed)
                do {
                    let r = try await Engine.shared.call("/saved", .object(body))
                    self.saved = r["saved"].list.compactMap(SavedSearch.init)
                    self.say("Search saved.")
                } catch { self.fail(error.localizedDescription, "Couldn’t save the search") }
            }
        }
    }

    func run(saved s: SavedSearch) {
        let v = s.raw
        query = v["query"].string ?? ""
        perSource = v["max_results"].int ?? 10
        yearFrom = v["year_from"].string ?? v["year_from"].int.map(String.init) ?? ""
        yearTo = v["year_to"].string ?? v["year_to"].int.map(String.init) ?? ""
        strict = v["strict"] != .flag(false)
        newestFirst = v["sort"].string == "date"
        author = Person(v["author"]); institution = Person(v["institution"])
        sources = Set(v["sources"].strings)
        stop()
        search()
    }

    func delete(_ s: SavedSearch) {
        saved.removeAll { $0.id == s.id }
        Task { _ = try? await Engine.shared.call("/saved/\(s.id.queryEscaped)", nil, method: "DELETE") }
    }

    func clearSaved() {
        close(then: Notice(title: "Remove all saved searches?", text: "This cannot be undone.", ok: "Remove All", asks: true, destructive: true) { _ in
            self.saved = []
            self.post("/saved/clear", [:])
        })
    }

    func deleteRecent(_ q: String) { history.removeAll { $0 == q }; post("/history/delete", ["query": .text(q)]) }
    func clearRecent() { history = []; post("/history/clear", [:]) }

    // ── Libraries ──
    var library: Library? { libraries.indices.contains(activeLibrary) && libraries[activeLibrary].ready ? libraries[activeLibrary] : nil }
    var resources: [Resource] { resourcePresets.filter { resourcesOn.contains($0.id) } + ownResources }

    func pickLibrary(_ i: Int) { activeLibrary = i; post("/proxy/active", ["index": .number(Double(i))]) }

    /// A window of the app's own, with the library's sign-in.
    func read(_ url: URL, _ title: String, _ paper: Paper? = nil) {
        let target = PageTarget(url: url, title: title, paper: paper)
        #if os(macOS)
        openWindow?(target)
        #else
        let wait = panel != nil || sheet != nil
        panel = nil; sheet = nil
        Task { if wait { try? await Task.sleep(for: .milliseconds(600)) }; page = target }
        #endif
    }

    func openScholar() {
        let q = query.trimmed
        guard !q.isEmpty || author != nil else {
            close(then: Notice(title: "Nothing to search for", text: "Type what to look for in the search box, or set an author under Options, then open Google Scholar.")); return
        }
        panel = nil
        if institution != nil { say("Google Scholar can’t be narrowed to an institution: it opens without it.") }
        if let url = Scholar.url(q, yearFrom, yearTo, author?.name) { read(url, "Google Scholar") }
    }

    func open(_ r: Resource) {
        let q = query.trimmed
        guard !q.isEmpty else { close(then: Notice(title: "Nothing to search for", text: "Type what to look for in the search box, then open \(r.name).")); return }
        panel = nil
        if author != nil || institution != nil { say("\(r.name) can’t be narrowed to an author or an institution: it opens with the words only.") }
        if let url = r.search(q) { read(library?.proxied(url) ?? url, r.name) }
    }

    // ── Zotero ──
    func sendToZotero(_ a: Article) async -> Bool {
        do {
            let r = try await Engine.shared.call("/export/zotero/single", .object(["idx": .number(Double(a.id))]))
            if r["ok"].bool { say(r["message"].string ?? "Sent to Zotero."); return true }
            let text = r["message"].string ?? "Could not send to Zotero."
            notice = r["need_key"].bool
                ? Notice(title: "Save to Zotero", text: text, ok: "Open Settings", asks: true, action: { _ in self.panel = .settings })
                : Notice(title: "Couldn’t send to Zotero", text: text)
        } catch { fail(error.localizedDescription, "Couldn’t send to Zotero") }
        return false
    }

    // ── AI ──
    static let providers = [("anthropic", "Anthropic"), ("openrouter", "OpenRouter"), ("local", "Local")]
    var aiThrough: String { !hasAIKey ? "" : aiProvider == "local" ? ", through your local model" : ", through your \(aiProvider == "openrouter" ? "OpenRouter" : "Anthropic") key" }
    var aiNeeds: String { aiProvider == "local" ? "Needs a local model: pick one in Settings."
                                                : "AI isn’t set up yet. In Settings, pick a free local model, or add an Anthropic or OpenRouter API key." }

    func setAI(_ on: Bool) {
        if on, !hasAIKey {
            close(then: Notice(title: "AI isn’t set up", text: aiNeeds, ok: "Open Settings", asks: true, action: { _ in self.panel = .settings }))
            return
        }
        aiOn = on
        post("/ai/toggle", ["enabled": .flag(on)])
        if !on { closeSynthesis(); chat?.cancel(); thinking = false; if panel == .assistant { panel = nil } }
    }

    func openSynthesis() {
        guard !articles.isEmpty else { fail("Run a search first."); return }
        if panel == .assistant { panel = nil }
        synthesisTask?.cancel()
        synthesis = ""; synthesising = true; synthesisOpen = true
        synthesisTask = Task {
            let writing = Writing("Writing a synthesis", "\(articles.count) papers")
            defer { writing.end() }
            do {
                for try await ev in Engine.shared.events("/synthesis") {
                    if Task.isCancelled { break }
                    if ev["type"].string == "chunk" { synthesis += ev["text"].string ?? ""; writing.step() }
                    if ev["type"].string == "error" { throw Engine.Failure(text: ev["text"].string ?? "The AI gave no answer.") }
                }
            } catch {
                if Task.isCancelled { return }
                if synthesis.isEmpty { synthesisOpen = false }
                synthesising = false
                fail(error.localizedDescription, "Couldn’t write the synthesis")
            }
            if !Task.isCancelled { synthesising = false; announce("The synthesis is written.") }
        }
    }

    func stopSynthesis() {
        guard synthesising else { return }
        synthesisTask?.cancel(); synthesising = false
        if !synthesis.isEmpty { synthesis += "\n\n— stopped —" }
    }

    func closeSynthesis() { synthesisTask?.cancel(); synthesising = false; synthesisOpen = false }

    func loadSuggestions() async {
        guard !articles.isEmpty, !suggestionsLoaded, let r = try? await Engine.shared.call("/assistant/suggestions") else { return }
        suggestions = r["suggestions"].strings
        suggestionsLoaded = !suggestions.isEmpty
    }

    func ask(_ text: String) {
        let words = text.trimmed
        guard !words.isEmpty, !thinking else { return }
        suggestions = []
        messages.append(Message(mine: true, text: words))
        thinking = true
        let sent = messages.map { JSONValue.object(["role": .text($0.mine ? "user" : "assistant"), "content": .text($0.text)]) }
        chat = Task {
            let writing = Writing("Answering", words)
            defer { writing.end() }
            do {
                var started = false
                var read: [Int] = []
                await readFree(["question": .text(words)])
                for try await ev in Engine.shared.events("/assistant/chat", .object(["messages": .list(sent)])) {
                    if Task.isCancelled { break }
                    if ev["type"].string == "basis" { read = ev["read"].list.compactMap(\.int) }
                    if ev["type"].string == "chunk" {
                        if !started { messages.append(Message(mine: false, text: "", read: read)); started = true }
                        if let last = messages.indices.last, !messages[last].mine { messages[last].text += ev["text"].string ?? "" }
                        writing.step()
                    }
                    if ev["type"].string == "error" {
                        // Dropped, so it is not sent back as context.
                        if started, messages.last?.mine == false { messages.removeLast() }
                        throw Engine.Failure(text: ev["text"].string ?? "The AI gave no answer.")
                    }
                }
            } catch {
                if Task.isCancelled { return }
                fail(error.localizedDescription, "The assistant couldn’t answer")
            }
            if !Task.isCancelled { thinking = false; announce("The assistant has answered.") }
        }
    }
}
