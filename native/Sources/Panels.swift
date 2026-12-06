// Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
import SwiftUI

private extension View {
    func panel(_ width: CGFloat, _ height: CGFloat) -> some View {
        formStyle(.grouped).macButtons()
            #if os(macOS)
            .frame(width: width, height: height)
            #else
            .modifier(PanelSize(width: width, height: height))
            #endif
            .presentationDetents([.medium, .large])
    }
}

#if os(iOS)
/// The width a popover needs on an iPad; on a phone, the screen's: Display Zoom leaves 320 points.
private struct PanelSize: ViewModifier {
    let width, height: CGFloat
    @Environment(\.horizontalSizeClass) private var size
    func body(content: Content) -> some View {
        content.frame(minWidth: size == .compact ? nil : width, minHeight: height)
    }
}
#endif

struct SourcesPanel: View {
    @Bindable var model: SearchModel
    var body: some View {
        Form {
            Section("Databases") {
                ForEach(Source.all) { s in
                    Toggle(isOn: Binding(get: { model.sources.contains(s.id) }, set: { _ in model.toggle(s) })) {
                        HStack {
                            Text(s.name)
                            Spacer()
                            Text(s.setting == nil ? "Free" : model.usable(s) ? "Available" : "API required")
                                .font(.footnote).foregroundStyle(model.usable(s) ? Color.sage : Color.caramelDeep)
                        }
                    }
                }
                Button(model.everySource ? "Deselect all" : "Select all") { model.toggleAllSources() }
            }
            Section {
                Button("Search Google Scholar", systemImage: "arrow.up.forward.square") { model.openScholar() }
                ForEach(model.resources) { r in Button("Search \(r.name)", systemImage: "arrow.up.forward.square") { model.open(r) } }
            } footer: {
                Text("Google Scholar can’t be searched from MedSearch, so it opens in its own window with your search and the years from Options filled in.")
                    .font(.footnote).foregroundStyle(Color.soft)
            }
        }
        .panel(360, 480)
    }
}

struct OptionsPanel: View {
    @Bindable var model: SearchModel
    @State private var advanced = false

    var body: some View {
        Form {
            Section("Search options") {
                TextField("From year", text: $model.yearFrom, prompt: Text("e.g. 2018"))
                TextField("To year", text: $model.yearTo, prompt: Text("e.g. 2024"))
                Stepper("Results per source: \(model.perSource)", value: $model.perSource, in: 1...50)
                Pills("Order", selection: $model.newestFirst, [(false, "Relevance"), (true, "Recent")], labelled: true)
                Toggle(isOn: $model.strict) {
                    Text("Strict")
                    Text(model.isPower ? "Advanced syntax: runs as typed"
                         : model.strict ? "Words must co-occur in title or abstract" : "Broad: adds synonyms and MeSH; wider, but can drift")
                }
            }
            PersonField(model: model, kind: "author", title: "Author", prompt: "Type a name, then pick it", person: $model.author)
            PersonField(model: model, kind: "institution", title: "Institution", prompt: "Hospital or university, then pick it", person: $model.institution)
            Section("Languages") {
                ForEach(model.languages, id: \.self) { c in
                    LabeledContent(model.languageName(c)) {
                        Button("Remove \(model.languageName(c))", systemImage: "xmark") { model.setLanguages(model.languages.filter { $0 != c }) }
                            .labelStyle(.iconOnly).buttonStyle(.shadedText).touchTarget()
                    }
                }
                Picker(model.languages.isEmpty ? "Any language" : "Add another", selection: Binding(get: { "" }, set: { if !$0.isEmpty { model.addLanguage($0) } })) {
                    Text("Add a language…").tag("")
                    ForEach(model.languageNames.filter { !model.languages.contains($0.code) }, id: \.code) { Text($0.name).tag($0.code) }
                }
            }
            if model.libraries.contains(where: \.ready) {
                Section {
                    Picker("Library", selection: Binding(get: { model.library == nil ? -1 : model.activeLibrary }, set: { model.pickLibrary($0) })) {
                        ForEach(Array(model.libraries.enumerated()).filter { $0.element.ready }, id: \.offset) { i, l in Text(l.label).tag(i) }
                        Text("No library").tag(-1)
                    }
                }
            }
            Section {
                DisclosureGroup("Advanced search syntax", isExpanded: $advanced) { Syntax() }
            }
        }
        .panel(400, 520)
    }
}

