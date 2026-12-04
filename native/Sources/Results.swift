// Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
import SwiftUI

struct Results: View {
    @Bindable var model: SearchModel
    let narrow: Bool
    @State private var flashed: Int?

    var body: some View {
        if model.lastSearch == nil {
            VStack(spacing: 14) {
                VStack(spacing: 2) {
                    Text("\(Text("Med").foregroundStyle(.primary))\(Text("Search").foregroundStyle(Color.wordmark))")
                        .font(.system(size: 44, weight: .heavy))
                    Text("RN · \(model.version)").font(.footnote).foregroundStyle(Color.soft).opacity(model.version.isEmpty ? 0 : 1)
                }
                Text(narrow ? "Type your question in the bar above, pick your sources just above the bottom bar, and press Search."
                            : "Type your question in the bar above, pick your sources beside it, and press Search.")
                    .foregroundStyle(Color.soft).multilineTextAlignment(.center).frame(maxWidth: 380)
            }
            .padding()
        } else {
            ScrollViewReader { scroll in
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 0) {
                        meshRows
                        header
                        if !model.articles.isEmpty { Filters(model: model, narrow: narrow).padding(.bottom, 16) }
                        if !model.articles.isEmpty, model.shown.isEmpty {
                            ContentUnavailableView("No papers match these filters", systemImage: "line.3.horizontal.decrease.circle")
                                .frame(maxWidth: .infinity)
                        }
                        if model.articles.isEmpty, !model.searching, !model.failed, !model.groups.contains(where: { $0.problem != nil }) {
                            ContentUnavailableView("No results found", systemImage: "magnifyingglass",
                                description: Text(model.doiLookup > 0 ? "Check the DOI for a typo." : "Try different keywords or expand the date range."))
                                .frame(maxWidth: .infinity)
                        } else if !model.shown.isEmpty || model.groups.contains(where: { $0.problem != nil }) {
                            ForEach(model.groups) { group($0) }
                        }
                        if model.canLoadMore {
                            Button("Find \(model.perSource) more per source", systemImage: "arrow.down") { model.loadMore() }
                                .buttonStyle(.shaded).frame(maxWidth: .infinity)
                        }
                    }
                    .padding(.horizontal, narrow ? 16 : 36).padding(.top, 8).padding(.bottom, 12)
                    .frame(maxWidth: 1180)
                    .frame(maxWidth: .infinity)
                }
                .scrollEdgeEffectStyle(.soft, for: [.top, .bottom])
                .onChange(of: model.jump) {
                    guard let id = model.jump else { return }
                    model.jump = nil
                    withAnimation { scroll.scrollTo(id, anchor: .center) }
                    flashed = id
                    Task { try? await Task.sleep(for: .seconds(1.2)); withAnimation { flashed = nil } }
                }
            }
        }
    }

    @ViewBuilder private var meshRows: some View {
        ForEach([true, false], id: \.self) { spelling in
            let terms = model.mesh.filter { $0.spelling == spelling }.map(\.text)
            if !terms.isEmpty {
                Flow {
                    Text(spelling ? "Did you mean" : "MeSH terms").font(.footnote.weight(.semibold)).foregroundStyle(Color.soft).padding(.vertical, 5)
                    ForEach(terms, id: \.self) { t in
                        Button(t) { model.query = t; model.say("Search box updated. Press Search to run it.") }.buttonStyle(.shaded).controlSize(.small)
                    }
                }
                .padding(.bottom, 12)
            }
        }
    }

    private var header: some View {
        let count = Text("\(Text("\(model.articles.count)").bold()) \(Text(model.articles.count == 1 ? "article" : "articles").foregroundStyle(Color.soft)) \(Text(model.progress).foregroundStyle(Color.soft))")
        let buttons = Group {
            if model.aiOn { Button { model.openSynthesis() } label: { Label("AI Synthesis", image: "medsearch.brain") }.tint(.ai) }
            Button("Save", systemImage: "star") { model.saveSearch() }
            Button("Export", systemImage: "square.and.arrow.down") {
                if model.articles.isEmpty { model.fail("No articles to export.") }
                else if model.shown.isEmpty { model.fail("The filters hide every result. Change them to export something.", "Nothing to export") }
                else { model.sheet = .export }
            }
        }
        return Group {
            if narrow { VStack(alignment: .leading, spacing: 8) { count; Flow { buttons } } } else { HStack { count; Spacer(); buttons } }
        }
        .buttonStyle(.shaded).padding(.bottom, 10)
    }

    @ViewBuilder private func group(_ g: SourceGroup) -> some View {
        let articles = g.ids.compactMap(model.article).filter(model.passes)
        HStack(spacing: 8) {
            Image(systemName: icon(g.name))
            Text(g.name.uppercased()).fontWeight(.semibold).kerning(1)
            if g.searching { ProgressView().controlSize(.mini); Text("searching…") }
            else { Text("\(articles.count)").padding(.horizontal, 7).padding(.vertical, 2).background(Color.inset, in: .rect(cornerRadius: 4)) }
        }
        .font(.footnote).foregroundStyle(Color.soft).padding(.top, 6)
        Divider().padding(.vertical, 10)
        if let problem = g.problem {
            Label(problem, systemImage: "exclamationmark.triangle").font(.callout).foregroundStyle(Color.caramel)
                .padding(.horizontal, 12).padding(.vertical, 8).frame(maxWidth: .infinity, alignment: .leading)
                .background(Color.caramel.opacity(0.12), in: .rect(cornerRadius: 8)).padding(.bottom, 12)
        }
        if let note = g.note { Text(note).font(.callout).italic().foregroundStyle(Color.soft).padding(.bottom, 12) }
        ForEach(articles) { a in
            Card(model: model, article: a, narrow: narrow)
                .background { if flashed == a.id { RoundedRectangle(cornerRadius: 10).fill(Color.lensTint).padding(-10) } }
                .id(a.id)
            Divider().padding(.vertical, 18)
        }
    }

    private func icon(_ s: String) -> String {
        ["Cochrane": "square.3.layers.3d", "Guidelines": "list.clipboard", "ClinicalTrials.gov": "flask", "arXiv": "doc",
         "Scopus": "chart.bar", "Web of Science": "globe"][s] ?? "doc.text"
    }
}

