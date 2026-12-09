// Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
import SwiftUI

struct SearchView: View {
    @Bindable var model: SearchModel
    @Environment(\.horizontalSizeClass) private var width
    @Environment(\.scenePhase) private var phase
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var room: CGFloat = 1060
    @State private var askHeight: CGFloat = 56
    @State private var dockWidth: CGFloat = 0
    #if os(macOS)
    @Environment(\.openWindow) private var openWindow
    #endif

    private var narrow: Bool {
        #if os(macOS)
        false
        #else
        width == .compact
        #endif
    }

    private var asking: Bool { !narrow && model.panel == .assistant }
    private var askWidth: CGFloat { min(400, room * 0.4) }
    /// On iPad the dock gives up what the ask box needs.
    private var dockItem: CGFloat? {
        #if os(macOS)
        nil
        #else
        asking ? min(84, (room - 20 - 12 - askWidth - 8) / 8) : nil
        #endif
    }
    /// On a Mac the ask box takes the room beside the centred dock; the dock moves only if that is too little.
    private var pillWidth: CGFloat {
        #if os(macOS)
        min(askWidth, max(280, room - 10 - 12 - (room / 2 + dockWidth / 2)))
        #else
        askWidth
        #endif
    }
    private var dockShift: CGFloat {
        guard asking else { return 0 }
        return max(0, room / 2 + dockWidth / 2 - (room - 10 - pillWidth - 12))
    }

    var body: some View {
        Results(model: model, narrow: narrow)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .safeAreaBar(edge: .top, spacing: 0) {
                VStack(spacing: 6) {
                    SearchBar(model: model, narrow: narrow)
                    Chips(model: model)
                    StatusPill(model: model)
                }
                .padding(.horizontal, 12).padding(.vertical, 10)
            }
            .safeAreaBar(edge: .bottom, spacing: 0) {
                VStack(spacing: 8) {
                    #if os(macOS)
                    ZStack(alignment: .bottomTrailing) {
                        Dock(model: model, narrow: narrow, item: nil)
                            .onGeometryChange(for: CGFloat.self) { $0.size.width } action: { dockWidth = $0 }
                            .offset(x: -dockShift)
                            .frame(maxWidth: .infinity)
                        if asking { askBox }
                    }
                    #else
                    HStack(alignment: .bottom, spacing: 12) {
                        Dock(model: model, narrow: narrow, item: dockItem).frame(maxWidth: .infinity)
                        if asking { askBox }
                    }
                    #endif
                }
                .padding(.horizontal, 10).padding(.bottom, 10)
                .animation(reduceMotion ? nil : .easeInOut(duration: 0.22), value: asking)
            }
            .overlay(alignment: .bottom) { floating.padding(.bottom, 84) }
            .onGeometryChange(for: CGFloat.self) { $0.size.width } action: { room = $0 }
            .background(Color.ground.ignoresSafeArea().onTapGesture(perform: hideKeyboard))
            .notices(model, active: !model.covered(narrow: narrow))
            .sheet(isPresented: shown(.settings)) { SettingsView(model: model).tint(.sage).notices(model) }
            .sheet(isPresented: shown(.help)) { HelpView(model: model).tint(.sage).notices(model) }
            #if os(macOS)
            .sheet(isPresented: shown(.ai)) { SheetFrame(title: "AI", close: { model.panel = nil }) { AIPanel(model: model) }.tint(.sage).notices(model) }
            #endif
            .sheet(isPresented: narrowShown(.assistant)) { SheetFrame(title: "Research Assistant", close: { model.panel = nil }) { AssistantView(model: model) }.tint(.sage).notices(model) }
            .sheet(isPresented: Binding(get: { narrow && model.synthesisOpen && model.panel == nil }, set: { if !$0 { model.closeSynthesis() } })) {
                SheetFrame(title: "AI Research Synthesis", close: model.closeSynthesis) { SynthesisView(model: model, narrow: true) }.tint(.sage).notices(model)
            }
            .sheet(item: $model.sheet) { s in
                Group {
                    switch s {
                    case .explain(let a): ExplainView(model: model, article: a)
                    case .citations(let a): CitationsView(model: model, article: a)
                    case .export: ExportView(model: model)
                    case .pdf(let p): PDFScreen(model: model, page: p)
                    }
                }
                .tint(.sage).notices(model)
            }
            #if os(iOS)
            .fullScreenCover(item: $model.page) { p in ArticlePage(page: p) { model.page = nil }.tint(.sage) }
            #else
            .onAppear { model.openWindow = { openWindow(id: "page", value: $0) } }
            #endif
            .onChange(of: phase) { if phase == .active { Task { try? await Engine.shared.warmUp() } } }
            #if os(macOS)
            .frame(minWidth: 820, minHeight: 560)
            .background(WindowReader { Shell.current?.adopt($0) })
            .onExitCommand {
                if model.panel == .assistant { model.panel = nil } else if model.synthesisOpen { model.closeSynthesis() }
            }
            #endif
    }