private struct Syntax: View {
    private let notes = [
        "**Strict** (the default): your words are required together in each paper’s title or abstract, for tight, on-topic results. **Broad** (Strict off): PubMed adds synonyms and MeSH, which is wider but can drift.",
        "Operators always work and override Strict: `AND OR NOT` (uppercase), `\"exact phrase\"`, `term[tiab]` title/abstract, `term[mesh]`, `author[au]`, `2020[dp]`.",
        "Example: `glioblastoma AND temozolomide[tiab] NOT pediatric`",
        "**Author and institution:** pick from the list as you type, and OpenAlex finds exactly that person or place (an institution with its institutes). The other databases match the name as written, with the ORCID where they keep it, so they miss papers that spell it differently. A name you don’t pick is searched as typed. Leave the search box empty to list everything by that author or institution. Databases that keep no authors or no institutions say so and are left out.",
        "**Languages:** add one and each database is asked for English and that language only, English first. Those that can’t be asked (Web of Science, Crossref, CORE, arXiv, IEEE Xplore, Semantic Scholar) say so, and leave out only the papers they say are in another language. Remove them all to search in any language again.",
        "**DOI:** paste one or more DOIs, doi.org links or links to the articles, and each ticked database looks those papers up. Years, Strict, author, institution and languages don’t apply; a paper none of them has is shown from Crossref.",
    ]
    var body: some View {
        ForEach(notes, id: \.self) { n in
            Text((try? AttributedString(markdown: n, options: .init(interpretedSyntax: .inlineOnlyPreservingWhitespace))) ?? AttributedString(n))
                .font(.callout).foregroundStyle(Color.soft)
        }
    }
}

private struct PersonField: View {
    @Bindable var model: SearchModel
    let kind, title, prompt: String
    @Binding var person: Person?
    @State private var text: String
    @State private var found: [(person: Person, hint: String)] = []
    @State private var note: String?

    init(model: SearchModel, kind: String, title: String, prompt: String, person: Binding<Person?>) {
        self.model = model; self.kind = kind; self.title = title; self.prompt = prompt
        _person = person
        _text = State(initialValue: person.wrappedValue?.name ?? "")
    }

    var body: some View {
        Section(title) {
            HStack {
                TextField(title, text: $text, prompt: Text(prompt)).labelsHidden().autocorrectionDisabled()
                if person != nil { Button("Clear \(title.lowercased())", systemImage: "xmark.circle.fill") { text = ""; person = nil; found = []; note = nil }.labelStyle(.iconOnly).buttonStyle(.shadedText).touchTarget() }
            }
            if let p = person, p.picked { Label(p.hint ?? "Picked from OpenAlex", systemImage: "checkmark").font(.footnote).foregroundStyle(Color.sage) }
            if let note { Text(note).font(.footnote).foregroundStyle(Color.soft) }
            ForEach(Array(found.enumerated()), id: \.offset) { _, f in
                Button { person = f.person; text = f.person.name; found = []; note = nil } label: {
                    VStack(alignment: .leading) { Text(f.person.name); Text(f.hint).font(.footnote).foregroundStyle(Color.soft) }
                        .frame(maxWidth: .infinity, alignment: .leading).contentShape(.rect)
                }
                .buttonStyle(.shadedRow)
            }
        }
        .task(id: text) {
            let words = text.trimmed
            guard words != person?.name ?? "" else { return }
            person = words.isEmpty ? nil : Person(name: words)
            found = []; note = nil
            guard words.count >= 2 else { return }
            try? await Task.sleep(for: .milliseconds(250))
            if Task.isCancelled { return }
            let r = try? await Engine.shared.call("/people/suggest?kind=\(kind)&q=\(words.queryEscaped)")
            if Task.isCancelled || text.trimmed != words || person?.picked == true { return }
            guard let r, r["ok"].bool else {
                note = "\(r?["message"].string ?? "MedSearch did not answer.") What you typed will be searched as written."; return
            }
            found = r["items"].list.compactMap { v in
                guard let p = Person(v) else { return nil }
                let works = v["works"].int ?? 0
                return (p, [v["hint"].string, "\(works.formatted()) paper\(works == 1 ? "" : "s")", v["orcid"].string.map { _ in "ORCID" }].compactMap { $0 }.joined(separator: " · "))
            }
            if found.isEmpty { note = "OpenAlex suggests nothing for this. It will be searched as written." }
        }
    }
}

