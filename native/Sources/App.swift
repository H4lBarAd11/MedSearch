// Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
import SwiftUI

@main
enum Launch {
    static func main() {
        #if os(macOS)
        // `medsearch` in a terminal runs this program with --cli: no window, the same Keychain access.
        if CommandLine.arguments.dropFirst().first == "--cli", let resources = Bundle.main.resourceURL {
            let (home, paths, data) = Engine.python(resources)
            exit(MSRunCommandLine(home, paths, data, Array(CommandLine.arguments.dropFirst(2))))
        }
        #endif
        MedSearchApp.main()
    }
}

struct MedSearchApp: App {
    #if os(macOS)
    @NSApplicationDelegateAdaptor(Shell.self) private var shell
    private var model: SearchModel { shell.model }
    #else
    @State private var model = SearchModel()
    #endif

    var body: some Scene {
        WindowGroup("MedSearch") {
            SearchView(model: model)
                .tint(.sage)
                .task {
                    #if os(iOS)
                    Writing.watch()
                    #endif
                    await model.start()
                    #if os(macOS)
                    // As the web-page app is started: --query, and --source for its database.
                    let args = CommandLine.arguments
                    if let i = args.firstIndex(of: "--query"), args.indices.contains(i + 1), !args[i + 1].trimmed.isEmpty {
                        let s = args.firstIndex(of: "--source").flatMap { args.indices.contains($0 + 1) ? args[$0 + 1] : nil }
                        shell.run(args[i + 1].trimmed, source: s.flatMap { $0.trimmed.isEmpty ? nil : $0.trimmed })
                        return
                    }
                    #endif
                    if let words = ProcessInfo.processInfo.environment["MEDSEARCH_QUERY"] {
                        model.query = words
                        model.search()
                    }
                }
        }
        #if os(macOS)
        .defaultSize(width: 1180, height: 780)
        .windowStyle(.hiddenTitleBar)
        .commands {
            // One window: a second would open every sheet and alert twice.
            CommandGroup(replacing: .newItem) {}
            CommandGroup(after: .textEditing) {
                Button("Go to Search Box") { shell.show(); model.focusSearch += 1 }.keyboardShortcut("k")
            }
            CommandGroup(replacing: .appSettings) {
                Button("Settings…") { model.panel = .settings }.keyboardShortcut(",")
            }
            // Every button on the page has a menu item here too, for those who work from the keyboard.
            CommandMenu("Search") {
                Button("Save Search") { model.saveSearch() }.keyboardShortcut("s").disabled(model.lastSearch == nil)
                Button("Export…") { model.export() }.keyboardShortcut("e").disabled(model.lastSearch == nil)
                Button("Find More Results") { model.loadMore() }.keyboardShortcut("l", modifiers: [.command, .shift]).disabled(!model.canLoadMore)
                Divider()
                Button("Options…") { model.panel = .options }.keyboardShortcut("o", modifiers: [.command, .shift])
                Button("History…") { model.panel = .history }.keyboardShortcut("y")
                Button("Guidelines…") { model.panel = .guidelines }.keyboardShortcut("g", modifiers: [.command, .shift])
            }
            CommandMenu("AI") {
                Toggle("Use AI", isOn: Binding(get: { model.aiOn }, set: { model.setAI($0) }))
                    .keyboardShortcut("a", modifiers: [.command, .shift])
                Button("AI Synthesis") { model.openSynthesis() }.keyboardShortcut("s", modifiers: [.command, .shift]).disabled(!model.aiOn || model.articles.isEmpty)
                Button("Assistant") { model.panel = .assistant }.keyboardShortcut("j", modifiers: [.command, .shift]).disabled(!model.aiOn)
                Divider()
                Button("Spending This Month…") { model.panel = .ai }
            }
            CommandGroup(replacing: .help) {
                Button("MedSearch Help") { model.panel = .help }.keyboardShortcut("?")
            }
        }
        #endif
        #if os(macOS)
        WindowGroup("Article", id: "page", for: PageTarget.self) { $page in
            if let page { ArticlePage(page: page).tint(.sage) }
        }
        .defaultSize(width: 1100, height: 800)
        .restorationBehavior(.disabled)
        #endif
    }
}