    private var askBox: some View {
        AskBar(model: model)
            .padding(.leading, 20).padding(.trailing, 12).padding(.vertical, 12)
            .frame(width: pillWidth).frame(minHeight: 56)
            .glassEffect(.regular, in: .rect(cornerRadius: 28))
            .onGeometryChange(for: CGFloat.self) { $0.size.height } action: { askHeight = $0 }
            .transition(reduceMotion ? .opacity : .scale(scale: 0.4, anchor: .trailing).combined(with: .opacity))
    }

    private func shown(_ p: Panel) -> Binding<Bool> { model.shown(p) }
    private func narrowShown(_ p: Panel) -> Binding<Bool> {
        Binding(get: { narrow && model.panel == p }, set: { if !$0, model.panel == p { model.panel = nil } })
    }

    /// The assistant, the synthesis and the short messages, over the results and above the dock.
    @ViewBuilder private var floating: some View {
        VStack(spacing: 10) {
            if asking {
                VStack(spacing: 0) {
                    FloatingTitle(title: "Research Assistant", icon: "medsearch.assistant") { model.panel = nil }
                    AssistantView(model: model, asks: false, snug: true)
                }
                .frame(width: askWidth)
                .glassEffect(.regular, in: .rect(cornerRadius: 22))
                .frame(maxHeight: 560, alignment: .bottom)
                .frame(maxWidth: .infinity, alignment: .trailing).padding(.trailing, 10).padding(.bottom, askHeight - 56)
                .transition(reduceMotion ? .opacity : .scale(scale: 0.2, anchor: .bottomTrailing).combined(with: .opacity))
            } else if !narrow, model.synthesisOpen {
                SynthesisView(model: model, narrow: false)
                    .frame(maxWidth: 920).frame(maxHeight: 440)
                    .glassEffect(.regular, in: .rect(cornerRadius: 22))
                    .padding(.horizontal, 24)
                    .transition(.opacity)
            }
            if let toast = model.toast {
                Text(toast).font(.callout).padding(.horizontal, 16).padding(.vertical, 9)
                    .glassEffect(.regular, in: .capsule)
                    .transition(.opacity)
                    .accessibilityAddTraits(.updatesFrequently)
            }
        }
        .animation(.easeOut(duration: 0.2), value: model.toast)
        .animation(.easeOut(duration: 0.2), value: model.panel)
        .animation(.easeOut(duration: 0.2), value: model.synthesisOpen)
    }
}

extension SearchModel {
    func shown(_ p: Panel) -> Binding<Bool> {
        Binding(get: { self.panel == p }, set: { on in if on { self.panel = p } else if self.panel == p { self.panel = nil } })
    }
}

struct FloatingTitle: View {
    let title: String
    var icon = "medsearch.brain"
    var stop: (() -> Void)?
    let close: () -> Void
    var body: some View {
        HStack {
            Label { Text(title) } icon: { Image(icon: icon) }.font(.headline).foregroundStyle(Color.aiInk).accessibilityAddTraits(.isHeader)
            Spacer()
            if let stop { Button("Stop", systemImage: "stop.fill", action: stop).buttonStyle(.shaded) }
            Button("Close", systemImage: "xmark", action: close).labelStyle(.iconOnly).buttonStyle(.shadedText).touchTarget()
        }
        .padding(.horizontal, 18).padding(.vertical, 12)
    }
}