struct HistoryPanel: View {
    @Bindable var model: SearchModel
    var body: some View {
        Form {
            Section {
                if model.saved.isEmpty { Text("No saved searches yet").foregroundStyle(Color.soft) }
                ForEach(model.saved) { s in
                    row(s.name, s.described == s.name ? nil : s.described, "Delete \(s.name)", run: { model.run(saved: s) }, delete: { model.delete(s) })
                }
            } header: { header("Saved searches", model.saved.isEmpty) { model.clearSaved() } }
            Section {
                if model.history.isEmpty { Text("No recent searches yet").foregroundStyle(Color.soft) }
                ForEach(model.history, id: \.self) { q in
                    row(q, nil, "Remove \(q)", run: { model.query = q; model.panel = nil }, delete: { model.deleteRecent(q) })
                }
            } header: { header("Recent searches", model.history.isEmpty) { model.clearRecent() } }
        }
        .panel(380, 420)
    }

    private func header(_ title: String, _ empty: Bool, clear: @escaping () -> Void) -> some View {
        HStack { Text(title); Spacer(); if !empty { Button("Clear", action: clear).buttonStyle(.shadedText).font(.callout) } }
    }

    private func row(_ name: String, _ sub: String?, _ label: String, run: @escaping () -> Void, delete: @escaping () -> Void) -> some View {
        HStack {
            Button(action: run) {
                VStack(alignment: .leading) { Text(name); if let sub { Text(sub).font(.footnote).foregroundStyle(Color.soft) } }
                    .frame(maxWidth: .infinity, alignment: .leading).contentShape(.rect)
            }
            .buttonStyle(.shadedRow)
            Button(label, systemImage: "xmark", action: delete).labelStyle(.iconOnly).buttonStyle(.shadedText).touchTarget()
        }
    }
}

struct GuidelinesPanel: View {
    @Bindable var model: SearchModel
    @State private var bodies: [JSONValue] = []
    @State private var country = ""

    private var chosen: JSONValue? { bodies.first { $0["code"].string == country } }

    var body: some View {
        Form {
            Section {
                Picker("Country", selection: $country) {
                    ForEach(bodies.compactMap { $0["code"].string }, id: \.self) { code in
                        Text(bodies.first { $0["code"].string == code }?["country"].string ?? code).tag(code)
                    }
                }
                .onChange(of: country) { old, new in if !old.isEmpty { model.post("/guidelines/country", ["country": .text(new)]) } }
                Button("Search national guidelines", systemImage: "list.clipboard") { Task { await open() } }.disabled(country.isEmpty)
            } header: { Text("National guidelines") } footer: {
                if let b = chosen, let name = b["name"].string {
                    Text(b["prefill"].bool ? "Opens \(name) with your search term filled in."
                         : "Opens \(name) (type your term there: its site doesn’t accept linked searches).").font(.footnote).foregroundStyle(Color.soft)
                }
            }
        }
        .panel(380, 220)
        .task {
            do {
                let r = try await Engine.shared.call("/guidelines/bodies")
                bodies = r["bodies"].list
                country = r["selected"].string ?? bodies.first?["code"].string ?? ""
            } catch { model.fail(error.localizedDescription, "Couldn’t list the guideline bodies") }
        }
    }

