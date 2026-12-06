// Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
import SwiftUI

struct ExplainView: View {
    @Bindable var model: SearchModel
    let article: Article
    @State private var text = ""
    @State private var basis: String?
    var body: some View {
        SheetFrame(title: "Explain", close: { model.sheet = nil }) {
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    Text(article.title).font(.title3.bold()).accessibilityAddTraits(.isHeader)
                    AINote()
                    if let basis { Text(basis).font(.footnote.weight(.semibold)).foregroundStyle(Color.aiInk) }
                    if text.isEmpty {
                        VStack(spacing: 10) {
                            ProgressView().accessibilityLabel("Explaining")
                            if model.readsFullTexts { Text("A local model can take a few minutes to read a whole paper.").font(.footnote).foregroundStyle(Color.soft) }
                        }
                        .frame(maxWidth: .infinity).padding()
                    } else { Markdown(text: text) }
                }
                .padding(20)
            }
        }
        .sheetSize(720, 560)
        .task {
            let writing = Writing("Explaining a paper", article.title)
            defer { writing.end() }
            do {
                await model.readFree(["idx": .number(Double(article.id))])
                for try await ev in Engine.shared.events("/explain/\(article.id)") {
                    if ev["type"].string == "basis" { basis = !ev["full"].bool ? "From the abstract only." : ev["whole"].bool ? "From the full text." : "From the first part of the full text: the rest is too long for this model." }
                    if ev["type"].string == "chunk" { text += ev["text"].string ?? ""; writing.step() }
                    if ev["type"].string == "error" { throw Engine.Failure(text: ev["text"].string ?? "The AI gave no answer.") }
                }
                model.announce("The explanation is written.")
            } catch {
                if Task.isCancelled { return }
                model.close(then: Notice(title: "Couldn’t explain this paper", text: error.localizedDescription))
            }
        }
    }
}

struct SynthesisView: View {
    @Bindable var model: SearchModel
    let narrow: Bool
    var body: some View {
        VStack(spacing: 0) {
            if !narrow {
                FloatingTitle(title: "AI Research Synthesis", stop: model.synthesising ? { model.stopSynthesis() } : nil) { model.closeSynthesis() }
            } else if model.synthesising {
                Button("Stop", systemImage: "stop.fill") { model.stopSynthesis() }.buttonStyle(.shaded).padding(8)
            }
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    AINote()
                    if model.synthesis.isEmpty { ProgressView().accessibilityLabel("Writing the synthesis").frame(maxWidth: .infinity).padding() } else { Markdown(text: model.synthesis, cites: true) }
                }
                .padding(.horizontal, 20).padding(.bottom, 20)
            }
            .defaultScrollAnchor(.bottom, for: .sizeChanges)
        }
        .modifier(CardLinks(model: model, narrow: narrow))
    }
}

/// [3] scrolls to the third paper.
struct CardLinks: ViewModifier {
    let model: SearchModel
    let narrow: Bool
    func body(content: Content) -> some View {
        content.environment(\.openURL, OpenURLAction { url in
            guard url.scheme == "medsearch-card", let n = Int(url.absoluteString.dropFirst("medsearch-card:".count)) else { return .systemAction }
            if narrow { model.panel = nil; model.closeSynthesis() }
            model.jump = n - 1
            return .handled
        })
    }
}