extension Image {
    /// MedSearch's own brain symbols, or an SF symbol.
    init(icon: String) {
        // Always beside its words: VoiceOver reads those, not the asset's name.
        if icon.hasPrefix("medsearch.") { self.init(decorative: icon) } else { self.init(systemName: icon) }
    }
}

extension Color {
    /// The app's own colours, light and dark (static/css/app.css).
    // The last pair of each colour that carries words is for Increase Contrast (7:1 or more on the ground).
    static let sage = pair(0x4F684F, 0x93B293, more: (0x3B4F3B, 0xB5D0B5))       // controls, and "a good outcome"
    static let caramel = pair(0x9A6636, 0xD19A62, more: (0x6E4522, 0xE6B784))    // a caveat
    static let retract = pair(0xB01A45, 0xF0507A, more: (0x8E1236, 0xFF8FAB))    // a retracted paper
    static let ai = caramel
    /// Caramel words on a tint or glass: caramel there measures 3.8–4.0:1; this 4.8:1 (5.8 on ivory).
    static let caramelDeep = pair(0x85572D, 0xD19A62, more: (0x6E4522, 0xE6B784))
    static let aiInk = caramelDeep
    /// Under AI's caramel words, which a deeper tint would make too faint to read.
    static let aiTint = pair(0xFCF8F2, 0xD19A62, alpha: (1, 0.13))
    static let ground = pair(0xF9F8EF, 0x1B1A17)
    static let inset = pair(0xECE9DC, 0x33312B)
    static let wordmark = pair(0x6E8B6E, 0x93B293)   // display size only
    static let soft = pair(0x585855, 0xA3A095, more: (0x404040, 0xC9C6BB))
    /// The chosen button's colour, and the tint of the glass behind it.
    static let chosenInk = pair(0x4F684F, 0xA9C6A9, more: (0x3B4F3B, 0xC2DAC2))
    static let lensTint = pair(0x6E8B6E, 0x93B293, alpha: (0.16, 0.24))

    private static func pair(_ light: UInt32, _ dark: UInt32, alpha: (CGFloat, CGFloat) = (1, 1), more: (UInt32, UInt32)? = nil) -> Color {
        func pick(night: Bool, contrast: Bool) -> UInt32 {
            if contrast, let more { return night ? more.1 : more.0 }
            return night ? dark : light
        }
        func parts(_ v: UInt32) -> (CGFloat, CGFloat, CGFloat) {
            (CGFloat(v >> 16 & 255) / 255, CGFloat(v >> 8 & 255) / 255, CGFloat(v & 255) / 255)
        }
        #if os(macOS)
        return Color(nsColor: NSColor(name: nil) { look in
            let match = look.bestMatch(from: [.aqua, .darkAqua, .accessibilityHighContrastAqua, .accessibilityHighContrastDarkAqua])
            let night = match == .darkAqua || match == .accessibilityHighContrastDarkAqua
            let contrast = match == .accessibilityHighContrastAqua || match == .accessibilityHighContrastDarkAqua
            let (r, g, b) = parts(pick(night: night, contrast: contrast))
            return NSColor(srgbRed: r, green: g, blue: b, alpha: night ? alpha.1 : alpha.0)
        })
        #else
        return Color(uiColor: UIColor { traits in
            let night = traits.userInterfaceStyle == .dark
            let (r, g, b) = parts(pick(night: night, contrast: traits.accessibilityContrast == .high))
            return UIColor(red: r, green: g, blue: b, alpha: night ? alpha.1 : alpha.0)
        })
        #endif
    }
}
