// Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
import SwiftUI

/// The model's alert, shown by whichever view is in front.
struct NoticeAlert: ViewModifier {
    @Bindable var model: SearchModel
    var active = true
    @State private var field = ""

    func body(content: Content) -> some View {
        content
            .alert(model.notice?.title ?? "", isPresented: Binding(get: { active && model.notice != nil }, set: { if !$0 { model.notice = nil } }),
                   presenting: model.notice) { n in
                if n.field != nil { TextField("Name", text: $field) }
                Button(n.ok, role: n.destructive ? .destructive : nil) {
                    let said = field
                    // After the alert has gone: iOS opens nothing over one that is closing.
                    Task { try? await Task.sleep(for: .milliseconds(300)); n.action?(said) }
                }
                if n.asks { Button(n.cancel, role: .cancel) { n.onCancel?() } }
            } message: { n in if !n.text.isEmpty { Text(n.text) } }
            .onChange(of: model.notice?.field, initial: true) { field = model.notice?.field ?? "" }
            #if os(iOS)
            .scrollDismissesKeyboard(.interactively)
            #endif
    }
}

/// Lowers the keyboard, whichever box it is typing in.
func hideKeyboard() {
    #if os(iOS)
    UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil)
    #endif
}

extension View {
    func notices(_ model: SearchModel, active: Bool = true) -> some View { modifier(NoticeAlert(model: model, active: active)) }

    /// A sheet's size on the Mac; iPhone and iPad size their own.
    func sheetSize(_ w: CGFloat, _ h: CGFloat) -> some View {
        #if os(macOS)
        frame(width: w, height: h)
        #else
        self
        #endif
    }
}

/// Wraps to the next line when a row is full.
struct Flow: Layout {
    var spacing: CGFloat = 6
    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        rows(subviews, proposal.width ?? .infinity).size
    }
    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        for (i, f) in rows(subviews, bounds.width).frames.enumerated() {
            subviews[i].place(at: CGPoint(x: bounds.minX + f.minX, y: bounds.minY + f.minY), proposal: ProposedViewSize(f.size))
        }
    }
    private func rows(_ subviews: Subviews, _ width: CGFloat) -> (frames: [CGRect], size: CGSize) {
        var frames: [CGRect] = [], x: CGFloat = 0, y: CGFloat = 0, line: CGFloat = 0, widest: CGFloat = 0
        for s in subviews {
            let ideal = s.sizeThatFits(.unspecified)
            let size = ideal.width > width ? s.sizeThatFits(ProposedViewSize(width: width, height: nil)) : ideal
            if x > 0, x + size.width > width { x = 0; y += line + spacing; line = 0 }
            frames.append(CGRect(origin: CGPoint(x: x, y: y), size: size))
            x += size.width + spacing
            line = max(line, size.height)
            widest = max(widest, x - spacing)
        }
        return (frames, CGSize(width: widest, height: y + line))
    }
}

/// A sheet's title and its Close button.
struct SheetFrame<Content: View>: View {
    let title: String
    let close: () -> Void
    @ViewBuilder let content: Content
    var body: some View {
        NavigationStack {
            content
                .navigationTitle(title)
                #if os(iOS)
                .navigationBarTitleDisplayMode(.inline)
                #endif
                .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Close", action: close).macButtons() } }
        }
    }
}

struct AINote: View {
    var patient = false
    var body: some View {
        Text("Written by AI: it can be wrong or leave things out. Check it against the papers. Not medical advice."
             + (patient ? " Don’t enter anything that identifies a patient." : ""))
            .font(.footnote).foregroundStyle(Color.soft)
    }
}

/// The AI's Markdown: headings, lists, rules, code and inline styles.
struct Markdown: View {
    let text: String
    /// [3] becomes a link to the third paper.
    var cites = false

