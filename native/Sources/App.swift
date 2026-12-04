// Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
import SwiftUI

@main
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
            CommandMenu("AI") {
                Toggle("Use AI", isOn: Binding(get: { model.aiOn }, set: { model.setAI($0) }))
                    .keyboardShortcut("a", modifiers: [.command, .shift])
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
        if icon.hasPrefix("medsearch.") { self.init(icon) } else { self.init(systemName: icon) }
    }
}

extension Color {
    /// The app's own colours, light and dark (static/css/app.css).
    static let sage = pair(0x4F684F, 0x93B293)       // controls, and "a good outcome"
    static let caramel = pair(0x9A6636, 0xD19A62)    // a caveat
    static let retract = pair(0xB01A45, 0xF0507A)    // a retracted paper
    static let ai = caramel
    /// Under AI's caramel words, which a deeper tint would make too faint to read.
    static let aiTint = pair(0xFCF8F2, 0xD19A62, alpha: (1, 0.13))
    static let ground = pair(0xF9F8EF, 0x1B1A17)
    static let inset = pair(0xECE9DC, 0x33312B)
    static let wordmark = pair(0x6E8B6E, 0x93B293)   // display size only
    static let soft = pair(0x585855, 0xA3A095)
    /// The chosen button's colour, and the tint of the glass behind it.
    static let chosenInk = pair(0x4F684F, 0xA9C6A9)
    static let lensTint = pair(0x6E8B6E, 0x93B293, alpha: (0.16, 0.24))

    private static func pair(_ light: UInt32, _ dark: UInt32, alpha: (CGFloat, CGFloat) = (1, 1)) -> Color {
        func parts(_ v: UInt32) -> (CGFloat, CGFloat, CGFloat) {
            (CGFloat(v >> 16 & 255) / 255, CGFloat(v >> 8 & 255) / 255, CGFloat(v & 255) / 255)
        }
        #if os(macOS)
        return Color(nsColor: NSColor(name: nil) { look in
            let night = look.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua
            let (r, g, b) = parts(night ? dark : light)
            return NSColor(srgbRed: r, green: g, blue: b, alpha: night ? alpha.1 : alpha.0)
        })
        #else
        return Color(uiColor: UIColor { traits in
            let night = traits.userInterfaceStyle == .dark
            let (r, g, b) = parts(night ? dark : light)
            return UIColor(red: r, green: g, blue: b, alpha: night ? alpha.1 : alpha.0)
        })
        #endif
    }
}