struct AssistantView: View {
    @Bindable var model: SearchModel
    /// The wide layout's ask box is a pill of its own, beside the dock.
    var asks = true
    /// As tall as the conversation, up to what its box allows.
    var snug = false
    @State private var tall: CGFloat = 0
    @Environment(\.horizontalSizeClass) private var width
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        VStack(spacing: 0) {
            ScrollView {
                VStack(alignment: .leading, spacing: 10) {
                    if model.messages.isEmpty {
                        VStack(spacing: 10) {
                            Image("medsearch.assistant").font(.largeTitle).foregroundStyle(Color.ai).accessibilityHidden(true)
                            Text("Ask me about your current search results, or any clinical question. I’ll ground answers in the papers you’ve found and cite them by number.")
                                .multilineTextAlignment(.center).foregroundStyle(Color.soft)
                        }
                        .frame(maxWidth: .infinity).padding(.vertical, 24)
                    }
                    ForEach(model.messages) { m in
                        VStack(alignment: .leading, spacing: 6) {
                            // Who said it is shown by colour and side only: VoiceOver says it in words.
                            if m.mine { Text(m.text).textSelection(.enabled).accessibilityLabel("You: \(m.text)") }
                            else { Markdown(text: m.text, cites: true).accessibilityElement(children: .contain).accessibilityLabel("Assistant") }
                            if !m.read.isEmpty {
                                Text("Read in full text: \(m.read.map { "[\($0)]" }.joined(separator: " "))").font(.footnote).foregroundStyle(Color.aiInk)
                            }
                        }
                            .padding(.horizontal, 13).padding(.vertical, 9)
                            .background(m.mine ? Color.lensTint : Color.inset.opacity(0.7), in: .rect(cornerRadius: 20))
                            .frame(maxWidth: .infinity, alignment: m.mine ? .trailing : .leading)
                    }
                    if model.thinking, model.messages.last?.mine ?? true {
                        Label(model.readsFullTexts ? "reading and thinking…" : "thinking…", image: "medsearch.assistant").font(.callout).foregroundStyle(Color.aiInk)
                    }
                    if !model.suggestions.isEmpty {
                        Text("Suggested questions").font(.footnote.weight(.semibold)).foregroundStyle(Color.soft).accessibilityAddTraits(.isHeader)
                        ForEach(model.suggestions, id: \.self) { s in
                            Button { model.ask(s) } label: {
                                Text(s).multilineTextAlignment(.leading).frame(maxWidth: .infinity, alignment: .leading)
                                    .padding(.horizontal, 14).padding(.vertical, 8).background(Color.lensTint, in: .rect(cornerRadius: 18)).contentShape(.rect)
                            }
                            .buttonStyle(ShadedPlain(shape: RoundedRectangle(cornerRadius: 18)))
                        }
                    }
                }
                .padding(16)
            }
            .defaultScrollAnchor(.bottom, for: .sizeChanges)
            .onScrollGeometryChange(for: CGFloat.self, of: { $0.contentSize.height }) { _, h in
                withAnimation(reduceMotion ? nil : .easeOut(duration: 0.2)) { tall = h }
            }
            .frame(maxHeight: snug && tall > 0 ? tall : .infinity)
            AINote(patient: true).padding(.horizontal, 16).padding(.vertical, 6).frame(maxWidth: .infinity, alignment: .leading)
            if asks { AskBar(model: model).padding(12) }
        }
        .modifier(CardLinks(model: model, narrow: width == .compact))
        .task { await model.loadSuggestions() }
    }
}

struct AskBar: View {
    @Bindable var model: SearchModel
    @State private var draft = ""
    @FocusState private var typing: Bool

    var body: some View {
        HStack {
            TextField("Ask about these results, or any clinical question…", text: $draft, axis: .vertical)
                .textFieldStyle(.plain).lineLimit(1...5).focused($typing).onSubmit(send)
            Button("Send", systemImage: "arrow.up", action: send).labelStyle(.iconOnly).buttonStyle(.shadedRoundProminent)
                .disabled(draft.trimmed.isEmpty || model.thinking)
        }
        .task { typing = true }
    }

    private func send() {
        guard !model.thinking else { return }
        model.ask(draft)
        draft = ""
        #if os(iOS)
        typing = false
        #endif
    }
}

struct CitationsView: View {
    @Bindable var model: SearchModel
    let article: Article
    @State private var graph: JSONValue?
    @Environment(\.horizontalSizeClass) private var width

    private var refs: [JSONValue] { graph?["references"].list ?? [] }
    private var cits: [JSONValue] { graph?["citations"].list ?? [] }

    var body: some View {
        SheetFrame(title: "Citation graph", close: { model.sheet = nil }) {
            if graph == nil {
                VStack(spacing: 12) {
                    ProgressView()
                    Text("Fetching references and citing papers (PubMed, Scopus, OpenAlex, OpenCitations)…").foregroundStyle(Color.soft).multilineTextAlignment(.center)
                }
                .padding().frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                ScrollView {
                    VStack(alignment: .leading, spacing: 16) {
                        Text(article.title).font(.title3.bold()).accessibilityAddTraits(.isHeader)
                        if refs.isEmpty, cits.isEmpty {
                            ContentUnavailableView("No references or citing papers found", systemImage: "point.3.connected.trianglepath.dotted",
                                description: Text("Coverage is best for articles with a Crossref DOI; very recent or niche papers may not be indexed yet."))
                        } else {
                            CitationGraph(title: article.title, refs: refs, cits: cits)
                            let columns = Group {
                                column("References", "arrow.down", refs, graph?["ref_total"].int ?? 0, "No references found in OpenCitations.")
                                column("Cited by", "arrow.up", cits, graph?["cit_total"].int ?? 0, "No citing papers found yet.")
                            }
                            if width == .compact { VStack(alignment: .leading, spacing: 20) { columns } } else { HStack(alignment: .top, spacing: 24) { columns } }
                        }
                        Text(sources).font(.footnote).foregroundStyle(Color.soft)
                    }
                    .padding(20)
                }
            }
        }
        .sheetSize(920, 560)
        .task {
            do {
                let g = try await Engine.shared.call("/citations/\(article.id)")
                if let e = g["error"].string { throw Engine.Failure(text: g["message"].string ?? e) }
                graph = g
            } catch {
                if Task.isCancelled { return }
                model.close(then: Notice(title: "Couldn’t load the citation graph", text: error.localizedDescription))
            }
        }
    }