private struct SearchBar: View {
    @Bindable var model: SearchModel
    let narrow: Bool
    @FocusState private var typing: Bool
    var body: some View {
        HStack(spacing: 10) {
            Image(systemName: "magnifyingglass").foregroundStyle(Color.soft).accessibilityHidden(true)
            TextField("Search", text: $model.query, prompt: Text("e.g. cognitive mapping awake surgery…"))
                .textFieldStyle(.plain).font(.body).submitLabel(.search).onSubmit { model.search() }
                .accessibilityLabel("Search")
                .focused($typing)
                .onChange(of: model.focusSearch) { typing = true }
                #if os(iOS)
                .onChange(of: model.searching) { if model.searching { typing = false } }
                #endif
            SourcesButton(model: model, compact: narrow).buttonStyle(.shadedPill)
            if model.searching { Button("Stop") { model.stop() }.buttonStyle(.shadedPill) }
            else { Button("Search") { model.search() }.buttonStyle(.shadedPillProminent) }
        }
        .padding(.leading, 14).padding(.trailing, 6)
        // At least, so the largest text sizes grow it rather than cut it.
        .frame(minHeight: narrow ? 44 : 36)
        .glassEffect(.regular, in: .capsule)
        .frame(maxWidth: 860)
    }
}

/// The author, institution and languages a search is narrowed to.
private struct Chips: View {
    @Bindable var model: SearchModel
    var body: some View {
        if model.author != nil || model.institution != nil || !model.languages.isEmpty {
            Flow {
                if let p = model.author { chip("Author", p.name) { model.author = nil } }
                if let p = model.institution { chip("Institution", p.name) { model.institution = nil } }
                if !model.languages.isEmpty { chip("Languages", model.languages.map(model.languageName).joined(separator: ", ")) { model.setLanguages([]) } }
            }
            .frame(maxWidth: 860)
        }
    }
    private func chip(_ kind: String, _ text: String, clear: @escaping () -> Void) -> some View {
        HStack(spacing: 6) {
            Text("\(Text("\(kind):").foregroundStyle(Color.soft)) \(text)").lineLimit(1)
            Button("Remove \(kind.lowercased())", systemImage: "xmark", action: clear).labelStyle(.iconOnly).buttonStyle(ShadedPlain(shape: Circle(), reach: 4)).foregroundStyle(Color.soft)
                .touchTargetInPlace()
        }
        .font(.callout).padding(.horizontal, 12).padding(.vertical, 5)
        .glassEffect(.regular, in: .capsule)
    }
}

private struct StatusPill: View {
    let model: SearchModel
    var body: some View {
        HStack(spacing: 8) {
            if model.searching { ProgressView().controlSize(.mini) }
            else { Circle().fill(model.failed ? Color.retract : model.lastSearch == nil ? Color.soft : Color.sage).frame(width: 7, height: 7) }
            Text(model.status).font(.callout).foregroundStyle(Color.soft)
        }
        .padding(.horizontal, 14).padding(.vertical, 6)
        .glassEffect(.regular, in: .capsule)
        .accessibilityElement(children: .combine)
    }
}

private struct SourcesButton: View {
    @Bindable var model: SearchModel
    /// In a phone's search bar: the icon and how many are ticked.
    var compact = false
    var body: some View {
        Button { model.panel = .sources } label: {
            if compact {
                Label { Text("\(model.sources.count)").monospacedDigit() } icon: { Image(systemName: "square.3.layers.3d") }
                    .accessibilityLabel("Databases: \(model.sourcesLabel)")
            } else {
                Label(model.sourcesLabel, systemImage: "square.3.layers.3d")
            }
        }
            .popover(isPresented: model.shown(.sources), arrowEdge: .bottom) { SourcesPanel(model: model).tint(.sage).notices(model) }
    }
}

/// The lens's own outline.
private struct DockShape: Shape {
    func path(in rect: CGRect) -> Path { Capsule().path(in: rect.insetBy(dx: 2, dy: 4)) }
}