    private enum Block { case heading(Int, String), para(String), item(String, String), code(String), rule }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            ForEach(Array(blocks.enumerated()), id: \.offset) { _, b in
                switch b {
                case .heading(let n, let s): Text(inline(s)).font(n == 1 ? .title2.bold() : n == 2 ? .title3.bold() : .headline).padding(.top, 4)
                    .accessibilityAddTraits(.isHeader)
                case .para(let s): Text(inline(s)).lineSpacing(3)
                case .item(let mark, let s):
                    HStack(alignment: .firstTextBaseline, spacing: 8) { Text(mark).foregroundStyle(Color.soft).monospacedDigit(); Text(inline(s)).lineSpacing(3) }
                        .accessibilityElement(children: .combine)
                case .code(let s): Text(s).font(.callout.monospaced()).padding(8).frame(maxWidth: .infinity, alignment: .leading).background(Color.inset, in: .rect(cornerRadius: 14))
                case .rule: Divider()
                }
            }
        }
        .textSelection(.enabled)
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func inline(_ s: String) -> AttributedString {
        var t = s
        if cites { t = t.replacingOccurrences(of: #"\[(\d+)\]"#, with: "[\\\\[$1\\\\]](medsearch-card:$1)", options: .regularExpression) }
        guard var a = try? AttributedString(markdown: t, options: .init(interpretedSyntax: .inlineOnlyPreservingWhitespace)) else { return AttributedString(s) }
        // A model's own link or picture could carry what it read to a website.
        for r in a.runs {
            if let l = r.link, l.scheme != "medsearch-card" { a[r.range].link = nil }
            if r.imageURL != nil { a[r.range].imageURL = nil }
        }
        return a
    }

    private var blocks: [Block] {
        var out: [Block] = [], para: [String] = [], code: [String]?
        func flush() { if !para.isEmpty { out.append(.para(para.joined(separator: " "))); para = [] } }
        for raw in text.components(separatedBy: "\n") {
            let line = raw.trimmed
            if line.hasPrefix("```") {
                if let c = code { out.append(.code(c.joined(separator: "\n"))); code = nil } else { flush(); code = [] }
            } else if code != nil { code?.append(raw)
            } else if line.isEmpty { flush()
            } else if let m = line.wholeMatch(of: /(#{1,4})\s+(.*)/) { flush(); out.append(.heading(m.1.count, String(m.2)))
            } else if line.wholeMatch(of: /---+|\*\*\*+/) != nil { flush(); out.append(.rule)
            } else if let m = line.wholeMatch(of: /[-*•]\s+(.*)/) { flush(); out.append(.item("•", String(m.1)))
            } else if let m = line.wholeMatch(of: /(\d+)[.)]\s+(.*)/) { flush(); out.append(.item("\(m.1).", String(m.2)))
            } else { para.append(line) }
        }
        flush()
        if let code { out.append(.code(code.joined(separator: "\n"))) }
        return out
    }
}

/// A choice of a few, side by side. On a Mac, capsules on glass, as the bottom bar: the system's segmented
/// control keeps square corners there. On iPhone and iPad the system's, already a capsule.
struct Pills<V: Hashable>: View {
    let title: String
    @Binding var selection: V
    let options: [(V, String)]
    var labelled = false
    @Namespace private var lens
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    init(_ title: String, selection: Binding<V>, _ options: [(V, String)], labelled: Bool = false) {
        self.title = title; _selection = selection; self.options = options; self.labelled = labelled
    }

    var body: some View {
        #if os(macOS)
        if labelled { LabeledContent(title) { row } } else { row }
        #else
        Picker(title, selection: $selection) { ForEach(options, id: \.0) { Text($0.1).tag($0.0) } }
            .pickerStyle(.segmented)
            .modifier(HideLabel(hidden: !labelled))
        #endif
    }

    #if os(macOS)
    private var row: some View {
        HStack(spacing: 2) {
            ForEach(options, id: \.0) { value, name in
                let on = selection == value
                Button { selection = value } label: {
                    Text(name).fontWeight(on ? .semibold : .regular)
                        // Ivory on sage measures 5.8:1, and dark on the lighter sage of Dark Mode more.
                        .foregroundStyle(on ? Color.ground : Color.primary)
                        .padding(.horizontal, 14).padding(.vertical, 4)
                        .background { if on { Capsule().fill(Color.sage).matchedGeometryEffect(id: "lens", in: lens) } }
                        .contentShape(.capsule)
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(on ? .isSelected : [])
            }
        }
        .padding(3)
        .glassEffect(.regular, in: .capsule)
        .fixedSize()
        .animation(reduceMotion ? nil : .easeInOut(duration: 0.2), value: selection)
        .accessibilityElement(children: .contain)
        .accessibilityLabel(title)
    }
    #endif
}

private struct HideLabel: ViewModifier {
    let hidden: Bool
    func body(content: Content) -> some View { if hidden { content.labelsHidden() } else { content } }
}