private struct Filters: View {
    @Bindable var model: SearchModel
    let narrow: Bool
    var body: some View {
        let parts = Group {
            Toggle("Free full text only", isOn: $model.freeOnly)
                #if os(macOS)
                .toggleStyle(.checkbox)
                #endif
            Picker("Study type", selection: $model.studyType) {
                Text("All study types").tag("")
                ForEach(model.types, id: \.self) { Text($0).tag($0) }
            }
            .labelsHidden().fixedSize().hoverShade()
            Picker("Journal", selection: $model.quartiles) {
                Text("Any journal").tag(""); Text("Q1 journals").tag("Q1"); Text("Q1–Q2 journals").tag("Q1Q2")
            }
            .labelsHidden().fixedSize().hoverShade()
            .help("Quartiles are known only for a built-in list of major journals; others are hidden by this filter.")
            if model.filtering { Text("\(model.shown.count) of \(model.articles.count) shown").font(.callout).foregroundStyle(Color.soft) }
        }
        if narrow { VStack(alignment: .leading) { parts } } else { HStack(spacing: 14) { parts } }
    }
}

private struct Card: View {
    @Bindable var model: SearchModel
    let article: Article
    let narrow: Bool
    @State private var open = false
    @State private var sending = false
    @Environment(\.openURL) private var openURL

    private var retracted: Bool { article.retraction == "retracted" }