    private func open() async {
        do {
            let r = try await Engine.shared.call("/guidelines/link", .object(["country": .text(country), "query": .text(model.query.trimmed)]))
            guard r["ok"].bool, let url = r["url"].string?.web else { model.close(then: Notice(title: "Couldn’t open the guidelines", text: r["message"].string ?? "")); return }
            model.panel = nil
            model.read(url, r["name"].string ?? "Guidelines")
        } catch { model.close(then: Notice(title: "Couldn’t open the guidelines", text: error.localizedDescription)) }
    }
}

struct AIPanel: View {
    @Bindable var model: SearchModel
    @State private var usage: JSONValue?
    @State private var capOn = false
    @State private var cap = 0.0

    var body: some View {
        Form {
            Section {
                Toggle(isOn: Binding(get: { model.aiOn }, set: { model.setAI($0) })) {
                    Text("Use AI")
                    Text("Summaries, synthesis, Explain and the assistant\(model.aiThrough)")
                }
            } header: { Text("AI features") } footer: {
                VStack(alignment: .leading, spacing: 4) {
                    if !model.hasAIKey { Text(model.aiNeeds).foregroundStyle(Color.caramelDeep) }
                    Text("AI answers can be wrong or leave things out. Check them against the papers. They are not medical advice.").foregroundStyle(Color.soft)
                }
                .font(.footnote)
            }
            Section {
                Text(spent).foregroundStyle(usage?["over_cap"].bool == true ? Color.retract : Color.primary)
                Toggle(isOn: Binding(get: { capOn }, set: { capOn = $0; save() })) {
                    Text("Monthly limit")
                    Text("MedSearch stops using AI when the month’s spending reaches it; searching goes on. At $0 it uses no AI at all.")
                }
                TextField("US$", value: $cap, format: .number).disabled(!capOn).onSubmit(save)
                    #if os(iOS)
                    .keyboardType(.decimalPad)
                    #endif
                Text(state).font(.footnote).foregroundStyle(Color.soft)
            } header: {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Spending this month")
                    Text("Only for paid models (Anthropic and OpenRouter). Local models are free.").font(.footnote).fontWeight(.regular).foregroundStyle(Color.soft)
                }
            }
        }
        .panel(400, 440)
        .task { await load() }
        .onDisappear { if let u = usage, cap != u["cap_amount"].double ?? 0 { save() } }
    }

    private var spent: String {
        guard case .object(let calls)? = usage?["calls"] else { return "—" }
        let jobs = calls.compactMap { k, v in v.int.map { (k, $0) } }.sorted { $0.1 > $1.1 }.map { "\($0.1) \($0.0)" }.joined(separator: " · ")
        return String(format: "$%.2f", usage?["cost"].double ?? 0) + " — " + (jobs.isEmpty ? "nothing yet" : jobs)
    }

    private var state: String {
        if model.aiProvider == "local" { return "Not used now: a local model is free." }
        if !capOn { return "No limit." }
        if usage?["over_cap"].bool == true { return "Reached: the AI is paused until you raise it." }
        return String(format: "$%.2f left this month.", max(0, cap - (usage?["cost"].double ?? 0)))
    }

    private func load() async {
        guard let u = try? await Engine.shared.call("/usage") else { return }
        usage = u
        capOn = u["cap_on"].bool
        cap = u["cap_amount"].double ?? 0
    }

    private func save() {
        cap = max(0, cap)
        let body: [String: JSONValue] = ["ai_monthly_cap": .number(cap), "ai_cap_on": .flag(capOn)]
        Task {
            do {
                let r = try await Engine.shared.call("/settings", .object(body))
                guard r["ok"].bool else { throw Engine.Failure(text: r["message"].string ?? "It was not saved.") }
                await load()
            } catch { model.fail(error.localizedDescription, "The limit could not be saved") }
        }
    }
}