    /// Names failed or keyless sources, so a short list isn't taken for complete.
    private var sources: String {
        let parts = (graph?["cit_sources"].list ?? []).map { r -> String in
            let label = r["label"].string ?? "", count = r["count"].int ?? 0
            switch r["status"].string {
            case "ok": return label == "OpenCitations" ? "\(label) \(count) more" : "\(label) \(count)"
            case "no key": return "\(label): no API key set"
            case "not indexed": return "\(label): does not have this paper"
            default: return "\(label) failed: \(r["error"].string ?? "")"
            }
        }
        return (parts.isEmpty ? "" : "Cited by, from " + parts.joined(separator: " · ") + "\n")
            + (refs.isEmpty && cits.isEmpty ? "" : "References from OpenCitations · titles resolved via Crossref")
    }

    private func column(_ title: String, _ icon: String, _ items: [JSONValue], _ total: Int, _ none: String) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Label(title, systemImage: icon).font(.headline).accessibilityAddTraits(.isHeader)
                Text("\(total) total" + (items.count < total ? ", showing \(items.count)" : "")).font(.footnote).foregroundStyle(Color.soft)
            }
            if items.isEmpty { Text(none).foregroundStyle(Color.soft) }
            ForEach(Array(items.enumerated()), id: \.offset) { _, it in
                VStack(alignment: .leading, spacing: 3) {
                    Text(it["title"].string?.plain ?? "(untitled)").textSelection(.enabled)
                    Text([it["authors"].string, it["year"].string ?? it["year"].int.map(String.init), it["journal"].string].compactMap { $0 }.joined(separator: " · "))
                        .font(.footnote).foregroundStyle(Color.soft)
                    HStack {
                        if let doi = it["doi"].string, let url = "https://doi.org/\(doi.queryEscaped)".web { Link("DOI", destination: url).foregroundStyle(Color.sage) }
                        let found = it["found_in"].strings
                        if !found.isEmpty { Text(found.joined(separator: ", ")).foregroundStyle(Color.soft) }
                    }
                    .font(.footnote)
                }
                Divider()
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

private struct CitationGraph: View {
    let title: String
    let refs, cits: [JSONValue]
    private let most = 8

    var body: some View {
        VStack(spacing: 8) {
            Canvas { g, size in
                let centre = CGPoint(x: size.width / 2, y: size.height / 2)
                let inner = min(140, size.width * 0.12), reach = centre.x - inner - 22, span = size.height - 110
                var dots: [(CGPoint, Color, String?)] = []
                for (items, side, colour) in [(refs, CGFloat(-1), Color.caramel), (cits, CGFloat(1), Color.primary)] {
                    let some = Array(items.prefix(most))
                    for (i, it) in some.enumerated() {
                        let x = centre.x + side * (inner + reach * (0.35 + 0.65 * CGFloat(i % 2)))
                        let y = centre.y - span / 2 + (some.count == 1 ? 0.5 : CGFloat(i) / CGFloat(some.count - 1)) * span
                        g.stroke(Path { $0.move(to: centre); $0.addLine(to: CGPoint(x: x, y: y)) }, with: .color(.soft.opacity(0.45)), lineWidth: 1.5)
                        dots.append((CGPoint(x: x, y: y), colour, it["year"].string ?? it["year"].int.map(String.init)))
                    }
                    g.draw(Text(side < 0 ? "↓ REFERENCES" : "↑ CITED BY").font(.caption2.weight(.semibold)).foregroundStyle(Color.soft),
                           at: CGPoint(x: centre.x + side * (inner + reach * 0.675), y: 10))
                }
                func dot(_ p: CGPoint, _ r: CGFloat, _ c: Color) { g.fill(Path(ellipseIn: CGRect(x: p.x - r, y: p.y - r, width: 2 * r, height: 2 * r)), with: .color(c)) }
                for (p, c, y) in dots {
                    dot(p, 8, c)
                    if let y { g.draw(Text(y).font(.caption2).foregroundStyle(Color.soft), at: CGPoint(x: p.x, y: p.y - 15)) }
                }
                dot(centre, 12, .sage)
                g.draw(Text(title.count > 34 ? String(title.prefix(34)) + "…" : title).font(.caption2.bold()).foregroundStyle(Color.primary), at: CGPoint(x: centre.x, y: size.height - 10))
            }
            .frame(height: 320)
            .accessibilityLabel("\(refs.count) references and \(cits.count) citing papers, listed below")
            // Wraps on a phone, and at large text sizes.
            Flow {
                key("This paper", .sage); key("References (what it cites)", .caramel); key("Cited by (what cites it)", .primary)
            }
            .font(.footnote).foregroundStyle(Color.soft)
        }
        .padding(12).background(Color.inset.opacity(0.4), in: .rect(cornerRadius: 22))
    }
    private func key(_ s: String, _ c: Color) -> some View {
        HStack(spacing: 6) { Circle().fill(c).frame(width: 10, height: 10).accessibilityHidden(true); Text(s) }.padding(.trailing, 10)
    }
}