    var body: some View {
        VStack(alignment: .leading, spacing: 9) {
            retraction
            Text(article.title).font(.title3.bold()).strikethrough(retracted).textSelection(.enabled)
            Flow {
                ForEach(article.types, id: \.self) { tag($0).overlay(RoundedRectangle(cornerRadius: 4).stroke(Color.inset)) }
                if let j = article.journal { tag(j).background(Color.inset, in: .rect(cornerRadius: 4)) }
                if let y = article.year { tag(y).background(Color.inset, in: .rect(cornerRadius: 4)) }
                if let q = article.quartile { tag(q).foregroundStyle(quartileColour).background(quartileColour.opacity(0.14), in: .rect(cornerRadius: 4)) }
                if let c = article.citedBy { tag("Cited: \(c)").background(Color.inset, in: .rect(cornerRadius: 4)) }
            }
            .font(.callout).foregroundStyle(Color.soft)
            if let authors = article.authors { Text(authors).font(.callout).foregroundStyle(Color.soft) }
            if let summary = article.oneliner {
                Label { Text("AI summary: \(summary)").italic() } icon: { Image("medsearch.brain") }
                    .font(.callout).foregroundStyle(Color.ai).textSelection(.enabled)
                    .padding(.horizontal, 12).padding(.vertical, 6)
                    .background(Color.aiTint, in: .rect(cornerRadius: 6))
                    .help("Written by AI from the abstract. It can be wrong: check the paper.")
            }
            if let abstract = article.abstract {
                Text(abstract).lineLimit(open ? nil : 3).lineSpacing(3).textSelection(.enabled)
                Button(open ? "Show less" : "Show more", systemImage: open ? "chevron.up" : "chevron.down") { open.toggle() }
                    .buttonStyle(ShadedPlain(shape: RoundedRectangle(cornerRadius: 6), reach: 5)).foregroundStyle(Color.soft).padding(.vertical, 5)
            } else if let note = article.abstractNote { Text(note).font(.footnote).italic().foregroundStyle(Color.soft) }
            if narrow { Flow { links; actions } } else { HStack(alignment: .top) { Flow { links }; Spacer(minLength: 12); HStack { actions } } }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func tag(_ s: String) -> some View { Text(s).lineLimit(1).padding(.horizontal, 7).padding(.vertical, 3) }
    private var quartileColour: Color { [1: Color.sage, 2: .sage, 3: .caramel][article.quartileNumber ?? 0] ?? .soft }

    private func page(_ label: String, _ icon: String, _ link: String?) -> some View {
        Group { if let url = link?.web { Button(label, systemImage: icon) { model.read(url, article.title, Paper(article)) } } }
    }

    @ViewBuilder private var links: some View {
        Group {
            if article.isFree, let url = article.accessLink?.web {
                if let reader = article.readerLabel { Button(reader, systemImage: "doc") { model.read(url, article.title, Paper(article)) } }
                else { Button("Read PDF", systemImage: "doc") { model.sheet = .pdf(PageTarget(url: url, title: article.title, paper: Paper(article))) } }
            }
            page("Borrow", "building.columns", article.book?.borrow)
            page("Preview", "doc", article.book?.preview)
            if article.accessKind == "doi", let url = article.accessLink?.web {
                if let library = model.library { Button("DOI (via library)", systemImage: "building.columns") { model.read(library.proxied(url), article.title, Paper(article)) } }
                else { Button("DOI", systemImage: "arrow.up.forward.square") { openURL(url) } }
            }
            scihub
            if let pmid = article.pmid, let url = "https://pubmed.ncbi.nlm.nih.gov/\(pmid.queryEscaped)/".web { Button("PubMed") { openURL(url) } }
            if let nct = article.nct, let url = "https://clinicaltrials.gov/study/\(nct.queryEscaped)".web { Button("ClinicalTrials") { openURL(url) } }
            if let book = article.book, !book.bookshelf {
                if let library = activeLibrary, let url = library.page(for: article) {
                    Button("Get it at \(library.label)", systemImage: "building.columns") { model.read(url, article.title, Paper(article)) }
                }
                if let url = article.worldcat { Button("Find in a library", systemImage: "globe") { model.read(url, article.title, Paper(article)) } }
                page("Open Library", "arrow.up.forward.square", book.openlibrary)
            }
        }
        .buttonStyle(.shaded).tint(.sage)
    }

    /// The picked library, even one without a proxy: its catalogue may still be known.
    private var activeLibrary: Library? { model.libraries.indices.contains(model.activeLibrary) ? model.libraries[model.activeLibrary] : nil }

    @ViewBuilder private var scihub: some View {
        if let first = article.scihub.first?.web {
            let open = { (url: URL) in model.sheet = .pdf(PageTarget(url: url, title: article.title, paper: Paper(article))) }
            if article.scihub.count > 1 {
                Menu("Sci-Hub") {
                    Section("If this doesn’t work, try:") {
                        ForEach(article.scihub.dropFirst(), id: \.self) { m in if let url = m.web { Button(url.host() ?? m) { open(url) } } }
                    }
                } primaryAction: { open(first) }
                .fixedSize().hoverShade()
            } else { Button("Sci-Hub") { open(first) } }
        }
    }

    @ViewBuilder private var actions: some View {
        Group {
            if article.doi != nil { Button("Citations", systemImage: "point.3.connected.trianglepath.dotted") { model.sheet = .citations(article) }.tint(.sage) }
            Button { model.sheet = .explain(article) } label: { Label("Explain", image: "medsearch.brain") }.tint(.ai)
            Button(sending ? "Sending…" : "Zotero", systemImage: "square.and.arrow.down") {
                sending = true
                Task { _ = await model.sendToZotero(article); sending = false }
            }
            .tint(.primary).disabled(sending).help("Save to Zotero")
        }
        .buttonStyle(.shaded).fixedSize()
    }

    @ViewBuilder private var retraction: some View {
        if retracted {
            Label("\(Text("Retracted.").bold()) This paper has been retracted; do not rely on its findings.", systemImage: "exclamationmark.octagon.fill").foregroundStyle(Color.retract)
        } else if article.retraction == "concern" {
            Label("\(Text("Expression of concern.").bold()) The journal has published a concern about this paper.", systemImage: "exclamationmark.triangle.fill").foregroundStyle(Color.caramel)
        }
    }
}