private struct Dock: View {
    @Bindable var model: SearchModel
    let narrow: Bool
    var item: CGFloat?
    @Namespace private var places
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var items: [(panel: Panel?, name: String, icon: String)] {
        [(nil, "Home", "house"), (.options, "Options", "slider.horizontal.3"), (.history, "History", "clock.arrow.circlepath"),
         (.guidelines, "Guidelines", "list.clipboard")]
            + (model.aiOn ? [(.assistant, "Assistant", "medsearch.assistant")] : [])
            + mobileOnly
    }
    /// On a Mac these are in the menus at the top of the screen.
    private var mobileOnly: [(panel: Panel?, name: String, icon: String)] {
        #if os(macOS)
        []
        #else
        [(.ai, model.aiOn ? "AI on" : "AI off", "medsearch.brain"), (.settings, "Settings", "gearshape"), (.help, "Help", "questionmark.circle")]
        #endif
    }
    /// Home, the search itself, when nothing is open.
    private var chosen: String { items.first { $0.panel == model.panel }?.panel?.rawValue ?? "home" }

    var body: some View {
        ZStack {
            Capsule().fill(.clear)
                .glassEffect(.regular.tint(.lensTint), in: .capsule)
                .padding(.horizontal, 2).padding(.vertical, 4)
                .matchedGeometryEffect(id: chosen, in: places, isSource: false)
                .accessibilityHidden(true)
            HStack(spacing: 0) { ForEach(items, id: \.panel) { item($0.panel, $0.name, $0.icon) } }
        }
        .dynamicTypeSize(...DynamicTypeSize.large)
        .fixedSize(horizontal: !narrow, vertical: true)
        .padding(.horizontal, 4)
        .glassEffect(.regular, in: .capsule)
        .animation(reduceMotion ? nil : .easeInOut(duration: 0.22), value: chosen)
    }

    private func press(_ p: Panel?) {
        guard let p else { model.home(); return }
        model.panel = model.panel == p ? nil : p
    }

    @ViewBuilder private func item(_ panel: Panel?, _ name: String, _ icon: String) -> some View {
        let on = chosen == panel?.rawValue ?? "home"
        Button { press(panel) } label: {
            VStack(spacing: 2) {
                Image(icon: icon).font(.title3).frame(height: 22)
                Text(name).font(narrow || (item ?? 84) < 70 ? .caption2 : .callout).lineLimit(1).fixedSize().padding(.horizontal, narrow ? 1.5 : 0)
            }
            .fontWeight(on ? .semibold : .regular)
            .foregroundStyle(on ? Color.chosenInk : panel == .assistant || (panel == .ai && model.aiOn) ? Color.aiInk : Color.primary)
            .frame(maxWidth: narrow ? .infinity : nil)
            .frame(width: narrow ? nil : item ?? 84, height: 56)
            .contentShape(.capsule)
        }
        .buttonStyle(ShadedPlain(shape: DockShape()))
        .matchedGeometryEffect(id: panel?.rawValue ?? "home", in: places)
        .accessibilityLabel(name)
        .accessibilityAddTraits(on ? .isSelected : [])
        // Its text stays small to fit the bar: a long press shows it large, as in Apple's own tab bars.
        .accessibilityShowsLargeContentViewer { Image(icon: icon); Text(name) }
        .popover(isPresented: popover(panel), arrowEdge: Self.panelEdge) { content(panel).tint(.sage).notices(model) }
    }

    #if os(macOS)
    private static let panelEdge: Edge? = .top
    #else
    /// iPadOS opened them below the bar, off the screen: there the system picks the side with room.
    private static let panelEdge: Edge? = nil
    #endif

    private func popover(_ p: Panel?) -> Binding<Bool> {
        guard let p, [.options, .history, .guidelines, .ai].contains(p) else { return .constant(false) }
        return model.shown(p)
    }

    @ViewBuilder private func content(_ p: Panel?) -> some View {
        switch p {
        case .options: OptionsPanel(model: model)
        case .history: HistoryPanel(model: model)
        case .guidelines: GuidelinesPanel(model: model)
        case .ai: AIPanel(model: model)
        default: EmptyView()
        }
    }
}
